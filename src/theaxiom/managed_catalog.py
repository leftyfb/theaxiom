"""Shared administrative interface for registered multi-item catalog adapters."""
import hashlib
import json
import logging
import os
import re
import threading
import time

from . import acquisition_progress, acquisition_queue, catalog_asset, catalog_content_check, catalog_store, item_catalog, nps_catalog, pdf_source, pdf_transport, publication, storage, storage_settings, job_logging

LOG = logging.getLogger(__name__)
PROVIDERS = {nps_catalog.PROVIDER: nps_catalog}
_LOCK = threading.Lock()
_REFRESH = {}
# Live advisory transfer state, scoped to a particular queue job. The durable
# queue remains authoritative for completion, failure, and restart recovery.
_TRANSFERS = {}
FILTERS = {"query", "place", "format", "selected_only", "page", "count"}


def provider_for(config):
    if config.get("format") != "catalog":
        return None
    provider = config.get("catalog_provider")
    return provider if isinstance(provider, str) and provider in PROVIDERS else None


def _refresh(provider):
    diagnostic = job_logging.JobLog(provider, None, "catalog-refresh")
    diagnostic.progress("discovery")
    try:
        PROVIDERS[provider].refresh()
        result = "complete"
    except Exception as exc:
        diagnostic.failure(exc)
        result = "failed"
    diagnostic.finish(result)
    with _LOCK:
        _REFRESH[provider] = result


def _start(provider):
    with _LOCK:
        if _REFRESH.get(provider) == "running":
            return
        _REFRESH[provider] = "running"
        worker = threading.Thread(target=_refresh, args=(provider,), daemon=True)
        worker.start()


def request(config, data):
    provider = provider_for(config)
    if provider is None:
        raise ValueError("Source has no supported catalog provider")
    action = data.get("action")
    fields = {k: v for k, v in data.items() if k not in {"action", "source_id"}}
    if action == "refresh" and not fields:
        _start(provider)
    elif action == "browse" and fields.keys() <= FILTERS:
        pass
    elif action == "select" and set(fields) in ({"revision", "ids", "enabled"}, {"revision", "ids", "enabled", "filters"}):
        filters = fields.pop("filters", {})
        if not isinstance(filters, dict) or filters.keys() - FILTERS:
            raise ValueError("Invalid catalog selection filters")
        with publication.LOCK:
            # Selection changes never change publication or a queued operation's
            # reviewed metadata. Preserve retained metadata on reselection.
            item_catalog.select(provider, **fields, restore_retained=True)
        fields = filters
    elif action == "select-matching" and set(fields) == {"revision", "enabled", "filters"}:
        filters = fields["filters"]
        if (not isinstance(filters, dict) or filters.keys() - (FILTERS - {"page", "count"})
                or type(fields["enabled"]) is not bool or type(fields["revision"]) is not int):
            raise ValueError("Invalid catalog filter selection")
        with publication.LOCK:
            item_catalog.select_matching(provider, fields["revision"], fields["enabled"], restore_retained=True, **filters)
        fields = {}
    elif action == "clear-selection" and set(fields) == {"revision"}:
        with publication.LOCK:
            selected, _ = review(provider, fields["revision"])
            if selected:
                item_catalog.select(provider, fields["revision"], list(selected), False)
        fields = {}
    elif action == "accept-metadata" and set(fields) == {"revision", "item_id"}:
        with publication.LOCK:
            sid = child_id(provider, fields["item_id"])
            if sid in records(provider) or sid in pending() or publication.load().get(sid):
                raise ValueError("Downloaded or active items require a verified replacement")
            item_catalog.adopt_current(provider, **fields)
        fields = {}
    elif action in {"download", "update", "check-content", "update-selected"} and fields.keys() in ({"revision"}, {"revision", "ids"}):
        with publication.LOCK:
            return queue(provider, data["source_id"], replacing=action in {"update", "update-selected"},
                         checking=action == "check-content", check_first=action == "update-selected", **fields)
    elif action == "delete" and fields.keys() in ({"revision", "item_id"}, {"revision", "item_id", "confirmation"}):
        with publication.LOCK:
            return delete(provider, **fields)
    elif action == "publish-selected" and set(fields) == {"revision"}:
        with publication.LOCK:
            return publish_selected(provider, fields["revision"])
    elif action == "publish" and fields.keys() == {"revision", "item_id", "enabled"}:
        with publication.LOCK:
            publish(provider, **fields)
        fields = {}
    else:
        raise ValueError("Invalid catalog action")
    result = item_catalog.browse(provider, **fields)
    with _LOCK:
        result["refresh"] = _REFRESH.get(provider, "idle")
    return decorate(provider, result)


