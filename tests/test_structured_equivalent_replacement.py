"""Regression coverage for equivalence before archive/index promotion."""
import gzip
import hashlib
import os

import pytest

from theaxiom import pdf_source, structured_index_store, structured_source, zim_jobs


def config(tag, size):
    return {"format": "csv", "source_url": "https://example.org/data.tsv.gz",
            "expected_size_bytes": str(size), "sha256": "", "map_etag": tag,
            "data_columns": "id,name", "data_title_field": "name", "data_record_path": "",
            "data_index": '{"compression":"gzip","delimiter":"\\t"}'}


@pytest.mark.parametrize("changed", [False, True])
def test_compare_verified_structured_archive_before_index(tmp_path, changed):
    raw = b"id\\tname\\n1\\tApple\\n2\\tBread\\n".replace(b"\\t", b"\t").replace(b"\\n", b"\n")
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
