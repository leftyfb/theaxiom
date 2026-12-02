"""Offline integration fixtures for independently configured food sources."""
import gzip
import io
import json
import zipfile

from theaxiom import catalog_store, source_catalog, structured_index, structured_source


IDS = ("open-food-facts", "usda-fooddata-central")


def profiles():
    return {row["source_id"]: row for row in source_catalog.builtin_sources()
            if row["source_id"] in IDS}


def test_independent_opt_in_profiles_and_artwork(tmp_path):
    declared = profiles()
    assert set(declared) == set(IDS)
    assert declared[IDS[0]]["icon_png"] != declared[IDS[1]]["icon_png"]
    store = catalog_store.CatalogStore(tmp_path / "sources.json")
    state = store.get()
    records = {row["source_id"]: row for row in state["sources"]}
    for sid in IDS:
        row = records[sid]
        config = row["configuration"]
        assert row["profile"]["icon_png"] == declared[sid]["icon_png"]
        assert config["format"] == "csv"
        assert config["update_policy"] == ("notify" if sid == IDS[0] else "disabled")
        assert config["update_method"] == ("head" if sid == IDS[0] else "manual")
        assert config["source_url"].startswith("https://")
        assert not config.get("sha256") and not config.get("expected_size_bytes")
        assert structured_source.indexed_projection(config)
    assert "ODbL" in records[IDS[0]]["configuration"]["license"]
    assert "USDA" in records[IDS[1]]["configuration"]["license"]


def test_existing_install_migration_preserves_operator_changes(tmp_path):
    path = tmp_path / "sources.json"
    store = catalog_store.CatalogStore(path)
    state = store.get()
    raw = json.loads(path.read_text())
    raw["sources"] = [r for r in raw["sources"] if r["source_id"] not in IDS]
    known = {record["source_id"] for record in raw["sources"]}
    for group in raw["groups"]:
        group["source_ids"] = [sid for sid in group["source_ids"] if sid in known]
    raw["seed_version"] = 7
    existing = next(r for r in raw["sources"] if r["source_id"] == "hearham")
    existing["profile"]["title"] = "Local repeaters"
    path.write_text(json.dumps(raw))
    migrated = store.get()
    updated = {r["source_id"]: r for r in migrated["sources"]}
    assert all(sid in updated for sid in IDS)
    assert updated["hearham"]["profile"]["title"] == "Local repeaters"
    assert migrated["seed_version"] if "seed_version" in migrated else True
    revision = migrated["revision"]
    removed = store.mutate("remove", IDS[0], {}, revision)
    assert IDS[0] not in {r["source_id"] for r in store.get()["sources"]}
    assert removed["revision"] == revision + 1


def test_open_food_facts_gzip_index_is_offline_searchable(tmp_path):
    setup = profiles()[IDS[0]]["setup"]
    projection = structured_source.indexed_projection(setup)
    raw = ("code\tproduct_name\tbrands\tingredients_text\tcategories\n"
           "00123\tApple juice\tExample\tWater, apple\tJuices\n"
           "00987\tBread\tExample\tWheat flour, water\tBreads\n").encode()
    destination = tmp_path / "off.sqlite"
    assert structured_index.build_index(io.BytesIO(gzip.compress(raw)), destination, **projection) == 2
    with structured_index.open_index(destination) as db:
        assert structured_index.page(db, "wheat")[0][0][1][1] == "Bread"
        assert structured_index.page(db, "Juices")[0][0][1][0] == "00123"
        assert structured_index.record(db, 2)[0] == "00987"


def test_usda_nested_zip_food_nutrient_relationships(tmp_path):
    setup = profiles()[IDS[1]]["setup"]
    projection = structured_source.indexed_projection(setup)
    payload = io.BytesIO()
    folder = "FoodData_Central_csv_2026-10-29/"
    with zipfile.ZipFile(payload, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(folder + "food.csv",
            "fdc_id,description,data_type,publication_date\n"
            "101,Apples,foundation_food,2026-10-29\n"
            "102,Bread,branded_food,2026-10-29\n")
        archive.writestr(folder + "food_nutrient.csv",
            "fdc_id,nutrient_id,amount\n101,1008,54\n102,1008,240\n")
        archive.writestr(folder + "nutrient.csv",
            "id,name,unit_name\n1008,Energy,KCAL\n")
    destination = tmp_path / "usda.sqlite"
    assert structured_index.build_index(payload, destination, **projection) == 2
    with structured_index.open_index(destination) as db:
        assert structured_index.page(db, "apples")[0][0][1][1] == "Apples"
        assert structured_index.related(db, 1, 0)[0][0] == (
            ("101", "1008", "54"), ("1008", "Energy", "KCAL"))