LIMIT = pdf_source.MAX_STREAM_BYTES


def limit_for(kind):
    if kind == "pdf":
        return LIMIT
    if kind in catalog_asset.FORMATS:
        return catalog_asset.MAX_BYTES
    raise ValueError("Unsupported catalog asset format")


def supported(provider, item):
    return item["format"] in getattr(PROVIDERS[provider], "SUPPORTED_FORMATS", {"pdf"})


def _ready(artifact, *, verify=False):
    return (catalog_asset.ready(artifact, verify=verify) if artifact and artifact.get("format") in catalog_asset.FORMATS
            else pdf_source.ready(artifact, verify=verify))


def reader_path(sid, kind):
    return (pdf_source.ROUTE_PREFIX if kind == "pdf" else catalog_asset.ROUTE_PREFIX) + sid


def child_id(provider, item_id):
    if provider not in PROVIDERS or not isinstance(item_id, str) or not item_catalog.ID.fullmatch(item_id):
        raise ValueError("Invalid catalog item")
    return "catalog-item-" + hashlib.sha256((provider + ":" + item_id).encode()).hexdigest()[:48]


def record_store(provider):
    if provider not in PROVIDERS:
        raise ValueError("Unknown catalog provider")
    return catalog_store.CatalogStore(storage_settings.SETTINGS_PATH.with_name(
        "catalog-documents-" + provider + ".json"), seed_defaults=False,
        max_entries=item_catalog.MAX_ITEMS, max_bytes=item_catalog.MAX_BYTES)


def records(provider):
    return {r["source_id"]: r for r in record_store(provider).get()["sources"]}


def pin(record):
    try:
        if not record:
            return None
        config = record["configuration"]
        kind = config["format"]
        adapter = pdf_source if kind == "pdf" else catalog_asset
        return adapter.pin(record["source_id"], config, max_bytes=limit_for(kind))
    except ValueError:
        return None


def review(provider, revision):
    actual, selected, current = item_catalog.selection(provider)
    if type(revision) is not int or revision != actual:
        raise item_catalog.RevisionConflict("Catalog revision changed; review again")
    return selected, current


def pending():
    return {j["source_id"]: j for j in acquisition_queue.status()
            if j["state"] in acquisition_queue.PENDING}


def update_candidate(provider, item, current, record):
    """Return a candidate only for a reviewed metadata or byte change."""
    if not current or not record:
        return None
    try:
        candidate = PROVIDERS[provider].document_candidate(current)
    except ValueError:
        return None
    evidence = catalog_content_check.load(record, current)
    if evidence and evidence["digest"] != record["configuration"].get("sha256"):
        candidate.update(sha256=evidence["digest"], expected_size_bytes=str(evidence["bytes"]))
        return candidate
    return candidate if current != item else None


