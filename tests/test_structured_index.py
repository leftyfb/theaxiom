"""Offline regression tests for the streaming structured index primitive."""
import csv
import gzip
import io
import sqlite3
import zipfile

import pytest

from theaxiom import structured_index as index


DATA = b"code\tname\tingredients\n00123\tApple Juice\tApples, water\n00456\tBread\tWheat flour\n00789\tApple Pie\tWheat, apple\n"
FIELDS = ("code", "name", "ingredients")


def archive(kind, data=DATA):
    if kind == "gzip":
        return io.BytesIO(gzip.compress(data))
    if kind == "zip":
        result = io.BytesIO()
        with zipfile.ZipFile(result, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
            bundle.writestr("edition/foods.tsv", data)
            bundle.writestr("edition/notes.txt", "Provenance")
        return result
    return io.BytesIO(data)


@pytest.mark.parametrize("kind", ["none", "gzip", "zip"])
def test_streaming_archive_index_and_search(tmp_path, kind):
    dest = tmp_path / "index.sqlite"
    progress = []
    phases = []
    assert index.build_index(
        archive(kind), dest, columns=FIELDS, title="name", delimiter="\t",
        compression=kind, member="edition/foods.tsv" if kind == "zip" else "",
        progress=lambda *args: progress.append(args), phase=phases.append) == 3
    assert phases == ["rows", "finalizing", "syncing"]
    assert progress[-1][0] == 3
    with index.open_index(dest) as db:
        assert index.metadata(db) == {"columns": FIELDS, "title": "name", "count": 3}
        rows, more = index.page(db, "APPLE", limit=1)
        assert rows == [(1, ("00123", "Apple Juice", "Apples, water"))]
        assert more
        rows, more = index.page(db, "apple", offset=1, limit=1)
        assert rows == [(3, ("00789", "Apple Pie", "Wheat, apple"))]
        assert not more
        assert index.page(db, "456")[0][0][0] == 2
        assert index.page(db, "wheat")[0][0][0] == 2
        assert len(index.page(db, "ap")[0]) == 2
        assert len(index.page(db)[0]) == 3
        assert index.record(db, 2) == ("00456", "Bread", "Wheat flour")
        assert index.record(db, 4) is None
        with pytest.raises(sqlite3.OperationalError):
            db.execute("DELETE FROM records")


def test_streaming_beyond_existing_row_limit(tmp_path):
    n = 50_001
    data = b"id,name\n" + b"1,food\n" * n
    dest = tmp_path / "large.sqlite"
    assert index.build_index(archive("gzip", data), dest, columns=("id", "name"),
                             title="name", compression="gzip") == n
    with index.open_index(dest) as db:
        assert index.metadata(db)["count"] == n
        assert index.page(db, offset=50_000) == ([(50_001, ("1", "food"))], False)


@pytest.mark.parametrize("data,kwargs", [
    (DATA, {"expanded_limit": 10}),
    (DATA, {"row_limit": 2}),
    (b"code\tname\tname\n1\tA\tB\n", {}),
    (b"code\tname\tingredients\n1\tA\n", {}),
    (b"code\tname\tingredients\n1\tA\t\xff\n", {}),
])
def test_invalid_input_leaves_no_index(tmp_path, data, kwargs):
    dest = tmp_path / "index.sqlite"
    with pytest.raises((ValueError, UnicodeError)):
        index.build_index(archive("gzip", data), dest, columns=FIELDS, title="name",
                          compression="gzip", delimiter="\t", **kwargs)
    assert not dest.exists()


def test_cancel_preserves_existing_destination(tmp_path):
    dest = tmp_path / "index.sqlite"
    with pytest.raises(index.Cancelled):
        index.build_index(archive("gzip"), dest, columns=FIELDS, title="name",
                          compression="gzip", delimiter="\t", stop=lambda: True)
    assert not dest.exists()
    dest.write_bytes(b"existing")
    with pytest.raises(FileExistsError):
        index.build_index(archive("gzip"), dest, columns=FIELDS, title="name",
                          compression="gzip", delimiter="\t")
    assert dest.read_bytes() == b"existing"


def test_zip_missing_member_no_extraction(tmp_path):
    dest = tmp_path / "index.sqlite"
    with pytest.raises(ValueError, match="one unencrypted"):
        index.build_index(archive("zip"), dest, columns=FIELDS, title="name",
                          compression="zip", delimiter="\t", member="missing.tsv")
    assert not dest.exists()
    assert list(tmp_path.iterdir()) == []


def test_fts_query_is_literal(tmp_path):
    dest = tmp_path / "index.sqlite"
    data = b'code,name,ingredients\n1,"a ""quoted"" name",water\n2,Other,flour\n'
    index.build_index(archive("none", data), dest, columns=FIELDS, title="name")
    with index.open_index(dest) as db:
        assert index.page(db, '"quoted"')[0][0][0] == 1
        assert index.page(db, "water OR flour") == ([], False)
        with pytest.raises(ValueError):
            index.page(db, limit=101)


def related_archive():
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        bundle.writestr("edition/items.csv", "item_id,description\n001,First item\n002,Second item\n")
        bundle.writestr("edition/measurements.csv",
                        "item_id,measure_id,amount\n001,9,12.5\n001,10,7\n002,9,99\n")
        bundle.writestr("edition/dictionary.csv", "id,label,unit\n9,Weight,g\n10,Length,cm\n")
    return data


RELATIONS = [{
    "name": "Measurements", "member": "edition/measurements.csv",
    "parent": "item_id", "foreign": "item_id",
    "columns": ["item_id", "measure_id", "amount"],
    "reference": {
        "member": "edition/dictionary.csv", "foreign": "measure_id",
        "key": "id", "columns": ["id", "label", "unit"],
    },
}]


def test_generic_related_table_and_dictionary(tmp_path):
    dest = tmp_path / "related.sqlite"
    assert index.build_index(
        related_archive(), dest, columns=("item_id", "description"), title="description",
        compression="zip", member="edition/items.csv", relations=RELATIONS) == 2
    with index.open_index(dest) as db:
        assert index.page(db, "first")[0][0][0] == 1
        assert index.related(db, 1, 0, limit=1) == ([
            (("001", "9", "12.5"), ("9", "Weight", "g"))
        ], True)
        assert index.related(db, 1, 0, offset=1) == ([
            (("001", "10", "7"), ("10", "Length", "cm"))
        ], False)
        assert index.related(db, 2, 0) == ([
            (("002", "9", "99"), ("9", "Weight", "g"))
        ], False)
        assert index.related(db, 3, 0) == ([], False)
        with pytest.raises(ValueError, match="Unknown relationship"):
            index.related(db, 1, 1)


def test_relation_archive_budget_and_failure_cleanup(tmp_path):
    dest = tmp_path / "related.sqlite"
    with pytest.raises(ValueError, match="Expanded relationships"):
        index.build_index(
            related_archive(), dest, columns=("item_id", "description"), title="description",
            compression="zip", member="edition/items.csv", relations=RELATIONS, expanded_limit=100)
    assert not dest.exists()


def test_archive_and_projection_binding(tmp_path):
    settings = {"columns": FIELDS, "title": "name", "delimiter": "\t",
                "compression": "gzip"}
    archive_digest = "a" * 64
    projection = index.import_digest(**settings)
    assert projection == index.import_digest(**dict(settings, columns=list(FIELDS)))
    assert projection != index.import_digest(**dict(settings, title="code"))
    dest = tmp_path / index.index_filename("dataset", archive_digest, projection)
    index.build_index(archive("gzip"), dest, **settings, archive_digest=archive_digest)
    with index.open_index(dest, expected_binding=(archive_digest, projection)) as db:
        assert index.metadata(db)["count"] == 3
    for wrong in [("b" * 64, projection), (archive_digest, "c" * 64)]:
        with pytest.raises(ValueError, match="does not match"):
            with index.open_index(dest, expected_binding=wrong):
                pytest.fail("Wrong archive or projection must not be served")
    for invalid in ["../dataset", "bad/name", "A"]:
        with pytest.raises(ValueError):
            index.index_filename(invalid, archive_digest, projection)
    with pytest.raises(ValueError, match="Invalid archive SHA"):
        index.build_index(archive("gzip"), tmp_path / "invalid.sqlite",
                          **settings, archive_digest="bad")



def test_zip_unique_nested_basename_and_relations(tmp_path):
    dest = tmp_path / "nested.sqlite"
    specs = [{**RELATIONS[0], "member": "measurements.csv",
              "reference": {**RELATIONS[0]["reference"], "member": "dictionary.csv"}}]
    assert index.build_index(
        related_archive(), dest, columns=("item_id", "description"), title="description",
        compression="zip", member="items.csv", relations=specs) == 2
    with index.open_index(dest) as db:
        assert index.page(db, "first")[0][0][0] == 1
        assert index.related(db, 1, 0)[0][0][1] == ("9", "Weight", "g")


def test_zip_ambiguous_nested_basename_fails_closed(tmp_path):
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w") as bundle:
        bundle.writestr("release-a/foods.tsv", DATA)
        bundle.writestr("release-b/foods.tsv", DATA)
    with pytest.raises(ValueError, match="one unencrypted"):
        index.build_index(payload, tmp_path / "ambiguous.sqlite",
                          columns=FIELDS, title="name", compression="zip",
                          member="foods.tsv", delimiter="\t")
    assert not (tmp_path / "ambiguous.sqlite").exists()


def test_large_dirty_text_is_bounded_without_rejecting_dataset(tmp_path):
    payload = ("code\tname\tingredients\n001\tApple\twater\x00salt\x0b\n"
               "002\tBread\t" + "x" * (index.MAX_CELL_CHARS + 1) + "\n").encode()
    dest = tmp_path / "dirty.sqlite"
    source = archive("gzip", payload)
    original = source.getvalue()
    assert index.build_index(source, dest, columns=FIELDS, title="name",
                             delimiter="\t", compression="gzip") == 2
    assert source.getvalue() == original
    with index.open_index(dest) as db:
        assert index.record(db, 1) == ("001", "Apple", "water�salt�")
        value = index.record(db, 2)[2]
        assert len(value) == index.MAX_CELL_CHARS
        assert value.endswith("[truncated in index]")
        assert index.page(db, "bread")[0][0][0] == 2


def test_projection_bounds_entire_row_and_preserves_relationship_keys():
    columns = ["identifier", "a", "b", "c", "d", "e"]
    cells = ["key"] + ["x" * index.MAX_CELL_CHARS] * 5
    projected = index._project_cells(cells, columns, {"identifier"})
    assert projected[0] == "key"
    assert sum(map(len, projected)) <= index.MAX_ROW_CHARS
    assert all(len(c) <= index.MAX_CELL_CHARS for c in projected)
    with pytest.raises(ValueError, match="relationship key"):
        index._project_cells(["bad\x00key", "text"], ["identifier", "a"], {"identifier"})


@pytest.mark.parametrize("kind", ["none", "gzip", "zip"])
def test_experimental_contentless_fts_matches_stored_literal_search(tmp_path, kind):
    output = io.StringIO(newline="")
    writer = csv.writer(output, delimiter="\t")
    writer.writerow(FIELDS)
    rows = [
        ("001", "Straße Café", "Crème brûlée"),
        ("002", 'a "quoted" name', "water"),
        ("003", "A\nB", "other"),
        ("004", "Apple", "bread"),
        ("005", "CAFE", "foo OR bar"),
        ("006", "cafe\u0301", "ß"),
        ("007", "🍎 apples", "漢字かな"),
        ("008", "", ""),
    ]
    writer.writerows(rows)
    data = output.getvalue().encode("utf-8")
    settings = dict(columns=FIELDS, title="name", delimiter="\t", compression=kind,
                    member="edition/foods.tsv" if kind == "zip" else "", archive_digest="a" * 64)
    old, new = tmp_path / "stored.sqlite", tmp_path / "contentless.sqlite"
    index.build_index(archive(kind, data), old, **settings)
    index.build_index(archive(kind, data), new, **settings, fts_layout="contentless")
    # Legacy indexes did not carry the optional layout marker.
    with sqlite3.connect(old) as db:
        db.execute("DELETE FROM metadata WHERE key='fts_layout'")
    binding = ("a" * 64, index.import_digest(**{k:v for k,v in settings.items() if k != "archive_digest"}))
    with index.open_index(old, expected_binding=binding) as a, index.open_index(new, expected_binding=binding) as b:
        assert index.metadata(a) == index.metadata(b)
        assert b.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        assert b.execute("SELECT text FROM lookup WHERE rowid=1").fetchone()[0] is None
        for query in ("", "a", "ss", "STRASSE", "CAFÉ", "cafe", "\u0301", "漢字", "漢字かな", "🍎",
                      '"quoted"', "foo OR bar", "apple\nbread", "a\nb", "\n", "zz", "001"):
            expected = [(i, row) for i, row in enumerate(rows, 1)
                        if query.casefold() in "\n".join(c.casefold() for c in row)]
            for offset in (0, 1, 3):
                for limit in (1, 20):
                    assert index.page(b, query, offset=offset, limit=limit) == index.page(a, query, offset=offset, limit=limit)
            assert index.page(b, query)[0] == expected
        for n in range(1, len(rows) + 2):
            assert index.record(a, n) == index.record(b, n)


def test_experimental_layout_is_opt_in_and_unknown_layout_refused(tmp_path):
    dest = tmp_path / "index.sqlite"
    with pytest.raises(ValueError, match="Unsupported FTS"):
        index.build_index(archive("gzip"), dest, columns=FIELDS, title="name",
                          delimiter="\t", compression="gzip", fts_layout="unknown")
    assert not dest.exists()
    index.build_index(archive("gzip"), dest, columns=FIELDS, title="name",
                      delimiter="\t", compression="gzip")
    with sqlite3.connect(dest) as db:
        assert db.execute("SELECT value FROM metadata WHERE key='fts_layout'").fetchone() == ("stored",)
        db.execute("UPDATE metadata SET value='unknown' WHERE key='fts_layout'")
    with pytest.raises(ValueError, match="Unsupported FTS"):
        with index.open_index(dest):
            pytest.fail("Unknown storage layout must not be served")


def test_compact_postings_preserve_literal_search_and_pagination(tmp_path):
    rows = [
        ("001", "Apple pie", "apple, bread, rice"),
        ("002", 'pie APPLE', "bread, apple, rice"),
        ("003", "Straße İSTANBUL", "café e\u0301 😀🍎🌾"),
        ("004", 'a """quoted""" name', "line one\nline two"),
        ("005", "abc x bcd", "ababa x babab"),
        ("006", "abcd ababab", "x\u200dy!"),
        ("007", "aaaa", "aaa aaaa aaaaa"),
        ("008", "a", "b c"),
        ("009", "apple pie", "apple, bread, rice"),
        ("010", "apple pie", "apple, bread, rice"),
    ]
    raw = io.StringIO(newline="")
    writer = csv.writer(raw)
    writer.writerow(FIELDS)
    writer.writerows(rows)
    data = raw.getvalue().encode()
    paths = [tmp_path / name for name in ("full.sqlite", "compact.sqlite")]
    for path, layout in zip(paths, ("stored", "stored-compact")):
        assert index.build_index(io.BytesIO(data), path, columns=FIELDS, title="name",
                                 fts_layout=layout) == len(rows)
    # Exhaustively test short substrings of the original/casefolded corpus,
    # plus longer terms, quotes, newlines, repeated/reordered trigrams.
    queries = {"", "no-such-value", "abcdbcd", "abababab", "aaaaaa",
               "APPLE PIE", "Straße", "STRASSE", "İSTANBUL",
               '"""quoted"""', "line one\nline two", "a" * 256,
               "apple, bread, rice", "apple pie\napple", "apple rice"}
    for row in rows:
        value = "\n".join(cell.casefold() for cell in row)
        queries.update(value[i:i+n] for i in range(len(value))
                       for n in range(1, min(6, len(value)-i) + 1))
    with index.open_index(paths[0]) as full, index.open_index(paths[1]) as compact:
        for db in (full, compact):
            assert db.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        assert index.metadata(full) == index.metadata(compact)
        for n in range(1, len(rows) + 1):
            assert index.record(full, n) == index.record(compact, n)
        for query in sorted(queries):
            for offset, limit in ((0, 100), (0, 1), (1, 1), (3, 2)):
                assert index.page(full, query, offset=offset, limit=limit) == index.page(
                    compact, query, offset=offset, limit=limit), repr(query)


def test_compact_layout_preserves_cancellation_cleanup(tmp_path, monkeypatch):
    monkeypatch.setattr(index, "BATCH_ROWS", 1)
    dest = tmp_path / "compact.sqlite"
    cancelled = False
    def report(*args):
        nonlocal cancelled
        cancelled = True
    with pytest.raises(index.Cancelled):
        index.build_index(archive("none"), dest, columns=FIELDS, title="name",
                          delimiter="\t", fts_layout="stored-compact",
                          stop=lambda: cancelled, progress=report)
    assert not dest.exists()



def test_compact_pattern_strategies_preserve_literal_substrings(tmp_path):
    rows = [
        ("001", "a*b [foo] 100% a_b", "literal? [x]"),
        ("002", "axb foo 1000 axb", "literalX x"),
        ("003", "Straße İSTANBUL", "café e\u0301 😀🍎🌾"),
        ("004", 'a """quoted""" name', "line one\nline two"),
        ("005", "abc x bcd", "ababa x babab"),
        ("006", "abcd ababab", "a\u200db!"),
        ("007", "aaaa", "aaa aaaa aaaaa"),
        ("008", "back\\slash", "a]bc [a] a?b"),
        ("009", "apple pie", "apple, bread, rice"),
        ("010", "apple pie", "apple, bread, rice"),
    ]
    raw = io.StringIO(newline="")
    writer = csv.writer(raw)
    writer.writerow(FIELDS)
    writer.writerows(rows)
    data = raw.getvalue().encode()
    full, compact = tmp_path / "full.sqlite", tmp_path / "compact.sqlite"
    for path, layout in ((full, "stored"), (compact, "stored-compact")):
        index.build_index(io.BytesIO(data), path, columns=FIELDS, title="name", fts_layout=layout)
    queries = {"", "not-a-match", "a*b", "[foo]", "100%", "a_b", "literal?",
               "a]bc", "a?b", "a" * 256, "STRASSE", "İSTANBUL", '"""quoted"""',
               "line one\nline two", "apple pie\napple", "abcdbcd"}
    for row in rows:
        value = "\n".join(cell.casefold() for cell in row)
        queries.update(value[i:i+n] for i in range(len(value))
                       for n in range(1, min(7, len(value)-i) + 1))
    with index.open_index(full) as baseline, index.open_index(compact) as candidate:
        for query in sorted(queries):
            for offset, limit in ((0, 100), (0, 1), (1, 1), (3, 2)):
                expected = index.page(baseline, query, offset=offset, limit=limit)
                for strategy in ("match", "glob", "like"):
                    assert index.page(candidate, query, offset=offset, limit=limit,
                                      compact_strategy=strategy) == expected, (strategy, query)
        with pytest.raises(ValueError, match="strategy"):
            index.page(candidate, "apple", compact_strategy="unknown")



def test_persistent_frequency_hints_and_fallback(tmp_path, monkeypatch):
    full = tmp_path / "full.sqlite"
    compact = tmp_path / "compact.sqlite"
    partial = tmp_path / "partial.sqlite"
    old = tmp_path / "old.sqlite"
    for dest, layout, hints in ((full, "stored", False), (compact, "stored-compact", True),
                                (old, "stored-compact", False)):
        index.build_index(archive("none"), dest, columns=FIELDS, title="name", delimiter="\t",
                          fts_layout=layout, frequency_hints=hints)
    monkeypatch.setattr(index, "MAX_FREQUENCY_HINTS", 1)
    index.build_index(archive("none"), partial, columns=FIELDS, title="name", delimiter="\t",
                      fts_layout="stored-compact", frequency_hints=True)
    with index.open_index(full) as baseline:
        for path in (compact, partial, old):
            with index.open_index(path) as db:
                for query in ("", "apple", "apple juice", "wheat flour", "00123", "a",
                              "not present", "APPLE PIE", "apple\nwheat"):
                    for offset in (0, 1, 3):
                        assert index.page(db, query, offset=offset, limit=1,
                                          compact_strategy="frequency") == index.page(
                                              baseline, query, offset=offset, limit=1)
                assert db.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    with index.open_index(partial) as db:
        assert db.execute("SELECT count(*) FROM trigram_hints").fetchone()[0] == 1
    with index.open_index(compact) as db:
        assert db.execute("SELECT count(*) FROM trigram_hints").fetchone()[0] > 1


def test_cancel_during_frequency_hints_removes_private_index(tmp_path, monkeypatch):
    dest = tmp_path / "cancel.sqlite"
    cancelled = False
    original = index._build_frequency_hints
    def cancel(db, *, stop, report):
        nonlocal cancelled
        cancelled = True
        return original(db, stop=stop, report=report)
    monkeypatch.setattr(index, "_build_frequency_hints", cancel)
    with pytest.raises(index.Cancelled):
        index.build_index(archive("none"), dest, columns=FIELDS, title="name", delimiter="\t",
                          fts_layout="stored-compact", frequency_hints=True, stop=lambda: cancelled)
    assert not dest.exists()
