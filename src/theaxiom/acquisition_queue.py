"""Persistent reservations and serial execution for confirmed acquisitions."""
from contextlib import closing, contextmanager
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
        yield db


UPDATE_OPERATIONS = {"automatic-update", "download-update", "publish-update", "replacement"}
# Never copy arbitrary worker/publisher error strings into durable activity.
REASONS = {
    "Waiting for source archive worker or storage maintenance": "Archive worker or storage maintenance busy",
    "Waiting for the archive worker": "Archive worker busy",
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
    payload = dict(sid=job["source_id"], name=job["title"], action=action, trigger=trigger, outcome=outcome,
                   old_edition=config.get("original", {}).get("edition"),
                   new_edition=config.get("fields", {}).get("edition"), reason=reason, key=key)
    db.execute("INSERT OR IGNORE INTO activity_outbox VALUES (?,?)", (key, json.dumps(payload)))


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
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        pending = db.execute("SELECT source_id, bytes, storage FROM jobs WHERE state IN (?, ?)", PENDING).fetchall()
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
            _activity(db, dict(job, id=job_id), "update_queued")
            ids.append(job_id)
        db.execute("""DELETE FROM jobs WHERE state NOT IN ('queued', 'running') AND rowid NOT IN (
                      SELECT rowid FROM jobs ORDER BY rowid DESC LIMIT 100)""")
    flush_activity()
    return ids


def status():
    with database() as db:
        return [dict(row) for row in db.execute(
            """SELECT id, source_id, title, operation, bytes, state, stop, detail,
                   CASE WHEN operation IN ('download-update', 'automatic-update') AND json_valid(configuration) THEN json_extract(configuration, '$.base.sha256') END AS base_sha256,
                   CASE WHEN operation = 'publish-update' AND json_valid(configuration) THEN json_extract(configuration, '$.sha256') END AS target_sha256
            FROM jobs ORDER BY rowid DESC""")]


def deletion_jobs():
    """Latest deletion reservation per source, including terminal outcomes."""
    with database() as db:
        return [dict(row) for row in db.execute("""SELECT id, source_id, operation, state, detail
            FROM jobs WHERE rowid IN (SELECT MAX(rowid) FROM jobs
            WHERE operation IN ('delete-files', 'remove-source') GROUP BY source_id)""")]


def deletion_pending(sid):
    return any(row["source_id"] == sid and row["state"] in PENDING for row in deletion_jobs())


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
        job = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        result = db.execute("""UPDATE jobs SET stop = 1,
            state = CASE WHEN state = 'queued' THEN 'cancelled' ELSE state END
            WHERE id = ? AND state IN (?, ?)""", (job_id, *PENDING))
        if not result.rowcount:
            raise ValueError("Download is no longer pending")
        db.execute("""UPDATE automatic_attempts SET state = 'cancelled' WHERE job_id = ?
                   AND EXISTS (SELECT 1 FROM jobs WHERE id = ? AND state = 'cancelled')""", (job_id, job_id))
        if job["state"] == "queued":
            _activity(db, job, "update_cancelled", outcome="cancelled")
    flush_activity()


def progress(job_id, detail):
    """Persist a bounded status message without holding the worker transaction."""
    with database() as db:
        db.execute("UPDATE jobs SET detail=? WHERE id=? AND state='running'", (detail[:300], job_id))


def stopping(job_id):
    with database() as db:
        return bool(db.execute("SELECT stop FROM jobs WHERE id = ?", (job_id,)).fetchone()[0])


def run_next(execute, shutdown):
    """Run one job while holding a process-wide worker lock."""
    lock = storage_settings.SETTINGS_PATH.with_name("acquisition-queue.lock")
    lock.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with os.fdopen(os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600), "wb") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        with database() as db:
            db.execute("BEGIN IMMEDIATE")
            job = db.execute("""SELECT jobs.* FROM jobs LEFT JOIN automatic_attempts ON jobs.id = job_id
                                WHERE jobs.state IN (?, ?) AND coalesce(ready_at, 0) <= ?
                                ORDER BY jobs.state = 'running' DESC, jobs.rowid LIMIT 1""",
                             (*PENDING, time.time())).fetchone()
            if job is None or shutdown.is_set():
                return False
            db.execute("UPDATE jobs SET state = 'running' WHERE id = ?", (job["id"],))
            db.execute("UPDATE automatic_attempts SET state = 'running' WHERE job_id = ?", (job["id"],))
            _activity(db, job, "update_started")
        flush_activity()
        diagnostic = job_logging.JobLog(job['source_id'], job['id'], job['operation'])
        diagnostic.progress('execution')
        try:
            state, detail = execute(job, lambda: stopping(job["id"]), shutdown)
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
                if deferred or state == "queued":
                    _activity(db, job, "update_deferred", detail=detail)
                elif state in {"failed", "interrupted", "cancelled"}:
                    _activity(db, job, "update_cancelled" if state == "cancelled" else "update_failed",
                              detail=detail, outcome="cancelled" if state == "cancelled" else "failed")
                db.execute("""UPDATE jobs SET state = CASE
                    WHEN ? = 'queued' AND stop = 1 THEN 'cancelled' ELSE ? END,
                    detail = ? WHERE id = ?""", (state, state, detail, job["id"]))
                db.execute("""UPDATE automatic_attempts SET ready_at = ?,
                           state = (SELECT state FROM jobs WHERE id = ?) WHERE job_id = ?""",
                           (time.time() + 60 if deferred else 0, job["id"], job["id"]))
        flush_activity()
        return state not in PENDING


def start(execute, poll=None):
    shutdown = threading.Event()

    def run():
        next_poll = 0
        flush_activity()
        while not shutdown.is_set():
            try:
                if poll is not None and time.monotonic() >= next_poll:
                    next_poll = time.monotonic() + 60
                    try:
                        poll()
                    except Exception as exc:
                        job_logging.JobLog(None, None, "automatic-update-poll").failure(exc)
                if run_next(execute, shutdown):
                    continue
            except (OSError, sqlite3.Error) as exc:
                job_logging.JobLog(None, None, "batch-queue").failure(exc)
            shutdown.wait(2)

    threading.Thread(target=run, daemon=True, name="batch-acquisition").start()
    return shutdown
