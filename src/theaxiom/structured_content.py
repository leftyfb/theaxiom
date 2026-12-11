"""Bounded byte identity of complete plain or gzip structured datasets.

This primitive is deliberately independent of the serving ledger. Callers
must supply already verified archive descriptors and compare only equivalent
import configurations. A digest match is evidence about the entire expanded
byte stream, not a publisher version or permission to change publication.
"""
from contextlib import nullcontext
import gzip
from hashlib import sha256
import os

from .structured_index import Cancelled, MAX_ARCHIVE_BYTES, MAX_EXPANDED_BYTES

CHUNK = 1024 * 1024


def expanded_identity(archive, *, compression, stop=lambda: False,
                      expanded_limit=MAX_EXPANDED_BYTES, progress=lambda count: None):
    """Return (SHA-256, expanded bytes) without extraction or archive mutation.

    ZIP containers are intentionally unsupported until all declared members
    and relationships can be compared. Verify the gzip CRC/trailer by reading
    to EOF. Preserve the caller's descriptor and original position.
    """
    if compression not in {"none", "gzip"}:
        raise ValueError("Unsupported complete structured content comparison")
    if type(expanded_limit) is not int or not 0 < expanded_limit <= MAX_EXPANDED_BYTES:
        raise ValueError("Invalid expanded comparison limit")
    original = archive.tell()
    try:
        archive.seek(0, os.SEEK_END)
        if not 0 < archive.tell() <= MAX_ARCHIVE_BYTES:
            raise ValueError("Archive exceeds structured comparison size limit")
        archive.seek(0)
        digest = sha256()
        count = 0
        context = gzip.GzipFile(fileobj=archive, mode="rb") if compression == "gzip" else nullcontext(archive)
        with context as stream:
            while True:
                if stop():
                    raise Cancelled("Structured content comparison cancelled")
                block = stream.read(min(CHUNK, expanded_limit - count + 1))
                if not block:
                    break
                count += len(block)
                if count > expanded_limit:
                    raise ValueError("Expanded structured comparison exceeds limit")
                digest.update(block)
                progress(count)
        if stop():
            raise Cancelled("Structured content comparison cancelled")
        if not count:
            raise ValueError("Empty expanded structured content")
        return digest.hexdigest(), count
    finally:
        archive.seek(original)
