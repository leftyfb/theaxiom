"""Capture genuine The Axiom UI screenshots using disposable synthetic data.

This tool is intended for CI only. It starts a loopback server, creates temporary
content and credentials, blocks every non-local browser request, and writes only
screenshots to AXIOM_SCREENSHOT_DIR.
"""
from contextlib import ExitStack
from hashlib import md5, sha256
import json
import os
from pathlib import Path
import struct
import tempfile
import threading
from types import SimpleNamespace
from unittest.mock import patch

try:
    from PIL import Image
except ImportError:
    Image = None
from playwright.sync_api import expect, sync_playwright

from theaxiom import admin_api, admin_sessions, catalog_store, pdf_source, publication, storage, storage_settings, zim_jobs, zim_source
from theaxiom.admin_security import PasswordStore, ServerConfig


def _varint(value):
    out = bytearray()
    while value > 127:
        out.append((value & 127) | 128)
        value >>= 7
    out.append(value)
    return bytes(out)


def _bytes_field(number, value):
    return _varint((number << 3) | 2) + _varint(len(value)) + value


def _int_field(number, value):
    return _varint(number << 3) + _varint(value)


def _zigzag(value):
    return (value << 1) if value >= 0 else ((-value << 1) - 1)


def _line_feature(fid, kind, name, points):
    tags = _varint(0) + _varint(0) + _varint(1) + _varint(1)
    geometry = bytearray(_varint(9) + _varint(_zigzag(points[0][0])) + _varint(_zigzag(points[0][1])))
    geometry.extend(_varint(((len(points) - 1) << 3) | 2))
    x, y = points[0]
    for nx, ny in points[1:]:
        geometry.extend(_varint(_zigzag(nx - x)) + _varint(_zigzag(ny - y)))
        x, y = nx, ny
    feature = _int_field(1, fid) + _bytes_field(2, tags) + _int_field(3, 2) + _bytes_field(4, bytes(geometry))
    return feature


def _mvt_layer(name, keys=(), values=(), features=()):
    layer = _bytes_field(1, name.encode())
    for feature in features:
        layer += _bytes_field(2, feature)
    for key in keys:
        layer += _bytes_field(3, key.encode())
    for value in values:
        layer += _bytes_field(4, _bytes_field(1, value.encode()))
    layer += _int_field(5, 4096) + _int_field(15, 2)
    return layer


def _polygon_feature(fid, kind, points):
    tags = _varint(0) + _varint(0) if kind else b""
    geometry = bytearray(_varint(9) + _varint(_zigzag(points[0][0])) + _varint(_zigzag(points[0][1])))
    geometry.extend(_varint(((len(points) - 1) << 3) | 2))
    x, y = points[0]
    for nx, ny in points[1:]:
        geometry.extend(_varint(_zigzag(nx - x)) + _varint(_zigzag(ny - y)))
        x, y = nx, ny
    geometry.extend(_varint(15))
    fields = _int_field(1, fid)
    if tags:
        fields += _bytes_field(2, tags)
    return fields + _int_field(3, 3) + _bytes_field(4, bytes(geometry))


