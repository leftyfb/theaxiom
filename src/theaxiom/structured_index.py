"""Streaming delimited-data index builder for trusted, staged local archives.

This is the storage primitive for large offline structured sources. It never
downloads or publishes content. The lifecycle owner supplies a new private
staging path and must bind the finished index to the verified archive digest
and configuration before making it available to readers.
"""
from contextlib import contextmanager
import csv
import gzip
import io
import json
import os
from pathlib import Path
import sqlite3
import time
import zipfile

MAX_ARCHIVE_BYTES = 8 * 1024**3
MAX_EXPANDED_BYTES = 64 * 1024**3
MAX_INDEX_BYTES = 64 * 1024**3
MAX_ROWS = 50_000_000
MAX_COLUMNS = 48
MAX_HEADER_COLUMNS = 1024
MAX_CELL_CHARS = 65_536
MAX_ROW_CHARS = 262_144
MAX_ZIP_ENTRIES = 4096
BATCH_ROWS = 500
SCHEMA_VERSION = 1


class Cancelled(Exception):
    """Index preparation was cancelled before completion."""


class _BoundedStream(io.RawIOBase):
    def __init__(self, stream, limit, stop):
        self.stream = stream
        self.limit = limit
        self.stop = stop
        self.count = 0

    def readable(self):
        return True

    def readinto(self, buffer):
        if self.stop():
            raise Cancelled("Index preparation cancelled")
        data = self.stream.read(min(len(buffer), self.limit - self.count + 1))
        self.count += len(data)
        if self.count > self.limit:
            raise ValueError("Expanded dataset exceeds configured limit")
        buffer[:len(data)] = data
        return len(data)


@contextmanager
def _text_stream(archive, *, compression, member, expanded_limit, stop):
    if compression == "none" and not member:
        with io.TextIOWrapper(io.BufferedReader(_BoundedStream(
                archive, expanded_limit, stop)), encoding="utf-8-sig", newline="") as text:
            yield text
    elif compression == "gzip" and not member:
        with gzip.GzipFile(fileobj=archive, mode="rb") as raw:
            with io.TextIOWrapper(io.BufferedReader(_BoundedStream(
                    raw, expanded_limit, stop)), encoding="utf-8-sig", newline="") as text:
                yield text
    elif compression == "zip" and member:
        # Never extract paths or accept ambiguous duplicate member names.
        with zipfile.ZipFile(archive) as bundle:
            entries = bundle.infolist()
            if len(entries) > MAX_ZIP_ENTRIES:
                raise ValueError("Too many archive members")
            matches = [entry for entry in entries if entry.filename == member]
            if len(matches) != 1 or matches[0].is_dir() or matches[0].flag_bits & 1:
                raise ValueError("Expected one unencrypted data member")
            if matches[0].file_size > expanded_limit:
                raise ValueError("Expanded dataset exceeds configured limit")
            with bundle.open(matches[0]) as raw:
                with io.TextIOWrapper(io.BufferedReader(_BoundedStream(
                        raw, expanded_limit, stop)), encoding="utf-8-sig", newline="") as text:
                    yield text
    else:
        raise ValueError("Invalid compression or archive member")


def _valid_text(value, limit):
    return len(value) <= limit and not any(
        (ord(c) < 32 and c not in "\r\n\t") or 0xD800 <= ord(c) <= 0xDFFF
        for c in value)


def _options(columns, title, delimiter, compression, member):
    columns = tuple(columns)
    if (not 1 <= len(columns) <= MAX_COLUMNS or len(set(columns)) != len(columns)
            or any(not isinstance(c, str) or not c.strip() or not _valid_text(c, 128)
                   for c in columns) or title not in columns
            or delimiter not in {",", "\t"} or compression not in {"none", "gzip", "zip"}
            or not isinstance(member, str) or len(member) > 512
            or (compression == "zip") != bool(member)):
        raise ValueError("Invalid indexed dataset configuration")
    return columns


