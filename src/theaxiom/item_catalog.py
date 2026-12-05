"""Bounded, private multi-item catalog snapshots and selection.

Discovery metadata is not verification, acquisition, or publication state.
Adapters return normalized records; only a complete validated refresh may
replace a snapshot. Selection survives upstream removal and metadata changes.
"""
from copy import deepcopy
from functools import lru_cache
import json
import os
import re
import stat
import tempfile
import threading
import time

from . import storage_settings

MAX_ITEMS = 5000
MAX_BYTES = 16 * 1024 * 1024
MAX_PAGE = 100
MAX_FIELD = 2048
STALE_AFTER = 48 * 60 * 60
LOCK = threading.RLock()
ID = re.compile(r"[a-z0-9][a-z0-9-]{0,62}\Z")
ITEM_FIELDS = {"id", "title", "description", "places", "keywords", "edition",
               "format", "rights", "rights_confirmed", "detail_url"}


def _path(provider):
    if not isinstance(provider, str) or not ID.fullmatch(provider):
        raise ValueError("Invalid catalog provider")
    return storage_settings.SETTINGS_PATH.with_name("item-catalog-" + provider + ".json")


_INVALID_TEXT = re.compile(r"[\x00-\x1f\ud800-\udfff]")


def _text(value):
    # Scan in the regex engine rather than invoking Python for every character.
    return (isinstance(value, str) and len(value) <= MAX_FIELD
            and _INVALID_TEXT.search(value) is None)


def validate_item(item):
    if (not isinstance(item, dict) or set(item) != ITEM_FIELDS
            or not isinstance(item["id"], str) or not ID.fullmatch(item["id"])
            or not item["title"] or type(item["rights_confirmed"]) is not bool):
        raise ValueError("Invalid catalog item")
    for key in ITEM_FIELDS - {"places", "keywords", "rights_confirmed"}:
        if not _text(item[key]):
            raise ValueError("Invalid catalog text")
    for key in ("places", "keywords"):
        if (not isinstance(item[key], list) or len(item[key]) > 64
                or not all(_text(value) for value in item[key])):
            raise ValueError("Invalid catalog labels")
    if not item["detail_url"].startswith("https://"):
        raise ValueError("Invalid catalog provenance")
    return item


def _items(items):
    if not isinstance(items, list) or len(items) > MAX_ITEMS:
        raise ValueError("Catalog exceeds item limit")
    result = {}
    for item in items:
        validate_item(item)
        if item["id"] in result:
            raise ValueError("Duplicate catalog identity")
        result[item["id"]] = item
    return result


def _read_snapshot(provider):
    path = _path(provider)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077
                or info.st_nlink != 1 or info.st_size > MAX_BYTES):
            raise ValueError("Unsafe catalog snapshot")
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Catalog snapshot exceeds byte limit")
    return raw


def _decode_snapshot(raw):
    try:
        state = json.loads(raw)
        if (set(state) != {"version", "revision", "checked_at", "items", "selected", "retained"}
                or state["version"] != 1
                or type(state["revision"]) is not int or state["revision"] < 0
                or type(state["checked_at"]) not in (int, float)
                or not 0 < state["checked_at"] <= time.time()):
            raise ValueError("Invalid catalog snapshot")
        _items(state["items"])
        _items(state["selected"])
        _items(state["retained"])
    except (KeyError, TypeError, RecursionError) as exc:
        raise ValueError("Invalid catalog snapshot") from exc
    return state


def _load(provider):
    raw = _read_snapshot(provider)
    if raw is None:
        return dict(version=1, revision=0, checked_at=None, items=[], selected=[], retained=[])
    return _decode_snapshot(raw)


@lru_cache(maxsize=2)
def _reviewed_snapshot(raw):
    """Reuse parsing only for exactly identical, freshly read private bytes."""
    state = _decode_snapshot(raw)
    reviewed = {item["id"]: item for item in state["retained"]}
    reviewed.update((item["id"], item) for item in state["selected"])
    return state["checked_at"], reviewed


def reviewed_selection(provider):
    """Public discovery needs reviewed items, never the entire upstream catalog."""
    with LOCK:
        raw = _read_snapshot(provider)
        if raw is None:
            return {}
        checked_at, reviewed = _reviewed_snapshot(raw)
        if not 0 < checked_at <= time.time():
            raise ValueError("Invalid catalog snapshot")
        # Cached dictionaries must not escape into caller-owned mutable state.
        return deepcopy(reviewed)


def _save(provider, state):
    payload = json.dumps(state, ensure_ascii=False, allow_nan=False).encode("utf-8")
    if len(payload) > MAX_BYTES:
        raise ValueError("Catalog snapshot exceeds byte limit")
    path = _path(provider)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temporary = tempfile.mkstemp(prefix=".item-catalog-", dir=path.parent)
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


def replace(provider, items):
    """Atomically replace discovery only; never replace selected item metadata."""
    _items(items)
    with LOCK:
        state = _load(provider)
        state.update(items=items, checked_at=time.time(), revision=state["revision"] + 1)
        _save(provider, state)
        return state["revision"]


class RevisionConflict(ValueError):
    pass


