"""Persistent publication intent and fail-closed serving policy."""
import http.client
import json
import os
import tempfile
import threading
import re
import xml.etree.ElementTree as ET
from urllib.parse import urlsplit, quote
from pathlib import Path

from . import catalog_store, storage_settings, source_activity, job_logging

LOCK = threading.RLock()
def state_path():
    return storage_settings.SETTINGS_PATH.with_name("publication.json")


def snapshot():
    """Atomic file snapshot for advisory admin display only, never authorization.

    A download holds LOCK for its transaction; status polling must not wait
    for the transfer. Writers replace the complete publication file atomically.
    """
    try:
        data = json.loads(state_path().read_text())
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict) or any(not catalog_store.ID_RE.fullmatch(k) or type(v) is not bool
                                         for k, v in data.items()):
        raise ValueError("invalid publication state")
    return data


def load():
    with LOCK:
        return snapshot()


def save(source_id, enabled):
    if not catalog_store.ID_RE.fullmatch(source_id) or type(enabled) is not bool:
        raise ValueError("invalid publication request")
    operation = "publish" if enabled else "unpublish"
    with job_logging.operation(source_id, None, operation, "publication"):
        _save(source_id, enabled)


def _save(source_id, enabled):
    with LOCK:
        data = load()
        changed = bool(data.get(source_id)) != enabled
        if enabled:
            data[source_id] = enabled
        else:
            data.pop(source_id, None)
        target = state_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(data).encode()
        if changed:
            source_activity.prepare_write(target, payload, sid=source_id, name=source_activity.source_name(source_id),
                                          action="published" if enabled else "unpublished")
        elif source_activity.path().exists():
            source_activity.reconcile_write(target)
        fd, name = tempfile.mkstemp(prefix=".publication-", dir=target.parent)
        try:
            with os.fdopen(fd, "w") as stream:
                os.fchmod(stream.fileno(), 0o600)
                stream.write(payload.decode())
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, target)
        finally:
            Path(name).unlink(missing_ok=True)
        if changed:
            source_activity.reconcile_write(target)


# Generic Kiwix book IDs are derived from verified digest-suffixed filenames.
# Keep this separate from catalog source IDs, which must never contain dots.
GENERIC_BOOK_ID_RE = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.[a-f0-9]{64}\Z")


def valid_book_id(book_id):
    return isinstance(book_id, str) and bool(GENERIC_BOOK_ID_RE.fullmatch(book_id))


def reader_names(route, *, multiple=True):
    """Return a bounded validated OPDS snapshot, never following remote links."""
    connection = http.client.HTTPConnection("127.0.0.1", route["port"], timeout=2)
    try:
        connection.request("GET", route["path"] + ("catalog/v2/entries?count=101" if multiple else "catalog/v2/entries?count=2"))
        response = connection.getresponse()
        if response.status != 200:
            return None
        data = response.read(262145)
        if len(data) > 262144 or b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
            return None
        root = ET.fromstring(data)
        entries = root.findall("{http://www.w3.org/2005/Atom}entry")
        if not entries or len(entries) > (100 if multiple else 1):
            return None
        prefix = route["path"] + "content/"
        names = set()
        for entry in entries:
            entry_names = set()
            for link in entry.findall("{http://www.w3.org/2005/Atom}link"):
                href = link.get("href", "")
                u = urlsplit(href)
                if u.scheme or u.netloc or u.query or u.fragment or not u.path.startswith(prefix):
                    continue
                name = u.path[len(prefix):].rstrip("/")
                if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,200}", name):
                    entry_names.add(name)
            # An ambiguous entry can never authenticate a reader destination.
            if len(entry_names) != 1:
                return None
            name = next(iter(entry_names))
            names.add(name)
        return frozenset(names)
    except (OSError, http.client.HTTPException, ET.ParseError, ValueError):
        return None
    finally:
        connection.close()


def reader_location(route, book_id=None):
    """Resolve a single local book using the existing fail-closed OPDS rules."""
    if book_id is not None and not valid_book_id(book_id):
        return None
    names = reader_names(route, multiple=book_id is not None)
    if not names:
        return None
    if book_id is not None:
        names = names & {book_id}
    if len(names) != 1:
        return None
    return route["path"] + "viewer#" + quote(next(iter(names)), safe="") + "/"