def queue(provider, parent_id, revision, ids=None, *, replacing=False, checking=False, check_first=False):
    selected, current = review(provider, revision)
    existing, jobs, enabled = records(provider), pending(), publication.load()
    ids = list(selected) if ids is None else ids
    if (not isinstance(ids, list) or not ids or len(ids) > item_catalog.MAX_ITEMS
            or any(not isinstance(i, str) or i not in selected for i in ids)
            or len(set(ids)) != len(ids)):
        raise ValueError("Invalid selected items")
    batch = []
    for item_id in ids:
        item = selected[item_id]
        sid = child_id(provider, item_id)
        record = existing.get(sid)
        if sid in jobs:
            continue
        if replacing or checking:
            if not _ready(pin(record)) or item_id not in current:
                continue
            reviewed = current[item_id]
        else:
            if enabled.get(sid) or _ready(pin(record)) or current.get(item_id) != item:
                continue
            reviewed = item
        try:
            candidate = (update_candidate(provider, item, reviewed, record) if replacing and not check_first
                         else PROVIDERS[provider].document_candidate(reviewed))
        except ValueError:
            continue
        if candidate is None:
            continue
        previous = record["configuration"] if record else None
        kind = candidate["format"]
        maximum = limit_for(kind)
        if previous and (previous.get("format") != kind
                         or (kind == "pdf" and previous.get("source_url") != candidate["source_url"])):
            raise ValueError("Installed item identity differs")
        batch.append(dict(source_id=sid, title=item["title"],
                          operation="catalog-check" if checking else "catalog-pdf" if kind == "pdf" else "catalog-asset",
                          configuration=dict(provider=provider, parent_id=parent_id,
                                             item=reviewed, candidate=candidate, previous=previous,
                                             replacing=replacing, checking=checking, check_first=check_first, previous_item=item),
                          bytes=0 if checking else maximum))
    if not batch:
        raise ValueError("No selected items eligible for content check" if checking else
                         "No selected items eligible for update" if replacing else
                         "No selected items eligible for download")
    settings = storage_settings.load_settings()
    if checking:
        return dict(queued=len(acquisition_queue.enqueue(batch, None, settings)))
    def available():
        sample = storage.inspect_storage(settings, formats=tuple(sorted({job["configuration"]["candidate"]["format"] for job in batch})))
        if not sample["write_ready"]:
            raise ValueError("Configured storage is not ready for acquisition")
        return max(0, sample["free_bytes"] - settings["minimum_free_bytes"])
    ids = acquisition_queue.enqueue(batch, available, settings)
    return dict(queued=len(ids))


def execute_job(job, payload, stopping, shutdown, *, catalog, acquire):
    job_id = job["id"]
    diagnostic = job_logging.JobLog(job["source_id"], job_id, job["operation"])
    meter = acquisition_progress.Meter()
    def progress(phase, received, total, **extra):
        diagnostic.progress(phase, received, total)
        meter.report(phase, received, total, **extra)
    with _LOCK:
        _TRANSFERS[job_id] = meter
    try:
        return _execute_job(job, payload, stopping, shutdown, catalog=catalog, acquire=acquire,
                            progress=progress)
    finally:
        with _LOCK:
            _TRANSFERS.pop(job_id, None)


