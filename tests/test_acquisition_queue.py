import threading

import pytest

from theaxiom import acquisition_queue, storage_settings


@pytest.fixture(autouse=True)
def queue_path(tmp_path, monkeypatch):
    monkeypatch.setattr(storage_settings, "SETTINGS_PATH", tmp_path / "storage.json")


def job(source_id, size):
    return dict(source_id=source_id, title=source_id, operation="pdf",
                configuration={"format": "pdf"}, bytes=size)


def test_reservations_are_atomic_and_released_on_cancel():
    settings = {"storage_root": "/test"}
    first, = acquisition_queue.enqueue([job("first", 80)], 100, settings)
    with pytest.raises(ValueError, match="Insufficient space"):
        acquisition_queue.enqueue([job("second", 10), job("third", 20)], 100, settings)
    with pytest.raises(ValueError, match="already has"):
        acquisition_queue.enqueue([job("first", 10)], 100, settings)
    assert [row["source_id"] for row in acquisition_queue.status()] == ["first"]
    acquisition_queue.cancel(first)
    acquisition_queue.enqueue([job("second", 100)], 100, settings)
    assert [row["state"] for row in acquisition_queue.status()] == ["queued", "cancelled"]


def test_restart_recovers_running_job_before_next_queued_job():
    first, second = acquisition_queue.enqueue([job("first", 30), job("second", 40)], 100, {})
    seen = []
    shutdown = threading.Event()

    def interrupted(row, stopping, shutdown):
        assert row["id"] == first and row["state"] == "queued"
        return "running", ""

    assert not acquisition_queue.run_next(interrupted, shutdown)
    with pytest.raises(ValueError, match="Insufficient"):
        acquisition_queue.enqueue([job("third", 40)], 100, {})

    def finish(row, stopping, shutdown):
        seen.append((row["id"], row["state"]))
        return "completed", ""

    assert acquisition_queue.run_next(finish, shutdown)
    assert acquisition_queue.run_next(finish, shutdown)
    assert not acquisition_queue.run_next(finish, shutdown)
    assert seen == [(first, "running"), (second, "queued")]


def test_running_job_can_see_a_durable_cancel_request():
    job_id, = acquisition_queue.enqueue([job("book", 100)], 100, {})

    def run(row, stopping, shutdown):
        assert not stopping()
        acquisition_queue.cancel(job_id)
        assert stopping()
        raise acquisition_queue.Cancelled()

    assert acquisition_queue.run_next(run, threading.Event())
    assert acquisition_queue.status()[0]["state"] == "cancelled"


def test_automatic_attempt_defers_without_blocking_manual_work(monkeypatch):
    now = 1000
    monkeypatch.setattr(acquisition_queue.time, "time", lambda: now)
    automatic = dict(job("archive", 20), operation="automatic-update", configuration={"digest": "a" * 64})
    auto_id, manual_id = acquisition_queue.enqueue([automatic, job("book", 20)], 50, {})
    shutdown = threading.Event()
    assert not acquisition_queue.run_next(lambda *_: ("deferred", "Window closed"), shutdown)

    def finish_manual(row, *_):
        assert row["id"] == manual_id
        return "completed", ""

    assert acquisition_queue.run_next(finish_manual, shutdown)
    assert not acquisition_queue.run_next(finish_manual, shutdown)
    now += 61

    def fail_automatic(row, *_):
        assert row["id"] == auto_id
        return "failed", "Digest mismatch"

    assert acquisition_queue.run_next(fail_automatic, shutdown)
    with pytest.raises(ValueError, match="already has an automatic attempt"):
        acquisition_queue.enqueue([automatic], 50, {})
    assert acquisition_queue.automatic_attempts()[0]["state"] == "failed"
    acquisition_queue.enqueue([automatic | {"configuration": {"digest": "b" * 64}}], 50, {})