def demo_pmtiles():
    # Synthetic, unlabeled vector map centered at 0,0; no external tiles or
    # real geographic features are used for these README captures.
    earth = _mvt_layer("earth", features=[_polygon_feature(1, None, [(0, 0), (4096, 0), (4096, 4096), (0, 4096)])])
    park = _mvt_layer("landuse", keys=("kind",), values=("park",), features=[
        _polygon_feature(2, "park", [(2230, 1650), (2750, 1650), (2750, 2020), (2230, 2020)])])
    water = _mvt_layer("water", keys=("kind",), values=("lake",), features=[
        _polygon_feature(3, "lake", [(1300, 2250), (1900, 2250), (1900, 2700), (1300, 2700)])])
    landcover = _mvt_layer("landcover", keys=("kind",), values=("grassland",), features=[
        _polygon_feature(6, "grassland", [(550, 850), (1700, 850), (1950, 1550), (1500, 2150), (600, 1950)])])
    trails = _mvt_layer("trails", ("kind", "name"), ("path", "Demo Trail"), [
        _line_feature(7, "path", "Demo Trail", [(950, 1050), (1150, 1450), (1450, 1550), (1720, 1950)])])
    roads = _mvt_layer("roads", ("kind", "name"), ("major_road", "Demo Road"), [
        _line_feature(4, "major_road", "Demo Road", [(1400, 2050), (3100, 2050)]),
        _line_feature(5, "major_road", "Demo Road", [(2050, 1300), (2050, 2900)])])
    tile = b"".join(_bytes_field(3, layer) for layer in (earth, landcover, park, water, roads, trails))
    root = b"".join(_varint(value) for value in (1, 0, 1, len(tile), 1))
    metadata = json.dumps({"vector_layers": [
        {"id": "earth", "fields": {}}, {"id": "landuse", "fields": {"kind": "String"}},
        {"id": "water", "fields": {"kind": "String"}}, {"id": "landcover", "fields": {"kind": "String"}},
        {"id": "roads", "fields": {"kind": "String", "name": "String"}},
        {"id": "trails", "fields": {"kind": "String", "name": "String"}}]}).encode()
    meta_offset = 127 + len(root)
    tile_offset = meta_offset + len(metadata)
    header = bytearray(127)
    header[:8] = b"PMTiles\x03"
    struct.pack_into("<11Q", header, 8, 127, len(root), meta_offset, len(metadata), tile_offset, 0,
                     tile_offset, len(tile), 1, 1, 1)
    header[96:102] = bytes((1, 1, 1, 1, 0, 0))
    struct.pack_into("<4i", header, 102, -1800000000, -850000000, 1800000000, 850000000)
    header[118] = 0
    struct.pack_into("<2i", header, 119, 0, 0)
    return bytes(header) + root + metadata + tile


def demo_pdf(lines):
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        None,
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    stream = b"BT /F1 20 Tf 54 720 Td (" + lines[0].encode("ascii") + b") Tj /F1 12 Tf 0 -36 Td (" + lines[1].encode("ascii") + b") Tj ET\n"
    objects[3] = b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"endstream"
    data = b"%PDF-1.4\n"
    offsets = []
    for number, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data += str(number).encode() + b" 0 obj\n" + obj + b"\nendobj\n"
    xref = len(data)
    data += b"xref\n0 " + str(len(objects) + 1).encode() + b"\n0000000000 65535 f \n"
    data += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    return data + b"trailer\n<< /Size " + str(len(objects) + 1).encode() + b" /Root 1 0 R >>\nstartxref\n" + str(xref).encode() + b"\n%%EOF\n"


def add_document(catalog, disk, source_id, title, body):
    data = demo_pdf(body)
    digest = sha256(data).hexdigest()
    folder = disk / "library" / "pdf"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{source_id}.{digest}.pdf").write_bytes(data)
    (folder / f"{source_id}.{digest}.pdf").chmod(0o600)
    fields = {"title": title, "description": "Synthetic offline demo content for README screenshots.",
              "publisher": "The Axiom demo fixtures", "language": "English", "format": "pdf",
              "provenance": "Synthetic content generated for isolated CI screenshots",
              "license": "Synthetic demo content", "expected_size_bytes": str(len(data)), "sha256": digest}
    catalog.mutate("add", source_id, fields, catalog.get()["revision"])
    publication.save(source_id, True)
    record = next(r for r in catalog.get()["sources"] if r["source_id"] == source_id)
    assert pdf_source.ready(pdf_source.pin(source_id, record["configuration"]))


