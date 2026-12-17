"""Chromium browser regression against the real admin HTTP handler.

Runs on isolated loopback with temporary catalog, credentials and configuration.
Never connects to the production host or opens a production archive.
"""
import json
from base64 import b64decode
import os
import re
import subprocess
import sys
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
from unittest.mock import patch

from playwright.sync_api import sync_playwright, expect

from browser_timing import timed_case
from theaxiom import admin_api, admin_sessions, catalog_store, source_catalog
from theaxiom.admin_security import PasswordStore, ServerConfig


def check_kiwix_article_navigation(page, base):
    book = "wikibooks." + "a" * 64
    viewer = base + "/zim/viewer"
    category = book + "/Category%3ABook%3AKnots"
    bowline = book + "/Knots/Loop_knots/Bowline"
    basic = book + "/Category%3ABook%3AKnots/Basic_knots"
    content = base + "/zim/content/"
    script = Path(__file__).resolve().parents[1] / "templates/kiwix-navigation.js"

    def serve(route):
        url = route.request.url
        if url == viewer:
            body = """<!doctype html><meta name="viewport" content="width=device-width, initial-scale=1">
                <style>html {height:100%} html,body,#content_iframe {display:flex;flex-direction:column;flex:1}
                body {margin:0} #kiwixtoolbar {padding:8px;transition:0.3s;width:100%;box-sizing:border-box}</style>
                <div id="kiwixtoolbarwrapper"><div id="kiwixtoolbar"><a href="/">Back to library</a></div></div>
                <iframe id="content_iframe" style="border:0" title="ZIM content"></iframe>
                <script>
                  const frame = document.querySelector('iframe');
                  const toolbar = document.querySelector('#kiwixtoolbar');
                  let previousScrollTop = Infinity;
                  // Reproduce the upstream Kiwix mobile auto-hide mechanism.
                  if (document.body.clientWidth < 520) setInterval(() => {
                    const doc = frame.contentDocument;
                    if (!doc?.body) return;
                    const top = doc.documentElement.scrollTop || doc.body.scrollTop;
                    if (Math.abs(previousScrollTop - top) <= 5) return;
                    toolbar.style.position = top > previousScrollTop ? 'fixed' : 'static';
                    toolbar.style.top = top > previousScrollTop ? '-100%' : '0';
                    previousScrollTop = top;
                  }, 250);
                  const load = () => document.querySelector('iframe').contentWindow.location.replace('/zim/content/' + location.hash.slice(1));
                  window.addEventListener('hashchange', load);
                  load();
                </script><script src="/zim/axiom-navigation.js"></script>"""
        elif url == content + category:
            body = (f'<a href="/zim/content/{bowline}"><span>Bowline</span></a>'
                    f'<a href="/zim/viewer#{basic}">Basic knots</a>'
                    '<div style="height:3000px"></div>'
                    '<script>document.addEventListener("click", e => e.preventDefault())</script>')
        elif url == content + bowline:
            body = '<h1>Bowline</h1><div style="height:3000px"></div>'
        elif url == content + basic:
            body = '<h1>Basic knots</h1>'
        elif url == base + "/zim/axiom-navigation.js":
            route.fulfill(content_type="text/javascript", body=script.read_text())
            return
        else:
            route.abort()
            return
        route.fulfill(content_type="text/html", body=body)

    page.route("**/zim/**", serve)
    try:
        page.goto(viewer + "#" + category)
        frame = page.frame_locator("#content_iframe")
        toolbar = page.locator("#kiwixtoolbar")
        def assert_toolbar_visible():
            bounds = toolbar.bounding_box()
            assert bounds and bounds["y"] >= 0 and bounds["y"] + bounds["height"] <= page.viewport_size["height"]
            expect(page.get_by_role("link", name="Back to library")).to_be_visible()

        def scroll_article():
            # First let the upstream poll observe the initial position.
            page.wait_for_function("document.querySelector('#kiwixtoolbar').style.position === 'static'")
            frame.locator("body").evaluate("(body) => body.ownerDocument.defaultView.scrollTo(0, 650)")
            # Confirm the simulated upstream requested an off-screen toolbar.
            page.wait_for_function("document.querySelector('#kiwixtoolbar').style.top === '-100%'")
            assert_toolbar_visible()
            page.set_viewport_size({"width": page.viewport_size["width"], "height": page.viewport_size["height"] - 80})
            assert_toolbar_visible()
            frame.locator("body").evaluate("(body) => body.ownerDocument.defaultView.scrollTo(0, 0)")
            page.wait_for_function("document.querySelector('#kiwixtoolbar').style.position === 'static'")
            assert_toolbar_visible()
            page.set_viewport_size({"width": page.viewport_size["width"], "height": page.viewport_size["height"] + 80})

        expect(frame.get_by_text("Bowline")).to_be_visible()
        if page.viewport_size["width"] < 520:
            scroll_article()
        frame.get_by_text("Bowline").click()
        expect(page).to_have_url(viewer + "#" + bowline)
        expect(frame.get_by_role("heading", name="Bowline")).to_be_visible()
        assert_toolbar_visible()
        if page.viewport_size["width"] < 520:
            scroll_article()
        page.evaluate("history.back()")
        expect(page).to_have_url(viewer + "#" + category)
        frame.get_by_role("link", name="Basic knots").focus()
        page.keyboard.press("Enter")
        expect(page).to_have_url(viewer + "#" + basic)
        expect(frame.get_by_role("heading", name="Basic knots")).to_be_visible()
        assert_toolbar_visible()
        # Direct deep links must still open inside the toolbar-bearing shell.
        page.goto("about:blank")
        page.goto(viewer + "#" + bowline)
        expect(frame.get_by_role("heading", name="Bowline")).to_be_visible()
        assert_toolbar_visible()
        if page.viewport_size["width"] < 520:
            scroll_article()
    finally:
        page.unroute("**/zim/**", serve)


def assert_public_header(page, *, has_filters):
    header = page.locator("header.library-tools")
    brand = header.locator(".library-brand")
    title = brand.get_by_role("heading", name="The Axiom")
    help_link = brand.get_by_role("link", name="Getting Started")
    search = header.locator(".library-search summary")
    admin = header.get_by_role("link", name="Administration")
    expect(admin).to_have_attribute("href", "/admin")
    expect(admin).to_have_attribute("title", "Administration")
    expect(admin).to_have_text("")
    expect(help_link).to_have_attribute("href", "#getting-started")
    expect(title).to_be_visible()
    expect(header.locator(".library-filters")).to_have_count(int(has_filters))
    header_box, brand_box = header.bounding_box(), brand.bounding_box()
    title_box, help_box = title.bounding_box(), help_link.bounding_box()
    assert header_box["height"] <= 80
    assert abs(title_box["x"] - help_box["x"]) <= 1
    assert help_box["y"] >= title_box["y"] + title_box["height"] - 1
    controls = [search] + ([header.locator(".library-filters summary")] if has_filters else []) + [admin]
    right = brand_box["x"] + brand_box["width"]
    admin_icon = admin.locator("svg").bounding_box()
    icon_center = admin_icon["y"] + admin_icon["height"] / 2
    for control in controls:
        expect(control).to_be_visible()
        box = control.bounding_box()
        assert box["width"] >= 44 and box["height"] >= 44
        icon = control.locator("svg").bounding_box()
        assert abs(icon["width"] - 22) <= 1 and abs(icon["height"] - 22) <= 1
        assert abs(icon["y"] + icon["height"] / 2 - icon_center) <= 1
        assert abs(icon["y"] + icon["height"] / 2 - box["y"] - box["height"] / 2) <= 1
        assert box["x"] >= right - 1
        assert box["y"] + box["height"] <= header_box["y"] + header_box["height"]
        right = box["x"] + box["width"]
    assert right <= page.viewport_size["width"] + 1
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def exercise_source_permissions(browser, base, viewport):
    """Real authenticated handler, private evidence edit and portable JSON round trip."""
    with tempfile.TemporaryDirectory(prefix="axiom-rights-") as tmp:
        store = catalog_store.CatalogStore(Path(tmp) / "sources.json")
        state = store.get()
        # Keep the fixture isolated and small without changing production data.
        for source in state["sources"]:
            if source["source_id"] != "wikipedia-en":
                current = store.get()
                store.mutate("remove", source["source_id"], {}, current["revision"])
        current = store.get()
        store.mutate("add", "custom-rights-fixture", {"title": "Custom reference"}, current["revision"])
        with patch.object(admin_api, "SOURCE_CATALOG", store):
            mobile = viewport["width"] < 768
            context = browser.new_context(viewport=viewport, has_touch=mobile,
                                          is_mobile=mobile, accept_downloads=True)
            page = context.new_page()
            try:
                page.goto(base + "/admin")
                page.locator("#username").fill("admin")
                page.locator("#password").fill("browser-only-fixture-password")
                page.locator("#submit").click()
                expect(page).to_have_url(base + "/admin")
                card = page.locator("#source-wikipedia-en")
                panel = card.locator("[data-source-rights]")
                expect(panel).to_be_hidden()
                card.locator("summary.source-header").click()
                technical = card.locator(".source-technical")
                organization = card.locator("[data-source-organization]")
                body = panel.locator(".source-rights-body")
                summary = panel.locator(":scope > summary")
                expect(summary).to_have_text("License / permissions")
                expect(body).to_be_hidden()
                expect(technical.locator("[data-source-rights]")).to_have_count(0)
                expect(organization.locator("[data-source-rights]")).to_have_count(0)
                assert panel.evaluate("(node) => node.parentElement === node.closest('.source-card').querySelector('.source-technical').parentElement && node.parentElement === node.closest('.source-card').querySelector('[data-source-organization]').parentElement")
                technical.locator(":scope > summary").click()
                expect(body).to_be_hidden()
                technical.locator(":scope > summary").click()
                summary.focus()
                page.keyboard.press("Enter")
                expect(body).to_be_visible()
                assert technical.get_attribute("open") is None
                assert organization.get_attribute("open") is None
                summary.click()
                expect(body).to_be_hidden()
                summary.click()
                expect(body).to_be_visible()
                expect(panel.locator('[data-rights-value="permission_status"]')).to_have_text("Unknown / not verified")
                expect(panel.locator('[data-rights-value="artwork_license"]')).to_contain_text("CC BY-SA 3.0")
                expect(panel.locator('a[href*="/issues/"]')).to_have_count(0)
                expect(panel.locator('[data-rights-value="outreach_issue"]')).to_have_count(0)
                edit = panel.locator("[data-rights-edit]")
                edit.focus()
                page.keyboard.press("Enter")
                editor = panel.locator("[data-rights-editor]")
                expect(editor).to_be_visible()
                expect(editor.locator('[name="content_license"]')).to_be_focused()
                editor.locator('[name="permission_status"]').select_option("pending")
                editor.locator('[name="artwork_restrictions"]').fill("Fixture: awaiting response")
                editor.get_by_role("button", name="Save permissions").click()
                expect(panel.locator("[data-rights-feedback]")).to_have_text("License / permissions saved.", timeout=15000)
                expect(panel.locator('[data-rights-value="permission_status"]')).to_have_text("Requested / pending")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                with page.expect_download() as download:
                    panel.locator("[data-rights-export]").click()
                exported = json.loads(Path(download.value.path()).read_text())
                assert exported["source_id"] == "wikipedia-en"
                assert exported["permissions"]["values"]["permission_status"] == "pending"
                exported["permissions"]["values"]["permission_status"] = "denied"
                exported["permissions"]["values"]["artwork_restrictions"] = "Fixture: permission declined"
                edit.click()
                expect(editor).to_be_visible()
                editor.locator("[data-rights-import]").set_input_files({
                    "name": "permissions.json", "mimeType": "application/json",
                    "buffer": json.dumps(exported).encode()})
                expect(panel.locator("[data-rights-feedback]")).to_contain_text("Imported into editor")
                expect(editor.locator('[name="permission_status"]')).to_have_value("denied")
                expect(panel.locator('[data-rights-value="permission_status"]')).to_have_text("Requested / pending")
                editor.get_by_role("button", name="Save permissions").click()
                expect(panel.locator('[data-rights-value="permission_status"]')).to_have_text("Denied", timeout=15000)
                page.reload()
                card.locator("summary.source-header").click()
                expect(body).to_be_hidden()
                summary.click()
                expect(panel.locator('[data-rights-value="permission_status"]')).to_have_text("Denied")
                custom = page.locator("#source-custom-rights-fixture")
                custom.locator("summary.source-header").click()
                custom.locator("[data-source-rights] > summary").click()
                expect(custom.locator('[data-rights-value="content_license"]')).to_have_text("Unknown / not recorded")
                expect(custom.locator('[data-rights-value="permission_status"]')).to_contain_text("Not applicable")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                page.goto(base + "/")
                expect(page.get_by_text("Fixture: permission declined")).to_have_count(0)
            finally:
                context.close()


def exercise_public_filters(browser, base, viewport):
    page = browser.new_page(viewport=viewport, has_touch=viewport["width"] < 768)
    try:
        # Real handler, including valid deep links to unavailable groups.
        url = base + "/?category=missing&tag=missing"
        page.goto(url)
        toggle = page.locator("#library-filters summary")
        form = page.locator("#library-filters form")
        expect(toggle).to_be_visible()
        expect(toggle).to_have_accessible_name("Filter library (2 active)")
        assert_public_header(page, has_filters=True)
        expect(form).to_be_hidden()
        toggle.focus()
        page.keyboard.press("Enter")
        expect(form).to_be_visible()
        expect(form.locator('[name="category"]')).to_have_value("missing")
        expect(form.locator('[name="tag"]')).to_have_value("missing")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 2")
        form.locator('[name="category"]').focus()
        page.keyboard.press("Escape")
        expect(form).to_be_hidden()
        expect(toggle).to_be_focused()
        toggle.click()
        page.locator('summary[aria-label="Search library"]').click()
        expect(form).to_be_hidden()
        expect(page.locator("#library-search")).to_be_visible()
        toggle.click()
        expect(page.locator("#library-search")).to_be_hidden()
        expect(form).to_be_visible()
        page.get_by_role("heading", name="Utilities").click()
        expect(form).to_be_hidden()
        toggle.click()
        form.get_by_role("link", name="Clear filters").click()
        expect(page).to_have_url(base + "/")
        page.go_back()
        expect(page).to_have_url(url)
        expect(form).to_be_hidden()
        page.reload()
        expect(toggle).to_have_accessible_name("Filter library (2 active)")
        toggle.click()
        expect(form.locator('[name="category"]')).to_have_value("missing")
        form.locator('[name="tag"]').select_option("")
        form.get_by_role("button", name="Apply filters").click()
        expect(page.locator("#library-filters summary")).to_have_accessible_name("Filter library (1 active)")
        expect(form).to_be_hidden()
    finally:
        page.close()


def exercise_artwork_rendering(browser, base, viewport):
    catalog = admin_api.SOURCE_CATALOG.get()
    sid = "wikipedia-en"
    icon = source_catalog.WIKIPEDIA_SOURCE["icon_png"]
    group_id = "artwork-fixture"
    defaults = source_catalog.source_defaults()
    sources = [
        dict(source_id=source_id, name=defaults[source_id]["title"], entry_path="/fixture/" + source_id,
             category="ZIM", language="English", description="Offline reference",
             icon_png=defaults[source_id]["icon_png"])
        for source_id in (sid, "ifixit", "openstreetmap", "openstreetmap-world", "standard-ebooks", "fema-ready", "wikivoyage", "wikibooks", "epa-water", "cdc",
                          "usda-preservation", "usda-canning-introduction", "usda-canning-fruit", "usda-canning-tomatoes", "usda-canning-vegetables", "usda-canning-meat", "usda-canning-pickles", "usda-canning-jams", "nchfp-freezing", "nchfp-drying", "usda-extension", "usda-fooddata-central", "food-safety-cold-storage", "food-safety-power-outage", "mdwiki", "red-cross",
                          "wiktionary", "wikisource", "wikiquote", "wikiversity", "wikimedia-commons", "practical-action", "internet-archive", "linux-docs", "open-food-facts", "amateur-radio")
    ]
    mixed_ids = [sid, "openstreetmap", "openstreetmap-world", "usda-preservation",
                 "usda-canning-fruit", "red-cross"]
    groups = [
        dict(kind="collections", group_id="wiki-library", name="Starter group", source_ids=[sid]),
        dict(kind="collections", group_id=group_id, name="Custom group", source_ids=mixed_ids, icon_png=icon),
        dict(kind="categories", group_id=group_id, name="Mixed category", source_ids=mixed_ids),
        dict(kind="tags", group_id=group_id, name="Mixed tag", source_ids=mixed_ids),
    ]
    catalog["library_layout"] = {
        "group_by": "collections",
        "homepage": {"mode": "collections", "modes": {
            "collections": {"sort": "alphabetical", "standalone": [source["source_id"] for source in sources], "order": []}}},
    }
    expected = {
        **{f'.grid > .source-tile > a[href="{source["entry_path"]}"] img': source["icon_png"] for source in sources},
        '[data-library-group="group:wiki-library"] img': source_catalog.default_group_artwork("collections", "wiki-library"),
        '[data-library-group="group:artwork-fixture"] img': icon,
    }
    for scale in (1, 2):
        page = browser.new_page(viewport=viewport, device_scale_factor=scale)
        foreign = []
        page.on("request", lambda request: foreign.append(request.url)
                if not request.url.startswith((base + "/", "data:")) else None)
        try:
            with (patch.object(admin_api.AdminAPIHandler, "_public_library", return_value=(sources, groups)),
                  patch.object(admin_api.SOURCE_CATALOG, "get", return_value=catalog)):
                page.goto(base + "/")
            def check_credits(visible_sources):
                expect(page.locator(".artwork-notice")).to_have_count(0)
                expect(page.locator(".source-credits")).to_have_count(0)
                for source in visible_sources:
                    tile = page.locator(".grid > .source-tile").filter(
                        has=page.locator(f'a[href="{source["entry_path"]}"]'))
                    expect(tile).to_have_count(1)
                    visible = source_catalog.compact_artwork_notices([source])
                    expect(tile.locator(".source-credit-visible")).to_have_count(0)
                    visible_credits = tile.locator(".eyebrow .source-mark-notice")
                    expect(visible_credits).to_have_count(len(visible))
                    for credit, notice in zip(visible_credits.all(), visible):
                        expect(credit).to_contain_text(notice)
                        expect(credit).to_be_visible()
                    for notice in source_catalog.source_artwork_notices([source]):
                        expect(tile).not_to_contain_text(notice)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

            assert len(source_catalog.source_artwork_notices(sources)) == 11
            check_credits(sources)
            # Shared artwork retains the same compact notice inside existing metadata.
            first_text = page.locator('.grid > .source-tile > a[href="/fixture/openstreetmap"] .source-mark-notice')
            second_text = page.locator('.grid > .source-tile > a[href="/fixture/openstreetmap-world"] .source-mark-notice')
            assert first_text.all_text_contents() == second_text.all_text_contents() != []
            expect(page.get_by_role("link", name="Notices", exact=True)).to_have_attribute("href", "/api/notices")
            response = page.request.get(base + "/api/notices")
            assert response.ok and response.headers["content-type"].startswith("text/plain")
            notices_text = response.text()
            assert "Apache License" in notices_text
            for notice in source_catalog.source_artwork_notices(sources):
                assert notice in notices_text
            expect(page.locator(".source-credit-visible")).to_have_count(0)
            expect(page.locator(".grid > .source-tile .source-mark-notice")).to_have_count(2)
            for selector, png in expected.items():
                image = page.locator(selector)
                expect(image).to_be_visible()
                expect(image).to_have_attribute("src", "data:image/png;base64," + png)
                expect(image).to_have_attribute("alt", "")
                assert image.evaluate("""img => {
                    const tile = img.parentElement.getBoundingClientRect();
                    const rect = img.getBoundingClientRect();
                    const style = getComputedStyle(img);
                    const scale = devicePixelRatio;
                    return img.naturalWidth >= (rect.width - 2 * parseFloat(style.paddingLeft)) * scale
                        && img.naturalHeight >= (rect.height - 2 * parseFloat(style.paddingTop)) * scale
                        && rect.width <= tile.width && rect.height <= tile.height
                        && style.objectFit === "contain";
                }""")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            with (patch.object(admin_api.AdminAPIHandler, "_public_library", return_value=(sources, groups)),
                  patch.object(admin_api.SOURCE_CATALOG, "get", return_value=catalog)):
                for kind in ("collection", "category", "tag"):
                    page.goto(base + "/?" + kind + "=" + group_id)
                    check_credits([source for source in sources if source["source_id"] in mixed_ids])
                    expect(page.locator('a[href="/fixture/ifixit"]')).to_have_count(0)
            assert not foreign
        finally:
            page.close()



def exercise_inline_collections(browser, base, viewport):
    catalog = admin_api.SOURCE_CATALOG.get()
    defaults = source_catalog.source_defaults()
    ids = ("openstreetmap", "usda-preservation", "wikipedia-en")
    sources = [
        dict(source_id=sid, name=defaults[sid]["title"], entry_path="/fixture/" + sid,
             category="ZIM", language="English", description="Offline reference",
             icon_png=defaults[sid]["icon_png"])
        for sid in ids
    ]
    groups = [
        dict(kind="collections", group_id="first-fixture", name="First collection",
             source_ids=[ids[1], "unpublished-fixture", ids[0]]),
        dict(kind="collections", group_id="second-fixture", name="Second collection",
             source_ids=[ids[2]]),
    ]
    catalog["library_layout"] = {
        "group_by": "collections",
        "homepage": {"mode": "collections", "modes": {"collections": {
            "sort": "custom", "standalone": [ids[2]],
            "order": ["group:first-fixture", "source:" + ids[2], "group:second-fixture"]}}},
    }
    mobile = viewport["width"] < 768
    page = browser.new_page(viewport=viewport, has_touch=mobile, is_mobile=mobile)
    try:
        with (patch.object(admin_api.AdminAPIHandler, "_public_library", return_value=(sources, groups)),
              patch.object(admin_api.SOURCE_CATALOG, "get", return_value=catalog)):
            page.goto(base + "/")
            first = page.locator(".collection-tile").nth(0)
            second = page.locator(".collection-tile").nth(1)
            toggle = first.locator(":scope > summary")
            expect(page.locator(".collection-tile > summary .action")).to_have_count(0)
            expect(toggle).not_to_contain_text("Browse sources")
            members = first.locator(".collection-members")
            expect(first).not_to_have_attribute("open", "")
            expect(members).to_be_hidden()
            expect(page.locator(".grid > .source-tile > a")).to_have_attribute("href", "/fixture/" + ids[2])
            expect(page.locator(".grid > .source-tile > a .action")).to_have_count(0)
            expect(page.locator(".grid > .source-tile > a")).not_to_contain_text("Explore collection")
            assert page.locator("#collection-title .grid > *").evaluate_all(
                """tiles => tiles.map(tile => tile.querySelector('summary')?.dataset.libraryGroup
                    || tile.querySelector('a').getAttribute('href'))""") == [
                        "group:first-fixture", "/fixture/" + ids[2], "group:second-fixture"]
            toggle.focus()
            page.keyboard.press("Enter")
            expect(first).to_have_attribute("open", "")
            expect(members).to_be_visible()
            assert members.evaluate("element => getComputedStyle(element).borderLeftWidth") == "0px"
            expect(page).to_have_url(base + "/")
            assert members.locator("a.card").evaluate_all("links => links.map(a => a.getAttribute('href'))") == [
                "/fixture/" + ids[1], "/fixture/" + ids[0]]
            expect(page.locator('a[href="/fixture/unpublished-fixture"]')).to_have_count(0)
            expect(members.locator(".source-credit-visible")).to_have_count(0)
            expect(members.locator(".eyebrow .source-mark-notice")).to_be_visible()
            expect(members.locator(".eyebrow .source-mark-notice")).to_contain_text("OpenStreetMap Foundation trademark")
            for notice in source_catalog.source_artwork_notices(sources):
                expect(members).not_to_contain_text(notice)
            expect(members.locator(".source-credits")).to_have_count(0)
            expect(first).to_have_attribute("open", "")
            other = second.locator(":scope > summary")
            other.tap() if mobile else other.click()
            expect(second.locator(".collection-members")).to_be_visible()
            expect(members).to_be_visible()
            assert page.evaluate("""() => {
                const tiles = [...document.querySelectorAll('#collection-title .grid > *')];
                const boxes = tiles.map(tile => tile.getBoundingClientRect());
                const rows = [...document.querySelectorAll('.collection-members a.card')];
                return document.documentElement.scrollWidth <= innerWidth
                    && boxes.every((a, i) => boxes.slice(i + 1).every(b =>
                        a.bottom <= b.top + 1 || b.bottom <= a.top + 1 ||
                        a.right <= b.left + 1 || b.right <= a.left + 1))
                    && rows.every(row => {
                        const rect = row.getBoundingClientRect();
                        return rect.left >= 0 && rect.right <= innerWidth + 1 && rect.height >= 44;
                    });
            }""")
            toggle.tap() if mobile else toggle.click()
            expect(members).to_be_hidden()
            expect(second.locator(".collection-members")).to_be_visible()
            toggle.focus()
            page.keyboard.press("Space")
            expect(members).to_be_visible()
            link = members.locator("a.card").first
            expect(link.locator("img")).to_have_attribute("src", "data:image/png;base64," + sources[1]["icon_png"])
            page.route("**/fixture/**", lambda route: route.fulfill(status=200, body="Reader fixture"))
            link.tap() if mobile else link.click()
            expect(page).to_have_url(base + "/fixture/" + ids[1])
            page.goto(base + "/?collection=second-fixture")
            expect(page.locator(".collection-tile")).to_have_count(0)
            expect(page.locator(".source-tile a.card")).to_have_attribute("href", "/fixture/" + ids[2])
    finally:
        page.close()


