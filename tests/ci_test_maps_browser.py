"""Real offline MapLibre rendering with synthetic PMTiles, never production data."""
from contextlib import ExitStack
from io import BytesIO
import hashlib
import json
import os
from pathlib import Path
import struct
import tempfile
import threading
from types import SimpleNamespace
from unittest.mock import patch

from playwright.sync_api import sync_playwright, expect
from theaxiom import admin_api, catalog_store, pdf_source, publication, storage, storage_settings, zim_jobs, zim_source


def tiny_pmtiles():
    # One z0 vector tile with an empty but valid earth layer; no real map data.
    layer = b'\x78\x02\x0a\x05earth\x28\x80\x20'
    tile = bytes((26, len(layer))) + layer
    root = bytes((1, 0, 1, len(tile), 1))
    metadata = json.dumps({"vector_layers": [{"id": "earth", "fields": {}}]}).encode()
    meta_offset = 127 + len(root)
    tile_offset = meta_offset + len(metadata)
    header = bytearray(127)
    header[:8] = b"PMTiles\x03"
    struct.pack_into("<11Q", header, 8, 127, len(root), meta_offset, len(metadata), tile_offset, 0,
                     tile_offset, len(tile), 1, 1, 1)
    header[96:102] = bytes((1, 1, 1, 1, 0, 0))
    struct.pack_into("<4i", header, 102, -1800000000, -850000000, 1800000000, 850000000)
    return bytes(header) + root + metadata + tile


