"""Verified native Kolibri disk-import package, without archive conversion.

The caller must supply an exclusively managed staging directory on validated
library storage, enforce its storage/mount policy and persist the returned
manifest SHA-256 in its trusted job ledger. No public service is modified here.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
import threading
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import time

from . import kolibri_scope as scope, pdf_transport, pdf_source

STUDIO = "https://studio.learningequality.org/content/"
MANIFEST = "axiom-kolibri-manifest.json"
SHA256 = re.compile(r"[0-9a-f]{64}\Z")
CHUNK = 1024 * 1024
MAX_MANIFEST = 64 * 1024 * 1024


@dataclass(frozen=True)
class Selection:
    channel_id: str
    nodes: tuple[str, ...]
    version: int
    metadata_sha256: str
    media_bytes: int
    allow_full: bool = False
    base_url: str = STUDIO

    def __post_init__(self):
        scope._id(self.channel_id)
        validate_base(self.base_url)
        if not isinstance(self.nodes, tuple) or not 0 < len(self.nodes) <= scope.MAX_SCOPE_NODES:
            raise scope.ScopeError("Select explicit educational topics.")
        for node in self.nodes:
            scope._id(node)
        if len(set(self.nodes)) != len(self.nodes):
            raise scope.ScopeError("Duplicate selected nodes.")
        if type(self.version) is not int or self.version < 0:
            raise scope.ScopeError("Invalid channel version.")
        if not isinstance(self.metadata_sha256, str) or not SHA256.fullmatch(self.metadata_sha256):
            raise scope.ScopeError("Missing pinned channel metadata checksum.")
        if type(self.media_bytes) is not int or self.media_bytes <= 0:
            raise scope.ScopeError("Missing reviewed selection size.")
        if type(self.allow_full) is not bool:
            raise scope.ScopeError("Invalid full-channel confirmation.")


def validate_base(base_url):
    if (not isinstance(base_url, str) or not base_url.endswith("/content/")
            or not pdf_source.valid_source_url(base_url + "databases/example.sqlite3")):
        raise scope.ScopeError("Use a plain HTTPS Kolibri publisher content endpoint.")
    return base_url


def source_base(config):
    cid = scope._id(config.get("kolibri_channel_id"))
    source = config.get("source_url") or STUDIO + "databases/" + cid + ".sqlite3"
    suffix = "databases/" + cid + ".sqlite3"
    if not isinstance(source, str) or not source.endswith(suffix):
        raise scope.ScopeError("Publisher metadata URL must match the configured Kolibri channel ID.")
    return validate_base(source[:-len(suffix)])


def metadata_url(channel_id, version=None, *, base_url=STUDIO):
    suffix = ""
    if version is not None:
        if type(version) is not int or version < 0:
            raise scope.ScopeError("Invalid channel version.")
        suffix = "-" + str(version)
    return validate_base(base_url) + "databases/" + scope._id(channel_id) + suffix + ".sqlite3"


def _download(url, path, limit, *, exact=None, md5=None, guard=lambda n: None,
              progress=lambda n: None, total_seconds=180, pool=None, stop=lambda: False):
    sha = hashlib.sha256()
    publisher = hashlib.md5(usedforsecurity=False)
    count = 0
    # The existing origin-pinned TLS transport accepts only validated public
    # HTTPS endpoints. The format argument controls transport policy, not file
    # format or rendering. Content is never executed by Axiom.
    with pdf_transport.open_pdf(url, format_name="zim", limit=limit,
                                total_seconds=total_seconds, pool=pool) as stream:
        with path.open("xb") as out:
            pending = bytearray()
            last = time.monotonic()
            while block := stream.read(CHUNK):
                if stop():
                    raise pdf_transport.Cancelled()
                count += len(block)
                if count > limit:
                    raise scope.ScopeError("Publisher file exceeds reviewed size.")
                pending.extend(block)
                if len(pending) >= CHUNK or time.monotonic() - last >= .5:
                    guard(len(pending))
                    out.write(pending)
                    pending.clear()
                    last = time.monotonic()
                sha.update(block)
                publisher.update(block)
                progress(count)
            if pending:
                guard(len(pending))
                out.write(pending)
            out.flush()
    if count == 0 or (exact is not None and count != exact):
        raise scope.ScopeError("Publisher file size mismatch.")
    if md5 is not None and publisher.hexdigest() != md5:
        raise scope.ScopeError("Publisher file checksum mismatch.")
    return sha.hexdigest(), count


def fetch_metadata(channel_id, target, *, version=None, digest=None, guard=lambda n: None, base_url=STUDIO, progress=lambda n: None):
    """Preview latest metadata or fetch an exact reviewed version."""
    if digest is not None and (not isinstance(digest, str) or not SHA256.fullmatch(digest)):
        raise scope.ScopeError("Invalid pinned channel checksum.")
    target = Path(target)
    actual, size = _download(metadata_url(channel_id, version, base_url=base_url), target,
                             scope.MAX_DATABASE_BYTES, guard=guard, progress=progress)
    if digest is not None and actual != digest:
        raise scope.ScopeError("Channel metadata changed since review.")
    channel = scope.inspect_channel(target, channel_id)
    if version is not None and channel.version != version:
        raise scope.ScopeError("Channel version changed since review.")
    return channel, actual, size


def _plan(database, selection):
    plan = scope.plan_scope(database, selection.channel_id, selection.nodes,
                            allow_full=selection.allow_full)
    if plan.channel.version != selection.version or plan.total_bytes != selection.media_bytes:
        raise scope.ScopeError("Channel selection changed since review.")
    if plan.missing_license_count:
        raise scope.ScopeError("Selection includes resources without publisher license metadata.")
    return plan


def _database(root, channel_id):
    return root / "content" / "databases" / (scope._id(channel_id) + ".sqlite3")


def _file(root, item):
    return root / "content" / "storage" / item.storage_path


def _record(item, digest):
    return {"path": item.storage_path, "size": item.size, "md5": item.checksum,
            "sha256": digest}


def _manifest(selection, metadata_size, records):
    return {"schema": 1, "selection": asdict(selection), "metadata_bytes": metadata_size,
            "files": records}


def reusable_records(root, manifest_sha256):
    """Read only the trusted prior manifest; reuse is an estimate until copied and hashed."""
    if not root or not isinstance(manifest_sha256, str) or not SHA256.fullmatch(manifest_sha256):
        return {}
    root = Path(root)
    try:
        if root.is_symlink() or not root.is_dir():
            return {}
        path = root / MANIFEST
        if not 0 < _regular(path) <= MAX_MANIFEST:
            return {}
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != manifest_sha256:
            return {}
        manifest = json.loads(data)
        return {record["path"]: record for record in manifest["files"]}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def reusable_size(plan, records):
    return sum(item.size for item in plan.files
               if _matches_record(item, records.get(item.storage_path)))


def _matches_record(item, record):
    return (isinstance(record, dict) and record.get("size") == item.size
            and record.get("md5") == item.checksum
            and isinstance(record.get("sha256"), str) and SHA256.fullmatch(record["sha256"]))


def _copy_reused(root, target, item, record, guard, stop):
    """Independent copy: no cross-package hardlinks or shared mutable inodes on NFS."""
    source = _file(root, item)
    try:
        for parent in (root, root/"content", root/"content"/"storage", source.parent.parent, source.parent):
            if not stat.S_ISDIR(parent.lstat().st_mode):
                return None
        fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode) or before.st_size != item.size:
                return None
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as output:
                remaining = item.size
                while remaining:
                    if stop():
                        raise pdf_transport.Cancelled()
                    block = stream.read(min(CHUNK, remaining))
                    if not block:
                        break
                    guard(len(block))
                    output.write(block)
                    remaining -= len(block)
            if _identity(os.fstat(stream.fileno())) != _identity(before):
                raise scope.ScopeError("Reusable file changed")
        digest = _hash(target, item.size, md5=item.checksum)
        if digest != record["sha256"]:
            raise scope.ScopeError("Reusable file digest differs")
        return digest
    except (OSError, scope.ScopeError):
        target.unlink(missing_ok=True)
        return None


def acquire(root, selection, *, progress=lambda n, total: None, guard=lambda n: None,
            stop=lambda: False, resume=False, workers=8, phase=lambda label: None,
            reuse=None, transfer=lambda reused, network: None, resource=lambda index, done, total: None):
    """Acquire the reviewed scope; only verified resources contribute to progress."""
    if type(workers) is not int or not 1 <= workers <= 8:
        raise ValueError("Invalid acquisition worker count")
    root = Path(root)
    phase("Checking storage and partial package")
    guard(0)
    if resume and root.exists():
        # Inspect existing directories before opening any files or removing partials.
        if root.is_symlink() or not root.is_dir():
            raise scope.ScopeError("Invalid partial package directory.")
        for parent, dirs, files in os.walk(root, followlinks=False):
            for name in dirs:
                if not stat.S_ISDIR((Path(parent) / name).lstat().st_mode):
                    raise scope.ScopeError("Partial package contains a linked directory.")
            for name in files:
                _regular(Path(parent) / name)
        if (root / MANIFEST).exists():
            guard(0)
            # The ledger has not acknowledged this manifest. Rebuild it from
            # publisher-verified resources, including after a torn write.
            (root / MANIFEST).unlink()
    else:
        guard(scope.MAX_DATABASE_BYTES + selection.media_bytes)
        root.mkdir(exist_ok=False)
    reuse_root, reuse_digest = reuse or (None, None)
    reuse_records = reusable_records(reuse_root, reuse_digest)
    phase("Preparing channel metadata")
    database = _database(root, selection.channel_id)
    database.parent.mkdir(parents=True, exist_ok=True)
    if database.exists():
        metadata_size = _regular(database)
        if (not 0 < metadata_size <= scope.MAX_DATABASE_BYTES
                or _hash(database, metadata_size) != selection.metadata_sha256):
            database.unlink()
    if not database.exists() and reuse_records:
        source = _database(Path(reuse_root), selection.channel_id)
        try:
            if not all(stat.S_ISDIR(parent.lstat().st_mode) for parent in
                       (Path(reuse_root), Path(reuse_root)/"content", source.parent)):
                raise scope.ScopeError("Unsafe reusable metadata path")
            metadata_size = _regular(source)
            if not 0 < metadata_size <= scope.MAX_DATABASE_BYTES:
                raise scope.ScopeError("Invalid reusable metadata size")
            # Check the reviewed digest before copying; validate the copy again.
            if _hash(source, metadata_size) == selection.metadata_sha256:
                fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                with os.fdopen(fd, "rb") as stream, database.open("xb") as output:
                    if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                        raise scope.ScopeError("Invalid reusable metadata")
                    remaining = metadata_size
                    while remaining:
                        if stop():
                            raise pdf_transport.Cancelled()
                        block = stream.read(min(CHUNK, remaining))
                        if not block:
                            break
                        guard(len(block))
                        output.write(block)
                        remaining -= len(block)
                if _hash(database, metadata_size) != selection.metadata_sha256:
                    raise scope.ScopeError("Reusable metadata changed")
        except (OSError, scope.ScopeError):
            database.unlink(missing_ok=True)
    network = 0
    def metadata_progress(count):
        nonlocal network
        network = count
        transfer(0, network)
    if not database.exists():
        _, _, metadata_size = fetch_metadata(selection.channel_id, database,
            version=selection.version, digest=selection.metadata_sha256, guard=guard,
            base_url=selection.base_url, progress=metadata_progress)
    phase("Planning selected resources")
    plan = _plan(database, selection)
    total = plan.total_bytes
    expected = {database.relative_to(root).as_posix()}
    expected.update(_file(root, item).relative_to(root).as_posix() for item in plan.files)
    for parent, _, files in os.walk(root, followlinks=False):
        for name in files:
            if (Path(parent) / name).relative_to(root).as_posix() not in expected:
                raise scope.ScopeError("Partial package contains unexpected files.")
    phase("Checking and reusing existing resources")
    lock = threading.Lock()
    stopped = threading.Event()
    done = 0
    records = {}
    remaining = []
    reused = 0
    for item in plan.files:
        if stop():
            raise pdf_transport.Cancelled()
        target = _file(root, item)
        if target.exists():
            try:
                digest = _hash(target, item.size, md5=item.checksum)
            except scope.ScopeError:
                guard(0)
                target.unlink()
            else:
                records[item.storage_path] = _record(item, digest)
                done += item.size
                reused += item.size
                transfer(reused, network)
                continue
        record = reuse_records.get(item.storage_path)
        if _matches_record(item, record):
            digest = _copy_reused(Path(reuse_root), target, item, record, guard, stop)
            if digest is not None:
                records[item.storage_path] = _record(item, digest)
                done += item.size
                reused += item.size
                transfer(reused, network)
                continue
        remaining.append(item)
    guard(total - done)
    phase("Downloading resources")
    progress(done, total)

    def is_stopped():
        return stopped.is_set() or stop()

    def checked_guard(n):
        if is_stopped():
            raise pdf_transport.Cancelled()
        guard(n * workers)

    def fetch(entry):
        nonlocal done, network
        index, item = entry
        target = _file(root, item)
        checked_guard(0)
        target.parent.mkdir(parents=True, exist_ok=True)

        def attempt():
            nonlocal network
            checked_guard(0)
            previous = 0
            resource(index, 0, item.size)
            def received(count):
                nonlocal previous, network
                with lock:
                    network += count-previous
                    previous = count
                    resource(index, count, item.size)
                    transfer(reused, network)
            return _download(selection.base_url + "storage/" + item.storage_path,
                target, item.size, exact=item.size, md5=item.checksum,
                guard=checked_guard, total_seconds=3600, pool=connections, stop=is_stopped, progress=received)

        def retry(number, delay, error):
            checked_guard(0)
            target.unlink(missing_ok=True)

        try:
            digest, size = pdf_transport.run_with_download_retries(
                attempt, stopped=is_stopped, on_retry=retry)
            with lock:
                records[item.storage_path] = _record(item, digest)
                done += size
                transfer(reused, network)
                progress(done, total)
        except BaseException:
            stopped.set()
            raise
        finally:
            resource(index, None, item.size)

    first_error = None
    with pdf_transport.ConnectionPool(maximum=workers) as connections:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            items = enumerate(remaining, 1)
            futures = {pool.submit(fetch, item) for item in
                       (next(items, None) for _ in range(workers)) if item is not None}
            while futures:
                completed, futures = wait(futures, return_when=FIRST_COMPLETED)
                for future in completed:
                    try:
                        future.result()
                    except BaseException as exc:
                        if first_error is None or isinstance(first_error, pdf_transport.Cancelled):
                            first_error = exc
                        stopped.set()
                if not is_stopped():
                    for _ in completed:
                        item = next(items, None)
                        if item is not None:
                            futures.add(pool.submit(fetch, item))
            if is_stopped() and first_error is None:
                first_error = pdf_transport.Cancelled()
    if first_error is not None:
        raise first_error
    phase("Writing verified package manifest")
    checked_guard(0)
    data = json.dumps(_manifest(selection, metadata_size,
                      [records[item.storage_path] for item in plan.files]), sort_keys=True,
                      separators=(",", ":")).encode("utf-8")
    if len(data) > MAX_MANIFEST:
        raise scope.ScopeError("Native package manifest exceeds limit.")
    with (root / MANIFEST).open("xb") as output:
        output.write(data)
        output.flush()
        os.fsync(output.fileno())
    return hashlib.sha256(data).hexdigest()


def _regular(path):
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode):
            raise scope.ScopeError("Native package contains a non-regular file.")
        return info.st_size
    except OSError as exc:
        raise scope.ScopeError("Native package file is missing.") from exc


def _hash(path, size, *, md5=None, on_bytes=None, identity=None):
    sha = hashlib.sha256()
    publisher = hashlib.md5(usedforsecurity=False) if md5 is not None else None
    count = 0
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as exc:
        raise scope.ScopeError("Native package file is missing or unsafe.") from exc
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size != size:
            raise scope.ScopeError("Native package file size mismatch.")
        before = _identity(info)
        if identity is not None and before != identity:
            raise scope.ScopeError("Native package changed during verification.")
        while block := stream.read(CHUNK):
            count += len(block)
            if count > size:
                raise scope.ScopeError("Native package changed during verification.")
            sha.update(block)
            if publisher is not None:
                publisher.update(block)
            if on_bytes is not None:
                on_bytes(len(block))
        if _identity(os.fstat(stream.fileno())) != before:
            raise scope.ScopeError("Native package changed during verification.")
    if count != size or (publisher is not None and publisher.hexdigest() != md5):
        raise scope.ScopeError("Native package publisher checksum mismatch.")
    return sha.hexdigest()


def _identity(info):
    # Ignore atime: reading verified content may update it. Include ctime so
    # restoring the original size and mtime does not hide a normal write.
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink, info.st_uid,
            info.st_gid, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _tree(root, expected, *, progress=None, capture=False):
    identities = {} if capture else None
    def inspect(path, directory=False):
        try:
            info = path.lstat()
        except OSError as exc:
            raise scope.ScopeError("Native package file is missing.") from exc
        if directory:
            if not stat.S_ISDIR(info.st_mode):
                raise scope.ScopeError("Native package contains a linked directory.")
        elif not stat.S_ISREG(info.st_mode):
            raise scope.ScopeError("Native package contains a non-regular file.")
        if identities is not None:
            identities[path.relative_to(root).as_posix()] = _identity(info)
    def walk_error(exc):
        raise scope.ScopeError("Native package directory cannot be read.") from exc
    inspect(root, directory=True)
    observed = set()
    if progress is not None:
        progress(0, len(expected))
    for parent, dirs, files in os.walk(root, followlinks=False, onerror=walk_error):
        for name in dirs:
            inspect(Path(parent) / name, directory=True)
        for name in files:
            path = Path(parent) / name
            relative = path.relative_to(root).as_posix()
            if relative not in expected:
                raise scope.ScopeError("Native package contains unexpected files.")
            inspect(path)
            observed.add(relative)
            if progress is not None:
                progress(len(observed), len(expected))
    if observed != expected:
        raise scope.ScopeError("Native package is incomplete.")
    return identities


@dataclass(frozen=True)
class VerificationReceipt:
    """Private, operation-local evidence; never persist or accept from a client.

    Full hashes are required for every new publication operation. File identity
    checks are useful only across the short, exclusively managed interval
    between that verification and import, not a cryptographic cache.
    """
    root: Path
    selection: Selection
    manifest_sha256: str
    expected: frozenset
    identities: dict


def recheck(root, selection, manifest_sha256, receipt, *, progress=None):
    """Fail closed if a just-verified private package changed before import."""
    root = Path(root).absolute()
    if (not isinstance(receipt, VerificationReceipt) or
            (root, selection, manifest_sha256) !=
            (receipt.root, receipt.selection, receipt.manifest_sha256)):
        raise scope.ScopeError("Native package verification receipt does not match.")
    if _tree(root, receipt.expected, progress=progress, capture=True) != receipt.identities:
        raise scope.ScopeError("Native package changed since verification.")


def verify(root, selection, manifest_sha256, *, progress=None, scan_progress=None, capture=False):
    """Re-verify exact publisher scope and local digests before native import.

    With capture, return an operation-local receipt instead of the scope plan.
    No previously saved receipt can bypass a fresh full verification.
    """
    if not isinstance(manifest_sha256, str) or not SHA256.fullmatch(manifest_sha256):
        raise scope.ScopeError("Missing trusted package manifest digest.")
    root = Path(root)
    if root.is_symlink() or not root.is_dir():
        raise scope.ScopeError("Native package directory is not a real directory.")
    path = root / MANIFEST
    size = _regular(path)
    manifest_identity = _identity(path.lstat()) if capture else None
    if not 0 < size <= MAX_MANIFEST:
        raise scope.ScopeError("Native package manifest exceeds limit.")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != manifest_sha256:
        raise scope.ScopeError("Native package manifest checksum mismatch.")
    try:
        manifest = json.loads(data)
        metadata_size = manifest["metadata_bytes"]
        records = manifest["files"]
        if (manifest["schema"] != 1 or type(metadata_size) is not int
                or not 0 < metadata_size <= scope.MAX_DATABASE_BYTES
                or not isinstance(records, list) or len(records) > scope.MAX_FILES
                or manifest["selection"] != json.loads(json.dumps(asdict(selection)))):
            raise ValueError("Unexpected package selection")
    except (ValueError, TypeError, KeyError) as exc:
        raise scope.ScopeError("Invalid native package manifest.") from exc
    database = _database(root, selection.channel_id)
    # Check the directory tree before opening content paths, including parents.
    expected = {MANIFEST, database.relative_to(root).as_posix()}
    try:
        for record in records:
            rel = record["path"]
            if not isinstance(rel, str) or not re.fullmatch(
                    r"[0-9a-f]/[0-9a-f]/[0-9a-f]{32}\.[a-z0-9]{1,16}", rel):
                raise ValueError("Invalid native content path")
            expected.add("content/storage/" + rel)
    except (ValueError, TypeError, KeyError) as exc:
        raise scope.ScopeError("Invalid native package manifest paths.") from exc
    identities = _tree(root, expected, progress=scan_progress, capture=capture)
    if capture and identities[MANIFEST] != manifest_identity:
        raise scope.ScopeError("Native package manifest changed during verification.")
    # Report bytes hashed, not bytes assumed valid. All digest and manifest
    # checks remain mandatory even when the current phase reaches 100%.
    total = metadata_size + selection.media_bytes
    done = 0
    def advance(count):
        nonlocal done
        done += count
        progress(done, total)
    if progress is not None:
        progress(0, total)
    on_bytes = advance if progress is not None else None
    def observed_identity(path):
        if not capture:
            return None
        identity = identities.get(path.relative_to(root).as_posix())
        if identity is None:
            raise scope.ScopeError("Native package content differs from reviewed selection.")
        return identity
    if _hash(database, metadata_size, on_bytes=on_bytes,
             identity=observed_identity(database)) != selection.metadata_sha256:
        raise scope.ScopeError("Native package metadata checksum mismatch.")
    plan = _plan(database, selection)
    actual = []
    for item in plan.files:
        path = _file(root, item)
        digest = _hash(path, item.size, md5=item.checksum, on_bytes=on_bytes,
                       identity=observed_identity(path))
        actual.append(_record(item, digest))
    if records != actual:
        raise scope.ScopeError("Native package content differs from reviewed selection.")
    if capture:
        receipt = VerificationReceipt(root.absolute(), selection, manifest_sha256,
                                      frozenset(expected), identities)
        # Detect writes/replacements that occurred while the hashes were read.
        recheck(root, selection, manifest_sha256, receipt, progress=scan_progress)
        return receipt
    return plan


def import_commands(executable, root, selection):
    """Build argument vectors for upstream's local disk importer, never a shell.

    Call verify first; the caller must enforce public service quiescence and
    publication transaction boundaries. This helper does not execute commands.
    """
    return (
        [str(executable), "manage", "importchannel", "disk", selection.channel_id, str(root)],
        [str(executable), "manage", "importcontent", "--node_ids",
         ",".join(selection.nodes), "--fail-on-error", "disk", selection.channel_id, str(root)],
    )
