"""Streaming delimited-data index builder for trusted, staged local archives.

This is the storage primitive for large offline structured sources. It never
downloads or publishes content. The lifecycle owner supplies a new private
staging path and must bind the finished index to the verified archive digest
and configuration before making it available to readers.
"""
from contextlib import contextmanager
import csv
import gzip
from hashlib import sha256
import io
import json
import os
import re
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
CACHE_KIB = 32768
PAGE_SIZE = 4096
SCHEMA_VERSION = 1
MAX_FREQUENCY_HINTS = 100_000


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


def _zip_member(entries, member):
    """Resolve an exact path or an unambiguous basename without extracting.

    Publisher ZIP releases may wrap the same schema in a dated top directory.
    A basename is accepted only when it identifies precisely one safe member.
    """
    if (not isinstance(member, str) or not member or member.startswith("/")
            or chr(92) in member
            or any(part in ("", ".", "..") for part in member.split("/"))):
        raise ValueError("Invalid ZIP member path")
    matches = [entry for entry in entries if entry.filename == member]
    if not matches and "/" not in member:
        matches = [entry for entry in entries if entry.filename.endswith("/" + member)]
    if len(matches) != 1 or matches[0].is_dir() or matches[0].flag_bits & 1:
        raise ValueError("Expected one unencrypted data member")
    chosen = matches[0]
    if (chosen.filename.startswith("/") or chr(92) in chosen.filename
            or any(part in ("", ".", "..") for part in chosen.filename.split("/"))):
        raise ValueError("Unsafe ZIP member path")
    return chosen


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
            selected = _zip_member(entries, member)
            if selected.file_size > expanded_limit:
                raise ValueError("Expanded dataset exceeds configured limit")
            with bundle.open(selected) as raw:
                with io.TextIOWrapper(io.BufferedReader(_BoundedStream(
                        raw, expanded_limit, stop)), encoding="utf-8-sig", newline="") as text:
                    yield text
    else:
        raise ValueError("Invalid compression or archive member")


_UNDISPLAYABLE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff]")


def _valid_text(value, limit):
    return len(value) <= limit and _UNDISPLAYABLE.search(value) is None
_TRUNCATED = "… [truncated in index]"


def _project_cells(cells, columns, key_fields=()):
    """Bound display/search text while retaining the original archive unchanged.

    Relationship identifiers must remain exact; never normalize or truncate keys.
    """
    keys = set(key_fields)
    if not any(not _valid_text(c, MAX_CELL_CHARS) for c in cells) and sum(map(len, cells)) <= MAX_ROW_CHARS:
        return cells
    result = list(cells)
    for i, (column, cell) in enumerate(zip(columns, cells)):
        if column in keys:
            if not _valid_text(cell, MAX_CELL_CHARS):
                raise ValueError("Invalid indexed relationship key")
        else:
            result[i] = _UNDISPLAYABLE.sub("�", cell)
            if len(result[i]) > MAX_CELL_CHARS:
                result[i] = result[i][:MAX_CELL_CHARS - len(_TRUNCATED)] + _TRUNCATED
    excess = sum(map(len, result)) - MAX_ROW_CHARS
    for i in sorted(range(len(result)), key=lambda i: len(result[i]), reverse=True):
        if excess <= 0:
            break
        if columns[i] in keys:
            continue
        remove = min(excess, max(0, len(result[i]) - len(_TRUNCATED)))
        if remove:
            result[i] = result[i][:len(result[i]) - remove - len(_TRUNCATED)] + _TRUNCATED
            excess -= remove
    if excess > 0:
        raise ValueError("Indexed relationship keys exceed row text limit")
    return result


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



