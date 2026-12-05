"""Managed source catalog selection stays private and does not acquire content."""
from theaxiom import item_catalog, nps_catalog, publication, acquisition_queue
from test_source_profiles_http import app, source  # noqa: F401
from test_item_catalog import response


def test_managed_catalog_browse_select_and_bulk(app):  # noqa: F811
    request, _ = app
    sid = nps_catalog.PROVIDER
    _, _, rows = nps_catalog.parse_page(response(1, 5), 1, 5)
    item_catalog.replace(sid, rows)
    catalog = request("/api/sources")
    assert source(catalog, sid)["adapter"] == "catalog"
    assert not source(catalog, sid)["installed_verified"]
    assert source(catalog, sid)["catalog_status"] == dict(downloaded=0, published=0, bytes=0, unavailable=0)
    assert source(catalog, sid)["download_filter"] == "not-downloaded"
    assert source(catalog, sid)["publication_filter"] == "unpublished"
    assert "data-item-catalog" in request("/admin")
    def action(name, **fields):
        return request("/api/item-catalog", dict(source_id=sid, action=name, **fields))
    result = action("browse", query="Alaska", count=2)
    assert result["match_count"] == 3 and len(result["items"]) == 2
    assert result["selected_count"] == 0 and not any(row["selected"] for row in result["items"])
    assert action("browse", query="Map")["selected_count"] == 0
    selected = action("select-matching", revision=result["revision"], enabled=True,
                      filters={"query":"Alaska"})
    assert selected["selected_count"] == 3
    result = action("browse", selected_only=True, page=2, count=2)
    assert len(result["items"]) == 1
    result = action("select", revision=result["revision"], ids=[result["items"][0]["id"]], enabled=False,
                    filters=dict(query="Alaska", page=1, count=1))
    assert result["selected_count"] == 2
    assert result["match_count"] == 3 and len(result["items"]) == 1
    cleared = action("clear-selection", revision=result["revision"])
    assert cleared["selected_count"] == 0 and not any(row["selected"] for row in cleared["items"])
    assert not acquisition_queue.status() and not publication.load()
    assert "National Park Service Maps" not in request("/")
    request("/api/item-catalog", dict(source_id=sid, action="browse"), origin="", status=403)


from io import BytesIO
import threading
from theaxiom import admin_api, managed_catalog, pdf_source, pdf_transport, storage
from test_pdf_sources import disk, document  # noqa: F401


