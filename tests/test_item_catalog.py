import json
import uuid

import pytest

from theaxiom import item_catalog, nps_catalog, storage_settings


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(storage_settings, "SETTINGS_PATH", tmp_path / "storage.json")


def asset(number):
    # Shape observed in official HFC Cartography search results, Dec 2026.
    return {"ItemNumber": number, "Asset": {
        "AssetID": str(uuid.UUID(int=number)), "Title": f"Map {number}",
        "AltText": "Park trail map in Alaska",
        "NPSUnits": [{"Name": "Bering Land Bridge National Preserve", "Code": "BELA"}],
        "Keywords": ["Alaska"], "ImageCreateDate": {"Date": "02/27/2026"},
        "CustomTextFields": [{"Name": "HFC-CARTO-TYPE", "Value": "park map"}],
        "ResourceFormat": "pdf", "RelatedCollections": ["HFC Cartography"],
        "Copyright": "U.S. government produced public domain map",
        "ConstraintsInformation": {"Constraint": "Public domain", "GrantingRights": "Full"}}}


def response(page, count, total=3, rows=None):
    start = (page - 1) * count
    data = {"Page": page, "PageSize": count, "ResultCount": total,
            "PageCount": (total + count - 1) // count,
            "Operand": {"MatchType": "ContainsText", "Term": "RelatedCollections",
                        "Attribute": "HFC Cartography"},
            "Results": rows if rows is not None else
            [asset(n) for n in range(start + 1, min(start + count, total) + 1)]}
    return ("<script>var search = " + json.dumps(data) + "; doNotExecute();</script>").encode()


def test_complete_refresh_offline_selection_and_missing_items(isolated, monkeypatch):
    monkeypatch.setattr(nps_catalog, "PAGE_SIZE", 2)
    monkeypatch.setattr(nps_catalog, "_fetch", lambda p, c, _: response(p, c))
    revision = nps_catalog.refresh()
    provider = nps_catalog.PROVIDER
    result = item_catalog.browse(provider, query="Alaska", count=2)
    assert result["match_count"] == result["catalog_count"] == 3
    assert result["revision"] == revision
    assert len(result["items"]) == 2
    second = item_catalog.browse(provider, page=2, count=2)["items"][0]
    first = result["items"][0]
    ids = [first["id"], second["id"]]
    revision = item_catalog.select(provider, revision, ids, True)
    assert item_catalog.browse(provider, selected_only=True)["selected_count"] == 2
    with pytest.raises(item_catalog.RevisionConflict):
        item_catalog.select(provider, revision - 1, ids, False)
    # The cache is browsable with no provider access at all.
    def fail(*args):
        raise OSError("offline")
    monkeypatch.setattr(nps_catalog, "_fetch", fail)
    with pytest.raises(OSError):
        nps_catalog.refresh()
    assert item_catalog.browse(provider)["revision"] == revision
    _, _, replacement = nps_catalog.parse_page(response(1, 2, 2), 1, 2)
    item_catalog.replace(provider, replacement)
    result = item_catalog.browse(provider, selected_only=True)
    assert result["selected_count"] == 2 and result["catalog_count"] == 2
    assert any(r["upstream_missing"] for r in result["items"])
    item_catalog.select(provider, result["revision"], ids, False)
    assert item_catalog.browse(provider)["selected_count"] == 0


def test_incomplete_or_duplicate_pages_never_replace_cache(isolated, monkeypatch):
    monkeypatch.setattr(nps_catalog, "PAGE_SIZE", 2)
    monkeypatch.setattr(nps_catalog, "_fetch", lambda p, c, _: response(p, c))
    nps_catalog.refresh()
    before = item_catalog.browse(nps_catalog.PROVIDER)
    monkeypatch.setattr(nps_catalog, "_fetch", lambda p, c, _: response(p, c, 3 if p == 1 else 4))
    with pytest.raises(ValueError):
        nps_catalog.refresh()
    assert item_catalog.browse(nps_catalog.PROVIDER) == before
    repeated = asset(3)
    repeated["Asset"]["AssetID"] = asset(1)["Asset"]["AssetID"]
    monkeypatch.setattr(nps_catalog, "_fetch", lambda p, c, _: response(p, c, rows=[repeated] if p == 2 else None))
    with pytest.raises(ValueError, match="Duplicate"):
        nps_catalog.refresh()
    assert item_catalog.browse(nps_catalog.PROVIDER) == before