def _relation_specs(specs, primary_columns):
    """Declarative ZIP relationships: parent field, child FK, optional dictionary."""
    if not isinstance(specs, (list, tuple)) or len(specs) > 8:
        raise ValueError("Too many indexed relationships")
    names = set()
    for spec in specs:
        if not isinstance(spec, dict) or not {
            "name", "member", "parent", "foreign", "columns"
        } <= spec.keys() or spec.keys() - {
            "name", "member", "parent", "foreign", "columns", "reference"
        }:
            raise ValueError("Invalid indexed relationship")
        name, member, parent, foreign = (spec[k] for k in ("name", "member", "parent", "foreign"))
        if (not isinstance(name, str) or not name.strip() or not _valid_text(name, 64)
                or name in names or parent not in primary_columns
                or not isinstance(foreign, str) or not foreign.strip()):
            raise ValueError("Invalid indexed relationship")
        names.add(name)
        columns = _options(spec["columns"], foreign, ",", "zip", member)
        reference = spec.get("reference")
        if reference is not None:
            if (not isinstance(reference, dict) or set(reference) != {"member", "foreign", "key", "columns"}
                    or reference["foreign"] not in columns):
                raise ValueError("Invalid indexed reference")
            _options(reference["columns"], reference["key"], ",", "zip", reference["member"])
    return list(specs)


def _zip_budget(archive, members, expanded_limit):
    # The ZIP directory is parsed without extracting any files. Each selected
    # member is read once per declared role and contributes to the total budget.
    archive.seek(0)
    with zipfile.ZipFile(archive) as bundle:
        entries = bundle.infolist()
        if len(entries) > MAX_ZIP_ENTRIES:
            raise ValueError("Too many archive members")
        total = 0
        for member in members:
            total += _zip_member(entries, member).file_size
            if total > expanded_limit:
                raise ValueError("Expanded relationships exceed configured limit")
    archive.seek(0)


def _member_rows(archive, member, columns, expanded_limit, stop):
    with _text_stream(archive, compression="zip", member=member,
                      expanded_limit=expanded_limit, stop=stop) as stream:
        reader = csv.reader(stream, strict=True)
        header = next(reader, [])
        if (not header or len(header) > MAX_HEADER_COLUMNS or len(header) != len(set(header))
                or any(not h.strip() or not _valid_text(h, 128) for h in header)
                or any(c not in header for c in columns)):
            raise ValueError("Missing or invalid relationship columns")
        indexes = [header.index(c) for c in columns]
        for row in reader:
            if stop():
                raise Cancelled("Index preparation cancelled")
            if not row:
                continue
            if len(row) != len(header):
                raise ValueError("Invalid relationship row width")
            cells = [row[i] for i in indexes]
            if sum(map(len, cells)) > MAX_ROW_CHARS or any(
                    not _valid_text(c, MAX_CELL_CHARS) for c in cells):
                raise ValueError("Indexed relationship cell exceeds text limits")
            yield cells


def _import_relations(db, archive, specs, expanded_limit, row_limit, stop, progress):
    if not specs:
        return
    db.executescript("""
        CREATE TABLE related_rows(
            relation INTEGER NOT NULL, parent TEXT NOT NULL, ordinal INTEGER NOT NULL,
            ref TEXT, cells TEXT NOT NULL, PRIMARY KEY(relation, parent, ordinal)
        ) WITHOUT ROWID;
        CREATE TABLE reference_rows(
            relation INTEGER NOT NULL, key TEXT NOT NULL, cells TEXT NOT NULL,
            PRIMARY KEY(relation, key)
        ) WITHOUT ROWID;
    """)
    count = 0
    size = 0
    for relation, spec in enumerate(specs):
        ref = spec.get("reference")
        if ref:
            columns = ref["columns"]
            key_index = columns.index(ref["key"])
            batch = []
            for cells in _member_rows(archive, ref["member"], columns, expanded_limit, stop):
                key = cells[key_index]
                if not key or count >= row_limit:
                    raise ValueError("Invalid reference key or relationship row limit exceeded")
                count += 1
                size += sum(len(c.encode("utf-8")) for c in cells)
                batch.append((relation, key, json.dumps(cells, ensure_ascii=False)))
                if len(batch) >= BATCH_ROWS:
                    db.executemany("INSERT INTO reference_rows VALUES (?, ?, ?)", batch)
                    batch.clear()
                    progress(count, size)
            db.executemany("INSERT INTO reference_rows VALUES (?, ?, ?)", batch)
        columns = spec["columns"]
        foreign = columns.index(spec["foreign"])
        reference_index = columns.index(ref["foreign"]) if ref else None
        batch = []
        for ordinal, cells in enumerate(
                _member_rows(archive, spec["member"], columns, expanded_limit, stop), 1):
            parent = cells[foreign]
            if not parent or count >= row_limit:
                raise ValueError("Invalid relationship key or relationship row limit exceeded")
            count += 1
            size += sum(len(c.encode("utf-8")) for c in cells)
            reference = cells[reference_index] if reference_index is not None else None
            batch.append((relation, parent, ordinal, reference, json.dumps(cells, ensure_ascii=False)))
            if len(batch) >= BATCH_ROWS:
                db.executemany("INSERT INTO related_rows VALUES (?, ?, ?, ?, ?)", batch)
                batch.clear()
                progress(count, size)
        db.executemany("INSERT INTO related_rows VALUES (?, ?, ?, ?, ?)", batch)
    progress(count, size)