def test_catalog_document_lifecycle(app, disk, monkeypatch):  # noqa: F811
    request, _ = app
    provider = nps_catalog.PROVIDER
    _, _, rows = nps_catalog.parse_page(response(1, 5), 1, 5)
    revision = item_catalog.replace(provider, rows)
    item = next(i for i in rows if i["format"] == "pdf" and i["rights_confirmed"])
    sid = managed_catalog.child_id(provider, item["id"])
    data = document()
    monkeypatch.setattr(storage, "inspect_storage", lambda *a, **kw: dict(write_ready=True, free_bytes=10**10))
    monkeypatch.setattr(pdf_transport, "download", lambda sid, url, **kw: (
        pdf_source.install_stream(sid, BytesIO(data), max_bytes=kw["limit"]), ""))
    def action(name, **fields):
        return request("/api/item-catalog", dict(source_id=provider, action=name, **fields))
    selected = action("select", revision=revision, ids=[item["id"]], enabled=True)
    revision = selected["revision"]
    assert action("download", revision=revision, ids=[item["id"]])["queued"] == 1
    progress = action("browse", query="no matching maps")["download_summary"]
    assert progress["queued"] == 1 and progress["downloaded"] == 0
    # The acquisition transaction holds publication.LOCK; status must still respond.
    finished = threading.Event()
    observed = []
    def poll():
        observed.append(action("browse", query="no matching maps")["download_summary"])
        finished.set()
    with publication.LOCK:
        worker = threading.Thread(target=poll, daemon=True)
        worker.start()
        assert finished.wait(3), "catalog status blocked by acquisition lock"
    worker.join(timeout=3)
    assert observed[0]["queued"] == 1
    assert acquisition_queue.run_next(admin_api._execute_batch_job, threading.Event())
    assert acquisition_queue.status()[0]["state"] == "completed"
    assert len(managed_catalog.records(provider)) == 1
    parent = source(request("/api/sources"), provider)
    assert parent["installed_verified"] and parent["download_filter"] == "downloaded"
    assert parent["publication_filter"] == "unpublished"
    assert parent["catalog_status"] == dict(downloaded=1, published=0, bytes=len(data), unavailable=0)
    assert "1 downloaded · 0 published" in request("/admin")
    assert parent["artifact"] is None and parent["publication"] is None
    route = pdf_source.ROUTE_PREFIX + sid
    request(route, status=403)
    request(managed_catalog.ROUTE_PREFIX + provider + "?view=json", status=403)
    progress = action("browse", query="no matching maps")["download_summary"]
    assert progress["completed"] == progress["downloaded"] == progress["publishable"] == 1
    other = next(i for i in rows if i["id"] != item["id"])
    revision = action("select", revision=revision, ids=[other["id"]], enabled=True)["revision"]
    assert action("publish-selected", revision=revision) == dict(published=1, already_published=0, skipped=1, failed=0)
    assert action("publish-selected", revision=revision) == dict(published=0, already_published=1, skipped=1, failed=0)
    cleared = action("clear-selection", revision=revision)
    revision = cleared["revision"]
    assert cleared["selected_count"] == 0
    published_row = next(i for i in cleared["items"] if i["id"] == item["id"])
    assert published_row["published"] and not published_row["selected"]
    assert request(route + "/document.pdf", raw=True)[0] == data
    assert action("browse", query="no matching maps")["download_summary"]["published"] == 1
    revision = action("select", revision=revision, ids=[item["id"]], enabled=True)["revision"]
    parent = source(request("/api/sources"), provider)
    assert parent["publication_filter"] == "published"
    assert parent["catalog_status"]["published"] == 1
    assert "1 downloaded · 1 published" in request("/admin")
    assert item["title"] in request(managed_catalog.ROUTE_PREFIX + provider)
    catalog_path = managed_catalog.ROUTE_PREFIX + provider
    public = request(catalog_path + "?view=json")
    assert public == dict(items=[dict(title=item["title"], path=route, places=item["places"], edition=item["edition"])],
                          page=1, total=1, more=False, published_count=1)
    assert request(catalog_path + "?view=json&q=nonexistent")["items"] == []
    request(catalog_path + "?view=json&page=0", status=400)
    request(catalog_path + "?view=private", status=400)
    homepage = request("/")
    assert 'data-catalog-path="' + catalog_path + '"' in homepage
    assert route not in homepage
    assert request(route + "/document.pdf", raw=True)[0] == data
    # A direct update retains the current public map until the new file
    # has passed verification, then removes the superseded file.
    changed = dict(item, edition="2026-12-04")
    revision = item_catalog.replace(provider, [changed if i["id"] == item["id"] else i for i in rows])
    row = next(i for i in action("browse")["items"] if i["id"] == item["id"])
    assert row["update_available"] and not row["metadata_reviewable"] and row["published"]
    old = managed_catalog.pin(managed_catalog.records(provider)[sid])
    def broken(*args, **kwargs):
        raise ValueError("invalid replacement")
    monkeypatch.setattr(pdf_transport, "download", broken)
    assert action("update", revision=revision, ids=[item["id"]])["queued"] == 1
    assert acquisition_queue.run_next(admin_api._execute_batch_job, threading.Event())
    assert acquisition_queue.status()[0]["state"] == "failed"
    assert request(route + "/document.pdf", raw=True)[0] == data
    assert item_catalog.selection(provider)[1][item["id"]] == item
    # Trailing permitted PDF whitespace changes the digest without changing pages.
    newer = data + b"\n "
    monkeypatch.setattr(pdf_transport, "download", lambda sid, url, **kw: (
        pdf_source.install_stream(sid, BytesIO(newer), max_bytes=kw["limit"]), ""))
    assert action("update", revision=revision, ids=[item["id"]])["queued"] == 1
    assert acquisition_queue.run_next(admin_api._execute_batch_job, threading.Event())
    assert acquisition_queue.status()[0]["state"] == "completed"
    assert request(route + "/document.pdf", raw=True)[0] == newer
    assert not pdf_source.ready(old)
    assert publication.load()[sid]
    revision, selected, _ = item_catalog.selection(provider)
    assert selected[item["id"]] == changed
    # Unchanged discovery metadata does not imply unchanged PDF bytes.
    newest = newer + b" "
    from contextlib import nullcontext
    monkeypatch.setattr(pdf_transport, "open_pdf", lambda *a, **kw: nullcontext(BytesIO(newest)))
    assert action("check-content", revision=revision)["queued"] == 1
    assert acquisition_queue.run_next(admin_api._execute_batch_job, threading.Event())
    assert acquisition_queue.status()[0]["state"] == "completed"
    result = action("browse", query="no matching maps")
    assert result["download_summary"]["updatable"] == 1
    row = next(i for i in action("browse")["items"] if i["id"] == item["id"])
    assert row["content_changed"] and row["update_available"]
    assert request(route + "/document.pdf", raw=True)[0] == newer
    def checked_download(sid, url, **kw):
        return pdf_source.install_stream(sid, BytesIO(newest), max_bytes=kw["limit"],
            expected_sha256=kw["expected_sha256"], expected_size=kw["expected_size"]), ""
    monkeypatch.setattr(pdf_transport, "download", checked_download)
    assert action("update", revision=revision)["queued"] == 1
    assert acquisition_queue.run_next(admin_api._execute_batch_job, threading.Event())
    assert acquisition_queue.status()[0]["state"] == "completed"
    assert request(route + "/document.pdf", raw=True)[0] == newest
    assert action("browse")["download_summary"]["updatable"] == 0
    revision = item_catalog.selection(provider)[0]
    action("publish", revision=revision, item_id=item["id"], enabled=False)
    request(route, status=403)
    request(managed_catalog.ROUTE_PREFIX + provider + "?view=json", status=403)
    result = action("select", revision=revision, ids=[item["id"]], enabled=False)
    revision = result["revision"]
    row = next(i for i in result["items"] if i["id"] == item["id"])
    assert row["installed"] and not row["selected"] and row["can_publish"]
    result = action("publish", revision=revision, item_id=item["id"], enabled=True)
    revision = result["revision"]
    assert item["id"] not in item_catalog.selection(provider)[1]
    assert item_catalog.retained_items(provider)[item["id"]] == changed
    assert request(route + "/document.pdf", raw=True)[0] == newest
    row = next(i for i in result["items"] if i["id"] == item["id"])
    assert row["published"] and not row["selected"] and not row["can_publish"]
    action("publish", revision=revision, item_id=item["id"], enabled=False)
    preview = action("delete", revision=revision, item_id=item["id"])
    assert action("delete", revision=revision, item_id=item["id"], confirmation=preview["confirmation"])["deleted"] == 1
    assert not managed_catalog.records(provider)
    parent = source(request("/api/sources"), provider)
    assert not parent["installed_verified"] and parent["download_filter"] == "not-downloaded"
    assert parent["publication_filter"] == "unpublished"
    assert parent["catalog_status"]["downloaded"] == parent["catalog_status"]["published"] == 0