def exercise_inline_managed_catalog(browser, base, viewport):
    catalog = admin_api.SOURCE_CATALOG.get()
    sid = "nps-maps"
    path = "/api/library/catalog/" + sid
    source = dict(source_id=sid, name="National Park Service Maps", entry_path=path,
                  category="Catalog", language="English", description="Offline maps",
                  catalog_item_count=30, icon_png="")
    groups = [dict(kind="collections", group_id="map-fixture", name="Maps", source_ids=[sid])]
    catalog["library_layout"] = {"homepage": {"mode":"collections","modes":{"collections":{
        "sort":"custom","standalone":[sid],"order":["group:map-fixture","source:"+sid]}}}}
    page = browser.new_page(viewport=viewport)
    calls = []
    def items(route):
        from urllib.parse import urlsplit, parse_qs
        params = parse_qs(urlsplit(route.request.url).query)
        calls.append(params)
        index = int(params["page"][0])
        query = params.get("q", [""])[0]
        ids = [29] if query else list(range(25 if index == 2 else 0, 30 if index == 2 else 25))
        route.fulfill(json=dict(items=[dict(title=f"Map {i}",path="/api/library/pdf/catalog-item-"+str(i),
            places=["Fixture park"],edition="") for i in ids], page=index,
            total=1 if query else 30,more=not query and index==1,published_count=30))
    try:
        with (patch.object(admin_api.AdminAPIHandler, "_public_library", return_value=([source], groups)),
              patch.object(admin_api.SOURCE_CATALOG, "get", return_value=catalog)):
            page.route("**"+path+"?*",items)
            page.goto(base+"/")
            assert not calls
            top=page.locator(".grid > .source-tile > .catalog-tile")
            top.locator("summary").focus()
            page.keyboard.press("Enter")
            expect(top.locator(".catalog-item-link")).to_have_count(25)
            expect(top.locator("nav")).to_be_visible()
            top.locator("[data-catalog-next]").click()
            expect(top.locator(".catalog-item-link")).to_have_count(5)
            top.locator("input").fill("Map 29")
            top.locator("form button").click()
            expect(top.locator(".catalog-item-link")).to_have_count(1)
            expect(top.locator(".catalog-item-link")).to_contain_text("Map 29")
            expect(page).to_have_url(base+"/")
            page.locator(".collection-tile > summary").click()
            nested=page.locator(".collection-members .catalog-tile")
            nested.locator("summary").click()
            expect(nested.locator(".catalog-item-link")).to_have_count(25)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            top.locator("summary").click()
            expect(top.locator(".catalog-items")).to_be_hidden()
            expect(nested.locator(".catalog-items")).to_be_visible()
            page.route("**/api/library/pdf/catalog-item-*", lambda r:r.fulfill(body="PDF reader fixture"))
            nested.locator(".catalog-item-link").first.click()
            expect(page).to_have_url(base+"/api/library/pdf/catalog-item-0")
    finally:
        page.close()


def exercise_desktop_library_layout(browser, base, artifacts):
    """Exercise full-width single-column rows, natural heights and inline expansion."""
    catalog = admin_api.SOURCE_CATALOG.get()
    icon = source_catalog.WIKIPEDIA_SOURCE["icon_png"]
    long_title = "Complete Guide to Emergency Food Preservation and Safe Household Water Storage"
    long_description = " ".join(["Detailed offline instructions with practical reference information."] * 15)
    ids = ["layout-" + str(i) for i in range(6)]
    sources = [
        dict(source_id=sid, name=long_title if i == 0 else "Reference " + str(i),
             entry_path="/fixture/" + sid, category="ZIM", language="English",
             description=long_description if i == 0 else "Offline reference", icon_png=icon)
        for i, sid in enumerate(ids)
    ]
    groups = [
        dict(kind="collections", group_id="layout-group", name="Reference collection",
             source_ids=ids[:2] + ["unpublished-layout"]),
        dict(kind="categories", group_id="layout-category", name="Reference category",
             source_ids=ids[:2]),
    ]
    catalog["library_layout"] = {
        "group_by": "collections",
        "homepage": {"mode": "collections", "modes": {"collections": {
            "sort": "custom", "standalone": ids,
            "order": ["group:layout-group"] + ["source:" + sid for sid in ids]}}},
    }
    artifacts.mkdir(parents=True, exist_ok=True)
    for width in (320, 390, 768, 1024, 1366, 1920):
        mobile = width < 768
        page = browser.new_page(viewport={"width": width, "height": 900},
                                has_touch=mobile, is_mobile=mobile)
        try:
            with (patch.object(admin_api.AdminAPIHandler, "_public_library", return_value=(sources, groups)),
                  patch.object(admin_api.SOURCE_CATALOG, "get", return_value=catalog)):
                page.goto(base + "/")
                assert_public_header(page, has_filters=True)
                grid = page.locator("#collection-title .grid")
                group = grid.locator(".collection-tile")
                long_card = grid.locator(f':scope > .source-tile > a[href="/fixture/{ids[0]}"]')
                short_card = grid.locator(f':scope > .source-tile > a[href="/fixture/{ids[1]}"]')
                expect(long_card.locator("h3")).to_have_text(long_title)
                expect(long_card.locator(".body p").first).to_have_text(long_description)
                expect(group.locator("summary .action")).to_have_count(0)
                assert grid.evaluate("e => getComputedStyle(e).gridTemplateColumns.split(' ').length") == 1
                assert grid.evaluate("""e => {
                    const bounds = e.getBoundingClientRect();
                    const rows = [...e.children].map(row => row.getBoundingClientRect());
                    return rows.every((r, i) =>
                        Math.abs(r.left - bounds.left) < 1 &&
                        Math.abs(r.width - bounds.width) < 1 &&
                        (!i || r.top >= rows[i - 1].bottom));
                }""")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                if not mobile:
                    assert abs(page.locator("main").bounding_box()["width"] - min(width, 1148)) <= 2
                    help_box = page.locator("#getting-started").bounding_box()
                    grid_box = grid.bounding_box()
                    assert abs(help_box["width"] - grid_box["width"]) <= 1
                    assert abs(help_box["x"] - grid_box["x"]) <= 1
                    assert grid.evaluate("e => getComputedStyle(e).gap") == "10px"
                    assert long_card.bounding_box()["height"] > short_card.bounding_box()["height"]
                    assert short_card.bounding_box()["height"] < 125
                    assert short_card.locator(".art").bounding_box()["width"] == 60
                    assert group.locator("summary").evaluate(
                        "e => getComputedStyle(e).backgroundColor") != short_card.evaluate(
                        "e => getComputedStyle(e).backgroundColor")
                else:
                    assert short_card.locator(".art").bounding_box()["width"] == 56
                assert long_card.locator(".body").evaluate("""e => [...e.children].every(
                    child => child.scrollWidth <= child.clientWidth + 1 &&
                             child.scrollHeight <= child.clientHeight + 1)""")
                page.screenshot(path=str(artifacts / f"library-layout-{width}.png"))
                group.locator("summary").click()
                expect(group.locator(".collection-members a.card")).to_have_count(2)
                assert group.bounding_box()["width"] >= grid.bounding_box()["width"] - 1
                assert group.locator(".collection-members").evaluate(
                    "e => getComputedStyle(e).borderLeftWidth") == "0px"
                assert group.locator(".member-tile .art").first.bounding_box()["width"] == 40
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                page.screenshot(path=str(artifacts / f"library-layout-{width}-expanded.png"))
                for kind, gid in (("collection", "layout-group"), ("category", "layout-category")):
                    page.goto(base + "/?" + kind + "=" + gid)
                    expect(page.locator("#collection-title .source-tile > a")).to_have_count(2)
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    assert page.locator("#collection-title .grid").evaluate(
                        "e => getComputedStyle(e).gridTemplateColumns.split(' ').length") == 1
                page.screenshot(path=str(artifacts / f"library-layout-{width}-filtered.png"))
            with (patch.object(admin_api.AdminAPIHandler, "_public_library", return_value=(sources, [])),
                  patch.object(admin_api.SOURCE_CATALOG, "get", return_value=catalog)):
                page.goto(base + "/")
                assert_public_header(page, has_filters=False)
                page.locator(".library-search summary").click()
                expect(page.locator("#library-search")).to_be_visible()
                page.locator("#library-search").focus()
                page.keyboard.press("Escape")
                expect(page.locator("#library-search")).to_be_hidden()
                page.get_by_role("link", name="Getting Started").click()
                expect(page).to_have_url(base + "/#getting-started")
                page.route("**/admin", lambda route: route.fulfill(status=200, body="Admin fixture"))
                page.get_by_role("link", name="Administration").click()
                expect(page).to_have_url(base + "/admin")
        except Exception:
            page.screenshot(path=str(artifacts / f"library-layout-{width}-failure.png"), full_page=True)
            raise
        finally:
            page.close()


