#!/usr/bin/env python3
"""Isolated, reproducible synthetic structured-index benchmark; no network."""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import random
import resource
import sqlite3
import subprocess
import sys
import tempfile
import time

from theaxiom import structured_index as index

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


def worker(archive, dest, batch, cache, page_size):
    index.BATCH_ROWS, index.CACHE_KIB, index.PAGE_SIZE = batch, cache, page_size
    start = time.monotonic()
    with archive.open("rb") as source:
        rows = index.build_index(source, dest, columns=FIELDS, title="name",
                                 delimiter="\t", compression="gzip")
    elapsed = time.monotonic() - start
    usage = resource.getrusage(resource.RUSAGE_SELF)
    with index.open_index(dest) as db:
        samples = [index.page(db, q, offset=o) for q in ("", "apple", "brand 17", "oa")
                   for o in (0, 20, 100)]
        samples.extend(index.record(db, n) for n in (1, rows // 2, rows))
        signature = hashlib.sha256(json.dumps(samples, ensure_ascii=False).encode()).hexdigest()
        integrity = db.execute("PRAGMA quick_check").fetchone()[0]
    if integrity != "ok":
        raise RuntimeError("Index integrity check failed")
    print(json.dumps(dict(batch_rows=batch, cache_kib=cache, page_size=page_size, rows=rows,
                          seconds=round(elapsed, 3), rows_per_second=round(rows / elapsed),
                          cpu_seconds=round(usage.ru_utime + usage.ru_stime, 3),
                          peak_rss_kib=usage.ru_maxrss, index_bytes=dest.stat().st_size,
                          signature=signature, sqlite=sqlite3.sqlite_version)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=Path(tempfile.gettempdir()))
    parser.add_argument("--rows", type=int, default=100000)
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--worker", nargs=5, metavar=("ARCHIVE", "DEST", "BATCH", "CACHE", "PAGE_SIZE"))
    args = parser.parse_args()
    if args.worker:
        archive, dest, batch, cache, page_size = args.worker
        worker(Path(archive), Path(dest), int(batch), int(cache), int(page_size))
        return
    if not 100 <= args.rows <= 1000000 or not 1 <= args.repeats <= 3:
        parser.error("rows must be 100–1000000 and repeats 1–3")
    with tempfile.TemporaryDirectory(prefix="axiom-index-benchmark-", dir=args.directory) as tmp:
        root = Path(tmp)
        archive = root / "fixture.tsv.gz"
        generate(archive, args.rows)
        print(json.dumps(dict(rows=args.rows, archive_bytes=archive.stat().st_size,
                              directory=str(args.directory), python=sys.version.split()[0],
                              cpu_count=os.cpu_count())), flush=True)
        baseline = None
        for repeat in range(args.repeats):
            # Reverse order on alternate runs to reduce warm-cache order bias.
            configs = CONFIGS if repeat % 2 == 0 else reversed(CONFIGS)
            for batch, cache, page_size in configs:
                dest = root / "index.sqlite"
                result = json.loads(subprocess.check_output(
                    [sys.executable, __file__, "--worker", str(archive), str(dest),
                     str(batch), str(cache), str(page_size)], text=True))
                dest.unlink()
                if baseline is None:
                    baseline = result["signature"]
                if result["signature"] != baseline or result["rows"] != args.rows:
                    raise RuntimeError("Index query results differ from baseline")
                print(json.dumps(dict(repeat=repeat + 1, **result)), flush=True)


if __name__ == "__main__":
    main()