def related(db, number, relation, *, offset=0, limit=100):
    """One bounded related-record page, with optional referenced dictionary fields."""
    if (type(relation) is not int or type(offset) is not int or not 0 <= offset <= MAX_ROWS
            or type(limit) is not int or not 1 <= limit <= 100):
        raise ValueError("Invalid relationship query")
    values = dict(db.execute("SELECT key, value FROM metadata"))
    specs = json.loads(values.get("relations", "[]"))
    if not 0 <= relation < len(specs):
        raise ValueError("Unknown relationship")
    primary = record(db, number)
    if primary is None:
        return [], False
    spec = specs[relation]
    parent = primary[json.loads(values["columns"]).index(spec["parent"])]
    if not parent:
        return [], False
    result = db.execute(
        "SELECT related_rows.cells, reference_rows.cells FROM related_rows "
        "LEFT JOIN reference_rows ON reference_rows.relation=related_rows.relation "
        "AND reference_rows.key=related_rows.ref "
        "WHERE related_rows.relation=? AND related_rows.parent=? ORDER BY related_rows.ordinal LIMIT ? OFFSET ?",
        (relation, parent, limit + 1, offset))
    rows = [(tuple(json.loads(cells)), tuple(json.loads(reference)) if reference else ())
            for cells, reference in result]
    return rows[:limit], len(rows) > limit