def test_catalog_accept_updated_metadata_without_acquisition(app):  # noqa: F811
    request, _ = app
    provider = nps_catalog.PROVIDER
    _, _, rows = nps_catalog.parse_page(response(1, 5), 1, 5)
    revision = item_catalog.replace(provider, rows)
    item = next(i for i in rows if i["format"] == "pdf" and i["rights_confirmed"])
    def action(name, **fields):
        return request("/api/item-catalog", dict(source_id=provider, action=name, **fields))
    revision = action("select", revision=revision, ids=[item["id"]], enabled=True)["revision"]
    changed = dict(item, title="Updated map title")
    revision = item_catalog.replace(provider, [changed if i["id"] == item["id"] else i for i in rows])
    row = action("browse", selected_only=True)["items"][0]
    assert row["metadata_changed"] and row["metadata_reviewable"] and not row["downloadable"]
    result = action("accept-metadata", revision=revision, item_id=item["id"])
    row = next(i for i in result["items"] if i["id"] == item["id"])
    assert row["title"] == changed["title"] and row["selected"] and row["downloadable"]
    assert not row["metadata_changed"] and not row["metadata_reviewable"]
    assert not acquisition_queue.status() and not publication.load()


def test_catalog_bulk_content_checks_and_updates_are_independent(app, disk, monkeypatch):  # noqa: F811
    from contextlib import nullcontext
    from theaxiom import catalog_content_check
    request, _ = app
    provider = nps_catalog.PROVIDER
    _, _, rows = nps_catalog.parse_page(response(1, 5), 1, 5)
    items = [row for row in rows if row["format"] == "pdf" and row["rights_confirmed"]][:2]
    assert len(items) == 2
    revision = item_catalog.replace(provider, rows)
    data = document()
    monkeypatch.setattr(storage, "inspect_storage", lambda *a, **kw: dict(write_ready=True, free_bytes=10**10))
    remote = {nps_catalog.document_candidate(item)["source_url"]: data for item in items}
    def download(sid, url, **kw):
        return pdf_source.install_stream(sid, BytesIO(remote[url]), max_bytes=kw["limit"],
            expected_sha256=kw["expected_sha256"], expected_size=kw["expected_size"]), ""
    monkeypatch.setattr(pdf_transport, "download", download)
    monkeypatch.setattr(pdf_transport, "open_pdf", lambda url, **kw: nullcontext(BytesIO(remote[url])))
    def action(name, **fields):
        return request("/api/item-catalog", dict(source_id=provider, action=name, **fields))
    def drain(count):
        for _ in range(count):
            assert acquisition_queue.run_next(admin_api._execute_batch_job, threading.Event())
    revision = action("select", revision=revision, ids=[i["id"] for i in items], enabled=True)["revision"]
    assert action("download", revision=revision)["queued"] == 2
    drain(2)
    assert action("publish-selected", revision=revision)["published"] == 2
    assert action("check-content", revision=revision)["queued"] == 2
    drain(2)
    assert action("browse")["download_summary"]["updatable"] == 0
    for url in remote:
        remote[url] = data + b" "
    assert action("check-content", revision=revision)["queued"] == 2
    assert action("browse")["download_summary"]["checking"] == 2
    drain(2)
    assert action("browse", count=1, query="not a matching title")["download_summary"]["updatable"] == 2
    assert action("update", revision=revision)["queued"] == 2
    # A publisher changing one file again after review must not replace it.
    remote[nps_catalog.document_candidate(items[0])["source_url"]] = data + b"  "
    drain(2)
    states = {job["source_id"]: job["state"] for job in reversed(acquisition_queue.status())}
    first, second = [managed_catalog.child_id(provider, item["id"]) for item in items]
    assert states[first] == "failed" and states[second] == "completed"
    assert request(pdf_source.ROUTE_PREFIX + first + "/document.pdf", raw=True)[0] == data
    assert request(pdf_source.ROUTE_PREFIX + second + "/document.pdf", raw=True)[0] == data + b" "
    assert publication.load()[first] and publication.load()[second]
    # The single-button update checks internally, replaces changed bytes
    # and skips the already current document without a separate check action.
    revision = item_catalog.selection(provider)[0]
    assert action("update-selected", revision=revision)["queued"] == 2
    drain(2)
    states = {job["source_id"]: job for job in reversed(acquisition_queue.status())}
    assert states[first]["state"] == states[second]["state"] == "completed"
    assert "already up to date" in states[second]["detail"]
    assert request(pdf_source.ROUTE_PREFIX + first + "/document.pdf", raw=True)[0] == data + b"  "
    assert request(pdf_source.ROUTE_PREFIX + second + "/document.pdf", raw=True)[0] == data + b" "
    assert publication.load()[first] and publication.load()[second]
    # Old evidence expires and cannot authorize a later byte replacement.
    monkeypatch.setattr(catalog_content_check, "MAX_AGE", -1)
    assert action("browse")["download_summary"]["updatable"] == 0
    request("/api/item-catalog", dict(source_id=provider, action="update",
        revision=item_catalog.selection(provider)[0]), status=409)


