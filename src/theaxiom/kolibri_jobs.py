"""Private job ledger and lifecycle coordinator for verified native packages.

Native artifacts are kept outside the public runtime until explicitly
published. Every native mutation runs under the publication registry's
fail-closed transaction. The caller supplies validated storage and runtime
paths; no production installation or service startup is performed here.
"""
from contextlib import contextmanager
from dataclasses import asdict
import json
import logging
import os
import sqlite3
from pathlib import Path
import secrets
import stat
import shutil
import subprocess
import tempfile
import threading
import time

from . import acquisition_queue, catalog_store, kolibri_native as native, kolibri_scope as scope, kolibri_publication, job_logging, source_activity


class Jobs:
    def __init__(self, state, packages, registry, executable, home, guard=lambda n: None,
                 runner=subprocess.run):
        self.state = Path(state)
        self.packages = Path(packages)
        self.registry = registry
        self.executable = Path(executable)
        self.home = Path(home)
        self.guard = guard
        self.runner = runner
        self.lock = threading.RLock()
        self._ledger_lock = threading.RLock()
        self._download_samples = {}
        self._resources = {}
        self.active = set()
        self.reservations = {}
        self.publication_phase = {}
        self._publication_progress = {}
        self._publication_process = {}
        self._diagnostics = {}

    def _path(self, sid):
        catalog_store.CatalogStore._validate_id(sid)
        return self.state / (sid + ".json")

    def read(self, sid):
        with self.lock:
            try:
                data = json.loads(self._path(sid).read_text())
            except FileNotFoundError:
                return {}
            if data.get("source_id") != sid:
                raise ValueError("Invalid educational job identity")
            if data.get("state") == "downloading" and sid not in self.active:
                data = dict(data, state="interrupted", active=False)
            elif data.get("state") in {"downloading", "verifying"} and sid in self.active:
                data.update(self._download_samples.get(sid, {}))
            if self._resources.get(sid):
                data["resources"] = [dict(index=index, downloaded_bytes=value[0], expected_bytes=value[1])
                                     for index, value in sorted(self._resources[sid].items())]
            return data

    def _write(self, sid, data):
        self.state.mkdir(mode=0o700, parents=True, exist_ok=True)
        # Atomic replacement allows readers to see the previous complete ledger
        # while a slow fsync is in progress. Do not hold the status lock here.
        with self._ledger_lock:
            fd, path = tempfile.mkstemp(dir=self.state, prefix=".kolibri-")
            try:
                with os.fdopen(fd, "w") as stream:
                    json.dump(dict(data, source_id=sid), stream, sort_keys=True)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(path, self._path(sid))
                fd = os.open(self.state, os.O_DIRECTORY)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
            finally:
                Path(path).unlink(missing_ok=True)

    def _journal_update(self, sid, action, old, new, *, outcome="completed", key=None):
        # Versions are the reviewed selection versions, not mutable catalog titles.
        try:
            source_activity.record(sid, action, outcome=outcome, key=key,
                                   old_edition=str(old.version) if old is not None else None, new_edition=str(new.version))
        except (OSError, sqlite3.Error):
            logging.getLogger(__name__).warning("Could not journal educational update")

    def _package(self, sid, artifact):
        catalog_store.CatalogStore._validate_id(sid)
        token = artifact["token"]
        scope._id(token)
        base = self.packages
        for path in (base, base/sid):
            try:
                info = path.lstat()
            except FileNotFoundError:
                continue
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid():
                raise ValueError("Native package parent is not an owned directory")
        return base / sid / token

    def _selection(self, artifact):
        fields = dict(artifact["selection"])
        fields["nodes"] = tuple(fields["nodes"])
        return native.Selection(**fields)

    def verify(self, sid, artifact, *, capture=False):
        self.guard(0)
        args = (self._package(sid, artifact), self._selection(artifact), artifact["manifest_sha256"])
        options = {"capture": True} if capture else {}
        if sid not in self.publication_phase:
            return native.verify(*args, **options)
        label = self.publication_phase[sid]

        def scan(done, total):
            if done == 0:
                self._phase(sid, label + " — checking file tree")
            self._publication_sample(sid, done, total, unit="files")

        def hashed(done, total):
            if done == 0:
                self._phase(sid, label)
            self._publication_bytes(sid, done, total)

        return native.verify(*args, progress=hashed, scan_progress=scan, **options)

    def _recheck(self, sid, artifact, receipt):
        self.guard(0)
        self._phase(sid, "Checking verified package identity")
        native.recheck(self._package(sid, artifact), self._selection(artifact),
                       artifact["manifest_sha256"], receipt,
                       progress=lambda done, total: self._publication_sample(sid, done, total, unit="files"))

    def _phase(self, sid, label):
        with self.lock:
            if sid not in self.active:
                return
            now = time.monotonic()
            previous = self._publication_progress.get(sid, {})
            timings = dict(previous.get("phase_timings", {}))
            if previous:
                prior = previous["phase"]
                timings[prior] = timings.get(prior, 0) + max(0, now-previous["phase_started"])
            if sid in self._diagnostics:
                self._diagnostics[sid].progress(label.replace(' ', '-').lower())
            self.publication_phase[sid] = label
            self._publication_progress[sid] = dict(state="active", phase=label, phase_timings=timings,
                started=previous.get("started", now), phase_started=now,
                last_progress=None, bytes_read=None, total_bytes=None,
                files_checked=None, total_files=None, native_done=None, native_total=None, sampled=now)

    def _publication_bytes(self, sid, done, total):
        self._publication_sample(sid, done, total, unit="bytes")

    def _publication_sample(self, sid, done, total, *, unit):
        now = time.monotonic()
        done_key, total_key = {"bytes": ("bytes_read", "total_bytes"), "files": ("files_checked", "total_files"), "native": ("native_done", "native_total")}[unit]
        with self.lock:
            progress = self._publication_progress.get(sid)
            if not progress or progress["state"] != "active":
                return
            previous = progress[done_key]
            if previous == done and progress[total_key] == total:
                return
            if previous is not None and done != total and now-progress["sampled"] < .25:
                return
            if sid in self._diagnostics:
                self._diagnostics[sid].progress(progress["phase"].replace(" ", "-").lower(), done, total)
            progress.update({done_key: done, total_key: total, "sampled": now})
            if done > (previous or 0):
                progress["last_progress"] = now

    def publication_snapshot(self, sid):
        with self.lock:
            progress = self._publication_progress.get(sid)
            if not progress:
                return None
            end = progress.get("finished", time.monotonic())
            done, total = progress["bytes_read"], progress["total_bytes"]
            age = None if progress["last_progress"] is None else max(0, end-progress["last_progress"])
            phase_elapsed = max(0, end-progress["phase_started"])
            rate = done / phase_elapsed if done and phase_elapsed > 0 else None
            native_done, native_total = progress["native_done"], progress["native_total"]
            native_eta = None
            native_rate = None
            if (progress["phase"] in {"Copying selected resources", "Downloading selected native resources"} and native_done
                    and native_total is not None and phase_elapsed > 0 and age is not None and age < 30):
                native_rate = native_done/phase_elapsed
                native_eta = (native_total-native_done)/native_rate
            process = self._publication_process.get(sid)
            return dict(state=progress["state"], phase=progress["phase"],
                elapsed_seconds=max(0, end-progress["started"]), phase_elapsed_seconds=phase_elapsed,
                bytes_read=done, total_bytes=total, files_checked=progress["files_checked"],
                total_files=progress["total_files"], native_done=native_done, native_total=native_total, native_eta_seconds=native_eta, native_speed_bytes_per_second=native_rate, last_progress_age_seconds=age,
                speed_bytes_per_second=rate, eta_seconds=(total-done)/rate if rate and total is not None else None,
                native_process_running=process.poll() is None if process is not None else None,
                phase_timings={**progress["phase_timings"], progress["phase"]:
                    progress["phase_timings"].get(progress["phase"], 0)+phase_elapsed},
                detail=progress.get("detail"))

    def _publication_command(self, sid, command, env):
        if self.runner is not subprocess.run or sid not in self.publication_phase:
            self.runner(command, env=env, check=True, timeout=3600)
            return
        if command[2] == "importcontent":
            with tempfile.TemporaryDirectory(prefix="axiom-native-progress-") as temporary:
                path = Path(temporary) / "progress.json"
                wrapper = Path(__file__).with_name("kolibri_import_progress.py")
                instrumented = [str(Path(command[0]).with_name("python")), str(wrapper), *command[1:]]
                child_env = dict(env, AXIOM_NATIVE_PROGRESS_FILE=str(path))
                if "network" in command:
                    child_env["AXIOM_NATIVE_PUBLISHER_BASE"] = command[command.index("--baseurl")+1]
                self._wait_publication(sid, instrumented, child_env, path)
        else:
            self._wait_publication(sid, command, env)

    def _native_sample(self, sid, path):
        try:
            sample = json.loads(path.read_text())
            phase = sample["phase"]
            label = {"preparing": "Preparing selected lessons", "copying": "Copying selected resources", "downloading": "Downloading selected native resources",
                     "annotating": "Annotating imported lessons"}[phase]
            done, total = sample["done"], sample["total"]
            if done is not None and not (type(done) in (int, float) and type(total) in (int, float)
                                         and 0 <= done <= total and (total > 0 or phase in {"downloading", "copying"})):
                return
        except (OSError, ValueError, KeyError, TypeError):
            return
        network_done, network_total = sample.get("transfer_done"), sample.get("transfer_total")
        if (type(network_done) in (int, float) and type(network_total) in (int, float)
                and 0 <= network_done <= network_total):
            with self.lock:
                self._download_samples.setdefault(sid, {}).update(
                    network_bytes=int(network_done), expected_bytes=int(network_total),
                    downloaded_bytes=int(network_done))
        if self.publication_phase.get(sid) != label:
            self._phase(sid, label)
        if done is not None:
            self._publication_sample(sid, done, total, unit="native")

    def _wait_publication(self, sid, command, env, path=None):
        # Poll a constant-size private progress record, never the storage tree.
        with subprocess.Popen(command, env=env) as process:
            with self.lock:
                self._publication_process[sid] = process
            timeout = 24*3600 if "network" in command and "importcontent" in command else 3600
            deadline = time.monotonic() + timeout
            try:
                while True:
                    stopped = getattr(self, "_native_stops", {}).get(sid)
                    if stopped is not None and stopped():
                        raise acquisition_queue.Cancelled()
                    if path is not None:
                        self._native_sample(sid, path)
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise subprocess.TimeoutExpired(command, timeout)
                    try:
                        code = process.wait(timeout=min(.5, remaining))
                    except subprocess.TimeoutExpired:
                        continue
                    if path is not None:
                        self._native_sample(sid, path)
                    if code:
                        raise subprocess.CalledProcessError(code, command)
                    break
            except BaseException:
                if process.poll() is None:
                    process.kill()
                    process.wait()
                raise
            finally:
                with self.lock:
                    self._publication_process.pop(sid, None)

    @contextmanager
    def _operation(self, sid, *, reserved=False):
        with self.lock:
            if not reserved:
                if sid in self.active:
                    raise ValueError("Educational source is busy")
                self.active.add(sid)
            elif sid not in self.active:
                raise ValueError("Educational reservation missing")
            self._publication_progress.pop(sid, None)
            diagnostic = self._diagnostics[sid] = job_logging.JobLog(sid, secrets.token_hex(16), "kolibri")
            diagnostic.progress("preparation")
        failure = None
        try:
            yield
        except BaseException as exc:
            failure = str(exc)[:300] or type(exc).__name__
            if not isinstance(exc, acquisition_queue.Cancelled):
                diagnostic.failure(exc)
            raise
        finally:
            with self.lock:
                diagnostic.finish("failed" if failure is not None else "completed")
                self._diagnostics.pop(sid, None)
                self.publication_phase.pop(sid, None)
                progress = self._publication_progress.get(sid)
                if progress is not None:
                    progress.update(state="failed" if failure is not None else "completed",
                                    finished=time.monotonic(), detail=failure)
                self.active.remove(sid)
                self.reservations.pop(sid, None)
                self._download_samples.pop(sid, None)
                self._resources.pop(sid, None)

    def validate_replacement(self, old, selected, edit_topics):
        if old.channel_id != selected.channel_id or old.base_url != selected.base_url:
            raise ValueError("Channel or publisher changed")
        if edit_topics:
            if selected.version < old.version or set(old.nodes) == set(selected.nodes):
                raise ValueError("Choose a different topic selection")
        elif (selected.nodes != old.nodes or selected.allow_full != old.allow_full
                or selected.version <= old.version):
            raise ValueError("Updates must preserve the installed selection and advance its version")

    def download(self, sid, selection, *, update=False, edit_topics=False, reserved=False, stop=lambda: False):
        """Run a bounded explicit selection; candidate never changes live content."""
        with self._operation(sid, reserved=reserved):
            job = self.read(sid)
            if update:
                old = self._selection(job["installed"])
                self.validate_replacement(old, selection, edit_topics)
                if job.get("candidate") or (job.get("previous") and not edit_topics):
                    raise ValueError("Resolve existing staged or rollback package first")
            elif job.get("installed"):
                raise ValueError("Educational content already installed")
            partial = job.get("partial")
            if partial:
                if self._selection(partial) != selection or partial.get("update") != update:
                    raise ValueError("Delete the interrupted package before changing its selection")
                artifact = {"selection": asdict(selection), "token": partial["token"]}
            else:
                artifact = {"selection": asdict(selection), "token": secrets.token_hex(16)}
            target = self._package(sid, artifact)
            with self.lock:
                required = selection.media_bytes + scope.MAX_DATABASE_BYTES
                self.guard((0 if partial else required) + sum(self.reservations.values()))
                self.reservations[sid] = required
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            job = dict(job, state="downloading", active=True, speed_bytes_per_second=0,
                       downloaded_bytes=0, expected_bytes=selection.media_bytes, detail="",
                       phase="Preparing download", transfer_started_at=time.time(), sampled_at=time.time(), reused_bytes=0, network_bytes=0,
                       partial=dict(artifact, update=update, edit_topics=edit_topics))
            self._write(sid, job)
            started = time.monotonic()
            last = 0
            checkpoint = 0
            baseline = None
            transfer_counts = dict(reused_bytes=0, network_bytes=0)

            def resource(index, received, total):
                # Worker ordinals avoid exposing paths or incorrectly attributing
                # a shared resource to a single lesson.
                with self.lock:
                    resources = self._resources.setdefault(sid, {})
                    if received is None:
                        resources.pop(index, None)
                    else:
                        resources[index] = (received, total)

            def transfers(reused, network):
                transfer_counts.update(reused_bytes=reused, network_bytes=network)
                with self.lock:
                    self._download_samples.setdefault(sid, {}).update(transfer_counts)

            def phase(label):
                with self.lock:
                    self._download_samples.setdefault(sid, {})["phase"] = label

            def progress(done, total):
                nonlocal last, checkpoint, baseline, started
                now = time.monotonic()
                self._diagnostics[sid].progress("download", done, total)
                if baseline is None:
                    baseline = done
                    started = now
                if now-last < .5 and done != total:
                    return
                last = now
                sample = dict(downloaded_bytes=done, expected_bytes=total, phase="Downloading resources", **transfer_counts,
                    sampled_at=time.time(), speed_bytes_per_second=(done-baseline)/max(now-started, .1))
                with self.lock:
                    self._download_samples[sid] = sample
                # Resume re-verifies files on disk, not the byte counter. Keep
                # durable checkpoints without fsync on every browser sample.
                if now-checkpoint >= 5 or done == total:
                    checkpoint = now
                    self._write(sid, dict(job, **sample))

            def checked_guard(required):
                if stop():
                    raise acquisition_queue.Cancelled()
                self.guard(required)

            try:
                artifact["manifest_sha256"] = native.acquire(target, selection,
                    progress=progress, guard=checked_guard, stop=stop, resume=bool(partial), phase=phase,
                    reuse=(self._package(sid, job["installed"]), job["installed"]["manifest_sha256"]) if update else None,
                    transfer=transfers, resource=resource)
                # Acquisition can take substantial time to verify after all
                # network bytes are received. Distinguish it from transfer.
                with self.lock:
                    self._download_samples[sid] = dict(state="verifying", phase="Verifying downloaded package",
                        downloaded_bytes=selection.media_bytes, expected_bytes=selection.media_bytes,
                        speed_bytes_per_second=0, sampled_at=time.time(), **transfer_counts)
                self.verify(sid, artifact)
                job.pop("reviewed", None)
                job.pop("partial", None)
                self._write(sid, dict(job, state="completed", verified=True, active=False,
                    downloaded_bytes=selection.media_bytes, speed_bytes_per_second=0, phase="", **transfer_counts,
                    **{"candidate" if update else "installed": artifact}))
                if update:
                    self._journal_update(sid, "staged", old, selection,
                        key=source_activity.event_id("kolibri-stage", sid, artifact["token"]))
                else:
                    self._journal_update(sid, "downloaded", None, selection,
                        key=source_activity.event_id("kolibri-install", sid, artifact["token"]))
                return artifact["token"]
            except BaseException as exc:
                # Retain recovery identity; incomplete packages are never published.
                job = self.read(sid)
                cancelled = isinstance(exc, acquisition_queue.Cancelled)
                self._write(sid, dict(job, state="cancelled" if cancelled else "failed", active=False, detail=str(exc)[:300], **transfer_counts))
                if update:
                    self._journal_update(sid, "update_cancelled" if cancelled else "update_failed",
                                         old, selection, outcome="cancelled" if cancelled else "failed")
                raise

    def save_reviewed(self, sid, selection):
        with self._operation(sid):
            job = self.read(sid)
            if job.get("installed"):
                raise ValueError("Educational content already installed")
            self._write(sid, dict(job, reviewed=asdict(selection)))

    def reviewed(self, sid):
        job = self.read(sid)
        if job.get("installed") or not job.get("reviewed"):
            raise ValueError("Review the educational topic selection first")
        return self._selection({"selection": job["reviewed"]})

    def _manage(self, *args, sid=None):
        env = dict(os.environ, KOLIBRI_HOME=str(self.home))
        self._publication_command(sid, [str(self.executable), "manage", *args], env)

    def _import(self, sid, artifact, receipt=None):
        # Normal publication holds the source reservation and has freshly
        # verified this exact package. Recovery deliberately keeps the full
        # re-verification of every package immediately before import.
        with self.lock:
            self.guard(self._selection(artifact).media_bytes + scope.MAX_DATABASE_BYTES + sum(self.reservations.values()))
        if receipt is None:
            self._phase(sid, "Verifying selected files")
            self.verify(sid, artifact)
        else:
            self._recheck(sid, artifact, receipt)
        env = dict(os.environ, KOLIBRI_HOME=str(self.home))
        selection = self._selection(artifact)
        for command in native.import_commands(self.executable, self._package(sid, artifact), selection):
            self._phase(sid, "Importing channel metadata" if command[2] == "importchannel" else "Importing selected lessons")
            self._publication_command(sid, command, env)
        database = native._database(self._package(sid, artifact), selection.channel_id)
        self._phase(sid, "Checking imported lessons")
        kolibri_publication.verify_live_scope(self.registry, database, selection)

    def _identity(self, artifact):
        selection = self._selection(artifact)
        return {"channel_id": selection.channel_id, "version": selection.version,
                "manifest_sha256": artifact["manifest_sha256"]}

    def _acknowledge(self, callback, published):
        # A shared content checksum can influence native availability in
        # another channel. Recheck every live reviewed scope before reopening.
        for sid, identity in published.items():
            job = self.read(sid)
            artifact = next((job.get(key) for key in ("installed", "candidate", "previous")
                             if job.get(key) and self._identity(job[key]) == identity), None)
            if artifact is None:
                raise ValueError("Published native package is not in the trusted ledger")
            selected = self._selection(artifact)
            database = native._database(self._package(sid, artifact), selected.channel_id)
            kolibri_publication.verify_live_scope(self.registry, database, selected)
        callback(published)

    def publish(self, sid, enabled):
        with self._operation(sid):
            job = self.read(sid)
            artifact = job.get("installed")
            if not artifact:
                raise ValueError("Verified educational content required")
            if enabled:
                self._phase(sid, "Verifying installed package")
                receipt = self.verify(sid, artifact, capture=True)
            self._phase(sid, "Waiting for publication transaction")
            with self.registry.transaction() as acknowledge:
                published = self.registry.read()
                if enabled:
                    if sid in published:
                        self._phase(sid, "Acknowledging publication")
                        self._acknowledge(acknowledge, published)
                        return
                    identity = self._identity(artifact)
                    if any(r["channel_id"] == identity["channel_id"] for r in published.values()):
                        raise ValueError("Channel already published under another source")
                    self._import(sid, artifact, receipt)
                    published[sid] = identity
                elif sid in published:
                    self._phase(sid, "Removing published channel")
                    self._manage("deletechannel", published.pop(sid)["channel_id"], sid=sid)
                self._phase(sid, "Acknowledging publication")
                self._acknowledge(acknowledge, published)

    def switch(self, sid, *, rollback=False, expected_token=None):
        """Promote or roll back the selected artifact without replacing learner DBs."""
        with self._operation(sid):
            job = self.read(sid)
            if rollback and (job.get("candidate") or job.get("partial")):
                raise ValueError("Resolve the staged selection before rollback")
            superseded = job.get("previous") if not rollback else None
            key = "previous" if rollback else "candidate"
            artifact = job.get(key)
            old = job.get("installed")
            if not artifact or not old:
                raise ValueError("No verified educational replacement")
            if expected_token is not None and artifact["token"] != expected_token:
                raise ValueError("Downloaded educational replacement changed before publication")
            # Preserve full rollback validation, but hash the target last to
            # minimize the interval between its verification and native import.
            self._phase(sid, "Verifying installed package")
            self.verify(sid, old)
            self._phase(sid, "Verifying rollback package" if rollback else "Verifying staged package")
            receipt = self.verify(sid, artifact, capture=True)
            self._phase(sid, "Waiting for publication transaction")
            with self.registry.transaction() as acknowledge:
                published = self.registry.read()
                if sid in published:
                    self._phase(sid, "Removing previous native channel")
                    self._manage("deletechannel", published[sid]["channel_id"], sid=sid)
                    self._import(sid, artifact, receipt)
                    published[sid] = self._identity(artifact)
                else:
                    self._recheck(sid, artifact, receipt)
                job.pop(key)
                job["installed"] = artifact
                job["candidate" if rollback else "previous"] = old
                self._phase(sid, "Acknowledging publication")
                self._write(sid, job)
                self._acknowledge(acknowledge, published)

            self._journal_update(sid, "rolled_back" if rollback else "updated",
                                 self._selection(old), self._selection(artifact))
            # Only a successful promotion supersedes the older rollback package.
            if superseded and superseded["token"] not in (artifact["token"], old["token"]):
                self._phase(sid, "Cleaning up superseded rollback package")
                self.guard(0)
                shutil.rmtree(self._package(sid, superseded))

    def delete(self, sid, *, staged=False):
        with self._operation(sid):
            job = self.read(sid)
            if self.registry.pending.exists():
                raise ValueError("Resolve pending publication before deleting files")
            if not staged and sid in self.registry.read():
                raise ValueError("Unpublish educational content before deleting")
            self.guard(0)
            fields = ("candidate", "previous") if staged else ("installed", "candidate", "previous")
            if staged and (job.get("candidate") or job.get("partial")):
                fields = ("candidate",)
            for field in fields:
                artifact = job.get(field)
                if artifact:
                    self.verify(sid, artifact)
                    shutil.rmtree(self._package(sid, artifact))
                    job.pop(field)
            partial = job.get("partial")
            if partial and (not staged or partial.get("update")):
                target = self._package(sid, partial)
                if target.is_symlink():
                    raise ValueError("Invalid interrupted package directory")
                if target.exists():
                    shutil.rmtree(target)
                job.pop("partial")
            self._write(sid, job if staged else {})


    def recover(self):
        """Reconstruct prior acknowledged publication from verified private packages.

        This is an explicit operator action, not an implicit retry. Learner
        databases are retained. Any failure keeps both public routes closed.
        """
        with self.lock:
            if self.active:
                raise ValueError("Wait for educational jobs before recovery")
            with self.registry.transaction(recover=True) as acknowledge:
                desired = self.registry.read()
                restored = {}
                for sid, identity in desired.items():
                    job = self.read(sid)
                    match = next((key for key in ("installed", "candidate", "previous")
                                  if job.get(key) and self._identity(job[key]) == identity), None)
                    if match is None:
                        raise ValueError("Prior acknowledged package is missing")
                    artifact = job[match]
                    self.verify(sid, artifact)
                    restored[sid] = (job, match, artifact)
                with self.registry._database() as conn:
                    actual = [scope._id(row[0]) for row in conn.execute(
                        "SELECT id FROM content_channelmetadata LIMIT 101")]
                for cid in actual:
                    self._manage("deletechannel", cid)
                for sid, (job, match, artifact) in restored.items():
                    self._import(sid, artifact)
                    if match != "installed":
                        previous = job.pop(match)
                        job[match] = job["installed"]
                        job["installed"] = previous
                        self._write(sid, job)
                self._acknowledge(acknowledge, desired)