def test_rollback_retry_consumes_only_the_matching_completed_attempt():
    queue = acquisition_queue
    digest = "a" * 64
    automatic = [dict(job(sid, 20), operation="automatic-update", configuration={"digest": digest})
                 for sid in ("success", "failure", "cancelled", "other")]
    success, failure, cancelled, other = queue.enqueue(automatic, 100, {})
    queue.cancel(cancelled)
    for outcome in ("completed", "failed", "completed"):
        assert queue.run_next(lambda *_: (outcome, ""), threading.Event())
    def retry(sid, jid, digest=digest):
        return dict(job(sid, 0), operation="automatic-update",
                    configuration={"digest": digest, "rollback_retry": [jid, "rollback"]})

    before = {row["source_id"]: row for row in queue.automatic_attempts()}
    for wrong in (retry("failure", failure), retry("cancelled", cancelled), retry("other", success),
                  retry("success", other), retry("success", success, "b" * 64)):
        with pytest.raises(ValueError, match="already has an automatic attempt"):
            queue.enqueue([wrong], None, {})
    assert {row["source_id"]: row for row in queue.automatic_attempts()} == before
    retry_id, = queue.enqueue([retry("success", success)], None, {})
    assert queue.run_next(lambda *_: ("completed", ""), threading.Event())
    with pytest.raises(ValueError, match="already has an automatic retry"):
        queue.enqueue([retry("success", retry_id)], None, {})
    after = {row["source_id"]: row for row in queue.automatic_attempts()}
    assert after.pop("success")["job_id"] == retry_id
    before.pop("success")
    assert before == after


def test_redownload_reserves_space_and_replaces_exact_legacy_completed_row():
    queue = acquisition_queue
    digest = "a" * 64
    initial = dict(job("archive", 20), operation="automatic-update", configuration={"digest": digest})
    previous, = queue.enqueue([initial], 20, {})
    assert queue.run_next(lambda *_: ("completed", ""), threading.Event())
    # Batch history can be pruned independently of the durable digest ledger.
    with queue.database() as db:
        db.execute("DELETE FROM jobs WHERE id = ?", (previous,))
    payload = {"digest": digest, "redownload_after": previous}
    retry = initial | {"configuration": payload}
    before = queue.automatic_attempts()
    for wrong in (retry | {"source_id": "other"},
                  retry | {"configuration": payload | {"redownload_after": "not-current"}},
                  retry | {"configuration": payload | {"digest": "b" * 64}}):
        with pytest.raises(ValueError, match="already has an automatic attempt"):
            queue.enqueue([wrong], 20, {})
    with pytest.raises(ValueError, match="Insufficient space"):
        queue.enqueue([retry], 19, {})
    assert queue.automatic_attempts() == before and queue.status() == []
    current, = queue.enqueue([retry], 20, {})
    assert not queue.run_next(lambda *_: ("running", ""), threading.Event())
    with pytest.raises(ValueError, match="pending batch download"):
        queue.enqueue([retry], 50, {})
    assert queue.run_next(lambda row, *_: ("completed", row["id"]), threading.Event())
    assert queue.automatic_attempts() == [dict(source_id="archive", digest=digest, state="completed", job_id=current)]
    with pytest.raises(ValueError, match="already has an automatic attempt"):
        queue.enqueue([retry], 20, {})


def test_reviewed_job_identity_and_obsolete_failure():
    from theaxiom import admin_api
    old, new = "a" * 64, "b" * 64
    entry = dict(job("dataset", 10), operation="download-update",
                 configuration={"base": {"sha256": old}, "fields": {"sha256": new}})
    acquisition_queue.enqueue([entry], 100, {})
    acquisition_queue.run_next(lambda *_: ("failed", "Mismatch"), threading.Event())
    row = acquisition_queue.status()[0]
    assert row["base_sha256"] == old
    assert acquisition_queue.latest_update_jobs()[0]["base_sha256"] == old
    replacement = {"state": "activated", "sha256": new}
    assert admin_api._superseded_structured_job(row, replacement, {"sha256": new})
    assert not admin_api._superseded_structured_job(row | {"base_sha256": new}, replacement, {"sha256": new})
    assert not admin_api._superseded_structured_job(row | {"state": "running"}, replacement, {"sha256": new})
    assert not admin_api._superseded_structured_job(row, replacement, {"sha256": old})
    assert not admin_api._superseded_structured_job(row | {"base_sha256": None}, replacement, {"sha256": new})


