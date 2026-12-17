#!/usr/bin/env python3
"""Offline library admin API and trusted-LAN development server."""

from __future__ import annotations

import hashlib
import json
import logging
from functools import lru_cache
from io import BytesIO
from itertools import groupby
import importlib
import os
import re
import sqlite3
import subprocess
import threading
import time
from contextlib import ExitStack, nullcontext
from dataclasses import asdict
from datetime import datetime
from urllib.parse import parse_qs, urlsplit, unquote
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader

storage_settings = importlib.import_module(
    f"{__package__}.storage_settings" if __package__ else "storage_settings"
)

acquisition_queue = importlib.import_module(
    f"{__package__}.acquisition_queue" if __package__ else "theaxiom.acquisition_queue"
)
storage = importlib.import_module(f"{__package__}.storage" if __package__ else "theaxiom.storage")
catalog_store = importlib.import_module(f"{__package__}.catalog_store" if __package__ else "theaxiom.catalog_store")
source_catalog = importlib.import_module(f"{__package__}.source_catalog" if __package__ else "theaxiom.source_catalog")
source_rights = importlib.import_module(f"{__package__}.source_rights" if __package__ else "theaxiom.source_rights")

security = importlib.import_module(f"{__package__}.admin_security" if __package__ else "theaxiom.admin_security")
admin_sessions = importlib.import_module(f"{__package__}.admin_sessions" if __package__ else "theaxiom.admin_sessions")
source_activity = importlib.import_module("theaxiom.source_activity")
publication = importlib.import_module(f"{__package__}.publication" if __package__ else "theaxiom.publication")
pdf_source = importlib.import_module(f"{__package__}.pdf_source" if __package__ else "theaxiom.pdf_source")
epub_source = importlib.import_module(f"{__package__}.epub_source" if __package__ else "theaxiom.epub_source")
pdf_language = importlib.import_module(f"{__package__}.pdf_language" if __package__ else "theaxiom.pdf_language")
pdf_transport = importlib.import_module(f"{__package__}.pdf_transport" if __package__ else "theaxiom.pdf_transport")
document_capability = importlib.import_module(f"{__package__}.document_capability" if __package__ else "theaxiom.document_capability")
document_origin_evidence = importlib.import_module(f"{__package__}.document_origin_evidence" if __package__ else "theaxiom.document_origin_evidence")
document_update_discovery = importlib.import_module(f"{__package__}.document_update_discovery" if __package__ else "theaxiom.document_update_discovery")
document_replacement = importlib.import_module(f"{__package__}.document_replacement" if __package__ else "theaxiom.document_replacement")
acquisition_progress = importlib.import_module(f"{__package__ or 'theaxiom'}.acquisition_progress")
zim_jobs = importlib.import_module(f"{__package__}.zim_jobs" if __package__ else "theaxiom.zim_jobs")
pmtiles_source = importlib.import_module(f"{__package__ or 'theaxiom'}.pmtiles_source")
tnm_catalog = importlib.import_module(f"{__package__ or 'theaxiom'}.tnm_catalog")
kolibri_admin = importlib.import_module(f"{__package__ or 'theaxiom'}.kolibri_admin")
kolibri_publication = importlib.import_module(f"{__package__ or 'theaxiom'}.kolibri_publication")
structured_update_discovery = importlib.import_module(f"{__package__ or 'theaxiom'}.structured_update_discovery")
structured_source = importlib.import_module(f"{__package__ or 'theaxiom'}.structured_source")
zim_source = importlib.import_module(f"{__package__}.zim_source" if __package__ else "theaxiom.zim_source")
zim_catalog = importlib.import_module(f"{__package__}.zim_catalog" if __package__ else "theaxiom.zim_catalog")
zim_refresh = importlib.import_module(f"{__package__}.zim_refresh" if __package__ else "theaxiom.zim_refresh")
ENDPOINT_TEST_LOCK = threading.Lock()
ENDPOINT_TEST_NEXT = 0.0
update_discovery_config = importlib.import_module(f"{__package__}.update_discovery_config" if __package__ else "theaxiom.update_discovery_config")
update_diagnostics = importlib.import_module(f"{__package__}.update_diagnostics" if __package__ else "theaxiom.update_diagnostics")
update_check_store = importlib.import_module(f"{__package__}.update_check_store" if __package__ else "theaxiom.update_check_store")
kiwix_update_discovery = importlib.import_module(f"{__package__}.kiwix_update_discovery" if __package__ else "theaxiom.kiwix_update_discovery")
kiwix_update_scheduler = importlib.import_module(f"{__package__ or 'theaxiom'}.kiwix_update_scheduler")
update_schedule = importlib.import_module(f"{__package__ or 'theaxiom'}.update_schedule")
library_search = importlib.import_module(f"{__package__}.search" if __package__ else "theaxiom.search")
library_layout = importlib.import_module(f"{__package__ or 'theaxiom'}.library_layout")
library_selection = importlib.import_module(f"{__package__}.library_selection" if __package__ else "theaxiom.library_selection")
local_transfer = importlib.import_module(f"{__package__}.local_transfer" if __package__ else "theaxiom.local_transfer")
upstream_catalog = importlib.import_module(f"{__package__}.upstream_catalog" if __package__ else "theaxiom.upstream_catalog")
managed_catalog = importlib.import_module(f"{__package__ or 'theaxiom'}.managed_catalog")
catalog_asset = importlib.import_module(f"{__package__ or 'theaxiom'}.catalog_asset")
job_logging = importlib.import_module(f"{__package__ or 'theaxiom'}.job_logging")
BIND_HOST = "127.0.0.1"
BIND_PORT = 8080
ADMIN_TEMPLATE_DIR = Path(__file__).resolve().parents[2] / "templates"


@lru_cache(maxsize=4)
def _admin_template_environment(directory):
    # Jinja's auto_reload still checks the source file on each get_template.
    # Cache the compiled template, not rendered HTML or request/session data.
    return Environment(loader=FileSystemLoader(directory), autoescape=True)


def _timing_header(timings):
    return ", ".join(f"{name};dur={duration * 1000:.1f}" for name, duration in timings.items())


def _report_admin_timing(route, timings):
    # Only fixed stage names and durations; never log credentials, URLs,
    # filenames, source identifiers or request bodies.
    level = logging.WARNING if timings.get("total", 0) >= 10 else logging.DEBUG
    logger = logging.getLogger(__name__)
    if not logger.isEnabledFor(level):
        return
    logger.log(level, "admin_request_timing route=%s %s", route, _timing_header(timings))


PUBLIC_ICON_PATHS = {
    "/favicon.svg": ("favicon.svg", "image/svg+xml"),
    "/favicon.png": ("favicon.png", "image/png"),
    "/favicon.ico": ("favicon.ico", "image/x-icon"),
}
PUBLIC_ICON_DIR = ADMIN_TEMPLATE_DIR
ADMIN_SESSIONS = admin_sessions.Sessions()
PDFJS_ROOT = Path("/opt/pdfjs/current")
MAP_ASSET_PATHS = {"/api/map-assets/" + name: mime for name, mime in {
    "maplibre-gl.mjs": "text/javascript", "maplibre-gl-worker.mjs": "text/javascript",
    "maplibre-gl-shared.mjs": "text/javascript", "pmtiles.js": "text/javascript",
    "maplibre-gl.css": "text/css", "style.json": "application/json",
    "map-reader.mjs": "text/javascript",
}.items()}
def _map_asset_path(path):
    try:
        location = urlsplit(path)
    except ValueError:
        return None
    if (location.path in MAP_ASSET_PATHS and location.query in {"", "v=6.19.0"}
            and not location.fragment and not location.netloc and not location.scheme):
        return location.path
    return None


PDFJS_PREFIX = "/api/pdfjs/"
ZIM_READER_ROUTE = re.compile(r'/read/zim/([a-z0-9-]{1,63})\Z')
PDFJS_ASSET = re.compile(r"/api/pdfjs/(?:build|web|cmaps|standard_fonts|wasm|iccs|image_decoders|locale)/[A-Za-z0-9_./-]+\Z")

ACTION_LABELS = {"download": "Download", "redownload": "Re-download", "update": "Update"}
def _release_revision() -> str | None:
    """Return the immutable source revision loaded by this process, if known."""
    try:
        root = Path(__file__).resolve().parents[2]
        result = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--verify", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
            timeout=2,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    revision = result.stdout.strip()
    return revision if re.fullmatch(r"[0-9a-f]{40}", revision) else None


FORMAT_ADAPTERS = {"zim": "kiwix", "pmtiles": "pmtiles", "zip": "pmtiles", "pdf": "pdf", "epub": "epub", "json": "structured", "csv": "structured", "kolibri": "kolibri", "catalog": "catalog"}


def select_lifecycle(source_id, configuration):
    """Select by format first; candidate configuration never creates trust."""
    format_name = configuration.get("format")
    adapter = FORMAT_ADAPTERS.get(format_name) if isinstance(format_name, str) else None
    if adapter == "catalog":
        return dict(adapter=adapter, configuration_valid=managed_catalog.provider_for(configuration) is not None,
                    artifact=None, actions={}, acquisition_reason="Select items from the upstream catalog.")
    if adapter == "kolibri":
        try:
            kolibri_admin.native.source_base(configuration)
            valid = True
        except ValueError:
            valid = False
        return dict(adapter=adapter, configuration_valid=valid, artifact=None, actions={},
                    acquisition_reason="Select educational topics before downloading.")
    if adapter == "epub":
        artifact = None
        try:
            artifact = epub_source.pin(source_id, configuration, require_rights=False)
        except ValueError:
            pass
        return dict(adapter=adapter, configuration_valid=artifact is not None, artifact=artifact,
                    pdf_download=pdf_source.valid_source_url(configuration.get("source_url", "")),
                    acquisition_reason="Upload an EPUB or download from a direct HTTPS URL. Publication is separate.", actions={})
    if adapter == "pdf":
        artifact = None
        try:
            artifact = pdf_source.pin(source_id, configuration, require_rights=False)
            reason = "Download from the configured HTTPS URL or upload a PDF from your computer."
        except ValueError as exc:
            reason = str(exc)
        return dict(adapter=adapter, configuration_valid=artifact is not None, artifact=artifact,
                    pdf_download=pdf_source.valid_source_url(configuration.get("source_url", "")),
                    acquisition_reason=reason, actions={})
    if adapter in {"kiwix", "pmtiles", "structured"}:
        try:
            zim_source.candidate(configuration)
        except ValueError as exc:
            return dict(adapter=adapter, configuration_valid=False, artifact=None,
                        acquisition_reason=str(exc), actions={}, zim_download=False)
        return dict(adapter=adapter, configuration_valid=True, artifact=None,
                    acquisition_reason="", actions={}, zim_download=True)
    return dict(adapter=None, configuration_valid=False, artifact=None,
                acquisition_reason="No lifecycle adapter supports this format.", actions={})


RELEASE_REVISION = _release_revision()


def health_response() -> dict[str, Any]:
    """Return liveness and immutable source revision loaded by this process."""
    return {
        "status": "ok",
        "service": "offline-library-admin-api",
        "revision": RELEASE_REVISION,
    }


# Local development defaults follow the XDG user data location. Deployments can
# override both values explicitly without depending on this source repository.
DATA_HOME = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
CONFIG_HOME = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
SOURCE_CATALOG_PATH = Path(os.environ.get("THEAXIOM_SOURCE_CATALOG", Path(storage_settings.SETTINGS_PATH or CONFIG_HOME / "theaxiom/storage.json").with_name("sources.json")))
SOURCE_CATALOG = catalog_store.CatalogStore(SOURCE_CATALOG_PATH)
# Keep process handles so completed jobs can be distinguished from active ones.
_active_downloads: dict[str, subprocess.Popen[bytes]] = {}
_jobs: dict[str, dict[str, Any]] = {}
_active_downloads_lock = threading.Lock()
MAX_RETAINED_JOBS = 100
STORAGE_PROBE = storage.StorageProbe()


def source_busy(snapshot, source_id):
    if snapshot["stale"] or any(
        job["source_id"] == source_id and (job.get("active") is not False
        or job.get("state") not in ("completed", "not_started", "unavailable"))
        for job in snapshot["acquisitions"]
    ):
        return True
    with _active_downloads_lock:
        return any(job["source_id"] == source_id and job["process"].poll() is None
                   for job in _jobs.values())


def job_status_response(job_id: str) -> dict[str, Any] | None:
    """Return a bounded status record for a retained acquisition job."""
    with _active_downloads_lock:
        job = _jobs.get(job_id)
        if job is None:
            return None
        process = job["process"]
        return {
            "job_id": job_id,
            "source_id": job["source_id"],
            "action": job["action"],
            "status": "pending" if process.poll() is None else (
                "completed" if process.returncode == 0 else "failed"
            ),
            "returncode": process.returncode,
        }


def _public_acquisition(job):
    """Only expose recorded outcomes and timestamps from the attempt journal."""
    if job is None:
        return None
    job = {key: value for key, value in job.items() if key not in {"promotion_intent", "adopted_from_legacy", "installed_provenance"}}
    transfer = zim_jobs.current_transfer(job)
    for field in ("speed_bytes_per_second", "eta_seconds"):
        job.pop(field, None)
    job.update(transfer)
    if "checksum_sampled_at" in job:
        sample = zim_jobs.current_checksum(job)
        job.pop("checksum_sampled_at")
        for field in zim_jobs.CHECKSUM_FIELDS:
            job.pop(field, None)
        job.update(sample)
    index = zim_jobs.current_index(job)
    for field in zim_jobs.INDEX_FIELDS:
        job.pop(field, None)
    job.update(index)
    if job.get("state") == "downloading" and type(job.get("sampled_at")) in (int, float):
        job["last_progress_age_seconds"] = max(0, time.time() - job["sampled_at"])
    if "attempt_history" not in job:
        return job
    history = job["attempt_history"]
    if not isinstance(history, list):
        history = []
    if job.get("active") and history and isinstance(history[-1], dict):
        current = history[-1]
        start = current.get("started_at")
        offset = current.get("resume_offset")
        if not current.get("finished_at") and type(start) in (float, int) and 0 < start <= time.time():
            job["elapsed_seconds"] = time.time() - start
            if type(offset) is int and type(job.get("downloaded_bytes")) is int and 0 < offset <= job["downloaded_bytes"]:
                job["resume_offset"] = offset
    outcomes = {"completed", "failed", "paused", "cancelled", "interrupted"}
    attempts = []
    for entry in history[-zim_jobs.HISTORY_LIMIT:]:
        if not isinstance(entry, dict):
            continue
        state = entry.get("state")
        finished = entry.get("finished_at")
        if (not isinstance(state, str) or state not in outcomes
                or type(finished) not in (int, float) or not 0 < finished < 4102444800):
            continue
        attempts.append({"state": state, "finished_at": finished})
    result = dict(job, attempt_history=attempts)
    if "retry_count" not in result:
        result["retry_count"] = sum(isinstance(entry, dict) and entry.get("operation") == "retry"
                                    for entry in history)
    result["last_successful_acquisition"] = max(
        (attempt["finished_at"] for attempt in attempts if attempt["state"] == "completed"),
        default=None,
    )
    return result


def _public_zim_replacement(candidate):
    """Expose only replacement UI fields, never internal rollback records."""
    if candidate is None or (candidate["state"] == "equivalent" and candidate["equivalence_finalized"]):
        return None
    result = {key: candidate[key] for key in (
        "state", "downloaded_bytes", "expected_bytes", "error", "automatic_retry_count", "retry_delay_seconds",
        "conversion_stage", "conversion_started_at"
    ) if key in candidate}
    if candidate["state"] in {"verified", "activated", "rolled_back"}:
        result["sha256"] = candidate["artifact"].get("sha256")
        result["review_token"] = zim_jobs.candidate_review_token(candidate)
    return result | zim_jobs.current_checksum(candidate) | zim_jobs.current_index(candidate) | zim_jobs.current_transfer(candidate)


def _update_notifications_disabled(source):
    """Policy is independent of the retained publisher evidence."""
    return source.get("automatic_update", {}).get("policy") == "disabled"


def _update_stage(source):
    if not source["installed_verified"]:
        return None
    check = source["update_check"] or {}
    replacement = source["replacement"] or {}
    if replacement.get("state") == "verified" or (source.get("adapter") in document_replacement.FORMATS
            and replacement.get("state") == "rolled_back" and replacement.get("sha256")):
        return "publish"
    if (not _update_notifications_disabled(source) and (check.get("state") == "update_available" or check.get("candidate_token") or check.get("candidate_snapshot")) and check.get("candidate_bytes")
            and replacement.get("state") in (None, "activated")):
        return "download"
    return None


UPDATE_ACTIVE_LABELS = {
    "preparing": "Preparing update", "queued": "Update queued", "running": "Updating…", "downloading": "Downloading update",
    "retrying": "Retrying update", "verifying": "Verifying update", "publishing": "Publishing update",
    "activating": "Publishing update", "cancelling": "Cancelling update", "pausing": "Pausing update",
}


def _update_status_label(state):
    """Shared per-source wording for the card, header, and update dialog."""
    return UPDATE_ACTIVE_LABELS.get(state, {
        "available": "Update available", "verified": "Update ready",
    }.get(state, "Update needs review"))


def _update_header_summary(rows):
    """One compact status presentation shared by initial render and live polling."""
    active = [row for row in rows if row["state"] in UPDATE_ACTIVE_LABELS]
    downloads = sum(row["operation"] == "download-update" for row in rows)
    publications = sum(row["operation"] == "publish-update" for row in rows)
    ready = downloads + publications
    attention = len(rows) - len(active) - ready
    if active:
        labels = {_update_status_label(row["state"]) for row in active}
        label, count = (next(iter(labels)) if len(labels) == 1 else "Updating…"), len(active)
        extra = ([f"{ready} ready"] if ready else []) + ([f"{attention} need review"] if attention else [])
    elif ready:
        label = ("Updates ready" if downloads and publications else
                 _update_status_label("available" if downloads else "verified"))
        count = ready
        extra = [f"{attention} need review"] if attention else []
    elif attention:
        label, count, extra = _update_status_label("failed"), attention, []
    else:
        label, count, extra = "", 0, []
    return {"label": label, "count": count, "detail": " · ".join(extra),
            "active": len(active), "ready": ready, "attention": attention}


def _superseded_structured_job(job, replacement, artifact):
    """Ignore a terminal failure only when the verified serving identity proves it obsolete."""
    digest = (artifact or {}).get("sha256")
    base, target = job.get("base_sha256"), job.get("target_sha256")
    return (replacement.get("state") == "activated" and isinstance(digest, str)
            and re.fullmatch(r"[a-f0-9]{64}", digest) and replacement.get("sha256") == digest
            and job.get("state") in {"failed", "interrupted", "cancelled", "paused"}
            and ((job.get("operation") in {"download-update", "automatic-update"}
                  and isinstance(base, str) and re.fullmatch(r"[a-f0-9]{64}", base) and base != digest)
                 or (job.get("operation") == "publish-update" and target == digest)))


def _header_update_status(catalog, *, archive_checks=None, document_checks=None):
    """Read bounded persisted update ledgers, without catalog presentation or discovery."""
    active = UPDATE_ACTIVE_LABELS.keys()
    failed = {"failed", "interrupted", "cancelled", "paused", "rolled_back", "unavailable", "equivalent"}
    latest = {job["source_id"]: job for job in acquisition_queue.latest_update_jobs()}
    rows = []
    for record in catalog["sources"]:
        sid, config = record["source_id"], record["configuration"]
        fmt = config.get("format")
        check, replacement, installed, edition = {}, {}, False, None
        job = latest.get(sid, {})
        try:
            if fmt in document_replacement.FORMATS:
                verified_pin = (document_checks or {}).get(sid)
                pin = (document_replacement.installed(record, verified_pin=verified_pin)
                       if verified_pin is not None else document_replacement.installed(record))
                installed = bool(pin)
                replacement = acquisition_progress.document(sid) or document_replacement.status(record) or {}
                if pin and update_discovery_config.settings(config)["method"] == "head":
                    check = update_check_store.load(sid, update_discovery_config.cache_identity(config, pin["sha256"]))
                edition = config.get("edition") if not replacement else check.get("installed_edition")
            elif fmt in zim_source.ARCHIVE_FORMATS:
                live = zim_jobs.read(sid)
                candidate = zim_jobs.read_candidate(sid)
                replacement = _public_zim_replacement(candidate) or {}
                if live and live.get("verified") is True and not live.get("active"):
                    checked = (archive_checks or {}).get(sid)
                    artifact = (checked[1] if checked is not None and checked[0] == live
                                else zim_jobs.installed(live, live["configuration"]))
                    installed = bool(artifact)
                    if artifact:
                        if fmt in structured_source.FORMATS and _superseded_structured_job(job, replacement, artifact):
                            job = {}
                        identity = kiwix_update_discovery.installed_identity_from_job(live, artifact)
                        edition = identity["edition"] if identity else live["configuration"].get("edition")
                        check = update_check_store.load(sid, update_discovery_config.cache_identity(config, artifact["sha256"]))
            elif fmt == "kolibri":
                native = kolibri_admin.status(kolibri_admin.configured(), record)
                installed = bool(native.get("installed"))
                if installed:
                    edition = str(native["installed"]["version"])
                    check = update_check_store.load(sid, native["installed_digest"])
                    if native.get("active"):
                        replacement = native.get("job") or {}
                    elif native.get("candidate"):
                        replacement = {"state": "verified", "sha256": native["candidate_digest"]}
                    elif native.get("previous"):
                        replacement = {"state": "activated"}
            else:
                continue
        except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
            if job:
                replacement = {"state": "unavailable", "error": "Update status unavailable for this source"}
            else:
                continue
        pending = job.get("state") in active or replacement.get("state") in active
        stage = _update_stage({"installed_verified": installed, "update_check": check,
                               "replacement": replacement, "adapter": fmt,
                               "automatic_update": {"policy": update_discovery_config.policy(config)[0]}})
        digest = (replacement.get("sha256") if stage == "publish" else
                  check.get("candidate_sha256") or check.get("candidate_sha1") or
                  check.get("candidate_md5") or check.get("candidate_token"))
        operation = None if pending or not digest or check.get("stale") and stage == "download" else (
            "publish-update" if stage == "publish" else "download-update" if stage == "download" else None)
        if pending:
            state = replacement.get("state") if replacement.get("state") in active else job["state"]
        elif operation:
            state = "verified" if stage == "publish" else "available"
        elif replacement.get("state") in failed:
            state = replacement["state"]
        elif job.get("state") in failed:
            state = job["state"]
        else:
            continue
        rows.append({
            "source_id": sid, "title": record["profile"]["title"],
            "installed_edition": edition or check.get("installed_edition"),
            "candidate_edition": (check.get("candidate_edition") or config.get("edition")) if stage == "publish"
                                 else check.get("candidate_edition"),
            "operation": operation, "digest": digest if operation else None, "state": state,
            "label": _update_status_label(state),
            "transfer": {key: replacement[key] for key in (
                "state", "downloaded_bytes", "expected_bytes", "checksum_bytes", "checksum_pass",
                "checksum_passes", "index_rows", "index_phase", "index_elapsed_seconds", "speed_bytes_per_second",
                "eta_seconds", "phase", "conversion_stage", "conversion_started_at", "elapsed_seconds",
                "last_progress_age_seconds") if key in replacement},
            "error": replacement.get("error") or (job.get("detail") if state in failed else None),
        })
    header = _update_header_summary(rows)
    return {"revision": catalog["revision"], "available_updates": header["ready"],
            "rows": rows, "header": header}


def _source_update_summary(sources):
    """Summarize cached metadata for verified sources on the admin landing page."""
    available = 0
    attention = 0
    for source in sources:
        discovery = source["discovery"]
        if (not source["installed_verified"] or discovery["method"] == "manual"
                or _update_notifications_disabled(source)):
            continue
        result = source["update_check"] or {}
        state = result.get("state")
        if state == "update_available" or result.get("candidate_token") or result.get("candidate_snapshot"):
            available += 1
        elif (state == "representation_changed" or
              (state in (None, "unable_to_determine")
               and (discovery["periodic"] or result.get("checked_at")))):
            attention += 1
    messages = []
    if available:
        messages.append("1 source has an update available" if available == 1
                        else f"{available} sources have updates available")
    if attention:
        messages.append("1 source needs update review" if attention == 1
                        else f"{attention} sources need update review")
    return " · ".join(messages)


def _preview_capacity(rows):
    eligible = [row for row in rows if (
        row["format"] in zim_source.ARCHIVE_FORMATS and row["state"] != "unsupported"
        or row["format"] in {"pdf", "epub", "kolibri"} and row["state"] == "estimated")]
    staging = [row.get("staging_bytes") for row in eligible]
    if not staging:
        return {"state": "not_applicable"}
    try:
        settings = storage_settings.load_settings()
        sample = STORAGE_PROBE.status(settings, formats=tuple(sorted({row['format'] for row in eligible})))
    except (OSError, ValueError):
        return {"state": "unavailable"}
    if sample.get("pending"):
        return {"state": "pending"}
    free = sample.get("free_bytes")
    if (type(free) is not int or free < 0 or
            (sample.get("write_ready") is not True and sample.get("error") != "insufficient_capacity")):
        return {"state": "unavailable"}
    reserve = settings["minimum_free_bytes"]
    known_staging = sum(size for size in staging if size is not None)
    unknown_limits = [row.get("staging_limit_bytes") for row in eligible if row.get("staging_bytes") is None]
    upper_bound = (known_staging + sum(unknown_limits)
                   if unknown_limits and None not in unknown_limits else None)
    available = max(0, free - reserve)
    if free < reserve or known_staging > available:
        state = "insufficient"
    elif not unknown_limits:
        state = "fits"
    elif upper_bound is not None and upper_bound <= available:
        state = "fits_with_unknown_sizes"
    else:
        state = "uncertain"
    result = {"state": state, "free_bytes": free, "reserve_bytes": reserve,
              "available_bytes": available}
    if upper_bound is not None:
        result["staging_upper_bound_bytes"] = upper_bound
    return result


def _preview_document_acquisition(configuration, *, byte_limit):
    # Candidate metadata does not prove the document is present or verified.
    url = configuration.get("source_url", "")
    if not url:
        return {"state": "upload_required"}
    if not pdf_source.valid_source_url(url):
        return {"state": "invalid_download_url"}
    size = configuration.get("expected_size_bytes", "")
    if size and int(size) > byte_limit:
        return {"state": "over_size_limit"}
    requested = int(size) if size else None
    estimate = {"state": "estimated", "transfer_bytes": requested, "staging_bytes": requested,
                "installed_bytes": None, "peak_bytes": None}
    if requested is None:
        estimate["staging_limit_bytes"] = byte_limit
    return estimate


_DOCUMENT_RETRIES = {}
_DOCUMENT_RETRIES_LOCK = threading.Lock()


def _acquire_document(sid, record, config, revision, is_epub, fields, *, adding=False,
                      auto_title=False, stop=None, activity_trigger="manual", store=None, stream_limit=None, before_commit=None,
                      progress=None):
    diagnostic = job_logging.JobLog(sid, None, "document-acquisition")
    diagnostic.progress("preparation")
    try:
        kind = "epub" if is_epub else "pdf"
        settings = storage_settings.load_settings()
        reservation = int(config["expected_size_bytes"]) if config.get("expected_size_bytes") else (
            stream_limit or (epub_source.MAX_BYTES if is_epub else pdf_source.MAX_BYTES))
        with (zim_jobs.worker_lock(source_id=sid),
              acquisition_queue.direct_acquisition(sid, reservation,
                  lambda: _batch_available(settings, {kind}), settings),
              acquisition_progress.measure(sid) as report):
            result = _acquire_document_impl(sid, record, config, revision, is_epub, fields,
                adding=adding, auto_title=auto_title, stop=stop, activity_trigger=activity_trigger,
                store=store, stream_limit=stream_limit, before_commit=before_commit, progress=progress,
                diagnostic=diagnostic, report=report)
    except acquisition_queue.Cancelled:
        diagnostic.finish("cancelled")
        raise
    except Exception as exc:
        diagnostic.failure(exc)
        diagnostic.finish("failed")
        raise
    diagnostic.finish("completed")
    return result