def _execute_job(job, payload, stopping, shutdown, *, catalog, acquire, progress):
    provider, item = payload["provider"], payload["item"]
    sid = child_id(provider, item["id"])
    if sid != job["source_id"]:
        raise ValueError("Catalog item identity changed")
    if job["state"] == "running":
        return "interrupted", "Document transfer interrupted; review before retrying"
    with publication.LOCK:
        if not any(r["source_id"] == payload["parent_id"] and provider_for(r["configuration"]) == provider
                   for r in catalog["sources"]):
            raise ValueError("Parent catalog no longer configured")
        replacing = payload.get("replacing", False)
        checking = payload.get("checking", False)
        check_first = payload.get("check_first", False)
        previous_item = payload.get("previous_item", item)
        def check_review():
            _, selected, current, retained = item_catalog.selection_state(provider)
            if (selected.get(item["id"]) or retained.get(item["id"])) != previous_item or current.get(item["id"]) != item:
                raise ValueError("Reviewed catalog metadata changed; review before downloading")
        check_review()
        if not (replacing or checking) and publication.load().get(sid):
            raise ValueError("Unpublish item before downloading")
        candidate = PROVIDERS[provider].document_candidate(item)
        kind = candidate["format"]
        maximum = limit_for(kind)
        if (job["operation"] == "catalog-pdf" and kind != "pdf") or (
                job["operation"] == "catalog-asset" and kind not in catalog_asset.FORMATS):
            raise ValueError("Catalog job format changed")
        reviewed_candidate = dict(payload["candidate"])
        if replacing and not check_first:
            # A queued byte-change approval remains bound to the reviewed
            # digest even if advisory evidence expires while waiting.
            expected_digest = reviewed_candidate.pop("sha256", None)
            expected_bytes = reviewed_candidate.pop("expected_size_bytes", None)
            if expected_digest is None and item == previous_item:
                raise ValueError("Content change has not been reviewed")
            if (expected_digest is not None and (not re.fullmatch(r"[a-f0-9]{64}", expected_digest)
                    or not isinstance(expected_bytes, str) or not expected_bytes.isdecimal()
                    or not 0 < int(expected_bytes) <= maximum)):
                raise ValueError("Invalid reviewed document identity")
        if candidate != reviewed_candidate:
            raise ValueError("Catalog document metadata changed")
        candidate = dict(payload["candidate"])
        settings = storage_settings.load_settings()
        if settings != json.loads(job["storage"]):
            raise ValueError("Storage settings changed")
        if not checking:
            sample = storage.inspect_storage(settings, formats=(kind,))
            if not sample["write_ready"] or sample["free_bytes"] - settings["minimum_free_bytes"] < job["bytes"]:
                raise ValueError("Insufficient writable storage for reserved document")
        store = record_store(provider)
        snapshot = store.get()
        record = next((r for r in snapshot["sources"] if r["source_id"] == sid), None)
        previous = record["configuration"] if record else None
        if previous != payload["previous"]:
            raise ValueError("Catalog item configuration changed")
        if stopping() or shutdown.is_set():
            raise acquisition_queue.Cancelled()
    resolver = getattr(PROVIDERS[provider], "resolve_candidate", None)
    if resolver and kind != "pdf":
        progress("connecting", 0, None)
        candidate = resolver(item, candidate)
    if previous and previous.get("source_url") != candidate["source_url"]:
        raise ValueError("Installed item original URL differs")
    def stop():
        return stopping() or shutdown.is_set()
    if stop():
        raise acquisition_queue.Cancelled()

    def transfer(config, fields, *, replacing=False):
        if kind == "pdf":
            return acquire(sid, record or {"profile": candidate, "configuration": config},
                config, snapshot["revision"], False, fields, adding=record is None,
                stop=stop, activity_trigger="batch", store=store, stream_limit=maximum,
                before_commit=check_review if replacing else None, progress=progress)
        def attempt():
            progress("connecting", 0, None)
            size = config.get("expected_size_bytes")
            return catalog_asset.download(sid, kind, config["source_url"],
                expected_size=int(size) if size else None,
                expected_sha256=config.get("sha256") or None, stop=stop, progress=progress)
        def retry(count, delay, error):
            progress("retrying", 0, None, retry=count, delay=delay)
        artifact = pdf_transport.run_with_download_retries(attempt, stopped=stop, on_retry=retry)
        progress("installing", artifact["bytes"], artifact["bytes"])
        with publication.LOCK:
            if stop():
                raise acquisition_queue.Cancelled()
            check_review()
            if storage_settings.load_settings() != settings:
                raise ValueError("Catalog asset storage settings changed")
            latest = store.get()
            current = next((row for row in latest["sources"] if row["source_id"] == sid), None)
            if current != record:
                raise ValueError("Catalog item configuration changed during transfer")
            fields.update(expected_size_bytes=str(artifact["bytes"]), sha256=artifact["sha256"])
            reindex = replacing and kind == "pdf" and publication.load().get(sid)
            store.mutate("add" if record is None else "edit", sid, fields, latest["revision"],
                         activity_action="updated" if replacing else "downloaded", activity_trigger="batch")
            if reindex:
                from . import document_search
                document_search.schedule(artifact, "pdf", previous=pin(record))

    if checking:
        old = pin(record)
        if not _ready(old, verify=True):
            raise ValueError("Previously installed document failed verification")
        digest, size = catalog_content_check.inspect(candidate["source_url"], maximum,
            stopped=stop, format_name=kind, progress=progress)
        if stopping() or shutdown.is_set():
            raise acquisition_queue.Cancelled()
        check_review()
        catalog_content_check.save(record, item, digest, size)
        return "completed", "Content differs; update available" if digest != old["sha256"] else "Content unchanged"
    if replacing:
        old = pin(record)
        if not _ready(old, verify=True):
            raise ValueError("Previously installed document failed verification")
        if check_first:
            digest, size = catalog_content_check.inspect(candidate["source_url"], maximum,
                stopped=stop, format_name=kind, progress=progress)
            check_review()
            if stopping() or shutdown.is_set():
                raise acquisition_queue.Cancelled()
            catalog_content_check.save(record, item, digest, size)
            if digest == old["sha256"] and item == previous_item:
                return "completed", "Content unchanged; already up to date"
            candidate = dict(candidate, sha256=digest, expected_size_bytes=str(size))
        # Download and verify under a fresh, unpinned candidate. The old
        # content-addressed document remains the serving pin until commit.
        transfer(candidate, dict(candidate), replacing=True)
        with publication.LOCK:
            check_review()
            item_catalog.commit_reviewed(provider, previous_item, item)
        new = pin(records(provider).get(sid))
        if not _ready(new, verify=True):
            raise ValueError("Replacement document failed verification")
        if old["filename"] != new["filename"]:
            try:
                with pdf_source.downloaded_documents(sid, kind, max_bytes=maximum) as (directory, files):
                    for name, stream, _ in files:
                        if name == old["filename"]:
                            pdf_source.unlink_managed_file(directory, stream, name)
                    os.fsync(directory)
            except (OSError, ValueError):
                LOG.exception("Verified catalog update committed; superseded file cleanup failed")
                return "completed", "Updated; superseded file cleanup failed"
        return "completed", "Updated; publication preserved"
    config = previous if record else candidate
    transfer(config, {} if record else dict(candidate))
    return "completed", ""