def exercise(browser, base, name, viewport, artifacts):
    context = browser.new_context(viewport=viewport, accept_downloads=True)
    page = context.new_page()
    page.set_default_timeout(10000)
    errors = []
    page.on("pageerror", lambda error: errors.append(
        f"{page.url}: {error}\\n{getattr(error, 'stack', '')}"))
    try:
        check_kiwix_article_navigation(page, base)
        # Test the application through real browser requests, not mock HTML.
        page.goto(base + "/")
        expect(page.get_by_role("link", name="Getting Started")).to_be_visible()
        search_input = page.locator("#library-search")
        expect(search_input).to_be_hidden()
        search_toggle = page.locator('summary[aria-label="Search library"]')
        search_toggle.focus()
        page.keyboard.press("Enter")
        expect(search_input).to_be_visible()
        search_input.fill("emergency")
        search_input.press("Enter")
        expect(page).to_have_url(base + "/search?q=emergency&mode=progressive")
        expect(page.locator("body")).to_be_visible()
        # Public pages are the primary mobile entry points. Protect their
        # layout independently of the authenticated administrator pages.
        for public_path in ("/", "/search?q=emergency"):
            page.goto(base + public_path)
            public_overflow = page.evaluate("""() => ({
                scroll: document.documentElement.scrollWidth,
                viewport: document.documentElement.clientWidth
            })""")
            assert public_overflow["scroll"] <= public_overflow["viewport"] + 2, (
                f"{name} {public_path} public horizontal overflow: {public_overflow}")

        def search_results(query, sources, *, page, start_base):
            first = (page - 1) * 20 + 1
            return [
                dict(source_id="matching", name="Matching source", status="ok",
                     page=page, has_more=page == 1, start_base=start_base,
                     results=[dict(title=f"Water result {i}", href=f"/fixture/article/{i}", snippet="Water")
                              for i in range(first, min(first + 20, 23))]),
                dict(source_id="timeout", name="Slow source", status="timeout", results=[]),
                dict(source_id="no-text", name="Image-only document", status="no_text", results=[]),
                dict(source_id="no-match", name="Unrelated source", status="ok", results=[]),
            ]

        with patch.object(admin_api.AdminAPIHandler, "_search_published_content", side_effect=search_results):
            page.goto(base + "/search?q=water")
            section = page.get_by_role("region", name="Matching source")
            expect(section.get_by_role("listitem")).to_have_count(20)
            expect(section.get_by_role("link", name="Water result 20")).to_be_visible()
            disclosure = section.locator("summary")
            disclosure.focus()
            page.keyboard.press("Enter")
            expect(section.get_by_role("link", name="Water result 20")).to_be_hidden()
            page.keyboard.press("Enter")
            expect(section.get_by_role("link", name="Water result 20")).to_be_visible()
            issue = page.get_by_text("Slow source — Search timed out")
            expect(issue).to_be_hidden()
            page.get_by_text("Search incomplete · 1 affected source").click()
            expect(issue).to_be_visible()
            expect(page.get_by_text("Image-only document")).to_have_count(0)
            expect(page.get_by_text("Unrelated source")).to_have_count(0)
            section.get_by_role("link", name="Next page").click()
            expect(section.get_by_role("listitem")).to_have_count(2)
            expect(section.get_by_role("link", name="Water result 21")).to_be_visible()
            expect(section.get_by_role("link", name="Next page")).to_have_count(0)
            section.get_by_role("link", name="Previous page").click()
            expect(section.get_by_role("link", name="Water result 20")).to_be_visible()

        progressive_calls = []

        def progressive_results(query, sources, *, page, start_base):
            source_id = sources[0]["source_id"]
            if query == "absent":
                return [dict(source_id=source_id, status="ok", page=page,
                             has_more=False, start_base=start_base, results=[])]
            progressive_calls.append((source_id, page))
            failed = source_id == "slow" and progressive_calls.count(("slow", 1)) == 1
            start = (page - 1) * 20 + 1
            return [dict(source_id=source_id, status="timeout" if failed else "ok",
                         page=page, has_more=page == 1 and not failed, start_base=start_base,
                         results=[] if failed else [
                             admin_api.library_search.Result(f"{source_id} result {i}", f"/fixture/{i}")
                             for i in range(start, min(start + 20, 23))
                         ])]

        with patch.object(admin_api.AdminAPIHandler, "_public_library", return_value=(
                [dict(source_id="matching", name="Matching source"), dict(source_id="slow", name="Slow source")], []
        )), patch.object(admin_api.AdminAPIHandler, "_search_published_content", side_effect=progressive_results):
            page.goto(base + "/search?q=water&mode=progressive")
            section = page.locator('[data-source="matching"]')
            expect(section.get_by_role("listitem")).to_have_count(4)
            retry = page.get_by_role("button", name="Retry Slow source")
            expect(retry).to_be_visible()
            expect(page.locator('[data-source="slow"]')).to_be_hidden()
            assert section.bounding_box()["y"] < retry.bounding_box()["y"]
            section.locator("summary").click()
            expect(section.get_by_role("link", name="matching result 1")).to_be_hidden()
            retry.click()
            expect(page.get_by_role("link", name="slow result 1")).to_be_visible()
            expect(page.locator(".search-issues")).to_be_hidden()
            expect(section.get_by_role("link", name="matching result 1")).to_be_hidden()
            section.locator("summary").click()
            more = section.get_by_role("button", name="Show more from Matching source")
            for _ in range(5):
                more.click()
            expect(section.get_by_role("link", name="matching result 22")).to_be_visible()
            expect(more).to_be_hidden()
            expect(page).to_have_url(base + "/search?q=water&mode=progressive")
            assert sorted(progressive_calls) == [("matching", 1), ("matching", 2), ("slow", 1), ("slow", 1)]
            page.goto(base + "/search?q=absent&mode=progressive")
            expect(page.get_by_text("No results found", exact=True)).to_be_visible()
            expect(page.locator("#search-results section:visible")).to_have_count(0)

        # Browser navigation must not bypass the sign-in boundary.
        page.goto(base + "/admin/sources")
        expect(page).to_have_url(base + "/admin/login")
        page.locator("#username").fill("admin")
        page.locator("#password").fill("wrong-password")
        page.locator("#submit").click()
        expect(page.locator("#feedback")).to_contain_text("Invalid")
        # An invalid login must not establish a session, even if the user
        # navigates directly to another protected route in the same tab.
        page.goto(base + "/admin/settings")
        expect(page).to_have_url(base + "/admin/login")
        page.locator("#username").fill("admin")
        page.locator("#password").fill("browser-only-fixture-password")
        page.locator("#submit").click()
        expect(page).to_have_url(base + "/admin")
        expect(page.locator("h1")).to_contain_text("Sources")
        other_tab = context.new_page()
        try:
            other_tab.goto(base + "/")
            other_tab.bring_to_front()
            page.bring_to_front()
            page.reload()
            expect(page).to_have_url(base + "/admin")
            expect(page.locator("h1")).to_contain_text("Sources")
        finally:
            other_tab.close()
        # The settings page polls storage status. A local import inside
        # do_GET previously shadowed WIKIPEDIA_SOURCE and crashed this API.
        storage_status = context.request.get(base + "/api/storage-status")
        assert storage_status.status in (200, 503), (
            name, "storage status endpoint crashed", storage_status.status)
        assert isinstance(storage_status.json(), dict)

        # An authenticated browser context must not authorize a separate
        # browser context. This catches accidental global auth state and
        # cookie leakage in the real HTTP handler (no mock responses).
        isolated = browser.new_context(viewport=viewport)
        try:
            outsider = isolated.new_page()
            for protected in ("/admin", "/admin/sources", "/admin/add-content", "/admin/organization", "/admin/appearance", "/admin/settings", "/admin/updates"):
                outsider.goto(base + protected)
                expect(outsider).to_have_url(base + "/admin/login")
            outsider.goto(base + "/")
            expect(outsider.locator("body")).to_be_visible()
            # The original authenticated context must remain signed in.
            page.goto(base + "/admin")
            expect(page.locator("h1")).to_contain_text("Sources")
        finally:
            isolated.close()

        # A real modal and its controls need to be operable at both widths.
        guide_trigger = page.locator("#source-guide-open")
        page.get_by_label("More admin tools").click()
        guide_trigger.focus()
        expect(guide_trigger).to_be_focused()
        page.keyboard.press("Enter")
        expect(page.locator("#source-guide")).to_be_visible()
        assert not page.locator("#source-guide").evaluate("(dialog) => dialog.matches(':modal')")
        page.keyboard.press("Escape")
        expect(page.locator("#source-guide")).to_be_hidden()
        expect(page.locator("#source-guide")).to_be_hidden()
        # Opening the guide a second time must work after an Escape dismissal.
        page.get_by_label("More admin tools").click()
        guide_trigger.focus()
        page.keyboard.press("Enter")
        expect(page.locator("#source-guide")).to_be_visible()
        assert not page.locator("#source-guide").evaluate("(dialog) => dialog.matches(':modal')")
        page.keyboard.press("Escape")
        expect(page.locator("#source-guide")).to_be_hidden()
        expect(page.locator("#source-guide")).to_be_hidden()
        # Dismissed guidance must not trap subsequent keyboard navigation.
        page.get_by_label("More admin tools").click()
        guide_trigger.focus()
        expect(guide_trigger).to_be_focused()
        page.get_by_label("More admin tools").click()

        filter_toggle = page.locator("#source-filter-toggle")
        filter_toggle.focus()
        expect(filter_toggle).to_be_focused()
        page.keyboard.press("Enter")
        expect(page.locator("#source-filters-panel")).to_be_visible()
        filters = page.locator("#source-filters-panel")
        first_source = page.locator(".source-card").first
        assert filters.bounding_box()["y"] < first_source.bounding_box()["y"]
        expect(page.locator("#source-filter-count")).to_be_visible()
        expect(page.locator("#group-panel")).to_be_hidden()
        expect(page.locator("#source-filter-toggle")).to_have_attribute("aria-expanded", "true")
        expect(page.locator("#source-filter-search")).to_be_visible()
        filter_toggle.focus()
        page.keyboard.press("Enter")
        expect(page.locator("#source-filters-panel")).to_be_hidden()
        expect(filter_toggle).to_have_attribute("aria-expanded", "false")

        # Exercise live JS form submission, dynamic reload, search and edit.
        add_source = page.locator("#source-add")
        add_source.focus()
        expect(add_source).to_be_focused()
        page.keyboard.press("Enter")
        expect(page).to_have_url(base + "/admin/add-content")
        expect(page.locator("h1.add-content-heading")).to_have_text("Add content")
        expect(page.locator("#source-dialog")).to_be_visible()
        assert not page.locator("#source-dialog").evaluate("(dialog) => dialog.matches(':modal')")
        assert page.locator("#source-icon-preview").is_hidden()
        order = page.locator("#source-form").evaluate("""form => [
          form.querySelector('#catalog-title').compareDocumentPosition(form.querySelector('#catalog-url')) & Node.DOCUMENT_POSITION_FOLLOWING,
          form.querySelector('#catalog-url').compareDocumentPosition(form.querySelector('#source-upload-file')) & Node.DOCUMENT_POSITION_FOLLOWING
        ]""")
        assert order == [4, 4], order
        title = "Browser Regression " + name
        sid = "browser-regression-" + name
        page.locator("#catalog-title").fill(title)
        page.locator("#catalog-format").select_option("pdf")
        page.locator("#catalog-url").fill("https://publisher.org/download.pdf")
        expect(page.locator("#catalog-update-policy")).to_have_value("recommend")
        # New datasets cannot opt into unattended work before installation.
        for kind in ("json", "csv"):
            page.locator("#catalog-format").select_option(kind)
            page.locator("#catalog-url").fill("https://publisher.org/api/export")
            page.locator("#catalog-update-method").select_option("head")
            page.locator("#catalog-update-policy").select_option("disabled")
            page.locator("#catalog-update-policy").select_option("notify")
            expect(page.locator("#catalog-update-policy")).to_have_value("notify")
            expect(page.locator("#catalog-update-method")).to_have_value("head")
            expect(page.locator("#test-update-endpoint")).to_be_enabled()
            expect(page.locator('#catalog-update-policy option[value="automatic"]')).to_be_disabled()
            expect(page.locator('#catalog-update-policy option[value="scheduled"]')).to_be_disabled()
            page.locator("#catalog-update-method").select_option("manual")
            expect(page.locator("#catalog-update-policy")).to_have_value("disabled")
            expect(page.locator('#catalog-update-policy option[value="notify"]')).to_be_disabled()
            page.locator("#catalog-update-method").select_option("head")
            page.locator("#catalog-update-policy").select_option("notify")
            expect(page.locator("#catalog-update-policy")).to_have_value("notify")
        page.locator("#catalog-format").select_option("pdf")
        page.locator("#catalog-url").fill("https://publisher.org/download.pdf")
        page.locator("#catalog-update-method").select_option("head")
        page.locator("#catalog-update-endpoint").fill("https://publisher.org/metadata")
        assert page.locator("#catalog-update-policy option").evaluate_all("(options) => options.map(o => o.value)") == ["notify", "recommend", "automatic", "scheduled", "disabled"]
        page.locator("#catalog-update-policy").select_option("notify")
        with page.expect_response(lambda r: r.url.endswith("/api/update-endpoint-test") and r.status == 200):
            page.locator("#test-update-endpoint").click()
        expect(page.locator("#update-endpoint-feedback")).to_contain_text("strong ETag")
        page.locator("#catalog-update-endpoint").fill("https://127.0.0.1/private")
        with page.expect_response(lambda r: r.url.endswith("/api/update-endpoint-test") and r.status == 400):
            page.locator("#test-update-endpoint").click()
        expect(page.locator("#update-endpoint-feedback")).to_contain_text("plain HTTPS")
        page.locator("#catalog-update-endpoint").fill("https://publisher.org/metadata")
        # The application intentionally reloads after a catalog mutation.
        # Wait for that navigation, not just an already-present DOM element.
        with page.expect_navigation(wait_until="domcontentloaded"):
            page.locator('#source-form [type="submit"]').click()
        expect(page.locator(".source-card[data-source-id='" + sid + "']")).to_be_visible(timeout=15000)

        search = page.locator("#source-filter-search")
        expect(search).to_be_visible()
        search.fill("not-a-match-" + name)
        expect(page.locator(".source-card[data-source-id='" + sid + "']")).to_be_hidden()
        # Case-insensitive search and whitespace handling are important for
        # source discovery on narrow/mobile screens.
        search.fill(title.upper())
        expect(page.locator(".source-card[data-source-id='" + sid + "']")).to_be_visible()
        search.fill(title)
        expect(page.locator(".source-card[data-source-id='" + sid + "']")).to_be_visible()
        search.fill("")

        # The desktop toolbar stays compact, with selected counts and actions
        # hidden until the operator enters select mode.
        expect(page.get_by_role("navigation", name="Administration tools")).to_be_visible()
        expect(page.locator("#mobile-selection")).to_be_hidden()
        expect(page.locator(".source-order-controls").first).to_be_hidden()
        # Bulk-selection state and keyboard access: no action is executed.
        selection_toggle = page.locator("#source-select-mode")
        page.get_by_label("More admin tools").click()
        selection_toggle.focus()
        expect(selection_toggle).to_be_focused()
        page.keyboard.press("Enter")
        expect(selection_toggle).to_have_attribute("aria-pressed", "true")
        expect(page.locator("#group-select-all")).to_be_visible()
        expect(page.locator("#group-count")).to_contain_text("0 of ")
        checks = page.locator("[data-group-select]")
        total = checks.count()
        for index in range(3):
            checks.nth(index).check()
        expect(page.locator("#group-count")).to_have_text(f"3 of {total} sources selected")
        expect(page.locator("#source-selection-panel")).to_be_hidden()
        page.evaluate("window.scrollTo(0, 650)")
        bar = page.locator("#mobile-selection")
        toolbar = page.get_by_role("navigation", name="Administration tools")
        assert abs(bar.bounding_box()["y"] - toolbar.bounding_box()["height"]) < 2
        page.locator("#mobile-selection-done").click()
        expect(selection_toggle).to_have_attribute("aria-pressed", "false")
        expect(page.locator("#group-select-all")).to_be_hidden()

        card = page.locator(".source-card[data-source-id='" + sid + "']")
        card.locator("summary.source-header").click()
        edit_source = card.locator("[data-catalog-edit]")
        edit_source.focus()
        expect(edit_source).to_be_focused()
        page.keyboard.press("Enter")
        expect(page.locator("#source-dialog")).to_be_visible()
        expect(page.locator("#catalog-title")).to_have_value(title)
        expect(page.locator("#catalog-url")).to_have_value("https://publisher.org/download.pdf")
        expect(page.locator("#catalog-update-endpoint")).to_have_value("https://publisher.org/metadata")
        expect(page.locator("#catalog-update-method")).to_have_value("head")
        expect(page.locator("#catalog-update-policy")).to_have_value("notify")
        expect(page.locator("#catalog-update-periodic")).to_have_count(0)
        icon_file = page.locator("#source-icon-file")
        icon_file.set_input_files(str(Path(__file__).resolve().parents[1] / "templates" / "favicon.png"))
        expect(page.locator("#source-icon-preview img")).to_be_visible()
        page.locator("#catalog-description").fill("Verified through real browser UI")
        # The application intentionally reloads after a catalog mutation.
        # Wait for that navigation, not just an already-present DOM element.
        with page.expect_navigation(wait_until="domcontentloaded"):
            page.locator('#source-form [type="submit"]').click()
        expect(page.locator(".source-card[data-source-id='" + sid + "']")).to_be_visible(timeout=15000)

        expect(card.locator(".source-symbol img")).to_be_visible()
        if card.get_attribute("open") is None:
            card.locator("summary.source-header").click()
        card.locator("[data-catalog-edit]").click()
        page.locator("#source-icon-remove").click()
        expect(page.locator("#source-icon-preview img")).to_have_count(0)
        page.locator("#source-cancel").click()
        expect(card.locator(".source-symbol img")).to_be_visible()
        card.locator("[data-catalog-edit]").click()
        page.locator("#source-icon-remove").click()
        with page.expect_navigation(wait_until="domcontentloaded"):
            page.locator('#source-form [type="submit"]').click()
        expect(card.locator(".source-symbol img")).to_have_count(0)

        # Closed #68/#70/#77: browser-provided filename populates a new
        # document's title and format. Cancel must not persist the candidate.
        page.locator("#source-add").click()
        # The upload input exists before openForm resets the editor and installs
        # the Add content view. Wait for the visible form before attaching a file.
        expect(page.locator("#source-dialog")).to_be_visible()
        page.locator("#source-upload-file").set_input_files({
            "name": "Offline_Guide.epub",
            "mimeType": "application/epub+zip",
            "buffer": b"disposable metadata-only fixture",
        })
        expect(page.locator("#catalog-title")).to_have_value("Offline Guide")
        expect(page.locator("#catalog-format")).to_have_value("epub")
        # The canceled browser upload must not create a catalog record or
        # retain the selected file when the dialog is reopened.
        assert page.locator(".source-card[data-source-id='offline-guide']").count() == 0
        cancel_source = page.locator("#source-cancel")
        cancel_source.focus()
        expect(cancel_source).to_be_focused()
        page.keyboard.press("Enter")
        expect(page.locator("#source-dialog")).to_be_hidden()
        assert page.locator(".source-card[data-source-id='offline-guide']").count() == 0
        page.locator("#source-add").click()
        expect(page.locator("#source-dialog")).to_be_visible()
        expect(page.locator("#source-upload-file")).to_have_value("")
        page.locator("#source-cancel").click()

        # Closed #78: independent search/format/publication/download filters,
        # reset and counts without a sort selector.
        page.locator("#source-filter-toggle").click()
        page.locator("#source-filter-format").select_option("pdf")
        expect(page.locator(".source-card[data-source-id='" + sid + "']")).to_be_visible()
        page.locator("#source-filter-download").select_option("downloaded")
        expect(page.locator(".source-card[data-source-id='" + sid + "']")).to_be_hidden()
        page.locator("#source-filter-download").select_option("")
        page.locator("#source-filter-publication").select_option("published")
        expect(page.locator(".source-card[data-source-id='" + sid + "']")).to_be_hidden()
        reset_filters = page.locator("#source-filter-reset")
        reset_filters.focus()
        expect(reset_filters).to_be_focused()
        page.keyboard.press("Enter")
        expect(page.locator(".source-card[data-source-id='" + sid + "']")).to_be_visible()
        expect(page.locator("#source-filter-format")).to_have_value("")
        expect(page.locator("#source-filter-download")).to_have_value("")
        expect(page.locator("#source-filter-publication")).to_have_value("")
        expect(page.locator("#source-filter-search")).to_have_value("")
        expect(page.locator("#source-filter-sort")).to_have_count(0)
        page.locator("#source-filter-toggle").click()

        # Closed #71: selection checkboxes are opt-in and bulk publication
        # remains gated for the unverified disposable source.
        page.get_by_label("More admin tools").click()
        page.locator("#source-select-mode").click()
        check = page.locator('[data-group-select][value="' + sid + '"]')
        check.focus()
        expect(check).to_be_focused()
        page.keyboard.press("Space")
        expect(check).to_be_checked()
        expect(page.locator("#group-count")).to_have_text(re.compile(r"^1 of \d+ sources selected$"))
        page.locator("#mobile-actions-open").click()
        expect(page.locator("#bulk-publish")).to_be_disabled()
        expect(page.locator("#bulk-unpublish")).to_be_disabled()
        page.get_by_role("button", name="Batch download").click()
        expect(page.locator("#bulk-preview-summary")).to_contain_text("1 download")
        expect(page.locator("#bulk-preview-capacity")).to_have_text("Current storage capacity is unavailable.")

        def bounded_preview(route):
            response = route.fetch().json()
            response["capacity"] = {"state": "fits_with_unknown_sizes", "available_bytes": 33554432,
                                    "reserve_bytes": 0, "staging_upper_bound_bytes": 16777216}
            response["sources"][0].update(installed_bytes=1000, peak_bytes=1000000000)
            route.fulfill(json=response)

        page.get_by_role("button", name="Batch download").click()  # Collapse the first preview.
        page.route("**/api/acquisition-preview", bounded_preview)
        page.get_by_role("button", name="Batch download").click()
        expect(page.locator("#bulk-preview-capacity")).to_contain_text("Enough space")
        expect(page.locator("#bulk-preview-sources")).to_be_hidden()
        page.get_by_text("Storage details", exact=True).click()
        expect(page.locator("#bulk-preview-storage")).to_contain_text("Staging could use up to 16.78 MB")
        expect(page.locator("#bulk-preview-sources")).to_contain_text("Installed 1 kB")
        expect(page.locator("#bulk-preview-sources")).to_contain_text("Peak 1 GB")
        page.unroute("**/api/acquisition-preview", bounded_preview)
        batch_jobs = []
        job_id = "a" * 32

        def batch_downloads(route):
            if route.request.method == "GET":
                route.fulfill(json={"jobs": batch_jobs})
                return
            payload = route.request.post_data_json
            if payload.get("cancel") == job_id:
                batch_jobs[0]["state"] = "cancelled"
                route.fulfill(status=202, json={"accepted": True})
                return
            assert payload["confirm"] is True and payload["source_ids"] == [sid]
            batch_jobs.append(dict(id=job_id, source_id=sid, title="Fixture download",
                                   bytes=16777216, state="queued", stop=0, detail=""))
            route.fulfill(status=202, json={"job_ids": [job_id]})

        page.route("**/api/acquisition-batch", batch_downloads)
        page.get_by_role("button", name="Start downloads").click()
        queued_card = page.locator(f'.source-card[data-source-id="{sid}"]')
        expect(page.get_by_text("Batch downloads", exact=True)).to_have_count(0)
        expect(queued_card.locator("[data-batch-status]")).to_have_text("Waiting for a download slot")
        if not queued_card.evaluate("(card) => card.open"):
            queued_card.locator(".source-header").click()
        queued_card.get_by_role("button", name="Cancel queued download").click()
        expect(queued_card.locator("[data-batch-status]")).to_have_text("Batch download cancelled")
        batch_jobs[0].update(state="completed", id="b" * 32)
        expect(queued_card.locator("[data-batch-status]")).to_be_hidden()
        page.unroute("**/api/acquisition-batch", batch_downloads)
        # An unrelated profile change should reconcile without reload.
        before = admin_api.SOURCE_CATALOG.get()
        unrelated = next(row for row in before["sources"] if row["source_id"] != sid)
        updated = admin_api.SOURCE_CATALOG.mutate("edit", unrelated["source_id"],
            {"description": "Updated by the fixture while the page is open"}, before["revision"])
        page.wait_for_function("(rev) => window.axiomSourceRevision() === rev", arg=updated["revision"])
        expect(page.get_by_role("button", name="Reload sources")).to_have_count(0)
        expect(page.locator('[data-group-select][value="' + sid + '"]')).to_be_checked()
        page.locator("#bulk-more-actions summary").click()
        page.get_by_role("button", name="Export ZIM verification manifest").click()
        expect(page.locator("#catalog-feedback")).to_contain_text("Choose only installed, verified ZIM sources")
        with page.expect_download() as download:
            page.get_by_role("button", name="Export selected sources").click()
        manifest = download.value.path().read_bytes()
        check.uncheck()
        page.get_by_role("button", name="Presets and saved selections").click()
        page.get_by_label("Starter preset").select_option("medical")
        expect(page.locator("#selection-file-matches")).to_contain_text("CDC")
        expect(page.get_by_role("button", name="Select matching sources")).to_be_enabled()
        transfer = {"kind": "axiom-local-transfer", "version": 1, "artifacts": [{
            "source_id": sid, "format": "zim", "title": "Portable reference", "language": "eng",
            "edition": "2026-01", "bytes": 4096, "filename": "reference.zim",
            "sha256": "a" * 64, "license": "Synthetic fixture", "provenance": "",
        }]}
        page.locator("#selection-file").set_input_files({
            "name": "transfer.json", "mimeType": "application/json", "buffer": json.dumps(transfer).encode(),
        })
        expect(page.locator("#selection-file-matches")).to_contain_text("Local source ID already configured")
        expect(page.get_by_role("button", name="Select matching sources")).to_be_disabled()
        page.locator("#selection-file").set_input_files({
            "name": "selection.json", "mimeType": "application/json", "buffer": manifest,
        })
        expect(page.locator("#selection-file-matches")).to_contain_text("Matches this catalog · PDF")
        expect(page.locator("#selection-storage-summary")).to_contain_text("Installed unknown")
        mismatch = json.loads(manifest)
        mismatch["sources"][0]["edition"] = "2025"
        page.locator("#selection-file").set_input_files({
            "name": "other-edition.json", "mimeType": "application/json", "buffer": json.dumps(mismatch).encode(),
        })
        expect(page.locator("#selection-file-matches")).to_contain_text("Requested PDF / 2025")
        expect(page.locator("#selection-file-matches")).to_contain_text("Local PDF")
        expect(page.get_by_role("button", name="Select matching sources")).to_be_disabled()
        page.locator("#selection-file").set_input_files({
            "name": "selection.json", "mimeType": "application/json", "buffer": manifest,
        })
        expect(page.get_by_role("button", name="Select matching sources")).to_be_enabled()
        expect(check).not_to_be_checked()
        page.get_by_role("button", name="Select matching sources").click()
        expect(check).to_be_checked()
        expect(page.get_by_role("button", name="Browse Kiwix catalog")).to_have_count(0)
        check.focus()
        page.keyboard.press("Space")
        expect(check).not_to_be_checked()
        expect(page.locator("#bulk-selection")).to_be_hidden()
        expect(page.locator("#bulk-preview-result")).to_be_hidden()
        page.get_by_label("More admin tools").click()
        page.locator("#source-select-mode").click()

        # Closed #3/#76: explicit cancel leaves source intact, confirmed
        # removal deletes ONLY the test catalog entry (no artifact exists).
        card = page.locator(".source-card[data-source-id='" + sid + "']")
        # Edit/save preserves expanded cards across reloads. Do not collapse
        # an already-open card before interacting with its Remove button.
        if not card.evaluate("(element) => element.open"):
            card.locator("summary.source-header").click()
        panel = card.locator("[data-source-organization]")
        # Closing and reopening a source resets its independent disclosure.
        if panel.evaluate("element => element.open"):
            panel.locator(":scope > summary").click()
        expect(panel.locator(".source-organization-body")).to_be_hidden()
        panel.locator(":scope > summary").focus()
        page.keyboard.press("Enter")
        expect(panel.locator(".source-organization-body")).to_be_visible()
        expect(card.locator(".group-membership")).to_have_count(0)
        categories = panel.locator('[data-source-membership="categories"]')
        collections = panel.locator('[data-source-membership="collections"]')
        categories.locator("[data-membership-toggle]").click()
        expect(categories.locator("[data-membership-search]")).to_be_focused()
        collections.locator("[data-membership-toggle]").click()
        expect(categories.locator(".membership-picker-content")).to_be_hidden()
        expect(collections.locator("[data-membership-search]")).to_be_focused()
        page.keyboard.press("Escape")
        expect(collections.locator(".membership-picker-content")).to_be_hidden()
        expect(collections.locator("[data-membership-toggle]")).to_be_focused()
        inline_groups = {}
        for kind in ("categories", "collections", "tags"):
            organization = panel.locator('[data-source-membership="' + kind + '"]')
            organization.locator("[data-membership-toggle]").click()
            search = organization.locator("[data-membership-search]")
            search.fill("no-such-membership-" + name)
            expect(organization.locator("[data-membership-empty]")).to_be_visible()
            page.evaluate("window.axiomRefreshSources?.()")
            expect(search).to_have_value("no-such-membership-" + name)
            expect(organization.locator(".membership-picker-content")).to_be_visible()
            inline_name = "Inline " + kind + " " + name + " " + "long-name-" * 4
            inline_groups[kind] = inline_name
            organization.locator("[data-membership-name]").fill(inline_name)
            with page.expect_navigation(wait_until="domcontentloaded"):
                organization.get_by_role("button", name="Create and add").click()
            chip = organization.get_by_role("button", name=re.compile(r"^Remove " + re.escape(inline_name)))
            expect(chip).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            with page.expect_navigation(wait_until="domcontentloaded"):
                chip.click()
            expect(chip).to_have_count(0)
            organization.locator("[data-membership-toggle]").click()
            search.fill(inline_name)
            result = organization.locator("[data-membership-options]").get_by_role("button", name=inline_name, exact=True)
            expect(result).to_be_visible()
            search.focus()
            page.keyboard.press("ArrowDown")
            expect(result).to_be_focused()
            with page.expect_navigation(wait_until="domcontentloaded"):
                page.keyboard.press("Enter")
            expect(chip).to_be_visible()
            with page.expect_navigation(wait_until="domcontentloaded"):
                chip.click()
            expect(chip).to_have_count(0)
        panel.locator(":scope > summary").click()
        expect(panel.locator(".source-organization-body")).to_be_hidden()
        expect(card.locator("[data-catalog-remove]")).to_be_hidden()
        more_actions = card.get_by_text("More actions", exact=True)
        menu_box = more_actions.bounding_box()
        edit_box = card.locator("[data-catalog-edit]").bounding_box()
        assert menu_box and edit_box
        assert abs(menu_box["height"] - edit_box["height"]) < 1
        if name == "desktop":
            assert menu_box["height"] == 36
            assert abs(menu_box["y"] - edit_box["y"]) < 1
        more_actions.click()
        expect(card.get_by_role("button", name="Remove source")).to_be_visible()
        remove_source = card.locator("[data-catalog-remove]")
        remove_source.focus()
        expect(remove_source).to_be_focused()
        page.keyboard.press("Enter")
        confirmation = card.get_by_role("group", name="Confirm action")
        expect(confirmation).to_be_visible()
        confirmation.get_by_role("button", name="Cancel", exact=True).click()
        expect(confirmation).to_have_count(0)
        expect(card).to_be_visible()
        # Cancelling the inline confirmation must preserve the catalog entry
        # even after a fresh server response, not only in the current DOM.
        page.reload()
        card = page.locator(".source-card[data-source-id='" + sid + "']")
        expect(card).to_be_visible()
        if not card.evaluate("(element) => element.open"):
            card.locator("summary.source-header").click()
        card.get_by_text("More actions", exact=True).click()
        remove_source = card.locator("[data-catalog-remove]")
        remove_source.focus()
        page.keyboard.press("Enter")
        with page.expect_navigation(wait_until="domcontentloaded"):
            card.get_by_role("group", name="Confirm action").get_by_role("button", name="Confirm", exact=True).click()
        expect(page.locator(".source-card[data-source-id='" + sid + "']")).to_have_count(0)
        page.reload()
        expect(page.locator(".source-card[data-source-id='" + sid + "']")).to_have_count(0)

        # Closed #71: manage an ephemeral collection in its own namespace.
        page.goto(base + "/admin/appearance")
        # #52: Keyboard reorder, persist the preference across reload, then reset.
        layout_rows = page.locator("#layout-sources > li")
        old_order = layout_rows.evaluate_all("(items) => items.map(item => item.dataset.layoutSource)")
        assert len(old_order) >= 2
        move_up = layout_rows.nth(1).locator('[data-layout-move="-1"]')
        move_up.focus()
        page.keyboard.press("Enter")
        expect(layout_rows.first).to_have_attribute("data-layout-source", old_order[1])
        expect(layout_rows.first.locator('[data-layout-move="1"]')).to_be_focused()
        mode = page.locator("#layout-group-by")
        assert mode.locator("option").all_text_contents() == ["Sources", "Collections", "Categories", "Tags"]
        mode.select_option("collections")
        standalone = page.locator("#layout-standalone")
        standalone.locator("summary").click()
        boxes = standalone.get_by_role("checkbox")
        total = boxes.count()
        assert total >= 2
        select_all = standalone.get_by_role("button", name="Select all", exact=True)
        deselect_all = standalone.get_by_role("button", name="Deselect all", exact=True)
        if deselect_all.is_enabled():
            deselect_all.click()
        expect(standalone.locator("#layout-standalone-count")).to_have_text("(0)")
        expect(deselect_all).to_be_disabled()
        expect(page.locator("#layout-sources > [data-layout-source]")).to_have_count(0)
        search = standalone.get_by_role("searchbox")
        search.fill("no-matching-source-for-bulk-selection")
        expect(boxes).to_have_count(0)
        select_all.click()
        expect(standalone.locator("#layout-standalone-count")).to_have_text(f"({total})")
        expect(select_all).to_be_disabled()
        expect(page.locator("#layout-sources > [data-layout-source]")).to_have_count(total)
        search.clear()
        expect(standalone.locator("input[type=checkbox]:checked")).to_have_count(total)
        deselect_all.click()
        expect(standalone.locator("input[type=checkbox]:checked")).to_have_count(0)
        expect(page.locator("#layout-sources > [data-layout-source]")).to_have_count(0)
        select_all.click()
        mode.select_option("categories")
        mode.select_option("collections")
        expect(standalone.locator("input[type=checkbox]:checked")).to_have_count(total)
        with page.expect_navigation(wait_until="domcontentloaded"):
            page.get_by_role("button", name="Save library layout").click()
        expect(page.locator("#layout-group-by")).to_have_value("collections")
        expect(standalone.locator("#layout-standalone-count")).to_have_text(f"({total})")
        expect(standalone.locator("input[type=checkbox]:checked")).to_have_count(total)
        page.locator("#layout-group-by").select_option("sources")
        expect(layout_rows.first).to_have_attribute("data-layout-source", old_order[1])
        with page.expect_navigation(wait_until="domcontentloaded"):
            page.get_by_role("button", name="Reset appearance to default").click()
        expect(layout_rows.first).to_have_attribute("data-layout-source", old_order[1])
        expect(page.locator("#layout-group-by")).to_have_value("sources")
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), name
        page.goto(base + "/admin/organization")
        group_name = "Browser Group " + name
        renamed = "Browser Renamed " + name
        for kind, inline_name in inline_groups.items():
            page.get_by_role("tab", name=kind.capitalize()).click()
            page.get_by_role("button", name="Delete " + inline_name, exact=True).click()
            with page.expect_navigation(wait_until="domcontentloaded"):
                page.get_by_role("group", name="Confirm action").get_by_role("button", name="Confirm", exact=True).click()
            expect(page.get_by_role("button", name="Delete " + inline_name, exact=True)).to_have_count(0)
        page.get_by_role("tab", name="Collections").click()
        page.locator("#manage-new").fill(group_name)
        create_group = page.locator("#manage-create")
        create_group.focus()
        expect(create_group).to_be_focused()
        with page.expect_navigation(wait_until="domcontentloaded"):
            page.keyboard.press("Enter")
        page.get_by_role("tab", name="Collections").click()
        page.get_by_role("button", name="Rename " + group_name).click()
        row_input = page.get_by_role("textbox", name="Name of " + group_name)
        expect(row_input).to_be_visible()
        row_input.fill(renamed)
        rename_group = page.get_by_role("button", name="Save", exact=True)
        rename_group.focus()
        expect(rename_group).to_be_focused()
        with page.expect_navigation(wait_until="domcontentloaded"):
            page.keyboard.press("Enter")
        page.get_by_role("tab", name="Collections").click()
        artwork_button = page.get_by_role("button", name="Change artwork for " + renamed)
        artwork_row = page.locator(".organization-row").filter(has=artwork_button)
        with page.expect_navigation(wait_until="domcontentloaded"):
            artwork_row.locator('input[type="file"]').set_input_files({
                "name": "artwork.png", "mimeType": "image/png",
                "buffer": b64decode(source_catalog.WIKIPEDIA_SOURCE["icon_png"]),
            })
        artwork = artwork_row.locator("img")
        expect(artwork).to_be_visible()
        assert artwork.evaluate("img => img.naturalWidth === 96 && img.naturalHeight === 96")
        with page.expect_navigation(wait_until="domcontentloaded"):
            page.get_by_role("button", name="Reset artwork for " + renamed).click()
        expect(artwork).to_have_count(0)
        expect(page.get_by_role("button", name="Manage members of " + renamed)).to_be_visible()
        page.get_by_role("button", name="Manage members of " + renamed).click()
        available = page.locator("#available-members .membership-row")
        included = page.locator("#included-members .membership-row")
        assert available.count() >= 2
        first_id = available.nth(0).get_attribute("data-member-id")
        second_id = available.nth(1).get_attribute("data-member-id")
        available.nth(0).locator("input").check()
        available.nth(1).locator("input").check()
        with page.expect_navigation(wait_until="domcontentloaded"):
            page.locator("#add-selected-members").click()
        expect(included).to_have_count(2)
        old_first = included.first.get_attribute("data-member-id")
        old_second = included.nth(1).get_attribute("data-member-id")
        assert {old_first, old_second} == {first_id, second_id}
        with page.expect_navigation(wait_until="domcontentloaded"):
            included.nth(1).get_by_role("button", name=re.compile(r"^Move .* up$")).click()
        expect(included.first).to_have_attribute("data-member-id", old_second)
        with page.expect_navigation(wait_until="domcontentloaded"):
            included.first.get_by_role("button", name=re.compile(r"^Remove ")).click()
        expect(included).to_have_count(1)
        expect(included.first).to_have_attribute("data-member-id", old_first)
        expect(page.locator('#available-members [data-member-id="' + old_second + '"]')).to_be_visible()
        page.locator("#manage-members-close").click()
        delete_group = page.get_by_role("button", name="Delete " + renamed)
        delete_group.focus()
        expect(delete_group).to_be_focused()
        page.keyboard.press("Enter")
        with page.expect_navigation(wait_until="domcontentloaded"):
            page.get_by_role("group", name="Confirm action").get_by_role("button", name="Confirm", exact=True).click()
        page.get_by_role("tab", name="Collections").click()
        expect(page.get_by_role("button", name="Manage members of " + renamed)).to_have_count(0)

        # Mobile usability guard: horizontal viewport overflow breaks controls.
        page.goto(base + "/admin/organization")
        expect(page.locator("h1")).to_be_visible()
        page.goto(base + "/admin/settings")
        expect(page.locator("h1")).to_be_visible()
        for path in ("/admin", "/admin/sources", "/admin/organization", "/admin/appearance", "/admin/settings", "/admin/updates"):
            page.goto(base + path)
            overflow = page.evaluate("""() => ({
                scroll: document.documentElement.scrollWidth,
                viewport: document.documentElement.clientWidth
            })""")
            assert overflow["scroll"] <= overflow["viewport"] + 2, (
                f"{name} {path} horizontal overflow: {overflow}")

        # Two tabs in the same browser context share one session. Signing
        # out in either tab must revoke access in the other, not merely
        # redirect the tab that clicked Sign out.
        sibling_tab = context.new_page()
        sibling_tab.goto(base + "/admin")
        expect(sibling_tab.locator("h1")).to_contain_text("Sources")

        # Logout must revoke the session and redirect back to sign-in.
        logout = page.locator("#admin-logout")
        if logout.count():
            if not logout.is_visible():
                page.get_by_label("More admin tools").click()
            logout.click()
            expect(page).to_have_url(base + "/admin/login")
        else:
            page.goto(base + "/admin")
            logout = page.get_by_role("button", name="Sign out")
            expect(logout).to_be_visible()
            logout.click()
            expect(page).to_have_url(base + "/admin/login")
        sibling_tab.goto(base + "/admin/settings")
        expect(sibling_tab).to_have_url(base + "/admin/login")
        sibling_tab.close()
        # Browser history and direct URL navigation must not restore a
        # revoked admin session after logout (closed authentication issues).
        page.goto(base + "/admin/sources")
        expect(page).to_have_url(base + "/admin/login")
        # Back/forward navigation must not authorize subsequent requests.
        page.go_back()
        page.goto(base + "/admin/settings")
        expect(page).to_have_url(base + "/admin/login")
        # #99: The Sources background poll must recover from a revoked/expired
        # session via the branded login, without requiring a browser restart.
        # Clear only the isolated in-memory fixture sessions: no production
        # credentials, archives or stored source profiles are touched.
        page.goto(base + "/admin/login")
        page.locator("#username").fill("admin")
        page.locator("#password").fill("browser-only-fixture-password")
        page.locator("#submit").click()
        expect(page).to_have_url(base + "/admin")
        page.goto(base + "/admin/sources")
        expect(page.locator("h1")).to_contain_text("Sources")
        admin_api.ADMIN_SESSIONS.clear()
        # The real 2-second Sources poll detects the 401 and redirects;
        # an HTTP Basic challenge would instead halt this navigation.
        expect(page).to_have_url(base + "/admin/login", timeout=12000)
        expect(page.locator("#username")).to_be_visible()
        page.go_back()
        # A cached admin document may briefly reappear via history, but
        # subsequent navigation must still enforce the revoked session.
        page.goto(base + "/admin/organization")
        expect(page).to_have_url(base + "/admin/login")
        assert not errors, f"{name} uncaught browser JavaScript errors: {errors}"
        print(f"PASS {name}: login, navigation, guide, filters, add/edit, selection, overflow, logout")
    except Exception:
        artifacts.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(artifacts / f"{name}-failure.png"), full_page=True)
        (artifacts / f"{name}-pageerrors.txt").write_text("\n".join(errors) or "(none)")
        raise
    finally:
        context.close()