def _acquire_document_impl(sid, record, config, revision, is_epub, fields, *, adding=False,
                      auto_title=False, stop=None, activity_trigger="manual", store=None, stream_limit=None, before_commit=None,
                      progress=None, diagnostic=None, report=None):
    """Transfer independently, then commit only against the unchanged source."""
    store = SOURCE_CATALOG if store is None else store
    stopping = stop or (lambda: False)
    stop_options = {"stop": stop} if stop else {}
    url = config.get("source_url", "")
    if not pdf_source.valid_source_url(url):
        raise ValueError("A direct HTTPS PDF URL is required")
    size = config.get("expected_size_bytes") or None
    digest = config.get("sha256") or None
    if stopping():
        raise acquisition_queue.Cancelled()
    settings = storage_settings.load_settings()

    def current_revision():
        latest = store.get()
        existing = next((row for row in latest["sources"] if row["source_id"] == sid), None)
        if (adding and existing is not None) or (not adding and existing != record):
            raise catalog_store.RevisionConflict("Source changed during document acquisition")
        if store is SOURCE_CATALOG and publication.load().get(sid, False):
            raise ValueError("Unpublish source before downloading")
        if storage_settings.load_settings() != settings:
            raise ValueError("Document storage settings changed during acquisition")
        return latest["revision"]

    with publication.LOCK:
        current_revision()

    catalog_transfer = progress is not None
    progress = progress or report

    def transfer():
        diagnostic.progress("download")
        if progress:
            progress("connecting", 0, None)
        with _DOCUMENT_RETRIES_LOCK:
            if sid in _DOCUMENT_RETRIES:
                _DOCUMENT_RETRIES[sid]["state"] = "downloading"
                _DOCUMENT_RETRIES[sid].pop("retry_delay_seconds", None)
        if storage_settings.load_settings() != settings:
            raise ValueError("Document storage settings changed during acquisition")
        if is_epub:
            with pdf_transport.open_pdf(url, format_name="epub") as stream:
                observed, extracted = epub_source.install_stream(sid, pdf_transport.ProgressBody(stream, progress) if progress else stream,
                    expected_size=int(size) if size else None, expected_sha256=digest, **stop_options)
                return observed, extracted, getattr(stream, "etag", None)
        observed, etag = pdf_transport.download(
            sid, url, expected_size=int(size) if size else None,
            expected_sha256=digest, capture_validator=True, **stop_options,
            **({"limit": stream_limit} if stream_limit is not None else {}),
            **(dict(progress=progress, total_seconds=pdf_transport.CATALOG_TOTAL_SECONDS,
                     idle_seconds=pdf_transport.CATALOG_IDLE_SECONDS) if catalog_transfer else dict(progress=progress)))
        if progress:
            progress("installing", observed["bytes"], observed["bytes"])
        return observed, {}, etag

    def on_retry(count, delay, _error):
        diagnostic.progress("retrying")
        if progress:
            progress("retrying", 0, None, retry=count, delay=delay)
        with _DOCUMENT_RETRIES_LOCK:
            _DOCUMENT_RETRIES[sid] = dict(state="retrying", automatic_retry_count=count,
                                          retry_delay_seconds=delay)

    try:
        observed, extracted, installed_etag = pdf_transport.run_with_download_retries(
            transfer, stopped=stop, on_retry=on_retry)
    finally:
        with _DOCUMENT_RETRIES_LOCK:
            _DOCUMENT_RETRIES.pop(sid, None)
    diagnostic.progress("verification", observed["bytes"], observed["bytes"])
    if not is_epub and observed["bytes"] <= pdf_source.MAX_BYTES:
        if not record["profile"].get("language"):
            language = pdf_language.installed_language(observed)
            if language:
                extracted["language"] = language
    provenance = config.get("provenance", "").strip()
    if not provenance:
        provenance = "Downloaded via configured HTTPS URL; SHA-256 calculated locally, not independently publisher-verified."
    elif not digest:
        suffix = " SHA-256 calculated locally, not independently publisher-verified."
        provenance = provenance[:catalog_store.MAX_FIELD - len(suffix)] + suffix
    fields.update(expected_size_bytes=str(observed["bytes"]), sha256=observed["sha256"],
                  provenance=provenance)
    profile = fields if adding else record["profile"]
    for key in ("author", "publisher", "language"):
        if not profile.get(key) and extracted.get(key):
            fields[key] = extracted[key]
    if adding and auto_title and extracted.get("title"):
        fields["title"] = extracted["title"]
    capability_record = {"source_id": sid, "configuration": dict(config, **{
        "sha256": observed["sha256"], "expected_size_bytes": str(observed["bytes"])})}
    pin = dict(observed, source_url=url)
    try:
        capability = document_capability.inspect(capability_record, installed_etag=installed_etag or "", pin=pin)
    except (OSError, ValueError, TypeError, KeyError):
        capability = document_capability.result("unknown", "inspection_unavailable",
                                                "Capability could not be established; policy unchanged.")
    if config.get("update_policy") == "recommend" and capability["recommended_policy"]:
        fields["update_policy"] = capability["recommended_policy"]
    with publication.LOCK:
        if stopping():
            raise acquisition_queue.Cancelled()
        revision = current_revision()
        if before_commit:
            before_commit()
        diagnostic.progress("publication")
        updated = store.mutate("add" if adding else "edit", sid, fields, revision,
                               activity_action="updated" if before_commit else "downloaded",
                               activity_trigger=activity_trigger)
    try:
        document_capability.save(next(row for row in updated["sources"] if row["source_id"] == sid), capability)
    except (OSError, ValueError):
        pass
    # Preserve only a strong ETag captured from the actual successful GET,
    # and only after the verified artifact and source catalog both commit.
    # This auxiliary evidence is advisory; failures must never convert an
    # already installed archive into a failed acquisition.
    if installed_etag:
        try:
            document_origin_evidence.save(
                sid, "epub" if is_epub else "pdf", url,
                observed["sha256"], installed_etag)
        except (OSError, ValueError):
            pass
    return {"accepted": True, "installed_verified": True, "revision": updated["revision"]}


def _batch_job(record, published):
    sid = record["source_id"]
    config = record["configuration"]
    kind = config["format"]
    size = config.get("expected_size_bytes")
    if kind in {"pdf", "epub"}:
        limit = pdf_source.MAX_BYTES if kind == "pdf" else epub_source.MAX_BYTES
        if (published.get(sid) or not pdf_source.valid_source_url(config.get("source_url", ""))
                or size and int(size) > limit):
            raise ValueError("Document must be unpublished and have a supported download URL and size")
        adapter = pdf_source if kind == "pdf" else epub_source
        try:
            pin = adapter.pin(sid, config, require_rights=False)
        except ValueError:
            pin = None
        if pin and adapter.ready(pin, verify=False):
            raise ValueError("Document is already installed")
        operation, reservation = kind, int(size) if size else limit
    elif kind == "kolibri":
        manager = kolibri_admin.configured()
        if manager is None or sid in manager.active:
            raise ValueError("Native educational service unavailable or busy")
        selected = manager.reviewed(sid)
        if selected.channel_id != kolibri_admin.channel(record) or selected.base_url != kolibri_admin.native.source_base(config):
            raise ValueError("Educational source changed; review the selection again")
        return dict(source_id=sid, title=record["profile"]["title"], operation="kolibri",
                    configuration={"format":"kolibri","original":config,"selection":asdict(selected)},
                    bytes=selected.media_bytes + kolibri_admin.scope.MAX_DATABASE_BYTES)
    elif kind in zim_source.ARCHIVE_FORMATS:
        identity = zim_jobs.identity(config)
        if not size:
            raise ValueError("A ZIM download needs a known size to reserve space")
        current = zim_jobs.read(sid)
        candidate = zim_jobs.read_candidate(sid)
        if candidate and candidate["state"] == "prepared" and candidate["configuration"] == identity:
            operation = "replacement"
        elif current is None and not published.get(sid) and candidate is None:
            operation = "zim"
        else:
            raise ValueError("Resolve the existing ZIM acquisition or prepare a replacement first")
        reservation = int(size)
    else:
        raise ValueError("Unsupported batch source format")
    return dict(source_id=sid, title=record["profile"]["title"], operation=operation,
                configuration=config, bytes=reservation)


def _batch_available(settings, formats):
    sample = storage.inspect_storage(settings, formats=tuple(sorted(formats)))
    if not sample["write_ready"]:
        raise ValueError("Configured storage is not ready for acquisition")
    return max(0, sample["free_bytes"] - settings["minimum_free_bytes"])


def _reviewed_update_fields(update, reviewed_digest):
    """Resolve a reviewed publisher digest to its actual algorithm."""
    if (update.get("state") != "update_available" or update.get("stale") or not update.get("candidate_bytes")
            or (update.get("candidate_sha256") or update.get("candidate_sha1") or update.get("candidate_md5") or update.get("candidate_token")) != reviewed_digest):
        raise ValueError("Update evidence changed; check for updates again")
    fields = {"source_url": update["candidate_url"], "sha256": update.get("candidate_sha256", ""),
              "expected_size_bytes": str(update["candidate_bytes"]), "edition": update["candidate_edition"]}
    if update.get("candidate_sha1"):
        fields["publisher_sha1"] = update["candidate_sha1"]
    if update.get("candidate_md5"):
        fields["publisher_md5"] = update["candidate_md5"]
    if update.get("candidate_etag"):
        fields.update(map_etag=update["candidate_etag"], sha256="", publisher_md5="", publisher_sha1="")
    return fields


def _document_pending(sid):
    try:
        return (acquisition_queue.direct_pending(sid) or
                any(job["source_id"] == sid and job["state"] in acquisition_queue.PENDING
                    for job in acquisition_queue.status()))
    except (OSError, sqlite3.Error) as exc:
        raise catalog_store.RevisionConflict("Document queue unavailable") from exc


def _document_update_job(record, reviewed_digest, operation, *, previous=None):
    sid, config = record["source_id"], record["configuration"]
    pin = document_replacement.installed(record)
    if not pin:
        raise ValueError("No verified installed document")
    candidate = document_replacement.read(record)
    state = document_replacement.status(record, candidate)
    payload = {"document": True, "original": config, "base": pin, "digest": reviewed_digest}
    reservation = 0
    if operation == "publish-update":
        if not state or state["state"] not in {"verified", "rolled_back"} or state["sha256"] != reviewed_digest:
            raise ValueError("The verified document changed; review again")
    else:
        evidence = document_replacement.checked(record)
        _, tag, reservation = document_replacement.reviewed(record, reviewed_digest, evidence)
        if state and state["state"] != "activated":
            if operation != "automatic-update" or state["state"] != "rolled_back":
                raise ValueError("Resolve the existing document replacement first")
            if candidate["target"]["etag"] == tag and candidate["target"]["bytes"] == reservation:
                payload["reuse"] = state["sha256"]
                reservation = 0
        if previous:
            if previous["state"] != "completed":
                raise ValueError("Previous automatic update did not complete; review manually")
            if payload.get("reuse"):
                payload["rollback_retry"] = [previous["job_id"], candidate["rollback_token"]]
            elif not candidate or state["state"] == "rolled_back":
                payload["redownload_after"] = previous["job_id"]
            else:
                raise ValueError("The previously applied representation is not eligible again")
    return dict(source_id=sid, title=record["profile"]["title"], operation=operation,
                configuration=payload, bytes=reservation,
                history_editions=(record["profile"].get("edition"), None))


def _reviewed_structured_snapshot(record, reviewed_digest, *, unattended_at=None):
    """Resolve explicit snapshot review from current installed-bound evidence."""
    sid, config = record["source_id"], record["configuration"]
    selected = update_discovery_config.settings(config)
    live = zim_jobs.read(sid)
    if (not selected["periodic"] or selected["method"] not in {"head", "content"}
            or not live or live.get("state") != "completed" or live.get("verified") is not True
            or not zim_jobs.matches(live, config) or not zim_jobs.installed(live, config)):
        raise ValueError("Verified installed structured snapshot required")
    base = live["artifact"]
    evidence = update_check_store.load(sid, update_discovery_config.cache_identity(config, base["sha256"]))
    if unattended_at is not None and (
            not structured_update_discovery.installed_identity(config, live)
            or not update_discovery_config.window_open(config, unattended_at)
            or not update_discovery_config.current_unattended_evidence(config, unattended_at, evidence)):
        raise ValueError("Current publisher evidence and eligible installed dataset required")
    size = evidence.get("candidate_bytes")
    if (evidence.get("state") != "representation_changed" or evidence.get("stale")
            or evidence.get("candidate_snapshot") != selected["method"]
            or evidence.get("candidate_url") != config.get("source_url")
            or type(size) is not int or not 0 < size <= zim_source.byte_limit(config["format"], config)):
        raise ValueError("Snapshot evidence changed; check for updates again")
    fields = {"source_url": config["source_url"], "expected_size_bytes": str(size),
              "sha256": "", "publisher_sha1": "", "publisher_md5": "", "map_etag": ""}
    if selected["method"] == "content":
        candidate = evidence.get("candidate_sha256")
        if (candidate != reviewed_digest or candidate == base["sha256"]
                or not isinstance(candidate, str) or not re.fullmatch(r"[a-f0-9]{64}", candidate)
                or size > 16 * 1024**2):
            raise ValueError("Reviewed snapshot digest changed")
        fields["sha256"] = candidate
    else:
        tag = evidence.get("candidate_etag")
        if (not structured_update_discovery.installed_etag(live)
                or reviewed_digest != evidence.get("candidate_token") or not isinstance(tag, str)
                or reviewed_digest != structured_update_discovery.snapshot_token(config["source_url"], tag, size)
                or not re.fullmatch(r'"[\x21\x23-\x7e]{1,200}"', tag) or tag == structured_update_discovery.installed_etag(live)):
            raise ValueError("Reviewed snapshot validator changed")
        fields["map_etag"] = tag
    return fields, base, size


def _restart_content_snapshot(record, digest, revision):
    """Re-pin a failed, explicitly reviewed snapshot without touching the serving archive."""
    sid, config = record["source_id"], record["configuration"]
    live = zim_jobs.read(sid)
    failed = zim_jobs.read_candidate(sid)
    if not structured_update_discovery.failed_content_base(sid, config, live, failed):
        raise ValueError("The failed dataset update changed. Review the source again.")
    if any(row["source_id"] == sid and row["state"] in acquisition_queue.PENDING
           for row in acquisition_queue.status()):
        raise ValueError("Wait for the queued operation to finish")
    # Reuse the normal digest, origin, freshness and size checks against the
    # installed identity. Never accept a URL or a byte count from the browser.
    original = dict(config, **live["configuration"])
    fields, base, size = _reviewed_structured_snapshot(dict(record, configuration=original), digest)
    if base != failed["base_artifact"]:
        raise ValueError("Check for updates and review the dataset first")
    def commit():
        if all(config.get(key) == value for key, value in fields.items()):
            return revision
        return SOURCE_CATALOG.mutate("edit", sid, fields, revision)["revision"]
    return zim_jobs.start_candidate_acquisition(sid, config, restart=True,
        refreshed_snapshot=(failed, dict(config, **fields), commit))


def _publisher_update_job(record, reviewed_digest, operation, *, rollback_retry=None) -> dict[str, Any]:
    sid = record["source_id"]
    config = record["configuration"]
    if config["format"] in document_replacement.FORMATS:
        return _document_update_job(record, reviewed_digest, operation)
    structured = config["format"] in {"csv", "json"}
    if config["format"] not in zim_source.ARCHIVE_FORMATS:
        raise ValueError("This source has no verifiable replacement workflow")
    current = zim_jobs.candidate_status(sid)
    reservation = 0
    if operation == "publish-update":
        if not current or current["state"] != "verified" or current["artifact"]["sha256"] != reviewed_digest:
            raise ValueError("The verified candidate changed; review it again")
        payload = config
        live = zim_jobs.read(sid)
        old_edition = zim_jobs._activity_edition(live) if live else None
        new_edition = None if structured else (current.get("transfer_new_edition") or
            zim_jobs._activity_edition(dict(source_id=sid, state="completed", verified=True,
                active=False, configuration=current["configuration"], artifact=current["artifact"])))
    else:
        catalog_store.CatalogStore._validate_id(sid + "-candidate")
        if structured:
            automatic = operation == "automatic-update"
            fields, base, reservation = _reviewed_structured_snapshot(record, reviewed_digest,
                unattended_at=datetime.now(update_schedule.timezone()) if automatic else None)
            if current and current["state"] != "activated" and not (current["state"] == "equivalent" and current["equivalence_finalized"]):
                raise ValueError("Resolve the existing replacement on its source card")
            payload = {"original": config, "fields": fields, "base": base}
            if automatic:
                payload["digest"] = reviewed_digest
            return dict(source_id=sid, title=record["profile"]["title"], operation=operation,
                        configuration=payload, bytes=reservation)
        if update_discovery_config.settings(config)["method"] not in {"kiwix", "archive", "builds", "gis"}:
            raise ValueError("Source does not use a versioned archive update method")
        update = kiwix_update_discovery.cached_checked_source(sid)
        fields = _reviewed_update_fields(update, reviewed_digest)
        if config.get("update_method") == "archive" and config.get("update_endpoint"):
            fields["update_endpoint"] = update_discovery_config.settings(
                config | fields | {"update_endpoint": ""})["endpoint"]
        live = zim_jobs.read(sid)
        if not live or live.get("state") != "completed" or not live.get("artifact"):
            raise ValueError("No installed archive to replace")
        payload = {"original": config, "fields": fields, "base": live["artifact"]}
        old_edition = zim_jobs._activity_edition(live)
        new_edition = fields.get("edition")
        reservation = update["candidate_bytes"]
        if rollback_retry:
            if (_matching_rollback(record, current, reviewed_digest) != rollback_retry
                    or zim_jobs.identity(_queued_update_configuration(payload)) != current["configuration"]):
                raise ValueError("Cached publisher evidence no longer matches the rolled-back edition")
            payload["rollback_retry"] = rollback_retry
            reservation = 0  # Reuse the retained, verified artifact; no acquisition.
        elif current and current["state"] != "activated":
            if not (operation == "automatic-update" and _restored_rollback(record, current, live)
                    and reviewed_digest not in {_rollback_digest(current), current["artifact"]["sha256"]}
                    and fields["source_url"] != current["configuration"]["source_url"]):
                raise ValueError("Resolve the existing replacement on its source card")
            payload["supersede_rollback"] = zim_jobs.rollback_token(current)
    return dict(source_id=sid, title=record["profile"]["title"], operation=operation,
                configuration=payload, bytes=reservation,
                history_editions=(old_edition, new_edition))


def _queued_update_configuration(payload):
    return update_discovery_config.migrate_periodic(payload["original"]) | {key: value for key, value in payload["fields"].items()
                                  if key in catalog_store.CONFIG_FIELDS}


def _prepare_queued_update(sid, record, revision, payload, *, automatic_job=None):
    original, fields = update_discovery_config.migrate_periodic(payload["original"]), payload["fields"]
    config = _queued_update_configuration(payload)
    if record["configuration"] not in (original, config):
        raise ValueError("Source configuration changed after queuing")
    current = zim_jobs.candidate_status(sid)
    if (current and current["configuration"] == zim_jobs.identity(config)
            and current["base_artifact"] == payload["base"]):
        if automatic_job is not None and current.get("automatic_job") != automatic_job:
            raise ValueError("Replacement is not owned by this automatic attempt")
        if record["configuration"] == original and current["state"] != "equivalent":
            SOURCE_CATALOG.mutate("edit", sid, fields, revision)
        return config, current
    live = zim_jobs.read(sid)
    if not live or live.get("artifact") != payload["base"]:
        raise ValueError("Installed archive changed after queuing")
    supersede = payload.get("supersede_rollback")
    if (current and current["state"] != "activated" and not supersede
            and not (current["state"] == "equivalent" and current["equivalence_finalized"])):
        raise ValueError("Another replacement already exists")
    if current and current["configuration"] == zim_jobs.identity(config):
        raise ValueError("The reviewed edition is already installed")
    with zim_jobs.LOCK:
        # Serialize the base check and candidate preparation with manual ZIM actions.
        candidate = zim_jobs.prepare_candidate(sid, config, replace_activated=True, automatic_job=automatic_job,
                                               supersede_rollback=supersede)
        SOURCE_CATALOG.mutate("edit", sid, fields, revision)
    return config, candidate


def _publish_queued_update(sid, config, recovering, *, activity_trigger=None):
    candidate = zim_jobs.candidate_status(sid)
    if not candidate or candidate["configuration"] != zim_jobs.identity(config):
        raise ValueError("The verified candidate changed; review it again")
    enabled = publication.load().get(sid, False)
    if candidate["state"] != "activated" or not recovering:
        zim_jobs.activate_candidate(sid, config, activity_trigger=activity_trigger)
    else:
        zim_jobs.recover_candidate_transition(sid)
    return enabled


def _automatic_digest(update):
    return update.get("candidate_sha256") or update.get("candidate_sha1") or update.get("candidate_md5") or update.get("candidate_token")


def _verified_redownload_base(live, config, evidence):
    if not live or live.get("verified") is not True or live.get("active") is not False:
        return False
    artifact = zim_jobs.installed(live, config)
    if not artifact:
        return False
    installed = kiwix_update_discovery.installed_identity_from_job(live, artifact)
    return (installed and evidence.get("installed_edition") == installed["edition"]
            and evidence.get("candidate_edition", "") > installed["edition"]
            and _automatic_digest(evidence) not in {artifact["sha256"], config.get("publisher_sha1"),
                                                   config.get("publisher_md5")})


@lru_cache(maxsize=512)
def _log_automatic_skip(sid, reason, interval):
    logging.getLogger(__name__).warning("unattended_update source=%s skipped=%s", sid, reason)


def _rollback_digest(candidate):
    target = candidate["configuration"]
    return target.get("sha256") or target.get("publisher_sha1") or target.get("publisher_md5")


def _restored_rollback(record, candidate, live):
    # Baseline rollback restored the serving job but left catalog intent on
    # the replacement. Accept either known identity, never an unrelated edit.
    return (candidate and candidate["state"] == "rolled_back" and live
            and live == candidate["previous_job"] and live.get("artifact") == candidate["base_artifact"]
            and live.get("state") == "completed" and live.get("verified") is True
            and zim_jobs.identity(record["configuration"]) in (candidate["configuration"], live["configuration"]))


def _matching_rollback(record, candidate, digest):
    live = zim_jobs.read(record["source_id"])
    if (_restored_rollback(record, candidate, live) and candidate.get("automatic_job")
            and not candidate.get("error")  # Reader-recovery rollback records carry a reason.
            and digest == _rollback_digest(candidate)):
        return candidate["automatic_job"], zim_jobs.rollback_token(candidate)
    return None


def _automatic_status(sid, config, paused, now, attempt, job, evidence):
    policy, _, _ = update_discovery_config.policy(config)
    if policy not in update_discovery_config.UNATTENDED:
        return {"policy": policy, "next": "", "attempt": ""}
    zone = update_schedule.zone_label(now)
    check = ""
    if paused:
        upcoming = "Paused for unattended checks and new downloads"
    elif update_discovery_config.window_open(config, now):
        upcoming = "Maintenance window open" if policy == "scheduled" else "Next queue poll if eligible"
        if update_discovery_config.settings(config)["periodic"] and job:
            if update_discovery_config.current_unattended_evidence(config, now, evidence or {}):
                check = "Current publisher evidence available"
            else:
                check = kiwix_update_scheduler.unattended_status(sid, config, job, now) or "Waiting for current publisher evidence"
    else:
        opening = update_discovery_config.window_start(config, now)
        upcoming = f"Next window: {opening:%Y-%m-%d %H:%M %Z} (server local)"
    return dict(policy=policy, next=upcoming, attempt=attempt, check=check,
                server_time=f"{now:%Y-%m-%d %H:%M:%S %Z}", time_zone=zone)


def _recover_archive_downloads():
    """Recover independently initiated transfers without waiting for a browser.
    Batch/automatic jobs keep their own durable queue ownership and policy gates.
    """
    with publication.LOCK:
        pending = {job["source_id"] for job in acquisition_queue.status()
                   if job["state"] in acquisition_queue.PENDING}
        enabled = publication.load()
        for record in SOURCE_CATALOG.get()["sources"]:
            sid, config = record["source_id"], record["configuration"]
            if sid in pending or config.get("format") not in zim_source.ARCHIVE_FORMATS:
                continue
            try:
                with zim_jobs.LOCK:
                    job = zim_jobs.read(sid)
                    if job and job["state"] in zim_jobs.ACTIVE:
                        job = zim_jobs.status(sid)
                    if job and job.get("restart_pending") and job["state"] == "paused":
                        if enabled.get(sid) or not zim_jobs.matches(job, config):
                            raise ValueError("Source configuration or publication changed")
                        retained = zim_jobs.staged_size(sid)
                        if retained and retained == job.get("expected_bytes"):
                            zim_jobs.revalidate(sid, config)
                        else:
                            zim_jobs.start(sid, config, recovering=True,
                                           activity_trigger=job.get("activity_trigger", "manual"))
                    candidate = zim_jobs.read_candidate(sid)
                    if candidate and candidate["state"] in zim_jobs.CANDIDATE_ACTIVE:
                        candidate = zim_jobs.candidate_status(sid)
                    if (candidate and candidate.get("restart_pending") and
                            not candidate.get("automatic_job")):
                        zim_jobs.start_candidate_acquisition(sid, config, recovering=True,
                            activity_trigger=candidate.get("transfer_activity_trigger"))
            except BlockingIOError:
                continue
            except ValueError as exc:
                # A validator/configuration mismatch needs operator review, not
                # repeated automatic attempts or a destructive fresh transfer.
                with zim_jobs.LOCK:
                    job = zim_jobs.read(sid)
                    if job and job.get("restart_pending"):
                        job.update(restart_pending=False, detail="Automatic resume refused: " + str(exc)[:180])
                        zim_jobs.save(job)
                    candidate = zim_jobs.read_candidate(sid)
                    if candidate and candidate.get("restart_pending"):
                        candidate.update(restart_pending=False, error="Automatic resume refused: " + str(exc)[:180])
                        zim_jobs._save_candidate(candidate)
            except (OSError, sqlite3.Error):
                continue


def _start_archive_recovery():
    shutdown = threading.Event()
    def run():
        while not shutdown.is_set():
            try:
                _recover_archive_downloads()
            except (OSError, ValueError, sqlite3.Error):
                logging.getLogger(__name__).warning("Archive restart recovery temporarily unavailable")
            shutdown.wait(10)
    threading.Thread(target=run, daemon=True, name="archive-restart-recovery").start()
    return shutdown