def test_non_pdf_catalog_lifecycle(app, disk, monkeypatch):  # noqa: F811
    from contextlib import nullcontext
    from theaxiom import catalog_asset
    from test_catalog_asset import real_jpeg, archive
    request, _ = app
    provider = nps_catalog.PROVIDER
    _, _, rows = nps_catalog.parse_page(response(1, 5), 1, 5)
    items = [dict(rows[0], format="jpeg", title="Panorama fixture"),
             dict(rows[1], format="zip", title="Illustrator archive fixture")]
    revision = item_catalog.replace(provider, items)
    contents = {"jpeg": real_jpeg(), "zip": archive()}
    remote = {nps_catalog.document_candidate(i)["source_url"]: contents[i["format"]] for i in items}
    monkeypatch.setattr(nps_catalog, "resolve_candidate", lambda item,candidate: candidate)
    monkeypatch.setattr(storage, "inspect_storage", lambda *a, **kw: dict(write_ready=True, free_bytes=10**10))
    monkeypatch.setattr(pdf_transport, "open_pdf", lambda url, **kw: nullcontext(BytesIO(remote[url])))
    def action(name, **fields):
        return request("/api/item-catalog", dict(source_id=provider, action=name, **fields))
    revision = action("select", revision=revision, ids=[i["id"] for i in items], enabled=True)["revision"]
    assert action("browse")["download_summary"]["downloadable"] == 2
    assert action("download", revision=revision)["queued"] == 2
    for _ in items:
        assert acquisition_queue.run_next(admin_api._execute_batch_job, threading.Event())
    assert all(j["state"] == "completed" for j in acquisition_queue.status())
    paths = {i["format"]: catalog_asset.ROUTE_PREFIX+managed_catalog.child_id(provider,i["id"]) for i in items}
    for path in paths.values():
        request(path, status=403)
        request(path+"/original", status=403)
    assert action("publish-selected", revision=revision)["published"] == 2
    assert "Fit" in request(paths["jpeg"])
    assert "Download original ZIP" in request(paths["zip"])
    for kind,path in paths.items():
        assert request(path+"/original", raw=True)[0] == contents[kind]
    assert paths["jpeg"] in request("/search?q=Panorama")
    assert paths["zip"] in request("/search?q=Illustrator")
    revision = action("clear-selection", revision=revision)["revision"]
    assert request(paths["jpeg"]+"/original", raw=True)[0] == contents["jpeg"]
    revision = action("select", revision=revision, ids=[i["id"] for i in items], enabled=True)["revision"]
    zip_url = nps_catalog.document_candidate(items[1])["source_url"]
    remote[zip_url] = archive(data=b"updated Illustrator source")
    assert action("update-selected", revision=revision)["queued"] == 2
    for _ in items:
        assert acquisition_queue.run_next(admin_api._execute_batch_job, threading.Event())
    assert request(paths["zip"]+"/original",raw=True)[0] == remote[zip_url]
    assert request(paths["jpeg"]+"/original",raw=True)[0] == contents["jpeg"]
    revision = item_catalog.selection(provider)[0]
    # Invalid update cannot replace the verified original or disturb publication.
    remote[zip_url] = b"not a zip"
    assert action("update-selected", revision=revision, ids=[items[1]["id"]])["queued"] == 1
    assert acquisition_queue.run_next(admin_api._execute_batch_job, threading.Event())
    assert acquisition_queue.status()[0]["state"] == "failed"
    assert request(paths["zip"]+"/original",raw=True)[0] == archive(data=b"updated Illustrator source")
    revision = item_catalog.selection(provider)[0]
    action("publish", revision=revision, item_id=items[0]["id"], enabled=False)
    request(paths["jpeg"], status=403)
    request(paths["jpeg"]+"/original", status=403)
    preview = action("delete", revision=revision, item_id=items[0]["id"])
    assert action("delete", revision=revision, item_id=items[0]["id"], confirmation=preview["confirmation"])["deleted"] == 1
    assert request(paths["zip"]+"/original", raw=True)[0] == archive(data=b"updated Illustrator source")