def exercise_automatic_eligibility(browser, viewport):
    """The rolled-back source shows its policy without any extra grant control."""
    from test_admin_page_template import profile, render

    fixture = profile("devdocs", format="zim", source_url="https://publisher.example/devdocs.zim")
    fixture.update(installed_verified=True, discovery={"method": "archive", "periodic": True},
                   replacement={"state": "rolled_back", "sha256": "a" * 64},
                   update_check={"state": "update_available", "evidence": "Fresh fixture evidence"})
    page = browser.new_page(viewport=viewport)
    try:
        page.route("http://fixture.local/admin/sources", lambda route: route.fulfill(
            content_type="text/html", body=render([fixture])))
        page.route("http://fixture.local/api/sources", lambda route: route.fulfill(
            json={"revision": 0, "sources": [fixture]}))
        for policy, upcoming in (("automatic", "Next queue poll if eligible"),
                                 ("automatic", "Paused for new downloads"),
                                 ("scheduled", "Next window: 2026-11-27 23:00 (server local)")):
            fixture["automatic_update"] = {"policy": policy, "next": upcoming, "attempt": "completed"}
            mock_idle_update_notifications(page)
            page.goto("http://fixture.local/admin/sources")
            card = page.locator('.source-card[data-source-id="devdocs"]')
            card.locator(":scope > summary").click()
            details = card.locator("details.source-technical")
            details.locator("summary").click()
            expect(details.get_by_text(f"Update policy: {policy.capitalize()} · {upcoming}", exact=False)).to_be_visible()
            expect(details).to_contain_text("Fresh fixture evidence")
            expect(card.locator("[data-automatic-rearm]")).to_have_count(0)
            expect(card.get_by_text("Allow automatic update again")).to_have_count(0)
            expect(card).not_to_contain_text("Automatic update suppressed")
        fixture["automatic_update"] = {"policy": "scheduled", "next": "Maintenance window open",
                                       "check": "Source check failed; retry pending",
                                       "server_time": "2026-11-27 23:00:01 EST", "time_zone": "America/New_York"}
        expect(details).to_contain_text("Maintenance window open", timeout=8000)
        expect(details).to_contain_text("Source check failed; retry pending")
        expect(details).to_contain_text("Server local: 2026-11-27 23:00:01 EST (America/New_York)")
        expect(details).not_to_contain_text("Next window:")
    finally:
        page.close()



def exercise_kolibri_transfer_poll(browser, viewport):
    """An open card advances without reload, with exactly one visible transfer."""
    from test_admin_page_template import profile, render

    source = dict(profile("education", format="kolibri", kolibri_channel_id="a"*32),
                  publication={"enabled": False, "published": False}, acquisition=None)
    page = browser.new_page(viewport=viewport)
    virtual_poll = os.getenv("AXIOM_BROWSER_SHARD", "").startswith("poll-")
    if virtual_poll:
        page.clock.install()

    def advance_poll():
        # Advance actual browser timers only after synthetic state changes.
        # The pending-request delay below remains a real wall-clock wait.
        if virtual_poll:
            page.clock.run_for(3100)

    done = 0
    installed = False
    active = True
    publication = None
    catalog_unavailable = True
    native_unavailable = False

    def snapshot():
        job = {"state": "downloading" if active else "completed", "active": active,
               "resources": [{"index": n, "downloaded_bytes": n, "expected_bytes": 10} for n in (1, 2)] if active else [],
               "downloaded_bytes": done, "expected_bytes": 100,
               "speed_bytes_per_second": 5, "eta_seconds": (100-done)/5}
        status = {"configured": True, "active": active, "job": job,
                  "partial": active, "partial_update": active and installed,
                  "installed": {"version": 1, "media_bytes": 80, "nodes": ["b"*32, "c"*32],
                                "allow_full": False} if installed else None,
                  "published": installed}
        if publication:
            status.update(publication_progress=publication,
                          publication_phase=publication["phase"] if publication["state"] == "active" else None,
                          active=publication["state"] == "active", candidate=publication["state"] != "completed")
        return dict(source, acquisition=job, kolibri=status, installed_verified=installed,
                    artifact={"bytes": 80} if installed else None,
                    publication={"enabled": installed, "published": installed},
                    replacement=job if active and installed else None)

    try:
        page.route("http://fixture.local/admin/sources", lambda route: route.fulfill(
            content_type="text/html", body=render([snapshot()])))
        def catalog_poll(route):
            if catalog_unavailable:
                route.abort()
            else:
                route.fulfill(json={"sources": [snapshot()], "revision": 0, "acquisition_stale": False})
        def native_poll(route):
            if native_unavailable:
                route.fulfill(status=409, json={"error": "Status unavailable"})
            else:
                route.fulfill(json=snapshot()["kolibri"])
        page.route("http://fixture.local/api/sources", catalog_poll)
        page.route("http://fixture.local/api/kolibri?*", native_poll)
        mock_idle_update_notifications(page)
        page.goto("http://fixture.local/admin/sources")
        card = page.locator('[data-source-id="education"]')
        card.locator("summary.source-header").click()
        summary = card.locator('[data-field="transfer-summary"]')
        expect(summary).to_contain_text("0.0%")
        expect(card.locator('[data-field="status"]')).to_have_text("Downloading")
        done = 25
        advance_poll()
        expect(summary).to_contain_text("25.0% · 25 B / 100 B")
        expect(summary).to_contain_text("5 B/s")
        expect(card.locator('[data-field="summary-progress"]')).to_be_visible()
        expect(card.locator('[data-resource-progress] progress')).to_have_count(2)
        expect(card.locator('[data-field="transfer"]')).to_be_hidden()
        expect(card.locator('[data-field="metrics"]')).to_be_hidden()
        expect(card.locator('[data-kolibri-feedback]')).to_have_text("")
        native_unavailable = True
        advance_poll()
        expect(summary).to_contain_text("Status delayed; last available sample")
        expect(summary).to_contain_text("25.0%")
        expect(card.locator('[data-field="summary-progress"]')).to_be_visible()
        native_unavailable = False
        installed = True
        done = 50
        advance_poll()
        expect(summary).to_contain_text("Downloading update · 50.0%")
        expect(card.locator('[data-field="status"]')).to_have_text("80 B")
        expect(card.locator('[data-field="replacement-summary-progress"]')).to_be_visible()
        expect(card.locator('[data-field="summary-progress"]')).to_be_hidden()
        expect(card.locator('[data-field="replacement-progress"]')).to_be_hidden()
        expect(card.locator('[data-zim-replacement-status]')).to_be_hidden()
        # Fresh page during transfer, while the full catalog poll is unavailable.
        page.reload()
        expect(summary).to_contain_text("50.0%")
        card.locator("summary.source-header").click()
        catalog_unavailable = False
        done = 100
        active = False
        advance_poll()
        expect(summary).to_be_hidden()
        expect(card.locator('[data-field="replacement-summary-progress"]')).to_be_hidden()
        expect(card.locator('[data-kolibri-action="unpublish"]')).to_be_enabled()
        bar = card.locator("[data-kolibri-publication-progress]")
        metrics = card.locator("[data-kolibri-publication-metrics]")
        feedback = card.locator("[data-kolibri-feedback]")
        publication = dict(state="active", phase="Verifying staged package",
                           bytes_read=25, total_bytes=100, elapsed_seconds=5,
                           phase_elapsed_seconds=5, last_progress_age_seconds=0,
                           speed_bytes_per_second=5, eta_seconds=15, native_process_running=None)
        advance_poll()
        expect(bar).to_be_visible()
        expect(bar).to_have_attribute("value", "25")
        expect(metrics).to_contain_text("25.0% · 25 B / 100 B hashed")
        expect(summary).to_be_hidden()
        card.locator("summary.source-header").click()
        expect(summary).to_be_visible()
        expect(summary).to_contain_text("25.0%")
        expect(card.locator('[data-field="replacement-summary-progress"]')).to_be_visible()
        expect(bar).to_be_hidden()
        card.locator("summary.source-header").click()
        expect(bar).to_be_visible()
        expect(summary).to_be_hidden()
        expect(feedback).to_contain_text("Verifying staged package")
        expect(card.locator('[data-kolibri-action="publish-update"]')).to_be_disabled()
        publication = dict(publication, bytes_read=50, last_progress_age_seconds=31)
        advance_poll()
        expect(bar).to_have_attribute("value", "50")
        expect(metrics).to_contain_text("No recent byte progress; may be stalled")
        publication = dict(publication, phase="Importing selected lessons",
                           bytes_read=None, total_bytes=None, native_process_running=True)
        advance_poll()
        expect(bar).not_to_have_attribute("value", "50")
        expect(metrics).to_contain_text("Native process running · progress unavailable")
        publication = dict(publication, phase="Downloading selected native resources",
                           native_done=50, native_total=100, native_speed_bytes_per_second=10,
                           native_eta_seconds=5, last_progress_age_seconds=0)
        advance_poll()
        expect(metrics).to_contain_text("10 B/s")
        expect(metrics).to_contain_text("Publisher checksums verified per resource")
        publication = dict(publication, phase="Annotating imported lessons", native_done=100)
        advance_poll()
        expect(metrics).to_contain_text("waiting for importer to finish")
        expect(bar).not_to_have_attribute("value", "100")
        publication = dict(publication, phase="Checking installed native files",
                           native_done=None, native_total=None, files_checked=10, total_files=20)
        advance_poll()
        expect(metrics).to_contain_text("10 / 20 files checked")
        publication = dict(publication, state="failed", detail="Checksum mismatch")
        advance_poll()
        expect(bar).to_be_hidden()
        expect(feedback).to_contain_text("Publication failed · Checksum mismatch")
        publication = dict(publication, state="completed")
        advance_poll()
        expect(feedback).to_contain_text("Publication completed")
        expect(card.locator('[data-kolibri-action="unpublish"]')).to_be_enabled()
        # A delayed estimate must immediately show activity, and the final
        # response must separate selected size from actual network/staging.
        publication = None
        installed = False
        pending = []
        def selection_post(route):
            pending.append(route)
        page.route("http://fixture.local/api/kolibri", selection_post)
        select_button = card.locator('[data-kolibri-action="select"]')
        expect(select_button).to_be_enabled()
        select_button.click()
        expect(card.locator('[data-kolibri-loading]')).to_be_visible()
        expect(feedback).to_contain_text("Loading official channel metadata")
        assert len(pending) == 1
        pending.pop().fulfill(json={"channel":{"root_id":"a"*32,"name":"Education","version":1},
            "children":[{"node_id":"b"*32,"title":"Math","kind":"topic"}]})
        expect(card.locator('[data-kolibri-selector]')).to_be_visible()
        card.get_by_role("checkbox",name="Select Math").check()
        button = card.locator('[data-kolibri-plan]')
        button.click()
        expect(card.locator('[data-kolibri-estimate-loading]')).to_be_visible()
        expect(button).to_be_disabled()
        expect(card.locator('[data-kolibri-estimate]')).to_have_text("Calculating selection estimate…")
        assert len(pending) == 1
        pending.pop().fulfill(json={"installed_bytes":800,"total_bytes":1000,
            "net_change_bytes":200,"reusable_bytes":750,"network_estimate_bytes":250,
            "staging_bytes":10,"additional_storage_bytes":260,"direct_lifecycle":True,
            "resources":5,"licenses":["CC BY"],"missing_license_count":0,"metadata_sha256":"a"*64})
        estimate = card.locator('[data-kolibri-estimate]')
        expect(estimate).to_contain_text("Installed 800 B")
        expect(estimate).to_contain_text("Selected 1 kB")
        expect(estimate).to_contain_text("Estimated download 250 B")
        expect(estimate).to_contain_text("Temporary metadata staging 10 B")
        expect(card.locator('[data-kolibri-estimate-loading]')).to_be_hidden()
        expect(button).to_be_enabled()
        # A delayed download POST must acknowledge immediately, retain that
        # feedback across idle status polling, and allow retry after failure.
        download = card.locator('[data-kolibri-download]')
        loading = card.locator('[data-kolibri-download-loading]')
        page.on("dialog", lambda dialog: dialog.accept())
        download.click()
        card.get_by_role("button", name="Acknowledge and continue", exact=True).click()
        expect(loading).to_be_visible()
        expect(download).to_be_disabled()
        expect(download).to_have_text("Preparing download…")
        expect(feedback).to_have_text("Preparing download…")
        expect(button).to_be_disabled()
        expect(card.get_by_role("checkbox", name="Select Math")).to_be_disabled()
        assert len(pending) == 1
        assert pending[0].request.post_data_json["action"] == "download"
        page.wait_for_timeout(2200)
        expect(feedback).to_have_text("Preparing download…")
        expect(download).to_be_disabled()
        assert len(pending) == 1
        pending.pop().fulfill(status=409, json={"error": "Selection request failed"})
        expect(loading).to_be_hidden()
        expect(feedback).to_have_text("Selection request failed")
        expect(download).to_have_text("Download selected content")
        expect(download).to_be_enabled()
        expect(button).to_be_enabled()
        expect(card.get_by_role("checkbox", name="Select Math")).to_be_enabled()
        download.click()
        card.get_by_role("button", name="Acknowledge and continue", exact=True).click()
        expect(loading).to_be_visible()
        assert len(pending) == 1
        active = True
        done = 25
        pending.pop().fulfill(json={"queued": True})
        expect(card.locator('[data-kolibri-selector]')).to_be_hidden()
        expect(loading).to_be_hidden()
        expect(summary).to_contain_text("25.0%")
        # Editing installed content may remove lessons, so use neutral labels
        # both before and during submission and send the reviewed edit action.
        active = False
        installed = True
        advance_poll()
        edit = card.locator('[data-kolibri-action="topics"]')
        expect(edit).to_be_visible()
        expect(edit).to_be_enabled()
        edit.click()
        expect(card.locator('[data-kolibri-loading]')).to_be_visible()
        assert len(pending) == 1
        pending.pop().fulfill(json={"channel":{"root_id":"a"*32,"name":"Education","version":1},
            "children":[{"node_id":"b"*32,"title":"Math","kind":"topic"},
                        {"node_id":"c"*32,"title":"Science","kind":"topic"}]})
        expect(card.locator('[data-kolibri-selector]')).to_be_visible()
        card.get_by_role("checkbox",name="Select Math").uncheck()
        button.click()
        expect(button).to_be_disabled()
        assert len(pending) == 1
        pending.pop().fulfill(json={"installed_bytes":800,"total_bytes":400,
            "net_change_bytes":-400,"reusable_bytes":400,"network_estimate_bytes":0,
            "staging_bytes":10,"additional_storage_bytes":10,"direct_lifecycle":True,
            "resources":2,"licenses":["CC BY"],"missing_license_count":0,"metadata_sha256":"a"*64})
        expect(download).to_have_text("Apply selection")
        expect(download).to_be_visible()
        download.click()
        card.get_by_role("button", name="Acknowledge and continue", exact=True).click()
        expect(download).to_have_text("Applying selection…")
        expect(loading).to_be_visible()
        expect(download).to_be_disabled()
        assert len(pending) == 1
        assert pending[0].request.post_data_json["action"] == "edit-topics"
        assert pending[0].request.post_data_json["nodes"] == ["c"*32]
        pending.pop().fulfill(status=409, json={"error": "Selection request failed"})
        expect(download).to_have_text("Apply selection")
        expect(download).to_be_enabled()
        expect(loading).to_be_hidden()
    finally:
        page.close()

def exercise_history_poll(browser, viewport):
    """Use the real source-card DOM and poller with two independent timelines."""
    from test_admin_page_template import profile, render

    first = dict(profile("history-first", format="zim", source_url="https://publisher.org/first.zim"),
                 publication={"enabled": True, "published": True}, publication_filter="published",
                 acquisition=None, installed_verified=True, artifact={"bytes": 2097152},
                 installation={"version": "2026-10", "updated": "2026-10-21 12:34:56 UTC"})
    second = dict(profile("history-second", format="zim", source_url="https://publisher.org/second.zim"),
                  publication={}, acquisition=None)
    page = browser.new_page(viewport=viewport)
    changed = False
    fail_poll = False

    def poll(route):
        if fail_poll:
            route.abort()
            return
        update = ({"state": "unable_to_determine", "last_known_candidate_edition": "2026-11", "stale": True}
                  if changed else {"state": "update_available", "installed_edition": "2026-10",
                                   "candidate_edition": "2026-11", "candidate_bytes": 1048576})
        sources = [dict(first, update_check=update, acquisition={
            "state": "failed" if changed else "downloading",
            "active": not changed, "downloaded_bytes": 50, "expected_bytes": 100,
            "attempt_history": [
                {"state": "completed", "finished_at": 1700000000},
                *([{"state": "failed", "finished_at": 1700000100}] if changed else []),
            ],
            "last_successful_acquisition": 1700000000,
        }), dict(second, acquisition={
            "state": "completed" if changed else "downloading",
            "active": not changed, "downloaded_bytes": 25, "expected_bytes": 100,
            "speed_bytes_per_second": 5, "eta_seconds": 15,
            "attempt_history": [{"state": "completed" if changed else "paused",
                                 "finished_at": 1700000300}],
        })]
        route.fulfill(json={"sources": sources, "revision": 0, "acquisition_stale": False})

    try:
        page.route("http://fixture.local/admin/sources", lambda route: route.fulfill(
            content_type="text/html", body=render([first, second])))
        page.route("http://fixture.local/api/sources", poll)
        mock_idle_update_notifications(page)
        page.goto("http://fixture.local/admin/sources")
        card = page.locator('[data-source-id="history-first"]')
        other = page.locator('[data-source-id="history-second"]')
        card.locator("summary.source-header").click()
        technical = card.locator(".source-technical")
        summary = technical.locator("summary")
        summary.focus()
        page.keyboard.press("Enter")
        expect(technical.locator('[data-field="acquisition-history"]')).to_contain_text("Succeeded")
        expect(technical.locator('[data-field="last-acquisition"]')).not_to_have_text("—")
        expect(technical.locator('[data-field="installed-version"]')).to_have_text("2026-10")
        expect(technical.locator('[data-field="installed-updated"]')).to_have_text("2026-10-21 12:34:56 UTC")
        expect(other.locator('[data-field="installed-version"]')).to_have_text("Not installed")
        details = technical.locator('[data-field="update-details"]')
        expect(details).to_contain_text("Estimated transfer and staging: 1.05 MB")
        expect(details).to_contain_text("Installed and candidate archives together: 3.15 MB")
        progress = card.locator('[data-field="summary-progress"]')
        feedback = page.locator("#source-refresh-feedback")
        expect(progress).to_have_attribute("value", "50")
        expect(feedback).to_be_hidden()
        fail_poll = True
        expect(feedback).to_be_visible()
        expect(progress).to_be_visible()
        expect(progress).to_have_attribute("value", "50")
        expect(other.locator('[data-field="status"]')).to_have_text("Downloading")
        expect(other.locator('[data-field="transfer-summary"]')).to_contain_text("25.0% · 25 B / 100 B")
        expect(other.locator('[data-field="transfer-summary"]')).to_contain_text("5 B/s")
        expect(other.locator('[data-field="transfer-summary"]')).to_contain_text("remaining")
        expect(card).to_have_attribute("data-filter-publication", "published")
        fail_poll = False
        changed = True
        # The first retry is scheduled at 5 s. Allow time for the request
        # and rendering after that timer fires on the self-hosted runner.
        expect(feedback).to_be_hidden(timeout=10000)
        expect(technical.locator('[data-field="acquisition-history"]')).to_contain_text("Failed")
        expect(details).to_be_hidden()
        expect(technical.locator('[data-field="update-evidence"]')).to_contain_text("Last known candidate 2026-11")
        expect(technical.locator('[data-field="installed-version"]')).to_have_text("2026-10")
        expect(technical.locator('[data-field="installed-updated"]')).to_have_text("2026-10-21 12:34:56 UTC")
        expect(other.locator('[data-field="status"]')).to_have_text("Acquisition completed")
        expect(other.locator('[data-field="transfer-summary"]')).to_be_hidden()
        expect(card).to_have_attribute("open", "")
        expect(technical).to_have_attribute("open", "")
        expect(summary).to_be_focused()
        assert not other.evaluate("(card) => card.open")
    finally:
        page.close()



