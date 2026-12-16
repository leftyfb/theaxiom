"""Background search maintenance and public results for issue #371."""
import hashlib
import io
import json
import threading
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest
from jinja2 import Environment, FileSystemLoader

from theaxiom import admin_api, document_search as docs, search, storage_settings


@pytest.mark.parametrize("kind", ["pdf", "epub"])
def test_background_first_search_and_atomic_refresh(tmp_path, monkeypatch, kind):
    monkeypatch.setattr(storage_settings, "SETTINGS_PATH", tmp_path / "storage.json")
    monkeypatch.setattr(docs, "_failed", {})
    data = b"document"
    digest = hashlib.sha256(data).hexdigest()
    artifact = dict(filename=f"guide.{digest}.{kind}", sha256=digest, bytes=len(data))
    route = dict(artifact=artifact, kind=kind, name="Guide", path="/guide")
    documents = [(artifact, kind)]
    stop = threading.Event()
    builds = []

    @contextmanager
    def installed(pin, verify):
        yield io.BytesIO(data)

    adapter = docs.pdf_source if kind == "pdf" else docs.epub_source
    monkeypatch.setattr(adapter, "installed", installed)

    def extract(*args, **kwargs):
        builds.append(kind)
        if len(builds) > 1:
            assert docs.search_document(route, "original").results
            docs.refresh(documents, stop)  # overlapping sweep must not build
        sections = {1: [[1, "original"]], 2: [[0, "invalid"]], 3: [[1, "updated"]]}
        return SimpleNamespace(stdout=json.dumps(dict(sections=sections[len(builds)], partial=False)))

    monkeypatch.setattr(docs.subprocess, "run", extract)
    docs.refresh(documents, stop)
    assert docs.search_document(route, "original").results
    docs.refresh(documents, stop)
    assert builds == [kind]
    monkeypatch.setattr(docs, "INDEX_VERSION", docs.INDEX_VERSION + 1)
    docs.refresh(documents, stop)
    assert docs.search_document(route, "original").results
    assert docs._load(dict(artifact, sha256="0" * 64)) is None
    docs.refresh(documents, stop)
    assert docs.search_document(route, "updated").results
    assert not docs.search_document(route, "original").results
    assert len(builds) == 3


def test_sweep_discovers_only_searchable_publications(monkeypatch):
    enabled = {"active": True, "disabled": True, "removed": True}
    rows = [dict(source_id=sid, configuration=dict(
        format="pdf", search_enabled="no" if sid == "disabled" else "yes"))
        for sid in ("active", "private", "disabled")]
    monkeypatch.setattr(admin_api, "SOURCE_CATALOG", SimpleNamespace(get=lambda: dict(sources=rows)))
    monkeypatch.setattr(admin_api.publication, "load", lambda: enabled)
    monkeypatch.setattr(admin_api.pdf_source, "pin", lambda sid, config: sid)
    assert list(admin_api._published_documents()) == [("active", "pdf")]
    enabled.clear()
    assert not list(admin_api._published_documents())


def test_results_before_coverage_and_single_empty_message():
    env = Environment(loader=FileSystemLoader(Path(__file__).resolve().parents[1] / "templates"),
                      autoescape=True)
    template = env.get_template("search.html.j2")
    empty = dict(source_id="empty", name="Empty source", status="ok", results=[])
    pending = dict(empty, name="Pending source", status="indexing")
    ready = dict(empty, name="Ready source", source_id="ready",
                 results=[search.Result("Known match", "/guide")])

    def render(groups):
        return template.render(query="water", selected={}, sources=groups, groups=groups)

    html = render([pending, empty, ready])
    assert html.index("Known match") < html.index("Indexing in progress")
    assert "Empty source" not in html and "No results found" not in html
    assert render([empty, empty]).count("No results found") == 1
    assert "No results found" not in render([pending])