def _poll_automatic_updates():
    """Use cached metadata only; offer at most one job per bounded poll."""
    with publication.LOCK, zim_jobs.LOCK:
        if update_schedule.automatic_paused():
            return
        now = datetime.now(update_schedule.timezone())
        eligible = [record for record in SOURCE_CATALOG.get()["sources"]
                    if update_discovery_config.window_open(record["configuration"], now)]
        if not eligible:
            return
        pending = {job["source_id"] for job in acquisition_queue.status() if job["state"] in acquisition_queue.PENDING}
        attempted = {(row["source_id"], row["digest"]): row for row in acquisition_queue.automatic_attempts()}
        for record in eligible:
            sid, config = record["source_id"], record["configuration"]
            if sid in pending:
                continue
            actionable = False

            def skip(reason):
                _log_automatic_skip(sid, reason, int(time.monotonic() // 900))

            try:
                structured = config["format"] in structured_source.FORMATS
                if structured or config["format"] in document_replacement.FORMATS:
                    if structured:
                        live = zim_jobs.read(sid)
                        identity = structured_update_discovery.installed_identity(config, live)
                        if not identity:
                            continue
                        evidence = update_check_store.load(sid, update_discovery_config.cache_identity(
                            config, identity["sha256"]))
                        digest = _automatic_digest(evidence) if evidence.get("candidate_snapshot") else None
                    else:
                        evidence = document_replacement.checked(record)
                        digest = evidence.get("candidate_token")
                    if not digest or not update_discovery_config.current_unattended_evidence(config, now, evidence):
                        continue
                    actionable = True
                    previous = attempted.get((sid, digest))
                    if structured:
                        if previous:
                            continue  # No edition ordering. Never re-arm a representation after rollback.
                        job = _publisher_update_job(record, digest, "automatic-update")
                    else:
                        job = _document_update_job(record, digest, "automatic-update", previous=previous)
                    settings = storage_settings.load_settings()
                    available = (lambda: _batch_available(settings, {config["format"]})) if job["bytes"] else None
                    current_now = datetime.now(update_schedule.timezone())
                    if (update_schedule.automatic_paused() or not update_discovery_config.window_open(config, current_now)
                            or not update_discovery_config.current_unattended_evidence(config, current_now, evidence)):
                        continue
                    acquisition_queue.enqueue([job], available, settings)
                    return
                live = zim_jobs.read(sid)
                if not live or live.get("state") != "completed":
                    continue
                evidence = kiwix_update_discovery.cached_checked_source(sid)
                digest = _automatic_digest(evidence)
                if evidence.get("state") != "update_available" or not digest:
                    continue
                actionable = True
                if not update_discovery_config.current_unattended_evidence(config, now, evidence):
                    skip("publisher_evidence_not_current")
                    continue
                previous = attempted.get((sid, digest))
                candidate = zim_jobs.read_candidate(sid)
                rollback_retry = None
                redownload_after = None
                if previous:
                    if previous["state"] != "completed":
                        skip("previous_attempt_not_completed")
                        continue
                    if candidate is not None:
                        rollback_retry = _matching_rollback(record, candidate, digest)
                        if not rollback_retry or previous["job_id"] != rollback_retry[0]:
                            skip("retained_candidate_not_eligible")
                            continue
                    elif _verified_redownload_base(live, config, evidence):
                        redownload_after = previous["job_id"]
                    else:
                        skip("verified_older_installation_required")
                        continue
                elif not zim_jobs.matches(live, config) and not _restored_rollback(record, candidate, live):
                    skip("installed_archive_does_not_match_profile")
                    continue
                job = _publisher_update_job(record, digest, "automatic-update", rollback_retry=rollback_retry)
                job["configuration"]["digest"] = digest
                if redownload_after:
                    job["configuration"]["redownload_after"] = redownload_after
                settings = storage_settings.load_settings()
                available = (lambda: _batch_available(settings, {config["format"]})) if not rollback_retry else None
                current_now = datetime.now(update_schedule.timezone())
                if (update_schedule.automatic_paused() or not update_discovery_config.window_open(config, current_now)
                        or not update_discovery_config.current_unattended_evidence(config, current_now, evidence)):
                    skip("policy_window_pause_or_evidence_changed")
                    continue
                acquisition_queue.enqueue([job], available, settings)
                return
            except (ValueError, OSError, sqlite3.Error):
                if actionable:
                    skip("candidate_storage_or_queue_rejected")


def _execute_automatic_update(job, payload, stopping, shutdown):
    # Both flows bind acquisition and activation to this exact job and base artifact.
    # Only scheduler-created work is subject to unattended discovery and windows.
    manual = payload.get("publish_once") is True and job["operation"] == "download-update"
    trigger = "batch" if manual else None
    sid, job_id = job["source_id"], job["id"]
    original = update_discovery_config.migrate_periodic(payload["original"])
    config = _queued_update_configuration(payload)
    kind = config["format"]
    # Legacy queued jobs still have to pass current policy and rollback checks.
    rollback_retry = payload.get("rollback_retry") or payload.get("rearm")

    def same_configuration(left, right):
        if not rollback_retry:
            return left == right
        policy_fields = catalog_store.UPDATE_POLICY_FIELDS
        return ({key: value for key, value in left.items() if key not in policy_fields}
                == {key: value for key, value in right.items() if key not in policy_fields})

    while not shutdown.is_set():
        with publication.LOCK:
            catalog = SOURCE_CATALOG.get()
            record = next((record for record in catalog["sources"] if record["source_id"] == sid), None)
            candidate = zim_jobs.candidate_status(sid)
            owned = (candidate and candidate.get("automatic_job") == job_id
                     and candidate["configuration"] == zim_jobs.identity(config)
                     and candidate["base_artifact"] == payload["base"])
            if owned and candidate["state"] in zim_jobs.ACTIVE:
                if stopping() and candidate["state"] not in {"cancelling", "publishing", "pausing"}:
                    try:
                        zim_jobs.cancel_candidate_acquisition(sid, config)
                    except ValueError:
                        pass  # Transfer crossed into a terminal state.
            else:
                if stopping():
                    raise acquisition_queue.Cancelled()
                if not record or not any(same_configuration(record["configuration"], expected)
                                         for expected in (original, config)):
                    return "interrupted", "Source configuration or update policy changed; review manually"
                current_config = record["configuration"]
                if update_discovery_config.policy(current_config)[0] == "disabled":
                    return "interrupted", "Automatic updates disabled; retained files preserved"
                if owned and kind in structured_source.FORMATS and candidate["state"] == "equivalent":
                    return _finish_equivalent_update(sid, config)
                if owned and candidate["state"] in {"verified", "activated"}:
                    if not same_configuration(current_config, config):
                        return "interrupted", "Source configuration changed; review manually"
                    try:
                        if manual and storage_settings.load_settings() != json.loads(job["storage"]):
                            return "interrupted", "Storage settings changed; review manually"
                        published = _publish_queued_update(sid, config, job["state"] == "running",
                                                           **({"activity_trigger": trigger} if manual else {}))
                    except BlockingIOError:
                        return "running", ""
                    break
                if owned and candidate["state"] != "prepared" and not (candidate["state"] == "interrupted" and candidate.get("restart_pending")):
                    state = candidate["state"]
                    return state if state in {"failed", "cancelled"} else "interrupted", "Review replacement on the source card"
                if not manual and (update_schedule.automatic_paused() or not update_discovery_config.window_open(
                        current_config, datetime.now(update_schedule.timezone()))):
                    return "deferred", "Waiting for the maintenance window or automatic updates to resume"
                settings = storage_settings.load_settings()
                if json.loads(job["storage"]) != settings:
                    return "interrupted", "Storage settings changed; review manually"
                if rollback_retry and (_matching_rollback(record, candidate, payload["digest"]) != tuple(rollback_retry)
                                       or candidate["base_artifact"] != payload["base"]):
                    raise ValueError("The rollback changed; review manually")
                if kind in structured_source.FORMATS:
                    # Preparation may already have written candidate pins to the
                    # catalog. Revalidate the serving identity against the queued base.
                    fields, base, size = _reviewed_structured_snapshot(
                        dict(record, configuration=original), payload["digest"],
                        unattended_at=None if manual else datetime.now(update_schedule.timezone()))
                    if fields != payload["fields"] or base != payload["base"] or size != job["bytes"]:
                        raise ValueError("Dataset changed after queuing")
                else:
                    evidence = kiwix_update_discovery.cached_checked_source(sid)
                    if not manual and (rollback_retry or payload.get("redownload_after") or evidence.get("state") == "update_available") and not (
                            update_discovery_config.current_unattended_evidence(
                                current_config, datetime.now(update_schedule.timezone()), evidence)):
                        return "deferred", "Waiting for current publisher evidence"
                    if _reviewed_update_fields(evidence, payload["digest"]) != {
                            key: value for key, value in payload["fields"].items() if key != "update_endpoint"}:
                        raise ValueError("Update evidence changed; review manually")

                if payload.get("redownload_after") and not owned:
                    live = zim_jobs.read(sid)
                    if (candidate is not None or not _verified_redownload_base(live, current_config, evidence)
                            or live["artifact"] != payload["base"]):
                        return "interrupted", "Re-download requires the same verified older archive and no replacement"
                if not rollback_retry and _batch_available(settings, {kind}) < job["bytes"]:
                    return ("failed", "Insufficient free storage") if manual else ("deferred", "Waiting for free storage")
                try:
                    if rollback_retry:
                        if not same_configuration(current_config, config):
                            SOURCE_CATALOG.mutate("edit", sid, payload["fields"], catalog["revision"])
                        if stopping():
                            raise acquisition_queue.Cancelled()
                        if shutdown.is_set():
                            return "running", ""
                        if (update_schedule.automatic_paused() or not update_discovery_config.window_open(
                                current_config, datetime.now(update_schedule.timezone()))):
                            return "deferred", "Waiting for the maintenance window or automatic updates to resume"
                        published = publication.load().get(sid, False)
                        zim_jobs.activate_candidate(sid, config, rollback_retry=(*rollback_retry, job_id))
                        break
                    _prepare_queued_update(sid, record, catalog["revision"], payload, automatic_job=job_id)
                    if not manual and (update_schedule.automatic_paused() or not update_discovery_config.window_open(
                            original, datetime.now(update_schedule.timezone()))):
                        return "deferred", "Waiting for the maintenance window or automatic updates to resume"
                    if stopping():
                        raise acquisition_queue.Cancelled()
                    if shutdown.is_set():
                        return "running", ""
                    zim_jobs.start_candidate_acquisition(sid, config, automatic_job=job_id,
                        **({"reviewed_edition": payload["fields"]["edition"]} if payload.get("fields", {}).get("edition") else {}),
                        **({"activity_trigger": trigger} if manual else {}),
                        **({"compare_equivalent": True} if kind == "csv" and config.get("data_index") else {}),
                        **({"recovering": True} if owned and candidate.get("restart_pending") else {}))
                except BlockingIOError:
                    return "deferred", "Waiting for source archive worker or storage maintenance"
        shutdown.wait(1)
    else:
        return "running", ""
    if kind == "zim" and published and not zim_refresh.reconcile_activation(
            lambda: SOURCE_CATALOG.get()["sources"], source_id=sid, configuration=config):
        return "failed", "Reader could not serve the update; review the replacement status"
    zim_jobs.confirm_activation(sid, config, **({"trigger": trigger} if manual else {}))
    return "completed", "Update activated; publication setting preserved"


def _execute_document_update(job, payload, stopping, shutdown):
    """Shared queue execution; network transfer never holds the publication lock."""
    sid, operation = job["source_id"], job["operation"]
    automatic = operation == "automatic-update"
    activate = automatic or (operation == "download-update" and payload.get("publish_once") is True)
    original = update_discovery_config.migrate_periodic(payload["original"])
    trigger = ("scheduled" if original.get("update_policy") == "scheduled" else "automatic") if automatic else payload.get("trigger", "batch")

    def stop():
        return stopping() or shutdown.is_set()

    def snapshot():
        catalog = SOURCE_CATALOG.get()
        record = next((row for row in catalog["sources"] if row["source_id"] == sid), None)
        if not record:
            raise ValueError("Document source was removed")
        if storage_settings.load_settings() != json.loads(job["storage"]):
            raise ValueError("Storage settings changed; review and queue again")
        return catalog, record

    try:
        with zim_jobs.worker_lock(source_id=sid):
            with publication.LOCK:
                catalog, record = snapshot()
                candidate = document_replacement.read(record)
                state = document_replacement.status(record, candidate)
                config = record["configuration"]
                owned = candidate and candidate["job"] == job["id"]
                if state and state["state"] == "activated" and (
                        activate and owned or operation == "publish-update"
                        and state["sha256"] == payload["digest"]):
                    return "completed", "Update already activated; publication setting preserved"
                if config != original:
                    return "interrupted", "Document configuration changed; review manually"
                if stop():
                    if shutdown.is_set() and not stopping():
                        return "running", ""
                    raise acquisition_queue.Cancelled()
                if operation == "publish-update":
                    if not state or state["state"] not in {"verified", "rolled_back"} or state["sha256"] != payload["digest"]:
                        raise ValueError("Verified document replacement changed")
                    document_replacement.switch(SOURCE_CATALOG, record, catalog["revision"], trigger=trigger)
                    return "completed", "Update activated; publication setting preserved"
                if document_replacement.installed(record) != payload["base"]:
                    raise ValueError("Serving document changed after queuing")
                pin = payload["base"]
                tag = document_replacement.validator(record, pin)
                if tag and document_replacement.token(pin["sha256"], pin["source_url"], tag, pin["bytes"]) == payload["digest"]:
                    return "completed", "Publisher validator changed; document bytes unchanged"
                if owned and state and state["state"] == "verified":
                    # Recovery after verified bytes were durably recorded.
                    if activate:
                        document_replacement.switch(SOURCE_CATALOG, record, catalog["revision"],
                                                    trigger=trigger, job=job["id"])
                    return "completed", "Update activated; publication setting preserved" if activate else "Replacement ready for activation"
                if automatic:
                    now = datetime.now(update_schedule.timezone())
                    if update_schedule.automatic_paused() or not update_discovery_config.window_open(config, now):
                        return "deferred", "Waiting for the maintenance window or automatic updates to resume"
                evidence = document_replacement.checked(record)
                if automatic and not update_discovery_config.current_unattended_evidence(config, now, evidence):
                    return "deferred", "Waiting for current publisher evidence"
                _, tag, size = document_replacement.reviewed(record, payload["digest"], evidence)
                if payload.get("reuse"):
                    if (not state or state["state"] != "rolled_back" or state["sha256"] != payload["reuse"]
                            or candidate["target"]["etag"] != tag or candidate["target"]["bytes"] != size):
                        raise ValueError("Retained document no longer matches publisher evidence")
                    retry = payload.get("rollback_retry")
                    if retry and candidate["rollback_token"] != retry[1]:
                        raise ValueError("Document rollback changed")
                    candidate["job"] = job["id"]
                    document_replacement._save(record, candidate)
                    document_replacement.switch(SOURCE_CATALOG, record, catalog["revision"],
                                                trigger=trigger, job=job["id"])
                    return "completed", "Update activated; publication setting preserved"
                if job["bytes"] != size or _batch_available(json.loads(job["storage"]), {config["format"]}) < size:
                    return ("deferred", "Waiting for free storage") if automatic else ("failed", "Insufficient free storage")
            # Only this source's lock is held, so unrelated sources and readers
            # remain available while the bounded document transfer runs.
            try:
                candidate = document_replacement.download(record, payload["digest"], evidence,
                                                          job=job["id"], stopped=stop, trigger=trigger)
            except acquisition_queue.Cancelled:
                if shutdown.is_set() and not stopping():
                    return "running", ""
                raise
            if candidate is None:
                return "completed", "Publisher validator changed; document bytes unchanged"
            with publication.LOCK:
                catalog, record = snapshot()
                if record["configuration"] != original:
                    return "interrupted", "Document configuration changed; verified files retained"
                if stop():
                    if shutdown.is_set() and not stopping():
                        return "running", ""
                    raise acquisition_queue.Cancelled()
                if activate:
                    # A transfer started in its window may finish outside it.
                    document_replacement.switch(SOURCE_CATALOG, record, catalog["revision"],
                                                trigger=trigger, job=job["id"])
                    return "completed", "Update activated; publication setting preserved"
                return "completed", "Replacement ready for activation"
    except BlockingIOError:
        return "deferred", "Waiting for source archive worker or storage maintenance"


def _finish_equivalent_update(sid, config):
    with publication.LOCK:
        def restore_profile(live):
            catalog = SOURCE_CATALOG.get()
            record = next((row for row in catalog["sources"] if row["source_id"] == sid), None)
            if not record or zim_jobs.identity(record["configuration"]) not in (zim_jobs.identity(config), live["configuration"]):
                raise ValueError("Source configuration changed; equivalent update requires review")
            fields = {key: live["configuration"].get(key, "") for key in
                      ("source_url", "expected_size_bytes", "sha256", "publisher_sha1", "publisher_md5", "map_etag")
                      if key in live["configuration"] or key in record["configuration"]}
            if any(record["configuration"].get(key, "") != value for key, value in fields.items()):
                SOURCE_CATALOG.mutate("edit", sid, fields, catalog["revision"])
        try:
            live = zim_jobs.finish_equivalent_candidate(sid, config, restore_profile=restore_profile)
        except BlockingIOError:
            return "running", ""
        catalog = SOURCE_CATALOG.get()
        record = next(row for row in catalog["sources"] if row["source_id"] == sid)
        selected = update_discovery_config.settings(record["configuration"])
        if (selected["endpoint"] == live["configuration"]["source_url"]
                and (selected["method"] == "head" and config.get("map_etag")
                     or selected["method"] == "content" and config.get("sha256"))):
            cache_id = update_discovery_config.cache_identity(record["configuration"], live["artifact"]["sha256"])
            observed = update_check_store.load(sid, cache_id)
            # Only replace the discovery evidence for the representation we
            # actually compared. A newer publisher check (or pending recheck)
            # must not be overwritten by a late completion of this transfer.
            if (observed.get("state") == "representation_changed"
                    and observed.get("candidate_url") == live["configuration"]["source_url"]
                    and str(observed.get("candidate_bytes")) == config.get("expected_size_bytes")
                    and (selected["method"] == "head" and observed.get("candidate_etag") == config.get("map_etag")
                         or selected["method"] == "content" and observed.get("candidate_sha256") == config.get("sha256"))
                    and type(observed.get("checked_at")) in (int, float)):
                update_check_store.save(sid, cache_id, dict(state="representation_unchanged",
                    evidence="Complete expanded content matches installed archive; index and publication retained"),
                    now=observed["checked_at"])
        return "completed", "Dataset content unchanged; existing archive and index retained"


def _execute_batch_job(job, stopping, shutdown):
    sid, operation = job["source_id"], job["operation"]
    recovering = job["state"] == "running"
    config = json.loads(job["configuration"])
    if operation in {"delete-files", "remove-source"}:
        if recovering:
            return "interrupted", "Deletion interrupted; review remaining files before retrying"
        if stopping() or shutdown.is_set():
            return "cancelled", ""
        if storage_settings.load_settings() != json.loads(job["storage"]):
            return "failed", "Storage settings changed; review deletion again"
        handler = object.__new__(AdminAPIHandler)
        handler.headers = {"Origin": "internal"}
        outcome = {}
        handler._send_json = lambda status, payload: outcome.update(status=status, payload=payload)
        handler.server = type("DeletionServer", (), {"managed_acquisition_only": True})()
        if operation == "remove-source":
            handler._mutate_source(config, deletion_job=job["id"])
        else:
            handler._delete_downloaded_files(config, deletion_job=job["id"])
        payload = outcome["payload"]
        if outcome["status"] != 200:
            return "failed", payload["error"]
        return "completed", ("Source removed" if operation == "remove-source" else
                             f"Removed {payload['deleted']} file(s)")
    if operation in {"catalog-pdf", "catalog-check", "catalog-asset"}:
        return managed_catalog.execute_job(job, config, stopping, shutdown,
            catalog=SOURCE_CATALOG.get(), acquire=_acquire_document)
    if config.get("document") is True and operation in {"automatic-update", "download-update", "publish-update"}:
        return _execute_document_update(job, config, stopping, shutdown)
    if operation == "automatic-update" or (operation == "download-update" and config.get("publish_once") is True):
        return _execute_automatic_update(job, config, stopping, shutdown)
    if operation != "download-update":
        config = update_discovery_config.migrate_periodic(config)
    kind = config["original"]["format"] if operation == "download-update" else config["format"]

    if operation == "kolibri":
        settings = storage_settings.load_settings()
        if settings != json.loads(job["storage"]):
            raise ValueError("Storage settings changed; review and queue again")
        record = next((row for row in SOURCE_CATALOG.get()["sources"] if row["source_id"] == sid), None)
        manager = kolibri_admin.configured()
        if not record or record["configuration"] != config.get("original") or manager is None:
            raise ValueError("Educational source configuration changed or runtime unavailable")
        if recovering:
            return "interrupted", "Educational transfer stopped; review source before queuing again"
        reviewed = manager.reviewed(sid)
        if json.loads(json.dumps(asdict(reviewed))) != config["selection"]:
            raise ValueError("Reviewed educational selection changed")
        manager.download(sid, reviewed, stop=lambda: stopping() or shutdown.is_set())
        return "completed", ""

    def stop_document():
        return stopping() or shutdown.is_set()

    if operation in {"pdf", "epub"}:
        with publication.LOCK:
            settings = storage_settings.load_settings()
            if settings != json.loads(job["storage"]):
                raise ValueError("Storage settings changed; review and queue again")
            catalog = SOURCE_CATALOG.get()
            record = next((item for item in catalog["sources"] if item["source_id"] == sid), None)
            if not record or (operation != "download-update" and record["configuration"] != config):
                raise ValueError("Source configuration changed; review the catalog before retrying")
            if stopping():
                raise acquisition_queue.Cancelled()
            if recovering:
                return "interrupted", "Document transfer stopped; review the source before queuing again"
            _batch_job(record, publication.load())
            if _batch_available(settings, {kind}) < job["bytes"]:
                raise ValueError("Free space fell below the reserved download size")
            if shutdown.is_set():
                return "running", ""
        try:
            _acquire_document(sid, record, config, catalog["revision"], operation == "epub",
                              {}, stop=stop_document, activity_trigger="batch")
        except acquisition_queue.Cancelled:
            if shutdown.is_set() and not stopping():
                return "running", ""
            raise
        return "completed", ""

    with publication.LOCK:
        settings = storage_settings.load_settings()
        if settings != json.loads(job["storage"]):
            raise ValueError("Storage settings changed; review and queue again")
        catalog = SOURCE_CATALOG.get()
        record = next((item for item in catalog["sources"] if item["source_id"] == sid), None)
        if not record or (operation != "download-update" and record["configuration"] != config):
            raise ValueError("Source configuration changed; review the catalog before retrying")
        if operation == "publish-update":
            if stopping():
                raise acquisition_queue.Cancelled()
            try:
                is_published = _publish_queued_update(sid, config, recovering, activity_trigger="batch")
            except BlockingIOError:
                return ("running" if recovering else "queued",
                        "Waiting for source archive worker or storage maintenance")
        if operation != "publish-update":
            replacement = operation in {"replacement", "download-update"}
            inspect = zim_jobs.candidate_status if replacement else zim_jobs.status
            if operation == "download-update":
                if stopping() and not recovering:
                    raise acquisition_queue.Cancelled()
                try:
                    config, current = _prepare_queued_update(sid, record, catalog["revision"], config)
                except BlockingIOError:
                    return "running" if recovering else "queued", ""
            else:
                current = inspect(sid) if recovering else None
            finished = "verified" if replacement else "completed"
            if current and current["configuration"] != zim_jobs.identity(config):
                raise ValueError("ZIM job configuration changed")
            if current and current["state"] == "equivalent" and operation == "download-update":
                return _finish_equivalent_update(sid, config)
            if current and current["state"] == finished:
                return "completed", "Replacement ready for activation" if replacement else ""
            if stopping() and not (current and current["state"] in zim_jobs.ACTIVE):
                raise acquisition_queue.Cancelled()
            if not replacement and publication.load().get(sid):
                raise ValueError("Source was published after the download was queued")
            if not recovering and operation != "download-update":
                _batch_job(record, publication.load())
            if not current or current["state"] not in zim_jobs.ACTIVE:
                if current and current.get("restart_pending") is False:
                    return "interrupted", "Explicit stop retained; review source"
                if current and current["state"] not in {"prepared", "paused", "interrupted"}:
                    return current["state"] if current["state"] in {"failed", "cancelled"} else "interrupted", "Review the existing ZIM job"
                try:
                    with zim_jobs.worker_lock(source_id=sid):
                        pass
                except BlockingIOError:
                    return "running" if recovering else "queued", ""
                staging_id = sid + "-candidate" if replacement else sid
                retained = zim_jobs.staged_size(staging_id) if current else 0
                if _batch_available(settings, {kind}) < max(0, job["bytes"] - retained):
                    raise ValueError("Free space fell below the reserved download size")
                try:
                    if replacement:
                        zim_jobs.start_candidate_acquisition(sid, config, activity_trigger="batch",
                            **({"recovering": True} if current and current.get("restart_pending") else {}),
                            **({"compare_equivalent": True} if operation == "download-update" and kind == "csv" and config.get("data_index") else {}))
                    else:
                        if current and current.get("restart_pending"):
                            if retained and retained == current.get("expected_bytes"):
                                zim_jobs.revalidate(sid, config)
                            else:
                                zim_jobs.start(sid, config, recovering=True, activity_trigger="batch")
                        else:
                            zim_jobs.start(sid, config, resume=bool(retained),
                                           restart=current is not None and not retained, activity_trigger="batch")
                except BlockingIOError:
                    return "running" if recovering else "queued", ""
    if operation == "publish-update":
        if kind == "zim" and is_published and not zim_refresh.reconcile_activation(
                lambda: SOURCE_CATALOG.get()["sources"], source_id=sid, configuration=config):
            return "failed", "Reader could not serve the update; review the replacement status"
        zim_jobs.confirm_activation(sid, config, trigger="batch")
        return "completed", "Update activated; publication setting preserved"
    while not shutdown.is_set():
        current = inspect(sid)
        if not current:
            raise ValueError("ZIM job record unavailable")
        if current["state"] not in zim_jobs.ACTIVE:
            if current["state"] == "equivalent" and operation == "download-update":
                return _finish_equivalent_update(sid, config)
            if current["state"] == finished:
                return "completed", "Replacement ready for activation" if replacement else ""
            state = current["state"] if current["state"] in {"failed", "cancelled"} else "interrupted"
            return state, current.get("error", current.get("detail", ""))[:300]
        if stopping() and current["state"] not in {"cancelling", "publishing", "pausing"}:
            try:
                if replacement:
                    zim_jobs.cancel_candidate_acquisition(sid, config)
                else:
                    zim_jobs.control(sid, config, "cancel-keep")
            except ValueError:
                # Transfer may have reached a terminal state before cancellation.
                pass
        shutdown.wait(1)
    return "running", ""


class AdminAPIHandler(BaseHTTPRequestHandler):
    """Minimal HTTP handler for the admin API."""

    def handle_one_request(self) -> None:
        # HTML, static assets, redirects and streamed readers also write to
        # the client socket. End the request cleanly when the peer leaves.
        # JSON retains its narrower guard to prevent callers treating a
        # disconnected response as an application/storage failure.
        try:
            super().handle_one_request()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True
            logging.getLogger(__name__).debug("Client disconnected during HTTP request")

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        super().end_headers()

    def _guard(self, *, post: bool = False) -> bool:
        """Strict host, Basic/client or browser session, origin and CSRF gate."""
        import hmac
        config = getattr(self.server, "axiom_config", None)
        if config is None:
            host, port = self.server.server_address[:2]
            config = security.ServerConfig(host, port, frozenset({
                f"{host}:{port}", f"localhost:{port}"
            }))
        hosts = self.headers.get_all("Host", [])
        if len(hosts) != 1 or not (security.valid_public_host(hosts[0]) if config.proxied else hosts[0].lower() in config.allowed_hosts):
            self._send_json(400, {"error": "invalid host"})
            return False
        # Reject cross-origin browser writes before any authentication
        # negotiation: a 403 is unambiguous and never triggers a Basic modal.
        if post and self.headers.get("Sec-Fetch-Site") in {"cross-site", "same-site"}:
            self._send_json(403, {"error": "cross-origin request rejected"})
            return False
        public_paths = set(PUBLIC_ICON_PATHS) | {
            "/", "/index.html", "/health", "/health/", "/api/pdf-reader.mjs", "/api/update-notifications.js",
            "/api/tools/morse", "/api/tools/morse.js", "/api/notices"}
        if not post and (self.path in public_paths or self.path == "/admin/login"
                         or self.path.split("?", 1)[0] in {"/", "/index.html", "/search"}
                         or managed_catalog.ROUTE.fullmatch(self.path.split("?", 1)[0])
                         or catalog_asset.ROUTE.fullmatch(self.path)
                         or pdf_source.ROUTE.fullmatch(self.path) or epub_source.ROUTE.fullmatch(self.path)
                         or pmtiles_source.ROUTE.fullmatch(self.path) or _map_asset_path(self.path)
                         or structured_source.ROUTE.fullmatch(self.path.split("?", 1)[0])
                         or ZIM_READER_ROUTE.fullmatch(self.path) or PDFJS_ASSET.fullmatch(self.path)
                         or self.path in {"/internal/publication/zim", "/internal/publication/kolibri", "/internal/publication/kolibri-alternate"}):
            return True

        if post and self.path == "/api/update-notifications":
            scheme = self.headers.get("X-Forwarded-Proto", "") if config.proxied else "http"
            if (scheme not in {"http", "https"} or
                    self.headers.get_all("Origin", []) != [scheme + "://" + hosts[0].lower()]):
                self._send_json(403, {"error": "same-origin request required"})
                return False
            if self.headers.get_content_type() != "application/json":
                self._send_json(415, {"error": "application/json required"})
                return False
            lengths = self.headers.get_all("Content-Length", [])
            if (len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,4}", lengths[0])
                    or int(lengths[0]) > 1024 or self.headers.get("Transfer-Encoding")):
                self._send_json(400, {"error": "invalid request length"})
                return False
            return True

        # The login submission is public, but still passes all content-type,
        # size, host, fetch-site and mandatory same-origin checks below.
        form_login = post and self.path == "/admin/login"
        login = form_login or (post and self.path == "/api/admin/login")
        auth = self.headers.get_all("Authorization", [])
        local_hosts = {f"{config.host}:{config.port}", f"localhost:{config.port}"}
        if config.port == 80:
            local_hosts.update({config.host, "localhost"})
        self._session_csrf = None
        self._session_token = None
        # Browsers must use revocable sessions, not cached HTTP Basic
        # credentials that cannot be cleared by the application's Sign out.
        # Preserve Basic for explicit nonbrowser clients and deploy probes.
        browser_admin_navigation = (not post and self.path.rstrip("/") in {
            "/admin", "/admin/sources", "/admin/add-content", "/admin/maps", "/admin/settings", "/admin/groupings", "/admin/organization", "/admin/appearance", "/admin/updates", "/admin/activity"
        } and "text/html" in self.headers.get("Accept", "").lower())
        # Browser background fetches may omit Sec-Fetch-Mode (notably older
        # clients and some proxied requests). Other browser-only headers must
        # still prevent a Basic challenge after the session cookie expires.
        browser_request = (browser_admin_navigation or
                           self.headers.get("Sec-Fetch-Mode") in {
                               "navigate", "cors", "same-origin"
                           } or bool(self.headers.get("Sec-Fetch-Site"))
                           or bool(self.headers.get("Sec-Fetch-Dest"))
                           or bool(self.headers.get("Cookie"))
                           # Some programmatic Basic clients legitimately send
                           # Origin for CSRF validation. A bare Origin/Referer
                           # without browser fetch metadata is browser-like only
                           # when no explicit Authorization header is supplied.
                           or (not auth and (bool(self.headers.get("Origin"))
                                             or bool(self.headers.get("Referer")))))
        basic = ((config.store is None or not browser_request) and len(auth) <= 1 and
                 not (config.store is None and hosts[0].lower() not in local_hosts)
                 and config.authorized(auth[0] if auth else None))
        if not basic and (not auth or browser_request) and config.store is not None:
            token = admin_sessions.token_from_headers(self.headers)
            csrf = ADMIN_SESSIONS.authenticate(token, config.store)
            if csrf is not None:
                self._session_csrf, self._session_token = csrf, token
        if not login and not basic and self._session_csrf is None:
            if not post and self.path.rstrip("/") in {
                    "/admin", "/admin/sources", "/admin/add-content", "/admin/maps", "/admin/settings", "/admin/groupings", "/admin/organization", "/admin/appearance", "/admin/updates", "/admin/activity"}:
                # Real browser navigation advertises HTML; render the branded
                # login. Legacy curl/API probes still receive their expected
                # 401 Basic challenge, preserving fixed deploy preflight checks.
                accepts = self.headers.get_all("Accept", [])
                browser_navigation = (len(accepts) == 1 and any(
                    mime.strip().split(";", 1)[0].strip().lower() == "text/html"
                    for mime in accepts[0].split(",")
                ))
                if browser_navigation:
                    self.send_response(303)
                    self.send_header("Location", "/admin/login")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return False
            # Browser fetches never receive a native Basic challenge; explicit
            # API clients can still discover/challenge the legacy Basic realm.
            if browser_request:
                self._send_json(401, {"error": "administrator sign in required"})
            else:
                self.send_response(401)
                self.send_header("WWW-Authenticate", 'Basic realm="The Axiom", charset="UTF-8"')
                self.send_header("Content-Length", "0")
                self.end_headers()
            return False
        if post:
            origins = self.headers.get_all("Origin", [])
            scheme = self.headers.get("X-Forwarded-Proto", "") if config.proxied else "http"
            if scheme not in {"http", "https"}:
                self._send_json(400, {"error": "invalid proxy scheme"})
                return False
            if (len(origins) > 1 or
                    (origins and origins[0] != scheme + "://" + hosts[0].lower()) or
                    self.headers.get("Sec-Fetch-Site") in {"cross-site", "same-site"}):
                self._send_json(403, {"error": "cross-origin request rejected"})
                return False
            if login or self._session_csrf is not None:
                if not origins:
                    self._send_json(403, {"error": "same-origin request required"})
                    return False
            # Native login has no session CSRF header and requires an exact Origin.
            if self._session_csrf is not None and not form_login:
                provided = self.headers.get_all("X-Axiom-CSRF", [])
                if (len(provided) != 1 or len(provided[0]) > 256 or
                        not hmac.compare_digest(provided[0], self._session_csrf)):
                    self._send_json(403, {"error": "invalid request token"})
                    return False
            upload = self.path == "/api/pdf-upload"
            formats = self.headers.get_all("X-Document-Format", []) if upload else []
            content_type = ("application/epub+zip" if formats == ["epub"] else "application/pdf") if upload else "application/json"
            if form_login:
                content_type = "application/x-www-form-urlencoded"
            if self.headers.get_content_type() != content_type:
                self._send_json(415, {"error": content_type + " required"})
                return False
            lengths = self.headers.get_all("Content-Length", [])
            if (len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,8}", lengths[0]) or
                    int(lengths[0]) > (pdf_source.MAX_BYTES if upload else 16384) or self.headers.get("Transfer-Encoding")):
                self._send_json(400, {"error": "invalid request length"})
                return False
        return True

    def setup(self) -> None:
        self.request.settimeout(15)
        super().setup()

    def _send_json(self, status: int, payload: dict[str, Any], *, timings=None) -> None:
        started = time.perf_counter()
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        try:
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            if timings is not None:
                timings["serialize"] = time.perf_counter() - started
                timings["total"] += timings["serialize"]
                self.send_header("Server-Timing", _timing_header(timings))
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            # Navigation and proxy timeouts can abandon a response. Do not
            # let callers mistake socket I/O for storage or queue failure.
            self.close_connection = True
            logging.getLogger(__name__).debug("Client disconnected during JSON response")

    def _read_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    def do_GET(self) -> None:  # noqa: N802 - http.server convention
        if not self._guard():
            return
        if self.path.split("?", 1)[0] == "/api/map-products":
            try:
                params = parse_qs(urlsplit(self.path).query, max_num_fields=3, keep_blank_values=True)
                if set(params) not in ({"role", "bbox"}, {"role", "bbox", "region"}) or any(len(value) != 1 for value in params.values()):
                    raise ValueError("Invalid map product selection")
                bounds = params["bbox"][0].split(",")
                if params["role"][0] not in tnm_catalog.DATASETS or len(bounds) != 4:
                    raise ValueError("Invalid geographic region")
                tnm_catalog._valid_bbox(bounds)
            except ValueError:
                self._send_json(400, {"error": "Invalid map product selection"})
                return
            try:
                if "region" in params:
                    result = tnm_catalog.statewide_products(params["role"][0], bounds, params["region"][0])
                else:
                    result = tnm_catalog.list_products(params["role"][0], bounds)
            except (OSError, TimeoutError, ValueError, json.JSONDecodeError) as exc:
                message = ("USGS catalog timed out; retry the trail product search"
                           if isinstance(exc, TimeoutError) else
                           str(exc) if isinstance(exc, ValueError) and
                           str(exc) == "USGS returned no supported GIS ZIP products for this region" else
                           "USGS product catalog unavailable; retry the selected region")
                self._send_json(502, {"error": message})
            else:
                self._send_json(200, {"products": result})
            return
        if self.path == "/api/update-status":
            try:
                payload = _header_update_status(SOURCE_CATALOG.get())
            except (OSError, sqlite3.Error, catalog_store.CatalogError, ValueError):
                payload = {"error": "Update status unavailable"}
                status = 503
            else:
                status = 200
            try:
                self._send_json(status, payload)
            except (BrokenPipeError, ConnectionResetError):
                pass  # Navigation may abort an in-flight status request.
            return
        if self.path.split("?", 1)[0] == "/api/source-activity":
            try:
                params = parse_qs(self.path.partition("?")[2], max_num_fields=4)
                if set(params) - {"source", "action", "before", "limit"} or any(len(v) != 1 for v in params.values()):
                    raise ValueError("Invalid activity filters")
                def get(key):
                    return params.get(key, [None])[0]
                self._send_json(200, source_activity.query(get("source"), get("action"),
                    int(get("before")) if get("before") else None, int(get("limit") or 50)))
            except ValueError:
                self._send_json(400, {"error": "Invalid activity filters"})
            except (OSError, sqlite3.Error):
                self._send_json(503, {"error": "Source activity unavailable"})
            return
        if self.path == "/api/update-history":
            try:
                self._send_json(200, {"events": source_activity.update_history()})
            except (OSError, sqlite3.Error):
                self._send_json(503, {"error": "Update history unavailable"})
            return
        if self.path == "/api/acquisition-batch":
            try:
                with _DOCUMENT_RETRIES_LOCK:
                    retries = {sid: dict(status) for sid, status in _DOCUMENT_RETRIES.items()}
                result = {"jobs": acquisition_queue.status()}
                if retries:
                    result["document_retries"] = retries
                self._send_json(200, result)
            except (OSError, sqlite3.Error):
                self._send_json(503, {"error": "Batch queue unavailable"})
            return
        if self.path == "/admin/login":
            self._send_admin_login()
            return
        if self.path in PUBLIC_ICON_PATHS:
            filename, mime = PUBLIC_ICON_PATHS[self.path]
            try:
                payload = (PUBLIC_ICON_DIR / filename).read_bytes()
            except OSError:
                self._send_json(404, {"error": "icon unavailable"})
                return
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "public, max-age=3600")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(payload)
            return
        if self.path == "/api/notices":
            try:
                notices = (ADMIN_TEMPLATE_DIR.parent / "NOTICE").read_text(encoding="utf-8")
            except OSError:
                self._send_json(404, {"error": "notices unavailable"})
                return
            artwork = source_catalog.source_artwork_notices(source_catalog.builtin_sources())
            body = (notices + "\n\nPublisher artwork notices\n\n" + "\n\n".join(artwork) + "\n").encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path in {"/api/tools/morse", "/api/tools/morse.js"}:
            is_script = self.path.endswith(".js")
            filename = "morse.js" if is_script else "morse.html.j2"
            body = (ADMIN_TEMPLATE_DIR / filename).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/javascript; charset=utf-8" if is_script else "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; img-src 'self'; connect-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.send_header("Permissions-Policy", "microphone=(self), camera=(), geolocation=()")
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path in {"/api/pdf-reader.mjs", "/api/update-notifications.js"}:
            body = (ADMIN_TEMPLATE_DIR / self.path.rsplit("/", 1)[-1]).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/javascript")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if PDFJS_ASSET.fullmatch(self.path):
            self._serve_pdfjs_asset()
            return
        if _map_asset_path(self.path):
            self._serve_map_asset()
            return
        data_route = structured_source.ROUTE.fullmatch(self.path.split("?", 1)[0])
        if data_route:
            self._serve_structured(*data_route.groups())
            return
        map_route = pmtiles_source.ROUTE.fullmatch(self.path)
        if map_route:
            self._serve_pmtiles(*map_route.groups())
            return
        epub_route = epub_source.ROUTE.fullmatch(self.path)
        if epub_route:
            self._serve_epub(*epub_route.groups())
            return
        catalog_route = managed_catalog.ROUTE.fullmatch(self.path.split("?", 1)[0])
        if catalog_route:
            self._serve_item_catalog(catalog_route.group(1))
            return
        asset_route = catalog_asset.ROUTE.fullmatch(self.path)
        if asset_route:
            self._serve_catalog_asset(*asset_route.groups())
            return
        pdf_route = pdf_source.ROUTE.fullmatch(self.path)
        if pdf_route:
            self._serve_pdf(*pdf_route.groups())
            return
        if self.path.split("?", 1)[0] in {"/", "/index.html", "/search"}:
            search_page = self.path.split("?", 1)[0] == "/search"
            started = time.perf_counter()
            timings = {}
            self._public_timings = timings
            self._public_catalog_snapshot = None
            sources, groups, results, selected = [], [], [], {}
            query, error, code = "", "", 200
            search_source, search_number, start_base = "", 1, 1
            search_mode = ""
            try:
                if len(self.path) > 4096:
                    raise ValueError("Request too long")
                params = parse_qs(urlsplit(self.path).query, keep_blank_values=True,
                                  max_num_fields=8 if search_page else 4, errors="strict")
                allowed = {"category", "collection", "tag", "q"}
                if search_page:
                    allowed.update({"source", "page", "base", "mode"})
                if set(params) - allowed or any(len(values) != 1 for values in params.values()):
                    raise ValueError("Invalid filters")
                query = library_search.validate_query(params.get("q", [""])[0])
                selected = {kind: params[kind][0] for kind in ("category", "collection", "tag")
                            if params.get(kind, [""])[0]}
                if any(not catalog_store.ID_RE.fullmatch(gid) for gid in selected.values()):
                    raise ValueError("Invalid filter ID")
                if search_page:
                    search_source = params.get("source", [""])[0]
                    search_mode = params.get("mode", [""])[0]
                    if (search_mode not in {"", "progressive", "source"}
                            or search_mode == "source" and not search_source
                            or search_mode == "progressive" and search_source):
                        raise ValueError("Invalid search mode")
                    raw_page = params.get("page", ["1"])[0]
                    raw_base = params.get("base", ["1"])[0]
                    if ("source" in params and not catalog_store.ID_RE.fullmatch(search_source)
                            or ("page" in params or "base" in params) and not search_source
                            or raw_base not in {"0", "1"}
                            or not re.fullmatch(r"[1-9][0-9]{0,4}", raw_page)
                            or int(raw_page) > library_search.MAX_PAGE):
                        raise ValueError("Invalid search page")
                    search_number = int(raw_page)
                    start_base = int(raw_base)
                stage = time.perf_counter()
                sources, groups = self._public_library()
                timings["library"] = time.perf_counter() - stage
                if search_page:
                    sources = [source for source in sources if source.get("search_enabled", True)]
                eligible = {source["source_id"] for source in sources}
                for kind, gid in selected.items():
                    plural = "categories" if kind == "category" else kind + "s"
                    group = next((g for g in groups if g["kind"] == plural and g["group_id"] == gid), None)
                    eligible.intersection_update(group["source_ids"] if group else [])
                sources = [source for source in sources if source["source_id"] in eligible]
                if search_source:
                    sources = [source for source in sources if source["source_id"] == search_source]
                if search_page and query and search_mode != "progressive":
                    results = self._search_published_content(query, sources, page=search_number, start_base=start_base)
            except (ValueError, UnicodeError):
                error, code = "Invalid search or filter request.", 400
            except RuntimeError:
                error, code = "Search is busy. Try again.", 503
            if search_mode == "source":
                self._public_timings = None
                self._public_catalog_snapshot = None
                if error:
                    self._send_json(code, {"error": error})
                elif not results:
                    self._send_json(404, {"error": "Search source unavailable"})
                else:
                    group = results[0]
                    self._send_json(200, dict(group, results=[asdict(result) for result in group["results"]]))
                return
            stage = time.perf_counter()
            environment = _admin_template_environment(ADMIN_TEMPLATE_DIR)
            template = environment.get_template("search.html.j2" if search_page else "library.html.j2")
            timings["template_load"] = time.perf_counter() - stage
            stage = time.perf_counter()
            sections = []
            homepage_tiles = None
            if not search_page:
                ordered = sorted(sources, key=lambda source: source.get("homepage_rank", 0))
                if len(selected) == 1:
                    kind, gid = next(iter(selected.items()))
                    plural = "categories" if kind == "category" else kind + "s"
                    group = next((g for g in groups if g["kind"] == plural and g["group_id"] == gid), None)
                    if group:
                        ranks = {sid: index for index, sid in enumerate(group["source_ids"])}
                        ordered.sort(key=lambda source: ranks.get(source["source_id"], len(ranks)))
                elif not selected and not error:
                    try:
                        homepage_tiles = library_layout.tiles(
                            self._public_catalog_snapshot if self._public_catalog_snapshot is not None
                            else SOURCE_CATALOG.get(initialize=False), sources, groups)
                    except (catalog_store.CatalogError, OSError):
                        pass
                sections = self._library_sections(
                    ordered,
                    lambda source: None,
                    any(source.get("preserve_source_order") for source in sources),
                )
            timings["layout"] = time.perf_counter() - stage
            stage = time.perf_counter()
            body = template.render(
                sources=sources, groups=results, filter_groups=groups, selected=selected,
                query=query, error=error, sections=sections, homepage_tiles=homepage_tiles, search_source=search_source,
                artwork_credits={} if search_page else {
                    card["source_id"]: source_catalog.compact_artwork_notices([card])
                    for card in sources
                },
                progressive=search_mode == "progressive").encode("utf-8")
            timings["render"] = time.perf_counter() - stage
            timings["total"] = time.perf_counter() - started
            self._public_timings = None
            self._public_catalog_snapshot = None
            level = logging.WARNING if timings["total"] >= 10 else logging.DEBUG
            logging.getLogger(__name__).log(level, "public_request_timing route=%s %s",
                "/search" if search_page else "/", _timing_header(timings))
            self.send_response(code)
            self.send_header("Server-Timing", _timing_header(timings))
            self.send_header("Content-Type", "text/html; charset=utf-8")
            if search_page:
                self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif ZIM_READER_ROUTE.fullmatch(self.path):
            sid = ZIM_READER_ROUTE.fullmatch(self.path).group(1)
            try:
                records = SOURCE_CATALOG.get()["sources"]
                record = next((r for r in records if r["source_id"] == sid), None)
                location = None
                def resolve_location(route, book):
                    nonlocal location
                    location = publication.reader_location(route, book)
                    return location
                state = zim_catalog.status(record, records, resolve_location=resolve_location) if record else None
                if not state or not state["published"]:
                    self._send_json(403, {"error": "ZIM collection unavailable"})
                    return
                if location is None:
                    self._send_json(503, {"error": "ZIM reader entry unavailable"})
                    return
                # Recheck current intent before redirecting. Direct reader
                # requests independently enforce the acknowledged generation.
                if not publication.load().get(sid, False):
                    self._send_json(403, {"error": "ZIM collection unavailable"})
                    return
            except (OSError, ValueError, catalog_store.CatalogError):
                self._send_json(503, {"error": "ZIM publication state unavailable"})
                return
            self.send_response(302)
            self.send_header("Location", location)
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif self.path in {"/internal/publication/kolibri", "/internal/publication/kolibri-alternate"}:
            try:
                registry = kolibri_publication.configured_registry()
                records = SOURCE_CATALOG.get()["sources"]
                allowed = bool(registry and kolibri_publication.catalog_acknowledged(records, registry)
                    and registry.authorize(self.headers.get("X-Axiom-Original-URI", ""),
                        alternate=self.path.endswith("-alternate")))
            except (OSError, ValueError, catalog_store.CatalogError):
                allowed = False
            self.send_response(204 if allowed else 403)
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif self.path == "/internal/publication/zim":
            uri = self.headers.get("X-Axiom-Original-URI", "")
            try:
                records = SOURCE_CATALOG.get()["sources"]
                allowed = zim_catalog.authorize_reader_uri(records, uri)
            except (OSError, ValueError, catalog_store.CatalogError):
                allowed = False
            self.send_response(204 if allowed else 403)
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif self.path.split("?", 1)[0] == "/api/kolibri":
            started = time.perf_counter()
            timings = {}
            try:
                params = parse_qs(urlsplit(self.path).query)
                sid = params.get("source_id", [""])[0]
                record = next(r for r in SOURCE_CATALOG.get()["sources"] if r["source_id"] == sid)
                timings["catalog"] = time.perf_counter() - started
                stage = time.perf_counter()
                manager = kolibri_admin.configured()
                timings["native_configuration"] = time.perf_counter() - stage
                if manager is None:
                    raise ValueError("Optional native Kolibri service is not configured")
                stage = time.perf_counter()
                if params.get("parent"):
                    result = kolibri_admin.browse(manager, record, params["parent"][0])
                else:
                    result = kolibri_admin.status(manager, record)
                timings["native_status"] = time.perf_counter() - stage
                status = 200
            except (StopIteration, OSError, ValueError, sqlite3.Error):
                status, result = 409, {"error": "Native educational source unavailable"}
            timings["total"] = time.perf_counter() - started
            try:
                self._send_json(status, result, timings=timings)
            except (BrokenPipeError, ConnectionResetError):
                return
            finally:
                _report_admin_timing("/api/kolibri", timings)
        elif self.path == "/api/search-index":
            progress = library_search.document_search.status()
            try:
                failed, unindexed, revision = _search_index_details(
                    library_search.document_search.failures())
            except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
                failed, unindexed, revision = [], [], None
            self._send_json(200, dict(progress, failures=failed, unindexed=unindexed, revision=revision))
        elif self.path == "/api/publication":
            self._send_json(200, {item["source_id"]: state for item, state in self._pdf_publications()}
                            | {item["source_id"]: state for item, state in self._zim_publications()})
        elif self.path.rstrip("/") == "/health":
            self._send_json(200, health_response())
        elif self.path.rstrip("/") in {"/admin", "/admin/sources", "/admin/add-content", "/admin/maps", "/admin/settings", "/admin/groupings", "/admin/organization", "/admin/appearance", "/admin/updates", "/admin/activity"}:
            add_content_page = self.path.rstrip("/") == "/admin/add-content"
            page = {"/admin/settings": "settings", "/admin/groupings": "organization", "/admin/organization": "organization", "/admin/appearance": "organization", "/admin/maps": "maps", "/admin/updates": "updates", "/admin/activity": "activity"}.get(self.path.rstrip("/"), "sources")
            self._send_admin_page(page, add_content_page=add_content_page)
        elif self.path.rstrip("/") == "/api/acquisitions":
            self._send_json(200, self._snapshot())
        elif self.path.rstrip("/") == "/api/storage-status":
            try:
                self._send_json(200, STORAGE_PROBE.status(storage_settings.load_settings()))
            except ValueError:
                self._send_json(503, {"ready": False, "error": "stored settings are invalid"})
        elif self.path == "/api/library-overview":
            try:
                sources = self._source_profiles(SOURCE_CATALOG.get(initialize=False))["sources"]
                enabled = publication.load()
                installed = [source for source in sources if source["installed_verified"]]
                published = sum(bool(enabled.get(source["source_id"])) or bool(source.get("kolibri") and source["kolibri"].get("published"))
                                or bool((source.get("catalog_status") or {}).get("published")) for source in sources)
                archives = {source["artifact"]["filename"]: source["artifact"]["bytes"]
                            for source in installed if source.get("artifact")}
                self._send_json(200, {
                    "total_sources": len(sources), "installed_sources": len(installed),
                    "enabled_sources": published, "disabled_sources": len(sources) - published,
                    "installed_bytes": sum(archives.values()) + sum((source.get("catalog_status") or {}).get("bytes", 0) for source in installed), "revision": RELEASE_REVISION,
                })
            except (OSError, ValueError, KeyError, TypeError):
                self._send_json(503, {"error": "Library overview unavailable"})
        elif self.path == "/api/update-sweep":
            self._send_json(200, kiwix_update_scheduler.manual_status())
        elif self.path == "/api/automatic-update-pause":
            self._send_json(200, {"paused": update_schedule.automatic_paused()})
        elif self.path == "/api/acquisition-preferences":
            try:
                self._send_json(200, {"concurrency": acquisition_queue.concurrency_limit(),
                                      "maximum": acquisition_queue.MAX_LIMIT})
            except (OSError, sqlite3.Error, ValueError):
                self._send_json(503, {"error": "Acquisition preferences unavailable"})
        elif self.path == "/api/update-schedule":
            try:
                self._send_json(200, update_schedule.status())
            except (ValueError, KeyError, TypeError, OSError):
                self._send_json(503, {"error": "Update schedule unavailable"})
        elif self.path.rstrip("/") == "/api/storage-settings":
            try:
                self._send_json(200, storage_settings.load_settings())
            except ValueError:
                self._send_json(500, {"error": "stored settings are invalid"})
        elif self.path.rstrip("/") == "/api/map-overlay-status":
            started = time.perf_counter()
            timings = {}
            try:
                catalog = SOURCE_CATALOG.get()
                timings["catalog"] = time.perf_counter() - started
                overlay_catalog = dict(catalog, sources=[
                    record for record in catalog["sources"]
                    if record["configuration"].get("map_overlay") == "trails"
                ])
                payload = self._source_profiles(overlay_catalog, timings=timings)
                payload["groups"] = []
                for source in payload["sources"]:
                    source["profile"] = {key: value for key, value in source["profile"].items()
                                         if key != "icon_png"}
            except (catalog_store.CatalogError, OSError):
                status = 503
                payload = {"error": "map overlay status unavailable"}
            else:
                status = 200
            timings["total"] = time.perf_counter() - started
            try:
                self._send_json(status, payload, timings=timings)
            except (BrokenPipeError, ConnectionResetError):
                return
            finally:
                _report_admin_timing("/api/map-overlay-status", timings)
        elif self.path.rstrip("/") == "/api/sources":
            started = time.perf_counter()
            timings = {}
            try:
                catalog = SOURCE_CATALOG.get()
                timings["catalog"] = time.perf_counter() - started
                # The editor already holds this catalog. Avoid lifecycle and reader
                # probes for policy-only edits. The write still checks the revision.
                if self.headers.get("X-Axiom-Editor-Revision") == str(catalog["revision"]):
                    payload = {"unchanged": True, "revision": catalog["revision"]}
                else:
                    payload = self._source_profiles(catalog, timings=timings)
                if "sources" in payload and self.headers.get("X-Axiom-Omit-Artwork") == "1":
                    for source in payload["sources"]:
                        source["profile"] = {key: value for key, value in source["profile"].items()
                                             if key != "icon_png"}
                    payload["groups"] = [
                        {key: value for key, value in group.items() if key != "icon_png"}
                        for group in payload.get("groups", [])
                    ]
            except (catalog_store.CatalogError, OSError):
                status = 503
                payload = {"error": "source catalog unavailable; stored data was not replaced"}
            else:
                status = 200
            timings["total"] = time.perf_counter() - started
            try:
                self._send_json(status, payload, timings=timings)
            except (BrokenPipeError, ConnectionResetError):
                # The client disconnected before receiving the status response.
                return
            finally:
                _report_admin_timing("/api/sources", timings)
        elif re.fullmatch(r"/api/jobs/[a-f0-9]{32}", self.path.rstrip("/")):
            job_id = self.path.rstrip("/").rsplit("/", 1)[-1]
            response = job_status_response(job_id)
            if response is None:
                self._send_json(404, {"error": "job not found"})
            else:
                self._send_json(200, response)
        else:
            self._send_json(404, {"error": "not found"})

    @staticmethod
    def _pdf_record(record):
        return record["configuration"].get("format") == "pdf"

    @staticmethod
    def _epub_record(record):
        return record["configuration"].get("format") == "epub"

    @staticmethod
    def _zim_record(record):
        return record["configuration"].get("format") == "zim"

    @staticmethod
    def _archive_record(record):
        return record["configuration"].get("format") in zim_source.ARCHIVE_FORMATS

    def _manage_acquisition_batch(self, data):
        if not self.headers.get("Origin"):
            self._send_json(403, {"error": "same-origin request required"})
            return
        try:
            if data.keys() == {"cancel"} and isinstance(data["cancel"], str) and re.fullmatch("[a-f0-9]{32}", data["cancel"]):
                acquisition_queue.cancel(data["cancel"])
                self._send_json(202, {"accepted": True})
                return
            ids = data.get("source_ids")
            if (data.keys() != {"revision", "source_ids", "confirm"} or data["confirm"] is not True
                    or not self._valid_revision(data["revision"])
                    or not isinstance(ids, list) or not 1 <= len(ids) <= catalog_store.MAX_ENTRIES
                    or any(not isinstance(sid, str) or not catalog_store.ID_RE.fullmatch(sid) for sid in ids)
                    or len(set(ids)) != len(ids)):
                self._send_json(400, {"error": "invalid confirmed batch selection"})
                return
            with publication.LOCK:
                catalog = SOURCE_CATALOG.get()
                if catalog["revision"] != data["revision"]:
                    raise ValueError("Catalog changed; preview the selection again")
                known = {item["source_id"]: item for item in catalog["sources"]}
                if any(sid not in known for sid in ids):
                    raise ValueError("Unknown selected source")
                published = publication.load()
                jobs = []
                for sid in ids:
                    try:
                        jobs.append(_batch_job(known[sid], published))
                    except ValueError as exc:
                        raise ValueError(f"{known[sid]['profile']['title']}: {exc}") from exc
                settings = storage_settings.load_settings()
                accepted = acquisition_queue.enqueue(jobs, lambda: _batch_available(settings, {job["configuration"]["format"] for job in jobs}), settings)
        except (OSError, sqlite3.Error, catalog_store.CatalogError):
            self._send_json(503, {"error": "Batch queue, catalog or storage unavailable"})
            return
        except ValueError as exc:
            self._send_json(409, {"error": str(exc)})
            return
        self._send_json(202, {"job_ids": accepted})

    def _queue_update_batch(self, data):
        if not self.headers.get("Origin"):
            self._send_json(403, {"error": "same-origin request required"})
            return
        operation, selection = data.get("operation"), data.get("selection")
        publish_once = data.get("publish_once", [])
        if (data.keys() - {"publish_once"} != {"operation", "selection", "revision"}
                or not isinstance(publish_once, list)
                or ("publish_once" in data and operation != "download-update")
                or any(not isinstance(sid, str) for sid in publish_once)
                or len(set(publish_once)) != len(publish_once)
                or operation not in ("download-update", "publish-update")
                or not self._valid_revision(data["revision"])
                or not isinstance(selection, dict) or not 1 <= len(selection) <= catalog_store.MAX_ENTRIES
                or not set(publish_once).issubset(selection)
                or any(not catalog_store.ID_RE.fullmatch(sid) or not isinstance(digest, str)
                       or not re.fullmatch(r"[a-f0-9]{32}|[a-f0-9]{40}|[a-f0-9]{64}", digest) for sid, digest in selection.items())):
            self._send_json(400, {"error": "Invalid update selection"})
            return
        rejected = {}
        try:
            with publication.LOCK:
                catalog = SOURCE_CATALOG.get()
                if catalog["revision"] != data["revision"]:
                    raise ValueError("Catalog changed; review the updates again")
                records = {row["source_id"]: row for row in catalog["sources"]}
                jobs = []
                native_accepted = {}
                pending = {job["source_id"] for job in acquisition_queue.status()
                           if job["state"] in acquisition_queue.PENDING}
                for sid, digest in selection.items():
                    try:
                        if sid not in records or sid in pending:
                            raise ValueError("Source is unavailable or already queued")
                        if (operation == "download-update"
                                and update_discovery_config.policy(records[sid]["configuration"])[0] == "disabled"):
                            raise ValueError("Update policy is Disabled; use the individual source controls for a manual update")
                        if records[sid]["configuration"].get("format") == "kolibri":
                            manager = kolibri_admin.configured()
                            if manager is None:
                                raise ValueError("Native educational service unavailable")
                            native_job = manager.read(sid)
                            if operation == "download-update":
                                installed = native_job["installed"]
                                old = manager._selection(installed)
                                selected, review = kolibri_admin.selection(manager, records[sid], list(old.nodes), old.allow_full)
                                if review["metadata_sha256"] != digest or selected.version <= old.version:
                                    raise ValueError("Reviewed educational update changed")
                                kolibri_admin.start_download(manager, records[sid], selected, update=True,
                                                             **({"publish_once": True} if sid in publish_once else {}))
                            else:
                                if (native_job.get("candidate") or {}).get("manifest_sha256") != digest:
                                    raise ValueError("Reviewed educational replacement changed")
                                manager.switch(sid)
                            native_accepted[sid] = "native"
                            continue
                        job = _publisher_update_job(records[sid], digest, operation)
                        if sid in publish_once:
                            job["configuration"].update(publish_once=True, digest=digest)
                        jobs.append(job)
                    except (ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
                        rejected[sid] = str(exc)
                accepted = []
                if jobs:
                    settings = storage_settings.load_settings()
                    available = (lambda: _batch_available(settings, {records[job["source_id"]]["configuration"]["format"] for job in jobs})) if operation == "download-update" else None
                    accepted = acquisition_queue.enqueue(jobs, available, settings)
        except (OSError, sqlite3.Error, catalog_store.CatalogError):
            self._send_json(503, {"error": "Update queue, catalog or storage unavailable"})
            return
        except ValueError as exc:
            self._send_json(409, {"error": str(exc)})
            return
        self._send_json(202, {"queued": dict(zip((job["source_id"] for job in jobs), accepted)) | native_accepted,
                              "rejected": rejected})

    def _acquisition_preview(self, records, ids, *, exact_selection=False):
        rows = []
        for sid in ids:
            record = records[sid]
            configuration = record["configuration"]
            format_name = configuration["format"]
            estimate = {"state": "unsupported"}
            if self._archive_record(record):
                try:
                    estimate = zim_jobs.preview_acquisition(
                        sid, configuration, exact_selection=exact_selection)
                except (OSError, ValueError, KeyError, TypeError):
                    estimate = {"state": "unavailable"}
            elif format_name == "kolibri":
                try:
                    manager = kolibri_admin.configured()
                    selected = manager.reviewed(sid) if manager else None
                    if selected:
                        if isinstance(manager, kolibri_admin.DirectJobs):
                            reviewed, sizes = kolibri_admin.selection(manager, record, selected.nodes, selected.allow_full)
                            if reviewed != selected:
                                raise ValueError("Reviewed native selection changed")
                            estimate = {"state":"estimated", "transfer_bytes":sizes["network_estimate_bytes"],
                                "staging_bytes":sizes["additional_storage_bytes"], "installed_bytes":None,
                                "peak_bytes":sizes["additional_storage_bytes"]}
                        else:
                            size = selected.media_bytes + kolibri_admin.scope.MAX_DATABASE_BYTES
                            estimate = {"state":"estimated","transfer_bytes":selected.media_bytes,
                                "staging_bytes":size,"installed_bytes":None,"peak_bytes":2*size}
                except (OSError, ValueError, KeyError):
                    estimate = {"state":"unsupported"}
            elif self._pdf_record(record) or self._epub_record(record):
                limit = pdf_source.MAX_BYTES if format_name == "pdf" else epub_source.MAX_BYTES
                estimate = _preview_document_acquisition(configuration, byte_limit=limit)
            rows.append(dict(estimate, title=record["profile"]["title"], source_id=sid, format=format_name))
        for format_name in ("pdf", "epub"):
            documents = [row for row in rows if row["format"] == format_name
                         and row["state"] == "estimated"]
            if not documents:
                continue
            sizes = pdf_source.preview_installed_sizes(
                [row["source_id"] for row in documents], format_name)
            for row in documents:
                installed = sizes.get(row["source_id"])
                staging = row["staging_bytes"]
                row["installed_bytes"] = installed
                if installed is not None and staging is not None:
                    row["peak_bytes"] = installed + staging
        return {"sources": rows, "capacity": _preview_capacity(rows)}

    def _zim_publications(self, catalog=None, *, enabled=None):
        catalog = catalog if catalog is not None else SOURCE_CATALOG.get()
        zim_status = zim_catalog.status_for_catalog(catalog["sources"], enabled=enabled)
        for record in catalog["sources"]:
            if enabled is not None and not enabled.get(record["source_id"]):
                continue
            if self._zim_record(record):
                yield record, zim_status(record)

    def _search_published_content(self, query, sources, *, page=1, start_base=1):
        sources = [source for source in sources if source.get("search_enabled", True)]
        names = {source["source_id"]: source["name"] for source in sources
                 if source["category"] not in {"PDF", "EPUB", "Data"}}

        def acknowledged():
            try:
                return zim_catalog.acknowledged_reader_books(SOURCE_CATALOG.get()["sources"])
            except (OSError, ValueError):
                return {}

        targets = {
            sid: (dict(name=names[sid], path=f"/zim/content/{book}/",
                       book_id=book, port=zim_catalog.GENERIC_READER["port"]), library_search.KIWIX_ADAPTER)
            for book, sid in acknowledged().items() if sid in names
        }
        def current_documents():
            try:
                with publication.LOCK:
                    enabled = publication.load()
                    return {
                        record["source_id"]: record["configuration"]
                        for record in SOURCE_CATALOG.get()["sources"]
                        if enabled.get(record["source_id"])
                        and (self._pdf_record(record) or self._epub_record(record))
                    }
            except (OSError, ValueError):
                return {}

        configs = current_documents()
        for source in sources:
            sid = source["source_id"]
            config = configs.get(sid)
            if not config:
                continue
            kind = config["format"]
            adapter = pdf_source if kind == "pdf" else epub_source
            try:
                artifact = adapter.pin(sid, config)
            except ValueError:
                continue
            targets[sid] = (dict(name=source["name"], kind=kind, artifact=artifact,
                                 path=source["entry_path"], author=source.get("author", ""),
                                 description=source.get("description", "")), library_search.DOCUMENT_ADAPTER)

        for source in sources:
            if source["category"] != "Data":
                continue
            sid = source["source_id"]
            snapshot = structured_source.current(SOURCE_CATALOG, sid)
            if snapshot:
                targets[sid] = (dict(name=source["name"], kind="structured", snapshot=snapshot,
                                     path=source["entry_path"]), library_search.STRUCTURED_ADAPTER)

        registry = kolibri_publication.configured_registry()
        def current_kolibri():
            try:
                return kolibri_publication.catalog_acknowledged(SOURCE_CATALOG.get()["sources"], registry)
            except (OSError, ValueError, catalog_store.CatalogError):
                return {}
        if registry:
            education = current_kolibri()
            for source in sources:
                sid = source["source_id"]
                if source["category"] == "Education" and sid in education:
                    targets[sid] = (dict(name=source["name"], kind="kolibri", path="/kolibri/viewcontent",
                        database=registry.database, channel_id=education[sid]["channel_id"],
                        identity=education[sid]), library_search.KOLIBRI_ADAPTER)

        parents = {r["source_id"]: r for r in SOURCE_CATALOG.get()["sources"]}
        for source in sources:
            sid = source["source_id"]
            if source["category"] == "Catalog" and sid in parents:
                targets[sid] = (dict(name=source["name"], path=source["entry_path"],
                    kind="catalog", entries=managed_catalog.safe_entries(parents[sid])),
                    library_search.Adapter("Catalog metadata and PDF text", managed_catalog.search_items))

        def allowed(sid, route):
            if route.get("kind") == "catalog":
                parent = next((r for r in SOURCE_CATALOG.get()["sources"] if r["source_id"] == sid), None)
                return bool(parent and managed_catalog.safe_entries(parent) == route["entries"])
            if route.get("kind") == "kolibri":
                return current_kolibri().get(sid) == route["identity"]
            if route.get("kind") == "structured":
                return structured_source.current(SOURCE_CATALOG, sid) == route["snapshot"]
            if "artifact" in route:
                config = current_documents().get(sid)
                adapter = pdf_source if route["kind"] == "pdf" else epub_source
                try:
                    return (config is not None and adapter.pin(sid, config) == route["artifact"]
                            and adapter.ready(route["artifact"], verify=False))
                except ValueError:
                    return False
            return acknowledged().get(route["book_id"]) == sid

        results = library_search.search(query, self._publication_snapshot, targets=targets, allowed=allowed,
                                        page=page, start_base=start_base)
        return results

    @staticmethod
    def _library_sections(items, section_for, preserve_order):
        if preserve_order:
            return [(section, list(members)) for section, members in groupby(items, section_for)]
        sections = {}
        for item in items:
            sections.setdefault(section_for(item), []).append(item)
        if len(sections) > 1 and None in sections:
            sections[None] = sections.pop(None)
        return list(sections.items())

    def _library_order(self, catalog, published_ids=None):
        layout = catalog.get("library_layout", {})
        order = list(dict.fromkeys([
            *layout.get("source_order", []),
            *(record["source_id"] for record in catalog["sources"]
              if self._pdf_record(record) or self._epub_record(record)),
            *(record["source_id"] for record in catalog["sources"] if self._archive_record(record)),
            *(record["source_id"] for record in catalog["sources"] if record["configuration"].get("format") == "kolibri"),
            *(record["source_id"] for record in catalog["sources"]),
        ]))
        return order

    def _public_library(self):
        """Return only published sources and groups containing those sources."""
        timings = getattr(self, "_public_timings", None)
        stage = time.perf_counter()

        def mark(name):
            nonlocal stage
            now = time.perf_counter()
            if timings is not None:
                timings[name] = now - stage
            stage = now

        with publication.LOCK:
            mark("publication_lock")
            try:
                catalog = SOURCE_CATALOG.get()
                enabled = publication.load()
            except (catalog_store.CatalogError, OSError, ValueError):
                return [], []
        if timings is not None:
            self._public_catalog_snapshot = catalog
        mark("catalog")
        sources = []
        for record in catalog["sources"]:
            entries = managed_catalog.safe_entries(record)
            if entries:
                profile = record["profile"]
                sources.append(dict(source_id=record["source_id"], name=profile["title"],
                    catalog_item_count=len(entries),
                    entry_path=managed_catalog.ROUTE_PREFIX+record["source_id"],
                    symbol="M", category="Catalog", description=profile.get("description", ""),
                    icon_png=profile.get("icon_png", ""), language=profile.get("language") or "Unspecified language"))
        mark("managed_items")
        for record, state in self._pdf_publications(catalog, enabled=enabled):
            if state["published"]:
                profile = record["profile"]
                sources.append(dict(source_id=record["source_id"], entry_path=state["entry_path"],
                                    symbol="E" if self._epub_record(record) else "P", category="EPUB" if self._epub_record(record) else "PDF", name=profile["title"],
                                    description=profile.get("description", ""), author=profile.get("author", ""),
                                    icon_png=profile.get("icon_png", ""),
                                    language=profile.get("language") or "Unspecified language"))
        mark("documents")
        for record, state in self._zim_publications(catalog, enabled=enabled):
            if state["published"]:
                profile = record["profile"]
                sources.append(dict(source_id=record["source_id"],
                                    entry_path=state["entry_path"], symbol="Z",
                                    category="Kiwix", name=profile["title"],
                                    description=profile.get("description", ""),
                                    icon_png=profile.get("icon_png", ""),
                                    language=profile.get("language") or "Unspecified language"))
        mark("zim")
        for record in catalog["sources"]:
            if (record["configuration"].get("format") in {"pmtiles", "zip"}
                    and not record["configuration"].get("map_overlay") and enabled.get(record["source_id"])):
                state = pmtiles_source.status(record)
                if state["published"]:
                    profile = record["profile"]
                    sources.append(dict(source_id=record["source_id"], entry_path=state["entry_path"],
                                        symbol="M", category="Map", name=profile["title"],
                                        description=profile.get("description", ""), icon_png=profile.get("icon_png", ""),
                                        language=profile.get("language") or "Unspecified language", search_enabled=False))
        mark("maps")
        for record in catalog["sources"]:
            if record["configuration"].get("format") in structured_source.FORMATS and enabled.get(record["source_id"]):
                state = structured_source.status(record)
                if state["published"]:
                    profile = record["profile"]
                    sources.append(dict(source_id=record["source_id"], entry_path=state["entry_path"],
                                        symbol="D", category="Data", name=profile["title"],
                                        description=profile.get("description", ""), icon_png=profile.get("icon_png", ""),
                                        language=profile.get("language") or "Unspecified language"))
        mark("structured")
        native_registry = kolibri_publication.configured_registry()
        education = kolibri_publication.catalog_acknowledged(catalog["sources"], native_registry)
        for record in catalog["sources"]:
            sid = record["source_id"]
            if sid in education:
                profile = record["profile"]
                try:
                    entry_path = native_registry.channel_link(education[sid]["channel_id"])
                except (OSError, ValueError, sqlite3.Error):
                    continue
                sources.append(dict(source_id=sid, entry_path=entry_path,
                    symbol="K", category="Education", name=profile["title"],
                    description=profile.get("description", ""), icon_png=profile.get("icon_png", ""),
                    language=profile.get("language") or "Unspecified language"))
        mark("education")
        # Verification above can scan large installed documents. Recheck publication
        # intent under its short lock and filter again so unpublishing never leaks.
        with publication.LOCK:
            try:
                currently_enabled = publication.load()
            except (OSError, ValueError):
                return [], []
        sources = [source for source in sources if not enabled.get(source["source_id"]) or
                   currently_enabled.get(source["source_id"])]
        search_disabled = {record["source_id"] for record in catalog["sources"]
                           if record["configuration"].get("search_enabled") == "no"}
        for source in sources:
            if source["source_id"] in search_disabled:
                source["search_enabled"] = False
        ids = {source["source_id"] for source in sources}
        groups = [dict(group, source_ids=[sid for sid in group["source_ids"] if sid in ids])
                  for group in catalog.get("groups", [])]
        groups = sorted((group for group in groups if group["source_ids"]),
                        key=lambda group: (group["name"].casefold(), group["group_id"]))
        layout = catalog.get("library_layout", {})
        order = {sid: position for position, sid in enumerate(self._library_order(catalog))}
        for source in sources:
            sid = source["source_id"]
            source["memberships"] = [group["name"] for group in groups if sid in group["source_ids"]]
            source["homepage_rank"] = order.get(sid, len(order))
            source["preserve_source_order"] = layout.get("preserve_source_order", False)
        mark("groups")
        return sources, groups

    def _pdf_publications(self, catalog=None, *, enabled=None):
        if catalog is None:
            try:
                catalog = SOURCE_CATALOG.get()
            except (catalog_store.CatalogError, OSError):
                return
        if enabled is not None:
            # Public callers provide an intent snapshot. Keep full pin verification,
            # but share mount and directory checks without holding the publication lock.
            candidates = []
            batches = {"pdf": [], "epub": []}
            for record in catalog["sources"]:
                sid = record["source_id"]
                if not enabled.get(sid):
                    continue
                kind = "pdf" if self._pdf_record(record) else "epub" if self._epub_record(record) else None
                if kind is None or not record["configuration"].get("license", "").strip():
                    continue
                artifact = select_lifecycle(sid, record["configuration"])["artifact"]
                if artifact:
                    candidates.append((record, kind, artifact))
                    batches[kind].append(artifact)
            verified = {
                kind: pdf_source.verified_document_batch(batches[kind], format_name=kind, verify=adapter._verify)
                for kind, adapter in (("pdf", pdf_source), ("epub", epub_source))
            }
            for record, kind, artifact in candidates:
                if artifact["filename"] in verified[kind]:
                    adapter = pdf_source if kind == "pdf" else epub_source
                    yield record, {"published": True, "entry_path": adapter.ROUTE_PREFIX + record["source_id"]}
            return
        for record in catalog["sources"]:
            if self._pdf_record(record):
                artifact = select_lifecycle(record["source_id"], record["configuration"])["artifact"]
                yield record, pdf_source.status(record, artifact)
            elif self._epub_record(record):
                artifact = select_lifecycle(record["source_id"], record["configuration"])["artifact"]
                yield record, epub_source.status(record, artifact)

    def _serve_map_asset(self):
        path = _map_asset_path(self.path)
        try:
            body = (ADMIN_TEMPLATE_DIR / "map-assets" / path.rsplit("/", 1)[-1]).read_bytes()
        except OSError:
            self._send_json(404, {"error": "map asset unavailable"})
            return
        self.send_response(200)
        self.send_header("Content-Type", MAP_ASSET_PATHS[path])
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _serve_structured(self, sid, digest, number):
        snapshot = structured_source.current(SOURCE_CATALOG, sid)
        if not snapshot:
            self._send_json(403, {"error": "Data source is not published or unavailable"})
            return
        try:
            params = structured_source.reader_params(self.path, digest, number)
            with structured_source.open_dataset(snapshot) as dataset:
                context = structured_source.reader_context(dataset, snapshot, params)
                body = Environment(loader=FileSystemLoader(ADMIN_TEMPLATE_DIR), autoescape=True).get_template(
                    "structured-reader.html.j2").render(**context).encode()
            # A replacement or unpublish while rendering invalidates the response.
            if structured_source.current(SOURCE_CATALOG, sid) != snapshot:
                raise ValueError("Data source changed")
        except (ValueError, UnicodeError):
            self._send_json(400, {"error": "Invalid record, filter, or dataset"})
            return
        except (OSError, RuntimeError, TimeoutError):
            self._send_json(503, {"error": "Data source temporarily unavailable"})
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _serve_pmtiles(self, sid, archive):
        # PMTiles only needs bounded random-access reads; refuse whole-archive GETs.
        try:
            with publication.LOCK, ExitStack() as files:
                record = next((item for item in SOURCE_CATALOG.get()["sources"]
                               if item["source_id"] == sid and item["configuration"]["format"] in {"pmtiles", "zip"}), None)
                if not record or not pmtiles_source.status(record)["published"]:
                    raise ValueError("Map not published")
                job = zim_jobs.status(sid)
                original = zim_jobs.installed(job, job["configuration"])
                artifact = (pmtiles_source.installed_overlay(job)
                            if job["configuration"]["format"] == "zip" else original)
                if not artifact:
                    raise ValueError("Map unavailable")
                if not archive:
                    records = SOURCE_CATALOG.get()["sources"]
                    overlays = pmtiles_source.published_overlays(records)
                    basemap = record
                    if record["configuration"].get("map_overlay"):
                        basemap = next((item for item in records
                                        if item["configuration"].get("format") == "pmtiles"
                                        and not item["configuration"].get("map_overlay")
                                        and pmtiles_source.status(item)["published"]), None)
                        if basemap is None:
                            raise ValueError("Basemap unavailable")
                    body = Environment(loader=FileSystemLoader(ADMIN_TEMPLATE_DIR), autoescape=True).get_template(
                        "map-reader.html.j2").render(
                            record=record, path=pmtiles_source.status(basemap)["path"] + "/map.pmtiles",
                            overlays=overlays, selected_overlay=record["source_id"] if record != basemap else "").encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:; connect-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; frame-ancestors 'none'; base-uri 'none'")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                total = artifact["bytes"]
                etag = '"' + artifact["sha256"] + '"'
                match = re.fullmatch(r"bytes=([0-9]{1,13})-([0-9]{1,13})", self.headers.get("Range", ""))
                start, end = map(int, match.groups()) if match else (-1, -1)
                end = min(end, total - 1)
                if not 0 <= start <= end < total or end - start + 1 > 16 * 1024 * 1024:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{total}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if self.headers.get("If-Match") not in (None, etag, "*"):
                    self.send_response(412)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                parent, mount, _ = files.enter_context(pdf_source._directory("library", format_name="pmtiles"))
                stream = files.enter_context(
                    pdf_source._file(parent, mount, artifact["filename"], artifact["bytes"])
                    if job["configuration"]["format"] == "zip"
                    else zim_jobs.open_installed_archive(parent, mount, job, artifact))
                stream.seek(start)
                body = stream.read(end - start + 1)
                if len(body) != end - start + 1:
                    raise ValueError("Incomplete map range")
        except (OSError, ValueError, KeyError, TypeError):
            self._send_json(403, {"error": "map unavailable"})
            return
        self.send_response(206)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Range", f"bytes {start}-{end}/{total}")
        self.send_header("ETag", etag)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            # Panning and zooming routinely cancel outstanding tile requests.
            pass

    def _serve_pdfjs_asset(self):
        """Serve only trusted installed renderer assets, never arbitrary host files."""
        relative = self.path[len(PDFJS_PREFIX):]
        parts = relative.split("/")
        if any(part in {"", ".", ".."} for part in parts):
            self._send_json(404, {"error": "asset not found"})
            return
        types = {".mjs": "text/javascript", ".js": "text/javascript",
                 ".css": "text/css", ".wasm": "application/wasm",
                 ".bcmap": "application/octet-stream", ".pfb": "application/octet-stream",
                 ".ttf": "font/ttf", ".otf": "font/otf", ".icc": "application/octet-stream",
                 ".json": "application/json", ".ftl": "text/plain",
                 ".svg": "image/svg+xml", ".png": "image/png"}
        try:
            root = PDFJS_ROOT.resolve(strict=True)
            path = (root / relative).resolve(strict=True)
            if not path.is_relative_to(root) or path.suffix not in types or not path.is_file():
                raise ValueError("not an asset")
            if path.stat().st_size > 32 * 1024 * 1024:
                raise ValueError("asset too large")
            body = path.read_bytes()
        except (OSError, ValueError):
            self._send_json(404, {"error": "PDF.js asset unavailable"})
            return
        self.send_response(200)
        self.send_header("Content-Type", types[path.suffix])
        self.send_header("Content-Length", str(len(body)))
        # A dedicated worker inherits its own response CSP. Permit only
        # local renderer imports and font/CMap requests, never remote fetches.
        policy = "default-src 'none'"
        if relative == "build/pdf.worker.mjs":
            policy += "; script-src 'self'; connect-src 'self'"
        self.send_header("Content-Security-Policy", policy)
        self.end_headers()
        self.wfile.write(body)

    def _serve_epub(self, sid, resource, size):
        try:
            with publication.LOCK:
                if not publication.load().get(sid):
                    raise ValueError("unpublished")
                record = next((item for item in SOURCE_CATALOG.get()["sources"]
                               if item["source_id"] == sid and self._epub_record(item)), None)
                if record is None:
                    raise ValueError("unknown EPUB")
                artifact = epub_source.pin(sid, record["configuration"])
                with epub_source.installed(artifact, verify=False) as stream:
                    data = stream.read(artifact["bytes"] + 1)
                # Validate the exact immutable byte snapshot that will be served.
                epub_source._verify(BytesIO(data), artifact)
            if resource == "document.epub":
                body = data
            else:
                index = int(resource.split("/")[1]) if resource else 0
                content, labels = epub_source.chapter_content(data, index)
                environment = Environment(loader=FileSystemLoader(ADMIN_TEMPLATE_DIR), autoescape=True)
                body = environment.get_template("epub-reader.html.j2").render(
                    record=record, base=epub_source.ROUTE_PREFIX + sid, chapter=index,
                    labels=labels, content=content, size=size or "medium").encode("utf-8")
        except (OSError, ValueError):
            self._send_json(403, {"error": "document unavailable"})
            return
        self.send_response(200)
        if resource == "document.epub":
            self.send_header("Content-Type", "application/epub+zip")
            self.send_header("Content-Disposition", f'attachment; filename="{sid}.epub"')
        else:
            self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Security-Policy", "default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; object-src 'none'; sandbox allow-downloads")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _serve_item_catalog(self, sid):
        with publication.LOCK:
            try:
                parent = next((r for r in SOURCE_CATALOG.get()["sources"] if r["source_id"] == sid), None)
            except (OSError, ValueError):
                self._send_json(403, {"error": "catalog unavailable"})
                return
            entries = managed_catalog.safe_entries(parent) if parent else []
            if not entries:
                self._send_json(403, {"error": "catalog unavailable"})
                return
            try:
                params = parse_qs(urlsplit(self.path).query, max_num_fields=3, keep_blank_values=True)
                query = library_search.validate_query(params.get("q", [""])[0])
                page = int(params.get("page", ["1"])[0])
                representation = params.get("view", ["html"])[0]
                if (set(params) - {"q", "page", "view"} or any(len(v) != 1 for v in params.values())
                        or not 1 <= page <= 5000 or representation not in {"html", "json"}):
                    raise ValueError("Invalid catalog query")
            except ValueError:
                self._send_json(400, {"error": "invalid catalog query"})
                return
            matches = [e for e in entries if not query or all(t in " ".join(
                [e["item"]["title"], e["item"]["description"], *e["item"]["places"],
                 *e["item"]["keywords"]]).casefold() for t in query.casefold().split())]
            page_size = 25 if representation == "json" else 50
            batch = matches[(page-1)*page_size:page*page_size]
            more = page*page_size < len(matches)
            if representation == "json":
                # Return only public display fields, never the private item,
                # source configuration, download URL or artifact ledger.
                self._send_json(200, dict(items=[dict(title=e["item"]["title"], path=e["path"],
                    places=e["item"]["places"], edition=e["item"]["edition"]) for e in batch],
                    page=page, total=len(matches), more=more, published_count=len(entries)))
                return
            body = Environment(loader=FileSystemLoader(ADMIN_TEMPLATE_DIR), autoescape=True).get_template(
                "catalog-reader.html.j2").render(parent=parent, entries=batch,
                    query=query, page=page, total=len(matches), more=more).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def _serve_catalog_asset(self, sid, original):
        with ExitStack() as files:
            try:
                with publication.LOCK:
                    if not publication.load().get(sid):
                        raise ValueError
                    record = managed_catalog.public_record(SOURCE_CATALOG.get(), sid)
                    if not record:
                        raise ValueError
                    artifact = catalog_asset.pin(sid, record["configuration"])
                    stream = files.enter_context(catalog_asset.installed(artifact, verify=True))
                    kind = artifact["format"]
                    dimensions = catalog_asset.jpeg_dimensions(stream) if kind == "jpeg" and not original else None
            except (OSError, ValueError):
                self._send_json(403, {"error": "catalog asset unavailable"})
                return
            if not original:
                body = Environment(loader=FileSystemLoader(ADMIN_TEMPLATE_DIR), autoescape=True).get_template(
                    "catalog-asset-reader.html.j2").render(record=record, kind=kind,
                        path=catalog_asset.ROUTE_PREFIX+sid+"/original",
                        dimensions=dimensions, size=artifact["bytes"]).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Content-Security-Policy", "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg" if kind == "jpeg" else "application/zip")
            self.send_header("Content-Disposition", ('inline' if kind == "jpeg" else 'attachment') + f'; filename="{sid}.{kind}"')
            self.send_header("Content-Security-Policy", "sandbox; default-src 'none'")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(artifact["bytes"]))
            self.end_headers()
            remaining = artifact["bytes"]
            while remaining and (block := stream.read(min(remaining, pdf_source.CHUNK))):
                self.wfile.write(block)
                remaining -= len(block)

    def _serve_pdf(self, sid, document):
        with ExitStack() as files:
            try:
                with publication.LOCK:
                    if not publication.load().get(sid):
                        raise ValueError
                    record = next((item for item in SOURCE_CATALOG.get()["sources"]
                                   if item["source_id"] == sid and self._pdf_record(item)), None)
                    child = record is None
                    if child:
                        record = managed_catalog.public_record(SOURCE_CATALOG.get(), sid)
                    if record is None:
                        raise ValueError
                    artifact = pdf_source.pin(sid, record["configuration"],
                        max_bytes=managed_catalog.LIMIT if child else pdf_source.MAX_BYTES)
                    stream = files.enter_context(pdf_source.installed(artifact, verify=True))
            except (OSError, ValueError):
                self._send_json(403, {"error": "document unavailable"})
                return
            if not document:
                environment = Environment(loader=FileSystemLoader(ADMIN_TEMPLATE_DIR), autoescape=True)
                body = environment.get_template("pdf-reader.html.j2").render(
                    record=record, path=self.path + "/document.pdf").encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self'; connect-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data: blob:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; object-src 'none'")
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/pdf")
            self.send_header("Content-Disposition", f'inline; filename="{sid}.pdf"')
            self.send_header("Content-Security-Policy", "sandbox; default-src 'none'")
            self.send_header("Content-Length", str(artifact["bytes"]))
            self.end_headers()
            remaining = artifact["bytes"]
            while remaining and (block := stream.read(min(remaining, pdf_source.CHUNK))):
                self.wfile.write(block)
                remaining -= len(block)

    def _snapshot(self):
        monitor = getattr(self.server, "acquisition_monitor", None)
        try:
            if monitor:
                snap = monitor.snapshot()
                jobs = snap["acquisitions"]
                if (type(snap["stale"]) is bool and isinstance(jobs, list)
                        and all(isinstance(job, dict) and isinstance(job.get("source_id"), str)
                                for job in jobs)):
                    return snap
            elif getattr(self.server, "managed_acquisition_only", False):
                return {"acquisitions": [], "stale": False}
        except Exception:
            pass
        return {"acquisitions": [], "stale": True}

    @staticmethod
    def _matched_snapshot(snapshot, artifacts):
        jobs = []
        for job in snapshot["acquisitions"]:
            artifact = artifacts.get(job["source_id"])
            if artifact and all(job.get(field) == artifact[key] for field, key in (
                    ("filename", "filename"), ("expected_bytes", "bytes"), ("sha256", "sha256"))):
                jobs.append(job)
        return dict(snapshot, acquisitions=jobs)

    @staticmethod
    def _lifecycles(catalog):
        return {record["source_id"]: select_lifecycle(record["source_id"], record["configuration"])
                for record in catalog["sources"]}

    def _publication_snapshot(self):
        try:
            catalog = SOURCE_CATALOG.get()
            lifecycles = self._lifecycles(catalog)
            snapshot = self._matched_snapshot(self._snapshot(), {sid: life["artifact"] for sid, life in lifecycles.items()})
            return dict(snapshot, sources=catalog["sources"])
        except (catalog_store.CatalogError, OSError):
            return {"acquisitions": [], "stale": True}

    def _source_profiles(self, catalog, *, timings=None, archive_checks=None, document_checks=None):
        profile_started = time.perf_counter()
        snapshot = self._snapshot()
        lifecycles = self._lifecycles(catalog)
        artifacts = {sid: life["artifact"] for sid, life in lifecycles.items()}
        if timings is not None:
            timings["profile_lifecycles"] = time.perf_counter() - profile_started
        document_started = time.perf_counter()
        document_verified = {}
        for format_name, adapter in (("pdf", pdf_source), ("epub", epub_source)):
            candidates = [
                artifacts[record["source_id"]]
                for record in catalog["sources"]
                if record["configuration"].get("format") == format_name
                and artifacts.get(record["source_id"])
            ]
            if candidates:
                document_verified[format_name] = pdf_source.verified_document_batch(
                    candidates, format_name=format_name, verify=adapter._verify
                )
        if document_checks is not None:
            for record in catalog["sources"]:
                sid = record["source_id"]
                kind = record["configuration"].get("format")
                pin = artifacts[sid]
                if pin and pin["filename"] in document_verified.get(kind, set()):
                    document_checks[sid] = pin
        if timings is not None:
            timings["profile_documents"] = time.perf_counter() - document_started
        matched = self._matched_snapshot(snapshot, artifacts)
        jobs = {job["source_id"]: job for job in matched["acquisitions"]}
        # Share job recovery and installed-file checks between admin details
        # and the Kiwix manifest/status calculation for this request only.
        zim_started = time.perf_counter()
        zim_snapshots = zim_catalog.admin_installed_snapshots(catalog["sources"])
        if timings is not None:
            timings["profile_zim_snapshot"] = time.perf_counter() - zim_started

        def zim_snapshot(sid):
            if sid not in zim_snapshots:
                zim_snapshots[sid] = zim_catalog._installed_snapshot(sid)
            return zim_snapshots[sid]

        zim_status = zim_catalog.status_for_catalog(catalog["sources"], job_snapshot=zim_snapshot)
        zip_started = time.perf_counter()
        zip_snapshots = zim_catalog.admin_zip_snapshots(catalog["sources"])
        if timings is not None:
            timings["profile_zip_snapshot"] = time.perf_counter() - zip_started
        paused = update_schedule.automatic_paused()
        local_now = datetime.now(update_schedule.timezone())
        attempts = {}
        if any(row["configuration"].get("update_policy") in update_discovery_config.UNATTENDED
               for row in catalog["sources"]):
            try:
                for attempt in acquisition_queue.automatic_attempts():
                    attempts.setdefault(attempt["source_id"], []).append(attempt)
            except (OSError, sqlite3.Error):
                pass  # Source profiles remain available when queue status is unknown.
        sources = []
        staged_ids = {}
        acquired = {}
        queue_rows = ()
        pending_publications = {}
        document_pending = set()
        try:
            deletions = {row["source_id"]: row for row in acquisition_queue.deletion_jobs()}
        except (OSError, sqlite3.Error):
            deletions = {}
        try:
            queue_rows = acquisition_queue.status()
            pending_publications = {job["source_id"]: job["state"] for job in queue_rows
                                    if job["operation"] == acquisition_queue.PUBLICATION_OPERATION
                                    and job["state"] in acquisition_queue.PENDING}
            if any(row["configuration"]["format"] in document_replacement.FORMATS or row["configuration"]["format"] == "catalog" for row in catalog["sources"]):
                document_pending = {job["source_id"] for job in queue_rows
                                    if job["state"] in acquisition_queue.PENDING} | acquisition_queue.direct_sources()
        except (OSError, sqlite3.Error):
            document_pending = {row["source_id"] for row in catalog["sources"]}
        if timings is not None:
            timings["profile_setup"] = time.perf_counter() - profile_started
        for record in catalog["sources"]:
            row_started = time.perf_counter()
            sid = record["source_id"]
            busy = source_busy(snapshot, sid)
            update_check = None
            discovery = update_discovery_config.settings(record["configuration"])
            state = None
            if self._pdf_record(record):
                busy = sid in document_pending
                pdf_state = pdf_source.status(
                    record, artifacts[sid],
                    verified=bool(artifacts[sid] and artifacts[sid]["filename"] in document_verified.get("pdf", set()))
                )
                state = pdf_state
            elif self._epub_record(record):
                busy = sid in document_pending
                state = epub_source.status(
                    record, artifacts[sid],
                    verified=bool(artifacts[sid] and artifacts[sid]["filename"] in document_verified.get("epub", set()))
                )
            verified = (bool(state and state["verified"]) if self._pdf_record(record) or self._epub_record(record)
                        else False)
            if (verified and (self._pdf_record(record) or self._epub_record(record))
                    and isinstance(artifacts.get(sid), dict)
                    and discovery["method"] == "head"):
                update_check = update_check_store.load(sid, update_discovery_config.cache_identity(
                    record["configuration"], artifacts[sid]["sha256"]))
            job = jobs.get(sid)
            installed_edition = None
            local_job = None
            replacement_available = False
            if lifecycles[sid].get("zim_download"):
                try:
                    if self._zim_record(record):
                        local_job, zim_artifact = zim_snapshot(sid)
                    elif sid in zip_snapshots:
                        local_job, zim_artifact = zip_snapshots[sid]
                    else:
                        local_job = zim_jobs.status(sid)
                    matches_profile = zim_jobs.matches(local_job, record["configuration"])
                    if local_job:
                        busy = bool(local_job.get("active")) or (matches_profile
                            and local_job["state"] in {"paused", "failed", "interrupted"}
                            and zim_jobs.staged_size(sid) > 0)
                        if matches_profile:
                            job = local_job
                        # The profile can describe a staged update. The serving
                        # ledger still owns the installed archive and its size.
                        artifact = (zim_artifact if self._zim_record(record) or sid in zip_snapshots else
                                    zim_jobs.installed(local_job, local_job["configuration"])
                                    if local_job.get("verified") is True
                                    and local_job.get("active") is False else None)
                        if archive_checks is not None:
                            archive_checks[sid] = (local_job, artifact)
                        if artifact:
                            job = local_job
                            lifecycles[sid]["artifact"] = artifact
                            verified = True
                            replacement_available = not matches_profile
                            identity = kiwix_update_discovery.installed_identity_from_job(local_job, artifact)
                            if identity:
                                installed_edition = identity["edition"]
                            # Legacy archives retain acquisition attempts on the serving
                            # job. Never use candidate transfers or revalidation times.
                            if local_job.get("artifact") == artifact:
                                installed_edition = installed_edition or local_job["configuration"].get("edition")
                                acquired[sid] = next((entry.get("finished_at") for entry in
                                    reversed(local_job.get("attempt_history") or [])
                                    if entry.get("state") == "completed"
                                    and entry.get("operation") != "revalidate"), None)
                            update_check = update_check_store.load(sid, update_discovery_config.cache_identity(
                                record["configuration"], artifact["sha256"]))
                        elif matches_profile and local_job["state"] == "completed":
                            job = dict(local_job, state="unavailable", verified=False, detail="Installed archive unavailable")
                    else:
                        busy = False
                except (ValueError, OSError, KeyError, TypeError):
                    busy = True
            if self._archive_record(record):
                state = (zim_status(record) if self._zim_record(record) else
                         structured_source.status(record) if record["configuration"]["format"] in structured_source.FORMATS
                         else pmtiles_source.status(record, verified=verified))
                verified = bool(state["verified"])
            native_status = None
            if record["configuration"].get("format") == "kolibri":
                try:
                    native_status = kolibri_admin.status(kolibri_admin.configured(), record)
                    verified = bool(native_status.get("installed"))
                    busy = native_status.get("active", False)
                    if native_status.get("job"):
                        job = native_status["job"]
                    if verified:
                        selected = native_status["installed"]
                        lifecycles[sid]["artifact"] = {"bytes": selected["media_bytes"],
                            "filename": sid+"."+native_status["installed_digest"]+".kolibri",
                            "sha256": native_status["installed_digest"]}
                        installed_edition = str(selected["version"])
                        if native_status.get("installed_digest"):
                            update_check = update_check_store.load(sid, native_status["installed_digest"])
                    state = {"published": native_status.get("published", False),
                             "enabled": native_status.get("published", False),
                             "serving": native_status.get("published", False),
                             "ready_for_publication": verified, "entry_path": "/kolibri/en/learn/"}
                except (OSError, ValueError, KeyError, sqlite3.Error):
                    native_status = {"configured": False, "error": "Native service unavailable"}
            catalog_status = None
            if lifecycles[sid]["adapter"] == "catalog":
                try:
                    catalog_status = managed_catalog.source_status(managed_catalog.provider_for(record["configuration"]), queue_rows)
                    verified = catalog_status["downloaded"] > 0
                except (catalog_store.CatalogError, OSError, ValueError, sqlite3.Error):
                    catalog_status = {"error": "Catalog status unavailable"}
            publication_filter = ("unknown" if state and state.get("error") else
                                  "published" if state and state["published"] else "unpublished")
            download_filter = "unknown"
            if verified:
                download_filter = "downloaded"
            elif not (state and state.get("error")):
                if self._pdf_record(record) or self._epub_record(record):
                    if not artifacts[sid]:
                        download_filter = "not-downloaded"
                    else:
                        # A missing file, corrupt file or unavailable mount cannot all
                        # be distinguished by the existing verification result.
                        download_filter = "unknown"
                elif lifecycles[sid].get("zim_download") and not busy:
                    download_filter = "not-downloaded"
                elif not snapshot["stale"] and not busy and (not artifacts[sid]
                        or (job and job.get("state") == "not_started")):
                    download_filter = "not-downloaded"
            if native_status is not None and not verified and not busy:
                download_filter = "not-downloaded"
            if catalog_status is not None:
                publication_filter = ("unknown" if catalog_status.get("error") else
                                      "published" if catalog_status["published"] else "unpublished")
                download_filter = ("unknown" if catalog_status.get("error") else
                                   "downloaded" if verified else
                                   "unknown" if catalog_status["unavailable"] else "not-downloaded")
            replacement = candidate = None
            if native_status and native_status.get("candidate"):
                replacement = {"state": "verified", "sha256": native_status["candidate_digest"]}
            elif native_status and verified and native_status.get("active") and job:
                replacement = _public_acquisition(job)
            elif native_status and native_status.get("previous"):
                replacement = {"state": "activated"}
            if record["configuration"]["format"] in document_replacement.FORMATS:
                try:
                    replacement = document_replacement.status(record)
                except (ValueError, OSError):
                    replacement = {"state": "unavailable", "error": "Document replacement status unavailable"}
            if lifecycles[sid].get("zim_download"):
                try:
                    candidate = zim_jobs.candidate_status(sid)
                    replacement = _public_zim_replacement(candidate)
                    if (replacement and replacement["state"] == "verified" and candidate.get("transfer_activity_id")
                            and not record["configuration"].get("edition")):
                        staged_ids[sid] = candidate["transfer_activity_id"]
                    if (replacement and replacement["state"] == "failed" and verified
                            and structured_update_discovery.failed_content_base(
                                sid, record["configuration"], local_job, candidate)):
                        replacement["can_recheck_content"] = True
                        if (update_check and update_check.get("state") == "representation_changed"
                                and update_check.get("candidate_snapshot") == "content"
                                and not update_check.get("stale") and update_check.get("candidate_sha256")):
                            replacement["restart_sha256"] = update_check["candidate_sha256"]
                    if replacement and replacement["state"] in {"failed", "cancelled", "interrupted"}:
                        # Never offer discard while partial or promoted bytes
                        # remain. Use the same candidate snapshot as the UI.
                        replacement["can_restart"] = (zim_jobs.staged_present(sid + "-candidate") and not candidate.get("artifact"))
                        replacement["can_discard"] = (
                            not zim_jobs.staged_present(sid + "-candidate")
                            and not candidate.get("artifact")
                        )
                except (ValueError, OSError):
                    replacement = {"state": "unavailable", "error": "Replacement status unavailable"}
            source_attempts = attempts.get(sid, [])
            automatic = _automatic_status(sid, record["configuration"], paused, local_now,
                                          source_attempts[0]["state"] if source_attempts else "",
                                          (artifacts[sid] if record["configuration"]["format"] in document_replacement.FORMATS else local_job) if verified else None, update_check)
            if record["configuration"]["format"] in structured_source.FORMATS:
                automatic["snapshot_methods"] = structured_update_discovery.supported_methods(
                    record["configuration"], local_job if verified else None)
            if update_check:
                update_check = {key: value for key, value in update_check.items() if key != "candidate_etag"}

            sources.append(dict(record, **lifecycles[sid], document_progress=acquisition_progress.document(sid)
                                if record["configuration"]["format"] in document_replacement.FORMATS else None, acquisition=_public_acquisition(job), replacement=replacement, replacement_available=replacement_available,
                                update_check=update_check if discovery["method"] != "manual" else None,
                                discovery=discovery, automatic_update=automatic, rights=source_rights.describe(record),
                                document_capability=document_capability.status(record), kolibri=native_status, catalog_status=catalog_status,
                                installed_verified=verified, installed_edition=installed_edition,
                                publication=state, mutation_blocked=busy or sid in pending_publications or deletions.get(sid, {}).get("state") in acquisition_queue.PENDING,
                                pending_publication=pending_publications.get(sid), deletion=deletions.get(sid),
                                publication_filter=publication_filter, download_filter=download_filter))
            if timings is not None:
                kind = record["configuration"].get("format")
                if kind not in {"pdf", "epub", "zim", "pmtiles", "zip", "json", "csv", "kolibri", "catalog"}:
                    kind = "other"
                key = "source_" + kind
                timings[key] = timings.get(key, 0) + time.perf_counter() - row_started
        if timings is not None:
            timings["profiles"] = time.perf_counter() - profile_started
        installed_ids = {s["source_id"] for s in sources if s["installed_verified"]}
        installed_dates, staged_dates = source_activity.update_dates(installed_ids, staged_ids)
        for source in sources:
            sid = source["source_id"]
            source["installation"] = source_activity.installation_details(
                source, installed_dates.get(sid), acquired.get(sid))
            if sid in installed_dates:
                source["installed_event"] = installed_dates[sid]
            if sid in staged_dates:
                source["replacement"]["staged_at"] = staged_dates[sid]
        published_ids = {source["source_id"] for source in sources if source["publication_filter"] == "published"}
        stages = [stage for stage in map(_update_stage, sources) if stage]
        return dict(catalog, sources=sources, library_order=self._library_order(catalog, published_ids),
                    acquisition_stale=snapshot["stale"],
                    update_summary=_source_update_summary(sources),
                    available_updates=len(stages),
                    update_stages={stage: stages.count(stage) for stage in ("download", "publish")})

    def _send_admin_page(self, page: str = "sources", *, add_content_page: bool = False) -> None:
        """Render exactly the persisted source profiles."""
        started = time.perf_counter()
        timings = {}
        template = _admin_template_environment(ADMIN_TEMPLATE_DIR).get_template("admin-page.html.j2")
        timings["template_load"] = time.perf_counter() - started
        try:
            catalog_snapshot = SOURCE_CATALOG.get() if page in {"sources", "organization", "appearance", "maps", "updates"} else {"revision": None, "sources": []}
        except (catalog_store.CatalogError, OSError):
            self._send_json(503, {"error": "source catalog unavailable; stored data was not replaced"})
            return
        timings["catalog"] = time.perf_counter() - started - timings["template_load"]
        archive_checks = {}
        document_checks = {}
        rendered_catalog = (self._source_profiles(catalog_snapshot, timings=timings, archive_checks=archive_checks,
                                                  document_checks=document_checks) if page in {"sources", "updates", "appearance", "organization", "maps"}
                            else None)
        # Initial header state is server-rendered on every admin route. An
        # unavailable update ledger must not prevent access to other settings.
        header_started = time.perf_counter()
        try:
            header_updates = _header_update_status(
                catalog_snapshot if catalog_snapshot["revision"] is not None else SOURCE_CATALOG.get(),
                archive_checks=archive_checks, document_checks=document_checks)
        except (OSError, sqlite3.Error, catalog_store.CatalogError, ValueError):
            header_updates = {"revision": None, "available_updates": 0, "rows": [], "header": _update_header_summary([])}
        rendering = time.perf_counter()
        timings["header_updates"] = rendering - header_started
        body = template.render(
            admin_page=page,
            catalog=rendered_catalog,
            header_updates=header_updates,
            selection_presets={key: value[0] for key, value in library_selection.PRESETS.items()},
            editable_fields=sorted(catalog_store.EDITABLE - {"update_periodic"}),
            action_labels=ACTION_LABELS,
            password_change_enabled=bool(getattr(getattr(self.server, "axiom_config", None), "store", None)),
            session_csrf_token=getattr(self, "_session_csrf", None),
            add_content_page=add_content_page,
            maps_page=page == "maps",
        ).encode("utf-8")
        timings["render"] = time.perf_counter() - rendering
        timings["total"] = time.perf_counter() - started
        _report_admin_timing("/admin/" + page, timings)
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Server-Timing", _timing_header(timings))
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_admin_login(self, status=200, error=""):
        environment = Environment(loader=FileSystemLoader(ADMIN_TEMPLATE_DIR), autoescape=True)
        body = environment.get_template("admin-login.html.j2").render(error=error).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_login_error(self, form_login, status, error):
        if form_login:
            self._send_admin_login(status, error)
        else:
            self._send_json(status, {"error": error.rstrip(".").lower()})

    def _sign_in_admin(self, *, form_login):
        import hmac
        config = getattr(self.server, "axiom_config", None)
        if config is None or config.store is None:
            self._send_login_error(form_login, 503, "Administrator authentication unavailable.")
            return
        if form_login:
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            try:
                fields = parse_qs(raw.decode("ascii"), keep_blank_values=True,
                                  strict_parsing=True, errors="strict", max_num_fields=2)
            except ValueError:
                fields = {}
            data = {key: values[0] for key, values in fields.items() if len(values) == 1}
        else:
            data = self._read_body()
        if (set(data) != {"username", "password"} or
                not all(isinstance(data[k], str) for k in data) or
                len(data["username"]) > 64 or len(data["password"]) > 256):
            self._send_login_error(form_login, 400, "Invalid sign-in request.")
            return
        if not (data["username"].isascii() and hmac.compare_digest(data["username"], config.username) and
                config.store.verify(data["password"])):
            self._send_login_error(form_login, 403, "Invalid username or password.")
            return
        try:
            token, _ = ADMIN_SESSIONS.issue(config.store)
        except (OSError, ValueError):
            self._send_login_error(form_login, 503, "Authentication state unavailable.")
            return
        secure = config.proxied and self.headers.get("X-Forwarded-Proto") == "https"
        self.send_response(303 if form_login else 204)
        if form_login:
            self.send_header("Location", "/admin")
        self.send_header("Set-Cookie", admin_sessions.cookie_header(token, secure=secure))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _update_notifications(self, *, public):
        data = self._read_body()
        action = data.get("action")
        if not (action == "claim" and set(data) == {"action"} or
                action == "ack" and set(data) == {"action", "event_id", "claim"} and
                all(isinstance(data[key], str) and re.fullmatch(r"[a-f0-9]{32,64}", data[key])
                    for key in ("event_id", "claim"))):
            self._send_json(400, {"error": "Invalid notification request"})
            return
        try:
            with publication.LOCK if public else nullcontext():
                allowed = None
                if public:
                    ids = {sid for sid, enabled in publication.load().items() if enabled}
                    if action == "claim" and not source_activity.has_update_notification(ids):
                        self._send_json(200, {"notification": None})
                        return
                    # Only sources actually visible in the public library, not
                    # unpublished, invalid, or reader-unready source profiles.
                    allowed = {row["source_id"]: row["name"] for row in self._public_library()[0]}
                if action == "claim":
                    payload = {"notification": source_activity.claim_update_notification(allowed)}
                else:
                    payload = {"acknowledged": source_activity.acknowledge_update_notification(
                        data["event_id"], data["claim"], allowed)}
            self._send_json(200, payload)
        except (OSError, sqlite3.Error, ValueError):
            self._send_json(503, {"error": "Update notifications unavailable"})

    def do_POST(self) -> None:  # noqa: N802 - http.server convention
        global ENDPOINT_TEST_NEXT
        if not self._guard(post=True):
            return
        if self.path in {"/api/update-notifications", "/api/admin/update-notifications"}:
            self._update_notifications(public=self.path == "/api/update-notifications")
            return
        if self.path in {"/admin/login", "/api/admin/login"}:
            self._sign_in_admin(form_login=self.path == "/admin/login")
            return
        if self.path == "/api/admin/logout":
            ADMIN_SESSIONS.revoke(getattr(self, "_session_token", None))
            config = getattr(self.server, "axiom_config", None)
            secure = bool(config and config.proxied and self.headers.get("X-Forwarded-Proto") == "https")
            self.send_response(204)
            self.send_header("Set-Cookie", admin_sessions.clear_cookie_header(secure=secure))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if self.path == "/api/pdf-upload":
            self._upload_pdf()
            return
        if self.path.rstrip("/") == "/api/admin/password":
            config = getattr(self.server, "axiom_config", None)
            if config is None or config.store is None:
                self._send_json(503, {"error": "admin authentication is not configured"})
                return
            # A browser password change must explicitly originate from this page.
            if not self.headers.get("Origin"):
                self._send_json(403, {"error": "same-origin request required"})
                return
            data = self._read_body()
            if (set(data) != {"current_password", "new_password", "confirm_password"}
                    or any(not isinstance(value, str) for value in data.values())
                    or data["new_password"] != data["confirm_password"]):
                self._send_json(400, {"error": "password confirmation does not match"})
                return
            try:
                changed = config.store.change(data["current_password"], data["new_password"])
            except ValueError:
                self._send_json(400, {"error": "choose a different password of 8–256 printable non-space ASCII characters"})
                return
            except OSError:
                self._send_json(503, {"error": "credential update failed"})
                return
            if not changed:
                self._send_json(403, {"error": "current password is incorrect"})
                return
            ADMIN_SESSIONS.clear()  # revoke browser sessions after credential rotation
            self._send_json(200, {"changed": True})
        elif self.path == "/api/kolibri":
            if not self.headers.get("Origin"):
                self._send_json(403, {"error": "same-origin request required"})
                return
            data = self._read_body()
            try:
                catalog = SOURCE_CATALOG.get()
                if data.get("revision") != catalog["revision"]:
                    raise ValueError("Catalog revision changed")
                record = next(r for r in catalog["sources"] if r["source_id"] == data.get("source_id"))
                manager = kolibri_admin.configured()
                if manager is None:
                    raise ValueError("Optional native Kolibri service is not configured")
                sid = record["source_id"]
                kolibri_admin.channel(record)
                action = data.get("action")
                if action == "refresh":
                    result = kolibri_admin.refresh(manager, record)
                elif action == "check-update":
                    result = kolibri_admin.check_update(manager, record) or {"state": "unable_to_determine"}
                elif action == "plan":
                    _, result = kolibri_admin.selection(manager, record, data.get("nodes"), data.get("allow_full") is True)
                elif action in {"download", "download-update", "edit-topics", "save-selection"}:
                    selected, review = kolibri_admin.selection(manager, record, data.get("nodes"), data.get("allow_full") is True)
                    if (data.get("metadata_sha256") != review["metadata_sha256"]
                            or data.get("total_bytes") != review["total_bytes"]
                            or data.get("acknowledge_rights") is not True):
                        raise ValueError("Review the exact selection, size and publisher terms before downloading")
                    if action == "save-selection":
                        manager.save_reviewed(sid, selected)
                        result = {"saved": True}
                    else:
                        kolibri_admin.start_download(manager, record, selected, update=action in {"download-update", "edit-topics"}, edit_topics=action == "edit-topics")
                        result = {"queued": True}
                elif action == "resume":
                    partial = manager.read(sid).get("partial")
                    if not partial or data.get("confirm") is not True:
                        raise ValueError("Confirm resuming the previously reviewed educational selection")
                    selected = manager._selection(partial)
                    if (selected.channel_id != kolibri_admin.channel(record)
                            or selected.base_url != kolibri_admin.native.source_base(record["configuration"])):
                        raise ValueError("Educational source changed since review")
                    kolibri_admin.start_download(manager, record, selected, update=partial["update"], edit_topics=partial.get("edit_topics", False))
                    result = {"queued": True}
                elif action in {"publish", "unpublish"}:
                    manager.publish(sid, action == "publish")
                    result = kolibri_admin.status(manager, record)
                elif action in {"publish-update", "rollback"}:
                    manager.switch(sid, rollback=action == "rollback")
                    result = kolibri_admin.status(manager, record)
                elif action == "recover":
                    if data.get("confirm") is not True:
                        raise ValueError("Confirm recovery of the previously acknowledged native publication")
                    manager.recover()
                    result = kolibri_admin.status(manager, record)
                elif action in {"delete", "delete-staged"}:
                    if data.get("confirm") is not True:
                        raise ValueError("Confirm content deletion")
                    manager.delete(sid, staged=action == "delete-staged")
                    result = kolibri_admin.status(manager, record)
                else:
                    raise ValueError("Unknown educational source action")
                self._send_json(202 if action in {"download", "download-update", "resume"} else 200, result)
            except (StopIteration, OSError, ValueError, KeyError, sqlite3.Error, subprocess.SubprocessError) as exc:
                self._send_json(409, {"error": str(exc)[:300] or "Native educational source unavailable"})
        elif self.path == "/api/update-sweep":
            if not self.headers.get("Origin") or self._read_body() != {"confirm": True}:
                self._send_json(400, {"error": "Confirm the metadata check from Admin"})
                return
            if not kiwix_update_scheduler.start_manual():
                self._send_json(409, {"error": "An update check is already running"})
                return
            self._send_json(202, {"state": "running"})
        elif self.path == "/api/automatic-update-pause":
            data = self._read_body()
            if not isinstance(data, dict) or data.keys() != {"paused"} or type(data["paused"]) is not bool:
                self._send_json(400, {"error": "Specify whether automatic updates are paused"})
                return
            try:
                with publication.LOCK:
                    update_schedule.set_automatic_pause(data["paused"])
                self._send_json(200, data)
            except OSError:
                self._send_json(503, {"error": "Automatic update pause could not be saved"})
        elif self.path == "/api/acquisition-preferences":
            data = self._read_body()
            try:
                if not isinstance(data, dict) or set(data) != {"concurrency"}:
                    raise ValueError("Specify the download concurrency limit")
                value = acquisition_queue.set_concurrency_limit(data["concurrency"])
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            except (OSError, sqlite3.Error):
                self._send_json(503, {"error": "Acquisition preferences could not be saved"})
                return
            self._send_json(200, {"concurrency": value, "maximum": acquisition_queue.MAX_LIMIT})
        elif self.path == "/api/update-schedule":
            data = self._read_body()
            try:
                update_schedule.validate(data)
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            try:
                update_schedule.save(data)
                self._send_json(200, update_schedule.status())
            except (ValueError, KeyError, TypeError, OSError):
                self._send_json(503, {"error": "Update schedule could not be saved"})
        elif self.path == "/api/update-batch":
            self._queue_update_batch(self._read_body())
        elif self.path == "/api/update-endpoint-test":
            if not self.headers.get("Origin"):
                self._send_json(403, {"error": "same-origin request required"})
                return
            data = self._read_body()
            try:
                fields = {"format", "source_url"} | update_discovery_config.FIELDS
                SOURCE_CATALOG._validate_fields(data, fields, required={"format"})
                selected = update_discovery_config.settings(data)
                if selected["method"] == "manual":
                    self._send_json(200, update_discovery_config.probe_endpoint(selected))
                    return
                if not ENDPOINT_TEST_LOCK.acquire(blocking=False):
                    self._send_json(429, {"error": "Another endpoint test is in progress"})
                    return
                try:
                    now = time.monotonic()
                    if now < ENDPOINT_TEST_NEXT:
                        self._send_json(429, {"error": "Wait a few seconds before testing another endpoint"})
                        return
                    ENDPOINT_TEST_NEXT = now + 3
                    result = update_discovery_config.probe_endpoint(selected)
                finally:
                    ENDPOINT_TEST_LOCK.release()
            except (catalog_store.CatalogError, ValueError) as exc:
                self._send_json(400, {"error": str(exc)})
                return
            self._send_json(200, result)
        elif self.path == "/api/document-capability":
            if not self.headers.get("Origin"):
                self._send_json(403, {"error": "same-origin request required"})
                return
            data = self._read_body()
            if (set(data) != {"source_id", "revision"} or not isinstance(data["source_id"], str)
                    or not catalog_store.ID_RE.fullmatch(data["source_id"])
                    or not self._valid_revision(data["revision"])):
                self._send_json(400, {"error": "invalid capability request"})
                return
            try:
                with publication.LOCK:
                    catalog = SOURCE_CATALOG.get()
                    if catalog["revision"] != data["revision"]:
                        raise catalog_store.RevisionConflict("catalog revision changed")
                    record = next((row for row in catalog["sources"] if row["source_id"] == data["source_id"]), None)
                    if not record or record["configuration"].get("format") not in {"pdf", "epub"}:
                        raise ValueError("Source is not a document")
                    if _document_pending(data["source_id"]):
                        raise ValueError("Finish the active document operation first")
                    with kiwix_update_scheduler.check_lock() as locked:
                        if not locked:
                            raise ValueError("Another metadata check is running")
                        outcome = document_capability.inspect(record, pin=document_replacement.installed(record, verify=True), establish=True)
                        document_capability.save(record, outcome)
                        if record["configuration"].get("update_policy") == "recommend" and outcome["recommended_policy"]:
                            catalog = SOURCE_CATALOG.mutate("edit", data["source_id"], {"update_policy": outcome["recommended_policy"]}, catalog["revision"])
                self._send_json(200, dict(outcome, revision=catalog["revision"]))
            except (ValueError, catalog_store.CatalogError) as exc:
                self._send_json(409, {"error": str(exc)})
            except OSError:
                self._send_json(503, {"error": "Capability check unavailable"})
        elif self.path == "/api/update-check":
            # Explicit metadata-only request. No archive transfer, activation,
            # publication mutation or untrusted caller-provided URL.
            if not self.headers.get("Origin"):
                self._send_json(403, {"error": "same-origin request required"})
                return
            data = self._read_body()
            if (set(data) != {"source_id", "revision"}
                    or not isinstance(data["source_id"], str)
                    or not catalog_store.ID_RE.fullmatch(data["source_id"])
                    or not self._valid_revision(data["revision"])):
                self._send_json(400, {"error": "invalid update-check request"})
                return
            try:
                catalog = SOURCE_CATALOG.get()
            except (OSError, catalog_store.CatalogError):
                self._send_json(503, {"error": "source catalog unavailable"})
                return
            if data["revision"] != catalog["revision"]:
                self._send_json(409, {"error": "catalog revision changed"})
                return
            sid = data["source_id"]
            record = next((item for item in catalog["sources"] if item["source_id"] == sid), None)
            discovery = update_discovery_config.settings(record["configuration"]) if record else None
            if not record or not discovery or discovery["method"] == "manual":
                self._send_json(400, {"error": "source does not support update checks"})
                return
            try:
                with kiwix_update_scheduler.check_lock() as locked:
                    if not locked:
                        self._send_json(409, {"error": "Another metadata check is running"})
                        return
                    with update_diagnostics.attempt(sid, discovery, trigger="manual") as diagnostic:
                        if record["configuration"]["format"] in {"zim", "pmtiles", "zip"}:
                            result = kiwix_update_discovery.refresh_checked_source(sid)
                        elif record["configuration"]["format"] in {"csv", "json"}:
                            result = structured_update_discovery.check_installed_structured(record)
                        else:
                            result = document_update_discovery.check_installed_document(record)
                        diagnostic.update(result)
            except OSError:
                self._send_json(503, {"error": "Metadata check unavailable"})
                return
            self._send_json(200, dict(source_id=sid, **{key: value for key, value in result.items() if key != "candidate_etag"}))
        elif self.path == "/api/item-catalog":
            if not self.headers.get("Origin"):
                self._send_json(403, {"error": "same-origin request required"})
                return
            data = self._read_body()
            try:
                catalog = SOURCE_CATALOG.get()
                record = next((row for row in catalog["sources"] if row["source_id"] == data.get("source_id")), None)
                if record is None:
                    raise ValueError("Catalog source not found")
                result = managed_catalog.request(record["configuration"], data)
            except (OSError, sqlite3.Error):
                self._send_json(503, {"error": "Catalog storage unavailable"})
                return
            except ValueError as exc:
                self._send_json(409, {"error": str(exc)})
                return
            self._send_json(200, result)
        elif self.path == "/api/upstream-kiwix-catalog":
            if not self.headers.get("Origin"):
                self._send_json(403, {"error": "same-origin request required"})
                return
            data = self._read_body()
            if data.keys() not in ({"family", "language"}, {"family", "language", "edition", "variant"}):
                self._send_json(400, {"error": "provide a Kiwix family and language"})
                return
            try:
                result = (upstream_catalog.inspect_edition(**data) if "edition" in data
                          else upstream_catalog.refresh(**data))
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            self._send_json(200, result)
        elif self.path == "/api/library-selection":
            if not self.headers.get("Origin"):
                self._send_json(403, {"error": "same-origin request required"})
                return
            data = self._read_body()
            if data.keys() not in ({"revision", "source_ids"}, {"revision", "source_ids", "transfer_manifest"},
                                   {"manifest"}, {"preset"}, {"transfer_preview"}) or (
                    "transfer_manifest" in data and data["transfer_manifest"] is not True) or (
                    "source_ids" in data and not self._valid_revision(data["revision"])):
                self._send_json(400, {"error": "invalid selection request"})
                return
            try:
                catalog = SOURCE_CATALOG.get()
            except (catalog_store.CatalogError, OSError):
                self._send_json(503, {"error": "source catalog unavailable"})
                return
            if "source_ids" in data and data["revision"] != catalog["revision"]:
                self._send_json(409, {"error": "catalog revision changed"})
                return
            known = {record["source_id"]: record for record in catalog["sources"]}
            try:
                if "source_ids" in data:
                    exporter = local_transfer.export_manifest if data.get("transfer_manifest") else library_selection.export_selection
                    result = {"manifest": exporter(known, data["source_ids"])}
                elif "transfer_preview" in data:
                    result = {"transfer_artifacts": local_transfer.preview_manifest(known, data["transfer_preview"])}
                else:
                    matches = (library_selection.preview_preset(known, data["preset"]) if "preset" in data
                               else library_selection.preview_selection(known, data["manifest"]))
                    ids = [source["source_id"] for source in matches if source["state"] == "match"]
                    result = {"revision": catalog["revision"], "sources": matches,
                              "storage": self._acquisition_preview(known, ids, exact_selection=True)}
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            self._send_json(200, result)
        elif self.path == "/api/acquisition-batch":
            self._manage_acquisition_batch(self._read_body())
        elif self.path == "/api/acquisition-preview":
            if not self.headers.get("Origin"):
                self._send_json(403, {"error": "same-origin request required"})
                return
            data = self._read_body()
            ids = data.get("source_ids")
            if (data.keys() != {"revision", "source_ids"} or not self._valid_revision(data.get("revision"))
                    or not isinstance(ids, list) or not 1 <= len(ids) <= catalog_store.MAX_ENTRIES
                    or any(not isinstance(sid, str) or not catalog_store.ID_RE.fullmatch(sid) for sid in ids)
                    or len(set(ids)) != len(ids)):
                self._send_json(400, {"error": "invalid acquisition selection"})
                return
            try:
                catalog = SOURCE_CATALOG.get()
            except (catalog_store.CatalogError, OSError):
                self._send_json(503, {"error": "source catalog unavailable"})
                return
            if data["revision"] != catalog["revision"]:
                self._send_json(409, {"error": "catalog revision changed"})
                return
            records = {record["source_id"]: record for record in catalog["sources"]}
            if any(sid not in records for sid in ids):
                self._send_json(400, {"error": "unknown selected source"})
                return
            self._send_json(200, self._acquisition_preview(records, ids))
        elif self.path == "/api/library-layout":
            if not self.headers.get("Origin"):
                self._send_json(403, {"error": "same-origin request required"})
                return
            data = self._read_body()
            if data.keys() != {"revision", "layout"}:
                self._send_json(400, {"error": "invalid library layout request"})
                return
            try:
                with publication.LOCK:
                    saved = SOURCE_CATALOG.set_library_layout(data["revision"], data["layout"])
            except catalog_store.RevisionConflict as exc:
                self._send_json(409, {"error": str(exc)})
                return
            except catalog_store.CatalogError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            except OSError:
                self._send_json(503, {"error": "library layout write failed"})
                return
            self._send_json(200, {"revision": saved["revision"], "layout": saved.get("library_layout")})
        elif self.path == "/api/groups":
            if not self.headers.get("Origin"):
                self._send_json(403, {"error": "same-origin request required"})
                return
            data = self._read_body()
            required = {"operation", "kind", "group_id", "revision"}
            if not required <= data.keys() or data.keys() - (required | {"name", "source_ids", "group_ids", "icon_png"}):
                self._send_json(400, {"error": "invalid group mutation"})
                return
            try:
                with publication.LOCK:
                    result = SOURCE_CATALOG.mutate_group(**data)
            except catalog_store.RevisionConflict as exc:
                self._send_json(409, {"error": str(exc)})
                return
            except catalog_store.CatalogError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            except OSError:
                self._send_json(503, {"error": "group catalog write failed"})
                return
            self._send_json(200, result)
        elif self.path.rstrip("/") == "/api/source-permissions":
            if not self.headers.get("Origin"):
                self._send_json(403, {"error": "same-origin request required"})
                return
            data = self._read_body()
            if set(data) != {"source_id", "revision", "permissions"}:
                self._send_json(400, {"error": "invalid permissions mutation"})
                return
            try:
                with publication.LOCK:
                    result = SOURCE_CATALOG.set_license_permissions(**data)
            except catalog_store.RevisionConflict as exc:
                self._send_json(409, {"error": str(exc)})
                return
            except catalog_store.CatalogError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            except OSError:
                self._send_json(503, {"error": "source permission write failed"})
                return
            self._send_json(200, result)
        elif self.path.rstrip("/") == "/api/sources":
            if not self.headers.get("Origin"):
                self._send_json(403, {"error": "same-origin request required"})
                return
            data = self._read_body()
            if set(data) != {"operation", "source_id", "fields", "revision"}:
                self._send_json(400, {"error": "invalid source mutation"})
                return
            self._mutate_source(data)
        elif self.path == "/api/search-index":
            if not self.headers.get("Origin"):
                self._send_json(403, {"error": "same-origin request required"})
                return
            data = self._read_body()
            sid = data.get("source_id")
            action = data.get("action")
            if not ((set(data) == {"source_id", "action"} and action == "rebuild"
                     and isinstance(sid, str) and catalog_store.ID_RE.fullmatch(sid))
                    or (set(data) == {"action"} and action == "preview")
                    or (set(data) == {"action", "count"} and action == "rebuild_all"
                        and type(data["count"]) is int and data["count"] > 0)):
                self._send_json(400, {"error": "invalid search index request"})
                return
            try:
                documents = list(_published_documents(sid))
            except (OSError, ValueError, sqlite3.Error):
                self._send_json(503, {"error": "Published documents unavailable."})
                return
            if action == "preview":
                self._send_json(200, {"count": len(documents)})
            elif not documents:
                self._send_json(409, {"error": "No published searchable documents available."})
            elif action == "rebuild_all" and data["count"] != len(documents):
                self._send_json(409, {"error": "Document count changed. Review the total again."})
            else:
                self._send_json(202, library_search.document_search.rebuild(documents))
        elif self.path == "/api/publication":
            if not self.headers.get("Origin"):
                self._send_json(403, {"error": "same-origin request required"})
                return
            data = self._read_body()
            source_id, enabled = data.get("source_id"), data.get("enabled")
            if (set(data) not in ({"source_id", "enabled", "revision"}, {"source_id", "enabled", "revision", "acknowledge_rights"})
                    or ("acknowledge_rights" in data and (type(data["acknowledge_rights"]) is not bool or not enabled))
                    or not isinstance(source_id, str)
                    or not catalog_store.ID_RE.fullmatch(source_id) or type(enabled) is not bool
                    or not self._valid_revision(data["revision"])):
                self._send_json(400, {"error": "invalid publication request"})
                return
            with publication.LOCK:
                try:
                    catalog = SOURCE_CATALOG.get()
                    if acquisition_queue.deletion_pending(source_id):
                        self._send_json(409, {"error": "Source deletion is pending"})
                        return
                except (catalog_store.CatalogError, OSError, sqlite3.Error):
                    self._send_json(503, {"error": "source catalog or queue unavailable"})
                    return
                if data["revision"] != catalog["revision"]:
                    self._send_json(409, {"error": "catalog revision changed"})
                    return
                record = next((item for item in catalog["sources"] if item["source_id"] == source_id), None)
                if record is not None and record["configuration"].get("format") == "kolibri":
                    try:
                        manager = kolibri_admin.configured()
                        if manager is None:
                            raise ValueError("Native educational service unavailable")
                        manager.publish(source_id, enabled)
                        self._send_json(200, {"enabled": enabled, "revision": catalog["revision"]})
                    except (OSError, ValueError, KeyError, sqlite3.Error, subprocess.SubprocessError) as exc:
                        self._send_json(409, {"error": str(exc)[:300]})
                    return
                is_epub = record is not None and self._epub_record(record)
                is_pdf = record is not None and self._pdf_record(record)
                is_document = is_pdf or is_epub
                if is_document:
                    try:
                        if _document_pending(source_id):
                            raise ValueError("Finish or cancel the document update first")
                    except ValueError as exc:
                        self._send_json(409, {"error": str(exc)})
                        return
                is_zim = record is not None and self._archive_record(record)
                if not (is_document or is_zim):
                    self._send_json(400, {"error": "source has no publication adapter"})
                    return
                if "acknowledge_rights" in data and not (is_document or is_zim):
                    self._send_json(400, {"error": "rights acknowledgement is for documents and ZIMs only"})
                    return
                if enabled and record is not None and (is_document or is_zim):
                    if is_zim:
                        try:
                            job = zim_jobs.status(source_id)
                            artifact = (zim_jobs.installed(job, record["configuration"])
                                        if job and job.get("verified") is True and job.get("active") is False else None)
                        except (OSError, ValueError):
                            artifact = None
                        if not artifact:
                            self._send_json(409, {"error": "a completed, verified, matching ZIM archive is required"})
                            return
                    else:
                        artifact = select_lifecycle(source_id, record["configuration"])["artifact"]
                        if not (epub_source.ready(artifact) if is_epub else pdf_source.ready(artifact, verify=True)):
                            self._send_json(409, {"error": "matching verified EPUB content is required" if is_epub else "matching verified PDF content is required"})
                            return
                    if not record["configuration"].get("license", "").strip():
                        if data.get("acknowledge_rights") is not True:
                            self._send_json(409, {"error": "Confirm you have permission to make this ZIM available to library users" if is_zim else "Confirm you have permission to make this EPUB available to library users" if is_epub else "Confirm you have permission to make this PDF available to library users"})
                            return
                        try:
                            SOURCE_CATALOG.mutate("edit", source_id, {
                                "license": "Administrator confirmed permission to make this " + ("ZIM" if is_zim else "EPUB" if is_epub else "PDF") + " available in this library; no publisher license independently verified."
                            }, data["revision"])
                        except catalog_store.RevisionConflict:
                            self._send_json(409, {"error": "catalog revision changed"})
                            return
                        except (catalog_store.CatalogError, OSError):
                            self._send_json(503, {"error": "Could not record publication acknowledgement"})
                            return
                try:
                    if enabled and not publication.load().get(source_id):
                        catalog = SOURCE_CATALOG.get()
                        layout = catalog.get("library_layout", {})
                        published_ids = None
                        if layout.get("group_by", "none") != "none" and not layout.get("preserve_source_order"):
                            sources, _ = self._public_library()
                            published_ids = {source["source_id"] for source in sources}
                        order = self._library_order(catalog, published_ids)
                        if source_id not in layout.get("source_order", []):
                            order = [sid for sid in order if sid != source_id] + [source_id]
                        catalog = SOURCE_CATALOG.set_library_layout(catalog["revision"], {
                            **layout,
                            "source_order": order,
                            "group_by": layout.get("group_by", "none"),
                            "preserve_source_order": True,
                        })
                    publication.save(source_id, enabled)
                except (OSError, ValueError):
                    self._send_json(503, {"error": "could not save publication state"})
                    return
            if is_zim and self._zim_record(record):
                # Never restart a reader from HTTP. Generate the new private
                # manifest and wait for independently monitored Kiwix OPDS.
                zim_refresh.schedule(lambda: SOURCE_CATALOG.get()["sources"])
            if is_document and enabled and record["configuration"].get("search_enabled") != "no":
                library_search.document_search.schedule(artifact, "epub" if is_epub else "pdf")
            self._send_json(200, {"enabled": enabled, "revision": catalog["revision"]})
        elif self.path.rstrip("/") == "/api/storage-settings":
            data = self._read_body()
            try:
                settings = storage_settings.validate_settings(data)
            except ValueError:
                self._send_json(400, {"error": "invalid storage settings"})
                return
            try:
                with publication.LOCK:
                    try:
                        current = storage_settings.load_settings()
                    except ValueError:
                        current = None  # Explicit save can replace invalid preferences.
                    if current != settings:
                        with zim_jobs.worker_lock():
                            self._check_storage_change()
                            settings = storage_settings.save_settings(settings)
            except BlockingIOError:
                self._send_json(409, {"error": "Finish or resolve the acquisition before changing storage settings"})
                return
            except (ValueError, OSError):
                self._send_json(503, {"error": "Storage settings could not be saved safely"})
                return
            self._send_json(200, settings)
        elif self.path.rstrip("/") == "/api/action":
            data = self._read_body()
            if data.get("action") == "zim-replacement-update":
                self._download_zim_update(data)

            elif data.get("action") == "zim-replacement-delete-verified":
                self._delete_staged_update(data)
            elif data.get("action") in {"zim-download", "zim-resume", "zim-pause", "zim-cancel", "zim-cancel-keep", "zim-restart", "zim-retry", "zim-revalidate", "zim-replacement-prepare", "zim-replacement-discard", "zim-replacement-activate", "zim-replacement-rollback", "zim-replacement-download", "zim-replacement-restart", "zim-replacement-cancel", "zim-delete-installed"}:
                self._start_zim(data)
            elif data.get("action") == "delete-downloaded-files":
                self._delete_downloaded_files(data)
            elif data.get("action") == "import":
                self._import_pdf(data)
            elif data.get("action") in {"pdf-download", "epub-download", "epub-add-download"}:
                self._download_pdf(data)
            else:
                self._refuse_acquisition(data)
        else:
            self._send_json(404, {"error": "not found"})


    def _mutate_source(self, data, *, deletion_job=None):
        sid = data.get("source_id")
        lifecycle = (job_logging.operation(sid, None, "remove-source", "catalog")
                     if data["operation"] == "remove" else nullcontext())
        try:
            with lifecycle, publication.LOCK:
                operation, fields, revision = data["operation"], data["fields"], data["revision"]
                if (operation == "add" and isinstance(fields, dict)
                        and fields.get("map_overlay") == "contours"):
                    raise catalog_store.CatalogError("New contour overlays are no longer supported")
                catalog = SOURCE_CATALOG.get()
                existing = next((item for item in catalog["sources"] if item["source_id"] == sid), None)
                if operation in {"edit", "add"} and isinstance(fields, dict):
                    before = existing["configuration"] if existing else {}
                    proposed = before | fields
                    if (isinstance(proposed.get("format"), str) and proposed.get("format") in structured_source.FORMATS
                            and isinstance(proposed.get("update_policy"), str)
                            and proposed["update_policy"] in update_discovery_config.UNATTENDED
                            and any(proposed.get(k) != before.get(k) for k in catalog_store.CONFIG_FIELDS)):
                        try:
                            live = zim_jobs.read(sid) if existing else None
                            if (not structured_update_discovery.installed_identity(proposed, live)
                                    or not zim_jobs.installed(live, proposed)):
                                raise ValueError("Select a verified matching dataset with a strong installed ETag or bounded content checks (16 MiB)")
                        except (ValueError, TypeError, OSError, AttributeError) as exc:
                            raise catalog_store.CatalogError(str(exc)) from exc
                is_pdf = (existing and (self._pdf_record(existing) or self._epub_record(existing))) or (
                    existing is None and isinstance(sid, str)
                    and isinstance(fields, dict) and fields.get("format") in {"pdf", "epub"})
                busy = (any(row["source_id"] == sid and row["state"] in acquisition_queue.PENDING
                            and row["id"] != deletion_job
                            and (is_pdf or row["state"] == "running" or operation == "remove"
                                 or row["operation"] != "automatic-update")
                            for row in acquisition_queue.status())
                        if isinstance(sid, str) else False)
                if not is_pdf:
                    busy = busy or source_busy(self._snapshot(), sid)
                if acquisition_queue.direct_pending(sid):
                    busy = True
                if isinstance(sid, str):
                    local_job = zim_jobs.status(sid)
                    if local_job and local_job.get("active"):
                        busy = True
                if deletion_job is None and acquisition_queue.deletion_pending(sid):
                    raise catalog_store.CatalogError("Source deletion is pending")
                unpublished = False
                if existing and existing["configuration"].get("format") == "kolibri":
                    manager = kolibri_admin.configured()
                    if manager:
                        native_job = manager.read(sid)
                        if (sid in manager.active or native_job.get("installed") or native_job.get("candidate") or native_job.get("partial")
                                or native_job.get("legacy_packages") or native_job.get("native_pending")
                                or sid in manager.registry.read_state()[0]):
                            if operation == "remove" or (isinstance(fields, dict) and
                                any(key in fields and fields[key] != existing["configuration"].get(key)
                                    for key in ("format", "kolibri_channel_id", "source_url"))):
                                raise catalog_store.CatalogError("Unpublish and delete educational content before removing or changing its channel")
                if operation == "remove":
                    # Validate all preconditions before changing publication.
                    SOURCE_CATALOG._validate_id(sid)
                    if not self._valid_revision(revision) or revision != catalog["revision"]:
                        raise catalog_store.RevisionConflict("catalog revision changed")
                    if existing is None or not isinstance(fields, dict) or fields:
                        raise catalog_store.CatalogError("remove requires an existing source and empty fields")
                    if busy:
                        raise catalog_store.CatalogError("source has active or unresolved acquisition")
                    if deletion_job is None and self.headers.get("X-Axiom-Async-Deletion") == "1":
                        ids = acquisition_queue.enqueue([dict(source_id=sid, title=existing["profile"]["title"],
                            operation="remove-source", configuration=data, bytes=0)], None,
                            storage_settings.load_settings())
                        self._send_json(202, {"job_id": ids[0]})
                        return
                    try:
                        if publication.load().get(sid, False):
                            publication.save(sid, False)
                            unpublished = True
                            if self._zim_record(existing):
                                zim_refresh.schedule(lambda: SOURCE_CATALOG.get()["sources"])
                    except (OSError, ValueError) as exc:
                        raise catalog_store.RevisionConflict("could not unpublish source; removal refused") from exc
                elif isinstance(sid, str) and (is_pdf or
                        existing and self._archive_record(existing) and isinstance(fields, dict)
                        and fields.get("format", existing["configuration"]["format"]) != existing["configuration"]["format"]):
                    self._guard_published_mutation(operation, sid, fields, revision)
                try:
                    if operation == "add" and isinstance(fields, dict) and fields.get("format") in {"pdf", "epub"} and not fields.get("update_policy"):
                        fields = dict(fields, update_policy="recommend" if fields.get("source_url") else "disabled")
                    result = SOURCE_CATALOG.mutate(operation, sid, fields, revision, busy)
                    # A published ZIM's title and language are part of the
                    # independently acknowledged Kiwix manifest. Refresh
                    # after a committed metadata edit, not before it, without
                    # toggling publication or changing the installed archive.
                    if operation == "edit" and existing and self._zim_record(existing):
                        current = next(row for row in result["sources"] if row["source_id"] == sid)
                        if (self._zim_record(current) and publication.load().get(sid, False)
                                and any(existing["profile"].get(key, "") != current["profile"].get(key, "")
                                        for key in ("title", "language"))):
                            zim_refresh.schedule(lambda: SOURCE_CATALOG.get()["sources"])
                    if operation == "add" and isinstance(fields, dict) and fields.get("format") in {"pdf", "epub"}:
                        added = next(row for row in result["sources"] if row["source_id"] == sid)
                        try:
                            capability = document_capability.inspect(added)
                            document_capability.save(added, capability)
                        except (OSError, ValueError):
                            pass
                    if operation == "remove" and is_pdf:
                        document_replacement.forget(sid)
                except (catalog_store.CatalogError, OSError) as exc:
                    if unpublished:
                        # Never restore public access automatically after a failed removal.
                        raise catalog_store.RevisionConflict("source unpublished but profile removal failed; reload and retry removal") from exc
                    raise
        except catalog_store.RevisionConflict as exc:
            self._send_json(409, {"error": str(exc)})
            return
        except catalog_store.CatalogError as exc:
            self._send_json(400, {"error": str(exc)})
            return
        except OSError:
            self._send_json(503, {"error": "source catalog write failed"})
            return
        if operation == "edit" and isinstance(fields, dict) and fields.get("search_enabled") == "no" and existing:
            library_search.document_search.cancel(_index_stems(existing))
        if (operation == "edit" and isinstance(fields, dict) and fields.get("search_enabled") == "yes"
                and existing and existing["configuration"].get("search_enabled") == "no"):
            try:
                library_search.document_search.rebuild(list(_published_documents(sid)))
            except (OSError, ValueError, sqlite3.Error):
                pass
        if operation == "remove" and (deletion_job or self.headers.get("X-Axiom-Removal-Summary") == "1"):
            self._send_json(200, {"source_id": sid, "revision": result["revision"]})
            return
        if self.headers.get("X-Axiom-Overlay-Summary") == "1":
            if (operation != "add" or not isinstance(fields, dict)
                    or fields.get("map_overlay") != "trails"
                    or fields.get("update_method") != "gis"):
                self._send_json(400, {"error": "overlay summary is only available for GIS map packages"})
                return
            # Overlay batches add one package at a time. Rendering every
            # source profile after each add repeats filesystem and reader
            # status work and can exceed the reverse-proxy request timeout.
            self._send_json(200, {"source_id": sid, "revision": result["revision"]})
            return
        if operation == "edit" and self.headers.get("X-Axiom-Edit-Summary") == "1":
            self._send_json(200, {"source_id": sid, "revision": result["revision"]})
            return
        self._send_json(200, self._source_profiles(result))

    def _check_storage_change(self):
        """Check local acquisition records without probing the managed mount."""
        if (acquisition_queue.direct_pending() or
                any(row["state"] in acquisition_queue.PENDING for row in acquisition_queue.status())):
            raise BlockingIOError("Source acquisition or deletion is pending")
        manager = kolibri_admin.configured()
        if manager and (manager.active or manager.registry.pending.exists()
                or any(any(manager.read(path.stem).get(key) for key in ("installed", "partial", "legacy_packages", "native_pending")) for path in manager.state.glob("*.json"))):
            raise BlockingIOError("Educational content installed or acquisition unresolved")
        monitor = getattr(self.server, "acquisition_monitor", None)
        if monitor is not None:
            snapshot = self._snapshot()
            if snapshot["stale"] or any(
                    job.get("active") is not False or
                    job.get("state") not in {"completed", "not_started", "unavailable"}
                    for job in snapshot["acquisitions"]):
                raise BlockingIOError("External acquisition unresolved")
        with _active_downloads_lock:
            if any(job["process"].poll() is None for job in _jobs.values()):
                raise BlockingIOError("External acquisition active")
        for record in SOURCE_CATALOG.get()["sources"]:
            sid = record["source_id"]
            job = zim_jobs.read(sid)
            if job and (job["state"] not in {"completed", "cancelled"}
                        or job["state"] == "cancelled" and job.get("downloaded_bytes") not in (0, None)):
                raise BlockingIOError("ZIM acquisition unresolved")
            replacement = zim_jobs.read_candidate(sid)
            if not replacement:
                continue
            if replacement["state"] == "activated":
                expected = dict(source_id=sid, state="completed", active=False, verified=True,
                                configuration=replacement["configuration"], artifact=replacement["artifact"])
            elif replacement["state"] == "rolled_back":
                expected = replacement["previous_job"]
            elif (replacement["state"] == "equivalent" and replacement["equivalence_finalized"]
                    and job and job.get("artifact") == replacement["base_artifact"]
                    and job.get("configuration") == replacement["equivalence"]["base_configuration"]
                    and not zim_jobs.staged_present(sid + "-candidate")):
                expected = job
            else:
                raise BlockingIOError("ZIM replacement unresolved")
            if job != expected:
                raise BlockingIOError("ZIM replacement transition unresolved")

    @staticmethod
    def _valid_revision(revision):
        return type(revision) is int and revision >= 0

    def _import_pdf(self, data):
        sid = data.get("source_id")
        if (set(data) != ({"source_id", "action", "revision", "confirm_restart"} if data.get("action") == "zim-restart" else {"source_id", "action", "revision"})
                or (data.get("action") == "zim-restart" and data.get("confirm_restart") is not True)
                or not isinstance(sid, str)
                or not catalog_store.ID_RE.fullmatch(sid) or not self._valid_revision(data["revision"])):
            self._send_json(400, {"error": "import requires a source ID and catalog revision only"})
            return
        if not self.headers.get("Origin"):
            self._send_json(403, {"error": "same-origin request required"})
            return
        with publication.LOCK:
            try:
                catalog = SOURCE_CATALOG.get()
                if data["revision"] != catalog["revision"]:
                    raise ValueError("catalog revision changed")
                record = next((item for item in catalog["sources"] if item["source_id"] == sid), None)
                if record is None or not self._pdf_record(record):
                    raise ValueError("source has no PDF import adapter")
                if _document_pending(sid):
                    raise ValueError("Finish or cancel the document update first")
                artifact = pdf_source.pin(sid, record["configuration"])
                pdf_source.import_local(sid, artifact)
                if not record["profile"].get("language"):
                    language = pdf_language.installed_language(artifact)
                    if language:
                        SOURCE_CATALOG.mutate("edit", sid, {"language": language}, data["revision"])
            except catalog_store.CatalogError:
                self._send_json(503, {"error": "source catalog unavailable"})
                return
            except ValueError as exc:
                self._send_json(409, {"error": str(exc)})
                return
            except OSError:
                self._send_json(503, {"error": "PDF inbox or local storage unavailable"})
                return
        self._send_json(200, {"accepted": True, "installed_verified": True})

    def _upload_pdf(self):
        # Raw bytes; never accept a client filename or a filesystem path.
        ids = self.headers.get_all("X-Source-ID", [])
        revisions = self.headers.get_all("X-Catalog-Revision", [])
        length = int(self.headers["Content-Length"])
        additions = self.headers.get_all("X-PDF-Add", [])
        adding = additions == ["1"]
        metadata = self.headers.get_all("X-PDF-Metadata", [])
        auto_title = self.headers.get_all("X-PDF-Auto-Title", [])
        formats = self.headers.get_all("X-Document-Format", [])
        requested_format = formats[0] if formats else "pdf"
        if not self.headers.get("Origin"):
            self._send_json(403, {"error": "same-origin request required"})
            return
        if (len(ids) != 1 or not catalog_store.ID_RE.fullmatch(ids[0])
                or len(revisions) != 1 or not re.fullmatch(r"[0-9]{1,20}", revisions[0])
                or length <= 0 or self.headers.get("Content-Encoding")
                or (additions and not adding) or (adding and len(metadata) != 1)
                or (not adding and metadata)
                or (auto_title and (not adding or auto_title != ["1"]))
                or len(formats) > 1 or requested_format not in {"pdf", "epub"}):
            self._send_json(400, {"error": "invalid PDF upload metadata"})
            return
        sid, revision = ids[0], int(revisions[0])
        fields = {}
        if adding:
            try:
                if len(metadata[0]) > 8192:
                    raise ValueError
                fields = json.loads(unquote(metadata[0], errors="strict"))
                SOURCE_CATALOG._validate_fields(fields, catalog_store.PROFILE_FIELDS | {"source_url", "license", "update_policy"} | update_discovery_config.FIELDS,
                                                required={"title"})
                fields["format"] = requested_format
                if not fields.get("update_policy") or fields.get("update_policy") == "recommend":
                    fields["update_policy"] = "disabled"
                update_discovery_config.settings(fields)
                if fields.get("source_url") and not pdf_source.valid_source_url(fields["source_url"]):
                    raise ValueError
            except (ValueError, UnicodeError):
                self._send_json(400, {"error": "invalid new PDF source metadata"})
                return
        # Read at most the verified request length before acquiring the shared lock.
        try:
            data = self.rfile.read(length)
        except OSError:
            self._send_json(400, {"error": "PDF upload interrupted"})
            return
        if len(data) != length:
            self._send_json(400, {"error": "PDF upload incomplete"})
            return
        with publication.LOCK:
            try:
                catalog = SOURCE_CATALOG.get()
                if revision != catalog["revision"]:
                    raise ValueError("catalog revision changed")
                record = next((item for item in catalog["sources"] if item["source_id"] == sid), None)
                if adding:
                    if record is not None or len(catalog["sources"]) >= catalog_store.MAX_ENTRIES:
                        raise ValueError("source ID already exists or catalog is full")
                elif record is None or not (self._pdf_record(record) if requested_format == "pdf" else self._epub_record(record)):
                    raise ValueError("source has no matching document upload adapter")
                if _document_pending(sid):
                    raise ValueError("Finish or cancel the document update first")
                if publication.load().get(sid, False):
                    raise ValueError("Unpublish source before uploading")
                config = {} if adding else record["configuration"]
                size = config.get("expected_size_bytes") or None
                digest = config.get("sha256") or None
                if size and int(size) != length:
                    raise ValueError("Upload size does not match the catalog pin")
                if requested_format == "epub":
                    observed, extracted = epub_source.install_stream(sid, BytesIO(data), expected_size=length,
                                                                    expected_sha256=digest)
                    profile = fields if adding else record["profile"]
                    for key in ("author", "publisher", "language"):
                        if not profile.get(key) and extracted.get(key):
                            fields[key] = extracted[key]
                    if adding and auto_title and extracted.get("title"):
                        fields["title"] = extracted["title"]
                else:
                    observed = pdf_source.install_stream(sid, BytesIO(data), expected_size=length,
                                                         expected_sha256=digest)
                    if adding and auto_title:
                        fields["title"] = pdf_source.simple_document_title(data) or fields["title"]
                    if not (fields if adding else record["profile"]).get("language"):
                        language = pdf_language.detect(data)
                        if language:
                            fields["language"] = language
                note = "Uploaded by administrator; SHA-256 calculated locally, not independently publisher-verified."
                provenance = config.get("provenance", "").strip()
                if provenance:
                    provenance = provenance[:catalog_store.MAX_FIELD-len(note)-1] + " " + note
                else:
                    provenance = note
                fields.update(expected_size_bytes=str(observed["bytes"]), sha256=observed["sha256"],
                              provenance=provenance)
                updated = SOURCE_CATALOG.mutate("add" if adding else "edit", sid, fields, revision,
                                                activity_action="uploaded")
            except catalog_store.RevisionConflict as exc:
                self._send_json(409, {"error": str(exc)})
                return
            except catalog_store.CatalogError:
                self._send_json(503, {"error": "source catalog unavailable"})
                return
            except ValueError as exc:
                self._send_json(409, {"error": str(exc)})
                return
            except OSError:
                self._send_json(503, {"error": "PDF storage or catalog I/O failed"})
                return
        self._send_json(200, {"accepted": True, "installed_verified": True, "revision": updated["revision"]})

    def _download_pdf(self, data):
        sid = data.get("source_id")
        adding = data.get("action") == "epub-add-download"
        required = {"source_id", "action", "revision"} | ({"fields", "auto_title"} if adding else set())
        if (set(data) != required or not isinstance(sid, str)
                or not catalog_store.ID_RE.fullmatch(sid) or not self._valid_revision(data["revision"])):
            self._send_json(400, {"error": "download requires a source ID and catalog revision only"})
            return
        if not self.headers.get("Origin"):
            self._send_json(403, {"error": "same-origin request required"})
            return
        fields = {}
        if adding:
            try:
                if type(data["auto_title"]) is not bool:
                    raise ValueError("invalid automatic title flag")
                fields = dict(data["fields"]) if isinstance(data["fields"], dict) else None
                SOURCE_CATALOG._validate_fields(fields, catalog_store.PROFILE_FIELDS | {"source_url", "license", "update_policy"} | update_discovery_config.FIELDS,
                                                required={"title", "source_url"})
                if not pdf_source.valid_source_url(fields["source_url"]):
                    raise ValueError("A direct HTTPS EPUB URL is required")
                fields["format"] = "epub"
                if not fields.get("update_policy"):
                    fields["update_policy"] = "recommend"
                update_discovery_config.settings(fields)
            except (ValueError, TypeError):
                self._send_json(400, {"error": "invalid new EPUB source metadata"})
                return
        try:
            with publication.LOCK:
                catalog = SOURCE_CATALOG.get()
                if data["revision"] != catalog["revision"]:
                    raise ValueError("catalog revision changed")
                record = next((item for item in catalog["sources"] if item["source_id"] == sid), None)
                is_epub = data["action"] in {"epub-download", "epub-add-download"}
                if adding:
                    if record is not None or len(catalog["sources"]) >= catalog_store.MAX_ENTRIES:
                        raise ValueError("source ID already exists or catalog is full")
                elif record is None or not (self._epub_record(record) if is_epub else self._pdf_record(record)):
                    raise ValueError("source has no matching document download adapter")
                if _document_pending(sid):
                    raise ValueError("Finish or cancel the document update first")
                if publication.load().get(sid, False):
                    raise ValueError("Unpublish source before downloading")
                config = fields if adding else record["configuration"]
            result = _acquire_document(sid, record, config, data["revision"], is_epub,
                                       fields, adding=adding, auto_title=data.get("auto_title"))
        except catalog_store.RevisionConflict as exc:
            self._send_json(409, {"error": str(exc)})
            return
        except catalog_store.CatalogError:
            self._send_json(503, {"error": "source catalog unavailable"})
            return
        except (ValueError, BlockingIOError) as exc:
            self._send_json(409, {"error": str(exc)})
            return
        except FileNotFoundError:
            self._send_json(503, {"error": "PDF storage parent directory or catalog path is missing"})
            return
        except PermissionError:
            self._send_json(503, {"error": "PDF storage or catalog is not writable by the application"})
            return
        except OSError:
            self._send_json(503, {"error": "PDF storage or catalog I/O failed"})
            return
        self._send_json(200, result)

    def _delete_downloaded_files(self, data, *, deletion_job=None):
        sid = data.get("source_id")
        preview = "confirmation" not in data
        if (set(data) != ({"source_id", "action", "revision"} if preview else
                          {"source_id", "action", "revision", "confirmation"})
                or not isinstance(sid, str) or not catalog_store.ID_RE.fullmatch(sid)
                or not self._valid_revision(data["revision"])
                or not preview and (not isinstance(data["confirmation"], str)
                                    or not re.fullmatch("[a-f0-9]{64}", data["confirmation"]))):
            self._send_json(400, {"error": "Invalid file deletion request"})
            return
        if not self.headers.get("Origin"):
            self._send_json(403, {"error": "same-origin request required"})
            return

        unpublished = False
        removed = 0
        try:
            with publication.LOCK:
                catalog = SOURCE_CATALOG.get()
                if data["revision"] != catalog["revision"]:
                    raise ValueError("Catalog changed; review the source again")
                record = next((item for item in catalog["sources"] if item["source_id"] == sid), None)
                if not record:
                    raise ValueError("Source has no managed installation")
                kind = record["configuration"]["format"]
                if kind not in zim_source.ARCHIVE_FORMATS | structured_source.FORMATS | {"pdf", "epub"}:
                    raise ValueError("Source has no supported downloaded files")
                if acquisition_queue.direct_pending(sid) or any(job["source_id"] == sid and job["state"] in acquisition_queue.PENDING
                       and job["id"] != deletion_job for job in acquisition_queue.status()):
                    raise ValueError("Finish or cancel this source’s pending operation first")
                files = (zim_jobs.downloaded_zim(sid) if kind in zim_source.ARCHIVE_FORMATS | structured_source.FORMATS
                         else pdf_source.downloaded_documents(sid, kind))
                with files as (directory, opened):
                    enabled = publication.load().get(sid, False)
                    listed = [dict(filename=name, bytes=size) for name, _, size in opened]
                    identities = [zim_jobs.archive_identity(os.fstat(stream.fileno())) for _, stream, _ in opened]
                    derived = (pmtiles_source.installed_overlay(zim_jobs.read(sid))
                               if kind == "zip" else None)
                    encoded = json.dumps([sid, kind, enabled, listed, identities, derived], sort_keys=True).encode()
                    token = hashlib.sha256(encoded).hexdigest()
                    if preview:
                        result = dict(files=listed, published=enabled, confirmation=token)
                    else:
                        if data["confirmation"] != token:
                            raise ValueError("Files or publication changed; review the deletion again")
                        if deletion_job is None and self.headers.get("X-Axiom-Async-Deletion") == "1":
                            ids = acquisition_queue.enqueue([dict(source_id=sid, title=record["profile"]["title"],
                                operation="delete-files", configuration=data, bytes=0)], None,
                                storage_settings.load_settings())
                            self._send_json(202, {"job_id": ids[0]})
                            return
                        with job_logging.operation(sid, deletion_job, "delete-files", "cleanup"):
                            if enabled:
                                publication.save(sid, False)
                                unpublished = True
                            activity_key = source_activity.prepare_delete(directory, [name for name, _, _ in opened],
                                                                           sid=sid, name=record["profile"]["title"])
                            try:
                                for name, stream, _ in opened:
                                    pdf_source.unlink_managed_file(directory, stream, name)
                                    removed += 1
                                    if deletion_job:
                                        acquisition_queue.progress(deletion_job, f"Removed {removed} of {len(opened)} files")
                                if deletion_job:
                                    acquisition_queue.progress(deletion_job, "Finishing installation cleanup")
                                if kind in zim_source.ARCHIVE_FORMATS | structured_source.FORMATS:
                                    zim_jobs.remove_structured_index_for(zim_jobs.read(sid), directory)
                                    if kind == "zip":
                                        pmtiles_source.remove_overlay_for(zim_jobs.read(sid))
                                    zim_jobs.forget_deleted_installation(sid)
                                else:
                                    document_replacement.forget(sid)
                                os.fsync(directory)
                            finally:
                                if kind == "zim" and (unpublished or removed):
                                    zim_refresh.schedule(lambda: SOURCE_CATALOG.get()["sources"])
                            source_activity.finish_delete(activity_key)
                            result = dict(deleted=removed)
        except (BlockingIOError, ValueError, OSError, sqlite3.Error, catalog_store.CatalogError) as exc:
            reason = (str(exc) if isinstance(exc, ValueError) else
                      "Another acquisition is active" if isinstance(exc, BlockingIOError) else
                      "Catalog, queue or storage operation failed")
            if unpublished or removed:
                prefix = "Source unpublished. " if unpublished else ""
                reason = f"{prefix}Deletion incomplete after removing {removed} file(s). {reason}"
            self._send_json(409, {"error": reason})
            return
        self._send_json(200, result)

    def _delete_staged_update(self, data):
        if not self.headers.get("Origin"):
            self._send_json(403, {"error": "same-origin request required"})
            return
        sid, digest, revision = data.get("source_id"), data.get("candidate_sha256"), data.get("revision")
        if (set(data) != {"action", "source_id", "candidate_sha256", "revision", "confirm"}
                or data["confirm"] is not True or not self._valid_revision(revision)
                or not isinstance(sid, str) or not catalog_store.ID_RE.fullmatch(sid)
                or not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest)):
            self._send_json(400, {"error": "Invalid staged update deletion request"})
            return
        with publication.LOCK:
            try:
                if acquisition_queue.deletion_pending(sid):
                    raise ValueError("Source deletion is pending")
                if acquisition_queue.publication_pending(sid):
                    raise ValueError("Update publication is already queued or running")
                catalog = SOURCE_CATALOG.get()
                if revision != catalog["revision"]:
                    raise ValueError("Catalog changed. Reload and review the staged update.")
                record = next((row for row in catalog["sources"] if row["source_id"] == sid), None)
                if record and record["configuration"]["format"] in document_replacement.FORMATS:
                    if _document_pending(sid):
                        raise ValueError("Finish or cancel the document update first")
                    with job_logging.operation(sid, None, "delete-staged", "cleanup"), zim_jobs.worker_lock(source_id=sid):
                        document_replacement.delete_staged(record, digest)
                    self._send_json(200, {"accepted": True, "source_id": sid, "state": "discarded", "revision": revision})
                    return
                if not record or not self._archive_record(record):
                    raise ValueError("No matching archive source")
                def restore_profile(live):
                    update_check_store.require_recheck(sid)
                    fields = {key: live["configuration"][key] for key in
                              ("source_url", "sha256", "expected_size_bytes")}
                    for digest_field in ("publisher_sha1", "publisher_md5"):
                        if digest_field in live["configuration"] or digest_field in record["configuration"]:
                            fields[digest_field] = live["configuration"].get(digest_field, "")
                    installed = kiwix_update_discovery.installed_identity_from_job(live, live["artifact"])
                    if installed:
                        fields["edition"] = installed["edition"]
                    if any((record["profile"] if key == "edition" else record["configuration"]).get(key, "") != value
                           for key, value in fields.items()):
                        SOURCE_CATALOG.mutate("edit", sid, fields, revision)

                with job_logging.operation(sid, None, "delete-staged", "cleanup"):
                    result = zim_jobs.delete_verified_candidate(
                        sid, record["configuration"], digest, restore_profile=restore_profile)
                result["revision"] = SOURCE_CATALOG.get()["revision"]
            except (BlockingIOError, ValueError) as exc:
                self._send_json(409, {"error": str(exc) or "ZIM storage is busy"})
                return
            except OSError:
                self._send_json(503, {"error": "Staged update could not be removed safely"})
                return
        self._send_json(200, result)

    def _download_zim_update(self, data):
        """Start an operator-selected replacement using server-side update evidence."""
        if not self.headers.get("Origin"):
            self._send_json(403, {"error": "same-origin request required"})
            return
        sid, digest = data.get("source_id"), data.get("candidate_sha256")
        revision = data.get("revision")
        if (set(data) != {"action", "source_id", "revision", "candidate_sha256"}
                or not isinstance(sid, str) or not catalog_store.ID_RE.fullmatch(sid)
                or not self._valid_revision(revision) or not isinstance(digest, str)
                or not re.fullmatch(r"[a-f0-9]{32}|[a-f0-9]{40}|[a-f0-9]{64}", digest)):
            self._send_json(400, {"error": "Invalid ZIM update request"})
            return
        with publication.LOCK:
            try:
                if acquisition_queue.deletion_pending(sid):
                    raise ValueError("Source deletion is pending")
                catalog = SOURCE_CATALOG.get()
                if revision != catalog["revision"]:
                    raise ValueError("Catalog changed. Reload and review the update again.")
                record = next((row for row in catalog["sources"] if row["source_id"] == sid), None)
                if record and record["configuration"]["format"] in document_replacement.FORMATS:
                    job = _document_update_job(record, digest, "download-update")
                    job["configuration"]["trigger"] = "manual"
                    settings = storage_settings.load_settings()
                    available = lambda: _batch_available(settings, {record["configuration"]["format"]})
                    ids = acquisition_queue.enqueue([job], available, settings)
                    self._send_json(202, {"accepted": True, "job_id": ids[0]})
                    return
                if record and record["configuration"]["format"] in {"csv", "json"}:
                    job = _publisher_update_job(record, digest, "download-update")
                    settings = storage_settings.load_settings()
                    available = lambda: _batch_available(settings, {record["configuration"]["format"]})
                    ids = acquisition_queue.enqueue([job], available, settings)
                    self._send_json(202, {"accepted": True, "job_id": ids[0]})
                    return
                if not record or not self._archive_record(record):
                    raise ValueError("Source does not support archive updates")
                config = record["configuration"]
                if update_discovery_config.settings(config)["method"] not in {"kiwix", "archive", "builds", "gis"}:
                    raise ValueError("Source does not use a versioned archive update method")
                update = kiwix_update_discovery.cached_checked_source(sid)
                fields = _reviewed_update_fields(update, digest)
                replacement_config = config | fields
                current = zim_jobs.candidate_status(sid)
                if current and current["state"] != "activated":
                    raise ValueError("Finish or discard the current replacement first.")
                # The serving job remains authoritative until explicit activation.
                # A prepared candidate survives a failed attempt to start the worker.
                SOURCE_CATALOG.mutate("edit", sid, fields, revision)
                zim_jobs.prepare_candidate(sid, replacement_config, replace_activated=True)
                result = zim_jobs.start_candidate_acquisition(sid, replacement_config,
                    reviewed_edition=fields.get("edition"))
            except BlockingIOError:
                self._send_json(409, {"error": "This ZIM already has an active job or storage maintenance is running"})
                return
            except ValueError as exc:
                self._send_json(409, {"error": str(exc)})
                return
            except OSError:
                self._send_json(503, {"error": "ZIM update storage unavailable"})
                return
        self._send_json(202, result)

    def _start_zim(self, data):
        sid = data.get("source_id")
        expected_keys = ({"source_id", "action", "revision", "confirm_restart"}
                         if data.get("action") in {"zim-restart", "zim-replacement-restart", "zim-replacement-activate", "zim-replacement-rollback", "zim-delete-installed"}
                         else {"source_id", "action", "revision"})
        snapshot = data.get("snapshot_sha256")
        if "snapshot_sha256" in data:
            if (data.get("action") != "zim-replacement-restart" or not isinstance(snapshot, str)
                    or not re.fullmatch(r"[a-f0-9]{64}", snapshot)):
                self._send_json(400, {"error": "Invalid dataset snapshot review"})
                return
            expected_keys.add("snapshot_sha256")
        reviewed = data.get("expected_replacement")
        if "expected_replacement" in data:
            if (data.get("action") not in {"zim-replacement-activate", "zim-replacement-rollback"}
                    or not isinstance(reviewed, str) or not re.fullmatch(r"[a-f0-9]{64}", reviewed)):
                self._send_json(400, {"error": "Invalid replacement review token"})
                return
            expected_keys.add("expected_replacement")
        review_kwargs = {"expected_replacement": reviewed} if reviewed is not None else {}
        if (set(data) != expected_keys
                or (data.get("action") in {"zim-restart", "zim-replacement-restart", "zim-replacement-activate", "zim-replacement-rollback", "zim-delete-installed"} and data.get("confirm_restart") is not True)
                or not isinstance(sid, str)
                or data.get("action") not in {"zim-download", "zim-resume", "zim-pause", "zim-cancel", "zim-cancel-keep", "zim-restart", "zim-retry", "zim-revalidate", "zim-replacement-prepare", "zim-replacement-discard", "zim-replacement-activate", "zim-replacement-rollback", "zim-replacement-download", "zim-replacement-restart", "zim-replacement-cancel", "zim-delete-installed"}
                or not catalog_store.ID_RE.fullmatch(sid) or not self._valid_revision(data["revision"])):
            self._send_json(400, {"error": "ZIM control requires a source ID and current revision only"})
            return
        if not self.headers.get("Origin"):
            self._send_json(403, {"error": "same-origin request required"})
            return
        with publication.LOCK:
            try:
                if acquisition_queue.deletion_pending(sid):
                    raise ValueError("Source deletion is pending")
                if acquisition_queue.publication_pending(sid):
                    raise ValueError("Update publication is already queued or running")
                catalog = SOURCE_CATALOG.get()
                if data["revision"] != catalog["revision"]:
                    raise ValueError("catalog revision changed")
                record = next((r for r in catalog["sources"] if r["source_id"] == sid), None)
                if record and record["configuration"]["format"] in document_replacement.FORMATS:
                    action = data["action"]
                    if action not in {"zim-replacement-activate", "zim-replacement-rollback"}:
                        raise ValueError("Use the document update controls")
                    if _document_pending(sid):
                        raise ValueError("Finish or cancel the document update first")
                    with zim_jobs.worker_lock(source_id=sid):
                        updated = document_replacement.switch(SOURCE_CATALOG, record, catalog["revision"],
                                                              rollback=action == "zim-replacement-rollback", **review_kwargs)
                    self._send_json(200, {"accepted": True, "revision": updated["revision"]})
                    return
                if not record or not select_lifecycle(sid, record["configuration"]).get("zim_download"):
                    raise ValueError("Source has no supported ZIM download URL")
                operation = data["action"]
                if publication.load().get(sid) and not operation.startswith("zim-replacement-"):
                    raise ValueError("Unpublish before downloading or deleting")
                if operation == "zim-delete-installed":
                    result = zim_jobs.delete_installed(sid)
                elif operation == "zim-replacement-cancel":
                    result = zim_jobs.cancel_candidate_acquisition(sid, record["configuration"])
                elif operation == "zim-replacement-download":
                    candidate = zim_jobs.read_candidate(sid)
                    if candidate and candidate["state"] == "equivalent":
                        if any(row["source_id"] == sid and row["state"] in acquisition_queue.PENDING
                               for row in acquisition_queue.status()):
                            raise ValueError("Equivalent update is being finalized by the queue")
                        state, detail = _finish_equivalent_update(sid, candidate["configuration"])
                        if state != "completed":
                            raise BlockingIOError("Replacement worker is still running")
                        result = {"accepted": True, "source_id": sid, "state": "equivalent", "detail": detail}
                    else:
                        result = zim_jobs.start_candidate_acquisition(sid, record["configuration"])
                elif operation == "zim-replacement-restart":
                    result = (_restart_content_snapshot(record, snapshot, catalog["revision"]) if snapshot else
                              zim_jobs.start_candidate_acquisition(sid, record["configuration"], restart=True))
                elif operation == "zim-replacement-activate":
                    result = zim_jobs.activate_candidate(sid, record["configuration"], **review_kwargs)
                elif operation == "zim-replacement-rollback":
                    result = zim_jobs.rollback_candidate(sid, record["configuration"], **review_kwargs)
                elif operation == "zim-replacement-prepare":
                    result = zim_jobs.prepare_candidate(sid, record["configuration"])
                elif operation == "zim-replacement-discard":
                    result = zim_jobs.discard_candidate(sid, record["configuration"])
                elif operation in {"zim-pause", "zim-cancel", "zim-cancel-keep"}:
                    result = zim_jobs.control(sid, record["configuration"], operation.removeprefix("zim-"))
                elif operation == "zim-revalidate":
                    result = zim_jobs.revalidate(sid, record["configuration"])
                elif operation == "zim-resume":
                    result = zim_jobs.start(sid, record["configuration"], resume=True)
                elif operation == "zim-restart":
                    result = zim_jobs.start(sid, record["configuration"], restart=True)
                elif operation == "zim-retry":
                    result = zim_jobs.start(sid, record["configuration"], retry=True)
                else:
                    result = zim_jobs.start(sid, record["configuration"])
            except BlockingIOError:
                self._send_json(409, {"error": "This ZIM already has an active job or storage maintenance is running"})
                return
            except ValueError as exc:
                self._send_json(409, {"error": str(exc)})
                return
            except FileNotFoundError:
                self._send_json(503, {"error": "Required storage root or staging/library parent directory is missing. Check Storage settings."})
                return
            except PermissionError:
                self._send_json(503, {"error": "Application cannot write its ZIM job records or configured storage. Check storage permissions."})
                return
            except OSError:
                self._send_json(503, {"error": "ZIM job or storage unavailable; check Storage settings before retrying"})
                return
        if self._zim_record(record) and operation in {"zim-replacement-activate", "zim-replacement-rollback"}:
            # Kiwix reads a separate manifest and only acknowledges the
            # exact loaded book set. A failed activation must restore the
            # retained previous verified serving record, never delete it.
            if operation == "zim-replacement-activate":
                zim_refresh.schedule(
                    lambda: SOURCE_CATALOG.get()["sources"],
                    activated_source=sid,
                    activated_configuration=record["configuration"],
                )
            else:
                zim_refresh.schedule(lambda: SOURCE_CATALOG.get()["sources"])
        self._send_json(202, result)

    def _refuse_acquisition(self, data):
        def refuse(status, error):
            self._send_json(status, {"accepted": False, "error": error})

        sid, action = data.get("source_id"), data.get("action")
        if not isinstance(sid, str) or not catalog_store.ID_RE.fullmatch(sid):
            return refuse(400, "invalid source_id")
        if not isinstance(action, str) or action not in ACTION_LABELS:
            return refuse(400, "unknown action")
        if set(data) != {"source_id", "action", "revision"} or not self._valid_revision(data["revision"]):
            return refuse(400, "action requires a catalog revision and accepts no acquisition metadata")
        with publication.LOCK:
            try:
                catalog = SOURCE_CATALOG.get()
            except (catalog_store.CatalogError, OSError):
                return refuse(503, "source catalog unavailable")
            if data["revision"] != catalog["revision"]:
                return refuse(409, "catalog revision changed")
            record = next((record for record in catalog["sources"] if record["source_id"] == sid), None)
            if record is None:
                return refuse(400, "unknown source_id: no configured profile")
            life = select_lifecycle(sid, record["configuration"])
            if not life["artifact"]:
                return refuse(409, life["acquisition_reason"] or "Use the ZIM Download action")
            snapshot = self._snapshot()
            matching = self._matched_snapshot(snapshot, {sid: life["artifact"]})
            if (source_busy(snapshot, sid) or (any(job["source_id"] == sid for job in snapshot["acquisitions"])
                                               and not matching["acquisitions"])):
                return refuse(409, "source has active or unresolved acquisition")
            # No admin-triggered acquisition is implemented, even for a trusted pin.
            return refuse(503, life["acquisition_reason"])

    @staticmethod
    def _guard_published_mutation(operation, sid, fields, revision):
        if operation not in ("remove", "edit", "add"):
            return
        try:
            record = next((r for r in SOURCE_CATALOG.get()["sources"] if r["source_id"] == sid), None)
            if record:
                managed_catalog.guard_parent_change(record["configuration"], operation, fields)
            enabled = publication.load().get(sid, False)
        except (OSError, ValueError) as exc:
            raise catalog_store.RevisionConflict("publication state unavailable; source mutation refused") from exc
        if not enabled:
            return
        if operation in ("remove", "add"):
            raise catalog_store.RevisionConflict("unpublish source before removing or re-adding it")
        guarded_fields = catalog_store.ARTIFACT_CONFIG_FIELDS
        if isinstance(fields, dict) and fields.keys() & guarded_fields:
            catalog = SOURCE_CATALOG.get()
            if catalog["revision"] != revision:
                raise catalog_store.RevisionConflict("catalog revision changed")
            record = next((item for item in catalog["sources"] if item["source_id"] == sid), None)
            if record:
                config = record["configuration"]
                proposed = config | fields
                if any(proposed.get(k, "") != config.get(k, "") for k in guarded_fields):
                    raise catalog_store.RevisionConflict("unpublish source before changing artifact configuration")

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        # Suppress default per-request stderr logging; structured logging
        # is handled by the systemd unit.
        return


