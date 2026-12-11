"""No-network fixtures for complete expanded byte identity."""
import gzip
from hashlib import sha256
import io

import pytest

from theaxiom import structured_content as content

DATA = b"id,name\n1,Apple\n2,Bread\n"


def test_recompressed_archive_has_same_complete_content_identity():
    first = gzip.compress(DATA, mtime=1, compresslevel=1)
    second = gzip.compress(DATA, mtime=2, compresslevel=9)
    assert first != second
    expected = (sha256(DATA).hexdigest(), len(DATA))
    for blob, kind in ((first, "gzip"), (second, "gzip"), (DATA, "none")):
        source = io.BytesIO(blob)
        source.seek(3)
        progress = []
        assert content.expanded_identity(source, compression=kind, progress=progress.append) == expected
        assert progress[-1] == len(DATA)
        assert source.tell() == 3
        assert source.getvalue() == blob
        assert not source.closed


def test_changed_record_and_concatenated_gzip_members():
    first = content.expanded_identity(io.BytesIO(gzip.compress(DATA)), compression="gzip")
    changed = content.expanded_identity(io.BytesIO(gzip.compress(DATA.replace(b"Apple", b"Pear"))),
                                        compression="gzip")
    assert changed != first
    concat = gzip.compress(DATA[:8]) + gzip.compress(DATA[8:])
    assert content.expanded_identity(io.BytesIO(concat), compression="gzip") == first


@pytest.mark.parametrize("kind", ["none", "gzip"])
def test_bounds_and_cancellation_preserve_descriptor(kind):
    blob = gzip.compress(DATA) if kind == "gzip" else DATA
    source = io.BytesIO(blob)
    source.seek(2)
    with pytest.raises(ValueError, match="exceeds limit"):
        content.expanded_identity(source, compression=kind, expanded_limit=len(DATA)-1)
    assert source.tell() == 2
    with pytest.raises(content.Cancelled):
        content.expanded_identity(source, compression=kind, stop=lambda: True)
    assert source.tell() == 2 and not source.closed
    assert content.expanded_identity(source, compression=kind, expanded_limit=len(DATA))[1] == len(DATA)


def test_corrupt_trailer_and_unsupported_formats_never_prove_identity():
    blob = bytearray(gzip.compress(DATA))
    blob[-8] ^= 1
    with pytest.raises(gzip.BadGzipFile):
        content.expanded_identity(io.BytesIO(blob), compression="gzip")
    with pytest.raises(EOFError):
        content.expanded_identity(io.BytesIO(gzip.compress(DATA)[:-3]), compression="gzip")
    with pytest.raises(ValueError, match="Unsupported"):
        content.expanded_identity(io.BytesIO(DATA), compression="zip")
    with pytest.raises(ValueError, match="Empty"):
        content.expanded_identity(io.BytesIO(gzip.compress(b"")), compression="gzip")