def select(provider, revision, ids, enabled, *, restore_retained=False):
    """Persist a bounded bulk selection without triggering content operations."""
    if (type(revision) is not int or type(enabled) is not bool
            or not isinstance(ids, list) or not 0 < len(ids) <= MAX_ITEMS
            or not all(isinstance(i, str) and ID.fullmatch(i) for i in ids)
            or len(set(ids)) != len(ids)):
        raise ValueError("Invalid catalog selection")
    with LOCK:
        state = _load(provider)
        if state["revision"] != revision:
            raise RevisionConflict("Catalog revision changed")
        current, selected, retained = _items(state["items"]), _items(state["selected"]), _items(state["retained"])
        available = current | retained if restore_retained else retained | current
        if any(i not in (available if enabled else selected) for i in ids):
            raise ValueError("Unknown catalog item")
        for i in ids:
            if enabled:
                selected.setdefault(i, available[i])
                retained.pop(i, None)
            else:
                retained[i] = selected.pop(i)
        state["selected"] = list(selected.values())
        state["retained"] = list(retained.values())
        _items(state["retained"])
        state["revision"] += 1
        _items(state["selected"])
        _save(provider, state)
        return state["revision"]


def adopt_current(provider, revision, item_id):
    """Explicitly accept changed discovery metadata for a selected item."""
    if type(revision) is not int or not isinstance(item_id, str) or not ID.fullmatch(item_id):
        raise ValueError("Invalid catalog metadata review")
    with LOCK:
        state = _load(provider)
        if state["revision"] != revision:
            raise RevisionConflict("Catalog revision changed")
        selected, current = _items(state["selected"]), _items(state["items"])
        if item_id not in selected or item_id not in current or selected[item_id] == current[item_id]:
            raise ValueError("No changed metadata available for the selected item")
        selected[item_id] = current[item_id]
        state["selected"] = list(selected.values())
        state["revision"] += 1
        _save(provider, state)
        return state["revision"]


def commit_reviewed(provider, previous, reviewed):
    """Record the exact metadata used for a verified replacement.

    Concurrent discovery may already have found a newer edition; do not
    silently accept it. Publication operations serialize selection changes.
    """
    validate_item(previous)
    validate_item(reviewed)
    if previous["id"] != reviewed["id"]:
        raise ValueError("Catalog item identity changed")
    with LOCK:
        state = _load(provider)
        selected, retained = _items(state["selected"]), _items(state["retained"])
        destination = selected if previous["id"] in selected else retained
        if destination.get(previous["id"]) != previous:
            raise RevisionConflict("Reviewed item changed during replacement")
        destination[reviewed["id"]] = reviewed
        state["selected"] = list(selected.values())
        state["retained"] = list(retained.values())
        state["revision"] += 1
        _save(provider, state)
        return state["revision"]


def browse(provider, *, query="", place="", format="", selected_only=False, page=1, count=50):
    if (not all(_text(v) for v in (query, place, format))
            or type(selected_only) is not bool or type(page) is not int or page < 1
            or page > MAX_ITEMS or type(count) is not int or not 1 <= count <= MAX_PAGE):
        raise ValueError("Invalid catalog filters")
    with LOCK:
        state = _load(provider)
    current, selected = _items(state["items"]), _items(state["selected"])
    # Retain selected records missing upstream, including pinned old metadata.
    records = _items(state["retained"]) | current | selected
    matches = []
    for key, item in records.items():
        if selected_only and key not in selected:
            continue
        if place and place.casefold() not in {p.casefold() for p in item["places"]}:
            continue
        if format and format.casefold() != item["format"].casefold():
            continue
        haystack = " ".join([item["title"], item["description"], *item["places"],
                             *item["keywords"], item["edition"]]).casefold()
        if not all(term in haystack for term in query.casefold().split()):
            continue
        matches.append(dict(item, selected=key in selected, upstream_missing=key not in current,
                            metadata_changed=key in current and key in selected
                            and current[key] != selected[key]))
    matches.sort(key=lambda item: (item["title"].casefold(), item["id"]))
    start = (page - 1) * count
    stamp = state["checked_at"]
    return dict(revision=state["revision"], checked_at=stamp,
                stale=stamp is None or time.time() - stamp > STALE_AFTER,
                catalog_count=len(current), selected_count=len(selected),
                match_count=len(matches), page=page, count=count,
                items=matches[start:start + count])


def matching_ids(provider, **filters):
    with LOCK:
        ids = []
        page = 1
        while True:
            result = browse(provider, page=page, count=MAX_PAGE, **filters)
            ids.extend(item["id"] for item in result["items"])
            if page * MAX_PAGE >= result["match_count"]:
                return ids
            page += 1


def selection_state(provider):
    """Read selection, discovery and retained reviewed metadata atomically."""
    with LOCK:
        state = _load(provider)
        # _load already validated all three lists, including unique identities.
        # Build indexes without repeating the full metadata validation pass.
        return (state["revision"], {item["id"]: item for item in state["selected"]},
                {item["id"]: item for item in state["items"]},
                {item["id"]: item for item in state["retained"]})


def selection(provider):
    return selection_state(provider)[:3]


def retained_items(provider):
    """Return previously reviewed metadata for deselected items."""
    with LOCK:
        return _items(_load(provider)["retained"])


def select_matching(provider, revision, enabled, *, restore_retained=False, **filters):
    """Apply a reviewed filter to all matching pages, not only visible rows."""
    with LOCK:
        state = _load(provider)
        if state["revision"] != revision:
            raise RevisionConflict("Catalog revision changed")
        ids = []
        page = 1
        while True:
            result = browse(provider, page=page, count=MAX_PAGE, **filters)
            ids.extend(item["id"] for item in result["items"] if item["selected"] != enabled
                       and (not enabled or not item["upstream_missing"]))
            if page * MAX_PAGE >= result["match_count"]:
                break
            page += 1
        return select(provider, revision, ids, enabled, restore_retained=restore_retained) if ids else revision
