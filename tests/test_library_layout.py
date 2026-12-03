from theaxiom import library_layout


def fixture():
    sources = [
        {"source_id": "alpha", "name": "Alpha", "entry_path": "/alpha"},
        {"source_id": "zulu", "name": "Zulu", "entry_path": "/zulu"},
    ]
    groups = [
        {"kind": "collections", "group_id": "food", "name": "Food", "source_ids": ["alpha", "hidden"]},
        {"kind": "collections", "group_id": "empty", "name": "Empty", "source_ids": ["hidden"]},
        {"kind": "categories", "group_id": "health", "name": "Health", "source_ids": ["zulu"]},
    ]
    catalog = {
        "sources": [{"source_id": sid} for sid in ("alpha", "zulu", "hidden")],
        "groups": groups,
        "added_at": {"source:alpha": "2026-01-01T00:00:00+00:00",
                     "collections:food": "2026-02-01T00:00:00+00:00"},
        "library_layout": {"source_order": ["zulu", "alpha"], "group_by": "none",
                           "homepage": {"mode": "collections", "modes": {
                               "collections": {"sort": "custom", "standalone": ["alpha", "zulu", "hidden"],
                                               "order": ["source:zulu", "group:food", "source:alpha"]},
                               "sources": {"sort": "custom"}}}},
    }
    return catalog, sources, groups


def test_mixed_homepage_order_and_publication_gate():
    catalog, sources, groups = fixture()
    result = library_layout.tiles(catalog, sources, groups)
    assert [entry["tile_key"] for entry in result] == ["source:zulu", "group:food", "source:alpha"]
    assert result[1]["entry_path"] == "/?collection=food"
    assert result[1]["source_count"] == 1
    assert result[1]["members"] == [sources[0]]
    config = catalog["library_layout"]["homepage"]["modes"]["collections"]
    config["sort"] = "alphabetical"
    assert [entry["name"] for entry in library_layout.tiles(catalog, sources, groups)] == ["Alpha", "Food", "Zulu"]
    config["sort"] = "date-added"
    assert [entry["name"] for entry in library_layout.tiles(catalog, sources, groups)] == ["Food", "Alpha", "Zulu"]


def test_source_mode_uses_global_custom_order_and_existing_layout_defaults():
    catalog, sources, groups = fixture()
    catalog["library_layout"]["homepage"]["mode"] = "sources"
    assert [entry["name"] for entry in library_layout.tiles(catalog, sources, groups)] == ["Zulu", "Alpha"]
    catalog["library_layout"].pop("homepage")
    assert [entry["name"] for entry in library_layout.tiles(catalog, sources, groups)] == ["Zulu", "Alpha"]
    catalog["library_layout"]["group_by"] = "collections"
    assert [entry["name"] for entry in library_layout.tiles(catalog, sources, groups)] == ["Food", "Zulu"]


def test_collection_members_preserve_filtered_membership_order():
    catalog, sources, groups = fixture()
    groups[0]["source_ids"] = ["zulu", "hidden", "alpha"]
    for sort in ("custom", "alphabetical", "date-added"):
        catalog["library_layout"]["homepage"]["modes"]["collections"]["sort"] = sort
        group = next(tile for tile in library_layout.tiles(catalog, sources, groups)
                     if tile["tile_kind"] == "group")
        assert group["members"] == [sources[1], sources[0]]
        assert group["source_count"] == 2
    catalog["library_layout"]["homepage"]["mode"] = "categories"
    group = next(tile for tile in library_layout.tiles(catalog, sources, groups)
                 if tile["tile_kind"] == "group")
    assert "members" not in group
