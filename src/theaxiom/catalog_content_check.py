"""Private advisory byte-change evidence for installed catalog documents."""
import hashlib
import json
import os
import re
import stat
import tempfile
import time

from . import acquisition_queue, pdf_source, pdf_transport, storage_settings

MAX_RECORD = 4096
MAX_AGE = 48 * 60 * 60


def _path(record):
    sid = record["source_id"]
    if not re.fullmatch(r"catalog-item-[a-f0-9]{48}", sid):
        raise ValueError("Invalid catalog document identity")
    return storage_settings.SETTINGS_PATH.with_name("catalog-content-checks") / (sid + ".json")


def _identity(record, item):
    return dict(base=record["configuration"]["sha256"],
                metadata=hashlib.sha256(json.dumps(item, sort_keys=True).encode()).hexdigest())


def inspect(url, limit, *, stopped, progress=None, format_name="pdf"):
    """Hash bounded upstream bytes without installing or publishing them."""
    def attempt():
        digest, size = hashlib.sha256(), 0
        if progress:
            progress("connecting", 0, None)
        options = dict(total_seconds=pdf_transport.CATALOG_TOTAL_SECONDS,
                       idle_seconds=pdf_transport.CATALOG_IDLE_SECONDS) if progress else {}
        with pdf_transport.open_pdf(url, limit=limit, format_name=format_name, **options) as stream:
            total = getattr(stream, "total_size", None)
            if progress:
                progress("checking", 0, total)
            while True:
                if stopped():
                    raise acquisition_queue.Cancelled()
                block = stream.read(65536)
                if not block:
                    break
                size += len(block)
                if size > limit:
                    raise ValueError("Content exceeds check limit")
                digest.update(block)
                if progress:
                    progress("checking", size, total)
        if stopped():
            raise acquisition_queue.Cancelled()
        if not size:
            raise ValueError("Empty upstream document")
        return digest.hexdigest(), size
    def retry(count, delay, error):
        if progress:
            progress("retrying", 0, None, retry=count, delay=delay)
    return pdf_transport.run_with_download_retries(attempt, stopped=stopped, on_retry=retry)


def save(record, item, digest, size):
    path = _path(record)
    data = dict(_identity(record, item), digest=digest, bytes=size, checked_at=time.time())
    payload = json.dumps(data, sort_keys=True).encode()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temporary = tempfile.mkstemp(prefix=".content-check-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def load(record, item):
    if not record or not item:
        return None
    try:
        fd = os.open(_path(record), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077
                    or info.st_nlink != 1 or info.st_size > MAX_RECORD):
                return None
            data = json.loads(stream.read(MAX_RECORD + 1))
        identity = _identity(record, item)
        if (set(data) != {"base", "metadata", "digest", "bytes", "checked_at"}
                or any(data[key] != value for key, value in identity.items())
                or not re.fullmatch(r"[a-f0-9]{64}", data["digest"])
                or type(data["bytes"]) is not int or not 0 < data["bytes"] <= (pdf_source.MAX_STREAM_BYTES if record["configuration"].get("format") == "pdf"
                                                      else pdf_source.MAX_CATALOG_ASSET_BYTES)
                or type(data["checked_at"]) not in (int, float)
                or not 0 <= time.time() - data["checked_at"] <= MAX_AGE):
            return None
        return data
    except (OSError, ValueError, KeyError, TypeError):
        return None