def test_metadata_rights_and_rejection():
    row = asset(1)
    row["Asset"]["ConstraintsInformation"]["GrantingRights"] = "Unknown"
    _, _, items = nps_catalog.parse_page(response(1, 2, 1, [row]), 1, 2)
    assert not items[0]["rights_confirmed"]
    assert items[0]["edition"] == "2026-02-27"
    assert items[0]["places"] == ["Bering Land Bridge National Preserve"]
    assert items[0]["detail_url"].startswith("https://npgallery.nps.gov/HFC/AssetDetail/")
    with pytest.raises(ValueError):
        nps_catalog.parse_page(response(1, 2), 2, 2)
    with pytest.raises(ValueError):
        nps_catalog.parse_page(response(1, 2, 3, []), 1, 2)
    with pytest.raises(ValueError):
        nps_catalog.parse_page(b"<script>var search = evil();</script>", 1, 2)


def test_transient_page_timeout_retries_without_partial_cache(isolated, monkeypatch):
    monkeypatch.setattr(nps_catalog, "PAGE_SIZE", 2)
    monkeypatch.setattr(nps_catalog.time, "sleep", lambda _: None)
    calls = []
    def fetch(page, count, deadline):
        calls.append(page)
        if page == 2 and calls.count(2) == 1:
            raise TimeoutError("upstream slow")
        return response(page, count)
    monkeypatch.setattr(nps_catalog, "_fetch", fetch)
    nps_catalog.refresh()
    assert calls == [1, 2, 2]
    before = item_catalog.browse(nps_catalog.PROVIDER)
    calls.clear()
    def fail(page, count, deadline):
        calls.append(page)
        if page == 2:
            raise TimeoutError("upstream unavailable")
        return response(page, count)
    monkeypatch.setattr(nps_catalog, "_fetch", fail)
    with pytest.raises(TimeoutError):
        nps_catalog.refresh()
    assert calls == [1, 2, 2, 2]
    assert item_catalog.browse(nps_catalog.PROVIDER) == before


@pytest.mark.parametrize("grant", [None, "", "Full"])
def test_hfc_public_domain_policy_accepts_older_metadata(grant):
    row = asset(1)
    fields = row["Asset"]
    fields.pop("Copyright", None)
    fields["ConstraintsInformation"] = {"Constraint": "Public domain"}
    if grant is not None:
        fields["ConstraintsInformation"]["GrantingRights"] = grant
    _, _, items = nps_catalog.parse_page(response(1, 2, 1, [row]), 1, 2)
    assert items[0]["rights_confirmed"]
    assert nps_catalog.HFC_POLICY in items[0]["rights"]
    assert nps_catalog.HFC_POLICY in nps_catalog.document_candidate(items[0])["license"]


@pytest.mark.parametrize("constraint,grant", [
    ("Copyrighted", "Full"), ("Public domain", "Restricted"),
    ("Public domain", "Unknown"), (None, "Full")])
def test_hfc_policy_does_not_override_explicit_restrictions(constraint, grant):
    row = asset(1)
    row["Asset"]["ConstraintsInformation"] = {"Constraint": constraint, "GrantingRights": grant}
    _, _, items = nps_catalog.parse_page(response(1, 2, 1, [row]), 1, 2)
    assert not items[0]["rights_confirmed"]
    with pytest.raises(ValueError, match="rights"):
        nps_catalog.document_candidate(items[0])


def test_older_hfc_unknown_grant_with_explicit_public_domain_notice():
    row = asset(1)
    fields = row["Asset"]
    fields.update(AssetType="HFC Carto File", Publisher="U.S. National Park Service",
                  Copyright="The National Park Service maps are government produced and are in the public domain. Anyone may: Distribute copies or digitally transfer the work to the public.")
    fields["ConstraintsInformation"] = {"Constraint": "Public domain", "GrantingRights": "Unknown"}
    _, _, items = nps_catalog.parse_page(response(1, 2, 1, [row]), 1, 2)
    assert items[0]["rights_confirmed"]
    assert nps_catalog.HFC_POLICY in nps_catalog.document_candidate(items[0])["license"]
    fields["ConstraintsInformation"]["GrantingRights"] = "Restricted"
    assert not nps_catalog.parse_page(response(1, 2, 1, [row]), 1, 2)[2][0]["rights_confirmed"]
    fields["ConstraintsInformation"]["GrantingRights"] = "Unknown"
    fields["Publisher"] = "Other publisher"
    assert not nps_catalog.parse_page(response(1, 2, 1, [row]), 1, 2)[2][0]["rights_confirmed"]


