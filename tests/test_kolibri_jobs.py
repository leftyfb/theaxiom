import sqlite3

import pytest

from theaxiom import kolibri_jobs, kolibri_native
from theaxiom.kolibri_publication import Registry

CID = "a"*32
NODE = "b"*32


def test_native_job_lifecycle(tmp_path, monkeypatch):
    database = tmp_path/"db.sqlite3"
    with sqlite3.connect(database) as conn:
        conn.execute("CREATE TABLE content_channelmetadata (id, version)")
    registry = Registry(tmp_path/"registry", database)
    packages = tmp_path/"packages"
    versions = {}

    def acquire(root, selection, **kwargs):
        root.mkdir()
        versions[str(root)] = selection.version
        kwargs["progress"](selection.media_bytes, selection.media_bytes)
        return str(selection.version)*64

    monkeypatch.setattr(kolibri_native, "acquire", acquire)
    samples = []
    verified = []
    rechecked = []
    def verify(*args, progress=None, scan_progress=None, capture=False):
        verified.append(args)
        receipt = object() if capture else None
        if scan_progress:
            scan_progress(0, 2)
            scan_progress(2, 2)
            sample = jobs.publication_snapshot("school")
            assert sample["files_checked"] == sample["total_files"] == 2
            assert sample["bytes_read"] is None
        if progress:
            progress(0, 100)
            progress(100, 100)
            samples.append(jobs.publication_snapshot("school"))
        return receipt if capture else True
    def recheck(*args, progress=None):
        rechecked.append(args)
        assert args[:3] in verified
        assert args[3] is not None
        if progress:
            progress(0, 2)
            progress(2, 2)
    monkeypatch.setattr(kolibri_native, "verify", verify)
    monkeypatch.setattr(kolibri_native, "recheck", recheck)
    monkeypatch.setattr(kolibri_jobs.kolibri_publication, "verify_live_scope", lambda *args: None)

    def runner(command, **kwargs):
        assert registry.pending.exists()
        with sqlite3.connect(database) as conn:
            if command[2] == "importchannel":
                conn.execute("INSERT INTO content_channelmetadata VALUES (?,?)",
                             (CID, versions[command[-1]]))
            elif command[2] == "deletechannel":
                conn.execute("DELETE FROM content_channelmetadata WHERE id=?", (CID,))
    jobs = kolibri_jobs.Jobs(tmp_path/"jobs", packages, registry, "/bin/kolibri",
                             tmp_path/"home", runner=runner)
    def selection(version, nodes=(NODE,)):
        return kolibri_native.Selection(CID, nodes, version, "f"*64, 100)
    jobs.save_reviewed("school", selection(1))
    assert jobs.reviewed("school") == selection(1)
    jobs.download("school", selection(1))
    assert not registry.acknowledged()
    verified.clear()
    rechecked.clear()
    jobs.publish("school", True)
    assert len(verified) == len(rechecked) == 1
    assert registry.acknowledged()["school"]["version"] == 1
    with pytest.raises(RuntimeError):
        with registry.transaction():
            raise RuntimeError("Interrupted publication")
    assert not registry.acknowledged()
    verified.clear()
    rechecked.clear()
    jobs.recover()
    assert len(verified) == 2 and not rechecked
    assert registry.acknowledged()["school"]["version"] == 1
    with pytest.raises(ValueError):
        jobs.download("school", selection(2, ("c"*32,)), update=True)
    jobs.download("school", selection(2), update=True)
    assert registry.acknowledged()["school"]["version"] == 1
    samples.clear()
    verified.clear()
    rechecked.clear()
    jobs.switch("school")
    assert len(verified) == 2
    assert len(rechecked) == 1
    assert rechecked[0][:3] == verified[1]
    assert [s["phase"] for s in samples] == ["Verifying installed package", "Verifying staged package"]
    assert all(s["bytes_read"] == s["total_bytes"] == 100 for s in samples)
    assert all(s["last_progress_age_seconds"] is not None for s in samples)
    assert jobs.publication_snapshot("school")["state"] == "completed"
    assert registry.acknowledged()["school"]["version"] == 2
    previous = jobs.read("school")["previous"]
    before = jobs.read("school")["installed"]
    for subject in ("c"*32, "d"*32):
        jobs.download("school", selection(2, (subject,)), update=True, edit_topics=True)
        assert jobs.read("school")["previous"] == previous
        with pytest.raises(ValueError, match="staged selection"):
            jobs.switch("school", rollback=True)
        jobs.switch("school")
        assert jobs.read("school")["previous"] == before
        assert not jobs._package("school", previous).exists()
        previous, before = before, jobs.read("school")["installed"]
    verified.clear()
    rechecked.clear()
    jobs.switch("school", rollback=True)
    assert len(verified) == 2 and len(rechecked) == 1
    assert rechecked[0][:3] == verified[1]
    assert jobs.read("school")["installed"] == previous
    assert registry.acknowledged()["school"]["version"] == 2
    jobs.delete("school", staged=True)
    with pytest.raises(ValueError):
        jobs.delete("school")
    jobs.publish("school", False)
    assert not registry.acknowledged()
    jobs.delete("school")
    assert not jobs.read("school").get("installed")