def exercise_source_actions(browser, viewport):
    """Use controlled responses to exercise the actual rendered source cards."""
    from test_admin_page_template import profile, render

    fillers = [dict(profile(f"fixture-{i:02}", title=f"Fixture {i:02}", format="other"),
                    publication_filter="unpublished", download_filter="not-downloaded")
               for i in range(60)]
    target = dict(profile("action-target", title="Fixture 30 PDF", source_url="https://publisher.org/fixture.pdf"),
                  publication={"entry_path": "/fixture.pdf"}, publication_filter="unpublished",
                  download_filter="not-downloaded")
    revision = 0
    downloads = 0

    def api(route):
        nonlocal revision, downloads
        if route.request.method == "GET":
            route.fulfill(json={"revision": revision, "sources": [*fillers, target]})
            return
        payload = route.request.post_data_json
        assert payload["revision"] == revision
        if route.request.url.endswith("/publication"):
            enabled = payload["enabled"]
            target["publication"].update(enabled=enabled, published=enabled)
            target["publication_filter"] = "published" if enabled else "unpublished"
            route.fulfill(json={"enabled": enabled, "revision": revision})
            return
        assert payload["action"] == "pdf-download"
        downloads += 1
        if downloads == 2:
            route.fulfill(status=409, json={"error": "Fixture download failed"})
            return
        revision += 1
        target.update(installed_verified=True, download_filter="downloaded",
                      artifact={"bytes": 1024 * revision})
        target["publication"]["ready_for_publication"] = True
        route.fulfill(json={"installed_verified": True, "revision": revision})

    page = browser.new_page(viewport=viewport)
    navigations = []
    errors = []
    page.on("framenavigated", lambda frame: navigations.append(frame.url))
    page.on("pageerror", lambda error: errors.append(str(error)))
    try:
        markup = render([*fillers, target])
        page.route("http://fixture.local/admin/sources", lambda route: route.fulfill(
            content_type="text/html", body=markup))
        page.route("http://fixture.local/api/*", api)
        mock_idle_update_notifications(page)
        page.goto("http://fixture.local/admin/sources")
        card = page.locator('[data-source-id="action-target"]')
        summary = card.locator(".source-header")
        download = card.locator("[data-pdf-download]")
        feedback = card.locator("[data-pdf-feedback]")
        publish = card.locator('[data-field="publication-toggle"]')
        search = page.locator("#source-filter-search")
        page.locator("#source-filter-toggle").click()
        page.locator("#source-filter-format").select_option("pdf")
        expect(card).to_be_visible()
        page.locator("#source-filter-format").select_option("")
        if viewport["width"] <= 640:
            page.locator("#mobile-search-toggle").click()
        search.fill("Fixture")
        page.get_by_label("More admin tools").click()
        page.locator("#source-select-mode").click()
        selected = page.locator('[data-group-select][value="action-target"]')
        selected.check()
        assert summary.evaluate("(node) => node.getBoundingClientRect().top + scrollY") > viewport["height"]
        summary.click()
        download.scroll_into_view_if_needed()
        top = card.evaluate("(node) => node.getBoundingClientRect().top")
        download.focus()
        page.keyboard.press("Enter")
        expect(feedback).to_have_text("PDF downloaded and verified.")
        expect(download).to_have_text("Re-download")
        expect(download).to_be_focused()
        after = card.evaluate("(node) => node.getBoundingClientRect().top")
        # Downloaded sources move to the front. The compact header can put
        # the new first source above its previous viewport position even
        # when scroll restoration reaches the top of the document.
        assert abs(after - top) <= 2 or (
            page.evaluate("scrollY") == 0 and 0 <= after < top
        )

        page.keyboard.press("Enter")
        expect(feedback).to_have_text("Fixture download failed")
        expect(download).to_be_focused()
        page.keyboard.press("Enter")
        expect(card.locator('[data-field="status"]')).to_have_text("2.05 kB")
        expect(card).to_have_attribute("open", "")
        expect(selected).to_be_checked()
        expect(search).to_have_value("Fixture")

        # Start below the fold in default order. Other downloaded cards keep
        # the target below the fold until publication moves it to the front.
        for source in fillers[:24]:
            source["download_filter"] = "downloaded"
        expect(page.locator(".source-card").nth(24)).to_have_attribute("data-source-id", "action-target")
        publish.scroll_into_view_if_needed()
        publish.focus()
        page.keyboard.press("Enter")
        expect(page.locator(".source-card").first).to_have_attribute("data-source-id", "action-target")
        expect(publish).to_have_text("Unpublish")
        expect(page.locator("#filtered-action-feedback")).to_have_text("Fixture 30 PDF — Publication enabled.")
        expect(page.locator("#filtered-action-feedback")).to_be_visible()
        expect(page.locator("#filtered-action-feedback")).to_be_hidden(timeout=8000)
        expect(publish).to_be_in_viewport()
        expect(publish).to_be_focused()
        expect(card).to_have_attribute("open", "")
        expect(selected).to_be_checked()

        page.locator("#source-filter-publication").select_option("published")
        publish.click()
        expect(card).to_be_hidden()
        expect(page.locator("#filtered-action-feedback")).to_have_text("Fixture 30 PDF — Source unpublished.")
        expect(page.locator("#filtered-action-feedback")).to_be_in_viewport()
        expect(page.locator("#filtered-action-feedback")).to_be_hidden(timeout=8000)
        page.locator("#source-filter-publication").select_option("")
        page.locator("#source-filter-publication").select_option("unpublished")
        publish.click()
        expect(card).to_be_hidden()
        expect(page.locator("#filtered-action-feedback")).to_have_text("Fixture 30 PDF — Publication enabled.")
        expect(page.locator("#filtered-action-feedback")).to_be_hidden(timeout=8000)
        page.locator("#source-filter-publication").select_option("")
        expect(card).to_have_attribute("open", "")
        expect(selected).to_be_checked()
        assert len(navigations) == 1, navigations
        assert not errors, errors
    finally:
        page.close()



def exercise_source_revision_reconciliation(browser, viewport):
    """Use actual source-page JS with controlled independent document mutations."""
    from copy import deepcopy
    from test_admin_page_template import profile, render

    rows = []
    for sid, kind in (("fixture-pdf", "pdf"), ("fixture-epub", "epub")):
        row = profile(sid, title=sid, format=kind, source_url=f"https://publisher.org/test.{kind}",
                      sha256="a" * 64, expected_size_bytes="100", update_policy="notify")
        row.update(installed_verified=True, artifact={"bytes": 100, "sha256": "a" * 64},
                   publication={"enabled": True, "published": True, "entry_path": "/reader/" + sid},
                   publication_filter="published", download_filter="downloaded",
                   discovery={"method":"head","periodic":True}, automatic_update={"policy":"notify"},
                   replacement={"state":"verified","sha256":"b" * 64,"review_token":"c" * 64})
        rows.append(row)
    revision = 0
    requests = []
    conflict_once = True
    page = browser.new_page(viewport=viewport)
    navigations = []
    errors = []
    page.on("framenavigated", lambda frame: navigations.append(frame.url))
    page.on("pageerror", lambda error: errors.append(str(error)))

    def snapshot():
        return dict(revision=revision, sources=deepcopy(rows), groups=[])

    def api(route):
        nonlocal revision, conflict_once
        if route.request.method == "GET":
            route.fulfill(json=snapshot())
            return
        p = route.request.post_data_json
        sid = p["source_id"]
        row = next((r for r in rows if r["source_id"] == sid), None)
        requests.append(deepcopy(p))
        if p["revision"] != revision:
            route.fulfill(status=409, json={"error":"catalog revision changed"})
            return
        if row is None:
            route.fulfill(status=409, json={"error":"source not found"})
            return
        if route.request.url.endswith("/api/sources"):
            if conflict_once:
                conflict_once = False
                # An unrelated change in the interval between GET and POST.
                revision += 1
                route.fulfill(status=409, json={"error":"catalog revision changed"})
                return
            row["configuration"].update(p["fields"])
            row["automatic_update"]["policy"] = row["configuration"]["update_policy"]
        else:
            action = p["action"]
            if action == "zim-replacement-delete-verified":
                assert row["replacement"]["state"] == "rolled_back"
                assert p["candidate_sha256"] == "b" * 64
                row["replacement"] = None
            else:
                assert p["expected_replacement"] == row["replacement"]["review_token"]
                if action == "zim-replacement-activate":
                    assert row["replacement"]["state"] in {"verified", "rolled_back"}
                    row["replacement"].update(state="activated", review_token="d" * 64)
                    row["artifact"] = {"bytes": 200, "sha256":"b" * 64}
                else:
                    assert action == "zim-replacement-rollback"
                    assert row["replacement"]["state"] == "activated"
                    row["replacement"].update(state="rolled_back", review_token="e" * 64)
                    row["artifact"] = {"bytes": 100, "sha256":"a" * 64}
                row["configuration"].update(sha256=row["artifact"]["sha256"],
                                            expected_size_bytes=str(row["artifact"]["bytes"]))
        revision += 1
        route.fulfill(json={"revision":revision,"accepted":True})

    try:
        markup = render(catalog=snapshot())
        page.route("http://fixture.local/admin/sources", lambda route: route.fulfill(
            content_type="text/html", body=markup))
        page.route("http://fixture.local/api/*", api)
        mock_idle_update_notifications(page)
        page.goto("http://fixture.local/admin/sources")
        page.on("dialog", lambda dialog: dialog.accept())
        first, second = [page.locator(f'[data-source-id="{row["source_id"]}"]') for row in rows]
        for card in (first, second):
            card.locator(".source-header").click()
            expect(card.locator('[data-zim-replacement="activate"]')).to_be_visible()
        # Trigger both clicks in the same browser task; do not wait for polling.
        page.evaluate("""() => document.querySelectorAll('[data-zim-replacement="activate"]').forEach(b => b.click())""")
        for card in (first, second):
            expect(card.locator('[data-zim-replacement="rollback"]')).to_be_visible()
            expect(card.locator('[data-field="status"]')).to_have_text("200 B")
        assert [r["revision"] for r in requests] == [0,1], requests
        page.evaluate("""() => document.querySelectorAll('[data-zim-replacement="rollback"]').forEach(b => b.click())""")
        for card in (first, second):
            card.get_by_text("More actions", exact=True).click()
            expect(card.locator("[data-delete-staged-update]")).to_be_visible()
            expect(card.locator('[data-field="status"]')).to_have_text("100 B")
            expect(card).to_have_attribute("open", "")
        assert [r["revision"] for r in requests] == [0,1,2,3], requests
        # Republish retained verified bytes after rollback, without re-download.
        for card in (first, second):
            expect(card.locator('[data-zim-replacement="activate"]')).to_be_visible()
        page.evaluate("""() => document.querySelectorAll('[data-zim-replacement="activate"]').forEach(b => b.click())""")
        for card in (first, second):
            expect(card.locator('[data-zim-replacement="rollback"]')).to_be_visible()
            expect(card.locator('[data-field="status"]')).to_have_text("200 B")
        page.evaluate("""() => document.querySelectorAll('[data-zim-replacement="rollback"]').forEach(b => b.click())""")
        for card in (first, second):
            expect(card.locator("[data-delete-staged-update]")).to_be_visible()
            expect(card.locator('[data-field="status"]')).to_have_text("100 B")
        assert [r["revision"] for r in requests] == list(range(8)), requests
        second.locator("[data-delete-staged-update]").click()
        second.get_by_role("group", name="Confirm action").get_by_role("button", name="Confirm", exact=True).click()
        expect(second.locator("[data-delete-staged-update]")).to_be_hidden()
        # Simulate an expired foreground read without delaying the suite.
        first.locator("[data-catalog-edit]").click()
        page.locator("#catalog-update-policy").select_option("disabled")
        before = len(requests)
        page.evaluate("""() => {
            const original = window.fetch;
            window.fetch = (url, opts) => {
                if (url === '/api/sources' && opts?.signal && !opts.headers?.['X-Axiom-Omit-Artwork']) {
                    window.fetch = original;
                    return Promise.reject(new DOMException('signal is aborted without reason', 'AbortError'));
                }
                return original(url, opts);
            };
        }""")
        page.locator('#source-form [type="submit"]').click()
        expect(page.locator("#source-form-feedback")).to_contain_text("No changes submitted")
        expect(page.locator("#catalog-update-policy")).to_have_value("disabled")
        assert len(requests) == before
        page.locator("#source-cancel").click()
        # Keep an open editor through an unrelated update.
        first.locator("[data-catalog-edit]").click()
        page.locator("#catalog-update-policy").select_option("disabled")
        rows[1]["configuration"]["update_policy"] = "disabled"
        rows[1]["automatic_update"]["policy"] = "disabled"
        revision += 1
        page.wait_for_function("(rev) => window.axiomSourceRevision() === rev", arg=revision)
        expect(page.locator("#catalog-update-policy")).to_have_value("disabled")
        page.locator('#source-form [type="submit"]').click()
        expect(page.locator("#source-dialog")).to_be_hidden()
        expect(first.locator('[data-field="discovery-status"]')).to_have_text("Update policy: Disabled")
        edits = [r for r in requests if r.get("operation") == "edit"]
        assert len(edits) == 2 and all(r["fields"] == {"update_policy":"disabled"} for r in edits), edits

        # A conflicting edit to the same field is not overwritten.
        first.locator("[data-catalog-edit]").click()
        page.locator("#catalog-update-policy").select_option("notify")
        rows[0]["configuration"]["update_policy"] = "automatic"
        rows[0]["automatic_update"]["policy"] = "automatic"
        revision += 1
        page.wait_for_function("(rev) => window.axiomSourceRevision() === rev", arg=revision)
        page.locator('#source-form [type="submit"]').click()
        expect(page.locator("#source-form-feedback")).to_contain_text("Source changed in: update_policy")
        expect(page.locator("#catalog-update-policy")).to_have_value("notify")
        assert rows[0]["configuration"]["update_policy"] == "automatic"
        page.locator("#source-cancel").click()
        first.locator("[data-catalog-edit]").click()
        page.locator("#catalog-update-policy").select_option("notify")
        rows.pop(0)
        revision += 1
        before = len(requests)
        page.locator('#source-form [type="submit"]').click()
        expect(page.locator("#source-form-feedback")).to_contain_text("Source was removed")
        expect(page.locator("#catalog-update-policy")).to_have_value("notify")
        assert len(requests) == before
        page.locator("#source-cancel").click()
        assert len(navigations) == 1, navigations
        assert not errors, errors
    finally:
        page.close()


def exercise_uncertain_source_save(browser, viewport):
    """A committed add with a lost response is never submitted twice."""
    from copy import deepcopy
    from test_admin_page_template import profile, render

    for scenario in ("committed", "absent", "unavailable"):
        rows = []
        revision = 0
        posts = []
        reads_after_post = []
        errors = []
        page = browser.new_page(viewport=viewport)
        page.on("pageerror", lambda error: errors.append(str(error)))

        def snapshot():
            return dict(revision=revision, sources=deepcopy(rows), groups=[])

        def admin(route):
            add_content_page = route.request.url.rstrip("/").endswith("/add-content")
            route.fulfill(content_type="text/html", body=render(
                admin_page="sources", add_content_page=add_content_page, catalog=snapshot()))

        def api(route):
            nonlocal revision
            if route.request.method == "GET":
                if not route.request.url.endswith("/api/sources"):
                    route.fulfill(json={})
                    return
                if posts:
                    reads_after_post.append(True)
                    if scenario == "unavailable":
                        route.fulfill(status=502, content_type="text/html", body="<html>Proxy failure</html>")
                        return
                route.fulfill(json=snapshot())
                return
            payload = route.request.post_data_json
            posts.append(payload)
            if scenario == "committed":
                fields = payload["fields"]
                row = profile(payload["source_id"], title=fields["title"], **{
                    k:v for k,v in fields.items() if k not in {"title", "description"}
                })
                row["profile"].update(title=fields["title"], description=fields.get("description", ""))
                rows.append(row)
                revision += 1
                route.abort("connectionreset")
            else:
                route.fulfill(status=504, content_type="text/html", body="<html>Private proxy body</html>")

        try:
            page.route("http://fixture.local/admin/*", admin)
            page.route("http://fixture.local/api/*", api)
            mock_idle_update_notifications(page)
            page.goto("http://fixture.local/admin/sources")
            page.locator("#source-add").click()
            page.locator("#catalog-title").fill("Lost response fixture")
            page.locator("#catalog-format").select_option("pdf")
            page.locator("#catalog-url").fill("https://publisher.org/guide.pdf")
            submit = page.locator('#source-form [type="submit"]')
            if scenario == "committed":
                with page.expect_navigation(wait_until="domcontentloaded"):
                    submit.click()
                expect(page.locator('[data-source-id="lost-response-fixture"]')).to_be_visible()
            else:
                submit.click()
                feedback = page.locator("#source-form-feedback")
                expect(feedback).to_contain_text("No new save was sent")
                expect(feedback).to_contain_text("HTTP 504")
                assert "Private proxy body" not in feedback.inner_text()
                expect(page.locator("#catalog-title")).to_have_value("Lost response fixture")
                # Clicking again checks authoritative state, never replays a POST.
                submit.click()
                expect(submit).to_be_enabled()
                expect(feedback).to_contain_text("No new save was sent")
                assert len(reads_after_post) >= 2
            assert len(posts) == 1, posts
            assert reads_after_post
            assert not errors, errors
        finally:
            page.close()


def exercise_source_order(browser, viewport):
    from test_admin_page_template import profile, render

    sources = [
        dict(profile(sid, title=title), publication_filter=status)
        for sid, title, status in [
            ("first", "Zulu", "published"),
            ("second", "Alpha", "published"),
            ("third", "Archive", "unpublished"),
        ]
    ]
    order = ["first", "second"]
    revision = 0

    def admin(route):
        catalog = dict(sources=sources, revision=revision, library_order=order)
        route.fulfill(content_type="text/html", body=render(catalog=catalog))

    def api(route):
        nonlocal order, revision
        if route.request.method == "GET":
            route.fulfill(json=dict(revision=revision, sources=sources, library_order=order))
            return
        payload = route.request.post_data_json
        assert payload["revision"] == revision
        order = payload["layout"]["source_order"]
        revision += 1
        route.fulfill(json=dict(revision=revision, layout=payload["layout"]))

    page = browser.new_page(viewport=viewport)
    try:
        page.route("http://fixture.local/admin/sources", admin)
        page.route("http://fixture.local/api/*", api)
        mock_idle_update_notifications(page)
        page.goto("http://fixture.local/admin/sources")
        cards = page.locator(".source-card")
        expect(cards.first).to_have_attribute("data-source-id", "first")
        expect(page.locator(".publication-divider .source-card")).to_have_attribute("data-source-id", "third")
        def open_reorder_tools():
            expect(page.locator(".source-order-controls").first).to_be_hidden()
            if viewport["width"] <= 640:
                page.get_by_label("More admin tools").click()
                toggle = page.locator("#mobile-reorder")
            else:
                toggle = page.locator("#source-reorder-toggle")
            toggle.click()
            expect(toggle).to_have_attribute("aria-pressed", "true")
            expect(toggle).to_have_text("Done reordering")

        open_reorder_tools()
        cards.first.locator("summary.source-header").click()
        button = page.get_by_role("button", name="Move Zulu down")
        button.focus()
        page.keyboard.press("Enter")
        expect(page.locator("#source-order-feedback")).to_have_text("Source order saved.")
        expect(cards.first).to_have_attribute("data-source-id", "second")
        expect(cards.nth(1)).to_have_attribute("open", "")
        # Unpublished sources are reorderable too, so Zulu is not at the
        # bottom yet. Retain focus on the enabled direction for repeat moves.
        expect(page.get_by_role("button", name="Move Zulu down")).to_be_enabled()
        expect(page.get_by_role("button", name="Move Zulu down")).to_be_focused()
        page.reload()
        expect(cards.first).to_have_attribute("data-source-id", "second")
        open_reorder_tools()
        if viewport["width"] <= 640:
            page.locator("#mobile-search-toggle").click()
        page.locator("#source-filter-search").fill("Zulu")
        expect(page.get_by_role("button", name="Move Zulu up")).to_be_disabled()
        page.locator("#source-filter-search").clear()
        expect(cards.first).to_have_attribute("data-source-id", "second")
        cards.first.locator("summary.source-header").drag_to(cards.nth(1).locator("summary.source-header"))
        expect(cards.first).to_have_attribute("data-source-id", "first")
        # Unpublished sources are now reorderable and retain their position across reload.
        unpublished = page.get_by_role("button", name="Move Archive up")
        unpublished.click()
        expect(cards.nth(1)).to_have_attribute("data-source-id", "third")
        page.reload()
        expect(cards.nth(1)).to_have_attribute("data-source-id", "third")
        open_reorder_tools()
        unpublished = page.get_by_role("button", name="Move Archive up")
        unpublished.focus()
        page.keyboard.press("Enter")
        expect(cards.first).to_have_attribute("data-source-id", "third")
        expect(unpublished).to_be_disabled()
        expect(page.get_by_role("button", name="Move Archive down")).to_be_focused()
    finally:
        page.close()