def test_adopt_changed_selection_is_explicit_and_revision_checked(isolated):
    provider = nps_catalog.PROVIDER
    _, _, rows = nps_catalog.parse_page(response(1, 2), 1, 2)
    item = rows[0]
    rev = item_catalog.replace(provider, rows)
    rev = item_catalog.select(provider, rev, [item["id"]], True)
    changed = dict(item, title="New title", rights_confirmed=False)
    rev = item_catalog.replace(provider, [changed, rows[1]])
    assert item_catalog.selection(provider)[1][item["id"]] == item
    with pytest.raises(item_catalog.RevisionConflict):
        item_catalog.adopt_current(provider, rev-1, item["id"])
    rev = item_catalog.adopt_current(provider, rev, item["id"])
    assert item_catalog.selection(provider)[1][item["id"]] == changed
    with pytest.raises(ValueError, match="No changed metadata"):
        item_catalog.adopt_current(provider, rev, item["id"])


@pytest.mark.parametrize("kind,extension", [("jpeg","jpg"),("jpeg","jpeg"),("zip","zip")])
def test_exact_original_asset_link(kind, extension):
    _, _, rows = nps_catalog.parse_page(response(1, 2), 1, 2)
    item = dict(rows[0], format=kind)
    path = f"/HFC/GetAsset/{item['id']}/original.{extension}"
    raw = f'<a href="{path}?">Original</a><a href="https://evil.example{path}">Fake</a>'.encode()
    assert nps_catalog.parse_original_link(raw, item) == "https://npgallery.nps.gov" + path
    assert nps_catalog.document_candidate(item)["format"] == kind
    with pytest.raises(ValueError, match="missing or ambiguous"):
        nps_catalog.parse_original_link(f'<a href="{path}?token=other">Wrong</a>'.encode(), item)


@pytest.mark.parametrize("value", ["", "Map – Québec", "𐐀", "\x7f", "\x00", "\n", "\x1f", "\ud800", "\udfff", "x" * (item_catalog.MAX_FIELD + 1), None])
def test_text_validation_matches_original_policy(value):
    expected = (isinstance(value, str) and len(value) <= item_catalog.MAX_FIELD
                and not any(ord(ch) < 32 or 0xD800 <= ord(ch) <= 0xDFFF for ch in value))
    assert item_catalog._text(value) == expected


def test_selection_snapshot_validates_each_list_once_and_rejects_invalid_edits(isolated, monkeypatch):
    provider = nps_catalog.PROVIDER
    _, _, rows = nps_catalog.parse_page(response(1, 3), 1, 3)
    revision = item_catalog.replace(provider, rows)
    revision = item_catalog.select(provider, revision, [rows[0]["id"]], True)
    original = item_catalog.validate_item
    checked = []
    def track(item):
        checked.append(item["id"])
        return original(item)
    monkeypatch.setattr(item_catalog, "validate_item", track)
    actual, selected, current, retained = item_catalog.selection_state(provider)
    assert actual == revision
    assert list(selected) == [rows[0]["id"]]
    assert len(current) == 3 and not retained
    assert len(checked) == 4
    path = item_catalog._path(provider)
    state = json.loads(path.read_bytes())
    state["selected"][0]["title"] = "Invalid\ntext"
    path.write_text(json.dumps(state))
    with pytest.raises(ValueError):
        item_catalog.selection_state(provider)


def test_reviewed_snapshot_reuses_only_identical_safe_bytes(isolated, monkeypatch):
    import os
    from unittest.mock import Mock

    provider = nps_catalog.PROVIDER
    _, _, rows = nps_catalog.parse_page(response(1, 3), 1, 3)
    revision = item_catalog.replace(provider, rows)
    item_catalog.select(provider, revision, [rows[0]["id"]], True)
    item_catalog._reviewed_snapshot.cache_clear()
    decode = Mock(wraps=item_catalog._decode_snapshot)
    monkeypatch.setattr(item_catalog, "_decode_snapshot", decode)
    first = item_catalog.reviewed_selection(provider)
    first[rows[0]["id"]]["title"] = "mutated caller copy"
    assert item_catalog.reviewed_selection(provider)[rows[0]["id"]]["title"] == rows[0]["title"]
    assert decode.call_count == 1
    path = item_catalog._path(provider)
    original = path.read_bytes()
    state = json.loads(original)
    state["selected"][0]["title"] = "Changed"
    path.write_text(json.dumps(state))
    assert item_catalog.reviewed_selection(provider)[rows[0]["id"]]["title"] == "Changed"
    assert decode.call_count == 2
    path.chmod(0o666)
    with pytest.raises(ValueError):
        item_catalog.reviewed_selection(provider)
    path.chmod(0o600)
    path.write_bytes(b"not json")
    with pytest.raises(ValueError):
        item_catalog.reviewed_selection(provider)
    path.unlink()
    assert item_catalog.reviewed_selection(provider) == {}
    item_catalog._reviewed_snapshot.cache_clear()
