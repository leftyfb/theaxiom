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
    monkeypatch.setattr(kolibri_native, "verify", lambda *args: True)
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
    jobs.publish("school", True)
    assert registry.acknowledged()["school"]["version"] == 1
    with pytest.raises(RuntimeError):
        with registry.transaction():
            raise RuntimeError("Interrupted publication")
    assert not registry.acknowledged()
    jobs.recover()
    assert registry.acknowledged()["school"]["version"] == 1
    with pytest.raises(ValueError):
        jobs.download("school", selection(2, ("c"*32,)), update=True)
    jobs.download("school", selection(2), update=True)
    assert registry.acknowledged()["school"]["version"] == 1
    jobs.switch("school")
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
    jobs.switch("school", rollback=True)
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