def exercise_compact_sources(browser, viewport):
    """Exercise the mobile toolbar and sheets with enough rows to scroll."""
    from test_admin_page_template import profile, render

    sources = [dict(profile(f"source-{i:02}", title=f"Source {i:02}"),
                    publication_filter="published" if i < 20 else "unpublished",
                    download_filter="not-downloaded") for i in range(40)]
    page = browser.new_page(viewport=viewport, has_touch=True, is_mobile=True)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    try:
        def admin(route):
            add_content_page = route.request.url.rstrip("/").endswith("/add-content")
            route.fulfill(content_type="text/html", body=render(
                sources, admin_page="sources", add_content_page=add_content_page))
        page.route("**/admin/*", admin)
        page.route("**/api/sources", lambda route: route.fulfill(json={"sources": sources, "revision": 0}))
        mock_idle_update_notifications(page)
        page.goto("http://fixture.local/admin/sources")
        toolbar = page.get_by_role("navigation", name="Administration tools")
        cards = page.locator(".source-card")
        menu = toolbar.get_by_label("More admin tools")
        expect(toolbar).to_be_visible()
        assert cards.first.bounding_box()["y"] < 650
        expect(page.get_by_role("navigation", name="Quick administration")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth === window.innerWidth")

        # Phone-sized touch layouts keep Add compact, but not the search
        # field or unrelated toolbar controls.
        cards.first.locator("summary.source-header").click()
        organization = cards.first.locator("[data-source-organization]")
        organization.locator(":scope > summary").click()
        for add in organization.locator("[data-membership-toggle]").all():
            expect(add).to_be_visible()
            bounds = add.bounding_box()
            assert 31 <= bounds["height"] <= 33 and bounds["width"] >= 44, bounds
        add = organization.locator("[data-membership-toggle]").first
        add.tap()
        search_field = organization.locator("[data-membership-search]:visible")
        expect(search_field).to_be_visible()
        assert search_field.bounding_box()["height"] >= 44
        add.tap()
        expect(search_field).to_have_count(0)
        cards.first.locator("summary.source-header").click()

        toolbar.get_by_text("Sources ▾").click()
        expect(toolbar.get_by_role("link", name="Organize & order")).to_be_visible()
        expect(toolbar.get_by_role("link", name="Settings")).to_be_visible()
        expect(toolbar.get_by_role("link", name="Back to library")).to_be_visible()
        toolbar.get_by_text("Sources ▾").click()
        page.locator("#admin-bottom-add").click()
        expect(page).to_have_url("http://fixture.local/admin/add-content")
        expect(page.locator("#source-dialog")).to_be_visible()
        assert not page.locator("#source-dialog").evaluate("(dialog) => dialog.matches(':modal')")
        page.locator("#source-cancel").click()
        expect(page).to_have_url("http://fixture.local/admin/sources")
        menu.click()
        page.get_by_role("button", name="Content source guide").click()
        expect(page.locator("#source-guide")).to_be_visible()
        assert not page.locator("#source-guide").evaluate("(dialog) => dialog.matches(':modal')")
        page.keyboard.press("Escape")
        expect(page.locator("#source-guide")).to_be_hidden()

        page.evaluate("window.scrollTo(0, 700)")
        assert toolbar.bounding_box()["y"] == 0
        start_y = page.evaluate("window.scrollY")
        page.get_by_role("button", name="Filter sources").click()
        sheet = page.get_by_role("dialog", name="Filters")
        sheet.get_by_label("Publication").select_option("published")
        expect(sheet.get_by_role("button", name="Show 20 sources")).to_be_visible()
        assert cards.filter(visible=True).count() == 40
        sheet.get_by_role("button", name="Close").click()
        expect(sheet).to_be_hidden()
        assert page.evaluate("window.scrollY") == start_y
        page.get_by_role("button", name="Filter sources").click()
        expect(sheet.get_by_label("Publication")).to_have_value("")
        sheet.get_by_label("Publication").select_option("published")
        sheet.get_by_role("button", name="Show 20 sources").click()
        expect(page.locator("#source-filter-count")).to_have_text("20 of 40 sources")

        toolbar.get_by_role("button", name="Search sources").click()
        search = page.get_by_role("searchbox")
        search.fill("Source 10")
        expect(page.locator("#source-filter-count")).to_have_text("1 of 40 sources")
        menu.click()
        page.get_by_role("button", name="Select", exact=True).click()
        bar = page.locator("#mobile-selection")
        expect(bar.get_by_text("Select all 1")).to_be_visible()
        bar.get_by_role("checkbox").check()
        expect(bar.get_by_text("1 of 40 sources selected")).to_be_visible()
        bar.get_by_role("button", name="Actions").click()
        actions = page.get_by_role("dialog", name="Actions")
        expect(actions.get_by_role("button", name="Publish", exact=True)).to_be_disabled()
        actions.get_by_text("Organize sources", exact=False).click()
        expect(actions.get_by_label("Grouping type")).to_be_visible()
        actions.get_by_role("button", name="Close").click()
        bar.get_by_role("button", name="Done").click()
        expect(bar).to_be_hidden()
        assert not errors, errors
    finally:
        page.close()



def exercise_toolbar_bounds(browser):
    """Test compact controls, long update labels and both dropdowns across viewports."""
    from test_admin_page_template import profile, render

    sources = [profile("fixture", title="Fixture")]
    state = {"rows": [], "revision": 0, "available_updates": 0,
             "header": admin_api._update_header_summary([])}

    def set_update(active):
        rows = ([{"source_id": "fixture", "state": "downloading", "operation": None,
                  "label": "Downloading update"},
                 {"source_id": "other", "state": "available", "operation": "download-update",
                  "label": "Update available"}] if active else [])
        header = admin_api._update_header_summary(rows)
        state.update(rows=rows, header=header, available_updates=header["ready"])

    page = browser.new_page(viewport={"width": 320, "height": 640}, has_touch=True, is_mobile=True)
    try:
        page.route("http://fixture.local/admin/sources", lambda route: route.fulfill(
            content_type="text/html", body=render(sources, session_csrf_token="fixture", header_updates=state)))
        page.route("http://fixture.local/api/**", lambda route: route.fulfill(
            json={"sources": sources, "revision": 0, "jobs": []}))
        page.route("http://fixture.local/api/update-status", lambda route: route.fulfill(json=state))
        mock_idle_update_notifications(page)
        toolbar = page.get_by_role("navigation", name="Administration tools")
        nav = toolbar.locator("#mobile-admin-navigation")
        more = toolbar.locator("#mobile-admin-menu")
        primary = toolbar.locator("#mobile-admin-navigation > summary, #mobile-search-toggle, "
                                  "#source-filter-toggle, #source-add, #mobile-admin-menu > summary")
        update = toolbar.locator("[data-header-updates]")
        # Exercise genuine orientation changes, including landscape phones on
        # both sides of the compact/desktop breakpoint.
        for width, height in ((320, 640), (375, 667), (390, 844),
                              (414, 896), (430, 932), (560, 780)):
            for w, h in ((width, height), (height, width)):
                page.set_viewport_size({"width": w, "height": h})
                set_update(True)
                page.goto("http://fixture.local/admin/sources")
                expect(update).to_be_visible()
                if w > 640:
                    expect(page.get_by_label("Administration sections")).to_be_visible()
                    expect(nav).to_be_hidden()
                    expect(page.locator("#source-filter-search")).to_be_visible()
                    expect(page.locator("#source-filter-toggle")).to_be_visible()
                    expect(page.locator("#source-add")).to_be_visible()
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                    set_update(False)
                    page.reload()
                    expect(update).to_be_hidden()
                    continue
                expect(primary).to_have_count(5)
                bounds = primary.evaluate_all("(nodes) => nodes.map(n => n.getBoundingClientRect().toJSON())")
                assert max(b["top"] for b in bounds) - min(b["top"] for b in bounds) <= 2, (w, h, bounds)
                assert all(b["left"] >= 0 and b["right"] <= w + 1 for b in bounds), (w, h, bounds)
                if w <= 1000:
                    assert all(b["width"] >= 43 and b["height"] >= 43 for b in bounds), (w, h, bounds)
                assert bounds[-1]["right"] >= max(b["right"] for b in bounds) - 1, (w, h, bounds)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                for menu, other in ((nav, more), (more, nav)):
                    menu.locator("summary").click()
                    expect(menu).to_have_attribute("open", "")
                    expect(other).not_to_have_attribute("open", "")
                    panel = menu.locator(":scope > div")
                    expect(panel).to_be_visible()
                    box = panel.bounding_box()
                    bar = toolbar.bounding_box()
                    assert box["x"] >= 0 and box["x"] + box["width"] <= w + 1, (w, h, box)
                    assert box["y"] >= bar["y"] + bar["height"] - 1, (w, h, box, bar)
                    assert box["y"] + box["height"] <= h + 1, (w, h, box)
                    first = panel.locator(".button:visible").first
                    assert first.evaluate("""node => {
                        const r = node.getBoundingClientRect();
                        const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
                        return !!hit && node.contains(hit);
                    }"""), (w, h, menu)
                page.keyboard.press("Escape")
                expect(more).not_to_have_attribute("open", "")
                expect(more.locator("summary")).to_be_focused()
                nav.locator("summary").click()
                page.mouse.click(2, h - 2)
                expect(nav).not_to_have_attribute("open", "")
                set_update(False)
                page.reload()
                expect(update).to_be_hidden()
                bounds = primary.evaluate_all("(nodes) => nodes.map(n => n.getBoundingClientRect().toJSON())")
                assert max(b["top"] for b in bounds) - min(b["top"] for b in bounds) <= 2, (w, h, bounds)
                toolbar.get_by_role("button", name="Search sources").click()
                expect(page.get_by_role("searchbox")).to_be_visible()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    finally:
        page.close()


def exercise_statewide_trails(browser, viewport):
    """Use the real overlay controls with deterministic TNM and acquisition responses."""
    from test_admin_page_template import profile, render

    mobile = viewport["width"] <= 640
    page = browser.new_page(viewport=viewport, is_mobile=mobile, has_touch=mobile)
    world = profile("openstreetmap-world", format="pmtiles")
    html = render([world], admin_page="maps", maps_page=True, session_csrf_token="fixture")
    sources, actions, checks, lookups = [], [], [], []
    ri, ma = "Rhode Island", "Massachusetts"
    products = [
        dict(id=f"{i:024x}"[::-1], role="trails", format=fmt, size=size * 1048576,
             title=f"NTD for {name} (published 2026-02-12) {fmt}", published="2026-02-12",
             url=f"https://prd-tnm.s3.amazonaws.com/StagedProducts/{i}.zip")
        for i, (name, fmt, size) in enumerate([
            (ri, "Shapefile", 19), (ri, "FileGDB", 21), (ri, "GeoPackage", 22),
            (ma, "Shapefile", 30), (ma, "FileGDB", 32)])
    ]
    token = "a" * 64

    def api(route):
        path = route.request.url.split("?")[0].split("/")[-1]
        body = route.request.post_data_json if route.request.method == "POST" else {}
        sid = body.get("source_id")
        source = next((item for item in sources if item["source_id"] == sid), None)
        if path == "map-overlay-status":
            return route.fulfill(json=dict(revision=len(sources), sources=sources))
        if path == "map-products":
            lookups.append(route.request.url)
            if "region=Washington" in route.request.url:
                if len(lookups) == 1:
                    return route.fulfill(status=504, content_type="text/html", body="Gateway timeout")
                return route.fulfill(json=dict(products=[dict(products[2], title="NTD for Washington", size=255695258)]))
            if "region=Arizona" in route.request.url:
                return route.fulfill(json=dict(products=[dict(products[2], title="NTD for Arizona", size=284950528)]))
            return route.fulfill(json=dict(products=products))
        if path == "sources" and body.get("operation") == "add":
            fields = body["fields"]
            sources.append(dict(source_id=sid, configuration=fields, profile=dict(title=fields["title"]),
                                installed_verified=False, publication=dict(published=False)))
            return route.fulfill(json=dict(revision=len(sources), source_id=sid))
        if path == "action":
            actions.append(body)
            if body["action"] == "zim-download":
                source["installed_verified"] = True
            elif body["action"] == "zim-replacement-update":
                source["replacement"] = dict(state="verified", review_token="review")
        if path == "publication":
            source["publication"]["published"] = True
        if path == "update-check":
            checks.append(sid)
            if len(checks) == 1:
                return route.fulfill(status=503, json={"error": "Publisher unavailable"})
            result = (dict(state="up_to_date") if source is sources[0] else
                      dict(state="update_available", candidate_token=token, candidate_bytes=1048576))
            source["update_check"] = result
            return route.fulfill(json=result)
        return route.fulfill(json=dict(sources=[world], revision=len(sources)))

    try:
        page.route("http://fixture.local/admin/maps", lambda route: route.fulfill(content_type="text/html", body=html))
        page.route("http://fixture.local/api/**", api)
        mock_idle_update_notifications(page)
        page.on("dialog", lambda dialog: dialog.accept())
        page.goto("http://fixture.local/admin/maps")
        card = page.locator("#source-openstreetmap-world")
        if card.get_attribute("open") is None:
            card.locator(":scope > summary").click()
        manager = card.locator("[data-map-overlays]")
        picker = manager.locator("[data-overlay-region]")
        rows = manager.locator("[data-overlay-results]")
        download = manager.locator('[data-overlay-bulk="download"]')
        update = manager.locator('[data-overlay-bulk="update"]')
        check = manager.locator('[data-overlay-bulk="check"]')
        picker.select_option("Washington")
        expect(rows).to_contain_text("USGS lookup timed out")
        expect(manager.locator("[data-overlay-selection-status]")).to_contain_text("1 unavailable")
        expect(download).to_be_disabled()
        rows.get_by_role("button", name="Retry Washington").click()
        expect(download).to_be_enabled()
        expect(rows.get_by_role("checkbox", name="Washington")).to_be_checked()
        # Deselecting removes the temporary checkbox, so assert removal below.
        rows.get_by_role("checkbox", name="Washington").click()
        expect(rows.locator("input")).to_have_count(0)
        picker.select_option(ri)
        expect(rows).to_contain_text("22.0 MiB")
        picker.select_option(ri)
        picker.select_option(ma)
        picker.select_option("Maine")
        expect(rows).to_contain_text("No statewide coverage")
        expect(rows.locator("input")).to_have_count(3)
        expect(manager.locator("[data-overlay-selection-status]")).to_contain_text("54.0 MiB")
        expect(download).to_have_text("Download (2)")
        download.click()
        expect(manager.locator("[data-overlay-feedback]")).to_contain_text("2 requests accepted")
        expect(picker).to_be_enabled()
        assert [item["configuration"]["source_url"] for item in sources] == [products[i]["url"] for i in (2, 4)]
        assert [item["action"] for item in actions] == ["zim-download", "zim-download"]
        clear = manager.locator("[data-overlay-select-none]")
        select_all = manager.locator("[data-overlay-select-all]")
        ri_box = rows.get_by_role("checkbox", name=ri, exact=True)
        ma_box = rows.get_by_role("checkbox", name=ma, exact=True)
        expect(ri_box).to_be_disabled()  # Maine is still pending a choice.
        clear.click()
        ri_box.check()
        expect(picker).to_be_disabled()
        expect(download).to_be_hidden()
        manager.locator('[data-overlay-bulk="publish"]').click()
        manager.get_by_role("button", name="Acknowledge and continue", exact=True).click()
        expect(rows).to_contain_text("Published")
        # The published package disappeared from discovery and a preferred format
        # became available for the other installed state. Both must be reused.
        expect(picker).to_be_enabled()
        expect(select_all).to_be_visible()
        expect(rows.locator("input")).to_have_count(2)
        expect(rows).not_to_contain_text("NTD for")
        expect(rows.get_by_role("checkbox", name=ma, exact=True)).to_be_visible()
        before = len(lookups)
        products.pop(2)
        products.append(dict(products[-1], format="GeoPackage", url="https://example.invalid/new.zip"))
        ri_box.check()
        expect(check).to_have_text("Check for updates (1)")
        check.click()
        expect(rows).to_contain_text("Check unavailable")
        expect(update).to_be_hidden()
        expect(picker).to_be_disabled()
        ma_box.check()
        expect(rows.locator("input")).to_have_count(2)
        assert len(lookups) == before
        expect(rows).to_contain_text("Update status unknown")
        expect(download).to_be_disabled()
        expect(update).to_be_hidden()
        expect(check).to_have_text("Check for updates (2)")
        check.click()
        expect(rows).to_contain_text("Up to date")
        expect(rows).to_contain_text("Update available")
        expect(update).to_have_text("Download updates (1)")
        assert checks == [sources[0]["source_id"]] + [item["source_id"] for item in sources]
        assert len(actions) == 2
        update.click()
        expect(rows).to_contain_text("Staged update: verified")
        expect(update).to_be_hidden()
        assert len(actions) == 3 and actions[-1]["action"] == "zim-replacement-update"
        assert actions[-1]["candidate_sha256"] == token and actions[-1]["source_id"] == sources[1]["source_id"]
        assert sources[0]["publication"]["published"] and not sources[1]["publication"]["published"]

        # Reopen with published Massachusetts and add both states from the mobile screenshots.
        expect(manager).not_to_have_attribute("aria-busy", "true")
        sources[1].pop("replacement")
        sources[1]["publication"]["published"] = True
        sources[1]["update_check"] = dict(state="up_to_date")
        page.reload()
        if card.get_attribute("open") is None:
            card.locator(":scope > summary").click()
        expect(ma_box).to_be_enabled()
        expect(manager.locator("select")).to_have_count(1)
        expect(picker.locator('option[value="Massachusetts"]')).to_be_disabled()
        expect(select_all).to_have_text("Select all installed")
        picker.select_option("Washington")
        picker.select_option("Arizona")
        expect(download).to_have_text("Download (2)")
        expect(manager.locator("[data-overlay-selection-status]")).to_contain_text(
            "2 states selected · 515.6 MiB to download")
        expect(rows).to_contain_text("New downloads")
        expect(rows).to_contain_text("Installed trails")
        expect(rows.locator("time").first).to_have_text("Feb 12, 2026")
        expect(ma_box).to_be_disabled()
        expect(ri_box).to_be_disabled()
        locked = rows.locator(".selection-locked")
        expect(locked.locator("[data-overlay-lock]")).to_be_visible()
        expect(locked.locator(".layer-option").first).to_have_css("background-color", "rgb(242, 243, 244)")
        expect(locked.locator("label").first).to_have_css("color", "rgb(97, 101, 106)")
        expect(locked.locator("input")).to_have_count(2)
        expect(select_all).to_be_hidden()
        expect(manager.locator("[data-overlay-bulk]:visible")).to_have_count(1)
        assert manager.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
        rows.get_by_role("checkbox", name="Washington").click()
        expect(rows.get_by_role("checkbox", name="Washington")).to_have_count(0)
        expect(ma_box).to_be_disabled()
        rows.get_by_role("checkbox", name="Arizona").click()
        expect(rows.get_by_role("checkbox", name="Arizona")).to_have_count(0)
        expect(ma_box).to_be_enabled()
        expect(locked).to_have_count(0)
        expect(rows.locator("[data-overlay-lock]")).to_be_hidden()
        ma_box.check()
        expect(picker).to_be_disabled()
        expect(download).to_be_hidden()
        expect(update).to_be_hidden()
        expect(check).to_have_text("Check for updates (1)")
        ma_box.uncheck()
        expect(picker).to_be_enabled()
        select_all.click()
        expect(rows.locator("input:checked")).to_have_count(2)
        expect(picker).to_be_disabled()
        clear.click()
        expect(picker).to_be_enabled()
        expect(rows.locator("input")).to_have_count(2)
        assert len(actions) == 3

        # A fully transferred archive does not mean extraction has finished.
        started = page.evaluate("Date.now()/1000 - 135")
        sources.append(dict(source_id="map-wa-trails", profile=dict(title="Washington"),
                            configuration=dict(map_overlay="trails", map_region="Washington"),
                            installed_verified=False, publication=dict(published=False),
                            acquisition=dict(active=True, state="verifying", conversion_stage="extracting",
                                             conversion_started_at=started, downloaded_bytes=255695258,
                                             expected_bytes=255695258)))
        page.reload()
        if card.get_attribute("open") is None:
            card.locator(":scope > summary").click()
        bar = rows.get_by_role("progressbar", name="Washington — Extracting trail data")
        expect(bar).to_be_visible()
        assert bar.get_attribute("value") is None
        expect(rows).to_contain_text("min elapsed")
        expect(rows).not_to_contain_text("Transferred")
        card.locator(":scope > summary").click()
        expect(card.locator('[data-nested="Trails"]')).to_be_visible()
        expect(card.locator('[data-nested="Trails"]')).to_contain_text("Washington")
        card.locator(":scope > summary").click()
        expect(bar).to_be_visible()
        picker.select_option("Arizona")
        expect(locked).to_have_count(2)
        expect(bar).to_be_visible()
        clear.click()
        expect(locked).to_have_count(0)
        expect(bar).to_be_visible()
        assert len(actions) == 3
    finally:
        page.close()


def exercise_admin_navigation(browser, viewport, artifacts):
    from test_admin_page_template import profile, render

    examples = [
        profile("reference", title="Reference archive", format="zim"),
        profile("first-aid", title="First aid handbook", format="pdf"),
        profile("regional-map", title="Regional map", format="pmtiles"),
    ]
    examples[0].update(installed_verified=True, publication={"published": True}, artifact={"bytes": 1024 * 1024})
    examples[1].update(installed_verified=True, publication={"published": True}, artifact={"bytes": 2048})
    examples[2]["update_check"] = {"state": "update_available"}
    fixture_catalog = {"sources": examples, "revision": 0, "available_updates": 1}

    mobile = viewport["width"] <= 640
    page = browser.new_page(viewport=viewport, has_touch=mobile, is_mobile=mobile)
    try:
        def admin(route):
            section = route.request.url.rstrip("/").rsplit("/", 1)[-1]
            add_content_page = section == "add-content"
            route.fulfill(content_type="text/html", body=render(
                admin_page="sources" if add_content_page else section, maps_page=section == "maps",
                add_content_page=add_content_page, catalog=fixture_catalog,
                session_csrf_token="fixture", password_change_enabled=True))
        page.route("http://fixture.local/admin/*", admin)
        page.route("http://fixture.local/api/sources", lambda route: route.fulfill(json=fixture_catalog))
        page.route("http://fixture.local/api/**", lambda route: route.fulfill(json={}))
        page.route("http://fixture.local/api/map-overlay-status", lambda route: route.fulfill(json=dict(sources=[], revision=0)))
        mock_idle_update_notifications(page)
        page.goto("http://fixture.local/admin/sources")
        toolbar = page.get_by_role("navigation", name="Administration tools")
        sidebar = page.get_by_label("Administration sections")
        quick = page.get_by_role("navigation", name="Quick administration")
        steps = [
            ("Sources", "sources", "Maps", "maps"),
            ("Maps", "maps", "Organize & order", "organization"),
            ("Organize & order", "organization", "Updates", "updates"),
            ("Updates", "updates", "Settings", "settings"),
            ("Settings", "settings", "Sources", "sources"),
        ]
        for current, slug, next_page, next_slug in steps:
            expect(toolbar).to_be_visible()
            expect(page.locator(".site-header")).to_be_hidden()
            expect(page.locator(".admin-nav")).to_be_hidden()
            if current in ("Sources", "Maps", "Organize & order", "Updates"):
                artifacts.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(artifacts / f"admin-layout-{'narrow' if viewport['width'] == 320 else 'mobile' if mobile else 'desktop'}-{slug}.png"),
                                full_page=True)
            if current == "Sources":
                add_link = quick.get_by_role("link", name="Add", exact=True) if mobile else sidebar.get_by_role("link", name="Add content")
                add_link.click()
                expect(page).to_have_url("http://fixture.local/admin/add-content")
                expect(page.locator("h1.add-content-heading")).to_have_text("Add content")
                expect(page.locator("#source-dialog")).to_be_visible()
                assert not page.locator("#source-dialog").evaluate("(dialog) => dialog.matches(':modal')")
                expect(page.locator("#source-icon-preview")).to_be_hidden()
                page.locator("#source-cancel").click()
                expect(page).to_have_url("http://fixture.local/admin/sources")
            if current == "Maps":
                expect(page.locator("h1.sources-heading")).to_have_text("Maps")
                expect(page.locator(".maps-overview")).to_be_visible()
                expect(page.locator("#source-regional-map")).to_be_visible()
                expect(page.locator(".map-overlay-manager")).to_have_attribute("open", "")
                expect(page.locator("[data-overlay-region] option")).to_have_count(1 + 56)
                expect(page.get_by_text("Elevation downloads are not available.")).to_be_visible()
            if current == "Organize & order":
                expect(page.locator("#manage-kind")).to_be_attached()
                expect(page.locator("#library-layout")).to_be_visible()
                expect(page.locator("#manage-members")).to_be_attached()
                expect(page.locator(".organization-section-title")).to_have_text("Homepage layout")
            if current == "Settings":
                expect(page.locator(".settings-jump")).to_have_count(0)
                expect(page.locator(".mobile-settings-subnav")).to_have_count(0)
                if not mobile:
                    settings_sections = sidebar.get_by_role("navigation", name="Settings sections")
                    expect(settings_sections).to_be_visible()
                    for label, href in (
                        ("Overview", "#library-overview-title"),
                        ("Update schedule", "#update-schedule-title"),
                        ("Storage", "#storage-settings"),
                        ("Administrator access", "#admin-password"),
                    ):
                        expect(settings_sections.get_by_role("link", name=label, exact=True)).to_have_attribute("href", href)
                expect(page.locator("#password-form")).to_be_visible()
            if mobile:
                expect(sidebar).to_be_hidden()
                expect(quick).to_be_visible()
                toolbar.get_by_text(current + " ▾").click()
                expect(toolbar.get_by_role("link", name=current)).to_have_attribute("aria-current", "page")
                expect(toolbar.get_by_role("link", name="Back to library")).to_have_attribute("href", "/")
                toolbar.get_by_role("link", name=next_page).click()
            else:
                expect(sidebar).to_be_visible()
                expect(quick).to_be_hidden()
                expect(sidebar.get_by_role("link", name=current, exact=True)).to_have_attribute("aria-current", "page")
                sidebar.get_by_role("link", name=next_page, exact=True).click()
            expect(page).to_have_url("http://fixture.local/admin/" + next_slug)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2")
            assert toolbar.bounding_box()["y"] == 0
    finally:
        page.close()


def mock_idle_update_notifications(page):
    """Serve the real shared script in mocked UI journeys, with an empty queue."""
    script = (Path(__file__).parents[1] / "templates/update-notifications.js").read_text()
    page.route("http://fixture.local/api/update-notifications.js", lambda route: route.fulfill(
        content_type="text/javascript", body=script))
    page.route("http://fixture.local/api/admin/update-notifications", lambda route: route.fulfill(
        json={"notification": None}))


def exercise_update_notifications(browser, viewport):
    import time
    script = (Path(__file__).parents[1] / "templates/update-notifications.js").read_text()
    page = browser.new_page(viewport=viewport)
    pending = []
    claimed = []
    acknowledged = []
    def api(route):
        payload = route.request.post_data_json
        if payload["action"] == "claim":
            item = next((item for item in pending if item not in claimed), None)
            if item:
                claimed.append(item)
            route.fulfill(json={"notification": item})
        else:
            acknowledged.append(payload["event_id"])
            route.fulfill(json={"acknowledged": True})
    try:
        page.route("http://fixture.local/", lambda route: route.fulfill(
            content_type="text/html", body='<button id="target">Still interactive</button><script src="/api/update-notifications.js"></script>'))
        page.route("http://fixture.local/api/update-notifications.js", lambda route: route.fulfill(
            content_type="text/javascript", body=script))
        page.route("http://fixture.local/api/update-notifications", api)
        page.goto("http://fixture.local/")
        toast = page.locator("#axiom-update-toast")
        expect(toast).to_be_hidden()
        pending.extend([dict(event_id="first", claim="lease-1", name="First source", edition="2026-11"),
                        dict(event_id="second", claim="lease-2", name="Second source", edition=None)])
        expect(toast).to_contain_text("First source updated to 2026-11.", timeout=12000)
        t = time.monotonic()
        page.locator("#target").click()
        page.wait_for_timeout(4000)
        expect(toast).to_contain_text("First source updated")
        assert not acknowledged
        expect(toast).to_contain_text("Second source updated.", timeout=12000)
        assert time.monotonic() - t >= 4.5
        assert acknowledged == ["first"]
        page.get_by_role("button", name="Dismiss update notification").click()
        expect(toast).to_be_hidden()
        deadline = time.monotonic() + 5
        while len(acknowledged) < 2 and time.monotonic() < deadline:
            page.wait_for_timeout(50)
        assert acknowledged == ["first", "second"]
        page.reload()
        expect(toast).to_be_hidden()
        assert len(claimed) == 2
    finally:
        page.close()


