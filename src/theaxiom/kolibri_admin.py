"""Admin-facing generic native Kolibri orchestration; disabled unless configured."""
from contextlib import contextmanager
from dataclasses import asdict
import fcntl
import hashlib
import os
from pathlib import Path
import tempfile
import threading

from . import kolibri_jobs, kolibri_native as native, kolibri_publication, kolibri_lifecycle
from .kolibri_direct_jobs import DirectJobs
from . import acquisition_queue, kolibri_scope as scope, pdf_source, storage_settings, update_check_store, zim_jobs

LOCK = threading.RLock()
_INSTANCE = None
_PREVIEWS = threading.RLock()


def configured():
    global _INSTANCE
    registry = kolibri_publication.configured_registry()
    executable = os.environ.get("THEAXIOM_KOLIBRI_EXECUTABLE")
    home = os.environ.get("THEAXIOM_KOLIBRI_HOME")
    if not registry or not executable or not home:
        return None
    executable, home = Path(executable), Path(home)
    if (not executable.is_absolute() or not home.is_absolute() or not executable.is_file()
            or registry.database != home/"db.sqlite3"):
        return None
    settings = storage_settings.load_settings()
    if not settings["storage_root"]:
        return None
    root = Path(settings["storage_root"])/"library"/"kolibri"
    identity = (str(root), settings["storage_source"], settings["storage_mount"])
    with LOCK:
        if _INSTANCE is not None:
            previous, manager = _INSTANCE
            if previous == identity:
                return manager
            if manager.active or any(any(manager.read(path.stem).get(key) for key in ("installed", "partial", "legacy_packages", "native_pending")) for path in manager.state.glob("*.json")):
                raise ValueError("Existing Kolibri content must be resolved before changing storage")
        def guard(required):
            if storage_settings.load_settings() != settings:
                raise ValueError("Configured storage changed")
            with pdf_source._directory("library", writing=True, format_name="kolibri") as (fd, mount, minimum):
                capacity = os.fstatvfs(fd)
                if capacity.f_bavail*capacity.f_frsize < minimum+required:
                    raise ValueError("Insufficient configured storage capacity")
        manager = DirectJobs(registry.root/"jobs", root/"packages", registry, executable, home, guard)
        _INSTANCE = identity, manager
        return manager


def channel(record):
    config = record["configuration"]
    if config.get("format") != "kolibri":
        raise ValueError("Not an educational source")
    return scope._id(config.get("kolibri_channel_id"))


def _preview_path(manager, cid, base):
    publisher = hashlib.sha256(native.validate_base(base).encode()).hexdigest()[:24]
    return manager.registry.root/"previews"/(scope._id(cid)+"-"+publisher+".sqlite3")