def test_global_limit_and_independent_cancellation():
    first, second, third = acquisition_queue.enqueue(
        [job("first", 10), job("second", 10), job("third", 10)], 100, {})
    entered = threading.Barrier(3)
    release = threading.Event()
    shutdown = threading.Event()
    seen = []
    errors = []

    def execute(row, stopping, _shutdown):
        seen.append(row["id"])
        entered.wait(timeout=10)
        assert release.wait(timeout=10)
        return ("cancelled" if stopping() else "completed"), ""

    def worker():
        try:
            acquisition_queue.run_next(execute, shutdown)
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    try:
        entered.wait(timeout=10)
        assert set(seen) == {first, second}
        assert not acquisition_queue.run_next(lambda *_: pytest.fail("duplicate or excess execution"), shutdown)
        acquisition_queue.cancel(third)
        acquisition_queue.cancel(first)
    finally:
        release.set()
        for thread in threads:
            thread.join(timeout=10)
    assert not errors
    assert not any(thread.is_alive() for thread in threads)
    assert {row["id"]: row["state"] for row in acquisition_queue.status()} == {
        first: "cancelled", second: "completed", third: "cancelled"}


def test_deferred_manual_job_does_not_block_next_source(monkeypatch):
    now = 1000
    monkeypatch.setattr(acquisition_queue.time, "time", lambda: now)
    first, second = acquisition_queue.enqueue([job("first", 10), job("second", 10)], 100, {})
    shutdown = threading.Event()
    assert not acquisition_queue.run_next(lambda *_: ("queued", "Source busy"), shutdown)
    def finish(row, *_):
        assert row["id"] == second
        return "completed", ""
    assert acquisition_queue.run_next(finish, shutdown)
    assert not acquisition_queue.run_next(finish, shutdown)
    now += 3
    assert acquisition_queue.run_next(lambda row, *_: ("completed", "") if row["id"] == first else pytest.fail("wrong job"), shutdown)


def test_limit_persisted_and_duplicate_batch_rejected():
    assert acquisition_queue.concurrency_limit() == 2
    assert acquisition_queue.set_concurrency_limit(1) == 1
    assert acquisition_queue.concurrency_limit() == 1
    for invalid in (True, 0, 5, "2"):
        with pytest.raises(ValueError):
            acquisition_queue.set_concurrency_limit(invalid)
    with pytest.raises(ValueError, match="already has"):
        acquisition_queue.enqueue([job("same", 1), job("same", 1)], 100, {})


def test_direct_and_queue_share_capacity_and_reservations():
    shutdown = threading.Event()
    with acquisition_queue.direct_acquisition("direct", 30, 100, {}):
        with pytest.raises(ValueError, match="already has"):
            acquisition_queue.enqueue([job("direct", 1)], 100, {})
        with pytest.raises(ValueError, match="Insufficient"):
            acquisition_queue.enqueue([job("too-large", 71)], 100, {})
        first, second = acquisition_queue.enqueue(
            [job("first", 30), job("second", 30)], 100, {})
        def execute(row, *_):
            assert row["id"] == first
            # The adapter inherits the queue reservation.
            with acquisition_queue.direct_acquisition("first", 30, 100, {}):
                assert not acquisition_queue.run_next(lambda *_: pytest.fail("excess claim"), shutdown)
                with pytest.raises(BlockingIOError):
                    with acquisition_queue.direct_acquisition("third", 1, 100, {}):
                        pytest.fail("excess direct acquisition")
            return "completed", ""
        assert acquisition_queue.run_next(execute, shutdown)
    assert not acquisition_queue.direct_pending()
    assert acquisition_queue.run_next(lambda row, *_: ("completed", "") if row["id"] == second else pytest.fail("wrong job"), shutdown)


def test_abandoned_direct_reservation_is_reclaimed():
    with acquisition_queue.database() as db:
        db.execute("INSERT INTO direct_reservations VALUES (?, ?, ?, ?, ?)",
                   ("a"*32, "orphan", 100, "{}", 0))
    assert not acquisition_queue.direct_pending()
    acquisition_queue.enqueue([job("orphan", 100)], 100, {})


