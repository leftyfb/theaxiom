"""Managed immutable indexes prepared beside verified archive editions.

An index is derived data, never an independent publication authority. The
caller must hold the existing source acquisition/publication locks and
supply a verified archive descriptor and the exact installed projection.
"""
from contextlib import contextmanager
import json
import logging
import os
from pathlib import Path
import stat
import time
from uuid import uuid4

from . import pdf_source, structured_index

DIRECTORY = ".structured-indexes"
MIN_INDEX_BYTES = 65_536


@contextmanager
def directory(library_fd, mount_id, *, writing=False):
    """Use a private service-owned index directory on the archive mount."""
    if writing:
        try:
            os.mkdir(DIRECTORY, mode=0o700, dir_fd=library_fd)
            os.fsync(library_fd)
        except FileExistsError:
            pass
    fd = os.open(DIRECTORY, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                 dir_fd=library_fd)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
                or info.st_mode & 0o077 or pdf_source._mount_id(fd) != mount_id):
            raise ValueError("Unsafe structured index directory")
        yield fd
    finally:
        os.close(fd)


def _identity(source_id, digest, projection):
    binding = (digest, structured_index.import_digest(**projection))
    return structured_index.index_filename(source_id, *binding), binding


@contextmanager
def _open(directory_fd, mount_id, name, binding, *, deadline=None):
    info = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
    if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= structured_index.MAX_INDEX_BYTES:
        raise ValueError("Invalid structured index file")
    with pdf_source._file(directory_fd, mount_id, name, info.st_size) as stream:
        pinned = os.fstat(stream.fileno())
        if pinned.st_mode & 0o077:
            raise ValueError("Structured index must be private")
        # Keep the descriptor open across the database connection. SQLite is
        # restricted to an application-generated immutable, read-only index.
        path = Path("/proc/self/fd") / str(stream.fileno())
        with structured_index.open_index(path, expected_binding=binding,
                                         deadline=deadline) as db:
            current = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
            if (current.st_dev, current.st_ino, current.st_size) != (
                    pinned.st_dev, pinned.st_ino, pinned.st_size):
                raise ValueError("Structured index changed while opening")
            yield db


@contextmanager
def open_installed(library_fd, mount_id, source_id, digest, projection, *, deadline=None):
    name, binding = _identity(source_id, digest, projection)
    with directory(library_fd, mount_id) as root:
        with _open(root, mount_id, name, binding, deadline=deadline) as db:
            yield db


def prepare(archive, library_fd, mount_id, source_id, digest, projection, *,
            available, check_mount, stopped=lambda: False,
            progress=lambda rows, selected_bytes: None, phase=lambda name: None, timings=None,
            fts_layout="stored-compact", frequency_hints=None):
    """Build and atomically retain a private derived index for one edition.

    available() returns bytes above the configured reserve, after the staged
    archive is accounted for. The same check is repeated during preparation;
    the SQLite page ceiling additionally bounds the new file's size.
    """
    if frequency_hints is None:
        frequency_hints = fts_layout == "stored-compact"
    if fts_layout not in ("stored", "stored-compact"):
        raise ValueError("Invalid managed FTS layout")
    started = time.perf_counter()
    profile = dict(mount_checks=0, mount_check_seconds=0.0,
                   capacity_checks=0, capacity_check_seconds=0.0)

    def guarded_mount():
        begin = time.perf_counter()
        check_mount()
        profile["mount_checks"] += 1
        profile["mount_check_seconds"] += time.perf_counter() - begin

    def guarded_available():
        begin = time.perf_counter()
        size = available()
        profile["capacity_checks"] += 1
        profile["capacity_check_seconds"] += time.perf_counter() - begin
        return size

    name, binding = _identity(source_id, digest, projection)
    guarded_mount()
    if stopped():
        raise structured_index.Cancelled("Index preparation cancelled")
    with directory(library_fd, mount_id, writing=True) as root:
        try:
            with _open(root, mount_id, name, binding) as db:
                phase("reused")
                return structured_index.metadata(db)["count"]
        except FileNotFoundError:
            pass
        limit = min(guarded_available(), structured_index.MAX_INDEX_BYTES)
        if limit < MIN_INDEX_BYTES:
            raise ValueError("Insufficient storage above reserve for structured index")
        temp = ".prepare-" + uuid4().hex
        path = Path("/proc/self/fd") / str(root) / temp

        def report(rows, selected_bytes):
            guarded_mount()
            if stopped():
                raise structured_index.Cancelled("Index preparation cancelled")
            if guarded_available() < 0:
                raise ValueError("Structured index would exceed storage reserve")
            progress(rows, selected_bytes)

        try:
            count = structured_index.build_index(
                archive, path, **projection, archive_digest=digest,
                index_limit=limit, stop=stopped, progress=report, phase=phase, timings=profile,
                fts_layout=fts_layout, frequency_hints=frequency_hints)
            guarded_mount()
            if stopped():
                raise structured_index.Cancelled("Index preparation cancelled")
            if guarded_available() < 0:
                raise ValueError("Structured index would exceed storage reserve")
            phase("retaining")
            retain_start = time.perf_counter()
            with _open(root, mount_id, temp, binding) as db:
                index_bytes = db.execute("PRAGMA page_count").fetchone()[0] * db.execute("PRAGMA page_size").fetchone()[0]
            # Never replace a retained edition or an existing index. The
            # acquisition lock serializes preparation for this source.
            os.link(temp, name, src_dir_fd=root, dst_dir_fd=root,
                    follow_symlinks=False)
            os.unlink(temp, dir_fd=root)
            os.fsync(root)
            profile.update(retain_seconds=time.perf_counter() - retain_start,
                           total_seconds=time.perf_counter() - started, index_bytes=index_bytes)
            if timings is not None:
                timings.update(profile)
            logging.getLogger(__name__).info("structured_index_timing %s", json.dumps(
                {"source_id": source_id, **{k: round(v, 6) if isinstance(v, float) else v
                                           for k, v in profile.items()}}, sort_keys=True))
            return count
        finally:
            try:
                os.unlink(temp, dir_fd=root)
            except FileNotFoundError:
                pass



def remove(library_fd, mount_id, source_id, digest, projection):
    """Retire only an exact verified derived index after archive deletion.

    The caller must hold the source acquisition lock. Inactive rollback
    editions retain indexes until their archive bytes are explicitly removed.
    """
    name, binding = _identity(source_id, digest, projection)
    try:
        with directory(library_fd, mount_id) as root:
            with _open(root, mount_id, name, binding):
                os.unlink(name, dir_fd=root)
                os.fsync(root)
        return True
    except FileNotFoundError:
        return False
