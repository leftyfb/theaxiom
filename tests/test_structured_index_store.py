"""Managed index lifecycle fixtures without network or production storage."""
import gzip
import io
import os

import pytest

from theaxiom import pdf_source, structured_index, structured_index_store as store


PROJECTION = {"columns": ("id", "name"), "title": "name", "compression": "gzip"}
DIGEST = "a" * 64


def prepare(tmp_path, *, available=lambda: 32 * 1024**2, stopped=lambda: False,
            projection=PROJECTION, timings=None, **options):
    fd = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        return store.prepare(io.BytesIO(gzip.compress(b"id,name\n1,Apple\n2,Bread\n")),
            fd, pdf_source._mount_id(fd), "dataset", DIGEST, projection,
            available=available, check_mount=lambda: None, stopped=stopped, timings=timings, **options)
    finally:
        os.close(fd)


def test_managed_index_reuse_and_exact_edition(tmp_path):
    assert prepare(tmp_path) == 2
    root = tmp_path / store.DIRECTORY
    name = structured_index.index_filename("dataset", DIGEST,
                                             structured_index.import_digest(**PROJECTION))
    index = root / name
    assert index.is_file()
    before = index.stat()
    assert prepare(tmp_path) == 2
    assert index.stat().st_ino == before.st_ino
    fd = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        mount = pdf_source._mount_id(fd)
        with store.open_installed(fd, mount, "dataset", DIGEST, PROJECTION) as db:
            assert structured_index.page(db, "bread")[0] == [(2, ("2", "Bread"))]
        with pytest.raises(FileNotFoundError):
            with store.open_installed(fd, mount, "dataset", "b" * 64, PROJECTION):
                pytest.fail("Wrong edition served")
        with pytest.raises(FileNotFoundError):
            with store.open_installed(fd, mount, "dataset", DIGEST,
                                      dict(PROJECTION, title="id")):
                pytest.fail("Wrong projection served")
    finally:
        os.close(fd)
    assert list(root.iterdir()) == [index]


def test_insufficient_capacity_and_cancel_never_install(tmp_path):
    with pytest.raises(ValueError, match="Insufficient storage"):
        prepare(tmp_path, available=lambda: 4096)
    assert not list((tmp_path / store.DIRECTORY).iterdir())
    with pytest.raises(structured_index.Cancelled):
        prepare(tmp_path, stopped=lambda: True)
    assert not list((tmp_path / store.DIRECTORY).iterdir())


def test_unsafe_index_directory_refused(tmp_path):
    target = tmp_path / "external"
    target.mkdir()
    (tmp_path / store.DIRECTORY).symlink_to(target, target_is_directory=True)
    with pytest.raises(OSError):
        prepare(tmp_path)
    assert not list(target.iterdir())


def test_index_reserve_exhaustion_cleans_staged_file(tmp_path):
    values = iter([32 * 1024**2, -1])
    with pytest.raises(ValueError, match="storage reserve"):
        prepare(tmp_path, available=lambda: next(values))
    assert not list((tmp_path / store.DIRECTORY).iterdir())



def test_remove_exact_index_and_repeated_cleanup_is_safe(tmp_path):
    assert prepare(tmp_path) == 2
    fd = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        mount = pdf_source._mount_id(fd)
        assert not store.remove(fd, mount, "dataset", "b" * 64, PROJECTION)
        assert not store.remove(fd, mount, "dataset", DIGEST, dict(PROJECTION, title="id"))
        with store.open_installed(fd, mount, "dataset", DIGEST, PROJECTION) as db:
            assert structured_index.metadata(db)["count"] == 2
        assert store.remove(fd, mount, "dataset", DIGEST, PROJECTION)
        assert not store.remove(fd, mount, "dataset", DIGEST, PROJECTION)
    finally:
        os.close(fd)
    assert list((tmp_path / store.DIRECTORY).iterdir()) == []


def test_index_timing_reports_actual_storage_guard_calls(tmp_path, caplog):
    import logging
    calls = []
    timings = {}
    with caplog.at_level(logging.INFO, logger=store.__name__):
        assert prepare(tmp_path, available=lambda: calls.append(1) or 32 * 1024**2,
                       timings=timings) == 2
    assert timings["rows"] == 2
    assert timings["primary_batches"] == 1
    assert timings["capacity_checks"] == len(calls)
    assert timings["mount_checks"] > 0
    assert timings["index_bytes"] > 0
    for key in ("read_project_seconds", "records_insert_seconds", "fts_insert_seconds",
                "progress_seconds", "finalize_seconds", "sync_seconds", "mount_check_seconds",
                "capacity_check_seconds", "retain_seconds"):
        assert 0 <= timings[key] <= timings["total_seconds"]
    assert "structured_index_timing" in caplog.text
    assert "Apple" not in caplog.text
    assert "Bread" not in caplog.text



def test_new_managed_index_defaults_to_compact_with_frequency_hints(tmp_path):
    assert prepare(tmp_path) == 2
    fd = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        with store.open_installed(fd, pdf_source._mount_id(fd), "dataset", DIGEST, PROJECTION) as db:
            assert db.execute("SELECT value FROM metadata WHERE key='fts_layout'").fetchone() == ("stored-compact",)
            assert db.execute("SELECT count(*) FROM trigram_hints").fetchone()[0] > 0
            assert structured_index.page(db, "apple")[0] == [(1, ("1", "Apple"))]
            assert structured_index.page(db, "bread")[0] == [(2, ("2", "Bread"))]
    finally:
        os.close(fd)


def test_existing_full_index_is_reused_after_default_change(tmp_path):
    assert prepare(tmp_path, fts_layout="stored") == 2
    path, = (tmp_path / store.DIRECTORY).iterdir()
    before = path.stat()
    assert prepare(tmp_path) == 2
    assert path.stat().st_ino == before.st_ino
    assert path.stat().st_mtime_ns == before.st_mtime_ns
    fd = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        with store.open_installed(fd, pdf_source._mount_id(fd), "dataset", DIGEST, PROJECTION) as db:
            assert db.execute("SELECT value FROM metadata WHERE key='fts_layout'").fetchone() == ("stored",)
            assert structured_index.page(db, "apple")[0] == [(1, ("1", "Apple"))]
    finally:
        os.close(fd)