def publish(provider, revision, item_id, enabled):
    selected, _ = review(provider, revision)
    sid = child_id(provider, item_id)
    if type(enabled) is not bool or sid in pending():
        raise ValueError("Invalid publication request or pending transfer")
    if enabled:
        # Individual publication is independent of batch checkbox state.
        # Use the original reviewed metadata, not a newly discovered edition.
        item = selected.get(item_id) or item_catalog.retained_items(provider).get(item_id)
        artifact = pin(records(provider).get(sid))
        if not item or not item["rights_confirmed"] or not _ready(artifact, verify=True):
            raise ValueError("Verified document with confirmed rights required")
    publication.save(sid, enabled)
    if enabled and item["format"] == "pdf":
        from . import document_search
        document_search.schedule(artifact, "pdf")


def publish_selected(provider, revision):
    """Publish verified selected items across all pages, never unverified files."""
    selected, _ = review(provider, revision)
    installed, enabled, jobs = records(provider), publication.load(), pending()
    ready, already, skipped = [], 0, 0
    for item_id, item in selected.items():
        sid = child_id(provider, item_id)
        if enabled.get(sid):
            already += 1
        elif (sid not in jobs and item["rights_confirmed"]
              and _ready(pin(installed.get(sid)), verify=True)):
            ready.append(sid)
        else:
            skipped += 1
    published = 0
    for sid in ready:
        try:
            publication.save(sid, True)
            if installed[sid]["configuration"]["format"] == "pdf":
                from . import document_search
                document_search.schedule(pin(installed[sid]), "pdf")
        except (OSError, ValueError):
            LOG.exception("Selected catalog publication stopped")
            return dict(published=published, already_published=already,
                        skipped=skipped, failed=len(ready)-published)
        published += 1
    return dict(published=published, already_published=already, skipped=skipped, failed=0)


