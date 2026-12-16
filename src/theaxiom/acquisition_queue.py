"""Durable reservations and bounded cross-process acquisition scheduling."""
from contextlib import closing, contextmanager, ExitStack
import fcntl
import json
import logging
import os
import sqlite3
import threading
import time
from uuid import uuid4

from . import storage_settings, source_activity, job_logging

LOG = logging.getLogger(__name__)
PENDING = ("queued", "running")
DEFAULT_LIMIT = 2
MAX_LIMIT = 4
PROCESSING_LIMIT = 2
_CURRENT = threading.local()
# Destructive operations remain globally exclusive. Verified publication has
# its own single lane: it changes serving identity but does not download bytes.
EXCLUSIVE_OPERATIONS = frozenset({"delete-files", "remove-source"})
PUBLICATION_OPERATION = "publish-update"


class Cancelled(ValueError):
    pass


@contextmanager
def database():
    path = storage_settings.SETTINGS_PATH.with_name("acquisition-queue.sqlite3")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    os.close(fd)
    with closing(sqlite3.connect(path)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE IF NOT EXISTS jobs (
            id TEXT UNIQUE NOT NULL, source_id TEXT NOT NULL, title TEXT NOT NULL,
            operation TEXT NOT NULL, configuration TEXT NOT NULL, storage TEXT NOT NULL,
            bytes INTEGER NOT NULL, state TEXT NOT NULL, stop INTEGER NOT NULL DEFAULT 0,
            detail TEXT NOT NULL DEFAULT ''
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS automatic_attempts (
            source_id TEXT NOT NULL, digest TEXT NOT NULL, job_id TEXT UNIQUE NOT NULL,
            ready_at REAL NOT NULL DEFAULT 0, state TEXT NOT NULL DEFAULT 'queued',
            PRIMARY KEY (source_id, digest)
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS automatic_rollback_retries (
            rollback_token TEXT PRIMARY KEY
        )""")
        db.execute("CREATE TABLE IF NOT EXISTS activity_outbox (event_id TEXT PRIMARY KEY, payload TEXT NOT NULL)")
        db.execute("""CREATE TABLE IF NOT EXISTS job_history (
            job_id TEXT PRIMARY KEY, finished_at REAL, old_edition TEXT, new_edition TEXT
        )""")
        db.execute("CREATE TABLE IF NOT EXISTS queue_preferences (key TEXT PRIMARY KEY, value INTEGER NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS queue_deferrals (job_id TEXT PRIMARY KEY, ready_at REAL NOT NULL)")
        db.execute("""CREATE TABLE IF NOT EXISTS direct_reservations (
            id TEXT PRIMARY KEY, source_id TEXT UNIQUE NOT NULL, bytes INTEGER NOT NULL,
            storage TEXT NOT NULL, exclusive INTEGER NOT NULL DEFAULT 0)""")
        db.execute("""CREATE TABLE IF NOT EXISTS processing_leases (
            id TEXT PRIMARY KEY, source_id TEXT UNIQUE NOT NULL)""")
        yield db


def _limit(db):
    row = db.execute("SELECT value FROM queue_preferences WHERE key='concurrency'").fetchone()
    if row is None:
        return DEFAULT_LIMIT
    value = row[0]
    if type(value) is not int or not 1 <= value <= MAX_LIMIT:
        raise ValueError("Invalid stored acquisition concurrency limit")
    return value


def concurrency_limit():
    with database() as db:
        return _limit(db)


def set_concurrency_limit(value):
    if type(value) is not int or not 1 <= value <= MAX_LIMIT:
        raise ValueError(f"Download concurrency must be between 1 and {MAX_LIMIT}")
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("INSERT OR REPLACE INTO queue_preferences VALUES ('concurrency', ?)", (value,))
    return value


UPDATE_OPERATIONS = {"automatic-update", "download-update", "publish-update", "replacement"}
# Never copy arbitrary worker/publisher error strings into durable activity.
REASONS = {
    "Waiting for source archive worker or storage maintenance": "Archive worker or storage maintenance busy",
    "Waiting for the archive worker": "Archive worker busy",
    "Waiting for another publication": "Another publication is in progress",
    "Waiting for exclusive storage operation": "Exclusive storage operation in progress",
    "Waiting for the maintenance window or automatic updates to resume": "Maintenance window closed or automatic updates paused",
    "Waiting for current publisher evidence": "Waiting for current publisher evidence",
    "Waiting for free storage": "Waiting for free storage",
}

def _activity(db, job, action, *, detail="", outcome="completed"):
    if job["operation"] not in UPDATE_OPERATIONS:
        return
    config = json.loads(job["configuration"]) if isinstance(job["configuration"], str) else job["configuration"]
    trigger = ("scheduled" if config.get("original", config).get("update_policy") == "scheduled" else "automatic") if job["operation"] == "automatic-update" else ("manual" if config.get("trigger") == "manual" else "batch")
    reason = REASONS.get(detail, "See source status for details" if detail and action in {"update_deferred", "update_failed"} else None)
    key = source_activity.event_id("queue", job["id"], action, reason)
    old, new = _history_editions(db, job["id"], config)
    payload = dict(sid=job["source_id"], name=job["title"], action=action, trigger=trigger, outcome=outcome,
                   old_edition=old, new_edition=new, reason=reason, key=key,
                   timestamp=source_activity.event_timestamp())
    db.execute("INSERT OR IGNORE INTO activity_outbox VALUES (?,?)", (key, json.dumps(payload)))


def _history_editions(db, job_id, config):
    row = db.execute("SELECT old_edition,new_edition FROM job_history WHERE job_id=?", (job_id,)).fetchone()
    if row is not None:
        return row["old_edition"], row["new_edition"]
    return (source_activity.edition_label(config.get("original", {}).get("edition")),
            source_activity.edition_label(config.get("fields", {}).get("edition")))


def _finish_history(db, job_id):
    config = json.loads(db.execute("SELECT configuration FROM jobs WHERE id=?", (job_id,)).fetchone()[0])
    old, new = _history_editions(db, job_id, config)
    db.execute("""INSERT INTO job_history(job_id,finished_at,old_edition,new_edition) VALUES (?,?,?,?)
                  ON CONFLICT(job_id) DO UPDATE SET finished_at=excluded.finished_at""",
               (job_id, time.time(), old, new))


def flush_activity():
    try:
        with database() as db:
            rows = db.execute("SELECT * FROM activity_outbox ORDER BY rowid LIMIT 200").fetchall()
        for row in rows:
            source_activity.record(**json.loads(row["payload"]))
            with database() as db:
                db.execute("DELETE FROM activity_outbox WHERE event_id=?", (row["event_id"],))
    except (OSError, sqlite3.Error):
        LOG.warning("Update activity journal unavailable; retaining queued events")


def enqueue(jobs, available, settings):
    """Reserve a complete batch atomically against current and pending space."""
    if not jobs:
        raise ValueError("Select a source eligible for batch download")
    if len({job["source_id"] for job in jobs}) != len(jobs):
        raise ValueError("A selected source already has a pending batch download")
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        pending = db.execute("SELECT source_id, bytes, storage FROM jobs WHERE state IN (?, ?)", PENDING).fetchall()
        direct = _active_direct(db)
        if available is not None and any(row["exclusive"] for row in direct):
            raise ValueError("An acquisition with unknown size is using the storage reservation")
        pending += direct
        available = available() if callable(available) else available
        if callable(settings):
            settings = settings()
        snapshot = json.dumps(settings, sort_keys=True)
        if available is not None and any(row["storage"] != snapshot for row in pending):
            raise ValueError("Pending downloads must be resolved after a storage settings change")
        if {row["source_id"] for row in pending}.intersection(job["source_id"] for job in jobs):
            raise ValueError("A selected source already has a pending batch download")
        if (available is not None
                and sum(row["bytes"] for row in pending) + sum(job["bytes"] for job in jobs) > available):
            raise ValueError("Insufficient space after pending download reservations")
        ids = []
        for job in jobs:
            job_id = uuid4().hex
            if job["operation"] == "automatic-update":
                payload = job["configuration"]
                key = (job["source_id"], payload["digest"])
                retry = payload.get("rollback_retry")
                previous = payload.get("redownload_after")
                if previous and (retry or available is None or job["bytes"] <= 0):
                    raise ValueError("Automatic re-download requires a full storage reservation")
                if retry:
                    previous, token = retry
                    consumed = db.execute("INSERT OR IGNORE INTO automatic_rollback_retries VALUES (?)", (token,))
                    if not consumed.rowcount:
                        raise ValueError("This rollback already has an automatic retry")
                if previous:
                    # Legacy completed rows use this same ledger, even after their job history is pruned.
                    result = db.execute("""UPDATE automatic_attempts SET job_id = ?, state = 'queued', ready_at = 0
                        WHERE source_id = ? AND digest = ? AND job_id = ? AND state = 'completed'""",
                        (job_id, *key, previous))
                else:
                    result = db.execute("INSERT OR IGNORE INTO automatic_attempts (source_id, digest, job_id) VALUES (?, ?, ?)",
                                        (*key, job_id))
                if not result.rowcount:
                    raise ValueError("This publisher digest already has an automatic attempt")
            db.execute("""INSERT INTO jobs (id, source_id, title, operation, configuration, storage, bytes, state)
                          VALUES (?, ?, ?, ?, ?, ?, ?, 'queued')""",
                       (job_id, job["source_id"], job["title"], job["operation"],
                        json.dumps(job["configuration"]), snapshot, job["bytes"]))
            if job["operation"] in UPDATE_OPERATIONS:
                editions = job.get("history_editions")
                old, new = editions if editions is not None else _history_editions(db, job_id, job["configuration"])
                db.execute("INSERT INTO job_history(job_id,old_edition,new_edition) VALUES (?,?,?)",
                           (job_id, source_activity.edition_label(old), source_activity.edition_label(new)))
            _activity(db, dict(job, id=job_id), "update_queued")
            ids.append(job_id)
        db.execute("""DELETE FROM jobs WHERE state NOT IN ('queued', 'running') AND rowid NOT IN (
                      SELECT rowid FROM jobs ORDER BY rowid DESC LIMIT 100)""")
        db.execute("DELETE FROM queue_deferrals WHERE job_id NOT IN (SELECT id FROM jobs WHERE state='queued')")
        db.execute("DELETE FROM job_history WHERE job_id NOT IN (SELECT id FROM jobs)")
    flush_activity()
    return ids


def status():
    with database() as db:
        rows = []
        for row in db.execute(
            """SELECT jobs.id, source_id, title, operation, bytes, state, stop, detail, configuration,
                   CASE WHEN operation IN ('download-update', 'automatic-update') AND json_valid(configuration) THEN json_extract(configuration, '$.base.sha256') END AS base_sha256,
                   CASE WHEN operation = 'publish-update' AND json_valid(configuration) THEN json_extract(configuration, '$.sha256') END AS target_sha256,
                   history.finished_at, history.job_id AS history_id,
                   history.old_edition, history.new_edition
            FROM jobs LEFT JOIN job_history history ON jobs.id=history.job_id ORDER BY jobs.rowid DESC"""):
            result = dict(row)
            configuration = result.pop("configuration")
            history_id = result.pop("history_id")
            if row["operation"] in UPDATE_OPERATIONS:
                if history_id is None:
                    config = json.loads(configuration)
                    result.update(old_edition=source_activity.edition_label(config.get("original", {}).get("edition")),
                                  new_edition=source_activity.edition_label(config.get("fields", {}).get("edition")))
            else:
                for key in ("old_edition", "new_edition"):
                    result.pop(key)
            rows.append(result)
        return rows


def deletion_jobs():
    """Latest deletion reservation per source, including terminal outcomes."""
    with database() as db:
        return [dict(row) for row in db.execute("""SELECT id, source_id, operation, state, detail
            FROM jobs WHERE rowid IN (SELECT MAX(rowid) FROM jobs
            WHERE operation IN ('delete-files', 'remove-source') GROUP BY source_id)""")]


def deletion_pending(sid):
    return any(row["source_id"] == sid and row["state"] in PENDING for row in deletion_jobs())


def publication_pending(sid):
    with database() as db:
        return db.execute("SELECT 1 FROM jobs WHERE source_id=? AND operation=? AND state IN (?, ?)",
                          (sid, PUBLICATION_OPERATION, *PENDING)).fetchone() is not None


def latest_update_jobs():
    """Latest update outcome per source, for lightweight admin status polling."""
    with database() as db:
        return [dict(row) for row in db.execute("""
            SELECT source_id, operation, state, detail,
                   CASE WHEN operation IN ('download-update', 'automatic-update') AND json_valid(configuration) THEN json_extract(configuration, '$.base.sha256') END AS base_sha256,
                   CASE WHEN operation = 'publish-update' AND json_valid(configuration) THEN json_extract(configuration, '$.sha256') END AS target_sha256
            FROM jobs
            WHERE rowid IN (
                SELECT MAX(rowid) FROM jobs
                WHERE operation IN ('download-update', 'publish-update', 'automatic-update')
                GROUP BY source_id
            )
        """)]


def automatic_attempts():
    with database() as db:
        return [dict(row) for row in db.execute(
            "SELECT source_id, digest, state, job_id FROM automatic_attempts ORDER BY rowid DESC")]


def cancel(job_id):
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        job = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if job and job["operation"] == PUBLICATION_OPERATION and job["state"] == "running":
            raise ValueError("Publication has started; wait for it to finish")
        result = db.execute("""UPDATE jobs SET stop = 1,
            state = CASE WHEN state = 'queued' THEN 'cancelled' ELSE state END
            WHERE id = ? AND state IN (?, ?)""", (job_id, *PENDING))
        if not result.rowcount:
            raise ValueError("Download is no longer pending")
        db.execute("""UPDATE automatic_attempts SET state = 'cancelled' WHERE job_id = ?
                   AND EXISTS (SELECT 1 FROM jobs WHERE id = ? AND state = 'cancelled')""", (job_id, job_id))
        if job["state"] == "queued":
            if job["operation"] in UPDATE_OPERATIONS:
                _finish_history(db, job_id)
            _activity(db, job, "update_cancelled", outcome="cancelled")
    flush_activity()


def progress(job_id, detail):
    """Persist a bounded status message without holding the worker transaction."""
    with database() as db:
        db.execute("UPDATE jobs SET detail=? WHERE id=? AND state='running'", (detail[:300], job_id))


def stopping(job_id):
    with database() as db:
        return bool(db.execute("SELECT stop FROM jobs WHERE id = ?", (job_id,)).fetchone()[0])


@contextmanager
def _claim_lock(job_id):
    # Stable file identity across workers and processes. Never unlink a live
    # lock: another process could otherwise open a different inode.
    root = storage_settings.SETTINGS_PATH.with_name("acquisition-claims")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if len(job_id) != 32 or any(c not in "0123456789abcdef" for c in job_id):
        raise ValueError("Invalid acquisition job ID")
    fd = os.open(root / (job_id + ".lock"), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def _active_direct(db):
    """Reap only leases whose owning process/thread no longer holds its lock."""
    active = []
    for row in db.execute("SELECT * FROM direct_reservations").fetchall():
        try:
            with _claim_lock(row["id"]):
                db.execute("DELETE FROM direct_reservations WHERE id=?", (row["id"],))
        except BlockingIOError:
            active.append(row)
    return active


def _processing_sources(db):
    """Only live verification workers release capacity, including across restarts."""
    active = set()
    for row in db.execute("SELECT id, source_id FROM processing_leases").fetchall():
        try:
            with _claim_lock(row["id"]):
                db.execute("DELETE FROM processing_leases WHERE id=?", (row["id"],))
        except BlockingIOError:
            active.add(row["source_id"])
    return active


@contextmanager
def processing_slot(source_id, signal):
    """Hand off a finished transfer without dropping source or disk reservations.

    At saturation apply backpressure to the bounded pool of transfer workers.
    Never sleep inside a database transaction or the archive state lock.
    """
    lease = uuid4().hex
    with _claim_lock(lease):
        while True:
            if signal.is_set():
                raise Cancelled()
            with database() as db:
                db.execute("BEGIN IMMEDIATE")
                active = _processing_sources(db)
                if source_id in active:
                    raise ValueError("Source is already being verified")
                if len(active) < PROCESSING_LIMIT:
                    db.execute("INSERT INTO processing_leases VALUES (?, ?)", (lease, source_id))
                    break
            if signal.wait(0.5):
                raise Cancelled()
        # Closing the flock releases capacity even on cancellation or process
        # death. The next admission reaps the row under BEGIN IMMEDIATE.
        yield


def _download_count(db, running, direct):
    processing = _processing_sources(db)
    return (sum(row["operation"] != PUBLICATION_OPERATION and row["source_id"] not in processing
                for row in running)
            + sum(row["source_id"] not in processing for row in direct))


def direct_sources():
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        return {row["source_id"] for row in _active_direct(db)}


def direct_pending(source_id=None):
    active = direct_sources()
    return bool(active) if source_id is None else source_id in active


@contextmanager
def direct_acquisition(source_id, size, available, settings):
    """Use the shared admission/reservation ledger for a direct adapter.

    The caller transfers the guard to an asynchronous worker if applicable.
    A queue executor already owns a durable slot and must not count twice.
    An unknown size reserves all available space exclusively.
    """
    if getattr(_CURRENT, "source_id", None) == source_id:
        yield
        return
    lease = uuid4().hex
    snapshot = json.dumps(settings, sort_keys=True)
    with _claim_lock(lease):
        with database() as db:
            db.execute("BEGIN IMMEDIATE")
            active = _active_direct(db)
            pending = db.execute("SELECT * FROM jobs WHERE state IN (?, ?)", PENDING).fetchall()
            running = [row for row in pending if row["state"] == "running"]
            if any(row["source_id"] == source_id for row in pending + active):
                raise BlockingIOError("This source already has a pending acquisition")
            if (_download_count(db, running, active) >= _limit(db)
                    or any(row["operation"] in EXCLUSIVE_OPERATIONS for row in running)
                    or any(row["exclusive"] for row in active)):
                raise BlockingIOError("Waiting for a download slot; retry when a slot is available")
            if size is None and (pending or active):
                raise BlockingIOError("Unknown-size acquisition requires exclusive storage availability")
            if any(row["storage"] != snapshot for row in pending + active):
                raise ValueError("Pending downloads must be resolved after a storage settings change")
            free = available() if callable(available) else available
            reservation = max(0, free) if size is None else size
            if reservation < 0 or sum(row["bytes"] for row in pending + active) + reservation > free:
                raise ValueError("Insufficient space after pending download reservations")
            db.execute("INSERT INTO direct_reservations VALUES (?, ?, ?, ?, ?)",
                       (lease, source_id, reservation, snapshot, int(size is None)))
        try:
            yield
        finally:
            with database() as db:
                db.execute("DELETE FROM direct_reservations WHERE id=?", (lease,))


def _claim(db, guards):
    # BEGIN IMMEDIATE serializes the capacity decision and state transition.
    # Running rows occupy capacity even after a process exits, until recovered.
    # The per-job flock distinguishes a live executor from an orphan.
    db.execute("BEGIN IMMEDIATE")
    running = db.execute("SELECT id, source_id, operation FROM jobs WHERE state='running'").fetchall()
    direct = _active_direct(db)
    exclusive = (any(row["operation"] in EXCLUSIVE_OPERATIONS for row in running)
                 or any(row["exclusive"] for row in direct))
    sources = {row["source_id"] for row in running + direct}
    candidates = db.execute("""SELECT jobs.* FROM jobs
        LEFT JOIN automatic_attempts ON jobs.id = automatic_attempts.job_id
        LEFT JOIN queue_deferrals ON jobs.id = queue_deferrals.job_id
        WHERE jobs.state IN ('queued', 'running')
          AND max(coalesce(automatic_attempts.ready_at, 0),
                  coalesce(queue_deferrals.ready_at, 0)) <= ?
        ORDER BY jobs.state = 'running' DESC, jobs.rowid""", (time.time(),)).fetchall()
    limit = _limit(db)
    publication_running = any(row["operation"] == PUBLICATION_OPERATION for row in running)
    download_count = _download_count(db, running, direct)
    for job in candidates:
        if job["state"] == "queued":
            if job["source_id"] in sources:
                continue
            if job["operation"] == PUBLICATION_OPERATION:
                # A verified candidate already occupies storage. Keep one
                # publication lane independent of bounded transfer capacity,
                # but preserve destructive and unknown-size reservation isolation.
                reason = ("Waiting for exclusive storage operation" if exclusive else
                          "Waiting for another publication" if publication_running else "")
                if reason:
                    if job["detail"] != reason:
                        db.execute("UPDATE jobs SET detail=? WHERE id=?", (reason, job["id"]))
                    continue
            elif exclusive or download_count >= limit or (
                    job["operation"] in EXCLUSIVE_OPERATIONS and (running or direct)):
                reason = ("Waiting for exclusive storage access" if exclusive or job["operation"] in EXCLUSIVE_OPERATIONS
                          else f"Download capacity in use: {download_count} of {limit}")
                if not job["detail"] or job["detail"].startswith(("Download capacity", "Waiting for exclusive storage")):
                    if job["detail"] != reason:
                        db.execute("UPDATE jobs SET detail=? WHERE id=?", (reason, job["id"]))
                continue
        try:
            guards.enter_context(_claim_lock(job["id"]))
        except BlockingIOError:
            continue
        db.execute("UPDATE jobs SET state = 'running', detail = '' WHERE id = ?", (job["id"],))
        db.execute("DELETE FROM queue_deferrals WHERE job_id = ?", (job["id"],))
        db.execute("UPDATE automatic_attempts SET state = 'running' WHERE job_id = ?", (job["id"],))
        _activity(db, job, "update_started")
        return job
    return None


def run_next(execute, shutdown):
    """Claim one eligible job, retaining its exclusive ownership until exit."""
    with ExitStack() as guards:
        if shutdown.is_set():
            return False
        with database() as db:
            job = _claim(db, guards)
        if job is None:
            return False
        flush_activity()
        diagnostic = job_logging.JobLog(job['source_id'], job['id'], job['operation'])
        diagnostic.progress('execution')
        try:
            previous = getattr(_CURRENT, "source_id", None)
            _CURRENT.source_id = job["source_id"]
            try:
                state, detail = execute(job, lambda: stopping(job["id"]), shutdown)
            finally:
                _CURRENT.source_id = previous
        except Cancelled:
            state, detail = "cancelled", ""
        except (OSError, ValueError) as exc:
            diagnostic.failure(exc)
            state, detail = "failed", str(exc)[:300]
        except Exception as exc:
            diagnostic.failure(exc)
            state, detail = "failed", "Acquisition failed; check server logs"
        diagnostic.finish(state)
        if state != "running":
            deferred = state == "deferred"
            if deferred:
                state = "queued"
            with database() as db:
                db.execute("BEGIN IMMEDIATE")
                if state == "queued" and not (deferred and job["operation"] == "automatic-update"):
                    # Manual lock contention must not repeatedly monopolize
                    # the oldest queue entry. Automatic eligibility keeps its
                    # existing longer backoff in the digest ledger.
                    db.execute("INSERT OR REPLACE INTO queue_deferrals VALUES (?, ?)",
                               (job["id"], time.time() + (60 if deferred else 2)))
                if deferred or state == "queued":
                    _activity(db, job, "update_deferred", detail=detail)
                elif state in {"failed", "interrupted", "cancelled"}:
                    _activity(db, job, "update_cancelled" if state == "cancelled" else "update_failed",
                              detail=detail, outcome="cancelled" if state == "cancelled" else "failed")
                db.execute("""UPDATE jobs SET state = CASE
                    WHEN ? = 'queued' AND stop = 1 THEN 'cancelled' ELSE ? END,
                    detail = ? WHERE id = ?""", (state, state, detail, job["id"]))
                actual = db.execute("SELECT state FROM jobs WHERE id=?", (job["id"],)).fetchone()[0]
                if actual not in PENDING and job["operation"] in UPDATE_OPERATIONS:
                    _finish_history(db, job["id"])
                db.execute("""UPDATE automatic_attempts SET ready_at = ?,
                           state = (SELECT state FROM jobs WHERE id = ?) WHERE job_id = ?""",
                           (time.time() + 60 if deferred else 0, job["id"], job["id"]))
        flush_activity()
        return state not in PENDING


def start(execute, poll=None):
    shutdown = threading.Event()

    def run():
        while not shutdown.is_set():
            try:
                if run_next(execute, shutdown):
                    continue
            except (OSError, sqlite3.Error, ValueError) as exc:
                job_logging.JobLog(None, None, "batch-queue").failure(exc)
            shutdown.wait(2)

    def poll_updates():
        while not shutdown.is_set():
            try:
                poll()
            except Exception as exc:
                job_logging.JobLog(None, None, "automatic-update-poll").failure(exc)
            shutdown.wait(60)

    # A single database admission limit governs every worker, including
    # workers in a second process. Reducing it drains existing work.
    # Reserve workers for processing and publication even when all transfer
    # workers are occupied. SQLite admission, not the worker count, bounds
    # both lanes across processes.
    for number in range(MAX_LIMIT + PROCESSING_LIMIT + 1):
        threading.Thread(target=run, daemon=True, name=f"batch-acquisition-{number+1}").start()
    if poll is not None:
        threading.Thread(target=poll_updates, daemon=True, name="automatic-update-poll").start()
    return shutdown
