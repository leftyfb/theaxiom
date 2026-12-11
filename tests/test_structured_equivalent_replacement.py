"""Regression coverage for equivalence before archive/index promotion."""
import gzip
import hashlib
import io
import json
import os
import threading

import pytest

from theaxiom import pdf_source, structured_index_store, structured_source, zim_jobs, zim_source
from test_zim_source import disk


def config(tag, size):
    return {"format": "csv", "source_url": "https://example.org/data.tsv.gz",
            "expected_size_bytes": str(size), "sha256": "", "map_etag": tag,
            "data_columns": "id,name", "data_title_field": "name", "data_record_path": "",
            "data_index": json.dumps({"compression": "gzip", "delimiter": "\t"})}


@pytest.mark.parametrize("changed", [False, True])
def test_compare_verified_structured_archive_before_index(tmp_path, changed):
    raw = b"id\tname\n1\tApple\n2\tBread\n"
    original = gzip.compress(raw, mtime=1)
    replacement = gzip.compress(raw.replace(b"Apple", b"Pear") if changed else raw, mtime=2)
    digest = hashlib.sha256(original).hexdigest()
    new_digest = hashlib.sha256(replacement).hexdigest()
    old_config = zim_jobs.identity(config('"old"', len(original)))
    new_config = zim_jobs.identity(config('"new"', len(replacement)))
    sid = "dataset"
    filename = f"{sid}.{digest}.csv"
    archive = tmp_path / filename
    archive.write_bytes(original)
    archive.chmod(0o600)
    stage = tmp_path / "staged"
    stage.write_bytes(replacement)
    stage.chmod(0o600)
    live = dict(source_id=sid, state="completed", verified=True, active=False, configuration=old_config,
                artifact=dict(filename=filename, source_url=old_config["source_url"], bytes=len(original), sha256=digest))
    root = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        mount = pdf_source._mount_id(root)
        projection = structured_source.indexed_projection(old_config)
        with archive.open("rb") as stream:
            structured_index_store.prepare(stream, root, mount, sid, digest, projection,
                available=lambda: 32 * 1024**2, check_mount=lambda: None)
        indexes = tmp_path / structured_index_store.DIRECTORY
        before = list(indexes.iterdir())
        with stage.open("rb") as stream:
            proof = zim_jobs.compare_structured_replacement(sid, live, new_config, stream, root, new_digest,
                                                           stopped=lambda: False)
        if changed:
            assert proof is None
        else:
            assert proof["candidate_sha256"] == new_digest
            assert proof["expanded_sha256"] == hashlib.sha256(raw).hexdigest()
            assert proof["base_configuration"] == old_config
            assert proof["staging_identity"]["bytes"] == len(replacement)
        assert list(indexes.iterdir()) == before
        assert archive.read_bytes() == original
        assert stage.read_bytes() == replacement
    finally:
        os.close(root)


@pytest.mark.parametrize("changed", [False, True])
def test_complete_reviewed_stage_recovery_and_noop_cleanup(disk, monkeypatch, changed):
    raw = b"id\tname\n1\tApple\n2\tBread\n"
    original = gzip.compress(raw, mtime=1)
    replacement = gzip.compress(raw.replace(b"Apple", b"Pear") if changed else raw, mtime=2)
    sid = "dataset"
    old_config = config('"old"', len(original))
    new_config = config('"new"', len(replacement))
    artifact = zim_source.install_stream(sid, old_config, io.BytesIO(original))
    live = dict(source_id=sid, state="completed", verified=True, active=False,
                configuration=zim_jobs.identity(old_config), artifact=artifact)
    zim_jobs.save(live)
    zim_jobs.prepare_candidate(sid, new_config)
    with pdf_source._directory("staging", writing=True, format_name="zim") as (root, _, _):
        fd = os.open(zim_source.partial_name(sid + "-candidate"), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=root)
        with os.fdopen(fd, "wb") as output:
            output.write(replacement)
    stage = disk / "staging/zim" / zim_source.partial_name(sid + "-candidate")
    candidate = zim_jobs.read_candidate(sid)
    candidate.update(state="interrupted", restart_pending=True, etag='"new"',
                     downloaded_bytes=len(replacement), expected_bytes=len(replacement))
    zim_jobs._save_candidate(candidate)
    monkeypatch.setattr(zim_source.pdf_transport, "open_pdf",
                        lambda *args, **kwargs: pytest.fail("Pinned complete stage must recover without network"))
    indexes = disk / "library/csv" / structured_index_store.DIRECTORY
    before = set(indexes.iterdir())
    zim_jobs.start_candidate_acquisition(sid, new_config, recovering=True, compare_equivalent=True)
    for thread in threading.enumerate():
        if thread.name == "zim-replacement":
            thread.join(10)
            assert not thread.is_alive()
    current = zim_jobs.read_candidate(sid)
    assert zim_jobs.read(sid) == live
    if changed:
        assert current["state"] == "verified"
        assert len(set(indexes.iterdir()) - before) == 1
        assert not stage.exists()
        assert current["artifact"]["sha256"] != artifact["sha256"]
        return
    assert current["state"] == "equivalent"
    assert not current["equivalence_finalized"]
    assert stage.read_bytes() == replacement
    assert set(indexes.iterdir()) == before
    # Refuse cleanup if the exact reviewed inode changed, even at equal size.
    identity = current["equivalence"]["staging_identity"]
    current["equivalence"]["staging_identity"] = dict(identity, inode=identity["inode"] + 1)
    zim_jobs._save_candidate(current)
    with pytest.raises(ValueError, match="changed; cleanup refused"):
        zim_jobs.finish_equivalent_candidate(sid, new_config, restore_profile=lambda live: None)
    assert stage.read_bytes() == replacement
    assert zim_jobs.read(sid) == live
    current["equivalence"]["staging_identity"] = identity
    zim_jobs._save_candidate(current)
    # Simulate a crash after staged bytes are removed, but before terminal proof
    # is persisted. A replay must not download, index, or mutate the serving job.
    save = zim_jobs._save_candidate
    def fail_after_unlink(record):
        if record.get("equivalence_finalized"):
            raise OSError("simulated interruption")
        return save(record)
    monkeypatch.setattr(zim_jobs, "_save_candidate", fail_after_unlink)
    restored = []
    with pytest.raises(OSError, match="simulated interruption"):
        zim_jobs.finish_equivalent_candidate(sid, new_config, restore_profile=restored.append)
    assert not stage.exists()
    assert not zim_jobs.read_candidate(sid)["equivalence_finalized"]
    monkeypatch.setattr(zim_jobs, "_save_candidate", save)
    assert zim_jobs.finish_equivalent_candidate(sid, new_config, restore_profile=restored.append) == live
    assert zim_jobs.finish_equivalent_candidate(sid, new_config, restore_profile=restored.append) == live
    assert restored == [live, live, live]
    assert zim_jobs.read_candidate(sid)["equivalence_finalized"]
    assert zim_jobs.equivalent_evidence(sid, live)["candidate_sha256"] == hashlib.sha256(replacement).hexdigest()
    assert zim_jobs.read(sid) == live
    assert set(indexes.iterdir()) == before
    assert (disk / "library/csv" / artifact["filename"]).read_bytes() == original
    next_config = config('"third"', len(replacement))
    assert zim_jobs.prepare_candidate(sid, next_config, replace_activated=True)["state"] == "prepared"