def main():
    with tempfile.TemporaryDirectory(prefix="axiom-map-regression-") as tmp, ExitStack() as stack:
        root = Path(tmp)
        disk = root / "disk"
        for branch in ("library", "staging"):
            (disk / branch).mkdir(parents=True)
        stack.enter_context(patch.object(storage_settings, "SETTINGS_PATH", root / "settings.json"))
        mount = storage._covering(disk, storage.read_mounts())
        stack.enter_context(patch.object(pdf_source, "LOCAL_FILESYSTEMS", {mount["type"]}))
        storage_settings.save_settings(dict(storage_settings.DEFAULT_SETTINGS, storage_root=str(disk)))
        catalog = catalog_store.CatalogStore(root / "sources.json")
        stack.enter_context(patch.object(admin_api, "SOURCE_CATALOG", catalog))
        data = tiny_pmtiles()
        config = dict(format="pmtiles", source_url="https://example.org/fixture.pmtiles",
                      expected_size_bytes=str(len(data)), publisher_md5=hashlib.md5(data, usedforsecurity=False).hexdigest(),
                      title="Fixture map", license="Synthetic test data", search_enabled="no")
        sid = "reader-map"
        catalog.mutate("add", sid, config, catalog.get()["revision"])
        artifact = zim_source.install_stream(sid, config, BytesIO(data))
        zim_jobs.save(dict(source_id=sid, state="completed", active=False, verified=True,
                           configuration=zim_jobs.identity(config), artifact=artifact))
        publication.save(sid, True)
        for source_id, role, title in (("reader-contours", "contours", "Fixture contours"),
                                       ("reader-contours-two", "contours", "Fixture second region"),
                                       ("reader-trails", "trails", "Fixture Massachusetts"),
                                       ("reader-trails-two", "trails", "Fixture New Hampshire")):
            overlay_config = dict(config, title=title, publisher="US Geological Survey",
                                  map_overlay=role, map_overlay_layer="earth",
                                  edition="2026-02-12",
                                  provenance=f"USGS TNM product {source_id}; published 2026-02-12; https://example.org/{source_id}.zip")
            catalog.mutate("add", source_id, overlay_config, catalog.get()["revision"])
            overlay_artifact = zim_source.install_stream(source_id, overlay_config, BytesIO(data))
            zim_jobs.save(dict(source_id=source_id, state="completed", active=False,
                               verified=True, configuration=zim_jobs.identity(overlay_config),
                               artifact=overlay_artifact))
            publication.save(source_id, True)
        server = admin_api.ThreadingHTTPServer(("127.0.0.1", 0), admin_api.AdminAPIHandler)
        server.acquisition_monitor = SimpleNamespace(snapshot=lambda: {"stale": False, "acquisitions": []})
        host, port = server.server_address
        base = f"http://{host}:{port}"
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            with sync_playwright() as playwright:
                options = {"headless": True, "args": ["--enable-unsafe-swiftshader"]}
                if os.environ.get("AXIOM_CHROMIUM_EXECUTABLE"):
                    options["executable_path"] = os.environ["AXIOM_CHROMIUM_EXECUTABLE"]
                browser = playwright.chromium.launch(**options)
                try:
                    for width, height in ((1366, 900), (390, 844)):
                        page = browser.new_page(viewport={"width": width, "height": height},
                                                geolocation={"latitude": 0, "longitude": 0, "accuracy": 10},
                                                permissions=["geolocation"])
                        errors, external, responses = [], [], []
                        page.on("pageerror", lambda e: errors.append(str(e)))
                        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
                        page.on("response", lambda r: responses.append((r.url, r.status)))
                        def route(intercept):
                            if not intercept.request.url.startswith(base + "/"):
                                external.append(intercept.request.url)
                                intercept.abort()
                            else:
                                intercept.continue_()
                        page.route("**/*", route)
                        page.goto(base + "/api/library/pmtiles/reader-map")
                        try:
                            expect(page.locator("#map")).to_have_attribute("data-ready", "true", timeout=25000)
                            expect(page.locator("#map-error")).to_be_hidden()
                            page.locator("#map-layers > summary").click()
                            expect(page.locator("#map-layer-options input")).to_have_count(3)
                            assert page.get_by_label("Elevation contours · US Geological Survey").count() == 0
                            trails = page.get_by_label("Trails · US Geological Survey")
                            trails.check()
                            expect(page.locator("#map-layer-legend li")).to_have_count(1)
                            page.locator("#map-layers > summary").click()
                            info = page.locator("#map-attribution > summary")
                            expect(info).to_have_attribute("aria-label", "Map attribution and information")
                            panel = page.locator("#map-attribution-panel")
                            expect(panel).to_be_hidden()
                            assert "USGS TNM product" not in page.locator(".maplibregl-ctrl-attrib").inner_text()
                            info.click()
                            expect(panel).to_be_visible()
                            expect(panel.locator("article")).to_have_count(2)
                            expect(panel.get_by_text("Fixture Massachusetts", exact=True)).to_be_visible()
                            expect(panel.get_by_text("Fixture New Hampshire", exact=True)).to_be_visible()
                            expect(panel.get_by_role("link", name="https://example.org/reader-trails.zip")).to_have_attribute("href", "https://example.org/reader-trails.zip")
                            assert page.evaluate("""() => {
                                const p = document.getElementById('map-attribution-panel').getBoundingClientRect();
                                const gps = document.querySelector('.maplibregl-ctrl-geolocate').getBoundingClientRect();
                                return p.left >= 0 && p.right < gps.left && p.bottom <= innerHeight;
                            }""")
                            page.keyboard.press("Escape")
                            expect(panel).to_be_hidden()
                            expect(info).to_be_focused()
                            info.click()
                            panel.get_by_role("button", name="Close").click()
                            expect(panel).to_be_hidden()
                            page.locator("#map-layers > summary").click()
                            trails.uncheck()
                            expect(page.locator("#map-layer-legend")).to_be_hidden()
                            info.click()
                            expect(panel.get_by_text("No additional overlays enabled.")).to_be_visible()
                            panel.get_by_role("button", name="Close").click()
                            expect(page.locator("canvas.maplibregl-canvas")).to_be_visible()
                            paths = page.get_by_label("OSM walking paths")
                            cycling = page.get_by_label("OSM cycling paths")
                            paths.check()
                            cycling.check()
                            expect(page.locator("#map-layer-legend li")).to_have_count(2)
                            # The same locally served module is cached; inspect the
                            # overlay contract without exposing the map instance.
                            layers = page.evaluate("""async () => {
                                const reader = await import('/api/map-assets/map-reader.mjs');
                                return reader.trailStyleLayers();
                            }""")
                            assert [layer["id"] for layer in layers] == [
                                "axiom-paths", "axiom-cycleways", "axiom-path-names"]
                            assert all(layer["source"] == "protomaps" and
                                       layer["source-layer"] == "roads" and
                                       layer["layout"]["visibility"] == "none" for layer in layers)
                            assert "track" in layers[0]["filter"][2][2][1]
                            assert layers[1]["filter"][2][-1] == "cycleway"
                            locate = page.locator("button.maplibregl-ctrl-geolocate")
                            expect(locate).to_be_enabled()
                            assert page.evaluate("""() => {
                                const layers = document.getElementById('map-layers').getBoundingClientRect();
                                const gps = document.querySelector('.maplibregl-ctrl-geolocate').getBoundingClientRect();
                                return layers.right <= innerWidth && layers.top >= gps.bottom;
                            }""")
                            locate.click()
                            expect(page.locator(".maplibregl-user-location-dot")).to_be_visible(timeout=15000)
                            expect(paths).to_be_checked()
                            expect(cycling).to_be_checked()
                            locate.click()
                            paths.uncheck()
                            cycling.uncheck()
                            trails.uncheck()
                            expect(page.locator("#map-layer-legend")).to_be_hidden()
                            page.get_by_role("button", name="Zoom in").click()
                            expect(page.get_by_role("link", name="Back to library")).to_be_visible()
                            assert not external, external
                            assert not errors, errors
                            assert any(url.endswith("map.pmtiles") and status == 206 for url, status in responses)
                            page.get_by_role("link", name="Back to library").click()
                            expect(page).to_have_url(base + "/")
                        except Exception:
                            print("Map errors:", errors, "HTTP:", responses, "external:", external)
                            raise
                        finally:
                            page.close()
                    print("PASS desktop and mobile offline MapLibre map rendering, ranges and zoom")
                finally:
                    browser.close()
        finally:
            server.shutdown()
            server.server_close()
            worker.join(timeout=5)


if __name__ == "__main__":
    main()