def source_status(provider, queue_rows=()):
    """Aggregate local child state without changing selection or publication.

    Retained downloads count even if deselected. Published counts require
    a reviewed, rights-confirmed, available document, as in public_entries.
    Use the lock-free publication snapshot so admin polling stays responsive.
    """
    if provider not in PROVIDERS:
        raise ValueError("Unknown catalog provider")
    _, selected, _, retained = item_catalog.selection_state(provider)
    enabled = publication.snapshot()
    selected_ids = {child_id(provider, item_id) for item_id, item in (retained | selected).items()
                    if item["rights_confirmed"]}
    result = dict(downloaded=0, published=0, bytes=0, unavailable=0)
    # Reuse the existing bounded queue snapshot even when no catalog panel is open.
    latest = {}
    for job in queue_rows:
        if job["source_id"] in selected_ids and job["operation"].startswith("catalog-"):
            latest.setdefault(job["source_id"], job)
    if any(row["state"] != "completed" for row in latest.values()):
        with _LOCK:
            meters = dict(_TRANSFERS)
        result["jobs"] = [dict(state=job["state"], title=job["title"],
                               transfer=meters[job["id"]].snapshot()
                               if job["state"] == "running" and job["id"] in meters else None)
                          for job in latest.values()]
    candidates = {}
    for sid, record in records(provider).items():
        artifact = pin(record)
        if artifact:
            candidates.setdefault(record["configuration"]["format"], []).append(
                (sid, artifact))
        else:
            result["unavailable"] += 1
    for kind, entries in candidates.items():
        available = _available_catalog_files(kind, entries)
        for sid, artifact in entries:
            if sid in available:
                result["downloaded"] += 1
                result["bytes"] += artifact["bytes"]
                if sid in selected_ids and enabled.get(sid):
                    result["published"] += 1
            else:
                result["unavailable"] += 1
    return result


def _available_catalog_files(kind, entries):
    """Check each pinned file, sharing only the checked directory within this pass."""
    available = set()
    try:
        with pdf_source._directory("library", format_name=kind) as (directory, mount, _):
            for sid, artifact in entries:
                try:
                    with pdf_source._file(directory, mount, artifact["filename"], artifact["bytes"]):
                        available.add(sid)
                except (OSError, ValueError):
                    continue
            with pdf_source._directory("library", format_name=kind) as (current, current_mount, _):
                before, after = os.fstat(directory), os.fstat(current)
                if mount != current_mount or (before.st_dev, before.st_ino) != (after.st_dev, after.st_ino):
                    return set()
    except (OSError, ValueError):
        return set()
    return available


def public_entries(parent):
    provider = provider_for(parent["configuration"])
    if not provider:
        return []
    enabled = publication.load()
    if not any(sid.startswith("catalog-item-") and value for sid, value in enabled.items()):
        return []
    reviewed = item_catalog.reviewed_selection(provider)
    if not reviewed:
        return []
    installed = records(provider)
    candidates = {}
    for item_id, item in reviewed.items():
        sid = child_id(provider, item_id)
        if not enabled.get(sid) or not item["rights_confirmed"]:
            continue
        record = installed.get(sid)
        artifact = pin(record)
        if artifact:
            kind = record["configuration"]["format"]
            candidates.setdefault(kind, []).append(dict(
                item=item, record=record, artifact=artifact, path=reader_path(sid, kind)))
    result = []
    for kind, entries in candidates.items():
        # One checked directory and mount snapshot per format, rather than
        # repeating mount discovery and directory traversal for every item.
        # Each file is still opened independently, without following symlinks,
        # and checked for ownership, links, mode, mount and exact pinned size.
        verified = []
        try:
            with pdf_source._directory("library", format_name=kind) as (directory, mount, _):
                for entry in entries:
                    artifact = entry["artifact"]
                    try:
                        with pdf_source._file(directory, mount, artifact["filename"], artifact["bytes"]):
                            verified.append(entry)
                    except (OSError, ValueError):
                        continue
                # Revalidate the named directory after the pass. Do not return
                # entries from an unmounted or replaced directory.
                with pdf_source._directory("library", format_name=kind) as (current, current_mount, _):
                    before, after = os.fstat(directory), os.fstat(current)
                    if (mount != current_mount or
                            (before.st_dev, before.st_ino) != (after.st_dev, after.st_ino)):
                        continue
            result.extend(verified)
        except (OSError, ValueError):
            continue
    return sorted(result, key=lambda r: (r["item"]["title"].casefold(), r["item"]["id"]))


def public_record(catalog, sid):
    if not sid.startswith("catalog-item-"):
        return None
    for parent in catalog["sources"]:
        for entry in public_entries(parent):
            if entry["record"]["source_id"] == sid:
                return entry["record"]
    return None


