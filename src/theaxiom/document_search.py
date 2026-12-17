"""Private, digest-bound document text indexes for offline library search."""
import hashlib
import io
import json
import logging
import os
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import zipfile

from . import epub_source, pdf_source, storage_settings

MAX_INDEX_BYTES = 2 * 1024 * 1024
MAX_TEXT = 240_000
MAX_SECTIONS = 1500
WORKER = threading.Lock()
INDEX_VERSION = 2
_changed = threading.Condition()
_pending = {}
_previous = {}
_failed = {}
_reasons = {}
_KNOWN_REASONS = {
    "Document changed", "Invalid document index", "Invalid document sections",
    "Document index exceeds size limit",
}
_active = None
_recovering = False
_counts = dict(built=0, skipped=0, failed=0)


def status():
    """Cheap authenticated progress snapshot, with no catalog or disk reads."""
    with _changed:
        return dict(_counts, running=int(_active is not None), queued=len(_pending),
                    checking=_recovering)


def failures():
    """Failed documents as (document id, pinned sha256, safe reason), from memory only."""
    return [(target.stem, sha256, _reasons.get(target.stem, "Indexing failed"))
            for target, sha256 in list(_failed.items())]


def _reason(exc):
    """A short explanation that never includes paths, arguments or document text."""
    if isinstance(exc, subprocess.TimeoutExpired):
        return "Text extraction timed out; the document is very large or complex"
    if isinstance(exc, subprocess.CalledProcessError):
        if exc.returncode == -signal.SIGXCPU:
            return "Text extraction ran past its time limit; the document is very large or complex"
        if exc.returncode < 0:
            return "Text extraction was stopped; it may have used too much memory"
        return "Text could not be extracted; the file may be damaged, encrypted or unsupported"
    if isinstance(exc, subprocess.SubprocessError):
        return "Text extraction could not be started"
    if isinstance(exc, json.JSONDecodeError):
        return "Text extraction returned unreadable output"
    if isinstance(exc, (ValueError, TypeError, RecursionError)):
        message = str(exc)
        return message if message in _KNOWN_REASONS else "Extracted text was not valid"
    return "The document file could not be read"


def _reset_if_idle():
    if not _recovering and not _pending and _active is None:
        _counts.update(built=0, skipped=0, failed=0)


def rebuild(documents):
    """Force a rebuild, coalescing duplicates with already scheduled work."""
    with _changed:
        _reset_if_idle()
        for artifact, kind in documents:
            target = _path(artifact)
            if artifact != _active:
                _pending[target] = (artifact, kind, True)
        _changed.notify()
        return status()


class IndexPending(ValueError):
    pass


class NoText(ValueError):
    pass


def _path(artifact):
    sid, _, _ = artifact["filename"].split(".")
    return storage_settings.SETTINGS_PATH.with_name("document-search-v1") / (sid + ".json")


def _load(artifact):
    target = _path(artifact)
    try:
        fd = os.open(target, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_mode & 0o077
                    or info.st_size > MAX_INDEX_BYTES):
                return None
            raw = stream.read(MAX_INDEX_BYTES + 1)
        if len(raw) > MAX_INDEX_BYTES:
            return None
        data = json.loads(raw)
        return _validate(data, artifact)
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        return None


def _validate(data, artifact):
    try:
        identity = [artifact["filename"], artifact["sha256"], artifact["bytes"]]
        if (not isinstance(data, dict) or data["artifact"] != identity or not isinstance(data["sections"], list)
                or len(data["sections"]) > MAX_SECTIONS or type(data["partial"]) is not bool):
            return None
        for number, text in data["sections"]:
            if type(number) is not int or not 1 <= number <= MAX_SECTIONS or not isinstance(text, str):
                return None
        return data
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        return None