_UNSUPPORTED_REASONS = {
    "pmtiles": "Map files are not indexed",
    "kolibri": "Kolibri content is not indexed",
    "csv": "Structured data (CSV) is not indexed",
    "json": "Structured data (JSON) is not indexed",
}


def _index_stems(record):
    """Document id prefixes this source's index files use: its own id, or each catalog PDF's."""
    stems = {record["source_id"]}
    if record["configuration"].get("format") == "catalog":
        stems |= {entry["artifact"]["filename"].split(".")[0] for entry in managed_catalog.safe_entries(record)}
    return stems


def _search_index_details(failures):
    """Report failed documents and every configured source that is not indexed.

    Only current publications are listed as failed, so a failure for a replaced
    edition or removed source never appears. Reasons are fixed strings.
    """
    wanted = {stem: (sha256, reason) for stem, sha256, reason in failures}
    with publication.LOCK:
        enabled = publication.load()
        catalog = SOURCE_CATALOG.get()
    failed, unindexed = [], []
    for record in catalog["sources"]:
        config = record["configuration"]
        kind = config.get("format")
        if kind in (None, "", "unspecified"):
            continue
        sid = record["source_id"]
        title = (record.get("profile") or {}).get("title") or sid
        if kind == "zim":
            # ZIM archives have their own Kiwix index, which search already queries.
            continue
        if kind not in {"pdf", "epub", "catalog"}:
            unindexed.append(dict(source_id=sid, name=title,
                                  reason=_UNSUPPORTED_REASONS.get(kind, "This format is not indexed")))
            continue
        if config.get("search_enabled") == "no":
            unindexed.append(dict(source_id=sid, name=title, reason="Search indexing is turned off for this source"))
            continue
        if not wanted:
            continue
        if kind == "catalog":
            candidates = [(entry["artifact"], f"{title} · {entry['item']['title']}")
                          for entry in managed_catalog.safe_entries(record)
                          if entry["record"]["configuration"]["format"] == "pdf"]
        elif enabled.get(sid):
            adapter = pdf_source if kind == "pdf" else epub_source
            try:
                candidates = [(adapter.pin(sid, config), title)]
            except ValueError:
                continue
        else:
            continue
        for artifact, name in candidates:
            hit = wanted.get(artifact["filename"].split(".")[0])
            if hit and hit[0] == artifact["sha256"]:
                failed.append(dict(source_id=sid, name=name, reason=hit[1]))
    return failed, unindexed, catalog.get("revision")