def add_map(catalog, source_id, data, *, title, overlay=False):
    cfg = {"title": title, "format": "pmtiles", "source_url": "https://example.com/demo.pmtiles",
           "expected_size_bytes": str(len(data)), "publisher_md5": md5(data, usedforsecurity=False).hexdigest(),
           "license": "Synthetic demo content", "provenance": "Generated local demo tile fixture",
           "search_enabled": "no"}
    if overlay:
        cfg.update(map_overlay="trails", map_overlay_layer="trails", map_region="Demonstration region")
    catalog.mutate("add", source_id, cfg, catalog.get()["revision"])
    record = next(r for r in catalog.get()["sources"] if r["source_id"] == source_id)
    artifact = zim_source.install_stream(source_id, record["configuration"], __import__("io").BytesIO(data))
    zim_jobs.save(dict(source_id=source_id, state="completed", active=False, verified=True,
                       configuration=zim_jobs.identity(record["configuration"]), artifact=artifact))
    publication.save(source_id, True)


def compress_png(path):
    if Image is not None:
        image = Image.open(path).convert("RGB")
        image.save(path, format="PNG", optimize=True, compress_level=9)


def main():
    output = Path(os.environ["AXIOM_SCREENSHOT_DIR"])
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="axiom-readme-screenshots-") as tmp, ExitStack() as stack:
        root = Path(tmp)
        disk = root / "disk"
        for branch in ("library", "staging"):
            (disk / branch).mkdir(parents=True)
        stack.enter_context(patch.object(storage_settings, "SETTINGS_PATH", root / "settings.json"))
        mount = storage._covering(disk, storage.read_mounts())
        stack.enter_context(patch.object(pdf_source, "LOCAL_FILESYSTEMS", {mount["type"]}))
        storage_settings.save_settings(dict(storage_settings.DEFAULT_SETTINGS, storage_root=str(disk)))
        catalog = catalog_store.CatalogStore(root / "sources.json", seed_defaults=False)
        stack.enter_context(patch.object(admin_api, "SOURCE_CATALOG", catalog))
        stack.enter_context(patch.object(admin_api, "ADMIN_SESSIONS", admin_sessions.Sessions()))
        if os.environ.get("AXIOM_TEST_PDFJS_ROOT"):
            stack.enter_context(patch.object(admin_api, "PDFJS_ROOT", Path(os.environ["AXIOM_TEST_PDFJS_ROOT"])))
        credential = root / "credentials"
        PasswordStore.initialize(credential, "temporary-screenshot-fixture-only")
        add_document(catalog, disk, "clean-water-guide", "Clean Water Field Guide",
                     ("Clean Water Field Guide", "Water safety, storage, and emergency treatment for households."))
        add_document(catalog, disk, "power-outage-guide", "Power Outage Checklist",
                     ("Power Outage Checklist", "Prepare lighting, communication, and essential supplies."))
        tile_data = demo_pmtiles()
        add_map(catalog, "offline-map", tile_data, title="Offline Demonstration Map")
        add_map(catalog, "demo-trails", tile_data, title="Sample Walking Trails", overlay=True)
        for gid, label, members in (
            ("preparedness", "Preparedness", ["clean-water-guide", "power-outage-guide"]),
            ("maps", "Maps", ["offline-map"]),
        ):
            catalog.mutate_group("create", "collections", gid, catalog.get()["revision"], name=label)
            catalog.mutate_group("add-members", "collections", gid, catalog.get()["revision"], source_ids=members)
        ids = [source["source_id"] for source in catalog.get()["sources"]]
        catalog.set_library_layout(catalog.get()["revision"], {
            "source_order": ids, "group_by": "collections",
            "homepage": {"mode": "collections", "modes": {"collections": {
                "sort": "custom", "standalone": [], "order": ["group:preparedness", "group:maps"]}}}})

        server = admin_api.ThreadingHTTPServer(("127.0.0.1", 0), admin_api.AdminAPIHandler)
        host, port = server.server_address
        base = f"http://{host}:{port}"
        server.axiom_config = ServerConfig(host, port, frozenset({f"{host}:{port}"}),
                                           "admin", PasswordStore(credential))
        server.acquisition_monitor = SimpleNamespace(snapshot=lambda: {"stale": False, "acquisitions": []})
        queue_shutdown = admin_api.acquisition_queue.start(admin_api._execute_batch_job)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True, args=["--enable-unsafe-swiftshader"])
                try:
                    page = browser.new_page(viewport={"width": 1366, "height": 900},
                                            geolocation={"latitude": 0, "longitude": 0, "accuracy": 10},
                                            permissions=["geolocation"])
                    external = []
                    def local_only(route):
                        if route.request.url.startswith(base + "/") or route.request.url.startswith(("data:", "blob:")):
                            return route.continue_()
                        external.append(route.request.url)
                        return route.abort()
                    page.route("**/*", local_only)
                    page.goto(base + "/")
                    expect(page.get_by_role("heading", name="The Axiom")).to_be_visible()
                    expect(page.locator(".collection-tile")).to_have_count(2)
                    page.locator(".collection-tile").filter(has_text="Preparedness").locator("summary").click()
                    prepared = page.locator(".collection-tile").filter(has_text="Preparedness")
                    expect(prepared.locator(".collection-members")).to_be_visible()
                    page.screenshot(path=str(output / "homepage-desktop.png"), full_page=True)

                    page.goto(base + "/search?q=water&collection=preparedness")
                    result = page.locator('a[href^="/api/library/pdf/clean-water-guide"]')
                    expect(result).to_be_visible(timeout=20000)
                    page.screenshot(path=str(output / "search-results.png"), full_page=True)
                    result.click()
                    expect(page.locator("#page")).to_have_value("1")
                    expect(page.locator("#message")).to_have_text("")
                    expect(page.locator("#text-layer")).to_contain_text("Clean Water Field Guide")
                    page.screenshot(path=str(output / "pdf-reader.png"), full_page=True)

                    page.goto(base + "/api/library/pmtiles/offline-map")
                    expect(page.locator("#map")).to_have_attribute("data-ready", "true", timeout=25000)
                    page.locator("#map-layers > summary").click()
                    expect(page.locator("#map-layer-options input")).to_have_count(3)
                    page.get_by_label("Trails · Other").check()
                    expect(page.locator("#map-layer-legend li")).to_have_count(1)
                    page.screenshot(path=str(output / "offline-map.png"), full_page=True)

                    page.goto(base + "/admin/login")
                    page.locator("#username").fill("admin")
                    page.locator("#password").fill("temporary-screenshot-fixture-only")
                    page.get_by_role("button", name="Sign in").click()
                    page.wait_for_url("**/admin")
                    expect(page.get_by_role("heading", name="Manage offline sources")).to_be_visible()
                    expect(page.get_by_text("Clean Water Field Guide", exact=True)).to_be_visible()
                    page.screenshot(path=str(output / "admin-sources.png"), full_page=False)
                    assert not external, f"Unexpected non-local requests: {external}"
                    page.close()

                    mobile = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
                    mobile.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base + "/") or route.request.url.startswith(("data:", "blob:")) else route.abort())
                    mobile.goto(base + "/")
                    expect(mobile.locator(".collection-tile")).to_have_count(2)
                    page_tile = mobile.locator(".collection-tile").filter(has_text="Preparedness")
                    page_tile.locator("summary").click()
                    expect(page_tile.locator(".collection-members")).to_be_visible()
                    mobile.screenshot(path=str(output / "homepage-mobile.png"), full_page=True)
                    mobile.close()
                finally:
                    browser.close()
        finally:
            server.shutdown()
            server.server_close()
            worker.join(timeout=5)
            queue_shutdown.set()
    for path in output.glob("*.png"):
        compress_png(path)
    expected = {"homepage-desktop.png", "homepage-mobile.png", "search-results.png", "pdf-reader.png", "offline-map.png", "admin-sources.png"}
    assert expected == {path.name for path in output.glob("*.png")}
    print("Captured optimized screenshots:", ", ".join(f"{p.name}={p.stat().st_size}" for p in sorted(output.glob("*.png"))))


if __name__ == "__main__":
    main()