def exercise_source_activity(browser, viewport):
    from test_admin_page_template import render

    page = browser.new_page(viewport=viewport)
    events = [
        dict(sequence=2, timestamp="2026-11-27T05:00:00+00:00", name="Removed fixture",
             source_id="removed", action="removed", trigger="manual", outcome="completed"),
        dict(sequence=1, timestamp="2026-11-26T05:00:00+00:00", name="Other fixture",
             source_id="other", action="updated", trigger="scheduled", outcome="completed",
             old_edition="1", new_edition="2"),
    ]

    def api(route):
        from urllib.parse import urlsplit, parse_qs
        filters = parse_qs(urlsplit(route.request.url).query)
        rows = [row for row in events if
                ("source" not in filters or row["source_id"] == filters["source"][0]) and
                ("action" not in filters or row["action"] == filters["action"][0]) and
                ("before" not in filters or row["sequence"] < int(filters["before"][0]))]
        route.fulfill(json={"events": rows[:1], "next": rows[0]["sequence"] if len(rows) > 1 else None,
                            "sources": [{"source_id": row["source_id"], "name": row["name"]} for row in events],
                            "actions": ["removed", "updated"]})

    try:
        page.route("http://fixture.local/admin/activity", lambda route: route.fulfill(
            content_type="text/html", body=render(admin_page="activity", session_csrf_token="fixture")))
        page.route("http://fixture.local/api/source-activity*", api)
        mock_idle_update_notifications(page)
        page.goto("http://fixture.local/admin/activity")
        expect(page.get_by_text("Removed fixture — Source removed")).to_be_visible()
        page.get_by_role("button", name="Older").click()
        expect(page.get_by_text("Other fixture — Update activated")).to_be_visible()
        expect(page.get_by_text("1 → 2", exact=False)).to_be_visible()
        page.get_by_label("Source", exact=True).select_option("removed")
        expect(page.get_by_text("Removed fixture — Source removed")).to_be_visible()
        page.get_by_label("Action", exact=True).select_option("updated")
        expect(page.get_by_text("No source activity recorded.")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 2")
    finally:
        page.close()



def exercise_dataset_policy(browser, viewport):
    from test_admin_page_template import profile, render
    row = profile("dataset", title="Fruit", format="csv", source_url="https://publisher.org/data.csv",
                  update_policy="notify", update_method="head")
    row.update(installed_verified=True, automatic_update={"policy":"notify", "snapshot_methods":["head"]},
               discovery={"method":"head", "periodic":True}, update_check={"state":"representation_changed",
               "candidate_token":"a" * 64, "candidate_bytes":128, "candidate_snapshot":"head"})
    catalog = dict(sources=[row], revision=1, groups=[], acquisition_stale=False)
    jobs = []
    page = browser.new_page(viewport=viewport)

    def admin(route):
        section = route.request.url.split("#")[0].rsplit("/", 1)[-1]
        route.fulfill(content_type="text/html", body=render(admin_page=section, catalog=catalog))

    try:
        page.route("http://fixture.local/admin/*", admin)
        page.route("http://fixture.local/api/**", lambda r: r.fulfill(json=catalog if
                   r.request.url.endswith("/sources") else {"jobs":jobs, "paused":False}))
        mock_idle_update_notifications(page)
        page.goto("http://fixture.local/admin/updates")
        expect(page.locator("#update-review")).to_contain_text("does not prove a newer edition")
        expect(page.locator('[data-update-item-action="dataset"]')).to_be_visible()
        page.locator('#update-review-list summary', has_text="Details").first.click()
        page.get_by_role("link", name="Edit update policy").click()
        policy = page.locator("#catalog-update-policy")
        expect(policy).to_be_visible()
        for value in ("disabled", "notify", "automatic", "scheduled"):
            policy.select_option(value)
            expect(policy).to_have_value(value)
        expect(page.locator("#catalog-update-window-start")).to_have_js_property("required", True)
        page.locator("#catalog-update-method").select_option("content")
        expect(policy.locator('option[value="scheduled"]')).to_be_disabled()
        expect(page.locator("#dataset-policy-help")).to_contain_text("strong installed ETag")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 2")

        row.update(replacement={"state":"verified", "sha256":"b"*64}, pending_publication="queued",
                   mutation_blocked=True)
        jobs.append({"id":"a"*32, "source_id":"dataset", "title":"Fruit", "operation":"publish-update",
                     "state":"queued", "detail":"Waiting for another publication"})
        page.goto("http://fixture.local/admin/updates")
        active = page.locator('[data-update-state="active"]')
        expect(active).to_contain_text("Publication queued")
        expect(active).to_contain_text("Waiting for another publication")
        expect(active.get_by_role("button", name="Cancel Fruit")).to_be_visible()
        expect(active.locator("progress")).to_have_count(0)
        expect(active.get_by_role("link", name="Manage")).to_have_count(0)
        page.goto("http://fixture.local/admin/sources")
        card = page.locator("#source-dataset")
        card.locator(":scope > summary").click()
        expect(card.locator("[data-batch-status]")).to_have_text("Publication queued")
        expect(card.locator('[data-zim-replacement="activate"]')).to_be_hidden()
        expect(card.locator("[data-zim-replacement-status]")).to_have_text("Publication queued")
        expect(card.get_by_role("button", name="Cancel queued publication")).to_be_visible()
        row["pending_publication"] = "running"
        jobs[0]["state"] = "running"
        expect(card.locator("[data-batch-status]")).to_have_text("Publishing update", timeout=12000)
        expect(card.get_by_role("button", name="Cancel queued publication")).to_be_hidden()
        expect(card.locator('[data-zim-replacement="activate"]')).to_be_hidden()
        row.update(pending_publication=None, mutation_blocked=False)
        jobs[0]["state"] = "cancelled"
        expect(card.locator('[data-zim-replacement="activate"]')).to_be_visible(timeout=12000)
    finally:
        page.close()


def exercise_batch_update_journey(browser, viewport):
    from test_admin_page_template import profile, render

    page = browser.new_page(viewport=viewport)
    # The complete route-mocked journey has no wall-clock timing contract.
    # Advance Playwright's virtual browser clock through the real scheduler
    # after synthetic server state changes, rather than spending minutes
    # waiting for unchanged production polling intervals. Keep all assertions
    # and allow normal Playwright waits for async network/rendering work.
    virtual_poll = os.getenv("AXIOM_BROWSER_SHARD", "").startswith("poll-")
    if virtual_poll:
        page.clock.install()

    def advance_poll():
        if virtual_poll:
            page.clock.run_for(5100)

    digest = "a" * 64
    sources = [profile("first", "OSM World", format="zim"),
               profile("second", "Second archive", format="zim")]
    state = "idle"
    jobs = []
    calls = []
    checks = []
    pause_calls = []
    restart_calls = []
    paused = False
    for source in sources:
        source.update(installed_verified=True, installed_edition="2026-10",
                      artifact={"bytes": 1024}, replacement=None,
                      update_check={"state": "up_to_date", "checked_at": 1795000000},
                      discovery={"method": "kiwix", "periodic": True},
                      automatic_update={"policy": "scheduled", "next": "Next window: tomorrow"})

    def candidate():
        return {"state": "update_available", "candidate_sha256": digest,
                "candidate_edition": "2026-11", "candidate_bytes": 2048,
                "checked_at": 1795000000}

    def api(route):
        nonlocal state, paused
        path = route.request.url.rsplit("/", 1)[-1]
        if path == "update-sweep":
            if route.request.method == "POST":
                assert route.request.post_data_json == {"confirm": True}
                checks.append("all")
                state = "completed"
                for source in sources:
                    source["update_check"] = candidate()
                route.fulfill(status=202, json={"state": "running"})
            else:
                route.fulfill(json={"state": state, "checks": (
                    [{"source_id": "inconclusive-fixture", "state": "unable_to_determine",
                      "evidence": "No strong ETag was saved for the installed file and this URL."}]
                    if state == "completed" else []
                )})
        elif path == "sources":
            count = sum(row["update_check"].get("state") == "update_available"
                        and not row["replacement"] for row in sources)
            staged = sum(bool(row["replacement"] and row["replacement"]["state"] == "verified")
                         for row in sources)
            route.fulfill(json={"revision": 1, "sources": sources, "available_updates": count + staged,
                                "update_stages": {"download": count, "publish": staged}})
        elif path == "update-status":
            rows = []
            for source in sources:
                update, replacement = source["update_check"], source["replacement"] or {}
                operation = ("publish-update" if replacement.get("state") == "verified" else
                             "download-update" if not replacement and update.get("state") == "update_available" else None)
                if operation or replacement.get("state") in ("downloading", "verifying", "publishing", "failed"):
                    rows.append({"source_id": source["source_id"], "title": source["profile"]["title"],
                                 "operation": operation, "digest": digest, "state": replacement.get("state", "available"),
                                 "installed_edition": "2026-10", "candidate_edition": "2026-11",
                                 "transfer": replacement, "error": replacement.get("error")})
            for row in rows:
                row["label"] = admin_api._update_status_label(row["state"])
            header = admin_api._update_header_summary(rows)
            route.fulfill(json={"revision": 1, "available_updates": header["ready"], "rows": rows, "header": header})
        elif path == "storage-status":
            route.fulfill(json={"ready": True, "free_bytes": 1048576})
        elif path == "update-batch":
            data = route.request.post_data_json
            calls.append(data)
            operation = data["operation"]
            jobs.insert(0, {"source_id": "first", "title": "OSM World", "operation": operation, "state": "completed",
                            "finished_at": 1797350400 if operation == "publish-update" else 1797264000,
                            "old_edition": "2026-10", "new_edition": "2026-11"})
            sources[0]["replacement"] = {"state": "verified" if operation == "download-update" else "activated",
                                         "sha256": digest, "expected_bytes": 2048}
            sources[0]["configuration"]["edition"] = ""
            sources[0]["installed_edition"] = ""
            sources[0]["update_check"].pop("candidate_edition", None)
            sources[0]["installed_event"] = dict(action="updated", timestamp="2026-12-11T12:00:00Z")
            sources[0]["replacement"]["staged_at"] = "2026-12-14T12:00:00Z"
            sources[1]["update_check"] = {"state": "up_to_date"}
            if operation == "publish-update":
                sources[0]["update_check"] = {"state": "up_to_date"}
                sources[0]["installed_edition"] = "2026-11"
            route.fulfill(status=202, json={"queued": {"first": "fixture-job"}, "rejected": {}})
        elif path == "action":
            data = route.request.post_data_json
            restart_calls.append(data)
            sources[1]["replacement"] = {"state": "downloading", "downloaded_bytes": 512,
                                         "expected_bytes": 2048}
            route.fulfill(status=202, json={"accepted": True})
        elif path == "update-check":
            data = route.request.post_data_json
            checks.append(data)
            sources[1]["update_check"] = candidate()
            route.fulfill(json=sources[1]["update_check"])
        elif path == "acquisition-batch":
            route.fulfill(json={"jobs": jobs})
        elif path == "update-history":
            route.fulfill(json={"events": [
                {"name": "Historic archive", "source_id": "historic", "action": "rolled_back",
                 "outcome": "completed", "timestamp": "2026-12-16T12:00:00Z",
                 "old_edition": "2026-12", "new_edition": "2026-11"},
                {"name": "Legacy archive", "source_id": "legacy", "action": "staged",
                 "outcome": "completed"},
            ]})
        elif path == "update-schedule":
            route.fulfill(json={"next_run": "2026-11-28T03:00:00-05:00", "time_zone": "America/New_York"})
        elif path == "automatic-update-pause":
            if route.request.method == "POST":
                paused = route.request.post_data_json["paused"]
                pause_calls.append(paused)
            route.fulfill(json={"paused": paused})
        else:
            route.fulfill(json={})

    def admin(route):
        section = route.request.url.rsplit("/", 1)[-1]
        route.fulfill(content_type="text/html", body=render(
            admin_page=section, catalog={"sources": sources, "revision": 1}, session_csrf_token="fixture"))

    try:
        page.route("http://fixture.local/admin/*", admin)
        page.route("http://fixture.local/api/**", api)
        dialogs = []

        def record_dialog(dialog):
            dialogs.append(dialog.message)
            dialog.accept()

        page.on("dialog", record_dialog)
        mock_idle_update_notifications(page)
        page.goto("http://fixture.local/admin/sources")
        toolbar = page.get_by_role("navigation", name="Administration tools")
        expect(page.locator("#review-updates-link")).to_have_count(0)
        expect(toolbar.locator("[data-header-updates]")).to_be_hidden()
        if viewport["width"] > 640:
            page.locator(".admin-sidebar").get_by_role("link", name="Updates").click()
        else:
            toolbar.get_by_text("Sources ▾").click()
            toolbar.get_by_role("link", name="Updates").click()
        expect(page).to_have_url("http://fixture.local/admin/updates")
        review = page.locator("#update-review")
        check_all = page.locator("#check-all-updates")
        download = page.locator("#download-updates")
        publish = page.locator("#publish-updates")
        filters = page.locator("#update-filter-state")
        expect(review).to_be_visible()
        expect(page.locator("#source-cards")).to_have_count(0)
        expect(review.get_by_text("Everything is up to date")).to_be_visible()
        expect(review).to_contain_text("Available storage: 1 MiB")
        expect(download).to_have_count(0)
        expect(publish).to_have_count(0)
        expect(filters).to_have_count(0)
        assert not calls and not checks and not pause_calls
        tools = page.locator("#update-review-tools")
        expect(tools.locator(":scope > summary")).to_have_text("Update settings")
        assert not tools.evaluate("(node) => node.open")
        tools.locator(":scope > summary").click()
        expect(page.locator("#updates-schedule")).to_be_visible()
        expect(page.locator("#updates-schedule")).to_contain_text("2026-11-28")
        expect(review.get_by_role("link", name="Update schedule settings")).to_have_attribute("href", "/admin/settings#update-schedule-title")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 2")
        expect(review.locator('[data-update-state="current"]')).to_have_count(0)
        sources[0]["replacement"] = {"state": "downloading", "downloaded_bytes": 512,
                                     "expected_bytes": 2048, "speed_bytes_per_second": 128, "eta_seconds": 12}
        advance_poll()
        progress = review.get_by_role("progressbar", name="Download progress for OSM World")
        expect(progress).to_have_js_property("value", 25)
        expect(review.get_by_text("Downloading update · 25.0%", exact=False)).to_contain_text("128 B/s")
        sources[0]["replacement"] = {"state": "verifying", "downloaded_bytes": 2048,
                                     "expected_bytes": 2048, "checksum_bytes": 1024,
                                     "checksum_pass": 1, "checksum_passes": 1}
        advance_poll()
        expect(review.get_by_role("progressbar", name="Verification progress for OSM World")).to_have_js_property("value", 50)
        sources[0]["replacement"] = None
        advance_poll()
        expect(progress).to_have_count(0)
        expect(review.get_by_text("Verifying update", exact=False)).to_have_count(0)
        check_all.click()
        expect(download).to_be_hidden()
        expect(review.locator('[data-update-item-action="first"]')).to_be_visible()
        # Disabling a source immediately excludes retained discovery from attention and selection.
        sources[1]["automatic_update"]["policy"] = "disabled"
        sources[1]["discovery"]["periodic"] = False
        advance_poll()
        expect(review.get_by_text("Second archive", exact=True)).to_have_count(0, timeout=12000)
        expect(review.locator('[data-update-item-action="first"]')).to_be_visible()
        expect(download).to_have_count(0)
        sources[1]["update_check"] = {"state": "unable_to_determine", "evidence": "Historical 403"}
        advance_poll()
        expect(review.get_by_text("Historical 403")).to_have_count(0)
        sources[1]["replacement"] = {"state": "downloading", "downloaded_bytes": 512, "expected_bytes": 2048}
        advance_poll()
        expect(review.get_by_role("progressbar", name="Download progress for Second archive")).to_be_visible(timeout=12000)
        sources[1]["replacement"] = {"state": "verified", "sha256": digest, "expected_bytes": 2048}
        advance_poll()
        expect(review.get_by_text("Second archive", exact=True)).to_be_visible(timeout=12000)
        expect(review.get_by_role("table", name="Ready to publish")).to_be_visible()
        sources[1]["replacement"] = {"state": "failed", "error": "fixture transfer failed"}
        advance_poll()
        expect(review.get_by_text("fixture transfer failed")).to_be_visible(timeout=12000)
        sources[1]["replacement"] = None
        sources[1]["automatic_update"]["policy"] = "scheduled"
        sources[1]["discovery"]["periodic"] = True
        sources[1]["update_check"] = candidate()
        advance_poll()
        select = review.get_by_role("checkbox", name="Select all available updates")
        select.check(timeout=12000)
        expect(download).to_have_text("Download selected (2)")
        expect(review.get_by_text("No strong ETag was saved", exact=False)).to_have_count(0)
        expect(page.locator("#update-selection-size")).to_contain_text("4 KiB")
        review.get_by_role("checkbox", name="Second archive", exact=True).uncheck()
        expect(select).to_have_js_property("indeterminate", True)
        expect(download).to_have_text("Download selected (1)")
        once = review.get_by_role("checkbox", name="Publish after download for Second archive")
        expect(once).not_to_be_checked()
        once.check()
        individual = review.locator('[data-update-item-action="first"]')
        expect(individual).to_have_text("Download")
        individual.click()
        expect(individual).to_have_text("Publish")
        staged_row = review.locator('[data-update-state="staged"]')
        expect(staged_row).to_contain_text("Updated ")
        expect(staged_row).to_contain_text("Downloaded ")
        expect(staged_row).not_to_contain_text("Not reported")
        expect(page.locator("#update-batch-feedback")).to_be_empty()
        assert not dialogs
        individual.click()
        expect(review.locator('[data-update-state="staged"]')).to_have_count(0)
        assert not dialogs
        review.get_by_text("Update history", exact=True).click()
        expect(review.get_by_text("OSM World · Publication completed · 2026-10 → 2026-11", exact=True)).to_be_visible()
        entries = review.locator(".update-history-entry")
        expect(entries.first).to_contain_text("Historic archive · Rolled back · 2026-12 → 2026-11")
        expect(entries.last).to_contain_text("Date/time not recorded")
        expect(entries.last).to_contain_text("Legacy archive")
        expect(entries.nth(1).locator("time")).to_have_attribute("datetime", "2026-12-15T16:00:00.000Z")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 2")
        # Live refresh: automatic job appears without navigating or submitting.
        jobs.insert(0, {"source_id": "second", "operation": "automatic-update", "state": "queued"})
        advance_poll()
        expect(review.locator('[data-update-state="active"] .badge')).to_have_text("Waiting for a download slot", timeout=12000)
        expect(review.locator('[data-update-state="active"] progress')).to_have_count(0)
        jobs[0]["state"] = "failed"
        jobs[0]["detail"] = "fixture failure"
        advance_poll()
        problem = review.locator('[data-update-state="failed"]')
        expect(problem).to_contain_text("Automatic update failed · fixture failure", timeout=12000)
        expect(problem.locator("details")).to_have_js_property("open", False)
        # Global pause shares the settings API; individual checks share source API.
        page.locator("#updates-pause").click()
        expect(page.locator("#updates-pause")).to_have_text("Resume automatic updates")
        refresh = review.get_by_role("button", name="Check for updates for Second archive")
        expect(refresh).to_be_visible()
        expect(refresh).to_have_attribute("title", "Check for updates for Second archive")
        pending_checks = []
        page.route("**/api/update-check", lambda route: pending_checks.append(route), times=1)
        refresh.click()
        expect(refresh).to_have_attribute("aria-busy", "true")
        expect(refresh).to_be_disabled()
        expect(problem.get_by_text("Checking…")).to_be_visible()
        expect(check_all).to_be_disabled()
        assert len(pending_checks) == 1
        api(pending_checks.pop())
        expect(review.locator('[data-update-item-action="second"]')).to_have_text("Download")
        expect(refresh).to_be_enabled()
        expect(review.get_by_text("Checking…", exact=True)).to_have_count(0)
        review.locator('[data-update-state="available"] summary').click()
        assert checks == ["all", {"source_id": "second", "revision": 1}]
        assert pause_calls == [True]

        assert calls == [
            {"operation": "download-update", "revision": 1, "selection": {"first": digest}},
            {"operation": "publish-update", "revision": 1, "selection": {"first": digest}},
        ]
        # A reviewed failed snapshot can restart in place; ordinary failures keep Review.
        sources[1]["replacement"] = {"state": "failed", "can_recheck_content": True,
                                     "error": "fixture checksum mismatch"}
        advance_poll()
        failed_row = review.locator('[data-update-state="failed"]')
        restart = review.get_by_role("button", name="Restart with checked file for Second archive")
        expect(failed_row.get_by_role("link", name="Review")).to_be_visible(timeout=12000)
        expect(restart).to_have_count(0)
        sources[1]["replacement"]["restart_sha256"] = digest
        advance_poll()
        expect(restart).to_be_visible(timeout=12000)
        expect(failed_row.get_by_role("link", name="Review")).to_have_count(0)
        restart.click()
        confirmation = failed_row.get_by_role("group", name="Confirm action")
        expect(confirmation).to_be_visible()
        confirmation.get_by_role("button", name="Cancel", exact=True).click()
        assert not restart_calls
        restart.click()
        confirmation.get_by_role("button", name="Confirm", exact=True).click()
        expect(review.get_by_role("progressbar", name="Download progress for Second archive")).to_have_js_property("value", 25)
        assert restart_calls == [{"source_id": "second", "revision": 1,
                                  "action": "zim-replacement-restart", "snapshot_sha256": digest,
                                  "confirm_restart": True}]
        expect(page).to_have_url("http://fixture.local/admin/updates")
        sources[1]["replacement"] = None
        advance_poll()
        expect(review.locator('[data-update-item-action="second"]')).to_have_text("Download", timeout=12000)
        review.locator('[data-update-state="available"] summary').evaluate("(node) => { node.parentElement.open = true; }")
        review.get_by_role("link", name="Source details for Second archive").click()
        expect(page).to_have_url("http://fixture.local/admin/sources#source-second")
        expect(page.locator("#source-second")).to_have_attribute("open", "")
        toolbar = page.get_by_role("navigation", name="Administration tools")
        expect(toolbar.locator("[data-header-updates]")).to_contain_text("(1)")
        expect(toolbar.locator("[data-header-updates]")).to_be_visible()
        toolbar.locator("[data-header-updates]").click()
        modal = page.get_by_role("dialog", name="Available updates")
        expect(modal).to_be_visible()
        assert not modal.evaluate("(dialog) => dialog.matches(':modal')")
        expect(modal.get_by_role("checkbox", name="Second archive")).to_be_checked()
        modal.get_by_role("button", name="Deselect all").click()
        expect(modal.get_by_role("checkbox", name="Second archive")).not_to_be_checked()
        page.keyboard.press("Escape")
        expect(modal).to_be_hidden()
        expect(toolbar.locator("[data-header-updates]")).to_be_focused()
        toolbar.locator("[data-header-updates]").click()
        expect(modal.get_by_role("checkbox", name="Second archive")).not_to_be_checked()
        modal.get_by_role("button", name="Select all", exact=True).click()
        expect(modal.get_by_role("checkbox", name="Second archive")).to_be_checked()
        modal.get_by_role("button", name="Close updates").click()
        indicator = toolbar.locator("[data-header-updates]")
        badge = page.locator('#source-second [data-field="update-status"]')
        def matching_status(label, detail=""):
            expect(indicator).to_have_accessible_name(label + " (1)" + detail, timeout=12000)
            expect(indicator.locator("[data-header-update-label]")).to_have_text(label)
            expect(badge).to_have_text(label)
            expect(badge).to_be_visible()
        matching_status("Update available")
        sources[1]["replacement"] = {"state": "downloading", "downloaded_bytes": 512, "expected_bytes": 2048}
        advance_poll()
        matching_status("Downloading update")
        sources[0]["replacement"] = None
        sources[0]["update_check"] = candidate()
        advance_poll()
        matching_status("Downloading update", " · 1 ready")
        expect(page.locator('#source-first [data-field="update-status"]')).to_have_text("Update available")
        jobs[0].update(detail="Reviewed document URL redirected; check again")
        sources[1]["replacement"]["state"] = "verifying"
        sources[1]["replacement"].update(index_rows=3921000, index_elapsed_seconds=2124)
        advance_poll()
        matching_status("Verifying update", " · 1 ready")
        card = page.locator("#source-second")
        expect(card.locator('[data-field="transfer-summary"]')).to_contain_text("Building search index")
        expect(card.locator("[data-batch-status]")).to_be_hidden()
        expect(card.locator("[data-batch-feedback]")).to_be_hidden()
        expect(card.locator("[data-batch-history]")).to_contain_text("Reviewed document URL redirected")
        expect(card.locator('[data-field="replacement-summary-progress"]')).not_to_have_attribute("value", re.compile(".+"))
        sources[0]["update_check"] = {"state": "up_to_date"}
        sources[1]["replacement"] = {"state": "verified", "sha256": digest, "expected_bytes": 2048}
        advance_poll()
        matching_status("Update ready")
        sources[1]["replacement"] = {"state": "publishing"}
        advance_poll()
        matching_status("Publishing update")
        sources[1]["replacement"] = {"state": "failed", "error": "fixture failure"}
        advance_poll()
        matching_status("Update needs review")
        sources[1]["replacement"] = {"state": "activated"}
        sources[1]["update_check"] = {"state": "up_to_date"}
        advance_poll()
        expect(indicator).to_be_hidden(timeout=12000)
        expect(badge).to_be_hidden()
        if viewport["width"] > 640:
            updates_link = page.locator(".admin-sidebar").get_by_role("link", name="Updates")
        else:
            toolbar.get_by_text("Sources ▾", exact=False).click()
            updates_link = toolbar.get_by_role("link", name="Updates")
        expect(updates_link).to_have_attribute("href", "/admin/updates")
        updates_link.click()
        expect(page).to_have_url("http://fixture.local/admin/updates")
        # Manual-only and failed metadata checks must stay out of the up-to-date state.
        jobs.clear()
        sources[1]["replacement"] = None
        sources[1]["update_check"] = {
            "state": "unable_to_determine", "evidence": "No automatic metadata discovery endpoint"}
        sources[1]["discovery"]["method"] = "manual"
        sources[1]["discovery"]["periodic"] = False
        tools.locator(":scope > summary").click()
        expect(filters).to_have_count(0)
        review.locator('summary', has_text="Update check problems").click(timeout=12000)
        expect(review.locator('[data-update-state="unknown"] .badge')).to_have_text(
            "Manual check required · no automatic endpoint")
        expect(review.get_by_text("No automatic metadata discovery endpoint")).to_be_visible()
        sources[1]["discovery"]["method"] = "head"
        advance_poll()
        expect(review.locator('[data-update-state="unknown"] .badge')).to_have_text(
            "Update check inconclusive")
        issue_row = review.locator('[data-update-state="unknown"]')
        page.route("**/api/update-check", lambda route: route.fulfill(json=sources[1]["update_check"]), times=1)
        refresh.click()
        expect(refresh).to_be_enabled()
        expect(issue_row.get_by_text("No automatic metadata discovery endpoint", exact=True)).to_have_count(1)
        expect(issue_row.locator("td")).to_have_count(2)
        expect(issue_row.get_by_text("Retry")).to_have_count(0)
        sources[1]["configuration"].update(map_overlay="trails", format="zip")
        sources[1]["discovery"].update(method="gis", periodic=True)
        sources[1]["update_check"] = dict(state="unable_to_determine", evidence="no current check evidence")
        advance_poll()
        pending = review.locator('[data-update-state="unchecked"]')
        expect(review.locator('[data-update-state="unknown"]')).to_have_count(0, timeout=10000)
        expect(pending).to_have_count(0)
        sources[1]["update_check"] = dict(state="unable_to_determine", evidence="Publisher unavailable",
                                          checked_at=1795000000)
        advance_poll()
        expect(review.locator('[data-update-state="unknown"]')).to_contain_text("Publisher unavailable", timeout=10000)
        sources[1]["replacement"] = dict(state="failed", can_recheck_content=True,
                                         error="PDF exceeds download limit")
        jobs.append(dict(source_id="second", state="failed", operation="download-update",
                         detail="PDF exceeds download limit"))
        advance_poll()
        failed = review.locator('[data-update-state="failed"]')
        expect(failed).to_contain_text("Dataset does not match", timeout=10000)
        review.locator('.update-group button[aria-expanded]').click()
        expect(failed).not_to_contain_text("PDF exceeds")
        assert failed.inner_text().count("Dataset does not match") == 1
        assert len(calls) == 2
        # A source-card restart can succeed while its old queue failure remains.
        sources[1]["configuration"]["format"] = "csv"
        sources[1]["artifact"]["sha256"] = digest
        sources[1]["replacement"] = dict(state="activated", sha256=digest)
        sources[1]["update_check"] = dict(state="up_to_date")
        jobs[-1]["base_sha256"] = "b" * 64
        advance_poll()
        expect(failed).to_have_count(0, timeout=12000)
        # A failure against the current serving copy is not historical.
        jobs[-1]["base_sha256"] = digest
        advance_poll()
        expect(failed).to_have_count(1, timeout=12000)
        sources[1]["configuration"]["format"] = "zip"
        jobs.clear()
        sources[1].update(replacement=None, update_check=candidate())
        sources[0]["configuration"].update(format="pmtiles")
        sources[1]["configuration"].update(map_parent_id="first")
        import copy
        other = copy.deepcopy(sources[0])
        other.update(source_id="alternate", replacement=None, update_check={"state": "up_to_date"})
        other["profile"]["title"] = "City map"
        same_region = copy.deepcopy(sources[1])
        same_region["source_id"] = "other-region"
        same_region["configuration"]["map_parent_id"] = "alternate"
        sources.extend([other, same_region])
        sources[0]["replacement"] = None
        sources[0]["update_check"] = candidate()
        advance_poll()
        group = review.get_by_role("button", name="OSM World — Trail overlays (1)", exact=True)
        expect(group).to_be_visible(timeout=12000)
        expect(group).to_have_attribute("aria-expanded", "false")
        group.click()
        expect(review.get_by_role("button", name="City map — Trail overlays (1)", exact=True)).to_be_visible()
        review.get_by_role("checkbox", name="OSM World", exact=True).check()
        review.get_by_role("checkbox", name="Select OSM World — Trail overlays (1)", exact=True).check()
        review.get_by_role("checkbox", name="Publish after download for OSM World — Trail overlays — Second archive").check()
        expect(review.get_by_role("checkbox", name="Select all available updates")).to_have_js_property("indeterminate", True)
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 2")
        expect(review.locator("#update-selection-size")).to_contain_text("4 KiB")
        dialogs.clear()
        download.click()
        expect(review.locator('[data-update-item-action="first"]')).to_have_text("Publish")
        assert not dialogs
        assert calls[-1] == {"operation": "download-update", "revision": 1,
                             "selection": {"first": digest, "second": digest}, "publish_once": ["second"]}
    finally:
        page.close()


def exercise_structured_reader(browser, viewport):
    """Real reader template and query logic; no upstream network or production files."""
    from hashlib import sha256
    from io import BytesIO
    from urllib.parse import urlsplit
    from jinja2 import Environment, FileSystemLoader
    from theaxiom import structured_source as data

    raw = json.dumps([{"name": f"Station {i:02}", "city": "Lowell" if i == 25 else "Boston",
                       "notes": "<img src=x onerror=alert(1)>"} for i in range(1, 26)]).encode()
    dataset = data.parse(BytesIO(raw), {"format": "json", "data_title_field": "name"})
    snapshot = dict(source_id="fixture-data", profile=dict(title="Offline directory", publisher="Fixture"),
                    license="CC0", artifact={"sha256": sha256(raw).hexdigest()})
    template = Environment(loader=FileSystemLoader(admin_api.ADMIN_TEMPLATE_DIR),
                           autoescape=True).get_template("structured-reader.html.j2")
    origin = "http://fixture.local"
    path = "/api/library/data/fixture-data"
    page = browser.new_page(viewport=viewport)
    foreign = []
    def serve(route):
        url = urlsplit(route.request.url)
        match = data.ROUTE.fullmatch(url.path)
        if url.netloc != "fixture.local" or not match:
            foreign.append(route.request.url)
            route.abort()
            return
        params = data.reader_params(url.path + ("?" + url.query if url.query else ""), *match.groups()[1:])
        route.fulfill(content_type="text/html", body=template.render(**data.reader_context(dataset, snapshot, params)))

    try:
        page.route("**/*", serve)
        page.goto(origin + path)
        expect(page.get_by_role("heading", name="Offline directory")).to_be_visible()
        expect(page.get_by_role("link", name="Back to library", exact=False)).to_be_visible()
        expect(page.locator(".record")).to_have_count(20)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.get_by_role("link", name="Next →").click()
        expect(page.locator(".record")).to_have_count(5)
        page.get_by_label("Search records").fill("Lowell")
        page.get_by_role("button", name="Search").click()
        expect(page.locator(".record")).to_have_count(1)
        expect(page.get_by_role("link", name="Station 25")).to_be_visible()
        page.get_by_role("link", name="Table", exact=True).click()
        expect(page.get_by_role("table")).to_be_visible()
        expect(page.get_by_role("cell", name="Lowell")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.get_by_role("link", name="25", exact=True).click()
        expect(page.get_by_role("heading", name="Station 25")).to_be_visible()
        expect(page.get_by_text("<img src=x onerror=alert(1)>", exact=True)).to_be_visible()
        expect(page.locator(".record img")).to_have_count(0)
        page.get_by_role("link", name="Back to records").click()
        expect(page.locator(".record")).to_have_count(20)
        assert not foreign
    finally:
        page.close()



def exercise_managed_catalog_progress(browser, viewport):
    from test_admin_page_template import profile, render
    from playwright.sync_api import expect

    page = browser.new_page(viewport=viewport)
    source = profile("nps-maps", "National Park Service Maps", format="catalog", catalog_provider="nps-maps")
    summary = dict(queued=0, running=0, completed=0, failed=0, cancelled=0, interrupted=0,
                   downloaded=0, published=0, publishable=0, downloadable=2,
                   updatable=0, checkable=0, checking=0)
    calls = []
    search_delay = False
    def api(route):
        nonlocal search_delay
        path = route.request.url.rsplit("/", 1)[-1]
        if path == "item-catalog":
            req = route.request.post_data_json
            calls.append(req["action"])
            if req["action"] == "download":
                summary.update(queued=2, downloadable=0)
                route.fulfill(json={"queued":2})
                return
            if req["action"] == "publish-selected":
                summary.update(published=2, publishable=0, checkable=2)
                route.fulfill(json=dict(published=2, already_published=0, skipped=0, failed=0))
                return
            if req["action"] == "check-content":
                assert "ids" not in req
                summary.update(queued=2, completed=0, checking=2, checkable=0)
                route.fulfill(json={"queued":2})
                return
            if req["action"] == "update-selected":
                assert "ids" not in req
                summary.update(queued=2, completed=0, updatable=0, checkable=0)
                route.fulfill(json={"queued":2})
                return
            if req.get("query") == "Massachusetts" and not search_delay:
                search_delay=True
                # Record the visible busy state before delivering results.
                page.evaluate("window.catalogSearchBusy = document.querySelector('[data-items-operation]').textContent")
            route.fulfill(json=dict(revision=1,catalog_count=965,match_count=2,selected_count=2,
                checked_at=1795000000, stale=False, refresh="idle", items=[dict(
                    id="fixture-map",title="Fixture map",format="pdf",edition="",places=[],
                    rights_confirmed=True,selected=True,installed=False,retained=False,
                    downloadable=False,job=dict(id=1,state="running",operation="catalog-pdf",
                    transfer=dict(phase="downloading",received=summary.get("received",1024),total=4096))
                    if summary["running"] else None)],download_summary=summary))
        elif path == "sources":
            counts = dict(downloaded=summary["downloaded"], published=summary["published"], bytes=0, unavailable=0)
            route.fulfill(json=dict(sources=[dict(source, catalog_status=counts,
                installed_verified=bool(counts["downloaded"]),
                download_filter="downloaded" if counts["downloaded"] else "not-downloaded",
                publication_filter="published" if counts["published"] else "unpublished")],
                revision=1,available_updates=0))
        else:
            route.fulfill(json={})
    try:
        page.route("http://fixture.local/admin/sources", lambda route: route.fulfill(
            content_type="text/html", body=render([dict(source, catalog_status=dict(downloaded=0,published=0,bytes=0,unavailable=0))],admin_page="sources",session_csrf_token="fixture")))
        page.route("http://fixture.local/api/*",api)
        mock_idle_update_notifications(page)
        page.on("dialog",lambda dialog: dialog.accept())
        page.goto("http://fixture.local/admin/sources")
        card=page.locator("#source-nps-maps")
        card.locator(":scope > summary").click()
        # The catalog wrapper must not add vertical offset to the first action.
        assert card.locator("[data-item-catalog]").evaluate(
            "(node) => getComputedStyle(node).marginTop === '0px' && getComputedStyle(node).marginBottom === '0px'")
        assert card.locator("[data-items-open]").evaluate(
            "(node) => Math.abs(node.getBoundingClientRect().top - node.closest('[data-item-catalog]').getBoundingClientRect().top) < 1")
        card.locator("[data-items-open]").click()
        expect(card.locator("[data-items-feedback]")).to_contain_text("965 catalog items")
        card.locator("[data-items-query]").fill("Massachusetts")
        card.locator("[data-items-search]").click()
        expect(card.locator("[data-items-loading]")).to_be_hidden()
        assert page.evaluate("window.catalogSearchBusy") == "Searching catalog…"
        card.locator("[data-items-download]").click()
        expect(card.locator("[data-items-operation]")).to_contain_text("2 download(s) queued")
        expect(card.locator("[data-items-download-label]")).to_contain_text("2 queued")
        summary.update(queued=1,running=1)
        expect(card.locator("[data-items-download-label]")).to_contain_text("1 downloading",timeout=10000)
        row=card.locator('[data-item-id="fixture-map"]')
        expect(row.locator(".item-row-status")).to_contain_text("25.0% · 1.02 kB / 4.1 kB")
        row.evaluate("(node) => window.fixtureProgressRow=node")
        summary["received"]=2048
        expect(row.locator(".item-row-status")).to_contain_text("50.0% · 2.05 kB / 4.1 kB",timeout=10000)
        assert row.evaluate("(node) => node === window.fixtureProgressRow")
        expect(row.get_by_role("button", name="Cancel download")).to_be_enabled()
        summary.update(queued=0,running=0,completed=2,downloaded=2,publishable=2)
        expect(card.locator("[data-items-download-label]")).to_contain_text("2 of 2 jobs finished",timeout=10000)
        card.locator("[data-items-publish]").click()
        expect(card.locator("[data-items-operation]")).to_contain_text("2 published")
        assert calls.count("publish-selected")==1
        expect(card.locator('[data-field="status"]')).to_have_text("2 downloaded · 2 published",timeout=10000)
        expect(card).to_have_attribute("data-filter-download","downloaded")
        expect(card).to_have_attribute("data-filter-publication","published")
        expect(card.locator('[data-field="publication-toggle"]')).to_have_count(0)
        expect(card.locator("[data-items-check]")).to_have_count(0)
        expect(card.locator("[data-items-update-menu]")).to_have_count(0)
        expect(card.locator("[data-items-update]")).to_be_enabled(timeout=10000)
        card.locator("[data-items-update]").click()
        expect(card.locator("[data-items-operation]")).to_contain_text("2 update(s) queued")
        expect(card.locator("[data-items-update]")).to_be_disabled()
        summary.update(queued=0, running=0, completed=2, checkable=2)
        expect(card.locator("[data-items-download-label]")).to_contain_text("2 of 2 jobs finished",timeout=10000)
        assert calls.count("check-content")==0 and calls.count("update-selected")==1
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    finally:
        page.close()


def exercise_phase_progress(browser, viewport):
    """Drive the real monitor across polling, navigation and mixed phase boundaries."""
    from test_admin_page_template import profile, render
    page = browser.new_page(viewport=viewport)
    archive = dict(profile("progress-archive", format="zim", source_url="https://example.org/test.zim"),
                   publication={}, acquisition=dict(state="downloading", active=True, downloaded_bytes=40,
                   expected_bytes=100, resume_offset=20, elapsed_seconds=83, speed_bytes_per_second=4, eta_seconds=15))
    document = dict(profile("progress-guide", format="epub", source_url="https://example.org/test.epub"),
                    document_progress=dict(state="downloading", active=True, downloaded_bytes=300,
                                           speed_bytes_per_second=0, eta_seconds=120))
    sources = [archive, document]

    def refresh():
        page.evaluate("() => window.axiomRefreshSources()")

    try:
        page.route("http://fixture.local/admin/sources", lambda route: route.fulfill(
            content_type="text/html", body=render(sources, admin_page="sources")))
        page.route("http://fixture.local/api/sources", lambda route: route.fulfill(
            json=dict(sources=sources, acquisition_stale=False, revision=0)))
        mock_idle_update_notifications(page)
        page.goto("http://fixture.local/admin/sources")
        card = page.locator("#source-progress-archive")
        header = card.locator(":scope > summary")
        label = card.locator('[data-field="transfer-summary"]')
        bar = card.locator('[data-field="summary-progress"]')
        guide = page.locator("#source-progress-guide")
        unknown = guide.locator('[data-field="transfer-summary"]')
        expect(label).to_contain_text("Resumed from 20 B")
        expect(label).to_contain_text("1 min elapsed")
        expect(bar).to_be_visible()
        expect(bar).to_have_attribute("value", "40")
        expect(unknown).to_contain_text("total unknown")
        expect(unknown).not_to_contain_text("remaining")
        assert guide.locator('[data-field="summary-progress"]').get_attribute("value") is None
        for node in (label, unknown, bar):
            assert node.evaluate("""el => {
                const r=el.getBoundingClientRect();
                return r.width>0 && r.left>=-1 && r.right<=innerWidth+1 && el.scrollWidth<=el.clientWidth+1;
            }""")
        header.click()
        expect(card.locator("progress:visible")).to_have_count(1)
        archive["acquisition"].update(last_progress_age_seconds=45)
        refresh()
        expect(label).to_contain_text("may be stalled")
        expect(label).not_to_contain_text("remaining")
        archive["acquisition"].update(state="verifying", downloaded_bytes=100, checksum_bytes=35)
        refresh()
        expect(bar).to_have_attribute("value", "35")
        expect(label).not_to_contain_text("100.0%")
        archive["acquisition"].update(index_rows=500, index_elapsed_seconds=64)
        page.reload()
        expect(label).to_contain_text("Indexing")
        assert bar.get_attribute("value") is None
        expect(label).not_to_contain_text("remaining")
        archive["acquisition"] = dict(state="publishing", active=True)
        refresh()
        expect(label).to_contain_text("Publishing")
        assert bar.get_attribute("value") is None
        for state in ("paused", "interrupted", "failed", "cancelled"):
            archive["acquisition"] = dict(state=state, active=False)
            refresh()
            expect(card.locator('[data-field="status"]')).to_have_text(state.capitalize())
            expect(bar).to_be_hidden()
        archive["acquisition"] = dict(state="retrying", active=True)
        refresh()
        expect(label).to_contain_text("Waiting to retry")
        expect(bar).to_be_visible()
        archive["acquisition"] = dict(state="completed", active=False)
        refresh()
        expect(label).to_be_hidden()
        expect(bar).to_be_hidden()
    finally:
        page.close()


def run_parallel(shards):
    """Each lane owns its browser, process globals, loopback server and fixture files."""
    # Respect smaller hosted runners while allowing tux to exploit its 16
    # physical cores. Keep at least two logical CPUs per concurrent lane.
    cpu_count = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 1
    workers = max(1, min(5, cpu_count // 2))
    failures = []
    with tempfile.TemporaryDirectory(prefix="axiom-browser-lanes-") as work:
        for offset in range(0, len(shards), workers):
            children = []
            try:
                for shard in shards[offset:offset + workers]:
                    root = Path(work) / shard
                    root.mkdir()
                    # Isolate import-time state as well as the runtime catalog.
                    # Keep PYTHONUSERBASE and the installed browser image intact.
                    env = dict(os.environ, AXIOM_BROWSER_SHARD=shard,
                               HOME=str(root), XDG_CONFIG_HOME=str(root / "config"),
                               XDG_STATE_HOME=str(root / "state"),
                               XDG_DATA_HOME=str(root / "data"),
                               XDG_CACHE_HOME=str(root / "cache"),
                               THEAXIOM_STORAGE_SETTINGS=str(root / "storage.json"))
                    print(f"BROWSER_LANE_START {shard}", flush=True)
                    children.append((shard, subprocess.Popen(
                        [sys.executable, str(Path(__file__).resolve())], env=env)))
                for shard, child in children:
                    status = child.wait()
                    print(f"BROWSER_LANE_END {shard} {status}", flush=True)
                    if status:
                        failures.append((shard, status))
            finally:
                for _, child in children:
                    if child.poll() is None:
                        child.terminate()
                for _, child in children:
                    try:
                        child.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        child.kill()
                        child.wait()
    if failures:
        raise RuntimeError(f"Browser regression lane failures: {failures}")


def main():
    # Retain the unsharded entry point and the original real HTTP journey
    # ordering. Only independent route-mocked cases and the isolated
    # toolbar/layout fixture run in separate processes, never shared threads.
    shard = os.environ.get("AXIOM_BROWSER_SHARD", "all")
    polling_scenarios = (
        ("batch-update", exercise_batch_update_journey),
        ("kolibri-transfer-poll", exercise_kolibri_transfer_poll),
        ("managed-catalog-progress", exercise_managed_catalog_progress),
    )
    viewports = (
        ("desktop", {"width": 1366, "height": 900}),
        ("mobile", {"width": 390, "height": 844}),
        ("narrow", {"width": 320, "height": 640}),
    )
    viewport_names = {name for name, _ in viewports}
    if shard == "journeys":
        run_parallel(["journeys-global", "journeys-real",
                      *(f"journeys-mocked-{name}" for name, _ in viewports)])
        return
    if shard in viewport_names:
        run_parallel([f"poll-{shard}-{scenario}" for scenario, _ in polling_scenarios])
        return
    poll_lanes = {f"poll-{name}-{scenario}": (name, scenario)
                  for name, _ in viewports for scenario, _ in polling_scenarios}
    mock_lanes = {f"journeys-mocked-{name}": name for name, _ in viewports}
    if shard not in {"all", "journeys-global", "journeys-real", *poll_lanes, *mock_lanes}:
        raise ValueError(f"Unknown browser shard: {shard}")
    artifacts = Path(os.environ.get("AXIOM_BROWSER_ARTIFACTS", "/tmp/axiom-browser-artifacts"))
    with tempfile.TemporaryDirectory(prefix="axiom-browser-fixtures-") as tmp:
        root = Path(tmp)
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": str(root / "config"),
                                     "THEAXIOM_STORAGE_SETTINGS": str(root / "storage.json")}):
            with patch.object(admin_api, "SOURCE_CATALOG",
                              catalog_store.CatalogStore(root / "sources.json")):
                with (patch.object(admin_api, "ADMIN_SESSIONS", admin_sessions.Sessions()),
                      patch.object(admin_api.update_discovery_config.pdf_transport,
                                   "probe_document_metadata",
                                   return_value={"reachable": True, "etag": '"fixture"'})):
                    credential = root / "credentials"
                    PasswordStore.initialize(credential, "browser-only-fixture-password")
                    server = admin_api.ThreadingHTTPServer(("127.0.0.1", 0), admin_api.AdminAPIHandler)
                    host, port = server.server_address
                    server.axiom_config = ServerConfig(host, port, frozenset({f"{host}:{port}"}),
                                                       "admin", PasswordStore(credential))
                    # Catalog mutations deliberately fail closed when monitoring is stale.
                    # Supply a clean test-only snapshot; do not relax production guards.
                    server.acquisition_monitor = SimpleNamespace(
                        snapshot=lambda: {"stale": False, "acquisitions": []})
                    queue_shutdown = admin_api.acquisition_queue.start(admin_api._execute_batch_job)
                    worker = threading.Thread(target=server.serve_forever, daemon=True)
                    worker.start()
                    try:
                        with sync_playwright() as playwright:
                            browser = playwright.chromium.launch(headless=True, executable_path=os.getenv("AXIOM_TEST_CHROMIUM"))
                            try:
                                if shard in {"all", "journeys-global"}:
                                    timed_case("toolbar-bounds", "chromium", exercise_toolbar_bounds, browser)
                                    timed_case("desktop-library-layout", "chromium", exercise_desktop_library_layout,
                                               browser, f"http://{host}:{port}", artifacts)
                                if shard == "journeys-global":
                                    return
                                for name, viewport in viewports:
                                    if shard in poll_lanes:
                                        lane_viewport, lane_scenario = poll_lanes[shard]
                                        if name == lane_viewport:
                                            for scenario, run in polling_scenarios:
                                                if scenario == lane_scenario:
                                                    timed_case(scenario, name, run, browser, viewport)
                                        continue
                                    real = shard in {"all", "journeys-real"}
                                    mocked = shard == "all" or mock_lanes.get(shard) == name
                                    if real:
                                        timed_case("public-filters", name, exercise_public_filters, browser,
                                                   f"http://{host}:{port}", viewport)
                                        timed_case("source-permissions", name, exercise_source_permissions, browser,
                                                   f"http://{host}:{port}", viewport)
                                        timed_case("artwork-rendering", name, exercise_artwork_rendering, browser,
                                                   f"http://{host}:{port}", viewport)
                                        timed_case("inline-collections", name, exercise_inline_collections, browser,
                                                   f"http://{host}:{port}", viewport)
                                        timed_case("inline-managed-catalog", name, exercise_inline_managed_catalog, browser,
                                                   f"http://{host}:{port}", viewport)
                                        if name == "desktop":
                                            timed_case("desktop-journey", name, exercise, browser,
                                                       f"http://{host}:{port}", name, viewport, artifacts)
                                        else:
                                            mobile_page = browser.new_page(viewport=viewport, is_mobile=True, has_touch=True)
                                            try:
                                                timed_case("kiwix-navigation", name, check_kiwix_article_navigation,
                                                           mobile_page, f"http://{host}:{port}")
                                            finally:
                                                mobile_page.close()
                                    if not mocked:
                                        continue
                                    if name == "desktop":
                                        timed_case("source-actions", name, exercise_source_actions, browser, viewport)
                                        timed_case("update-notifications", name, exercise_update_notifications, browser, viewport)
                                    else:
                                        timed_case("compact-sources", name, exercise_compact_sources, browser, viewport)
                                    timed_case("phase-progress", name, exercise_phase_progress, browser, viewport)
                                    for scenario, run in (
                                        ("admin-navigation", exercise_admin_navigation),
                                        ("statewide-trails", exercise_statewide_trails),
                                        ("structured-reader", exercise_structured_reader),
                                        ("source-activity", exercise_source_activity),
                                        ("batch-update", exercise_batch_update_journey),
                                        ("history-poll", exercise_history_poll),
                                        ("kolibri-transfer-poll", exercise_kolibri_transfer_poll),
                                        ("managed-catalog-progress", exercise_managed_catalog_progress),
                                        ("automatic-eligibility", exercise_automatic_eligibility),
                                        ("source-order", exercise_source_order),
                                        ("dataset-policy", exercise_dataset_policy),
                                        ("source-reconciliation", exercise_source_revision_reconciliation),
                                        ("uncertain-source-save", exercise_uncertain_source_save),
                                    ):
                                        if shard != "all" and (scenario, run) in polling_scenarios:
                                            continue
                                        if scenario == "admin-navigation":
                                            timed_case(scenario, name, run, browser, viewport, artifacts)
                                        else:
                                            timed_case(scenario, name, run, browser, viewport)
                            finally:
                                browser.close()
                    finally:
                        queue_shutdown.set()
                        server.shutdown()
                        server.server_close()
                        worker.join(timeout=5)


if __name__ == "__main__":
    if os.getenv("AXIOM_TOOLBAR_WEBKIT_ONLY") == "1":
        with sync_playwright() as playwright:
            browser = playwright.webkit.launch(headless=True)
            try:
                timed_case("toolbar-bounds", "webkit", exercise_toolbar_bounds, browser)
                for width in (390, 1366):
                    timed_case("phase-progress", "webkit", exercise_phase_progress, browser, {"width": width, "height": 850})
            finally:
                browser.close()
    else:
        main()