def _published_documents(source_id=None):
    """Discover pins without holding the publication lock during extraction."""
    with publication.LOCK:
        enabled = publication.load()
        records = SOURCE_CATALOG.get()["sources"]
    for record in records:
        if source_id is not None and record["source_id"] != source_id:
            continue
        config = record["configuration"]
        if config.get("search_enabled") == "no":
            continue
        kind = config.get("format")
        if kind == "catalog":
            for entry in managed_catalog.safe_entries(record):
                if entry["record"]["configuration"]["format"] == "pdf":
                    yield entry["artifact"], "pdf"
            continue
        sid = record["source_id"]
        if kind not in {"pdf", "epub"} or not enabled.get(sid):
            continue
        adapter = pdf_source if kind == "pdf" else epub_source
        try:
            yield adapter.pin(sid, config), kind
        except ValueError:
            continue


def main() -> None:
    """Start the admin API server."""
    job_logging.configure()
    config = security.load_config()
    server = ThreadingHTTPServer((config.host, config.port), AdminAPIHandler)
    server.axiom_config = config
    server.managed_acquisition_only = True
    recovery_shutdown = _start_archive_recovery()
    queue_shutdown = acquisition_queue.start(_execute_batch_job, poll=_poll_automatic_updates)
    schedule_shutdown = kiwix_update_scheduler.start()
    stop_indexing = library_search.document_search.start(_published_documents)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        recovery_shutdown.set()
        queue_shutdown.set()
        schedule_shutdown.set()
        stop_indexing()
        server.server_close()


if __name__ == "__main__":
    main()
