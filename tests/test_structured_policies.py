"""Synthetic structured updates through the real catalog, queue and archive worker."""
from contextlib import contextmanager
import json
import gzip
from hashlib import sha256
from io import BytesIO
import threading

import pytest

from theaxiom import (acquisition_queue as queue, admin_api, publication, structured_source,
                      structured_update_discovery as discovery, zim_jobs as jobs, zim_source)
from test_source_profiles_http import app as app, mutate, source
from test_structured_equivalent_replacement import config
from test_zim_source import disk as disk

SID = "fixture-structured"


@pytest.mark.parametrize("outcome", ["changed", "equivalent", "bad", "cancel", "storage",
                                     "stale", "policy", "individual", "batch", "content", "recovery",
                                     "once", "once-bad", "once-cancel"])
def test_dataset_policy(app, disk, monkeypatch, outcome):
    request, _ = app
    raw = b"id\tname\n1\tApple\n2\tBread\n"
    old = gzip.compress(raw, mtime=1)
    new = gzip.compress(raw if outcome == "equivalent" else raw.replace(b"Apple", b"Pear"), mtime=2)
    once = outcome.startswith("once")
    manual = once or outcome in {"individual", "batch"}
    if once:
        outcome = outcome.removeprefix("once-")
    content = outcome == "content"
    fields = dict(config('"old"', len(old)), title=SID, license="Fixture", update_policy="notify",
                  update_method="content" if content else "head")
    catalog = mutate(request, request("/api/sources"), "add", fields, sid=SID)
    initial = source(catalog, SID)["configuration"]
    mutate(request, catalog, "edit", {"update_policy": "automatic"}, sid=SID, status=400)
    artifact = zim_source.install_stream(SID, initial, BytesIO(old))
    live = dict(source_id=SID, state="completed", active=False, verified=True,
                configuration=jobs.identity(initial), artifact=artifact)
    jobs.save(live)
    publication.save(SID, True)
    catalog = request("/api/sources")
    assert source(catalog, SID)["automatic_update"]["snapshot_methods"] == ["head", "content"]
    if not manual:
        catalog = mutate(request, catalog, "edit", {"update_policy": "automatic"}, sid=SID)
    record = source(catalog, SID)
    evidence = discovery.check_installed_structured(record, content_digest=lambda _: (sha256(new).hexdigest(), len(new)),
        probe=lambda url, **kw: dict(source_url=url, status=200, reachable=True, etag='"new"', content_length=str(len(new))))
    digest = admin_api._automatic_digest(evidence)
    assert digest
    available = 99999
    monkeypatch.setattr(admin_api, "_batch_available", lambda *_: available)
    admin_api._poll_automatic_updates()
    if manual:
        assert not queue.status()
        if outcome == "individual":
            request("/api/action", dict(action="zim-replacement-update", source_id=SID,
                revision=catalog["revision"], candidate_sha256=digest), status=202)
        else:
            request("/api/update-batch", dict(operation="download-update", revision=catalog["revision"],
                selection={SID: digest}, **({"publish_once": [SID]} if once else {})), status=202)
    job, = queue.status()
    transfers = []

    def searchable(term):
        snapshot = structured_source.current(admin_api.SOURCE_CATALOG, SID)
        with structured_source.open_dataset(snapshot) as dataset:
            assert dataset.page(term, 0, 10)[0]

    class Stream(BytesIO):
        total_size = len(new)
        etag = '"new"'
        last_modified = None

    @contextmanager
    def download(*args, **kwargs):
        transfers.append(kwargs.get("required_etag"))
        assert jobs.read(SID) == live
        searchable("Apple")
        yield Stream(b"x" * len(new) if outcome == "bad" else new)

    monkeypatch.setattr(zim_source.pdf_transport, "open_pdf", download)
    if outcome == "cancel":
        queue.cancel(job["id"])
    elif outcome == "storage":
        available = 0
    elif outcome == "stale":
        monkeypatch.setattr(discovery.update_check_store, "load", lambda *a: dict(evidence, stale=True))
    elif outcome == "policy":
        admin_api.SOURCE_CATALOG.mutate("edit", SID, {"update_policy": "notify"}, catalog["revision"])
    elif outcome == "recovery":
        # Simulate shutdown after the pinned download and before verification.
        with queue.database() as db:
            payload = json.loads(db.execute("SELECT configuration FROM jobs WHERE id=?", (job["id"],)).fetchone()[0])
            target, _ = admin_api._prepare_queued_update(SID, record, catalog["revision"], payload, automatic_job=job["id"])
            candidate = jobs.read_candidate(SID)
            assert candidate["configuration"] == jobs.identity(target)
            stage = disk / "staging/zim" / zim_source.partial_name(SID + "-candidate")
            stage.write_bytes(new)
            stage.chmod(0o600)
            candidate.update(state="downloading", etag='"new"', downloaded_bytes=len(new), expected_bytes=len(new))
            jobs._save_candidate(candidate)
            db.execute("UPDATE jobs SET state='running' WHERE id=?", (job["id"],))
    stop = threading.Event()
    queue.run_next(admin_api._execute_batch_job, stop)
    result, = queue.status()
    expected = {"bad":"failed", "cancel":"cancelled", "policy":"interrupted",
                "stale":"failed", "storage":"queued"}.get(outcome, "completed")
    assert result["state"] == expected, result
    if expected != "completed":
        assert jobs.read(SID) == live and bool(transfers) == (outcome == "bad")
        searchable("Apple")
        return
    assert transfers == ([] if outcome == "recovery" else [None if content else '"new"'])
    if outcome == "equivalent":
        assert jobs.read(SID) == live
        candidate = jobs.read_candidate(SID)
        assert candidate["equivalence_finalized"] and jobs.equivalent_evidence(SID, live)
        assert source(request("/api/sources"), SID)["configuration"]["map_etag"] == '"old"'
        admin_api._poll_automatic_updates()
        assert len(queue.status()) == 1
        return
    if once:
        assert source(request("/api/sources"), SID)["configuration"]["update_policy"] == "notify"
    if manual and not once:
        searchable("Apple")
        request("/api/update-batch", dict(operation="publish-update", revision=request("/api/sources")["revision"],
            selection={SID: sha256(new).hexdigest()}), status=202)
        pending_catalog = request("/api/sources")
        pending = source(pending_catalog, SID)
        assert pending["pending_publication"] == "queued" and pending["mutation_blocked"]
        duplicate = request("/api/action", dict(action="zim-replacement-activate", source_id=SID,
            revision=pending_catalog["revision"], confirm_restart=True), status=409)
        assert "already queued or running" in duplicate["error"]
        queue.set_concurrency_limit(1)
        with queue.direct_acquisition("unrelated-large-download", 10, available,
                                      admin_api.storage_settings.load_settings()), jobs.worker_lock(source_id="unrelated-large-download"):
            assert queue.run_next(admin_api._execute_batch_job, stop)
            searchable("Pear")
            assert queue.direct_pending("unrelated-large-download")
        assert source(request("/api/sources"), SID)["pending_publication"] is None
    searchable("Pear")
    assert jobs.read(SID)["artifact"]["sha256"] == sha256(new).hexdigest()
    assert request("/api/source-activity?action=updated")["events"][0]["trigger"] == ("batch" if manual else "automatic")
    jobs.rollback_candidate(SID, jobs.read(SID)["configuration"])
    searchable("Apple")
    assert jobs.read(SID) == live and publication.load()[SID]
    admin_api._poll_automatic_updates()
    assert len(queue.status()) == (2 if manual and not once else 1)


