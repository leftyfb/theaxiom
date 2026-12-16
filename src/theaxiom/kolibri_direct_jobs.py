"""Experimental native lifecycle coordinator; not yet enabled in admin config.

Keep only reviewed metadata and selection identities in the job ledger.
All media changes use the pinned Kolibri runtime's own database and storage.
Legacy package references are retained for an explicitly reviewed migration.
"""
from dataclasses import asdict
from contextlib import contextmanager
from pathlib import Path
import hashlib
import json
import secrets
import shutil

from . import kolibri_lifecycle as lifecycle, kolibri_native as native
from . import kolibri_scope as scope, source_activity
from .kolibri_jobs import Jobs


class DirectJobs(Jobs):
    def __init__(self, *args, content_root=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.content_root = Path(content_root) if content_root else self.packages.parent/"live"
        self._native_stops = {}

    @contextmanager
    def _operation(self, sid, *, reserved=False):
        # Native content and learner availability share one runtime. Never
        # let concurrent operations compete for its visibility or cleanup.
        with self.lock:
            if self.active - {sid}:
                raise ValueError("Another native educational operation is active")
            if not reserved:
                if sid in self.active:
                    raise ValueError("Educational source is busy")
                self.active.add(sid)
        with super()._operation(sid, reserved=True):
            yield

    def _direct_artifact(self, sid, selection):
        token = secrets.token_hex(16)
        identity = hashlib.sha256(json.dumps(asdict(selection), sort_keys=True).encode()).hexdigest()
        artifact = dict(selection=asdict(selection), token=token,
                        manifest_sha256=identity, native_only=True)
        root = self._package(sid, artifact)
        database = native._database(root, selection.channel_id)
        self.guard(scope.MAX_DATABASE_BYTES)
        database.parent.mkdir(parents=True, exist_ok=False)
        old = self.read(sid).get("installed")
        if old and self._selection(old).metadata_sha256 == selection.metadata_sha256:
            previous_db, _ = self._metadata_selection(sid, old)
            shutil.copyfile(previous_db, database)
        else:
            native.fetch_metadata(selection.channel_id, database, version=selection.version,
                                  digest=selection.metadata_sha256, guard=self.guard,
                                  base_url=selection.base_url)
        lifecycle.reviewed_plan(database, selection)
        return artifact

    def _metadata_selection(self, sid, artifact):
        selected = self._selection(artifact)
        database = native._database(self._package(sid, artifact), selected.channel_id)
        lifecycle.reviewed_plan(database, selected)
        return database, selected

    def _resolve_identity(self, sid, identity):
        job = self.read(sid)
        candidates = [job.get("installed"), job.get("native_pending", {}).get("artifact")]
        candidates.extend(job.get("legacy_packages", []))
        for artifact in candidates:
            if artifact and self._identity(artifact) == identity:
                return self._metadata_selection(sid, artifact)
        raise ValueError("Native installed identity missing from ledger")

    def _ack_direct(self, acknowledge, installed, published):
        for sid, identity in published.items():
            db, selected = self._resolve_identity(sid, identity)
            lifecycle.scope_present(self.registry, db, selected)
        acknowledge(published, installed=installed)

    def _apply_direct(self, sid, job, artifact, *, recover=False):
        """Idempotently converge the native channel to the journaled selection."""
        selected = self._selection(artifact)
        db, _ = self._metadata_selection(sid, artifact)
        with self.registry.transaction(recover=recover) as acknowledge:
            installed, published = self.registry.read_state()
            visible = bool(job["native_pending"]["published"])
            # Preserve every installed hidden channel from global native
            # garbage collection. Neither origin can be used during mutation.
            self._phase(sid, "Protecting retained native selections")
            restored = lifecycle.protect_hidden(self.registry,
                {other: identity for other, identity in installed.items() if other != sid},
                published, self._resolve_identity, lambda *args: self._manage(*args, sid=sid))
            with self.registry._database() as conn:
                current = conn.execute("SELECT version FROM content_channelmetadata WHERE id=?",
                                       (selected.channel_id,)).fetchone()
            if current != (selected.version,):
                if current and current[0] > selected.version:
                    raise ValueError("Refusing to downgrade native channel metadata")
                self._phase(sid, "Importing reviewed channel metadata")
                self._manage("importchannel", "disk", selected.channel_id,
                             str(self._package(sid, artifact)), sid=sid)
            previous = job.get("installed")
            if previous and not visible and current == (selected.version,):
                _, old_selection = self._metadata_selection(sid, previous)
                if old_selection.version == selected.version:
                    self._manage(*lifecycle.visibility_arguments(old_selection, True), sid=sid)
            self._phase(sid, "Checking existing native files")
            delta = lifecycle.plan_delta(db, selected, self.registry, self.content_root,
                progress=lambda n,t: self._publication_sample(sid,n,t,unit="files"),
                validate_paths=True)
            self.guard(delta.network_bytes + scope.MAX_DATABASE_BYTES)
            for args in lifecycle.invalidate_missing_arguments(delta.stale_available):
                self._manage(*args, sid=sid)
            self._phase(sid, "Downloading selected native resources")
            self._manage(*lifecycle.import_arguments(selected), sid=sid)
            with self.lock:
                network_bytes = self._download_samples.get(sid, {}).get("network_bytes")
            self._phase(sid, "Checking native lesson selection")
            # Remove only out-of-scope nodes, not the channel. In the native
            # export root range all selected and retained descendants are
            # excluded from the deletion.
            with self.registry._database() as conn:
                available = {r[0] for r in conn.execute(
                    "SELECT id FROM content_contentnode WHERE channel_id=? "
                    "AND kind!='topic' AND available=1 LIMIT ?",
                    (selected.channel_id, scope.MAX_RESOURCES+1))}
            expected = scope.resource_ids(db, selected.channel_id, selected.nodes,
                                          allow_full=selected.allow_full)
            if len(available) > scope.MAX_RESOURCES:
                raise ValueError("Native available resource inventory exceeds limit")
            if available - expected:
                root_id = scope.inspect_channel(db, selected.channel_id).root_id
                self._phase(sid, "Removing deselected native resources")
                self._manage("deletecontent", "--node_ids", root_id,
                             "--exclude_node_ids", ",".join(selected.nodes),
                             selected.channel_id, sid=sid)
            self._phase(sid, "Validating selected lesson scope")
            lifecycle.scope_present(self.registry, db, selected)
            self._phase(sid, "Checking installed native files")
            if lifecycle.plan_delta(db, selected, self.registry, self.content_root,
                    progress=lambda n,t: self._publication_sample(sid,n,t,unit="files")).missing_files:
                raise ValueError("Native selected resources are missing or invalid")
            # Re-hide other retained channels and check the exact recorded
            # versions/visibility in the atomic acknowledgement.
            lifecycle.hide_restored(self.registry,
                [(other, item) for other, item in restored if other != sid],
                lambda *args: self._manage(*args, sid=sid))
            if not visible:
                self._phase(sid, "Keeping native selection unpublished")
                self._manage(*lifecycle.visibility_arguments(selected, False), sid=sid)
            identity = self._identity(artifact)
            installed[sid] = identity
            if visible:
                published[sid] = identity
            else:
                published.pop(sid, None)
            # Persist new selection before acknowledgement, preserving all
            # old package records until explicit cleanup is reviewed.
            self._phase(sid, "Validating publication and acknowledgement")
            self._ack_direct(acknowledge, installed, published)
            self._phase(sid, "Saving native selection")
            retained = list(job.get("legacy_packages", []))
            for key in ("installed", "candidate", "previous"):
                item = job.get(key)
                if item and not item.get("native_only") and item not in retained:
                    retained.append(item)
            completed = dict(job, installed=artifact, legacy_packages=retained,
                             state="completed", active=False, detail="", phase="",
                             downloaded_bytes=selected.media_bytes, expected_bytes=selected.media_bytes,
                             speed_bytes_per_second=0, network_bytes=network_bytes)
            for key in ("native_pending", "candidate", "previous", "partial", "reviewed"):
                completed.pop(key, None)
            self._write(sid, completed)
            if job.get("installed"):
                self._journal_update(sid, "updated", self._selection(job["installed"]), selected,
                    key=source_activity.event_id("kolibri-native-update", sid, artifact["token"]))
            else:
                self._journal_update(sid, "downloaded", None, selected,
                    key=source_activity.event_id("kolibri-install", sid, artifact["token"]))

    def direct_download(self, sid, selection, *, update=False, edit_topics=False, reserved=False,
                        stop=lambda: False):
        with self._operation(sid, reserved=reserved):
            job = self.read(sid)
            if job.get("native_pending") or self.registry.pending.exists():
                raise ValueError("Resolve interrupted native operation first")
            if job.get("partial") or job.get("candidate"):
                raise ValueError("Resolve existing staged package first")
            previous = job.get("installed")
            if update:
                if not previous:
                    raise ValueError("No installed native selection")
                self.validate_replacement(self._selection(previous), selection, edit_topics)
            elif previous:
                raise ValueError("Educational content already installed")
            if previous:
                old = self._selection(previous)
                if old.version == selection.version and old.metadata_sha256 != selection.metadata_sha256:
                    raise ValueError("Publisher metadata changed without a version change")
            self._phase(sid, "Preparing reviewed channel metadata")
            artifact = self._direct_artifact(sid, selection)
            db, _ = self._metadata_selection(sid, artifact)
            self._phase(sid, "Estimating native storage requirements")
            # Full physical validation is done inside the closed transaction.
            delta = lifecycle.plan_delta(db, selection, self.registry, self.content_root, check_files=False)
            self.guard(delta.network_bytes + scope.MAX_DATABASE_BYTES)
            installed, published = self.registry.read_state()
            if sid in installed:
                self._resolve_identity(sid, installed[sid])
            pending = dict(artifact=artifact, published=sid in published)
            job = dict(job, native_pending=pending, state="downloading", active=True, detail="",
                       downloaded_bytes=0, expected_bytes=delta.network_bytes,
                       reused_bytes=delta.reusable_bytes, network_bytes=None)
            self._write(sid, job)
            self._native_stops[sid] = stop
            try:
                self._apply_direct(sid, job, artifact)
            except BaseException as exc:
                from .acquisition_queue import Cancelled
                state = "cancelled" if isinstance(exc, Cancelled) else "failed"
                self._write(sid, dict(job, state=state, active=False, detail=str(exc)[:300]))
                if previous:
                    self._journal_update(sid, "update_cancelled" if state == "cancelled" else "update_failed",
                        self._selection(previous), selection, outcome=state)
                raise
            finally:
                self._native_stops.pop(sid, None)

    def direct_visibility(self, sid, enabled):
        with self._operation(sid):
            job = self.read(sid)
            artifact = job.get("installed")
            if not artifact or not artifact.get("native_only"):
                raise ValueError("Native selection migration required")
            db, selected = self._metadata_selection(sid, artifact)
            job = dict(job, native_visibility_pending=bool(enabled))
            self._write(sid, job)
            with self.registry.transaction() as acknowledge:
                installed, published = self.registry.read_state()
                if installed.get(sid) != self._identity(artifact):
                    raise ValueError("Native installation identity differs")
                self._phase(sid, "Changing native publication visibility")
                self._manage(*lifecycle.visibility_arguments(selected, enabled), sid=sid)
                if enabled:
                    lifecycle.scope_present(self.registry, db, selected)
                    if lifecycle.plan_delta(db, selected, self.registry, self.content_root).missing_files:
                        raise ValueError("Native selected resources are missing or invalid")
                    published[sid] = installed[sid]
                else:
                    published.pop(sid, None)
                self._ack_direct(acknowledge, installed, published)
                job.pop("native_visibility_pending", None)
                self._write(sid, job)

    def direct_recover(self, sid):
        """Resume a journaled native mutation; never delete other channels."""
        with self._operation(sid):
            job = self.read(sid)
            pending = job.get("native_pending")
            if not pending:
                raise ValueError("No native selection operation to recover")
            try:
                self._apply_direct(sid, job, pending["artifact"],
                                   recover=self.registry.pending.exists())
            except BaseException as exc:
                self._write(sid, dict(job, state="failed", active=False, detail=str(exc)[:300]))
                raise

    def download(self, sid, selection, *, update=False, edit_topics=False, reserved=False, stop=lambda: False):
        # Existing interrupted legacy packages remain recoverable by their
        # original mechanism; do not silently discard them.
        job = self.read(sid)
        if job.get("partial"):
            return super().download(sid, selection, update=update, edit_topics=edit_topics,
                                    reserved=reserved, stop=stop)
        if stop():
            from .acquisition_queue import Cancelled
            raise Cancelled()
        return self.direct_download(sid, selection, update=update, edit_topics=edit_topics,
                                    reserved=reserved, stop=stop)

    def publish(self, sid, enabled):
        job = self.read(sid)
        artifact = job.get("installed")
        if not artifact:
            raise ValueError("Verified educational content required")
        if not artifact.get("native_only"):
            # Preserve the legacy package as a recovery reference. Published
            # channels are adopted in place; unpublished legacy packages can
            # be imported once using their existing verified local resources.
            with self._operation(sid):
                db, selected = self._metadata_selection(sid, artifact)
                with self.registry.transaction() as acknowledge:
                    installed, published = self.registry.read_state()
                    if sid in published:
                        lifecycle.scope_present(self.registry, db, selected)
                    else:
                        self._phase(sid, "Adopting legacy native installation")
                        self._import(sid, artifact)
                    retained = list(job.get("legacy_packages", []))
                    for key in ("installed", "previous"):
                        previous = job.get(key)
                        if previous and previous not in retained:
                            retained.append(previous)
                    adopted = dict(artifact, native_only=True)
                    job = dict(job, installed=adopted, legacy_packages=retained)
                    job.pop("previous", None)
                    self._write(sid, job)
                    installed[sid] = self._identity(adopted)
                    if enabled:
                        published[sid] = installed[sid]
                    else:
                        self._manage(*lifecycle.visibility_arguments(selected, False), sid=sid)
                        published.pop(sid, None)
                    self._ack_direct(acknowledge, installed, published)
            return
        return self.direct_visibility(sid, enabled)

    def switch(self, sid, *, rollback=False):
        if self.read(sid).get("installed", {}).get("native_only"):
            raise ValueError("Native Kolibri selections are updated in place; no package rollback is available")
        return super().switch(sid, rollback=rollback)

    def recover(self):
        if self.active:
            raise ValueError("Wait for native content operations before recovery")
        pending = []
        deletion = []
        for path in self.state.glob("*.json"):
            job = self.read(path.stem)
            if job.get("native_pending"):
                pending.append(path.stem)
            if job.get("native_delete_pending"):
                deletion.append(path.stem)
        if len(deletion) == 1 and not pending:
            sid = deletion[0]
            job = self.read(sid)
            _, selected = self._metadata_selection(sid, job["installed"])
            with self._operation(sid):
                return self._delete_native(sid, job, selected, recover=self.registry.pending.exists())
        if deletion:
            raise ValueError("Multiple native recovery journals require review")
        if len(pending) == 1:
            return self.direct_recover(pending[0])
        if pending:
            raise ValueError("Multiple native recovery journals require review")
        installed, published = self.registry.read_state()
        for sid in installed:
            job = self.read(sid)
            if job.get("native_visibility_pending") is not None:
                with self._operation(sid):
                    artifact = job["installed"]
                    db, selected = self._metadata_selection(sid, artifact)
                    with self.registry.transaction(recover=self.registry.pending.exists()) as acknowledge:
                        desired = bool(job["native_visibility_pending"])
                        self._manage(*lifecycle.visibility_arguments(selected, desired), sid=sid)
                        if desired:
                            lifecycle.scope_present(self.registry, db, selected)
                            published[sid] = installed[sid]
                        else:
                            published.pop(sid, None)
                        self._ack_direct(acknowledge, installed, published)
                        job.pop("native_visibility_pending", None)
                        self._write(sid, job)
                return
        if any(self.read(sid).get("installed", {}).get("native_only") for sid in installed):
            # A crash after ledger/registry acknowledgement but before
            # removing the pending marker does not justify a reimport.
            with self.registry.transaction(recover=True) as acknowledge:
                for sid, identity in installed.items():
                    db, selected = self._resolve_identity(sid, identity)
                    self._manage(*lifecycle.visibility_arguments(selected, sid in published))
                    if sid in published:
                        lifecycle.scope_present(self.registry, db, selected)
                self._ack_direct(acknowledge, installed, published)
            return
        return super().recover()

    def delete(self, sid, *, staged=False):
        job = self.read(sid)
        artifact = job.get("installed")
        if not artifact or not artifact.get("native_only") or staged:
            if staged and job.get("legacy_packages") and not job.get("candidate"):
                raise ValueError("Retained migration packages require a separate cleanup review")
            return super().delete(sid, staged=staged)
        with self._operation(sid):
            if self.registry.pending.exists():
                raise ValueError("Resolve interrupted native operation first")
            installed, published = self.registry.read_state()
            if sid in published:
                raise ValueError("Unpublish educational content before deleting")
            if installed.get(sid) != self._identity(artifact):
                raise ValueError("Native installation identity differs")
            _, selected = self._metadata_selection(sid, artifact)
            self._write(sid, dict(job, native_delete_pending=True))
            self._delete_native(sid, job, selected)

    def _delete_native(self, sid, job, selected, *, recover=False):
        with self.registry.transaction(recover=recover) as acknowledge:
            installed, published = self.registry.read_state()
            restored = lifecycle.protect_hidden(self.registry,
                {other: identity for other, identity in installed.items() if other != sid},
                published, self._resolve_identity, lambda *args: self._manage(*args, sid=sid))
            with self.registry._database() as conn:
                exists = conn.execute("SELECT 1 FROM content_channelmetadata WHERE id=?",
                                      (selected.channel_id,)).fetchone()
            if exists:
                self._phase(sid, "Removing native downloaded content")
                self._manage("deletechannel", selected.channel_id, sid=sid)
            lifecycle.hide_restored(self.registry, restored, lambda *args: self._manage(*args, sid=sid))
            installed.pop(sid, None)
            published.pop(sid, None)
            self._ack_direct(acknowledge, installed, published)
            self._write(sid, {"legacy_packages": job.get("legacy_packages", [])})
