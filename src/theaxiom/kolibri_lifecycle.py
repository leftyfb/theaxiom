"""Native Kolibri lifecycle planning without private media packages.

This is a bounded read-only planner and a command builder. Execution must be
serialized by the caller's publication transaction and validated afterwards.
"""
from dataclasses import dataclass
from pathlib import Path
import stat

from . import kolibri_native as native, kolibri_scope as scope


@dataclass(frozen=True)
class Delta:
    selected: scope.Plan
    added_nodes: frozenset[str]
    removed_nodes: frozenset[str]
    missing_files: tuple[scope.ResourceFile, ...]
    reusable_bytes: int
    stale_available: tuple[scope.ResourceFile, ...]

    @property
    def network_bytes(self):
        return sum(item.size for item in self.missing_files)


def reviewed_plan(database, selection):
    """Bind the scope to the exact pinned publisher database before planning."""
    size = native._regular(database)
    if not 0 < size <= scope.MAX_DATABASE_BYTES:
        raise scope.ScopeError("Invalid reviewed channel metadata size")
    if native._hash(database, size) != selection.metadata_sha256:
        raise scope.ScopeError("Channel metadata differs from reviewed selection")
    return native._plan(database, selection)


def _stored_file(content_root, item, parents=None, *, strict=False):
    """Check file presence without a library scan or rereading unchanged bytes.

    Only native records marked available are eligible for reuse. This is an
    estimate; the native importer remains responsible for resource integrity.
    """
    root = Path(content_root)
    path = root / "storage" / item.storage_path
    try:
        for parent in (root, root/"storage", path.parent.parent, path.parent):
            if parents is not None and parent in parents:
                valid = parents[parent]
            else:
                valid = stat.S_ISDIR(parent.lstat().st_mode)
                if parents is not None:
                    parents[parent] = valid
            if not valid:
                if strict:
                    raise scope.ScopeError("Unsafe native content store directory")
                return False
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode):
            if strict:
                raise scope.ScopeError("Unsafe native content store file")
            return False
        return info.st_size == item.size
    except FileNotFoundError:
        return False
    except OSError:
        if strict:
            raise
        return False


def plan_delta(database, selection, registry, content_root, *, previous=None, check_files=True, progress=None, validate_paths=False):
    """Compute the selection and media delta from native file identities.

    Never infer download size from aggregate installed/selected byte counts.
    The native importer's supplementary thumbnail planning may add work.
    """
    selected = reviewed_plan(database, selection)
    desired = scope.resource_ids(database, selection.channel_id, selection.nodes,
                                 allow_full=selection.allow_full)
    with registry._database() as conn:
        available = set()
        checksums = tuple(dict.fromkeys(item.checksum for item in selected.files))
        for start in range(0, len(checksums), 500):
            batch = checksums[start:start+500]
            placeholders = ",".join("?" for _ in batch)
            available.update(conn.execute(
                "SELECT id, extension FROM content_localfile WHERE available=1 "
                "AND id IN (" + placeholders + ")", batch))
        if previous is None:
            current = {row[0] for row in conn.execute(
                "SELECT id FROM content_contentnode WHERE channel_id=? "
                "AND available=1 AND kind!='topic' LIMIT ?",
                (selection.channel_id, scope.MAX_RESOURCES + 1))}
        else:
            old_database, old_selection = previous
            if old_selection.channel_id != selection.channel_id:
                raise scope.ScopeError("Channel identity changed")
            reviewed_plan(old_database, old_selection)
            current = scope.resource_ids(old_database, old_selection.channel_id,
                                         old_selection.nodes, allow_full=old_selection.allow_full)
        if len(current) > scope.MAX_RESOURCES:
            raise scope.ScopeError("Native resource inventory exceeds limit")
    missing = []
    parents = {}
    total = len(selected.files)
    if progress:
        progress(0, total)
    for index, item in enumerate(selected.files, 1):
        exists = _stored_file(content_root, item, parents, strict=validate_paths) if check_files else True
        if ((item.checksum, item.extension) not in available or not exists):
            missing.append(item)
        if progress:
            progress(index, total)
    missing = tuple(missing)
    return Delta(selected, frozenset(desired-current), frozenset(current-desired),
                 missing, selected.total_bytes-sum(item.size for item in missing),
                 tuple(item for item in missing if (item.checksum, item.extension) in available))


