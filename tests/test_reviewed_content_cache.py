"""Exact checked content remains reviewable even if the upstream changes."""
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO

import pytest

from theaxiom import reviewed_content_cache as cache, storage_settings, structured_update_discovery as discovery, zim_source
from test_zim_source import disk  # noqa: F401


URL = "https://example.org/data.csv"
OLD = b"id,name\n1,Old\n"
CHECKED = b"id,name\n1,New\n"
LATER = b"id,name\n1,Changed again\n"


@pytest.fixture
def cache_path(tmp_path, monkeypatch):
    monkeypatch.setattr(storage_settings, "SETTINGS_PATH", tmp_path / "settings.json")


def test_exact_source_origin_digest_size_and_expiry(cache_path, monkeypatch):
    digest = sha256(CHECKED).hexdigest()
    assert cache.store("dataset", URL, CHECKED)
    with cache.open_snapshot("dataset", URL, digest, len(CHECKED)) as stream:
        assert stream.read() == CHECKED
    assert cache.open_snapshot("other", URL, digest, len(CHECKED)) is None
    assert cache.open_snapshot("dataset", URL + "?other", digest, len(CHECKED)) is None
    assert cache.open_snapshot("dataset", URL, sha256(LATER).hexdigest(), len(CHECKED)) is None
    assert cache.open_snapshot("dataset", URL, digest, len(CHECKED) + 1) is None
    path = storage_settings.SETTINGS_PATH.with_name("reviewed-content-cache") / "dataset.snapshot"
    path.write_bytes(cache._origin(URL) + OLD)
    assert cache.open_snapshot("dataset", URL, digest, len(CHECKED)) is None
    assert cache.store("dataset", URL, CHECKED)
    monkeypatch.setattr(cache.time, "time", lambda: path.stat().st_mtime + cache.MAX_AGE + 1)
    assert cache.open_snapshot("dataset", URL, digest, len(CHECKED)) is None


@pytest.mark.parametrize("persist", [False, True])
def test_check_captures_only_persisted_changed_representation(cache_path, monkeypatch, persist):
    config = {"format": "csv", "source_url": URL, "update_method": "content", "update_policy": "notify"}
    row = {"source_id": "dataset", "configuration": config}
    job = {"state": "completed", "verified": True, "configuration": config,
           "artifact": {"sha256": sha256(OLD).hexdigest(), "bytes": len(OLD)}}
    monkeypatch.setattr(discovery.zim_jobs, "read", lambda sid: job)
    monkeypatch.setattr(discovery.zim_jobs, "read_candidate", lambda sid: None)
    monkeypatch.setattr(discovery.zim_jobs, "matches", lambda *args: True)
    monkeypatch.setattr(discovery.zim_jobs, "installed", lambda *args: job["artifact"])

    @contextmanager
    def fetch(*args, **kwargs):
        yield BytesIO(CHECKED)

    monkeypatch.setattr(discovery.pdf_transport, "open_pdf", fetch)
    result = discovery.check_installed_structured(row, persist=persist)
    assert result["candidate_sha256"] == sha256(CHECKED).hexdigest()
    assert result["candidate_bytes"] == len(CHECKED)
    stream = cache.open_snapshot("dataset", URL, result["candidate_sha256"], len(CHECKED))
    assert (stream is not None) == persist
    if stream:
        with stream:
            assert stream.read() == CHECKED


@pytest.mark.parametrize("later", [CHECKED, LATER])
def test_replacement_uses_checked_bytes_without_second_request(disk, monkeypatch, later):  # noqa: F811
    config = {"format": "csv", "source_url": URL, "data_columns": "id,name", "data_title_field": "name",
              "expected_size_bytes": str(len(CHECKED)), "sha256": sha256(CHECKED).hexdigest()}
    assert cache.store("dataset", URL, CHECKED)
    calls = []

    @contextmanager
    def fetch(*args, **kwargs):
        calls.append(args)
        stream = BytesIO(later)
        stream.total_size = len(later)
        stream.etag = stream.last_modified = None
        yield stream

    monkeypatch.setattr(zim_source.pdf_transport, "open_pdf", fetch)
    artifact = zim_source.download_resumable("dataset", config, staging_id="dataset-candidate")
    assert calls == []
    assert artifact["sha256"] == config["sha256"]
    assert (disk / "library/csv" / artifact["filename"]).read_bytes() == CHECKED


def test_missing_cache_does_not_accept_unreviewed_response(disk, monkeypatch):  # noqa: F811
    config = {"format": "csv", "source_url": URL, "data_columns": "id,name", "data_title_field": "name",
              "expected_size_bytes": str(len(CHECKED)), "sha256": sha256(CHECKED).hexdigest()}

    @contextmanager
    def fetch(*args, **kwargs):
        stream = BytesIO(LATER)
        stream.total_size = len(LATER)
        stream.etag = stream.last_modified = None
        yield stream

    monkeypatch.setattr(zim_source.pdf_transport, "open_pdf", fetch)
    with pytest.raises(ValueError, match="size changed"):
        zim_source.download_resumable("dataset", config, staging_id="dataset-candidate")
    assert not list((disk / "library/csv").iterdir())
