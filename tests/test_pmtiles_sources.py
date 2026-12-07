import hashlib
from io import BytesIO
import struct
import zipfile

import pytest
from theaxiom import admin_api, catalog_store, pmtiles_source, zim_jobs, zim_source
from test_source_profiles_http import app, mutate
from test_zim_source import disk


def fixture():
    # Envelope-only fixture, never added to the production source catalog.
    header = bytearray(127)
    header[:8] = b"PMTiles\x03"
    struct.pack_into("<8Q", header, 8, 127, 1, 131, 2, 133, 0, 128, 3)
    header[97:102] = bytes([1, 1, 1, 0, 15])
    return bytes(header) + b"\x00abc{}"


def config(data):
    return dict(format="pmtiles", source_url="https://example.org/map.pmtiles",
                expected_size_bytes=str(len(data)), publisher_md5=hashlib.md5(data, usedforsecurity=False).hexdigest())


def test_overlay_configuration_is_part_of_archive_identity():
    data = fixture()
    overlay = dict(config(data), map_overlay="trails", map_overlay_layer="trails")
    assert zim_jobs.identity(overlay)["map_overlay_layer"] == "trails"
    with pytest.raises(ValueError, match="overlay"):
        zim_jobs.identity(dict(overlay, map_overlay_layer="../private"))
    with pytest.raises(ValueError, match="overlay"):
        zim_jobs.identity(dict(overlay, format="zim"))


def test_only_published_overlay_records_are_exposed(monkeypatch):
    records = [dict(source_id="a", configuration={"format": "pmtiles", "map_overlay": "trails",
                                                   "map_overlay_layer": "trails"}, profile={"title": "Trails"}),
               dict(source_id="b", configuration={"format": "pmtiles", "map_overlay": "contours",
                                                   "map_overlay_layer": "contours"}, profile={"title": "Contours"})]
    monkeypatch.setattr(pmtiles_source, "status", lambda record: {
        "published": record["source_id"] == "a", "path": "/api/library/pmtiles/" + record["source_id"]})
    assert pmtiles_source.published_overlays(records) == [{
        "id": "a", "role": "trails", "layer": "trails", "title": "Trails",
            "provider": "Other", "coverage": "Trails", "edition": "", "attribution": "",
            "archive": "/api/library/pmtiles/a/map.pmtiles"}]


def test_regional_map_coverage_is_short_without_losing_edition(monkeypatch):
    record=dict(source_id="ma", configuration={"format":"zip","map_overlay":"trails",
                                                "map_overlay_layer":"trails"},
                profile={"title":"USGS National Transportation Dataset (NTD) for Massachusetts (published 20260212) GeoPackage — trails",
                         "publisher":"US Geological Survey","edition":"2026-02-12"})
    monkeypatch.setattr(pmtiles_source,"status",lambda _:{"published":True,"path":"/api/library/pmtiles/ma"})
    [overlay]=pmtiles_source.published_overlays([record])
    assert overlay["coverage"]=="Massachusetts"
    assert overlay["edition"]=="2026-02-12"


def test_gis_package_prepares_verified_overlay(disk, monkeypatch):
    from theaxiom import map_conversion
    with BytesIO() as output:
        with zipfile.ZipFile(output, "w") as archive:
            archive.writestr("Shape/Trans_TrailSegment.shp", b"fixture")
        package = output.getvalue()
    map_bytes = fixture()
    def convert(source, target, **options):
        assert options["source_is_zip"] is True
        assert options["input_layer"] == "Trans_TrailSegment"
        assert options["provenance"] == (
            "https://example.org/product.zip (SHA-256: " + hashlib.sha256(package).hexdigest() + ")"
        )
        from pathlib import Path
        Path(target).write_bytes(map_bytes)
        return {"sha256": hashlib.sha256(map_bytes).hexdigest(), "bytes": len(map_bytes)}
    monkeypatch.setattr(map_conversion, "build", convert)
    fields = dict(format="zip", source_url="https://example.org/product.zip",
                  map_overlay="trails", map_overlay_layer="trails",
                  map_input_layer="Trans_TrailSegment", license="USGS public domain")
    artifact = zim_source.install_stream("gis-map", fields, BytesIO(package))
    job = dict(source_id="gis-map", state="completed", active=False, verified=True,
               configuration=zim_jobs.identity(fields), artifact=artifact)
    zim_jobs.save(job)
    assert zim_jobs.installed(job, fields) == artifact
    assert pmtiles_source.installed_overlay(job)["bytes"] == len(map_bytes)


def test_pmtiles_checksum_and_header_integrity(disk):
    data = fixture()
    pmtiles_source.check_header(data[:127], len(data))
    artifact = zim_source.install_stream("map", config(data), BytesIO(data))
    assert artifact["filename"].endswith(".pmtiles")
    assert (disk / "library/pmtiles" / artifact["filename"]).read_bytes() == data
    assert artifact["sha256"] == hashlib.sha256(data).hexdigest()
    with pytest.raises(ValueError, match="Publisher MD5"):
        zim_source.install_stream("bad", dict(config(data), publisher_md5="0" * 32), BytesIO(data))
    bad = bytearray(data[:127])
    struct.pack_into("<Q", bad, 8, 1)
    with pytest.raises(ValueError):
        pmtiles_source.check_header(bytes(bad), len(data))