def _index(artifact, kind, target):
    try:
        adapter = pdf_source if kind == "pdf" else epub_source
        with adapter.installed(artifact, verify=False) as stream:
            data = stream.read(artifact["bytes"] + 1)
        if len(data) != artifact["bytes"] or hashlib.sha256(data).hexdigest() != artifact["sha256"]:
            raise ValueError("Document changed")
        completed = subprocess.run(
            [sys.executable, "-m", "theaxiom.document_search", kind],
            input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=150, check=True,
        )
        extracted = json.loads(completed.stdout)
        if not isinstance(extracted, dict):
            raise ValueError("Invalid document index")
        extracted["version"] = INDEX_VERSION
        extracted["artifact"] = [artifact["filename"], artifact["sha256"], artifact["bytes"]]
        if _validate(extracted, artifact) is None:
            raise ValueError("Invalid document sections")
        raw = json.dumps(extracted, ensure_ascii=False).encode("utf-8")
        if len(raw) > MAX_INDEX_BYTES:
            raise ValueError("Document index exceeds size limit")
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd, temp = tempfile.mkstemp(dir=target.parent, prefix=".index-")
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(raw)
            os.replace(temp, target)
        finally:
            if os.path.exists(temp):
                os.unlink(temp)
        _failed.pop(target, None)
        _reasons.pop(target.stem, None)
        with _changed:
            if _previous.get(target, (None,))[0] == artifact:
                _previous.pop(target, None)
    except (OSError, ValueError, subprocess.SubprocessError, RecursionError, TypeError) as exc:
        _failed[target] = artifact["sha256"]
        _reasons[target.stem] = _reason(exc)
        logging.getLogger(__name__).warning("Document indexing failed for %s", target.stem)


def refresh(documents, shutdown, *, force=False):
    """Serialize sweeps. A failed document must not starve the rest."""
    global _active
    if not WORKER.acquire(blocking=False):
        return
    try:
        seen = set()
        for artifact, kind in documents:
            if shutdown.is_set():
                return
            target = _path(artifact)
            if target in seen:
                continue
            seen.add(target)
            current = None if force else _load(artifact)
            # Older valid indexes for this exact publication remain readable
            # until the replacement has been validated and atomically installed.
            if current is None or current.get("version") != INDEX_VERSION:
                with _changed:
                    _active = artifact
                _index(artifact, kind, target)
                outcome = "failed" if target in _failed else "built"
            else:
                outcome = "skipped"
            with _changed:
                _counts[outcome] += 1
                _active = None
    finally:
        with _changed:
            _active = None
        WORKER.release()


def cancel(stems):
    """Stop indexing: drop queued work and recorded failures for these document ids."""
    with _changed:
        for target in [target for target in _pending if target.stem in stems]:
            del _pending[target]
        for target in [target for target in _failed if target.stem in stems]:
            del _failed[target]
            _reasons.pop(target.stem, None)
        _changed.notify()


def schedule(artifact, kind, *, previous=None):
    """Coalesce publication events by source, retaining the latest pin."""
    if not artifact or kind not in {"pdf", "epub"}:
        return
    target = _path(artifact)
    with _changed:
        _reset_if_idle()
        if previous and _path(previous) == target:
            _previous[target] = (artifact, previous)
        else:
            _previous.pop(target, None)
        queued = _pending.get(target)
        _pending[target] = (artifact, kind, bool(queued and queued[0] == artifact and queued[2]))
        _changed.notify()


def start(documents):
    global _recovering
    shutdown = threading.Event()
    with _changed:
        _reset_if_idle()
        _recovering = True

    def run():
        global _recovering, _active
        # Repair missing indexes once after upgrade or interrupted extraction.
        # After startup the worker sleeps until a publication or rollback.
        try:
            refresh(documents(), shutdown)
        except Exception:
            logging.getLogger(__name__).exception("Document search recovery failed")
            with _changed:
                _counts["failed"] += 1
        finally:
            with _changed:
                _recovering = False
        while True:
            with _changed:
                _changed.wait_for(lambda: shutdown.is_set() or _pending)
                if shutdown.is_set():
                    return
                artifact, kind, force = _pending.pop(next(iter(_pending)))
                _active = artifact
            try:
                refresh([(artifact, kind)], shutdown, force=force)
            except Exception:
                logging.getLogger(__name__).exception("Document search indexing failed")
                with _changed:
                    _counts["failed"] += 1

    thread = threading.Thread(target=run, name="document-search-index", daemon=True)
    thread.start()

    def stop():
        with _changed:
            shutdown.set()
            _changed.notify_all()
        thread.join(timeout=2)

    return stop


