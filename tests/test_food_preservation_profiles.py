"""Issue #25: source metadata and local PDF search, without publisher traffic."""
import hashlib
import io
from urllib.parse import urlencode

import pytest
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject

from theaxiom import catalog_store, document_search, pdf_source, source_catalog
from test_pdf_sources import disk, pdf_app  # noqa: F401
from test_source_profiles_http import mutate, source

IDS = ["usda-preservation","usda-canning-introduction","usda-canning-fruit","usda-canning-tomatoes","usda-canning-vegetables","usda-canning-meat","usda-canning-pickles","usda-canning-jams","nchfp-freezing","nchfp-drying","food-safety-cold-storage","food-safety-power-outage"]


def test_preservation_profiles_are_independent_and_opt_in(tmp_path):
    declared = {x["source_id"]: x for x in source_catalog.builtin_sources()
                if x["source_id"] in IDS}
    assert set(declared) == set(IDS)
    store = catalog_store.CatalogStore(tmp_path / "sources.json")
    records = {x["source_id"]: x for x in store.get()["sources"]}
    urls = set()
    for sid in IDS:
        profile = declared[sid]
        assert profile["issue"] == 25
        assert profile["icon_png"]
        catalog_store.CatalogStore._validate_field("icon_png", profile["icon_png"])
        record = records[sid]
        config = record["configuration"]
        assert config["format"] == "pdf"
        assert pdf_source.valid_source_url(config["source_url"])
        assert record["profile"]["edition"]
        assert record["profile"]["publisher"]
        assert config["license"]
        assert config["source_url"] not in urls
        urls.add(config["source_url"])
        if sid != "usda-preservation":
            assert not config.get("sha256") and not config.get("expected_size_bytes")
        if sid.startswith("food-safety-"):
            assert config["update_method"] == "manual"
            assert config["update_policy"] == "disabled"
        else:
            assert config["update_method"] == "head"
            assert config["update_endpoint"] == config["source_url"]
            assert config["update_policy"] == ("disabled" if sid.startswith("nchfp-") else "notify")


@pytest.mark.parametrize("sid, marker, query", [
    ("usda-canning-fruit", "Fixture apple recipe", "apple recipe"),
    ("usda-canning-tomatoes", "Fixture acidification warning", "acidification"),
    ("nchfp-freezing", "Fixture blanching reference", "blanching"),
    ("nchfp-drying", "Fixture fruit leather recipe", "fruit leather"),
    ("food-safety-cold-storage", "Fixture refrigerated leftovers", "leftovers"),
    ("food-safety-power-outage", "Fixture refreeze warning", "refreeze"),
])
def test_offline_preservation_result_and_publication_gate(pdf_app, disk, monkeypatch,
                                                          sid, marker, query):
    request, _ = pdf_app
    path = pdf_source.ROUTE_PREFIX + sid

    def lookup(q, status=200):
        return request("/search?" + urlencode(dict(q=q, mode="source", source=sid)),
                       status=status)

    lookup(query, 404)
    request(path, status=403)
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=300)
    page = writer.add_blank_page(width=300, height=300)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"):
        DictionaryObject({NameObject("/F1"): writer._add_object(font)})})
    stream = DecodedStreamObject()
    stream.set_data(("BT /F1 12 Tf 20 200 Td (" + marker + ") Tj ET").encode())
    page[NameObject("/Contents")] = writer._add_object(stream)
    out = io.BytesIO()
    writer.write(out)
    raw = out.getvalue()
    sections, partial = document_search._sections(raw, "pdf")
    assert any(marker in text for _, text in sections)
    monkeypatch.setattr(document_search, "_load",
                        lambda artifact: dict(sections=sections, partial=partial))
    monkeypatch.setattr(document_search, "schedule", lambda *_: None)
    catalog = request("/api/sources")
    record = source(catalog, sid)
    assert record["adapter"] == "pdf" and record["pdf_download"]
    assert not record["configuration_valid"] and not record["installed_verified"]
    title = record["profile"]["title"]
    catalog = mutate(request, catalog, "edit", {
        "expected_size_bytes": str(len(raw)), "sha256": hashlib.sha256(raw).hexdigest()},
        sid=sid)
    assert source(catalog, sid)["configuration_valid"]
    inbox, _ = disk
    local = inbox.with_name(sid + ".pdf")
    local.write_bytes(raw)
    local.chmod(0o600)
    lookup(query, 404)  # staged but unverified
    request("/api/action", dict(source_id=sid, action="import", revision=catalog["revision"]))
    lookup(query, 404)  # verified, not published
    catalog = request("/api/sources")
    pub = request("/api/publication", dict(source_id=sid, enabled=True,
                                            revision=catalog["revision"]))
    result = lookup(query)
    assert result["source_id"] == sid
    assert any(hit["href"] == path + "#page=2" for hit in result["results"])
    assert lookup(title)["results"]
    assert request(path + "/document.pdf", raw=True)[0] == raw
    assert "Back to library" in request(path)
    request("/api/publication", dict(source_id=sid, enabled=False, revision=pub["revision"]))
    lookup(query, 404)
    lookup(title, 404)
    request(path, status=403)


def test_nchfp_default_policy_upgrade_preserves_other_configuration(tmp_path):
    import json
    from copy import deepcopy
    store = catalog_store.CatalogStore(tmp_path / "sources.json")
    store.get()
    saved = json.loads(store.path.read_bytes())
    saved["seed_version"] = 30
    rows = {r["source_id"]: r for r in saved["sources"]}
    for sid in ("nchfp-freezing", "nchfp-drying"):
        rows[sid]["configuration"]["update_policy"] = "notify"
        rows[sid]["configuration"]["sha256"] = "a" * 64
        rows[sid]["configuration"]["expected_size_bytes"] = "123"
    expected = deepcopy(saved["sources"])
    for row in expected:
        if row["source_id"] in ("nchfp-freezing", "nchfp-drying"):
            row["configuration"]["update_policy"] = "disabled"
    store.path.write_text(json.dumps(saved))
    upgraded = store.get()
    assert upgraded["sources"] == expected
    assert upgraded["groups"] == saved["groups"]
    assert store.get() == upgraded


def test_nchfp_policy_upgrade_does_not_override_custom_settings(tmp_path):
    import json
    store = catalog_store.CatalogStore(tmp_path / "sources.json")
    store.get()
    saved = json.loads(store.path.read_bytes())
    saved["seed_version"] = 30
    rows = {r["source_id"]: r for r in saved["sources"]}
    rows["nchfp-freezing"]["configuration"]["update_policy"] = "automatic"
    rows["nchfp-drying"]["configuration"].update(
        update_policy="notify", update_endpoint="https://example.org/custom.pdf")
    store.path.write_text(json.dumps(saved))
    assert store.get()["sources"] == saved["sources"]
