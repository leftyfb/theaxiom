"""Rights evidence is separate from publication and follows the actual icon."""
from copy import deepcopy

import pytest

from theaxiom import catalog_store, source_catalog, source_rights


def row(state, sid):
    return next(item for item in state["sources"] if item["source_id"] == sid)


def test_packaged_evidence_and_shared_marks(tmp_path):
    store = catalog_store.CatalogStore(tmp_path / "catalog.json")
    state = store.get()
    first = source_rights.describe(row(state, "usda-preservation"))
    second = source_rights.describe(row(state, "usda-canning-fruit"))
    assert first["artwork_sha256"] == second["artwork_sha256"]
    assert first["values"]["artwork_license"] == second["values"]["artwork_license"]
    assert first["values"]["permission_status"] == "unknown"
    assert set(first["values"]) == set(source_rights.LABELS)
    assert source_rights.describe(row(state, "wikipedia-en"))["values"]["artwork_license_url"] == "https://creativecommons.org/licenses/by-sa/3.0/"
    assert first["values"]["content_license"] == row(state, "usda-preservation")["configuration"]["license"]
    assert source_rights.describe(row(state, "red-cross"))["values"]["permission_status"] == "not_applicable"
    assert source_rights.describe(row(state, "linux-docs"))["values"]["permission_status"] == "conditional"
    assert source_rights.describe(row(state, "openstreetmap"))["values"]["permission_status"] == "conditional"
    assert source_rights.describe(row(state, "kolibri"))["values"]["permission_status"] == "not_applicable"


def test_private_metadata_round_trip_and_artwork_change(tmp_path):
    path = tmp_path / "catalog.json"
    store = catalog_store.CatalogStore(path)
    state = store.get()
    sid = "wikipedia-en"
    before = deepcopy(row(state, sid))
    rights = source_rights.describe(before)
    payload = {"artwork_sha256": rights["artwork_sha256"], "values": {
        "permission_status": "pending", "artwork_restrictions": "Awaiting publisher response",
        "content_attribution": "Keep contributor attribution"}}
    result = store.set_license_permissions(sid, state["revision"], payload)
    assert result["rights"]["values"]["permission_status"] == "pending"
    restarted = catalog_store.CatalogStore(path)
    state = restarted.get()
    record = row(state, sid)
    assert record["configuration"] == before["configuration"]
    assert record["profile"][source_rights.FIELD] == payload
    with pytest.raises(catalog_store.RevisionConflict):
        restarted.set_license_permissions(sid, state["revision"] - 1, payload)
    state = restarted.mutate("edit", sid, {"edition": "new edition"}, state["revision"])
    assert source_rights.describe(row(state, sid))["values"]["permission_status"] == "pending"
    state = restarted.mutate("edit", sid, {"icon_png": source_catalog.source_defaults()["red-cross"]["icon_png"]}, state["revision"])
    changed = source_rights.describe(row(state, sid))
    assert changed["artwork_changed"]
    assert changed["values"]["permission_status"] == "not_applicable"
    assert changed["values"]["content_attribution"] == "Keep contributor attribution"
    with pytest.raises(catalog_store.RevisionConflict):
        restarted.set_license_permissions(sid, state["revision"], payload)


def test_custom_source_unknown_and_invalid_data(tmp_path):
    store = catalog_store.CatalogStore(tmp_path / "catalog.json")
    state = store.get()
    state = store.mutate("add", "private-fixture", {"title": "Private fixture"}, state["revision"])
    record = row(state, "private-fixture")
    rights = source_rights.describe(record)
    assert rights["values"]["content_license"] == ""
    assert rights["values"]["permission_status"] == "not_applicable"
    assert set(rights["values"]) == set(source_rights.LABELS)
    for fields in ({"permission_status": "approved-ish"}, {"artwork_policy_url": "javascript:alert(1)"},
                   {"content_attribution": "x" * 513}, {"extra": "unknown"}, {"outreach_issue": "233"}):
        with pytest.raises(catalog_store.CatalogError):
            store.set_license_permissions("private-fixture", state["revision"],
                {"artwork_sha256": rights["artwork_sha256"], "values": fields})
    assert store.get()["revision"] == state["revision"]