def search_document(route, query):
    from .search import MAX_RESULTS, Page, Result

    artifact, kind = route["artifact"], route["kind"]
    skip = route.get("offset", 0)
    needle = query.casefold()
    # Catalog metadata is already local and publication-gated by the shared
    # coordinator. It must remain searchable even for image-only documents.
    metadata = " · ".join(value for value in (
        route.get("name", ""), route.get("author", ""), route.get("description", "")
    ) if value)
    metadata_match = needle in metadata.casefold()
    matches = []
    if metadata_match:
        if skip:
            skip -= 1
        else:
            href = route["path"] + ("#page=1" if kind == "pdf" else "/chapter/0")
            matches.append(Result(f"{route['name']} · Document details", href, metadata[:600]))
    data = _load(artifact)
    if data is None and artifact:
        # Only a verified edition switch may authorize the previous index.
        # Ordinary publication and reused source IDs never inherit old text.
        with _changed:
            current, previous = _previous.get(_path(artifact), (None, None))
        if current == artifact and previous:
            data = _load(previous)
            if data is not None:
                data["partial"] = True
    if data is None:
        if metadata_match:
            return Page(matches, partial=True)
        if artifact and _failed.get(_path(artifact)) == artifact["sha256"]:
            raise ValueError("Document indexing temporarily unavailable")
        raise IndexPending
    if not data["sections"]:
        if metadata_match:
            return Page(matches, partial=data["partial"])
        raise NoText
    for number, content in data["sections"]:
        offset = content.casefold().find(needle)
        if offset < 0:
            continue
        if skip:
            skip -= 1
            continue
        if len(matches) == MAX_RESULTS:
            return Page(matches, has_more=True, partial=data["partial"])
        href = route["path"] + (f"#page={number}" if kind == "pdf" else f"/chapter/{number - 1}")
        snippet = content[max(0, offset - 70):offset + len(query) + 100]
        label = "Page" if kind == "pdf" else "Chapter"
        matches.append(Result(f"{route['name']} · {label} {number}", href, snippet))
    return Page(matches, partial=data["partial"])


def _sections(data, kind):
    if kind == "pdf":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted:
            return [], False
        pages = reader.pages
        texts = (pages[i].extract_text() or "" for i in range(min(len(pages), MAX_SECTIONS)))
        return _bound(texts, len(pages))
    metadata = epub_source.inspect(data)
    chapters = metadata["chapters"]
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        def chapter_text(path):
            root = epub_source._xml(archive, path)
            body = root.find(epub_source.XHTML + "body")
            if body is None:
                return ""
            for parent in body.iter():
                for child in list(parent):
                    if child.tag.rsplit("}", 1)[-1] in epub_source.DROP_TAGS:
                        parent.remove(child)
            return " ".join(body.itertext())

        return _bound((chapter_text(path) for path in chapters[:MAX_SECTIONS]), len(chapters))


def _bound(texts, total):
    sections = []
    remaining = MAX_TEXT
    for number, text in enumerate(texts, 1):
        text = " ".join(text.split())
        if text:
            sections.append((number, text[:remaining]))
            remaining -= len(text)
        if remaining <= 0:
            return sections, remaining < 0 or number < total
    return sections, total > MAX_SECTIONS


def _main():
    import resource

    memory = 1024 * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
    resource.setrlimit(resource.RLIMIT_CPU, (120, 120))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    kind = sys.argv[1]
    limit = pdf_source.MAX_STREAM_BYTES if kind == "pdf" else pdf_source.MAX_BYTES
    data = sys.stdin.buffer.read(limit + 1)
    if kind not in {"pdf", "epub"} or not 0 < len(data) <= limit:
        return 1
    sections, partial = _sections(data, kind)
    print(json.dumps(dict(sections=sections, partial=partial)))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