def import_arguments(selection):
    """Use native scoped remote imports, never a private complete media package."""
    base = native.validate_base(selection.base_url).removesuffix("/content/")
    nodes = ",".join(scope._id(node) for node in selection.nodes)
    return ("importcontent", "--node_ids", nodes, "--fail-on-error",
            "network", scope._id(selection.channel_id), "--baseurl", base)


def remove_arguments(old, selected):
    """Restrict native removal to old scope minus the complete retained scope.

    Native unused-file collection is global. The caller must protect all
    installed-but-hidden channels before executing this command.
    """
    if old.channel_id != selected.channel_id or old.version != selected.version:
        raise scope.ScopeError("Scoped removal requires the same channel edition")
    return ("deletecontent", "--node_ids", ",".join(scope._id(n) for n in old.nodes),
            "--exclude_node_ids", ",".join(scope._id(n) for n in selected.nodes),
            scope._id(selected.channel_id))


def visibility_arguments(selection, enabled):
    """Use Kolibri's own annotation routines, not ad-hoc database writes.

    Values embedded in the native interpreter are validated identifiers only.
    """
    cid = scope._id(selection.channel_id)
    nodes = [scope._id(node) for node in selection.nodes]
    if enabled:
        code = ("from kolibri.core.content.utils.annotation import update_content_metadata; "
                f"update_content_metadata({cid!r}, node_ids={nodes!r})")
    else:
        code = ("from kolibri.core.content.utils.annotation import set_content_invisible; "
                f"set_content_invisible({cid!r}, None, None, False)")
    return ("shell", "-c", code)


def scope_present(registry, database, selection):
    """Verify native channel version and exact visible leaf selection."""
    from .kolibri_publication import verify_live_scope
    reviewed_plan(database, selection)
    with registry._database() as conn:
        row = conn.execute("SELECT version FROM content_channelmetadata WHERE id=?",
                           (selection.channel_id,)).fetchone()
        if row != (selection.version,):
            raise scope.ScopeError("Native channel edition differs from reviewed selection")
    verify_live_scope(registry, database, selection)


def protect_hidden(registry, installed, published, resolve, manage):
    """Temporarily restore hidden selections before native global cleanup.

    Must be called only while the publication transaction is pending. Each
    hidden selection is verified before cleanup, and the caller must re-hide
    it and verify every remaining visible scope before acknowledgement.
    """
    if not registry.pending.exists():
        raise ValueError("Native cleanup requires a closed publication transaction")
    restored = []
    for sid in installed.keys() - published.keys():
        database, selection = resolve(sid, installed[sid])
        manage(*visibility_arguments(selection, True))
        scope_present(registry, database, selection)
        restored.append((sid, selection))
    return restored


def hide_restored(registry, restored, manage):
    if not registry.pending.exists():
        raise ValueError("Native visibility requires a closed publication transaction")
    for _, selection in restored:
        manage(*visibility_arguments(selection, False))


def validate_store_paths(content_root, files):
    """Fail closed on linked or non-directory ancestors before native writes."""
    root = Path(content_root)
    checked = set()
    for item in files:
        path = root/"storage"/item.storage_path
        for parent in (root, root/"storage", path.parent.parent, path.parent):
            if parent in checked:
                continue
            try:
                info = parent.lstat()
            except FileNotFoundError:
                continue
            if not stat.S_ISDIR(info.st_mode):
                raise scope.ScopeError("Unsafe native content store directory")
            checked.add(parent)
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        if not stat.S_ISREG(info.st_mode):
            raise scope.ScopeError("Unsafe native content store file")


def invalidate_missing_arguments(files):
    """Mark missing native resource identities unavailable before import.

    Kolibri otherwise assumes availability flags from the database even when
    a backing file was removed. Native import owns their verified replacement.
    """
    checksums = sorted({scope._id(item.checksum) for item in files})
    for start in range(0, len(checksums), 200):
        chunk = checksums[start:start+200]
        code = ("from kolibri.core.content.models import LocalFile; "
                f"LocalFile.objects.filter(id__in={chunk!r}).update(available=False)")
        yield ("shell", "-c", code)
