"""Disposable storage benchmark fixtures; no network or production paths."""
import importlib.util
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "benchmark_structured_index", Path(__file__).resolve().parents[1] / "scripts/benchmark_structured_index.py")
bench = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bench)


def test_copy_verified_index_and_reserve(tmp_path):
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.write_bytes(b"synthetic index" * 10)
    assert bench.copy_verified_index(source, target, check=lambda: None,
                                     available=lambda: 1024) == source.stat().st_size
    assert target.read_bytes() == source.read_bytes()
    with pytest.raises(FileExistsError):
        bench.copy_verified_index(source, target, check=lambda: None, available=lambda: 1024)
    assert target.read_bytes() == source.read_bytes()
    target.unlink()
    values = iter([1024, 0])
    with pytest.raises(ValueError, match="capacity"):
        bench.copy_verified_index(source, target, check=lambda: None, available=lambda: next(values))
    assert not target.exists()
    assert source.exists()


def test_storage_comparison_rejects_same_filesystem(tmp_path):
    with pytest.raises(ValueError, match="distinct local disk and NFS"):
        bench.compare_storage(tmp_path, tmp_path, 100, 1)
    assert not list(tmp_path.iterdir())


def test_storage_trial_local_copy_matches_direct(tmp_path, monkeypatch):
    monkeypatch.setattr(bench, "STORAGE_BUDGET", 8 * 1024**2)
    monkeypatch.setattr(bench, "STORAGE_RESERVE", 0)
    local, remote = tmp_path / "local", tmp_path / "remote"
    local.mkdir()
    remote.mkdir()
    archive = tmp_path / "fixture.tsv.gz"
    bench.generate(archive, 100)
    direct = bench.storage_trial(archive, local, remote, local_build=False, rows=100)
    copied = bench.storage_trial(archive, local, remote, local_build=True, rows=100)
    assert direct["signature"] == copied["signature"]
    assert direct["index_bytes"] == copied["index_bytes"]
    assert copied["copy_seconds"] >= 0
    assert not list(local.iterdir())
    assert not list(remote.iterdir())