def decorate(provider, result):
    # Advisory status: do not block on the lock held by a running transfer.
    installed, enabled = records(provider), publication.snapshot()
    jobs = {}
    with _LOCK:
        transfers = dict(_TRANSFERS)
    for job in acquisition_queue.status():
        if job["state"] == "running" and job["id"] in transfers:
            job["transfer"] = transfers[job["id"]].snapshot()
        jobs.setdefault(job["source_id"], job)
    _, selected, current, retained = item_catalog.selection_state(provider)
    # Counts include retained downloads and queued work; bulk eligibility
    # depends only on the current checkbox selection, not publication.
    # Job bytes represent reservations, not actual transfer progress.
    summary = dict(queued=0, running=0, completed=0, failed=0, cancelled=0,
                   interrupted=0, downloaded=0, published=0, publishable=0, downloadable=0,
                   updatable=0, checkable=0, checking=0)
    for item_id, item in (retained | selected).items():
        chosen = item_id in selected
        sid = child_id(provider, item_id)
        job = jobs.get(sid)
        if job and job["state"] in ("queued", "running", "completed", "failed", "cancelled", "interrupted"):
            summary[job["state"]] += 1
        if job and job["state"] == "running" and job["operation"] in {"catalog-pdf", "catalog-asset"}:
            summary["active_transfer"] = dict(id=item_id, title=item["title"], **job.get("transfer", dict(
                phase="connecting", received=0, total=None)))
        if job and job["operation"] == "catalog-check" and job["state"] in acquisition_queue.PENDING:
            summary["checking"] += 1
        if _ready(pin(installed.get(sid))):
            summary["downloaded"] += 1
            if chosen and not (job and job["state"] in acquisition_queue.PENDING):
                upstream = current.get(item_id)
                if upstream and supported(provider, upstream) and upstream["rights_confirmed"]:
                    summary["checkable"] += 1
                if update_candidate(provider, item, upstream, installed.get(sid)):
                    summary["updatable"] += 1
            if enabled.get(sid) and item["rights_confirmed"]:
                summary["published"] += 1
            elif chosen and not enabled.get(sid) and item["rights_confirmed"] and not (
                    job and job["state"] in acquisition_queue.PENDING):
                summary["publishable"] += 1
        elif (chosen and not enabled.get(sid) and current.get(item_id) == item and supported(provider, item)
              and item["rights_confirmed"] and not (job and job["state"] in acquisition_queue.PENDING)):
            summary["downloadable"] += 1
    result["download_summary"] = summary
    for item in result["items"]:
        sid = child_id(provider, item["id"])
        record = installed.get(sid)
        artifact = pin(record)
        ready = _ready(artifact)
        upstream = current.get(item["id"])
        chosen = selected.get(item["id"])
        reviewed = chosen or retained.get(item["id"])
        if ready and reviewed:
            # Installed files display their reviewed identity, not unrelated
            # changes in discovery metadata.
            item.update(reviewed)
            item["metadata_changed"] = bool(upstream and upstream != reviewed)
        evidence = catalog_content_check.load(record, upstream) if ready and upstream else None
        item.update(installed=ready, installed_bytes=artifact["bytes"] if ready else None,
                    retained=record is not None,
                    content_checked_at=evidence["checked_at"] if evidence else None,
                    content_changed=bool(evidence and evidence["digest"] != artifact["sha256"]),
                    update_available=bool(ready and chosen and update_candidate(provider, chosen, upstream, record)
                        and not (jobs.get(sid) and jobs[sid]["state"] in acquisition_queue.PENDING)),
                    metadata_reviewable=bool(item["metadata_changed"] and record is None
                        and not enabled.get(sid) and not (jobs.get(sid) and jobs[sid]["state"] in acquisition_queue.PENDING)),
                    published=bool(ready and reviewed and enabled.get(sid) and reviewed["rights_confirmed"]),
                    can_publish=bool(ready and reviewed and reviewed["rights_confirmed"]
                        and not enabled.get(sid) and not (jobs.get(sid) and jobs[sid]["state"] in acquisition_queue.PENDING)),
                    job=jobs.get(sid), downloadable=bool(item["selected"] and not ready
                       and not item["metadata_changed"] and not item["upstream_missing"]
                       and supported(provider, item) and item["rights_confirmed"]),
                    supported=supported(provider, item),
                    read_path=reader_path(sid, record["configuration"]["format"] if record else item["format"]))
    return result