def test_scheduled_json_checks_inside_window_without_global_sweep(app, disk, monkeypatch):
    from datetime import datetime, timezone
    from theaxiom import kiwix_update_scheduler as scheduler, update_schedule
    request, _ = app
    old = b'[{"name":"Apple"}]'
    new = b'[{"name":"Bread"}]'
    fields = dict(title="Fruit", format="json", source_url="https://example.org/data.json",
                  update_policy="notify", update_method="content", data_columns="name", data_title_field="name")
    catalog = mutate(request, request("/api/sources"), "add", fields, sid=SID)
    config = source(catalog, SID)["configuration"]
    artifact = zim_source.install_stream(SID, config, BytesIO(old))
    live = dict(source_id=SID, state="completed", active=False, verified=True,
                configuration=jobs.identity(config), artifact=artifact)
    jobs.save(live)
    mutate(request, catalog, "edit", {"update_policy":"automatic", "update_method":"head"}, sid=SID, status=400)
    mutate(request, catalog, "edit", {"update_policy":"automatic", "data_columns":"name,extra"}, sid=SID, status=400)
    mutate(request, catalog, "edit", {"update_policy":"scheduled", "update_window_start":"23:00",
                                    "update_window_end":"02:00"}, sid=SID)
    checks = []
    now = datetime(2026, 12, 12, 2, 0, tzinfo=timezone.utc)

    class Clock:
        @staticmethod
        def now(tz):
            return now.astimezone(tz)

    from types import SimpleNamespace
    monkeypatch.setattr(discovery.update_check_store, "time", SimpleNamespace(time=lambda: now.timestamp()))
    monkeypatch.setattr(scheduler, "datetime", Clock)
    monkeypatch.setattr(admin_api, "datetime", Clock)
    monkeypatch.setattr(update_schedule, "timezone", lambda: timezone.utc)
    monkeypatch.setattr(scheduler, "_check_with_deadline", scheduler._check_source)

    def compare(url, *, capture=None):
        checks.append(url)
        return sha256(new).hexdigest(), len(new)

    monkeypatch.setattr(discovery, "_content_digest", compare)
    path = admin_api.SOURCE_CATALOG.path
    scheduler.poll_unattended(path)
    assert not checks
    now = now.replace(hour=0)
    update_schedule.set_automatic_pause(True)
    scheduler.poll_unattended(path)
    assert not checks
    update_schedule.set_automatic_pause(False)
    scheduler.poll_unattended(path)
    scheduler.poll_unattended(path)
    assert checks == [config["source_url"]]
    monkeypatch.setattr(admin_api, "_batch_available", lambda *_: 99999)
    admin_api._poll_automatic_updates()
    job, = queue.status()
    assert job["state"] == "queued"

    class Stream(BytesIO):
        total_size = len(new)
        etag = None
        last_modified = None

    monkeypatch.setattr(zim_source.pdf_transport, "open_pdf", lambda *a, **kw: Stream(new))
    queue.run_next(admin_api._execute_batch_job, threading.Event())
    assert queue.status()[0]["state"] == "completed", queue.status()
    assert jobs.read(SID)["artifact"]["sha256"] == sha256(new).hexdigest()
    assert not publication.load().get(SID)
    assert request("/api/source-activity?action=updated")["events"][0]["trigger"] == "scheduled"