def test_interrupted_job_keeps_token(tmp_path, monkeypatch):
    jobs = kolibri_jobs.Jobs(tmp_path/"jobs", tmp_path/"packages", None,
                            "/bin/kolibri", tmp_path/"home")
    selected = kolibri_native.Selection(CID, (NODE,), 1, "f"*64, 100)
    attempts = []

    def acquire(root, selection, **kwargs):
        attempts.append(root)
        if len(attempts) == 1:
            root.mkdir()
            raise OSError("network interrupted")
        assert kwargs["resume"]
        kwargs["progress"](50, 100)
        assert jobs.read("school")["speed_bytes_per_second"] == 0
        kwargs["progress"](100, 100)
        return "a"*64

    monkeypatch.setattr(kolibri_native, "acquire", acquire)
    monkeypatch.setattr(kolibri_native, "verify", lambda *args: True)
    with pytest.raises(OSError):
        jobs.download("school", selected)
    assert attempts[0].exists()
    assert jobs.read("school")["partial"]
    jobs.download("school", selected)
    assert attempts[0] == attempts[1]
    assert "partial" not in jobs.read("school")
    assert jobs.read("school")["installed"]


def test_edit_subjects_preserves_channel_and_allows_same_edition(tmp_path):
    jobs = kolibri_jobs.Jobs(tmp_path/"jobs", tmp_path/"packages", None, "/bin/kolibri", tmp_path)
    original = kolibri_native.Selection(CID, (NODE,), 5, "f"*64, 100)
    expanded = kolibri_native.Selection(CID, (NODE, "d"*32), 5, "f"*64, 200)
    jobs.validate_replacement(original, expanded, True)
    jobs.validate_replacement(expanded, original, True)
    with pytest.raises(ValueError):
        jobs.validate_replacement(original, expanded, False)
    with pytest.raises(ValueError):
        jobs.validate_replacement(original, original, True)

def test_publication_status_distinguishes_stalled_and_failed(tmp_path, monkeypatch):
    now = [100.0]
    monkeypatch.setattr(kolibri_jobs.time, "monotonic", lambda: now[0])
    jobs = kolibri_jobs.Jobs(tmp_path/"jobs", tmp_path/"packages", None, "/bin/kolibri", tmp_path)
    with pytest.raises(ValueError, match="bad digest"):
        with jobs._operation("school"):
            jobs._phase("school", "Verifying staged package")
            jobs._publication_bytes("school", 0, 100)
            now[0] += 1
            jobs._publication_bytes("school", 50, 100)
            now[0] += 60
            state = jobs.publication_snapshot("school")
            assert state["bytes_read"] == 50
            assert state["last_progress_age_seconds"] == 60
            assert state["phase_elapsed_seconds"] == 61
            jobs._phase("school", "Importing channel metadata")
            assert jobs.publication_snapshot("school")["bytes_read"] is None
            assert jobs.publication_snapshot("school")["elapsed_seconds"] == 61
            assert jobs.publication_snapshot("school")["phase_timings"]["Verifying staged package"] == 61
            raise ValueError("bad digest")
    state = jobs.publication_snapshot("school")
    assert state["state"] == "failed"
    assert state["detail"] == "bad digest"
    assert not jobs.active
    assert not jobs.publication_phase


def test_live_sample_read_does_not_wait_for_ledger_fsync(tmp_path, monkeypatch):
    import threading
    import json
    jobs = kolibri_jobs.Jobs(tmp_path/"jobs", tmp_path/"packages", None, "/bin/kolibri", tmp_path)
    selected = kolibri_native.Selection(CID, (NODE,), 1, "f"*64, 100)
    entered, release, reader_done = (threading.Event() for _ in range(3))
    original_fsync = kolibri_jobs.os.fsync
    observations = []
    worker_errors = []

    def acquire(root, selection, **kwargs):
        root.mkdir()
        kwargs["phase"]("Preparing channel metadata")
        assert jobs.read("school")["phase"] == "Preparing channel metadata"
        kwargs["progress"](10, 100)
        # An in-memory sample may advance independently of the durable ledger.
        with jobs.lock:
            jobs._download_samples["school"].update(downloaded_bytes=25)
        assert jobs.read("school")["downloaded_bytes"] == 25
        assert json.loads(jobs._path("school").read_text())["downloaded_bytes"] == 10
        kwargs["progress"](100, 100)
        return "a"*64

    def fsync(fd):
        if threading.current_thread().name == "checkpoint-writer":
            entered.set()
            if not release.wait(5):
                raise RuntimeError("test checkpoint timed out")
        return original_fsync(fd)

    def write():
        try:
            jobs._write("school", dict(state="completed", active=False))
        except BaseException as exc:
            worker_errors.append(exc)

    def read():
        observations.append(jobs.read("school"))
        reader_done.set()

    monkeypatch.setattr(kolibri_native, "acquire", acquire)
    monkeypatch.setattr(kolibri_native, "verify", lambda *args: True)
    jobs.download("school", selected)
    monkeypatch.setattr(kolibri_jobs.os, "fsync", fsync)
    writer = threading.Thread(target=write, name="checkpoint-writer")
    reader = threading.Thread(target=read)
    writer.start()
    try:
        assert entered.wait(5)
        reader.start()
        assert reader_done.wait(2), "status blocked behind an unrelated durable write"
        assert observations[0]["installed"]
    finally:
        release.set()
        writer.join(5)
        if reader.ident is not None:
            reader.join(5)
    assert not worker_errors


def test_native_progress_is_not_bytes(tmp_path):
    import json
    jobs = kolibri_jobs.Jobs(tmp_path/"jobs", tmp_path/"packages", None, "/bin/kolibri", tmp_path)
    path = tmp_path/"progress.json"
    with jobs._operation("school"):
        jobs._phase("school", "Importing selected lessons")
        for phase, done, total in (("preparing", None, None), ("copying", 50, 100),
                                   ("annotating", 75, 100)):
            path.write_text(json.dumps(dict(phase=phase, done=done, total=total)))
            jobs._native_sample("school", path)
            sample = jobs.publication_snapshot("school")
            assert sample["native_done"] == done
            assert sample["native_total"] == total
            assert sample["bytes_read"] is None
            assert sample["speed_bytes_per_second"] is None