def build_index(archive, destination, *, columns, title, delimiter=",",
                compression="none", member="", stop=lambda: False,
                progress=lambda rows, expanded: None,
                expanded_limit=MAX_EXPANDED_BYTES, index_limit=MAX_INDEX_BYTES,
                row_limit=MAX_ROWS):
    """Import a seekable verified archive into a new, bounded local SQLite file.

    No SQL identifiers are derived from publisher field names. Input and
    output limits are independent; failures remove only our new staging file.
    Progress counts imported rows and selected UTF-8 field bytes (not wire bytes).
    """
    columns = _options(columns, title, delimiter, compression, member)
    if not (type(expanded_limit) is int and 0 < expanded_limit <= MAX_EXPANDED_BYTES
            and type(index_limit) is int and 65536 <= index_limit <= MAX_INDEX_BYTES
            and type(row_limit) is int and 0 < row_limit <= MAX_ROWS):
        raise ValueError("Invalid index preparation budget")
    archive.seek(0, os.SEEK_END)
    if not 0 < archive.tell() <= MAX_ARCHIVE_BYTES:
        raise ValueError("Archive exceeds indexed data size limit")
    archive.seek(0)
    destination = Path(destination)
    fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    os.close(fd)
    db = None
    try:
        db = sqlite3.connect(destination)
        db.execute("PRAGMA journal_mode=OFF")
        db.execute("PRAGMA synchronous=OFF")
        db.execute("PRAGMA temp_store=FILE")
        db.execute("PRAGMA cache_size=-32768")
        page_size = db.execute("PRAGMA page_size").fetchone()[0]
        db.execute("PRAGMA max_page_count=" + str(index_limit // page_size))
        db.executescript("""
            CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE records(id INTEGER PRIMARY KEY, cells TEXT NOT NULL);
            CREATE VIRTUAL TABLE lookup USING fts5(text, tokenize='trigram');
        """)
        db.execute("PRAGMA user_version=" + str(SCHEMA_VERSION))
        count = expanded = 0
        batch = []
        with _text_stream(archive, compression=compression, member=member,
                          expanded_limit=expanded_limit, stop=stop) as stream:
            reader = csv.reader(stream, delimiter=delimiter, strict=True)
            header = next(reader, [])
            if (not header or len(header) > MAX_HEADER_COLUMNS
                    or len(set(header)) != len(header)
                    or any(not h.strip() or not _valid_text(h, 128) for h in header)
                    or any(c not in header for c in columns)):
                raise ValueError("Missing or invalid indexed data columns")
            indexes = [header.index(c) for c in columns]
            for record in reader:
                if stop():
                    raise Cancelled("Index preparation cancelled")
                if not record:
                    continue
                if len(record) != len(header) or count >= row_limit:
                    raise ValueError("Invalid data row width or row limit exceeded")
                cells = [record[i] for i in indexes]
                if sum(map(len, cells)) > MAX_ROW_CHARS or any(
                        not _valid_text(c, MAX_CELL_CHARS) for c in cells):
                    raise ValueError("Indexed data cell exceeds text limits")
                count += 1
                expanded += sum(len(c.encode("utf-8")) for c in cells)
                batch.append((count, json.dumps(cells, ensure_ascii=False),
                              "\n".join(c.casefold() for c in cells)))
                if len(batch) >= BATCH_ROWS:
                    _insert(db, batch)
                    batch.clear()
                    progress(count, expanded)
            _insert(db, batch)
        if not count:
            raise ValueError("No indexed data records")
        if stop():
            raise Cancelled("Index preparation cancelled")
        db.executemany("INSERT INTO metadata VALUES (?, ?)", [
            ("columns", json.dumps(columns)), ("title", title), ("count", str(count)),
        ])
        db.commit()
        db.close()
        db = None
        with destination.open("rb") as handle:
            os.fsync(handle.fileno())
        progress(count, expanded)
        return count
    except BaseException:
        if db is not None:
            db.close()
        destination.unlink(missing_ok=True)
        raise


def _insert(db, batch):
    db.executemany("INSERT INTO records VALUES (?, ?)", ((i, cells) for i, cells, _ in batch))
    db.executemany("INSERT INTO lookup(rowid, text) VALUES (?, ?)", ((i, value) for i, _, value in batch))


@contextmanager
def open_index(path, *, deadline=None):
    """Read only an application-generated, integrity-bound immutable index."""
    uri = Path(path).absolute().as_uri() + "?mode=ro&immutable=1"
    db = sqlite3.connect(uri, uri=True)
    try:
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        if deadline is not None:
            db.set_progress_handler(lambda: int(time.monotonic() >= deadline), 1000)
        if db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
            raise ValueError("Unsupported structured index schema")
        yield db
    finally:
        db.close()


def metadata(db):
    values = dict(db.execute("SELECT key, value FROM metadata"))
    return {"columns": tuple(json.loads(values["columns"])),
            "title": values["title"], "count": int(values["count"])}


def page(db, query="", *, offset=0, limit=20):
    """Return bounded rows and has_more without counting all matches."""
    if (not isinstance(query, str) or not _valid_text(query, 256)
            or type(offset) is not int or not 0 <= offset <= MAX_ROWS
            or type(limit) is not int or not 1 <= limit <= 100):
        raise ValueError("Invalid indexed data query")
    query = query.casefold()
    if len(query) >= 3:
        phrase = '"' + query.replace('"', '""') + '"'
        rows = db.execute(
            "SELECT records.id, records.cells FROM lookup JOIN records ON records.id=lookup.rowid "
            "WHERE lookup MATCH ? AND instr(lookup.text, ?) > 0 ORDER BY lookup.rowid LIMIT ? OFFSET ?",
            (phrase, query, limit + 1, offset))
    elif query:
        rows = db.execute(
            "SELECT records.id, records.cells FROM lookup JOIN records ON records.id=lookup.rowid "
            "WHERE instr(lookup.text, ?) > 0 ORDER BY lookup.rowid LIMIT ? OFFSET ?",
            (query, limit + 1, offset))
    else:
        rows = db.execute("SELECT id, cells FROM records ORDER BY id LIMIT ? OFFSET ?",
                          (limit + 1, offset))
    result = [(i, tuple(json.loads(cells))) for i, cells in rows]
    return result[:limit], len(result) > limit


def record(db, number):
    if type(number) is not int or not 1 <= number <= MAX_ROWS:
        raise ValueError("Invalid indexed record number")
    row = db.execute("SELECT cells FROM records WHERE id=?", (number,)).fetchone()
    return tuple(json.loads(row[0])) if row else None
