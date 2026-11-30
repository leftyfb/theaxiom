"""Experimental native lifecycle coordinator; not yet enabled in admin config.

Keep only reviewed metadata and selection identities in the job ledger.
All media changes use the pinned Kolibri runtime's own database and storage.
Legacy package references are retained for an explicitly reviewed migration.
"""
from dataclasses import asdict
import hashlib
import json
import secrets

from . import kolibri_lifecycle as lifecycle, kolibri_native as native
from . import kolibri_scope as scope
from .kolibri_jobs import Jobs


class DirectJobs(Jobs):
    def _direct_artifact(self, sid, selection):
        token = secrets.token_hex(16)
        identity = hashlib.sha256(json.dumps(asdict(selection), sort_keys=True).encode()).hexdigest()
        artifact = dict(selection=asdict(selection), token=token,
                        manifest_sha256=identity, native_only=True)
        root = self._package(sid, artifact)
        database = native._database(root, selection.channel_id)
        self.guard(scope.MAX_DATABASE_BYTES)
        database.parent.mkdir(parents=True, exist_ok=False)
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
            self._phase(sid, "Downloading selected native resources")
            self._manage(*lifecycle.import_arguments(selected), sid=sid)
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
            lifecycle.scope_present(self.registry, db, selected)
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
            self._ack_direct(acknowledge, installed, published)
            retained = list(job.get("legacy_packages", []))
            for key in ("installed", "candidate", "previous"):
                item = job.get(key)
                if item and not item.get("native_only") and item not in retained:
                    retained.append(item)
            completed = dict(job, installed=artifact, legacy_packages=retained,
                             state="completed", active=False, detail="", phase="",
                             downloaded_bytes=selected.media_bytes, expected_bytes=selected.media_bytes,
                             speed_bytes_per_second=0)
            for key in ("native_pending", "candidate", "previous", "partial", "reviewed"):
                completed.pop(key, None)
            self._write(sid, completed)

    def direct_download(self, sid, selection, *, update=False, edit_topics=False, reserved=False):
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
            artifact = self._direct_artifact(sid, selection)
            db, _ = self._metadata_selection(sid, artifact)
            delta = lifecycle.plan_delta(db, selection, self.registry, self.packages.parent/"live")
            self.guard(delta.network_bytes + scope.MAX_DATABASE_BYTES)
            installed, published = self.registry.read_state()
            if sid in installed:
                self._resolve_identity(sid, installed[sid])
            pending = dict(artifact=artifact, published=sid in published)
            job = dict(job, native_pending=pending, state="downloading", active=True, detail="",
                       downloaded_bytes=0, expected_bytes=delta.network_bytes,
                       reused_bytes=delta.reusable_bytes, network_bytes=0)
            self._write(sid, job)
            try:
                self._apply_direct(sid, job, artifact)
            except BaseException as exc:
                self._write(sid, dict(job, state="failed", active=False, detail=str(exc)[:300]))
                raise

    def direct_visibility(self, sid, enabled):
        with self._operation(sid):
            job = self.read(sid)
            artifact = job.get("installed")
            if not artifact or not artifact.get("native_only"):
                raise ValueError("Native selection migration required")
            db, selected = self._metadata_selection(sid, artifact)
            with self.registry.transaction() as acknowledge:
                installed, published = self.registry.read_state()
                if installed.get(sid) != self._identity(artifact):
                    raise ValueError("Native installation identity differs")
                self._phase(sid, "Changing native publication visibility")
                self._manage(*lifecycle.visibility_arguments(selected, enabled), sid=sid)
                if enabled:
                    lifecycle.scope_present(self.registry, db, selected)
                    published[sid] = installed[sid]
                else:
                    published.pop(sid, None)
                self._ack_direct(acknowledge, installed, published)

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