def test_map_publication_range_and_unpublish(app, disk):
    request, _ = app
    data = fixture()
    fields = dict(config(data), title="Map fixture", license="ODbL", search_enabled="no")
    catalog = mutate(request, request("/api/sources"), "add", fields, sid="fixture-map")
    artifact = zim_source.install_stream("fixture-map", fields, BytesIO(data))
    zim_jobs.save(dict(source_id="fixture-map", state="completed", active=False, verified=True,
                       configuration=zim_jobs.identity(fields), artifact=artifact))
    path = "/api/library/pmtiles/fixture-map"
    request(path, status=403)
    request("/api/publication", dict(source_id="fixture-map", enabled=True, revision=catalog["revision"]))
    assert "Map fixture" in request("/")
    assert "Back to library" in request(path)
    body, headers = request(path + "/map.pmtiles", raw=True, status=206, get_headers={"Range": "bytes=0-15"})
    assert body == data[:16]
    assert headers["Content-Range"] == f"bytes 0-15/{len(data)}"
    assert headers["ETag"] == '"' + artifact["sha256"] + '"'
    request(path + "/map.pmtiles", raw=True, status=416)
    request(path + "/map.pmtiles", raw=True, status=412, get_headers={"Range": "bytes=0-15", "If-Match": '"old"'})
    assert 'data-source="fixture-map"' not in request("/search?q=map&mode=progressive")
    revision = request("/api/sources")["revision"]
    request("/api/publication", dict(source_id="fixture-map", enabled=False, revision=revision))
    request(path + "/map.pmtiles", status=403, get_headers={"Range": "bytes=0-15"})


def test_regional_overlay_catalog_record_remains_manageable(app):
    request, _ = app
    fields = dict(format="zip", title="Massachusetts trails", publisher="US Geological Survey",
                  edition="2026-02-12", license="USGS public domain",
                  source_url="https://prd-tnm.s3.amazonaws.com/StagedProducts/fixture.zip",
                  map_overlay="trails", map_overlay_layer="trails",
                  map_input_layer="Trans_TrailSegment", update_method="gis",
                  update_policy="notify")
    result = mutate(request, request("/api/sources"), "add", fields, sid="map-trails-massachusetts")
    assert any(source["source_id"] == "map-trails-massachusetts" for source in result["sources"])
    assert any(source["source_id"] == "map-trails-massachusetts"
               for source in request("/api/sources")["sources"])
    assert "Massachusetts trails" not in request("/")


def test_world_seed_upgrade_adds_once_and_preserves_removed_sources(tmp_path):
    import json
    path = tmp_path / "catalog.json"
    store = catalog_store.CatalogStore(path)
    initial = store.get()
    state = json.loads(path.read_text())
    state.pop("seed_version")
    state["sources"] = [item for item in state["sources"] if item["source_id"] not in {"openstreetmap-world", "wikipedia-en"}]
    known = {record["source_id"] for record in state["sources"]}
    for group in state["groups"]:
        group["source_ids"] = [sid for sid in group["source_ids"] if sid in known]
    path.write_text(json.dumps(state))
    upgraded = store.get()
    world = next(item for item in upgraded["sources"] if item["source_id"] == "openstreetmap-world")
    assert world["configuration"]["format"] == "pmtiles"
    assert world["configuration"]["expected_size_bytes"] == "139816078848"
    assert all(item["source_id"] != "wikipedia-en" for item in upgraded["sources"])
    removed = store.mutate("remove", "openstreetmap-world", {}, upgraded["revision"])
    assert all(item["source_id"] != "openstreetmap-world" for item in removed["sources"])
    assert store.get() == removed
    assert initial["revision"] == 0


def test_map_staged_update_and_rollback_keep_previous_archive(disk, monkeypatch):
    from contextlib import contextmanager
    sid = "map"
    old = fixture()
    original = config(old)
    live_artifact = zim_source.install_stream(sid, original, BytesIO(old))
    live = dict(source_id=sid, state="completed", active=False, verified=True,
                configuration=zim_jobs.identity(original), artifact=live_artifact)
    zim_jobs.save(live)
    new = old[:128] + b"xyz" + old[131:]
    changed = dict(config(new), source_url="https://example.org/next.pmtiles")
    zim_jobs.prepare_candidate(sid, changed)
    @contextmanager
    def transport(url, **kwargs):
        assert url == changed["source_url"]
        stream = BytesIO(new)
        stream.total_size, stream.etag, stream.last_modified = len(new), '"new"', None
        yield stream
    monkeypatch.setattr(zim_source.pdf_transport, "open_pdf", transport)
    candidate = zim_jobs.acquire_candidate(sid, changed)
    assert candidate["state"] == "verified" and zim_jobs.read(sid) == live
    assert (disk / "library/pmtiles" / live_artifact["filename"]).read_bytes() == old
    assert zim_jobs.activate_candidate(sid, changed)["artifact"] == candidate["artifact"]
    assert zim_jobs.rollback_candidate(sid, changed) == live
    assert (disk / "library/pmtiles" / candidate["artifact"]["filename"]).read_bytes() == new


