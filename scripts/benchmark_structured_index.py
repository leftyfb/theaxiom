#!/usr/bin/env python3
"""Isolated, reproducible synthetic structured-index benchmark; no network."""
import argparse
from contextlib import contextmanager
import gzip
import hashlib
import json
import os
import platform
from pathlib import Path
import random
import resource
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time

from theaxiom import pdf_source, storage, structured_index as index, structured_index_store as store

FIELDS = ("code", "name", "brand", "ingredients", "categories")
CONFIGS = ((500, 32768, 4096), (500, 32768, 8192), (500, 32768, 16384), (500, 32768, 32768))


def generate(path, rows):
    rng = random.Random(318)
    words = ("apple", "bread", "rice", "milk", "salt", "wheat", "olive", "tomato",
             "vanilla", "oats", "lemon", "beans", "cocoa", "sugar", "pepper")
    with path.open("wb") as file, gzip.GzipFile(fileobj=file, mode="wb", mtime=0) as raw:
        raw.write(("\t".join(FIELDS) + "\n").encode())
        for n in range(rows):
            ingredients = ", ".join(rng.choices(words, k=12 + n % 40))
            line = (f"{n:013d}", f"{words[n % len(words)]} product {n}",
                    f"brand {n % 1207}", ingredients, f"category {n % 197}")
            raw.write(("\t".join(line) + "\n").encode())


