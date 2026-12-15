"""Optional bounded cache of exact bytes observed during content checks.

Not an installed archive, a staged replacement or authorization to publish.
"""
from hashlib import sha256
import fcntl
import io
import os
import re
import stat
import time
from uuid import uuid4

from . import storage_settings

MAX_BYTES = 16 * 1024 * 1024
MAX_CACHE_BYTES = 128 * 1024 * 1024
MAX_AGE = 48 * 60 * 60
_NAME = re.compile(r"[a-z][a-z0-9-]{0,63}\.snapshot")
_HEADER_BYTES = 65


def _name(sid):
    name = sid + ".snapshot"
    if not _NAME.fullmatch(name):
        raise ValueError("Invalid source ID")
    return name


def _directory(create=False):
    root = storage_settings.SETTINGS_PATH.with_name("reviewed-content-cache")
    if create:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    info = os.fstat(fd)
    if info.st_uid != os.geteuid() or info.st_mode & 0o077:
        os.close(fd)
        raise ValueError("Unsafe snapshot cache")
    return fd


def _safe(info):
    return (stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and info.st_uid == os.geteuid() and not info.st_mode & 0o077)


def _origin(url):
    return sha256(url.encode()).hexdigest().encode() + b"\n"


def store(sid, url, data):
    """Best effort: cache failure does not invalidate a publisher check."""
    if not 0 < len(data) <= MAX_BYTES:
        return False
    try:
        name = _name(sid)
        fd = _directory(create=True)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            total = 0
            entries = []
            now = time.time()
            for entry in os.listdir(fd):
                if not _NAME.fullmatch(entry):
                    continue
                info = os.stat(entry, dir_fd=fd, follow_symlinks=False)
                if not _safe(info):
                    if entry == name:
                        return False
                    continue
                if entry == name:
                    continue
                if now - info.st_mtime > MAX_AGE:
                    os.unlink(entry, dir_fd=fd)
                    continue
                total += info.st_size
                entries.append((info.st_mtime, entry, info.st_size))
            needed = len(data) + _HEADER_BYTES
            for _, entry, size in sorted(entries):
                if total + needed <= MAX_CACHE_BYTES:
                    break
                os.unlink(entry, dir_fd=fd)
                total -= size
            if total + needed > MAX_CACHE_BYTES:
                return False
            temporary = ".snapshot-" + uuid4().hex
            try:
                child = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                                0o600, dir_fd=fd)
                with os.fdopen(child, "wb") as stream:
                    stream.write(_origin(url))
                    stream.write(data)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temporary, name, src_dir_fd=fd, dst_dir_fd=fd)
                os.fsync(fd)
            finally:
                try:
                    os.unlink(temporary, dir_fd=fd)
                except FileNotFoundError:
                    pass
        finally:
            os.close(fd)
        return True
    except (OSError, ValueError, TypeError):
        return False


def open_snapshot(sid, url, digest, size):
    """Return bytes only for the exact reviewed source, origin, size and digest."""
    if (type(size) is not int or not 0 < size <= MAX_BYTES
            or not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest)):
        return None
    try:
        fd = _directory()
        try:
            child = os.open(_name(sid), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
            with os.fdopen(child, "rb") as stream:
                info = os.fstat(stream.fileno())
                if (not _safe(info) or info.st_size != size + _HEADER_BYTES
                        or not 0 <= time.time() - info.st_mtime <= MAX_AGE
                        or stream.read(_HEADER_BYTES) != _origin(url)):
                    return None
                data = stream.read(size + 1)
        finally:
            os.close(fd)
        if len(data) != size or sha256(data).hexdigest() != digest:
            return None
        response = io.BytesIO(data)
        response.total_size = size
        response.etag = response.last_modified = None
        return response
    except (OSError, ValueError, TypeError):
        return None
