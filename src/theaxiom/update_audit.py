"""Read-only report of configured sources and their durable update evidence.

This command performs no network requests or content transfers. It reads the
source catalog, completed local job records, document pins, and update-check
cache to explain the status currently shown by the admin UI.
"""
from __future__ import annotations

import argparse
from collections import Counter
import base64
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import stat
import subprocess
from contextlib import contextmanager
import time
from urllib.parse import urlsplit
import zlib

from . import (
    document_replacement,
    kiwix_update_discovery,
    kolibri_publication,
    pdf_transport,
    source_catalog,
    storage_settings,
    structured_update_discovery,
    update_discovery_config,
    update_check_store,
    zim_jobs,
)

MAX_CATALOG_BYTES = 16 * 1024 * 1024
MAX_STATE_BYTES = 16384
DIGEST = re.compile(r"[a-f0-9]{64}")
MAX_CHECK_AGE = 48 * 60 * 60


def _read_json(path: Path, limit: int):
    """Read one small regular file without following links or creating state."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > limit:
                return None
            with os.fdopen(fd, "rb", closefd=False) as stream:
                payload = stream.read(limit + 1)
        finally:
            os.close(fd)
        if len(payload) > limit:
            return None
        value = json.loads(payload)
        return value if isinstance(value, dict) else None
    except (OSError, ValueError, TypeError, RecursionError):
        return None


def _endpoint_label(value: str) -> str:
    """Keep the authoritative HTTPS host/path while dropping credentials/query."""
    try:
        parsed = urlsplit(value)
        host = parsed.hostname
        if parsed.scheme != "https" or not host or parsed.port:
            return "invalid or unavailable"
        return f"https://{host}{parsed.path}"
    except ValueError:
        return "invalid or unavailable"


def _safe_text(value, limit=160):
    if not isinstance(value, str) or any(ord(char) < 32 for char in value):
        return None
    value = " ".join(value.split())
    return value[:limit] if value else None


def _timestamp(value):
    if type(value) not in (int, float) or not 0 < value < 4102444800:
        return None
    return datetime.fromtimestamp(value, timezone.utc).isoformat()


def _kolibri_installed_identity(record):
    """Read only a completed native install bound to the acknowledged registry."""
    try:
        registry = kolibri_publication.configured_registry()
        if registry is None:
            return None, None, None
        sid = record["source_id"]
        config = record.get("configuration")
        if not isinstance(config, dict):
            return None, None, None
        # Registry.acknowledged validates both legacy and current registry
        # formats against the read-only native database and pending marker.
        identity = registry.acknowledged().get(sid)
        if (not isinstance(identity, dict)
                or identity.get("channel_id") != config.get("kolibri_channel_id")
                or type(identity.get("version")) is not int or identity["version"] < 0
                or not DIGEST.fullmatch(str(identity.get("manifest_sha256", "")))):
            return None, None, None
        job = _read_json(registry.root / "jobs" / f"{sid}.json", MAX_STATE_BYTES)
        artifact = job.get("installed") if job else None
        selection = artifact.get("selection") if isinstance(artifact, dict) else None
        if (not job or job.get("source_id") != sid or job.get("state") != "completed"
                or (job.get("verified") is not None and job.get("verified") is not True)
                or job.get("active") is True or not isinstance(selection, dict)
                or selection.get("channel_id") != identity["channel_id"]
                or selection.get("version") != identity["version"]
                or artifact.get("manifest_sha256") != identity["manifest_sha256"]
                or not DIGEST.fullmatch(str(selection.get("metadata_sha256", "")))):
            return None, None, None
        return identity["manifest_sha256"], str(identity["version"]), None
    except (OSError, ValueError, KeyError, TypeError):
        return None, None, None


def _kolibri_identity_evidence(record):
    """Explain why a configured Kolibri source has no trusted installed identity."""
    try:
        registry = kolibri_publication.configured_registry()
        if registry is None:
            return "native publication registry is not configured"
        sid = record.get("source_id")
        config = record.get("configuration")
        if not isinstance(config, dict):
            return "configured Kolibri source identity is invalid"
        try:
            registry.pending.lstat()
        except FileNotFoundError:
            pass
        else:
            return "native publication is pending recovery"
        installed, published = registry.read_state()
        identity = installed.get(sid)
        if not isinstance(identity, dict):
            return "no installed registry identity exists for this source"
        if identity.get("channel_id") != config.get("kolibri_channel_id"):
            return "installed registry channel does not match the configured source"
        if published.get(sid) != identity:
            return "installed channel is not acknowledged as published"
        if registry.acknowledged().get(sid) != identity:
            return "published registry identity does not match acknowledged native database state"
        job = _read_json(registry.root / "jobs" / f"{sid}.json", MAX_STATE_BYTES)
        if not job:
            return "completed native job ledger is missing or invalid"
        if job.get("source_id") != sid or job.get("state") != "completed":
            return "native job ledger does not record a completed install"
        if (job.get("verified") is not None and job.get("verified") is not True) or job.get("active") is True:
            return "native job ledger is explicitly unverified or active"
        artifact = job.get("installed")
        selection = artifact.get("selection") if isinstance(artifact, dict) else None
        if (not isinstance(selection, dict)
                or selection.get("channel_id") != identity.get("channel_id")
                or selection.get("version") != identity.get("version")
                or artifact.get("manifest_sha256") != identity.get("manifest_sha256")
                or not DIGEST.fullmatch(str(selection.get("metadata_sha256", "")))):
            return "completed native job ledger does not match the published manifest"
        return "no trusted installed Kolibri identity is available"
    except (OSError, ValueError, KeyError, TypeError):
        return "native publication registry or job evidence is malformed or unavailable"


def _installed_identity(record):
    """Use persisted, completed evidence only; never call recovery/status paths."""
    sid = record.get("source_id")
    config = record.get("configuration")
    profile = record.get("profile")
    if not isinstance(sid, str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,63}", sid):
        raise ValueError("configured source catalog contains an invalid source ID")
    if not isinstance(config, dict):
        return None, None, None
    kind = config.get("format")
    edition = profile.get("edition") if isinstance(profile, dict) else None
    if kind in document_replacement.FORMATS:
        try:
            pin = document_replacement.installed(record, verify=False)
        except (OSError, ValueError, KeyError, TypeError):
            pin = None
        if pin and DIGEST.fullmatch(str(pin.get("sha256", ""))):
            return pin["sha256"], edition, pin.get("bytes")
        return None, edition, None
    if kind == "kolibri":
        return _kolibri_installed_identity(record)
    try:
        job = zim_jobs.read(sid)
    except (OSError, ValueError, KeyError, TypeError):
        job = None
    if (not job or job.get("state") != "completed" or job.get("verified") is not True
            or job.get("active") is True):
        return None, edition, None
    if not zim_jobs.matches(job, config):
        # A failed replacement can leave a reviewed pin on the profile.
        # Verify the serving file by its own ledger without opening the candidate payload.
        try:
            if (kind not in {"json", "csv"} or not structured_update_discovery.failed_content_base(
                    sid, config, job, zim_jobs.read_candidate(sid))
                    or not zim_jobs.installed(job, job["configuration"])):
                return None, edition, None
        except (OSError, ValueError, KeyError, TypeError):
            return None, edition, None
    artifact = job.get("artifact")
    if not isinstance(artifact, dict):
        return None, edition, None
    digest = artifact.get("sha256")
    if not isinstance(digest, str) or not DIGEST.fullmatch(digest):
        return None, edition, None
    job_config = job.get("configuration", {})
    if kind == "zim":
        try:
            identity = kiwix_update_discovery.installed_identity_from_job(job, artifact)
            if identity:
                edition = identity.get("edition") or edition
        except (ValueError, KeyError, TypeError):
            pass
    else:
        edition = job_config.get("edition") or edition
    return digest, edition, artifact.get("bytes")


def _check_record(path: Path, source_id: str, digest: str):
    value = _read_json(path, MAX_STATE_BYTES)
    if (not value or value.get("source_id") != source_id
            or value.get("installed_sha256") != digest
            or type(value.get("checked_at")) not in (int, float)
            or not isinstance(value.get("result"), dict)):
        return None
    try:
        update_check_store._validated(source_id, digest, value["checked_at"], value["result"])
    except (ValueError, TypeError, KeyError):
        return None
    return value


def _check_summary(source_id: str, digest: str | None, check_root: Path, *, now: float):
    if not digest:
        return {
            "status": "unable_to_determine",
            "evidence": "no verified installed digest to bind update evidence",
            "checked_at": None,
            "last_successful_check_at": None,
            "candidate_edition": None,
            "update_available": False,
        }
    current = _check_record(check_root / f"{source_id}.json", source_id, digest)
    history = _check_record(check_root / f"{source_id}.last-success.json", source_id, digest)
    if not current:
        return {
            "status": "unable_to_determine",
            "evidence": "no matching update-check record for the installed digest",
            "checked_at": None,
            "last_successful_check_at": _timestamp(history["checked_at"]) if history else None,
            "candidate_edition": None,
            "update_available": False,
        }
    result = current["result"]
    state = result.get("state")
    if state not in {
        "update_available", "up_to_date", "older_candidate", "unable_to_determine",
        "no_newer_edition_listed", "representation_changed", "representation_unchanged",
    }:
        state = "unable_to_determine"
    checked_at = current["checked_at"]
    if type(checked_at) not in (int, float) or not 0 < checked_at <= now:
        return {
            "status": "unable_to_determine",
            "evidence": "invalid update-check timestamp",
            "checked_at": None,
            "last_successful_check_at": None,
            "candidate_edition": None,
            "update_available": False,
        }
    successful = history or (current if state != "unable_to_determine" else None)
    if state != "unable_to_determine" and now - checked_at > MAX_CHECK_AGE:
        state = "stale"
    evidence = result.get("evidence")
    if not isinstance(evidence, str):
        evidence = ""
    evidence = " ".join(evidence.split())[:300]
    candidate = result.get("candidate_edition")
    if not candidate and state == "unable_to_determine" and history:
        candidate = history.get("result", {}).get("candidate_edition")
    candidate = _safe_text(candidate, 128)
    return {
        "status": state if isinstance(state, str) else "unable_to_determine",
        "evidence": evidence,
        "checked_at": _timestamp(checked_at),
        "last_successful_check_at": _timestamp(successful["checked_at"]) if successful else None,
        "candidate_edition": candidate if isinstance(candidate, str) else None,
        "update_available": state == "update_available",
    }


def inventory(*, now=None, catalog_path: Path | None = None):
    """Return a sanitized, read-only inventory of active and shipped sources."""
    present = time.time() if now is None else now
    settings_path = Path(os.environ.get("THEAXIOM_STORAGE_SETTINGS", storage_settings.SETTINGS_PATH))
    target = catalog_path or Path(os.environ.get(
        "THEAXIOM_SOURCE_CATALOG", settings_path.with_name("sources.json")))
    catalog = _read_json(target, MAX_CATALOG_BYTES)
    if not catalog or not isinstance(catalog.get("sources"), list):
        raise ValueError("configured source catalog is unavailable or invalid")
    active = [row for row in catalog["sources"] if isinstance(row, dict)]
    ids = {row.get("source_id") for row in active}
    shipped = source_catalog.builtin_sources()
    shipped_by_id = {row["source_id"]: row for row in shipped}
    check_root = settings_path.with_name("update-checks")
    publication = _read_json(settings_path.with_name("publication.json"), MAX_CATALOG_BYTES)
    rows = []
    for record in active:
        sid = record.get("source_id")
        profile = record.get("profile") if isinstance(record.get("profile"), dict) else {}
        config = record.get("configuration") if isinstance(record.get("configuration"), dict) else {}
        kind = config.get("format") if isinstance(config.get("format"), str) else "unknown"
        digest, installed_edition, installed_bytes = _installed_identity(record)
        try:
            discovery = update_discovery_config.settings(config)
            policy, window_start, window_end = update_discovery_config.policy(config, discovery["method"])
            endpoint = discovery["endpoint"]
            if policy == "disabled":
                status = "disabled"
                check = {
                    "status": status, "evidence": "update checks are disabled by source policy",
                    "checked_at": None, "last_successful_check_at": None,
                    "candidate_edition": None, "update_available": False,
                }
            elif discovery["method"] == "manual":
                status = "unsupported"
                check = {
                    "status": status, "evidence": "no automatic metadata discovery endpoint",
                    "checked_at": None, "last_successful_check_at": None,
                    "candidate_edition": None, "update_available": False,
                }
            else:
                cache_id = (update_discovery_config.cache_identity(config, digest)
                            if digest and kind != "kolibri" else digest)
                check = _check_summary(sid, cache_id, check_root, now=present)
                if kind == "kolibri" and digest is None:
                    check["evidence"] = _kolibri_identity_evidence(record)
                status = check["status"]
        except (ValueError, TypeError, KeyError):
            discovery = {"method": "invalid", "endpoint": ""}
            policy, window_start, window_end = "invalid", "", ""
            endpoint = ""
            check = {
                "status": "unsupported", "evidence": "invalid or incompatible discovery configuration",
                "checked_at": None, "last_successful_check_at": None,
                "candidate_edition": None, "update_available": False,
            }
            status = check["status"]
        seed = shipped_by_id.get(sid)
        rows.append({
            "source_id": sid,
            "title": _safe_text(profile.get("title"), 200) or sid,
            "format": kind,
            "shipped_kind": seed.get("kind") if seed else None,
            "installed": digest is not None,
            **({"publication_enabled": publication.get(sid) is True}
               if kind in {"json", "csv"} and publication is not None else {}),
            "installed_edition": _safe_text(installed_edition, 128),
            "installed_bytes": installed_bytes if type(installed_bytes) is int else None,
            "update_policy": policy,
            "update_method": discovery["method"],
            "periodic_check_enabled": bool(discovery.get("periodic")),
            "maintenance_window": [window_start, window_end] if window_start or window_end else None,
            "update_endpoint": _endpoint_label(endpoint) if endpoint else None,
            "status": status,
            "checked_at": check["checked_at"],
            "last_successful_check_at": check["last_successful_check_at"],
            "evidence": check["evidence"],
            "upstream_candidate_edition": check["candidate_edition"],
            "update_available": check["update_available"],
        })
    shipped_rows = [{
        "source_id": item["source_id"],
        "title": _safe_text(item.get("title"), 200) or item["source_id"],
        "kind": item.get("kind", "unknown"),
        "configured": item["source_id"] in ids,
    } for item in shipped]
    return {
        "generated_at": datetime.fromtimestamp(present, timezone.utc).isoformat(),
        "catalog_revision": catalog.get("revision") if type(catalog.get("revision")) is int and catalog["revision"] >= 0 else None,
        "configured_source_count": len(rows),
        "status_counts": dict(Counter(row["status"] for row in rows)),
        "configured_sources": rows,
        "shipped_source_count": len(shipped_rows),
        "shipped_sources": shipped_rows,
        "network_requests": 0,
        "content_transfers": 0,
        "writes": 0,
    }


def compressed_report(result):
    """Return a compact, checksummed-by-JSON transport for bounded AC logs."""
    payload = json.dumps(result, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {
        "encoding": "zlib+base64",
        "generated_at": result.get("generated_at"),
        "configured_source_count": result.get("configured_source_count"),
        "status_counts": result.get("status_counts"),
        "report_zlib_base64": base64.b64encode(zlib.compress(payload, 9)).decode("ascii"),
    }




KOLIBRI_ENV_KEYS = (
    "THEAXIOM_KOLIBRI_PUBLICATIONS", "THEAXIOM_KOLIBRI_DATABASE",
    "THEAXIOM_KOLIBRI_EXECUTABLE", "THEAXIOM_KOLIBRI_HOME",
)


@contextmanager
def live_service_kolibri_environment(*, proc_root: Path = Path("/proc"), service_pid=None):
    """Use only the four effective Kolibri paths from the live service process."""
    if service_pid is None:
        result = subprocess.run(
            ["systemctl", "show", "theaxiom.service", "-p", "MainPID", "--value"],
            capture_output=True, text=True, check=True, timeout=5)
        service_pid = result.stdout.strip()
    if not isinstance(service_pid, str) or not re.fullmatch(r"[1-9][0-9]{0,9}", service_pid):
        raise ValueError("live Axiom service PID unavailable")
    proc = proc_root / service_pid
    if proc.stat().st_uid != os.getuid():
        raise ValueError("live Axiom service identity mismatch")
    def read_command():
        with (proc / "cmdline").open("rb") as stream:
            raw = stream.read(4097)
        if len(raw) > 4096 or not raw.endswith(bytes([0])):
            raise ValueError("live Axiom service command unavailable")
        return raw.split(bytes([0]))

    cmdline = read_command()
    if (not cmdline or cmdline[0] != b"/opt/theaxiom/app/.venv/bin/python"
            or cmdline[1:3] != [b"-m", b"theaxiom.admin_api"]):
        raise ValueError("live Axiom service command mismatch")
    with (proc / "environ").open("rb") as stream:
        raw = stream.read(256 * 1024 + 1)
    if len(raw) > 256 * 1024 or not raw.endswith(bytes([0])):
        raise ValueError("live Axiom service environment unavailable")
    allowed = {key.encode() for key in KOLIBRI_ENV_KEYS}
    values = {}
    for entry in raw.split(bytes([0])):
        key, separator, value = entry.partition(b"=")
        if not separator or key not in allowed:
            continue
        if key in values or len(value) > 4096:
            raise ValueError("invalid live Kolibri setting")
        decoded = value.decode("utf-8")
        if not decoded.startswith("/") or any(ord(char) < 32 for char in decoded):
            raise ValueError("invalid live Kolibri setting")
        values[key] = decoded
    # Detect a service restart during the read; never combine stale evidence.
    if (proc.stat().st_uid != os.getuid()
            or read_command()[:3] != cmdline[:3]):
        raise ValueError("live Axiom service changed during audit")
    previous = {key: os.environ.get(key) for key in KOLIBRI_ENV_KEYS}
    try:
        for key in KOLIBRI_ENV_KEYS:
            if key.encode() in values:
                os.environ[key] = values[key.encode()]
            else:
                os.environ.pop(key, None)
        yield
    finally:
        for key, old in previous.items():
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old

def probe_source(source_id: str, *, catalog_path: Path | None = None):
    """Probe configured publisher metadata without reading content or writing state."""
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,63}", source_id):
        raise ValueError("invalid source ID")
    settings_path = Path(os.environ.get("THEAXIOM_STORAGE_SETTINGS", storage_settings.SETTINGS_PATH))
    target = catalog_path or Path(os.environ.get(
        "THEAXIOM_SOURCE_CATALOG", settings_path.with_name("sources.json")))
    catalog = _read_json(target, MAX_CATALOG_BYTES)
    if not catalog or not isinstance(catalog.get("sources"), list):
        raise ValueError("configured source catalog is unavailable or invalid")
    matches = [row for row in catalog["sources"]
               if isinstance(row, dict) and row.get("source_id") == source_id]
    if len(matches) != 1:
        raise ValueError("source is missing or duplicated")
    config = matches[0].get("configuration")
    if not isinstance(config, dict):
        raise ValueError("invalid source configuration")
    selected = update_discovery_config.settings(config)
    policy, _, _ = update_discovery_config.policy(config, selected["method"])
    if selected["method"] != "head" or policy == "disabled":
        raise ValueError("source has no enabled HEAD metadata discovery")
    # probe_document_metadata follows only the publisher's validated, bounded
    # HTTPS redirect policy and reads headers only. No update cache is changed.
    try:
        response = pdf_transport.probe_document_metadata(selected["endpoint"])
    except (OSError, ValueError) as exc:
        raise ValueError(pdf_transport.metadata_failure_evidence(exc)) from None
    return {
        "source_id": source_id,
        "method": "head",
        "reachable": response["reachable"],
        "status": response["status"],
        "strong_etag": bool(response.get("etag")),
        "network_requests": "bounded_metadata_only",
        "content_transfers": 0,
        "writes": 0,
    }

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="emit full JSON")
    parser.add_argument("--report-blob", action="store_true",
                        help="emit compressed full JSON with summary for bounded logs")
    parser.add_argument("--live-service-kolibri-env", action="store_true",
                        help="read effective Kolibri paths from the running service")
    parser.add_argument("--probe-source", metavar="SOURCE_ID",
                        help="perform one bounded HEAD metadata check of a configured source")
    args = parser.parse_args(argv)
    try:
        if args.live_service_kolibri_env and args.probe_source:
            raise ValueError("live-service audit cannot run a publisher probe")
        if args.live_service_kolibri_env:
            with live_service_kolibri_environment():
                result = inventory()
        else:
            result = probe_source(args.probe_source) if args.probe_source else inventory()
    except (OSError, ValueError) as exc:
        parser.exit(1, f"update audit unavailable: {exc}\n")
    output = compressed_report(result) if args.report_blob and not args.probe_source else result
    print(json.dumps(output, sort_keys=True,
                     separators=(",", ":") if args.report_blob else None,
                     indent=None if args.report_blob else 2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