def worker(archive, dest, batch, cache, page_size, *, guarded=False, fts_layout="stored"):
    frequency_hints = fts_layout == "stored-compact"
    index.BATCH_ROWS, index.CACHE_KIB, index.PAGE_SIZE = batch, cache, page_size
    timings = {}
    projection = dict(columns=FIELDS, title="name", delimiter="\t", compression="gzip")
    # All paths belong to this benchmark's disposable per-run directory.
    # Guarded mode exercises the managed index writer with real filesystem
    # checks, not the application's configured storage or publication ledger.
    fd = os.open(dest.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        mount_id = pdf_source._mount_id(fd)
        mount = storage._covering(dest.parent, storage.read_mounts())
        reserve = 256 * 1024**2
        def check_mount():
            current = storage._covering(dest.parent, storage.read_mounts())
            if current != mount or current["id"] != mount_id or current["read_only"]:
                raise ValueError("Benchmark scratch mount changed")
        def available():
            cap = os.fstatvfs(fd)
            if cap.f_flag & os.ST_RDONLY:
                raise ValueError("Benchmark scratch is read-only")
            return cap.f_bavail * cap.f_frsize - reserve
        check_mount()
        if available() < 2 * 1024**3:
            raise ValueError("Benchmark needs at least 2 GiB above scratch reserve")
        if guarded:
            if fts_layout not in ("stored", "stored-compact"):
                raise ValueError("Unsupported managed scratch layout")
            with archive.open("rb") as source:
                digest = hashlib.file_digest(source, "sha256").hexdigest()
            start = time.monotonic()
            with archive.open("rb") as source:
                rows = store.prepare(source, fd, mount_id, "benchmark", digest, projection,
                                     available=available, check_mount=check_mount, timings=timings, fts_layout=fts_layout,
                                     frequency_hints=frequency_hints)
            elapsed = time.monotonic() - start
            dest = dest.parent / store.DIRECTORY / index.index_filename(
                "benchmark", digest, index.import_digest(**projection))
        else:
            start = time.monotonic()
            with archive.open("rb") as source:
                rows = index.build_index(source, dest, **projection,
                                         index_limit=min(available(), index.MAX_INDEX_BYTES), timings=timings,
                                         fts_layout=fts_layout, frequency_hints=frequency_hints)
            elapsed = time.monotonic() - start
    finally:
        os.close(fd)
    usage = resource.getrusage(resource.RUSAGE_SELF)
    with index.open_index(dest) as db:
        signature, query_seconds, selective_seconds = verify_queries(db, rows, fts_layout)
        pattern_seconds = {}
        frequency_seconds = {}
        if fts_layout == "stored-compact":
            pattern_seconds = compare_pattern_queries(db, rows, signature)
            frequency_seconds = compare_persisted_frequency_queries(db, rows, signature)
    print(json.dumps(dict(batch_rows=batch, cache_kib=cache, page_size=page_size, rows=rows,
                          seconds=round(elapsed, 3), rows_per_second=round(rows / elapsed),
                          cpu_seconds=round(usage.ru_utime + usage.ru_stime, 3),
                          peak_rss_kib=usage.ru_maxrss, index_bytes=dest.stat().st_size,
                          signature=signature, sqlite=sqlite3.sqlite_version,
                          mode="managed" if guarded else "direct", filesystem=mount["type"],
                          fts_layout=fts_layout, query_seconds=query_seconds,
                          selective_query_seconds=selective_seconds, pattern_query_seconds=pattern_seconds, frequency_query_seconds=frequency_seconds, timings={k: round(v, 6) if isinstance(v, float) else v for k, v in timings.items()})))


BENCHMARK_QUERIES = (
    "", "apple", "brand 17", "oa", "zz", "not-a-match", "apple\\nbread",
    "apple product 150", "apple, bread, rice", "apple apple apple",
    "brand 17\n", "category 196", "0000000000001",
    "vanilla, cocoa, pepper, tomato", "category 196\n", "product 499999",
)


def selective_match(query):
    """Benchmark-only sparse conjunction; exact instr still decides matches."""
    tokens = list(dict.fromkeys(query[i:i+3] for i in range(len(query)-2)))
    if len(tokens) > 6:
        # Deterministic spread across the entire phrase, including its end.
        tokens = [tokens[i * (len(tokens)-1) // 5] for i in range(6)]
    return " AND ".join('"' + token.replace('"', '""') + '"' for token in tokens)


def verify_queries(db, rows, layout):
    if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
        raise ValueError("Scratch index integrity failure")
    original = index._compact_match
    def measure():
        results, seconds = [], {}
        for query in BENCHMARK_QUERIES:
            start = time.perf_counter()
            results.extend(index.page(db, query, offset=o, compact_strategy="match") for o in (0, 20, 100))
            seconds[query] = round(time.perf_counter() - start, 6)
        results.extend(index.record(db, n) for n in (1, rows // 2, rows))
        return hashlib.sha256(json.dumps(results, ensure_ascii=False).encode()).hexdigest(), seconds
    signature, seconds = measure()
    selective = {}
    if layout == "stored-compact":
        try:
            index._compact_match = selective_match
            alternative, selective = measure()
            if alternative != signature:
                raise ValueError("Selective trigram query results differ")
        finally:
            index._compact_match = original
    return signature, seconds, selective


def compare_pattern_queries(db, rows, baseline):
    """Compare paired strategies on the same index; alternate cache order."""
    results = {strategy: {} for strategy in ("match", "glob", "like")}
    signatures = {strategy: [] for strategy in results}
    for i, query in enumerate(BENCHMARK_QUERIES):
        strategies = tuple(results)
        strategies = strategies[i % 3:] + strategies[:i % 3]
        for strategy in strategies:
            start = time.perf_counter()
            signatures[strategy].extend(index.page(db, query, offset=o, compact_strategy=strategy)
                                        for o in (0, 20, 100))
            results[strategy][query] = round(time.perf_counter() - start, 6)
    for strategy, samples in signatures.items():
        samples.extend(index.record(db, n) for n in (1, rows // 2, rows))
        if hashlib.sha256(json.dumps(samples, ensure_ascii=False).encode()).hexdigest() != baseline:
            raise ValueError("Pattern query results differ: " + strategy)
    return results


def compare_persisted_frequency_queries(db, rows, baseline):
    results = {"match": {}, "frequency": {}}
    signatures = {strategy: [] for strategy in results}
    for i, query in enumerate(BENCHMARK_QUERIES):
        for strategy in (("match", "frequency") if i % 2 == 0 else ("frequency", "match")):
            start = time.perf_counter()
            signatures[strategy].extend(index.page(db, query, offset=o, compact_strategy=strategy)
                                        for o in (0, 20, 100))
            results[strategy][query] = round(time.perf_counter() - start, 6)
    for samples in signatures.values():
        samples.extend(index.record(db, n) for n in (1, rows // 2, rows))
        if hashlib.sha256(json.dumps(samples, ensure_ascii=False).encode()).hexdigest() != baseline:
            raise ValueError("Persisted frequency query results differ")
    results["catalog_terms"] = db.execute("SELECT count(*) FROM trigram_hints").fetchone()[0]
    return results


def compare_frequency_queries(db, rows, baseline):
    """Benchmark a disposable, in-memory term-frequency catalog.

    The vocab scan is timed separately; no persistent schema or production
    database is changed. Frequencies are hints only, never exclusion criteria.
    A bounded catalog deliberately falls back to full MATCH on unknown terms.
    """
    started = time.perf_counter()
    # An immutable, query-only reader cannot create a temp virtual table.
    # Use a separate private in-memory connection attached read-only.
    uri = db.execute("PRAGMA database_list").fetchone()[2]
    catalog = sqlite3.connect(":memory:")
    try:
        catalog.execute("ATTACH DATABASE ? AS indexed", (Path(uri).absolute().as_uri() + "?mode=ro&immutable=1",))
        catalog.execute("CREATE VIRTUAL TABLE temp.vocab USING fts5vocab(indexed, lookup, row)")
        frequencies = {}
        for term, count in catalog.execute("SELECT term, doc FROM vocab LIMIT 100001"):
            if len(frequencies) >= 100000:
                return {"skipped": "term catalog exceeds 100000 entries"}
            frequencies[term] = count
    finally:
        catalog.close()
    catalog_seconds = time.perf_counter() - started
    original = index._compact_match
    def rare_match(query):
        tokens = list(dict.fromkeys(query[i:i+3] for i in range(len(query)-2)))
        # Tokenizer normalization need not equal Python casefold. Unknown
        # terms are retained in full MATCH, rather than treated as absent.
        if len(tokens) <= 3 or any(token not in frequencies for token in tokens):
            return original(query)
        selected = sorted(tokens, key=lambda token: frequencies[token])[:3]
        return " AND ".join('"' + token.replace('"', '""') + '"' for token in selected)
    result = {"catalog_seconds": round(catalog_seconds, 6),
              "catalog_terms": len(frequencies), "match": {}, "rare": {}}
    signatures = {"match": [], "rare": []}
    try:
        for i, query in enumerate(BENCHMARK_QUERIES):
            for strategy in (("match", "rare") if i % 2 == 0 else ("rare", "match")):
                index._compact_match = rare_match if strategy == "rare" else original
                start = time.perf_counter()
                signatures[strategy].extend(index.page(db, query, offset=o) for o in (0, 20, 100))
                result[strategy][query] = round(time.perf_counter() - start, 6)
        for samples in signatures.values():
            samples.extend(index.record(db, n) for n in (1, rows // 2, rows))
            if hashlib.sha256(json.dumps(samples, ensure_ascii=False).encode()).hexdigest() != baseline:
                raise ValueError("Frequency-selected query results differ")
    finally:
        index._compact_match = original
    return result


COPY_CHUNK = 4 * 1024**2
STORAGE_BUDGET = 512 * 1024**2
STORAGE_RESERVE = 256 * 1024**2


@contextmanager
def scratch(parent):
    """Anchor a new private scratch directory on the original filesystem."""
    parent = Path(parent).absolute()
    if parent.resolve(strict=True) != parent or parent == Path("/"):
        raise ValueError("Scratch parent must be a real non-root directory")
    mount = storage._covering(parent, storage.read_mounts())
    if mount["read_only"]:
        raise ValueError("Scratch mount is read-only")
    with tempfile.TemporaryDirectory(prefix="axiom-storage-bench-", dir=parent) as name:
        path = Path(name)
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            info = os.fstat(fd)
            if (info.st_uid != os.geteuid() or info.st_mode & 0o077
                    or pdf_source._mount_id(fd) != mount["id"]):
                raise ValueError("Unsafe scratch directory")
            def check():
                if (storage._covering(path, storage.read_mounts()) != mount
                        or pdf_source._mount_id(fd) != mount["id"]):
                    raise ValueError("Scratch mount changed")
                current = path.stat(follow_symlinks=False)
                if (current.st_dev, current.st_ino) != (info.st_dev, info.st_ino):
                    raise ValueError("Scratch directory changed")
            def available():
                capacity = os.fstatvfs(fd)
                if capacity.f_flag & os.ST_RDONLY:
                    raise ValueError("Scratch mount is read-only")
                return capacity.f_bavail * capacity.f_frsize - STORAGE_RESERVE
            check()
            if available() < STORAGE_BUDGET:
                raise ValueError("Insufficient scratch capacity above reserve")
            yield path, fd, mount, check, available
        finally:
            os.close(fd)


def copy_verified_index(source, destination, *, check, available, limit=STORAGE_BUDGET):
    """Copy a completed disposable index, sync and independently verify its bytes."""
    digest = hashlib.sha256()
    total = 0
    before = source.stat(follow_symlinks=False)
    if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
            or not 0 < before.st_size <= limit):
        raise ValueError("Invalid scratch index size")
    check()
    if available() < before.st_size:
        raise ValueError("Insufficient scratch capacity")
    fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "wb") as out, source.open("rb") as src:
            while block := src.read(COPY_CHUNK):
                check()
                total += len(block)
                if total > limit or len(block) > available():
                    raise ValueError("Scratch copy exceeds capacity or limit")
                digest.update(block)
                out.write(block)
                out.flush()
            os.fsync(out.fileno())
        check()
        after = source.stat(follow_symlinks=False)
        if ((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns)
                != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns)
                or total != before.st_size):
            raise ValueError("Scratch source changed")
        with destination.open("rb") as copied:
            if hashlib.file_digest(copied, "sha256").hexdigest() != digest.hexdigest():
                raise ValueError("Scratch index copy failed verification")
        check()
        if available() < 0:
            raise ValueError("Scratch reserve exceeded")
        return total
    except BaseException:
        destination.unlink(missing_ok=True)
        raise


def storage_trial(archive, local_parent, remote_parent, *, local_build, rows):
    """Compare managed direct writes with managed local build plus verified copy."""
    projection = dict(columns=FIELDS, title="name", delimiter="\t", compression="gzip")
    with archive.open("rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    name = index.index_filename("benchmark", digest, index.import_digest(**projection))
    with scratch(local_parent) as local, scratch(remote_parent) as remote:
        build = local if local_build else remote
        root, fd, mount, check, available = build
        timings = {}
        start = time.monotonic()
        with archive.open("rb") as file:
            count = store.prepare(file, fd, mount["id"], "benchmark", digest, projection,
                                  available=lambda: min(available(), STORAGE_BUDGET),
                                  check_mount=check, timings=timings, fts_layout="stored")
        build_seconds = time.monotonic() - start
        result = root / store.DIRECTORY / name
        copy_seconds = 0.0
        if local_build:
            target = remote[0] / "copied.sqlite"
            start_copy = time.monotonic()
            copy_verified_index(result, target, check=remote[3], available=remote[4])
            os.fsync(remote[1])
            copy_seconds = time.monotonic() - start_copy
            result = target
        elapsed = time.monotonic() - start
        with index.open_index(result, expected_binding=(digest, index.import_digest(**projection))) as db:
            if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise ValueError("Scratch index integrity failure")
            samples = [index.page(db, query, offset=o)
                       for query in ("", "apple", "brand 17", "oa", "zz", "not-a-match")
                       for o in (0, 20, 100)]
            samples.extend(index.record(db, n) for n in (1, rows // 2, rows))
        if count != rows:
            raise ValueError("Scratch index row count differs")
        return dict(mode="local-copy" if local_build else "direct",
                    rows=count, seconds=round(elapsed, 3),
                    build_seconds=round(build_seconds, 3), copy_seconds=round(copy_seconds, 3),
                    rows_per_second=round(count / elapsed), index_bytes=result.stat().st_size,
                    signature=hashlib.sha256(json.dumps(samples, ensure_ascii=False).encode()).hexdigest(),
                    build_filesystem=mount["type"], target_filesystem=remote[2]["type"],
                    timings={k: round(v, 6) if isinstance(v, float) else v for k, v in timings.items()})


def compare_storage(local_parent, remote_parent, rows, repeats):
    """Require a real local/NFS pair. No fallback to a different filesystem."""
    if not 100 <= rows <= 100000 or not 1 <= repeats <= 2:
        raise ValueError("Storage comparison limited to 100–100000 rows and 1–2 repetitions")
    local_parent, remote_parent = Path(local_parent).absolute(), Path(remote_parent).absolute()
    mounts = storage.read_mounts()
    local = storage._covering(local_parent, mounts)
    remote = storage._covering(remote_parent, mounts)
    if (local["type"] not in storage.LOCAL_FILESYSTEMS - {"tmpfs"}
            or remote["type"] not in storage.NETWORK_FILESYSTEMS
            or local["id"] == remote["id"]):
        raise ValueError("Expected distinct local disk and NFS scratch filesystems")
    baseline = None
    with scratch(remote_parent) as remote_fixture:
        archive = remote_fixture[0] / "fixture.tsv.gz"
        generate(archive, rows)
        print(json.dumps(dict(rows=rows, architecture=platform.machine(),
                              python=sys.version.split()[0], sqlite=sqlite3.sqlite_version,
                              archive_bytes=archive.stat().st_size)), flush=True)
        for repeat in range(repeats):
            for local_build in ((False, True) if repeat % 2 == 0 else (True, False)):
                remote_fixture[3]()
                result = storage_trial(archive, local_parent, remote_parent, local_build=local_build, rows=rows)
                if baseline is None:
                    baseline = (result["signature"], result["index_bytes"])
                if (result["signature"], result["index_bytes"]) != baseline:
                    raise ValueError("Scratch storage comparison produced different index results")
                print(json.dumps(dict(repeat=repeat+1, **result)), flush=True)


def managed_fts_trial(archive, remote_parent, *, layout, rows):
    """Isolated managed writer, same reserve/checks as the storage comparison."""
    if layout not in ("stored", "stored-compact"):
        raise ValueError("Unsupported managed benchmark layout")
    projection = dict(columns=FIELDS, title="name", delimiter="\t", compression="gzip")
    with archive.open("rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    projection_digest = index.import_digest(**projection)
    name = index.index_filename("benchmark", digest, projection_digest)
    with scratch(remote_parent) as (root, fd, mount, check, available):
        timings = {}
        start = time.monotonic()
        with archive.open("rb") as file:
            count = store.prepare(file, fd, mount["id"], "benchmark", digest, projection,
                                  available=lambda: min(available(), STORAGE_BUDGET),
                                  check_mount=check, timings=timings, fts_layout=layout,
                                  frequency_hints=layout == "stored-compact")
        elapsed = time.monotonic() - start
        result = root / store.DIRECTORY / name
        with index.open_index(result, expected_binding=(digest, projection_digest)) as db:
            signature, queries, _ = verify_queries(db, count, layout)
            selective = {}
            if layout == "stored-compact":
                paired = compare_persisted_frequency_queries(db, count, signature)
                queries, selective = paired["match"], paired["frequency"]
        # The fixed AC report schema uses finalize_seconds (which already
        # includes hint construction); do not introduce new timing keys.
        timings.pop("frequency_hint_seconds", None)
        if count != rows:
            raise ValueError("Scratch index row count differs")
        check()
        return dict(layout=layout, rows=count, seconds=round(elapsed, 3),
                    rows_per_second=round(count / elapsed), index_bytes=result.stat().st_size,
                    signature=signature, filesystem=mount["type"],
                    query_seconds=queries, selective_query_seconds=selective,
                    timings={k: round(v, 6) if isinstance(v, float) else v for k, v in timings.items()})


def compare_managed_fts(remote_parent, rows, repeats):
    if not 100 <= rows <= 100000 or not 1 <= repeats <= 2:
        raise ValueError("Managed FTS comparison limited to 100–100000 rows and 1–2 repetitions")
    remote_parent = Path(remote_parent).absolute()
    if storage._covering(remote_parent, storage.read_mounts())["type"] not in storage.NETWORK_FILESYSTEMS:
        raise ValueError("Expected configured network scratch")
    baseline = None
    with scratch(remote_parent) as fixture:
        archive = fixture[0] / "fixture.tsv.gz"
        generate(archive, rows)
        print(json.dumps(dict(rows=rows, architecture=platform.machine(),
                              python=sys.version.split()[0], sqlite=sqlite3.sqlite_version,
                              archive_bytes=archive.stat().st_size)), flush=True)
        for repeat in range(repeats):
            for layout in (("stored", "stored-compact") if repeat % 2 == 0 else ("stored-compact", "stored")):
                fixture[3]()
                result = managed_fts_trial(archive, remote_parent, layout=layout, rows=rows)
                if baseline is None:
                    baseline = result["signature"]
                if result["signature"] != baseline:
                    raise ValueError("Managed FTS query results differ")
                print(json.dumps(dict(repeat=repeat+1, **result)), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=Path(tempfile.gettempdir()))
    parser.add_argument("--rows", type=int, default=100000)
    parser.add_argument("--repeats", type=int, default=2)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--profile", action="store_true", help="Compare direct and managed writer at baseline settings")
    modes.add_argument("--fts", action="store_true", help="Compare stored and contentless FTS layouts on scratch")
    modes.add_argument("--fts-compact", action="store_true", help="Compare stored full and compact trigram postings on scratch")
    modes.add_argument("--compare-storage", action="store_true", help="Compare direct NFS indexing with local build plus verified copy")
    parser.add_argument("--local-directory", type=Path)
    parser.add_argument("--network-directory", type=Path)
    parser.add_argument("--fts-layout", choices=("stored", "contentless", "stored-compact"), default="stored", help=argparse.SUPPRESS)
    parser.add_argument("--guarded", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--worker", nargs=5, metavar=("ARCHIVE", "DEST", "BATCH", "CACHE", "PAGE_SIZE"))
    args = parser.parse_args()
    if args.worker:
        archive, dest, batch, cache, page_size = args.worker
        worker(Path(archive), Path(dest), int(batch), int(cache), int(page_size), guarded=args.guarded,
               fts_layout=args.fts_layout)
        return
    if args.compare_storage:
        if not args.local_directory or not args.network_directory:
            parser.error("Storage comparison requires explicit local and network scratch directories")
        compare_storage(args.local_directory, args.network_directory, args.rows, args.repeats)
        return
    if args.local_directory or args.network_directory:
        parser.error("Storage directories require --compare-storage")
    if not 100 <= args.rows <= 1000000 or not 1 <= args.repeats <= 3:
        parser.error("rows must be 100–1000000 and repeats 1–3")
    args.directory = args.directory.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="axiom-index-benchmark-", dir=args.directory) as tmp:
        root = Path(tmp)
        archive = root / "fixture.tsv.gz"
        generate(archive, args.rows)
        print(json.dumps(dict(rows=args.rows, archive_bytes=archive.stat().st_size,
                              directory=str(args.directory), python=sys.version.split()[0],
                              cpu_count=os.cpu_count(), architecture=platform.machine())), flush=True)
        baseline = None
        for repeat in range(args.repeats):
            # Reverse order on alternate runs to reduce warm-cache order bias.
            if args.fts:
                configs = [(500, 32768, 4096, False, layout) for layout in ("stored", "contentless")]
            elif args.fts_compact:
                configs = [(500, 32768, 4096, True, layout) for layout in ("stored", "stored-compact")]
            elif args.profile:
                configs = [(500, 32768, 4096, guarded, "stored") for guarded in (False, True)]
            else:
                configs = [(*config, False, "stored") for config in CONFIGS]
            for batch, cache, page_size, guarded, layout in (configs if repeat % 2 == 0 else reversed(configs)):
                with tempfile.TemporaryDirectory(prefix="run-", dir=root) as run:
                    dest = Path(run) / "index.sqlite"
                    result = json.loads(subprocess.check_output(
                        [sys.executable, __file__, "--worker", str(archive), str(dest),
                         str(batch), str(cache), str(page_size), "--fts-layout", layout]
                        + (["--guarded"] if guarded else []), text=True))
                if baseline is None:
                    baseline = result["signature"]
                if result["signature"] != baseline or result["rows"] != args.rows:
                    raise RuntimeError("Index query results differ from baseline")
                print(json.dumps(dict(repeat=repeat + 1, **result)), flush=True)


if __name__ == "__main__":
    main()