def import_digest(*, columns, title, delimiter=",", compression="none", member="", relations=()):
    """Canonical, versioned identity of a declarative index projection."""
    columns = _options(columns, title, delimiter, compression, member)
    specs = _relation_specs(relations, columns)
    if specs and compression != "zip":
        raise ValueError("Indexed relationships require a ZIP archive")
    canonical = json.dumps({
        "schema": SCHEMA_VERSION, "columns": columns, "title": title,
        "delimiter": delimiter, "compression": compression, "member": member,
        "relations": specs,
    }, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return sha256(canonical).hexdigest()


def index_filename(source_id, archive_digest, projection_digest):
    """Never reuse an index across a different source, artifact or projection."""
    if (not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", source_id)
            or not re.fullmatch(r"[a-f0-9]{64}", archive_digest)
            or not re.fullmatch(r"[a-f0-9]{64}", projection_digest)):
        raise ValueError("Invalid structured index identity")
    return f"{source_id}.{archive_digest}.{projection_digest}.sqlite"


def build_index(archive, destination, *, columns, title, delimiter=",",
                compression="none", member="", relations=(), stop=lambda: False,
                progress=lambda rows, expanded: None, phase=lambda name: None,
                expanded_limit=MAX_EXPANDED_BYTES, index_limit=MAX_INDEX_BYTES,
                row_limit=MAX_ROWS, archive_digest="", timings=None, fts_layout="stored",
                frequency_hints=False):
    """Import a seekable verified archive into a new, bounded local SQLite file.

    No SQL identifiers are derived from publisher field names. Input and
    output limits are independent; failures remove only our new staging file.
    Progress counts imported rows and selected UTF-8 field bytes (not wire bytes).
    """
    if fts_layout not in ("stored", "contentless", "stored-compact"):
        raise ValueError("Unsupported FTS storage layout")
    if frequency_hints and fts_layout != "stored-compact":
        raise ValueError("Frequency hints require compact stored FTS")
    started = time.perf_counter()
    profile = dict(read_project_seconds=0.0, records_insert_seconds=0.0,
                   fts_insert_seconds=0.0, progress_seconds=0.0, primary_batches=0)
    columns = _options(columns, title, delimiter, compression, member)
    if archive_digest and not re.fullmatch(r"[a-f0-9]{64}", archive_digest):
        raise ValueError("Invalid archive SHA-256")
    if not (type(expanded_limit) is int and 0 < expanded_limit <= MAX_EXPANDED_BYTES
            and type(index_limit) is int and 65536 <= index_limit <= MAX_INDEX_BYTES
            and type(row_limit) is int and 0 < row_limit <= MAX_ROWS):
        raise ValueError("Invalid index preparation budget")
    archive.seek(0, os.SEEK_END)
    if not 0 < archive.tell() <= MAX_ARCHIVE_BYTES:
        raise ValueError("Archive exceeds indexed data size limit")
    archive.seek(0)
    specs = _relation_specs(relations, columns)
    if specs and compression != "zip":
        raise ValueError("Indexed relationships require a ZIP archive")
    if specs:
        members = [member]
        for spec in specs:
            members.append(spec["member"])
            if spec.get("reference"):
                members.append(spec["reference"]["member"])
        _zip_budget(archive, members, expanded_limit)
    destination = Path(destination)
    fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    os.close(fd)
    db = None
    try:
        db = sqlite3.connect(destination)
        db.execute("PRAGMA page_size=" + str(PAGE_SIZE))
        db.execute("PRAGMA journal_mode=OFF")
        db.execute("PRAGMA synchronous=OFF")
        db.execute("PRAGMA temp_store=FILE")
        db.execute("PRAGMA cache_size=-" + str(CACHE_KIB))
        page_size = db.execute("PRAGMA page_size").fetchone()[0]
        db.execute("PRAGMA max_page_count=" + str(index_limit // page_size))
        db.executescript("""
            CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE records(id INTEGER PRIMARY KEY, cells TEXT NOT NULL);
        """)
        if fts_layout == "contentless":
            db.execute("CREATE VIRTUAL TABLE lookup USING fts5(text, content='', tokenize='trigram')")
        elif fts_layout == "stored-compact":
            # Benchmark-only layout: retain searchable text, omit positional
            # postings. Exact substring filtering remains authoritative.
            db.execute("CREATE VIRTUAL TABLE lookup USING fts5(text, tokenize='trigram', detail=none)")
        else:
            db.execute("CREATE VIRTUAL TABLE lookup USING fts5(text, tokenize='trigram')")
        db.execute("PRAGMA user_version=" + str(SCHEMA_VERSION))
        count = expanded = 0
        batch = []
        phase("rows")
        reading_since = time.perf_counter()
        profile["setup_seconds"] = reading_since - started

        def flush_primary(*, report):
            nonlocal reading_since
            profile["read_project_seconds"] += time.perf_counter() - reading_since
            if batch:
                _insert(db, batch, timings=profile)
                profile["primary_batches"] += 1
                batch.clear()
            if report:
                begin = time.perf_counter()
                progress(count, expanded)
                profile["progress_seconds"] += time.perf_counter() - begin
            reading_since = time.perf_counter()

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
            key_fields = {spec["parent"] for spec in specs}
            for record in reader:
                if stop():
                    raise Cancelled("Index preparation cancelled")
                if not record:
                    continue
                if len(record) != len(header) or count >= row_limit:
                    raise ValueError("Invalid data row width or row limit exceeded")
                cells = [record[i] for i in indexes]
                cells = _project_cells(cells, columns, key_fields)
                count += 1
                expanded += sum(len(c.encode("utf-8")) for c in cells)
                batch.append((count, json.dumps(cells, ensure_ascii=False),
                              "\n".join(c.casefold() for c in cells)))
                if len(batch) >= BATCH_ROWS:
                    flush_primary(report=True)
            flush_primary(report=False)
        profile["read_project_seconds"] += time.perf_counter() - reading_since
        if not count:
            raise ValueError("No indexed data records")
        if stop():
            raise Cancelled("Index preparation cancelled")
        if specs:
            phase("relations")
        def report_relations(n, size):
            begin = time.perf_counter()
            progress(count + n, expanded + size)
            profile["progress_seconds"] += time.perf_counter() - begin

        report_relations(0, 0)
        relation_start = time.perf_counter()
        relation_progress = profile["progress_seconds"]
        _import_relations(db, archive, specs, expanded_limit, row_limit, stop, report_relations)
        profile["relations_seconds"] = max(0.0, time.perf_counter() - relation_start
                                            - (profile["progress_seconds"] - relation_progress))
        if stop():
            raise Cancelled("Index preparation cancelled")
        phase("finalizing")
        finalize_start = time.perf_counter()
        if frequency_hints:
            # Finish pending FTS segments before enumerating the vocabulary.
            db.commit()
            hint_start = time.perf_counter()
            _build_frequency_hints(db, stop=stop, report=lambda: report_relations(0, 0))
            profile["frequency_hint_seconds"] = time.perf_counter() - hint_start
        db.executemany("INSERT INTO metadata VALUES (?, ?)", [
            ("columns", json.dumps(columns)), ("title", title), ("count", str(count)),
            ("relations", json.dumps(specs)),
            ("fts_layout", fts_layout),
            ("archive_digest", archive_digest),
            ("import_digest", import_digest(columns=columns, title=title, delimiter=delimiter,
                compression=compression, member=member, relations=specs)),
        ])
        db.commit()
        db.close()
        db = None
        profile["finalize_seconds"] = time.perf_counter() - finalize_start
        phase("syncing")
        sync_start = time.perf_counter()
        with destination.open("rb") as handle:
            os.fsync(handle.fileno())
        profile["sync_seconds"] = time.perf_counter() - sync_start
        if not specs:
            report_relations(0, 0)
        if timings is not None:
            timings.update(profile, build_seconds=time.perf_counter() - started,
                           rows=count, selected_bytes=expanded)
        return count
    except BaseException:
        if db is not None:
            db.close()
        destination.unlink(missing_ok=True)
        raise


def _build_frequency_hints(db, *, stop, report):
    """Store bounded optional document counts; never affect index semantics."""
    db.execute("CREATE TABLE trigram_hints(term TEXT PRIMARY KEY, docs INTEGER NOT NULL) WITHOUT ROWID")
    db.execute("CREATE VIRTUAL TABLE temp.frequency_vocab USING fts5vocab(main, lookup, row)")
    # A progress handler also checks cancellation while SQLite traverses a
    # large posting list before yielding the next vocabulary row.
    db.set_progress_handler(lambda: int(stop()), 1000)
    try:
        batch = []
        for term, count in db.execute("SELECT term, doc FROM frequency_vocab LIMIT ?",
                                      (MAX_FREQUENCY_HINTS,)):
            if stop():
                raise Cancelled("Index preparation cancelled")
            batch.append((term, count))
            if len(batch) >= BATCH_ROWS:
                db.executemany("INSERT INTO trigram_hints VALUES (?, ?)", batch)
                batch.clear()
                report()
        if batch:
            db.executemany("INSERT INTO trigram_hints VALUES (?, ?)", batch)
        report()
        if stop():
            raise Cancelled("Index preparation cancelled")
    except sqlite3.OperationalError as exc:
        if stop():
            raise Cancelled("Index preparation cancelled") from exc
        raise
    finally:
        db.set_progress_handler(None, 0)
    db.execute("DROP TABLE temp.frequency_vocab")


def _frequency_match(db, query):
    """Use rare necessary trigrams only when all counts are available."""
    tokens = list(dict.fromkeys(query[i:i+3] for i in range(len(query)-2)))
    if len(tokens) <= 3:
        return _compact_match(query)
    if not db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='trigram_hints'").fetchone():
        return _compact_match(query)
    placeholders = ",".join("?" for _ in tokens)
    counts = dict(db.execute("SELECT term, docs FROM trigram_hints WHERE term IN (" + placeholders + ")", tokens))
    if len(counts) != len(tokens):
        return _compact_match(query)
    selected = sorted(tokens, key=lambda token: counts[token])[:3]
    return " AND ".join('"' + token.replace('"', '""') + '"' for token in selected)


def _insert(db, batch, *, timings):
    started = time.perf_counter()
    db.executemany("INSERT INTO records VALUES (?, ?)", ((i, cells) for i, cells, _ in batch))
    records_done = time.perf_counter()
    db.executemany("INSERT INTO lookup(rowid, text) VALUES (?, ?)", ((i, value) for i, _, value in batch))
    timings["records_insert_seconds"] += records_done - started
    timings["fts_insert_seconds"] += time.perf_counter() - records_done


@contextmanager
def open_index(path, *, deadline=None, expected_binding=None):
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
        layout = db.execute("SELECT value FROM metadata WHERE key='fts_layout'").fetchone()
        if layout is not None and layout[0] not in ("stored", "contentless", "stored-compact"):
            raise ValueError("Unsupported FTS storage layout")
        if layout is not None and layout[0] == "contentless":
            # A contentless FTS table returns NULL for indexed text. Recover
            # precisely the original newline-separated casefolded projection
            # from trusted records, without a second copy on disk.
            db.create_function("axiom_search_text", 1, _search_text, deterministic=True)
        if expected_binding is not None:
            values = dict(db.execute("SELECT key, value FROM metadata WHERE key IN ('archive_digest', 'import_digest')"))
            if (values.get("archive_digest"), values.get("import_digest")) != expected_binding:
                raise ValueError("Structured index does not match the verified archive and import settings")
        yield db
    finally:
        db.close()


def metadata(db):
    values = dict(db.execute("SELECT key, value FROM metadata"))
    return {"columns": tuple(json.loads(values["columns"])),
            "title": values["title"], "count": int(values["count"])}


def _search_text(cells):
    return "\n".join(c.casefold() for c in json.loads(cells))


def _compact_match(query):
    """A necessary trigram conjunction, not an exact phrase match."""
    # With detail=none SQLite accepts only single-token MATCH terms.
    # Keep all distinct overlapping three-character terms; the existing
    # instr() predicate rejects reordered, repeated or separated candidates.
    trigrams = dict.fromkeys(query[i:i + 3] for i in range(len(query) - 2))
    return " AND ".join('"' + token.replace('"', '""') + '"' for token in trigrams)


def page(db, query="", *, offset=0, limit=20, compact_strategy="frequency"):
    """Return bounded rows and has_more without counting all matches."""
    if (not isinstance(query, str) or not _valid_text(query, 256)
            or type(offset) is not int or not 0 <= offset <= MAX_ROWS
            or type(limit) is not int or not 1 <= limit <= 100):
        raise ValueError("Invalid indexed data query")
    if compact_strategy not in ("match", "glob", "like", "frequency"):
        raise ValueError("Invalid compact search strategy")
    query = query.casefold()
    layout = db.execute("SELECT value FROM metadata WHERE key='fts_layout'").fetchone() if query else None
    contentless = layout is not None and layout[0] == "contentless"
    if len(query) >= 3:
        compact = layout is not None and layout[0] == "stored-compact"
        # Experimental strategies: SQLite can accelerate trigram GLOB/LIKE
        # without positional postings. Never interpret user metacharacters
        # as wildcards; fall back to MATCH when a literal pattern is unsafe.
        # LIKE ESCAPE disables FTS5 pattern acceleration. The instr check
        # also preserves Unicode casefold semantics and exact substrings.
        if compact and compact_strategy == "glob" and not any(c in query for c in "*?["):
            constraint, term = "lookup.text GLOB ?", "*" + query + "*"
        elif compact and compact_strategy == "like" and not any(c in query for c in "%_"):
            constraint, term = "lookup.text LIKE ?", "%" + query + "%"
        else:
            constraint = "lookup MATCH ?"
            term = (_frequency_match(db, query) if compact_strategy == "frequency" else _compact_match(query)) if compact else '"' + query.replace('"', '""') + '"'
        predicate = ("instr(axiom_search_text(records.cells), ?) > 0" if contentless
                     else "instr(lookup.text, ?) > 0")
        rows = db.execute(
            "SELECT records.id, records.cells FROM lookup JOIN records ON records.id=lookup.rowid "
            "WHERE " + constraint + " AND " + predicate + " ORDER BY lookup.rowid LIMIT ? OFFSET ?",
            (term, query, limit + 1, offset))
    elif query:
        if contentless:
            rows = db.execute(
                "SELECT id, cells FROM records WHERE instr(axiom_search_text(cells), ?) > 0 "
                "ORDER BY id LIMIT ? OFFSET ?", (query, limit + 1, offset))
        else:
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