@contextmanager
def _preview_lock(manager, cid, base):
    path = _preview_path(manager, cid, base)
    with _PREVIEWS:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with os.fdopen(os.open(path.with_suffix(".lock"), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600), "wb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield path


def refresh(manager, record):
    cid = channel(record)
    with _preview_lock(manager, cid, native.source_base(record["configuration"])) as path:
        with tempfile.TemporaryDirectory(dir=path.parent) as folder:
            temp = Path(folder)/"preview.sqlite3"
            item, digest, size = native.fetch_metadata(cid, temp, base_url=native.source_base(record["configuration"]))
            os.replace(temp, path)
        return {"channel": asdict(item), "metadata_sha256": digest, "metadata_bytes": size,
                "children": [asdict(child) for child in scope.children(path, cid)]}


def browse(manager, record, parent=None):
    cid = channel(record)
    with _preview_lock(manager, cid, native.source_base(record["configuration"])) as path:
        item = scope.inspect_channel(path, cid)
        return {"channel": asdict(item), "children": [asdict(child) for child in scope.children(path, cid, parent)]}


def selection(manager, record, nodes, allow_full=False):
    cid = channel(record)
    with _preview_lock(manager, cid, native.source_base(record["configuration"])) as path:
        plan = scope.plan_scope(path, cid, nodes, allow_full=allow_full)
        with path.open("rb") as stream:
            value = hashlib.sha256()
            while block := stream.read(1024*1024):
                value.update(block)
            digest = value.hexdigest()
        selected = native.Selection(cid, tuple(plan.selected_nodes), plan.channel.version, digest,
                                    plan.total_bytes, allow_full, native.source_base(record["configuration"]))
        sid = record["source_id"]
        installed = manager.read(sid).get("installed")
        current = manager._selection(installed).media_bytes if installed else 0
        metadata_bytes = path.stat().st_size
        metadata_reuse = bool(installed and manager._selection(installed).metadata_sha256 == digest)
        if isinstance(manager, DirectJobs):
            delta = kolibri_lifecycle.plan_delta(path, selected, manager.registry, manager.content_root, check_files=False)
            reusable = delta.reusable_bytes
            network = delta.network_bytes+(0 if metadata_reuse else metadata_bytes)
            staging = metadata_bytes
            additional = delta.network_bytes+metadata_bytes
        else:
            reusable = native.reusable_size(plan, native.reusable_records(
                manager._package(sid, installed), installed["manifest_sha256"])) if installed else 0
            network = plan.total_bytes-reusable+(0 if metadata_reuse else metadata_bytes)
            staging = plan.total_bytes+metadata_bytes
            additional = staging
        return selected, {"total_bytes": plan.total_bytes, "resources": plan.resource_count,
                          "installed_bytes": current, "net_change_bytes": plan.total_bytes-current,
                          "reusable_bytes": reusable, "network_estimate_bytes": network,
                          "staging_bytes": staging, "additional_storage_bytes": additional,
                          "direct_lifecycle": isinstance(manager, DirectJobs),
                          "licenses": list(plan.licenses), "missing_license_count": plan.missing_license_count,
                          "version": plan.channel.version, "metadata_sha256": digest}


def status(manager, record):
    if manager is None:
        return {"configured": False, "active": False}
    sid = record["source_id"]
    job = manager.read(sid)
    installed = job.get("installed")
    published = manager.registry.acknowledged().get(sid)
    selection = installed.get("selection") if installed else None
    if selection and selection["channel_id"] != channel(record):
        return {"configured": True, "error": "Installed channel does not match profile"}
    transfer = {key: job[key] for key in ("state", "active", "downloaded_bytes", "expected_bytes",
                "sampled_at", "speed_bytes_per_second", "detail", "phase", "reused_bytes", "network_bytes", "resources", "transfer_started_at") if key in job}
    transfer.pop("speed_bytes_per_second", None)
    transfer.update(zim_jobs.current_transfer(job))
    return {"configured": True, "active": sid in manager.active,
            "publication_phase": manager.publication_phase.get(sid),
            "publication_progress": manager.publication_snapshot(sid),
            "recovery_pending": manager.registry.pending.exists() or bool(job.get("native_pending"))
                or job.get("native_visibility_pending") is not None or bool(job.get("native_delete_pending")),
            "direct_lifecycle": isinstance(manager, DirectJobs),
            "retained_legacy_packages": len(job.get("legacy_packages", [])),
            "installed": selection, "published": bool(published),
            "reviewed": bool(job.get("reviewed")),
            "partial": bool(job.get("partial")),
            "partial_update": bool((job.get("partial") or {}).get("update")),
            "candidate": bool(job.get("candidate")),
            "previous": bool(job.get("previous")) and not isinstance(manager, DirectJobs),
            "candidate_digest": (job.get("candidate") or {}).get("manifest_sha256"),
            "installed_digest": (installed or {}).get("manifest_sha256"),
            "job": transfer}


def start_download(manager, record, selected, *, update=False, edit_topics=False, publish_once=False):
    if publish_once and (not update or edit_topics or isinstance(manager, DirectJobs)):
        raise ValueError("One-time publication requires a staged educational update")
    sid = record["source_id"]
    def worker():
        try:
            token = manager.download(sid, selected, update=update, edit_topics=edit_topics, reserved=True)
            if publish_once and token:
                manager.switch(sid, expected_token=token)
        except (OSError, ValueError, RuntimeError):
            # The private job ledger records terminal failures.
            pass
        finally:
            lease.__exit__(None, None, None)
    with manager.lock:
        if sid in manager.active or (isinstance(manager, DirectJobs) and manager.active):
            raise ValueError("Educational source is busy")
        job = manager.read(sid)
        if update:
            if (not job.get("installed") or job.get("candidate") or
                    (job.get("previous") and not edit_topics and not isinstance(manager, DirectJobs))):
                raise ValueError("Resolve installed, staged or rollback content first")
            old = manager._selection(job["installed"])
            manager.validate_replacement(old, selected, edit_topics)
        elif job.get("installed"):
            raise ValueError("Educational content already installed")
        partial = job.get("partial")
        if partial and (manager._selection(partial) != selected or partial.get("update") != update):
            raise ValueError("Delete the interrupted package before changing its selection")
        settings = storage_settings.load_settings()
        def available():
            with pdf_source._directory("library", writing=True, format_name="kolibri") as (fd, _, minimum):
                capacity = os.fstatvfs(fd)
                return capacity.f_bavail * capacity.f_frsize - minimum
        lease = acquisition_queue.direct_acquisition(
            sid, selected.media_bytes + scope.MAX_DATABASE_BYTES, available, settings)
        lease.__enter__()
        manager.active.add(sid)
        thread = threading.Thread(target=worker, daemon=True, name="kolibri-"+sid)
        try:
            thread.start()
        except BaseException:
            manager.active.remove(sid)
            lease.__exit__(None, None, None)
            raise


def check_update(manager, record):
    """Metadata-only check, bound to the installed exact scope and manifest."""
    if manager is None:
        return None
    sid = record["source_id"]
    artifact = manager.read(sid).get("installed")
    if not artifact:
        return None
    old = manager._selection(artifact)
    refreshed = refresh(manager, record)
    item = refreshed["channel"]
    result = {"installed_edition": str(old.version)}
    if item["version"] > old.version:
        try:
            selected, review = selection(manager, record, list(old.nodes), old.allow_full)
            if review["missing_license_count"]:
                raise ValueError("Resource license metadata incomplete")
            result.update(state="update_available", candidate_edition=str(selected.version),
                candidate_sha256=review["metadata_sha256"], candidate_bytes=review["total_bytes"],
                candidate_url=native.metadata_url(old.channel_id, selected.version, base_url=selected.base_url),
                evidence="Publisher channel has a newer version for the installed scope.")
        except (OSError, ValueError):
            result.update(state="unable_to_determine", evidence="Installed topic scope could not be preserved.")
    else:
        result.update(state="up_to_date" if item["version"] == old.version else "older_candidate",
                      evidence="Compared the current official channel version.")
    update_check_store.save(sid, artifact["manifest_sha256"], result)
    return result