ROUTE_PREFIX = "/api/library/catalog/"
ROUTE = re.compile(ROUTE_PREFIX + r"([a-z0-9-]{1,63})$")


def safe_entries(parent):
    try:
        return public_entries(parent)
    except (OSError, ValueError):
        return []


def search_items(route, query):
    from . import document_search
    from .search import Result, Page, MAX_RESULTS
    terms = query.casefold().split()
    skip, matches, partial = route.get("offset", 0), [], False
    def add(result):
        nonlocal skip
        if skip:
            skip -= 1
        else:
            matches.append(result)
    for entry in route["entries"]:
        if time.monotonic() >= route["deadline"]:
            return Page(matches, partial=True)
        item = entry["item"]
        metadata = " · ".join([item["title"], item["description"], *item["places"],
                               *item["keywords"], item["edition"]])
        if all(term in metadata.casefold() for term in terms):
            add(Result(item["title"], entry["path"] + ("#page=1" if item["format"] == "pdf" else ""), metadata[:600]))
        if len(matches) > MAX_RESULTS:
            return Page(matches[:MAX_RESULTS], has_more=True, partial=partial)
        if entry["record"]["configuration"]["format"] != "pdf":
            continue
        # Background maintenance builds PDF indexes independently of queries.
        offset = 0
        while time.monotonic() < route["deadline"]:
            try:
                answer = document_search.search_document(dict(
                    name=item["title"], description="", path=entry["path"],
                    kind="pdf", artifact=entry["artifact"], offset=offset), query)
            except (document_search.IndexPending, document_search.NoText, OSError, ValueError):
                partial = True
                break
            partial = partial or answer.partial
            for result in answer.results:
                if not result.title.endswith(" · Document details"):
                    add(result)
                if len(matches) > MAX_RESULTS:
                    return Page(matches[:MAX_RESULTS], has_more=True, partial=partial)
            if not answer.has_more:
                break
            offset += MAX_RESULTS
        else:
            return Page(matches, partial=True)
    return Page(matches, partial=partial)


def guard_parent_change(config, operation, fields):
    provider = provider_for(config)
    if not provider:
        return
    if operation == "remove" or (operation == "edit" and isinstance(fields, dict) and any(
            key in fields and fields[key] != config.get(key, "") for key in ("format", "catalog_provider"))):
        _, selected, _, retained = item_catalog.selection_state(provider)
        active = pending()
        if selected or records(provider) or any(child_id(provider, item_id) in active for item_id in retained):
            raise ValueError("Remove selections and downloaded files before changing catalog provider")


def delete(provider, revision, item_id, confirmation=None):
    review(provider, revision)
    sid = child_id(provider, item_id)
    store = record_store(provider)
    snapshot = store.get()
    record = next((r for r in snapshot["sources"] if r["source_id"] == sid), None)
    if not record or sid in pending():
        raise ValueError("No downloaded item available for deletion")
    kind = record["configuration"]["format"]
    with pdf_source.downloaded_documents(sid, kind, max_bytes=limit_for(kind)) as (directory, files):
        listed = [dict(filename=name, bytes=size) for name, _, size in files]
        identities = []
        for _, stream, _ in files:
            info = os.fstat(stream.fileno())
            identities.append((info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns))
        enabled = bool(publication.load().get(sid))
        token = hashlib.sha256(json.dumps([sid, listed, identities, enabled], sort_keys=True).encode()).hexdigest()
        if confirmation is None:
            return dict(files=listed, confirmation=token, published=enabled)
        if confirmation != token:
            raise ValueError("File or publication state changed; review deletion again")
        publication.save(sid, False)
        for name, stream, _ in files:
            pdf_source.unlink_managed_file(directory, stream, name)
        os.fsync(directory)
    store.mutate("remove", sid, {}, snapshot["revision"])
    return dict(deleted=len(listed))