def test_map_worker_asset_version_query_is_bounded():
    route = "/api/map-assets/maplibre-gl-worker.mjs"
    assert admin_api._map_asset_path(route + "?v=6.19.0") == route
    assert admin_api._map_asset_path(route + "?v=unknown") is None
    assert admin_api._map_asset_path("/api/map-assets/../admin") is None


def test_complete_pmtiles_replacement_verifies_publisher_md5_without_resume(disk, monkeypatch):
    data = fixture()
    stage = disk / "staging/zim"
    stage.mkdir()
    partial = stage / zim_source.partial_name("map-candidate")
    partial.write_bytes(data)
    partial.chmod(0o600)
    def no_network(*args, **kwargs):
        pytest.fail("Complete replacement must not open network")
    monkeypatch.setattr(zim_source.pdf_transport, "open_pdf", no_network)
    artifact = zim_source.download_resumable("map", config(data), offset=len(data),
                                             staging_id="map-candidate")
    assert (disk / "library/pmtiles" / artifact["filename"]).read_bytes() == data
    assert not partial.exists()


def test_oversized_pmtiles_stage_is_preserved(disk, monkeypatch):
    data = fixture()
    stage = disk / "staging/zim"
    stage.mkdir()
    partial = stage / zim_source.partial_name("map-candidate")
    partial.write_bytes(data + b"extra")
    partial.chmod(0o600)
    def no_network(*args, **kwargs):
        pytest.fail("Oversized replacement must not open network")
    monkeypatch.setattr(zim_source.pdf_transport, "open_pdf", no_network)
    with pytest.raises(ValueError, match="exceeds expected size"):
        zim_source.download_resumable("map", config(data), offset=len(data)+5,
                                     validator='"stable"', staging_id="map-candidate")
    assert partial.read_bytes() == data + b"extra"


def test_zip_admin_batch_revalidates_both_directories_and_each_overlay(disk, monkeypatch):
    from contextlib import contextmanager
    from theaxiom import map_conversion, pdf_source, zim_catalog
    from pathlib import Path

    data = fixture()
    def convert(source, target, **options):
        Path(target).write_bytes(data)
        return {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
    monkeypatch.setattr(map_conversion, "build", convert)
    with BytesIO() as output:
        with zipfile.ZipFile(output, "w") as archive:
            archive.writestr("Shape/Trans_TrailSegment.shp", b"fixture")
        package = output.getvalue()
    fields = dict(format="zip", source_url="https://example.org/product.zip",
                  map_overlay="trails", map_overlay_layer="trails",
                  map_input_layer="Trans_TrailSegment", license="USGS public domain")
    records, artifacts = [], {}
    for sid in ("map-a", "map-b", "map-c"):
        artifact = zim_source.install_stream(sid, fields, BytesIO(package))
        zim_jobs.save(dict(source_id=sid, state="completed", active=False, verified=True,
                           configuration=zim_jobs.identity(fields), artifact=artifact))
        records.append(dict(source_id=sid, configuration=fields))
        artifacts[sid] = artifact
    original = pdf_source._directory
    calls = []
    @contextmanager
    def counted(branch, **options):
        calls.append(options.get("format_name"))
        with original(branch, **options) as value:
            yield value
    monkeypatch.setattr(pdf_source, "_directory", counted)
    first = zim_catalog.admin_installed_snapshots(records, format_name="zip")
    assert {sid: artifact for sid, (_, artifact) in first.items()} == artifacts
    assert calls.count("zip") == calls.count("pmtiles") == 2
    derived = disk / "library/pmtiles" / artifacts["map-b"]["map_overlay_artifact"]["filename"]
    derived.write_bytes(b"!" + data[1:])
    calls.clear()
    second = zim_catalog.admin_installed_snapshots(records, format_name="zip")
    assert second["map-b"][0]["verified"] is True
    assert second["map-b"][1] is None
    assert second["map-a"][1] == artifacts["map-a"]
    assert second["map-c"][1] == artifacts["map-c"]
    assert calls.count("zip") == calls.count("pmtiles") == 2

    @contextmanager
    def changed(branch, **options):
        kind = options.get("format_name")
        calls.append(kind)
        with original(branch, **options) as (fd, mount, free):
            yield fd, mount + int(kind == "pmtiles" and calls.count(kind) == 2), free
    calls.clear()
    monkeypatch.setattr(pdf_source, "_directory", changed)
    unavailable = zim_catalog.admin_installed_snapshots(records, format_name="zip")
    assert all(job and artifact is None for job, artifact in unavailable.values())
