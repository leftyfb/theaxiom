#!/usr/bin/env python3
"""Isolated, reproducible synthetic structured-index benchmark; no network."""
import argparse
import gzip
import hashlib
import json
import os
import platform
from pathlib import Path
import random
import resource
import sqlite3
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
    with path.open("wb") as file, gzip.GzipFile(fileobj=file, mtime=0) as raw:
        raw.write(("\t".join(FIELDS) + "\n").encode())
        for n in range(rows):
            ingredients = ", ".join(rng.choices(words, k=12 + n % 40))
            line = (f"{n:013d}", f"{words[n % len(words)]} product {n}",
                    f"brand {n % 1207}", ingredients, f"category {n % 197}")
            raw.write(("\t".join(line) + "\n").encode())


def worker(archive, dest, batch, cache, page_size, *, guarded=False, fts_layout="stored"):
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
            if fts_layout != "stored":
                raise ValueError("Experimental layout is restricted to direct scratch builds")
            with archive.open("rb") as source:
                digest = hashlib.file_digest(source, "sha256").hexdigest()
            start = time.monotonic()
            with archive.open("rb") as source:
                rows = store.prepare(source, fd, mount_id, "benchmark", digest, projection,
                                     available=available, check_mount=check_mount, timings=timings)
            elapsed = time.monotonic() - start
            dest = dest.parent / store.DIRECTORY / index.index_filename(
                "benchmark", digest, index.import_digest(**projection))
        else:
            start = time.monotonic()
            with archive.open("rb") as source:
                rows = index.build_index(source, dest, **projection,
                                         index_limit=min(available(), index.MAX_INDEX_BYTES), timings=timings,
                                         fts_layout=fts_layout)
            elapsed = time.monotonic() - start
    finally:
        os.close(fd)
    usage = resource.getrusage(resource.RUSAGE_SELF)
    with index.open_index(dest) as db:
        samples, query_seconds = [], {}
        for query in ("", "apple", "brand 17", "oa", "zz", "not-a-match", "apple\\nbread"):
            start_query = time.perf_counter()
            samples.extend(index.page(db, query, offset=o) for o in (0, 20, 100))
            query_seconds[query] = round(time.perf_counter() - start_query, 6)
        samples.extend(index.record(db, n) for n in (1, rows // 2, rows))
        signature = hashlib.sha256(json.dumps(samples, ensure_ascii=False).encode()).hexdigest()
        integrity = db.execute("PRAGMA quick_check").fetchone()[0]
    if integrity != "ok":
        raise RuntimeError("Index integrity check failed")
    print(json.dumps(dict(batch_rows=batch, cache_kib=cache, page_size=page_size, rows=rows,
                          seconds=round(elapsed, 3), rows_per_second=round(rows / elapsed),
                          cpu_seconds=round(usage.ru_utime + usage.ru_stime, 3),
                          peak_rss_kib=usage.ru_maxrss, index_bytes=dest.stat().st_size,
                          signature=signature, sqlite=sqlite3.sqlite_version,
                          mode="managed" if guarded else "direct", filesystem=mount["type"],
                          fts_layout=fts_layout, query_seconds=query_seconds,
                          timings={k: round(v, 6) if isinstance(v, float) else v for k, v in timings.items()})))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=Path(tempfile.gettempdir()))
    parser.add_argument("--rows", type=int, default=100000)
    parser.add_argument("--repeats", type=int, default=2)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--profile", action="store_true", help="Compare direct and managed writer at baseline settings")
    modes.add_argument("--fts", action="store_true", help="Compare stored and contentless FTS layouts on scratch")
    parser.add_argument("--fts-layout", choices=("stored", "contentless"), default="stored", help=argparse.SUPPRESS)
    parser.add_argument("--guarded", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--worker", nargs=5, metavar=("ARCHIVE", "DEST", "BATCH", "CACHE", "PAGE_SIZE"))
    args = parser.parse_args()
    if args.worker:
        archive, dest, batch, cache, page_size = args.worker
        worker(Path(archive), Path(dest), int(batch), int(cache), int(page_size), guarded=args.guarded,
               fts_layout=args.fts_layout)
        return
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