def test_cross_process_actual_overlapping_transfers():
    import os
    import queue
    import subprocess
    import sys
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    arrived = queue.Queue()
    release = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"a")
            self.wfile.flush()
            arrived.put(self.path)
            if release.wait(timeout=15):
                self.wfile.write(b"b")

        def log_message(self, *_):
            pass

    first, second, third, publish = acquisition_queue.enqueue(
        [job("first", 2), job("second", 2), job("third", 2),
         dict(job("publish", 0), operation="publish-update")], 20, {})
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        script = """
import sys, threading, urllib.request
from theaxiom import acquisition_queue
def execute(row, stopping, shutdown):
    if row["operation"] == "publish-update":
        return "completed", ""
    with urllib.request.urlopen(sys.argv[1] + '/' + row['source_id'], timeout=15) as response:
        assert response.read() == b'ab'
    return 'completed', ''
print(acquisition_queue.run_next(execute, threading.Event()))
"""
        env = dict(os.environ, THEAXIOM_STORAGE_SETTINGS=str(storage_settings.SETTINGS_PATH))
        command = [sys.executable, "-c", script, f"http://127.0.0.1:{server.server_port}"]
        processes = []
        try:
            processes = [subprocess.Popen(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                         for _ in range(2)]
            assert {arrived.get(timeout=10), arrived.get(timeout=10)} == {"/first", "/second"}
            published = subprocess.run(command, env=env, capture_output=True, timeout=10, check=True)
            assert published.stdout.strip() == b"True"
            assert next(row for row in acquisition_queue.status() if row["id"] == publish)["state"] == "completed"
            limited = subprocess.run(command, env=env, capture_output=True, timeout=10, check=True)
            assert limited.stdout.strip() == b"False"
            acquisition_queue.cancel(third)
        finally:
            release.set()
            for process in processes:
                try:
                    stdout, stderr = process.communicate(timeout=20)
                    assert process.returncode == 0, stderr
                    assert stdout.strip() == b"True"
                finally:
                    if process.poll() is None:
                        process.kill()
                        process.wait()
            server.shutdown()
            thread.join(timeout=5)
    assert {row["id"]: row["state"] for row in acquisition_queue.status()} == {
        first: "completed", second: "completed", third: "cancelled", publish: "completed"}


@pytest.mark.parametrize("operation", ["delete-files", "remove-source"])
def test_exclusive_mutation_waits_for_live_download(operation):
    download, mutation_id = acquisition_queue.enqueue([
        job("first", 10), dict(job("second", 0), operation=operation)], 100, {})
    shutdown = threading.Event()
    def execute(row, *_):
        assert row["id"] == download
        assert not acquisition_queue.run_next(lambda *_: pytest.fail("conflicting mutation"), shutdown)
        return "completed", ""
    assert acquisition_queue.run_next(execute, shutdown)
    def mutation(row, *_):
        assert row["id"] == mutation_id
        acquisition_queue.enqueue([job("third", 10)], 100, {})
        assert not acquisition_queue.run_next(lambda *_: pytest.fail("download during mutation"), shutdown)
        with pytest.raises(BlockingIOError):
            with acquisition_queue.direct_acquisition("direct", 1, 100, {}):
                pytest.fail("direct transfer during destructive mutation")
        return "completed", ""
    assert acquisition_queue.run_next(mutation, shutdown)


@pytest.mark.parametrize("limit", [1, 2, 4])
def test_verified_publication_has_one_lane_independent_of_full_download_capacity(limit):
    from contextlib import ExitStack
    acquisition_queue.set_concurrency_limit(limit)
    shutdown = threading.Event()
    with ExitStack() as stack:
        for i in range(limit):
            stack.enter_context(acquisition_queue.direct_acquisition(f"direct-{i}", 10, 100, {}))
        blocked, first, second, destructive = acquisition_queue.enqueue([
            job("remaining", 10), dict(job("publish-first", 0), operation="publish-update"),
            dict(job("publish-second", 0), operation="publish-update"),
            dict(job("delete", 0), operation="delete-files")], 100, {})
        assert acquisition_queue.publication_pending("publish-first")
        with pytest.raises(ValueError, match="already has"):
            acquisition_queue.enqueue([job("publish-first", 1)], 100, {})
        def publish(row, *_):
            assert row["id"] == first
            assert not acquisition_queue.run_next(lambda *_: pytest.fail("excess claim"), shutdown)
            waiting = next(job for job in acquisition_queue.status() if job["id"] == second)
            assert waiting["detail"] == "Waiting for another publication"
            with pytest.raises(ValueError, match="Publication has started"):
                acquisition_queue.cancel(first)
            return "completed", ""
        assert acquisition_queue.run_next(publish, shutdown)
        assert not acquisition_queue.publication_pending("publish-first")
        assert acquisition_queue.run_next(lambda row, *_: ("completed", "") if row["id"] == second else pytest.fail("wrong job"), shutdown)
        assert not acquisition_queue.run_next(lambda *_: pytest.fail("excess claim"), shutdown)
    assert {row["id"]: row["state"] for row in acquisition_queue.status()} == {
        blocked: "queued", first: "completed", second: "completed", destructive: "queued"}


def test_publication_does_not_consume_download_slots_or_block_known_direct_downloads():
    acquisition_queue.set_concurrency_limit(1)
    shutdown = threading.Event()
    publish, = acquisition_queue.enqueue([dict(job("publish", 0), operation="publish-update")], None, {})
    def execute_publication(row, *_):
        assert row["id"] == publish
        with acquisition_queue.direct_acquisition("independent", 10, 100, {}):
            assert acquisition_queue.direct_pending("independent")
            with pytest.raises(BlockingIOError):
                with acquisition_queue.direct_acquisition("excess", 1, 100, {}):
                    pytest.fail("excess direct transfer")
        download, = acquisition_queue.enqueue([job("download", 10)], 100, {})
        assert acquisition_queue.run_next(lambda row, *_: ("completed", "") if row["id"] == download else pytest.fail("wrong job"), shutdown)
        return "completed", ""
    assert acquisition_queue.run_next(execute_publication, shutdown)


def test_publication_waits_for_unknown_size_exclusive_storage_reservation():
    shutdown = threading.Event()
    with acquisition_queue.direct_acquisition("unknown", None, 100, {}):
        publish, = acquisition_queue.enqueue([dict(job("publish", 0), operation="publish-update")], None, {})
        assert not acquisition_queue.run_next(lambda *_: pytest.fail("exclusive storage violation"), shutdown)
        assert acquisition_queue.status()[0]["detail"] == "Waiting for exclusive storage operation"
        acquisition_queue.cancel(publish)
    assert acquisition_queue.status()[0]["state"] == "cancelled"


def test_update_history_records_terminal_time_and_reviewed_editions(monkeypatch):
    now = 1000
    monkeypatch.setattr(acquisition_queue.time, "time", lambda: now)
    first, second = acquisition_queue.enqueue([
        dict(job("first", 10), operation="download-update", history_editions=("2026-10", "2026-11")),
        dict(job("second", 10), operation="publish-update", history_editions=("2026-09", "2026-10")),
    ], 100, {})
    assert all(row["finished_at"] is None for row in acquisition_queue.status())
    now = 1100
    acquisition_queue.cancel(second)
    now = 1200
    assert acquisition_queue.run_next(lambda *_: ("completed", "Replacement ready"), threading.Event())
    rows = {row["id"]: row for row in acquisition_queue.status()}
    assert (rows[first]["finished_at"], rows[first]["old_edition"], rows[first]["new_edition"]) == (1200, "2026-10", "2026-11")
    assert (rows[second]["finished_at"], rows[second]["state"], rows[second]["new_edition"]) == (1100, "cancelled", "2026-10")
    acquisition_queue.enqueue([dict(job("first", 10), operation="download-update",
                                    history_editions=("2026-11", "2026-12"))], 100, {})
    assert next(row for row in acquisition_queue.status() if row["id"] == first)["new_edition"] == "2026-11"
    with acquisition_queue.database() as db:
        db.execute("DELETE FROM job_history WHERE job_id=?", (first,))
    legacy = next(row for row in acquisition_queue.status() if row["id"] == first)
    assert legacy["finished_at"] is None and legacy["new_edition"] is None


def test_history_uses_persisted_activity_and_hides_opaque_versions():
    from theaxiom import source_activity
    source_activity.record("archive", "updated", name="Historical name", old_edition="2026-10", new_edition="2026-11",
                           timestamp="2026-12-01T12:00:00+00:00")
    source_activity.record("archive", "rolled_back", old_edition="2026-11", new_edition="2026-10",
                           timestamp="2026-12-02T12:00:00+00:00")
    source_activity.record("archive", "staged", new_edition="a"*64,
                           timestamp="2026-12-03T12:00:00+00:00")
    rows = source_activity.update_history()
    assert [row["action"] for row in rows] == ["staged", "rolled_back", "updated"]
    assert rows[0]["new_edition"] is None
    assert rows[1]["new_edition"] == "2026-10"
    assert rows[2]["name"] == "Historical name" and rows[2]["new_edition"] == "2026-11"


def test_index_build_releases_transfer_capacity_but_keeps_reservation(monkeypatch):
    from theaxiom import zim_jobs
    queue = acquisition_queue
    stop = threading.Event()
    settings = {}
    seen = []

    def small(row, *_):
        assert row["source_id"] == "directory"
        seen.append("directory")
        with pytest.raises(BlockingIOError):
            with queue.direct_acquisition("extra", 1, 100, settings):
                pytest.fail("exceeded transfer limit")
        return "completed", ""

    def download(sid, config, *, progress, **kwargs):
        progress(1, 2, {})
        progress(2, 2, {"verifying": True, "checksum_bytes": 0})
        progress(2, 2, {"verifying": True, "index_rows": 100})
        return {"bytes": 2}

    def observe(current, total, metadata):
        if not metadata:
            assert not queue.run_next(small, stop)
            assert any("Download capacity" in r["detail"] for r in queue.status())
        elif "index_rows" in metadata:
            with pytest.raises(ValueError, match="Insufficient space"):
                queue.enqueue([job("too-large", 90)], 100, settings)
            with pytest.raises(ValueError, match="already has"):
                queue.enqueue([job("dataset", 1)], 100, settings)
            assert queue.run_next(small, stop)

    def dataset(row, *_):
        assert row["source_id"] == "dataset"
        zim_jobs._archive_transfer("dataset", {"format": "csv"}, signal=stop, progress=observe)
        return "completed", ""

    monkeypatch.setattr(zim_jobs.zim_source, "download_resumable", download)
    with queue.direct_acquisition("map", 10, 100, settings):
        queue.enqueue([job("dataset", 10), job("directory", 1)], 100, settings)
        assert queue.run_next(dataset, stop)
    assert seen == ["directory"]


def test_processing_limits_cancellation_and_stale_lease_recovery():
    queue = acquisition_queue
    stop = threading.Event()

    class CancelWhileWaiting:
        def is_set(self):
            return False

        def wait(self, timeout):
            return True

    with queue.processing_slot("first", stop), queue.processing_slot("second", stop):
        with pytest.raises(queue.Cancelled):
            with queue.processing_slot("third", CancelWhileWaiting()):
                pytest.fail("processing limit exceeded")
    with queue.processing_slot("third", stop):
        with queue.database() as db:
            db.execute("BEGIN IMMEDIATE")
            assert queue._processing_sources(db) == {"third"}


def test_direct_processing_retains_unknown_size_exclusion():
    queue = acquisition_queue
    queue.set_concurrency_limit(1)
    with queue.direct_acquisition("first", 10, 100, {}), queue.processing_slot("first", threading.Event()):
        with queue.direct_acquisition("second", 10, 100, {}):
            pass
    with queue.direct_acquisition("unknown", None, 100, {}), queue.processing_slot("unknown", threading.Event()):
        with pytest.raises(BlockingIOError):
            with queue.direct_acquisition("second", 10, 100, {}):
                pytest.fail("unknown size must remain exclusive")
