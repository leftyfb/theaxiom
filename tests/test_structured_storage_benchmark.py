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



def test_managed_fts_trial_equivalence(tmp_path, monkeypatch):
    monkeypatch.setattr(bench, "STORAGE_BUDGET", 8 * 1024**2)
    monkeypatch.setattr(bench, "STORAGE_RESERVE", 0)
    archive = tmp_path / "fixture.tsv.gz"
    remote = tmp_path / "remote"
    remote.mkdir()
    bench.generate(archive, 100)
    full = bench.managed_fts_trial(archive, remote, layout="stored", rows=100)
    compact = bench.managed_fts_trial(archive, remote, layout="stored-compact", rows=100)
    assert full["signature"] == compact["signature"]
    assert full["query_seconds"].keys() == compact["selective_query_seconds"].keys()
    assert full["selective_query_seconds"] == {}
    assert "frequency_hint_seconds" not in compact["timings"]
    assert compact["timings"]["finalize_seconds"] >= 0
    assert not list(remote.iterdir())


def test_selective_trigrams_are_bounded_and_literal():
    for query in ('abc"def ghi jkl mno pqr stu', "aaaaaa", "😀🍎🌾XYZabc"):
        expression = bench.selective_match(query)
        assert len(expression.split(" AND ")) <= 6
        assert expression.startswith('"')
    assert bench.selective_match("aaa") == '"aaa"'



def test_frequency_query_benchmark_matches_baseline(tmp_path):
    archive = tmp_path / "fixture.tsv.gz"
    dest = tmp_path / "compact.sqlite"
    bench.generate(archive, 100)
    with archive.open("rb") as source:
        rows = bench.index.build_index(source, dest, columns=bench.FIELDS, title="name",
                                       delimiter="\t", compression="gzip", fts_layout="stored-compact")
    with bench.index.open_index(dest) as db:
        signature, _, _ = bench.verify_queries(db, rows, "stored-compact")
        result = bench.compare_frequency_queries(db, rows, signature)
        assert result["catalog_terms"] > 0
        assert result["catalog_seconds"] >= 0
        assert result["match"].keys() == result["rare"].keys() == set(bench.BENCHMARK_QUERIES)