def test_public_catalog_batch_checks_files_without_reopening_directory_per_item(app, disk, monkeypatch):
    from contextlib import contextmanager
    from pathlib import Path
    provider = nps_catalog.PROVIDER
    _, _, rows = nps_catalog.parse_page(response(1, 5), 1, 5)
    items = [i for i in rows if i["format"] == "pdf" and i["rights_confirmed"]][:3]
    assert len(items) >= 2
    revision = item_catalog.replace(provider, rows)
    item_catalog.select(provider, revision, [i["id"] for i in items], True)
    records = {}
    for item in items:
        sid = managed_catalog.child_id(provider, item["id"])
        artifact = pdf_source.install_stream(sid, BytesIO(document()), max_bytes=128 * 1024 * 1024)
        config = dict(nps_catalog.document_candidate(item), sha256=artifact["sha256"],
                      expected_size_bytes=str(artifact["bytes"]))
        records[sid] = dict(source_id=sid, configuration=config)
        publication.save(sid, True)
    monkeypatch.setattr(managed_catalog, "records", lambda p: records)
    real_directory = pdf_source._directory
    opened = []
    @contextmanager
    def track(*args, **kwargs):
        opened.append(kwargs.get("format_name", "pdf"))
        with real_directory(*args, **kwargs) as result:
            yield result
    monkeypatch.setattr(pdf_source, "_directory", track)
    parent = {"configuration": {"format": "catalog", "catalog_provider": provider}}
    with publication.LOCK:
        assert len(managed_catalog.public_entries(parent, homepage=True)) == len(items)
    assert opened == ["pdf", "pdf"]
    from threading import Barrier, Lock
    gate = Barrier(2, timeout=5)
    lock = Lock()
    starts = []
    original_file = pdf_source._file

    @contextmanager
    def overlap(*args, **kwargs):
        with lock:
            starts.append(args[2])
            first_pair = len(starts) <= 2
        if first_pair:
            gate.wait()
        with original_file(*args, **kwargs) as stream:
            yield stream

    with monkeypatch.context() as scoped:
        scoped.setattr(pdf_source, "_file", overlap)
        with publication.LOCK:
            assert len(managed_catalog.public_entries(parent, homepage=True)) == len(items)
    assert len(starts) == len(items)
    sid = managed_catalog.child_id(provider, items[0]["id"])
    artifact = managed_catalog.pin(records[sid])
    with real_directory("library") as (directory, _, __):
        import os
        os.unlink(artifact["filename"], dir_fd=directory)
    with publication.LOCK:
        assert len(managed_catalog.public_entries(parent, homepage=True)) == len(items) - 1
    publication.save(managed_catalog.child_id(provider, items[1]["id"]), False)
    with publication.LOCK:
        assert len(managed_catalog.public_entries(parent, homepage=True)) == len(items) - 2
