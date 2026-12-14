"""Regression coverage for persistent source catalog management."""
import json
import os
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from theaxiom import catalog_store, source_catalog


class CatalogStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "config" / "sources.json"
        self.store = catalog_store.CatalogStore(self.path)

    def tearDown(self):
        self.temp.cleanup()

    def test_group_artwork_round_trip_and_reset(self):
        catalog = self.store.get()
        group = next(group for group in catalog["groups"] if group["kind"] == "collections")
        icon = source_catalog.WIKIPEDIA_SOURCE["icon_png"]
        scope = group["kind"], group["group_id"]
        with self.assertRaises(catalog_store.CatalogError):
            self.store.mutate_group("set-icon", *scope, catalog["revision"], icon_png="invalid")
        saved = self.store.mutate_group("set-icon", *scope, catalog["revision"], icon_png=icon)
        with self.assertRaises(catalog_store.RevisionConflict):
            self.store.mutate_group("set-icon", *scope, catalog["revision"], icon_png="")
        loaded = catalog_store.CatalogStore(self.path).get()
        row = next(row for row in loaded["groups"] if (row["kind"], row["group_id"]) == scope)
        self.assertEqual(row["icon_png"], icon)
        self.assertEqual(row["source_ids"], group["source_ids"])
        reset = self.store.mutate_group("set-icon", *scope, saved["revision"], icon_png="")
        self.assertIn(group, reset["groups"])

    def test_seeds_once_and_preserves_empty_catalog(self):
        initial = current = self.store.get()
        self.assertEqual(initial["revision"], 0)
        self.assertEqual([s["source_id"] for s in initial["sources"]],
                         [s["source_id"] for s in source_catalog.builtin_sources()])
        before = self.path.read_bytes()
        with mock.patch.object(source_catalog, "builtin_sources", side_effect=AssertionError("reseed")):
            self.assertEqual(catalog_store.CatalogStore(self.path).get(), initial)
            self.assertEqual(self.path.read_bytes(), before)
            for source in initial["sources"]:
                current = self.store.mutate("remove", source["source_id"], {}, current["revision"])
            self.assertEqual(json.loads(self.path.read_bytes())["sources"], [])
            self.assertEqual(catalog_store.CatalogStore(self.path).get(), current)

    def test_custom_source_crud_persists_across_store_restart(self):
        initial = self.store.get()
        saved = self.store.mutate("add", "my-reference", {
            "title": "My Reference", "description": "local candidate",
            "source_url": "https://example.org/reference.pdf", "publisher": "Example",
            "edition": "2026 edition", "language": "en", "expected_size_bytes": "12345",
            "sha256": "a" * 64, "provenance": "Verified from publisher catalog",
            "license": "CC BY 4.0",
        }, initial["revision"])
        self.assertEqual(saved["revision"], 1)
        source = next(x for x in saved["sources"] if x["source_id"] == "my-reference")
        self.assertEqual(source.keys(), {"source_id", "profile", "configuration"})
        self.assertEqual(source["configuration"]["expected_size_bytes"], "12345")
        self.assertEqual(source["configuration"]["sha256"], "a" * 64)
        self.assertTrue(self.path.exists())
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o600)

        restarted = catalog_store.CatalogStore(self.path)
        loaded = restarted.get()
        self.assertIn("my-reference", [x["source_id"] for x in loaded["sources"]])
        edited = restarted.mutate("edit", "my-reference", {"title": "Updated"}, loaded["revision"])
        self.assertEqual(next(x for x in edited["sources"] if x["source_id"] == "my-reference")["profile"]["title"], "Updated")
        removed = restarted.mutate("remove", "my-reference", {}, edited["revision"])
        self.assertNotIn("my-reference", [x["source_id"] for x in removed["sources"]])

    def test_title_only_custom_zim_edit_preserves_identity_and_organization(self):
        sid = "wikipedia-english-all-maxi-2026-08"
        initial = self.store.get()
        state = self.store.mutate("add", sid, {
            "title": "Wikipedia English All Maxi (2026-08)",
            "format": "zim", "edition": "2026-08", "language": "eng",
            "source_url": "https://example.org/wiki_2026-08.zim",
            "sha256": "a" * 64, "expected_size_bytes": "1234",
        }, initial["revision"])
        state = self.store.mutate_group("create-and-assign", "collections", "local-wiki",
                                        state["revision"], name="Local wiki", source_ids=[sid])
        before = next(s for s in state["sources"] if s["source_id"] == sid)
        edited = self.store.mutate("edit", sid, {"title": "Wikipedia"}, state["revision"])
        after = next(s for s in edited["sources"] if s["source_id"] == sid)
        self.assertEqual(after, dict(before, profile=dict(before["profile"], title="Wikipedia")))
        self.assertEqual(edited["groups"], state["groups"])
        self.assertEqual([s["source_id"] for s in edited["sources"]],
                         [s["source_id"] for s in state["sources"]])
        self.assertEqual(catalog_store.CatalogStore(self.path).get(), edited)
        newer = self.store.mutate("edit", sid, {"edition": "2026-11"}, edited["revision"])
        self.assertEqual(next(s for s in newer["sources"] if s["source_id"] == sid)["profile"]["title"],
                         "Wikipedia")

    def test_builtin_metadata_override_is_persistent_and_keeps_stable_id(self):
        initial = self.store.get()
        edited = self.store.mutate("edit", "wikipedia-en", {"title": "Reviewed title", "source_url": "https://example.org/candidate.zim", "sha256": "a" * 64, "license": "Candidate license"}, initial["revision"])
        current = next(s for s in edited["sources"] if s["source_id"] == "wikipedia-en")
        self.assertEqual(current["profile"]["title"], "Reviewed title")
        self.assertEqual(current["source_id"], "wikipedia-en")
        self.assertEqual(current["configuration"]["source_url"], "https://example.org/candidate.zim")
        self.assertEqual(current["configuration"]["sha256"], "a" * 64)
        self.assertEqual(current["configuration"]["license"], "Candidate license")
        restarted = catalog_store.CatalogStore(self.path).get()
        self.assertEqual(next(s for s in restarted["sources"] if s["source_id"] == "wikipedia-en")["profile"]["title"], "Reviewed title")

    def test_preloaded_remove_and_recreate_preserves_installed_content(self):
        content = Path(self.temp.name) / "content" / "wikipedia-en.zim"
        content.parent.mkdir()
        content.write_bytes(b"installed reference")
        current = self.store.get()
        original = next(s for s in current["sources"] if s["source_id"] == "wikipedia-en")
        record = next(s for s in json.loads(self.path.read_bytes())["sources"]
                      if s["source_id"] == "wikipedia-en")
        result = self.store.mutate("remove", "wikipedia-en", {}, current["revision"])
        self.assertNotIn("wikipedia-en", [x["source_id"] for x in result["sources"]])
        self.assertEqual(content.read_bytes(), b"installed reference")
        state = json.loads(self.path.read_text())
        self.assertNotIn("tombstones", state)
        self.assertEqual(state["schema_version"], catalog_store.SCHEMA_VERSION)
        restarted = catalog_store.CatalogStore(self.path)
        self.assertEqual(restarted.get(), result)
        fields = record["profile"] | record["configuration"]
        readded = restarted.mutate("add", "wikipedia-en", fields, result["revision"])
        self.assertEqual(next(s for s in readded["sources"] if s["source_id"] == "wikipedia-en"), original)
        self.assertEqual(content.read_bytes(), b"installed reference")

    def test_candidate_configuration_is_origin_independent(self):
        config = {"format": "zim", "source_url": "https://example.org/candidate.zim",
                  "sha256": "b" * 64, "expected_size_bytes": "1234", "license": "Candidate license"}
        edited = self.store.mutate("edit", "wikipedia-en", config, self.store.get()["revision"])
        added = self.store.mutate("add", "manual", {"title": "Manual", **config}, edited["revision"])
        records = {s["source_id"]: s for s in json.loads(self.path.read_bytes())["sources"]}
        for sid in ("wikipedia-en", "manual"):
            self.assertEqual({key: records[sid]["configuration"][key] for key in config}, config)
            self.assertFalse(config.keys() & records[sid]["profile"].keys())
            self.assertNotIn("seeded", records[sid])
        sources = {s["source_id"]: s for s in added["sources"]}
        wiki, manual = sources["wikipedia-en"], sources["manual"]
        self.assertEqual({key: wiki["configuration"][key] for key in config}, manual["configuration"])
        self.assertEqual(wiki.keys(), manual.keys())

    def test_revision_conflict_does_not_overwrite(self):
        revision = self.store.get()["revision"]
        self.store.mutate("add", "one", {"title": "One"}, revision)
        before = self.path.read_bytes()
        with self.assertRaises(catalog_store.RevisionConflict):
            self.store.mutate("add", "two", {"title": "Two"}, revision)
        self.assertEqual(self.path.read_bytes(), before)

    def test_busy_source_rejects_mutation(self):
        with self.assertRaisesRegex(catalog_store.CatalogError, "active or unresolved"):
            self.store.mutate("add", "busy", {"title": "Busy"}, 0, busy=True)
        self.assertFalse(self.path.exists())

    def test_concurrent_validation_and_revision_conflict(self):
        barrier = threading.Barrier(3, timeout=10)

        def add(sid, fields):
            store = catalog_store.CatalogStore(self.path)
            revision = store.get()["revision"]
            barrier.wait()
            try:
                store.mutate("add", sid, fields, revision)
            except catalog_store.RevisionConflict:
                return "conflict"
            except catalog_store.CatalogError:
                return "invalid"
            return "saved"

        with ThreadPoolExecutor(max_workers=3) as pool:
            calls = [pool.submit(add, sid, fields) for sid, fields in [
                ("one", {"title": "One"}), ("two", {"title": "Two"}),
                ("invalid", {"title": "Invalid", "sha256": "bad"}),
            ]]
            self.assertCountEqual([call.result() for call in calls], ["saved", "conflict", "invalid"])
        saved = self.store.get()
        self.assertEqual(saved["revision"], 1)
        ids = {s["source_id"] for s in saved["sources"]}
        self.assertEqual(len(ids & {"one", "two"}), 1)
        self.assertNotIn("invalid", ids)

    def test_v1_conversion_preserves_edits_deletions_and_revision(self):
        self.path.parent.mkdir()
        state = {"schema_version": 1, "revision": 7, "updated_at": "2026-10-01T12:00:00+00:00",
                 "custom": {"manual": {"title": "Manual", "sha256": "a" * 64}},
                 "overrides": {"wikipedia-en": {"title": "Edited", "sha256": "a" * 64},
                               "wikivoyage": {"title": "Deleted"}},
                 "tombstones": ["wikivoyage"]}
        self.path.write_text(json.dumps(state))
        before = self.path.read_bytes()
        with self.assertRaises(catalog_store.RevisionConflict):
            self.store.mutate("edit", "manual", {"title": "Stale"}, 6)
        self.assertEqual(self.path.read_bytes(), before)
        snapshot = self.store.get()
        self.assertEqual(snapshot["revision"], 7)
        self.assertEqual(snapshot["updated_at"], state["updated_at"])
        converted = self.path.read_bytes()
        self.assertEqual(set(json.loads(converted)), {"schema_version", "revision", "updated_at", "sources", "groups", "starter_groups_initialized", "seed_version"})
        sources = {s["source_id"]: s for s in snapshot["sources"]}
        self.assertNotIn("wikivoyage", sources)
        self.assertEqual(sources["wikipedia-en"]["profile"]["title"], "Edited")
        for sid in ("wikipedia-en", "manual"):
            self.assertEqual(sources[sid]["configuration"]["sha256"], "a" * 64)
        self.assertEqual(catalog_store.CatalogStore(self.path).get(), snapshot)
        self.assertEqual(self.path.read_bytes(), converted)

    def test_converts_unfinished_v2_without_trusting_saved_artifact_metadata(self):
        self.path.parent.mkdir()
        profile = next(s for s in source_catalog.builtin_sources() if s["source_id"] == "wikipedia-en")
        sid = profile.pop("source_id")
        record = {"source_id": sid, "profile": profile, "seeded": True, "configuration": {},
                  "candidate": {"sha256": "d" * 64}}
        state = {"schema_version": 2, "revision": 4, "updated_at": None, "sources": [record]}
        for invalid in [record | {"seeded": 1}, record | {"configuration": {"unexpected": True}},
                        record | {"profile": profile | {"bytes": 1}},
                        record | {"candidate": {"sha256": "invalid"}}]:
            with self.subTest(invalid=invalid):
                before = json.dumps(state | {"sources": [invalid]}).encode()
                self.path.write_bytes(before)
                with self.assertRaises(catalog_store.CatalogError):
                    self.store.get()
                self.assertEqual(self.path.read_bytes(), before)
        self.path.write_text(json.dumps(state))
        snapshot = self.store.get()
        self.assertEqual(snapshot["revision"], 4)
        source, = snapshot["sources"]
        self.assertEqual(source["configuration"]["sha256"], "d" * 64)
        converted, = json.loads(self.path.read_bytes())["sources"]
        self.assertEqual(converted["configuration"]["sha256"], "d" * 64)
        self.assertEqual(set(converted), {"source_id", "profile", "configuration"})

    def test_invalid_v1_is_not_replaced_even_if_bad_data_would_be_dropped(self):
        self.path.parent.mkdir()
        valid = {"schema_version": 1, "revision": 6, "updated_at": None,
                 "custom": {}, "overrides": {}, "tombstones": []}
        for changes in [
            {"schema_version": True}, {"schema_version": 1.0}, {"revision": -1},
            {"updated_at": []}, {"unexpected": True}, {"custom": []},
            {"custom": {"manual": {"description": "missing title"}}},
            {"custom": {"wikipedia-en": {"title": "Collision"}}},
            {"overrides": {"unknown": {"title": "Would be dropped"}}},
            {"overrides": {"wikivoyage": {"sha256": "bad"}}, "tombstones": ["wikivoyage"]},
            {"tombstones": ["unknown"]}, {"tombstones": [[]]},
            {"tombstones": ["wikivoyage", "wikivoyage"]},
        ]:
            with self.subTest(changes=changes):
                before = json.dumps(valid | changes).encode()
                self.path.write_bytes(before)
                with self.assertRaises(catalog_store.CatalogError):
                    self.store.get()
                self.assertEqual(self.path.read_bytes(), before)

    def test_rejects_invalid_ids_fields_urls_and_unknown_operations(self):
        for sid, fields, operation in [
            ("../bad", {"title": "Bad"}, "add"),
            ("good", {"title": "Bad", "unexpected": "x"}, "add"),
            ("good", {"title": "Bad", "source_url": "file:///etc/passwd"}, "add"),
            ("good", {"title": "Bad", "source_url": "https://user:pass@example.org/x"}, "add"),
            ("good", {"title": "Bad", "source_url": "https://example.org/../secret"}, "add"),
            ("good", {"source_url": "https://example.org/guide"}, "add"),
            ("good", {"title": "Bad", "expected_size_bytes": "0"}, "add"),
            ("good", {"title": "Bad", "expected_size_bytes": "1e9"}, "add"),
            ("good", {"title": "Bad", "sha256": "deadbeef"}, "add"),
            ("good", {"title": "Bad"}, "execute"),
        ]:
            with self.subTest(sid=sid, fields=fields, operation=operation):
                with self.assertRaises(catalog_store.CatalogError):
                    self.store.mutate(operation, sid, fields, 0)
        self.assertFalse(self.path.exists())

    def test_corrupt_catalog_fails_closed_without_replacement(self):
        self.path.parent.mkdir(parents=True)
        malformed_states = [
            "not-json",
            json.dumps({"schema_version": True, "revision": 0, "sources": []}),
            json.dumps({"schema_version": 2, "revision": 0, "sources": [{"source_id": "../bad"}]}),
            '{"schema_version":2,"revision":1,"revision":0,"updated_at":null,"sources":[]}',
        ]
        valid = {"source_id": "test", "profile": {"title": "Test"}, "configuration": {"format": "zim"}}
        malformed_states.extend(json.dumps({"schema_version": 2, "revision": 0, "updated_at": None,
                                            "sources": sources}) for sources in [
            [valid, valid], [valid | {"profile": {}}], [valid | {"profile": {"title": "\ud800"}}],
            [valid | {"configuration": {}}], [valid | {"configuration": {"format": []}}],
            [valid | {"configuration": {"format": "zim", "source_url": "file:///tmp/test.zim"}}],
            [valid | {"profile": {"title": "Test", "bytes": 123}}],
            [valid | {"artifact": {"sha256": "a" * 64}}],
        ])
        for malformed in malformed_states:
            with self.subTest(state=malformed):
                self.path.write_text(malformed)
                with self.assertRaises(catalog_store.CatalogError):
                    self.store.get()
                self.assertEqual(self.path.read_text(), malformed)
                with self.assertRaises(catalog_store.CatalogError):
                    self.store.mutate("add", "other", {"title": "Other"}, 0)
                self.assertEqual(self.path.read_text(), malformed)

    def test_group_memberships_and_restart(self):
        state = self.store.get()
        state = self.store.mutate("add", "manual", {"title": "Manual"}, state["revision"])
        original = state["sources"]
        for kind in ("categories", "collections", "tags"):
            state = self.store.mutate_group("create", kind, "reference", state["revision"], name="Reference")
            state = self.store.mutate_group("add-members", kind, "reference", state["revision"],
                                            source_ids=["manual", "wikipedia-en"])
        self.assertEqual(state["sources"], original)
        self.assertEqual(catalog_store.CatalogStore(self.path).get(), state)
        state = self.store.mutate_group("rename", "categories", "reference", state["revision"], name="Guides")
        state = self.store.mutate_group("remove-members", "tags", "reference", state["revision"], source_ids=["manual"])
        state = self.store.mutate_group("delete", "collections", "reference", state["revision"])
        self.assertEqual(state["sources"], original)
        self.assertEqual(next(g for g in state["groups"] if g["kind"] == "categories" and g["group_id"] == "reference")["name"], "Guides")
        self.assertEqual(next(g for g in state["groups"] if g["kind"] == "categories" and g["group_id"] == "reference")["source_ids"], ["manual", "wikipedia-en"])
        self.assertEqual(next(g for g in state["groups"] if g["kind"] == "tags" and g["group_id"] == "reference")["source_ids"], ["wikipedia-en"])
        state = self.store.mutate("remove", "manual", {}, state["revision"])
        self.assertTrue(all("manual" not in g["source_ids"] for g in state["groups"]))

    def test_group_custom_order_survives_membership_edits_and_restart(self):
        state = self.store.get()
        for sid in ("manual", "guide"):
            state = self.store.mutate("add", sid, {"title": sid}, state["revision"])
        for kind in ("categories", "collections", "tags"):
            state = self.store.mutate_group("create", kind, "ordered", state["revision"], name="Ordered")
            state = self.store.mutate_group("add-members", kind, "ordered", state["revision"],
                                            source_ids=["manual", "wikipedia-en"])
            state = self.store.mutate_group("reorder-members", kind, "ordered", state["revision"],
                                            source_ids=["wikipedia-en", "manual"])
            before = self.path.read_bytes()
            for bad in (["manual"], ["wikipedia-en", "guide"], ["manual", "manual"]):
                with self.assertRaises(catalog_store.CatalogError):
                    self.store.mutate_group("reorder-members", kind, "ordered", state["revision"], source_ids=bad)
                self.assertEqual(self.path.read_bytes(), before)
            state = self.store.mutate_group("bulk-add", kind, "bulk", state["revision"],
                                            source_ids=["guide"], group_ids=["ordered"])
            group = next(g for g in state["groups"] if g["kind"] == kind and g["group_id"] == "ordered")
            self.assertEqual(group["source_ids"], ["wikipedia-en", "manual", "guide"])
            state = self.store.mutate_group("remove-members", kind, "ordered", state["revision"],
                                            source_ids=["manual"])
            group = next(g for g in state["groups"] if g["kind"] == kind and g["group_id"] == "ordered")
            self.assertEqual(group["source_ids"], ["wikipedia-en", "guide"])
        self.assertEqual(catalog_store.CatalogStore(self.path).get(), state)

    def test_create_and_assign_is_atomic(self):
        state = self.store.get()
        before = self.path.read_bytes()
        with self.assertRaises(catalog_store.CatalogError):
            self.store.mutate_group("create-and-assign", "collections", "new", state["revision"],
                                    name="New collection", source_ids=["unknown"])
        self.assertEqual(self.path.read_bytes(), before)
        state = self.store.mutate_group("create-and-assign", "collections", "new", state["revision"],
                                        name="New collection", source_ids=["wikipedia-en"])
        group = next(g for g in state["groups"] if g["kind"] == "collections" and g["group_id"] == "new")
        self.assertEqual(group["source_ids"], ["wikipedia-en"])
        self.assertIn("collections:new", state["added_at"])

    def test_mixed_layout_validation_and_deletion_cleanup(self):
        state = self.store.get()
        state = self.store.mutate("add", "manual", {"title": "Manual"}, state["revision"])
        state = self.store.mutate_group("create-and-assign", "collections", "food", state["revision"],
                                        name="Food", source_ids=["manual"])
        layout = {"source_order": ["manual", "wikipedia-en"], "group_by": "none",
                  "homepage": {"mode": "collections", "modes": {
                      "sources": {"sort": "date-added"},
                      "collections": {"sort": "custom", "standalone": ["manual", "wikipedia-en"],
                                      "order": ["group:food", "source:manual", "source:wikipedia-en"]}}}}
        state = self.store.set_library_layout(state["revision"], layout)
        self.assertEqual(catalog_store.CatalogStore(self.path).get()["library_layout"], layout)
        self.assertIn("source:manual", state["added_at"])
        self.assertIn("collections:food", state["added_at"])
        before = self.path.read_bytes()
        invalid = json.loads(json.dumps(layout))
        invalid["homepage"]["modes"]["collections"]["order"].append("group:unknown")
        with self.assertRaises(catalog_store.CatalogError):
            self.store.set_library_layout(state["revision"], invalid)
        self.assertEqual(self.path.read_bytes(), before)
        state = self.store.mutate_group("delete", "collections", "food", state["revision"])
        self.assertNotIn("collections:food", state["added_at"])
        self.assertNotIn("group:food", state["library_layout"]["homepage"]["modes"]["collections"]["order"])
        state = self.store.mutate("remove", "manual", {}, state["revision"])
        self.assertNotIn("source:manual", state["added_at"])
        self.assertEqual(state["library_layout"]["source_order"], ["wikipedia-en"])
        config = state["library_layout"]["homepage"]["modes"]["collections"]
        self.assertEqual(config["standalone"], ["wikipedia-en"])
        self.assertEqual(config["order"], ["source:wikipedia-en"])

    def test_default_groups_seed_fresh_and_never_automatically_reseed_deleted_group(self):
        initial = self.store.get()
        state = initial
        self.assertEqual(len(state["groups"]), 14 + 63 + 10)
        groups = {(g["kind"], g["group_id"]): g["source_ids"] for g in state["groups"]}
        self.assertEqual(groups["collections", "food-preservation-safety"],
                         ["usda-canning-introduction","usda-preservation","usda-canning-fruit","usda-canning-tomatoes","usda-canning-vegetables","usda-canning-meat","usda-canning-pickles","usda-canning-jams","nchfp-freezing","nchfp-drying","food-safety-cold-storage","food-safety-power-outage","usda-fooddata-central"])
        self.assertEqual(groups["collections", "maps"], ["openstreetmap-world", "openstreetmap", "nps-maps"])
        self.assertEqual(groups["collections", "wiki-library"], ["wikibooks","wikisource","wiktionary","wikivoyage","wikiquote","wikiversity","wikimedia-commons","linux-docs","mdwiki"])
        self.assertEqual(groups["categories", "communications"], ["amateur-radio", "hearham"])
        self.assertNotIn(("categories", "arts-crafts"), groups)
        self.assertNotIn(("tags", "crochet"), groups)
        self.assertTrue(all("wikipedia-en" not in ids and "gutenberg" not in ids
                            for (kind, _), ids in groups.items() if kind == "collections"))
        known = {record["source_id"] for record in state["sources"]}
        self.assertTrue(all(set(ids) <= known for ids in groups.values()))
        self.assertEqual(state["sources"], initial["sources"])
        state = self.store.mutate_group("delete", "categories", "communications", state["revision"])
        with self.assertRaises(catalog_store.CatalogError):
            self.store.mutate_group("initialize-categories", "categories", "defaults", state["revision"])
        self.assertEqual(self.store.get(), state)

    def test_existing_initialized_catalog_is_not_reorganized(self):
        self.store.get()
        saved = json.loads(self.path.read_bytes())
        saved["groups"] = [{"kind": "collections", "group_id": "custom", "name": "Custom",
                            "source_ids": ["wikipedia-en"]}]
        self.path.write_text(json.dumps(saved))
        before = self.path.read_bytes()
        self.assertEqual(self.store.get()["groups"], saved["groups"])
        self.assertEqual(self.path.read_bytes(), before)

    def test_merge_defaults_preserves_custom_groups_and_assignments(self):
        state = self.store.get()
        state = self.store.mutate_group("delete", "categories", "communications", state["revision"])
        state = self.store.mutate_group("rename", "tags", "winter", state["revision"], name="Cold season")
        state = self.store.mutate_group("add-members", "tags", "winter", state["revision"], source_ids=["wikipedia-en"])
        state = self.store.mutate_group("merge-defaults", "categories", "defaults", state["revision"])
        self.assertEqual(next(g["source_ids"] for g in state["groups"]
                              if g["kind"] == "categories" and g["group_id"] == "communications"),
                         ["amateur-radio", "hearham"])
        winter = next(g for g in state["groups"] if g["kind"] == "tags" and g["group_id"] == "winter")
        self.assertEqual(winter["name"], "Cold season")
        self.assertEqual(winter["source_ids"], ["wikipedia-en"])
        again = self.store.mutate_group("merge-defaults", "categories", "defaults", state["revision"])
        self.assertEqual(again["groups"], state["groups"])

    def test_existing_catalog_get_seeds_once_and_preserves_custom_memberships(self):
        original = self.store.get()
        saved = json.loads(self.path.read_bytes())
        saved.pop("starter_groups_initialized")
        saved["groups"] = [{"kind": "tags", "group_id": "winter", "name": "Cold season",
                            "source_ids": ["wikipedia-en"]}]
        self.path.write_text(json.dumps(saved))
        initialized = self.store.get()
        self.assertEqual(initialized["sources"], original["sources"])
        self.assertEqual(len(initialized["groups"]), 14 + 63 + 10)
        self.assertTrue(all(not g["source_ids"] for g in initialized["groups"] if g["group_id"] != "winter"))
        winter = next(g for g in initialized["groups"] if g["group_id"] == "winter")
        self.assertEqual(winter["name"], "Cold season")
        self.assertEqual(winter["source_ids"], ["wikipedia-en"])
        self.assertTrue(json.loads(self.path.read_bytes())["starter_groups_initialized"])
        removed = self.store.mutate_group("delete", "categories", "communications", initialized["revision"])
        self.assertEqual(catalog_store.CatalogStore(self.path).get(), removed)

    def test_invalid_group_mutations_do_not_change_catalog(self):
        state = self.store.mutate_group("create", "tags", "one", self.store.get()["revision"], name="One")
        before = self.path.read_bytes()
        for operation, kind, gid, kwargs in [
            ("create", "tags", "two", {"name": "ONE"}),
            ("create", "bad", "two", {"name": "Two"}),
            ("add-members", "tags", "one", {"source_ids": ["unknown"]}),
            ("add-members", "tags", "one", {"source_ids": ["wikipedia-en", "wikipedia-en"]}),
            ("delete", "tags", "one", {"source_ids": []}),
        ]:
            with self.subTest(operation=operation, kwargs=kwargs):
                with self.assertRaises(catalog_store.CatalogError):
                    self.store.mutate_group(operation, kind, gid, state["revision"], **kwargs)
                self.assertEqual(self.path.read_bytes(), before)
        with self.assertRaises(catalog_store.RevisionConflict):
            self.store.mutate_group("delete", "tags", "one", state["revision"] - 1)
        self.assertEqual(self.path.read_bytes(), before)

    def test_versioned_seed_catalog_is_only_imported_on_fresh_install(self):
        manifest = source_catalog.seed_catalog_manifest()
        self.assertEqual(manifest["version"], source_catalog.SEED_CATALOG_VERSION)
        self.assertIsInstance(manifest["version"], int)
        self.assertGreater(manifest["version"], 0)
        self.assertEqual(manifest["sources"], source_catalog.builtin_sources())
        manifest["sources"][0]["title"] = "Modified detached seed"
        self.assertNotEqual(manifest["sources"], source_catalog.builtin_sources())

        state = self.store.get()
        state = self.store.mutate("edit", "fema-ready", {"title": "Operator FEMA"}, state["revision"])
        state = self.store.mutate("remove", "wikipedia-en", {}, state["revision"])
        before = self.path.read_bytes()
        upgraded_seeds = [
            {"source_id": "fema-ready", "kind": "zim", "title": "New software default"},
            {"source_id": "new-default", "kind": "pdf", "title": "New suggested PDF"},
        ]
        with mock.patch.object(source_catalog, "builtin_sources", return_value=upgraded_seeds):
            self.assertEqual(self.store.get(), state)
            self.assertEqual(self.path.read_bytes(), before)
        self.assertNotIn("new-default", {item["source_id"] for item in state["sources"]})
        self.assertNotIn("wikipedia-en", {item["source_id"] for item in state["sources"]})

    def test_ready_gov_seed_and_existing_placeholder_never_auto_upgrade(self):
        expected = self.store._seed_record(source_catalog.READY_GOV_SOURCE)
        self.store._initialize_discovery(expected)
        initial = self.store.get()
        self.assertEqual(next(s for s in initial["sources"] if s["source_id"] == "fema-ready"), expected)
        self.assertEqual(expected["configuration"]["format"], "zim")
        self.assertTrue(expected["configuration"]["source_url"].endswith("ready.gov_en_all_2026-10.zim"))
        self.assertNotIn("sha256", expected["configuration"])
        self.assertNotIn("expected_size_bytes", expected["configuration"])
        old = self.store._record("fema-ready", {"title": "FEMA / Ready.gov",
                                              "description": "emergency preparedness library"})
        saved = json.loads(self.path.read_bytes())
        saved["sources"] = [old if row["source_id"] == "fema-ready" else row for row in saved["sources"]]
        saved["groups"][0]["source_ids"] = ["fema-ready"]
        self.path.write_text(json.dumps(saved))
        updated = self.store.get()
        self.assertEqual(updated["revision"], initial["revision"] + 1)
        old["profile"]["icon_png"] = expected["profile"]["icon_png"]
        self.assertEqual(next(s for s in updated["sources"] if s["source_id"] == "fema-ready"), old)
        self.assertEqual(updated["groups"][0]["source_ids"], ["fema-ready"])
        self.assertEqual(self.store.get(), updated)
        removed = self.store.mutate("remove", "fema-ready", {}, updated["revision"])
        self.assertEqual(self.store.get(), removed)

    def test_ready_gov_upgrade_does_not_overwrite_customized_placeholder(self):
        self.store.get()
        saved = json.loads(self.path.read_bytes())
        edited = self.store._record("fema-ready", {"title": "My emergency guide",
                                                 "description": "emergency preparedness library"})
        saved["sources"] = [edited if row["source_id"] == "fema-ready" else row for row in saved["sources"]]
        self.path.write_text(json.dumps(saved))
        result = self.store.get()
        edited["profile"]["icon_png"] = source_catalog.READY_GOV_SOURCE["icon_png"]
        self.assertEqual(next(s for s in result["sources"] if s["source_id"] == "fema-ready"), edited)

    def test_write_failure_preserves_prior_catalog(self):
        first = self.store.mutate("add", "one", {"title": "One"}, 0)
        before = self.path.read_bytes()
        with mock.patch.object(self.store, "_atomic_write", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.store.mutate("edit", "one", {"title": "Changed"}, first["revision"])
        self.assertEqual(self.path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()

def test_periodic_opt_out_migrates_to_disabled_and_policy_controls_checks(tmp_path):
    from theaxiom import update_discovery_config as discovery
    store = catalog_store.CatalogStore(tmp_path / "sources.json")
    rev = store.get()["revision"]
    config = {"format": "zim", "source_url": "https://download.kiwix.org/zim/zimit/example_2026-10.zim",
              "update_method": "kiwix", "update_periodic": "no", "update_policy": "automatic"}
    saved = store.mutate("add", "fixture", {"title": "Fixture", **config}, rev)
    row = next(r for r in saved["sources"] if r["source_id"] == "fixture")
    assert "update_periodic" not in row["configuration"]
    assert row["configuration"]["update_policy"] == "disabled"
    for policy in ("notify", "automatic", "scheduled"):
        updated = row["configuration"] | {"update_policy": policy}
        if policy == "scheduled":
            updated |= {"update_window_start": "01:00", "update_window_end": "02:00"}
        assert discovery.settings(updated)["periodic"]
    assert not discovery.settings(row["configuration"])["periodic"]


def test_hearham_seed_upgrade_preserves_existing_catalog(tmp_path):
    store = catalog_store.CatalogStore(tmp_path / "sources.json")
    store.get()
    saved = json.loads(store.path.read_bytes())
    saved["seed_version"] = 4
    saved["sources"] = [r for r in saved["sources"] if r["source_id"] not in {"hearham", "mdwiki"}]
    known = {record["source_id"] for record in saved["sources"]}
    for group in saved["groups"]:
        group["source_ids"] = [sid for sid in group["source_ids"] if sid in known]
    saved["sources"][0]["profile"]["title"] = "Operator title"
    store.path.write_text(json.dumps(saved))
    upgraded = store.get()
    assert upgraded["revision"] == saved["revision"] + 1
    assert upgraded["sources"][:-2] == saved["sources"]
    assert upgraded["groups"] == saved["groups"]
    assert [row["source_id"] for row in upgraded["sources"][-2:]] == ["hearham", "mdwiki"]
    removed = store.mutate("remove", "hearham", {}, upgraded["revision"])
    assert store.get() == removed
    assert json.loads(store.path.read_bytes())["seed_version"] == source_catalog.SEED_CATALOG_VERSION


def test_mdwiki_seed_upgrade_is_opt_in_and_preserves_operator_changes(tmp_path):
    from theaxiom import update_discovery_config, zim_source

    store = catalog_store.CatalogStore(tmp_path / "sources.json")
    fresh = store.get()
    row = next(r for r in fresh["sources"] if r["source_id"] == "mdwiki")
    config = row["configuration"]
    assert config["format"] == "zim"
    assert zim_source.candidate(config) == (
        "https://lb.download.kiwix.org/zim/other/mdwiki_en_all_maxi_2025-11.zim",
        2302838768, "ee51df7860dbcab8c628aad32cf9972726ab708d784cdaf3e217d596920edf80",
    )
    assert config["update_policy"] == "notify"
    assert update_discovery_config.settings(config)["method"] == "kiwix"
    assert row["profile"]["icon_png"]
    assert "professional medical advice" in row["profile"]["description"]
    assert "CC BY-SA" in config["license"]
    saved = json.loads(store.path.read_bytes())
    saved["seed_version"] = 5
    saved["sources"] = [r for r in saved["sources"] if r["source_id"] != "mdwiki"]
    known = {record["source_id"] for record in saved["sources"]}
    for group in saved["groups"]:
        group["source_ids"] = [sid for sid in group["source_ids"] if sid in known]
    saved["sources"][0]["profile"]["title"] = "Operator custom title"
    store.path.write_text(json.dumps(saved))
    upgraded = store.get()
    assert upgraded["revision"] == saved["revision"] + 1
    assert upgraded["sources"][:-1] == saved["sources"]
    assert upgraded["sources"][-1] == row
    assert upgraded["groups"] == saved["groups"]
    edited = store.mutate("edit", "mdwiki", {"title": "My medical reference"}, upgraded["revision"])
    assert store.get() == edited
    removed = store.mutate("remove", "mdwiki", {}, edited["revision"])
    assert store.get() == removed
    assert json.loads(store.path.read_bytes())["seed_version"] == source_catalog.SEED_CATALOG_VERSION


# Exact placeholder shipped in seed catalog v6 (not a replacement logo).
_LEGACY_MDWIKI_ICON = "iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAAJI0lEQVR4AQEYCef2AAAAAAAAAAAAAAAAAAAAAAAZam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAGWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/wAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAZam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/wAAAAAAAAAAAAAAAAAAAAAAGWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8AAAAAAAAAAAAZam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8AGWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt//////////////////////8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/ABlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf//////////////////////GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/wAZam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3//////////////////////xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8AGWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt//////////////////////8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/ABlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf//////////////////////GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/wAZam3/GWpt/xlqbf8Zam3/GWpt////////////////////////////////////////////////////////////////////////////GWpt/xlqbf8Zam3/GWpt/xlqbf8AGWpt/xlqbf8Zam3/GWpt/xlqbf///////////////////////////////////////////////////////////////////////////xlqbf8Zam3/GWpt/xlqbf8Zam3/ABlqbf8Zam3/GWpt/xlqbf8Zam3///////////////////////////////////////////////////////////////////////////8Zam3/GWpt/xlqbf8Zam3/GWpt/wAZam3/GWpt/xlqbf8Zam3/GWpt////////////////////////////////////////////////////////////////////////////GWpt/xlqbf8Zam3/GWpt/xlqbf8AGWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt//////////////////////8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/ABlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf//////////////////////GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/wAZam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3//////////////////////xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8AGWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt//////////////////////8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/ABlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf//////////////////////GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/wAZam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8AAAAAAAAAAAAZam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/wAAAAAAAAAAAAAAAAAAAAAAGWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAGWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/wAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAABlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8Zam3/GWpt/xlqbf8AAAAAAAAAAAAAAAAAAAAAQoDCDTwkb74AAAAASUVORK5CYII="


def test_versioned_icon_replacement_preserves_operator_settings(tmp_path):
    from hashlib import sha256

    seed = source_catalog.source_defaults()["mdwiki"]
    assert sha256(_LEGACY_MDWIKI_ICON.encode("ascii")).hexdigest() in (
        seed["icon_update"]["previous_sha256"], *seed["icon_update"]["additional_previous_sha256s"]
    )
    assert seed["icon_png"] != _LEGACY_MDWIKI_ICON
    store = catalog_store.CatalogStore(tmp_path / "sources.json")
    store.get()
    saved = json.loads(store.path.read_bytes())
    saved["seed_version"] = 6
    row = next(r for r in saved["sources"] if r["source_id"] == "mdwiki")
    row["profile"]["title"] = "My medical reference"
    row["profile"]["icon_png"] = _LEGACY_MDWIKI_ICON
    row["configuration"]["update_policy"] = "disabled"
    store.path.write_text(json.dumps(saved))
    upgraded = store.get()
    row["profile"]["icon_png"] = seed["icon_png"]
    assert upgraded["sources"] == saved["sources"]
    assert upgraded["groups"] == saved["groups"]
    assert upgraded["revision"] == saved["revision"] + 1
    assert store.get() == upgraded
    assert json.loads(store.path.read_bytes())["seed_version"] == source_catalog.SEED_CATALOG_VERSION


def test_versioned_icon_replacement_preserves_custom_blank_and_deleted_sources(tmp_path):
    for index, choice in enumerate((source_catalog.READY_GOV_SOURCE["icon_png"], "", None)):
        store = catalog_store.CatalogStore(tmp_path / str(index) / "sources.json")
        store.get()
        saved = json.loads(store.path.read_bytes())
        saved["seed_version"] = 6
        if choice is None:
            saved["sources"] = [r for r in saved["sources"] if r["source_id"] != "mdwiki"]
            known = {record["source_id"] for record in saved["sources"]}
            for group in saved["groups"]:
                group["source_ids"] = [sid for sid in group["source_ids"] if sid in known]
        else:
            row = next(r for r in saved["sources"] if r["source_id"] == "mdwiki")
            row["profile"]["icon_png"] = choice
        store.path.write_text(json.dumps(saved))
        upgraded = store.get()
        assert upgraded["sources"] == saved["sources"]
        assert store.get() == upgraded


def test_internet_archive_starter_is_bounded_opt_in_and_preserves_custom_configuration(tmp_path):
    from theaxiom import pdf_source, update_discovery_config

    store = catalog_store.CatalogStore(tmp_path / "sources.json")
    state = store.get()
    sid = "internet-archive"
    row = next(r for r in state["sources"] if r["source_id"] == sid)
    setup = source_catalog.source_defaults()[sid]["setup"]
    pin = pdf_source.pin(sid, row["configuration"])
    assert pin["bytes"] == 3904570
    assert pin["sha256"] == "b3416ab75ff1986947bc28e52045ea2eb81fcc5a3d33c4723c6cafc20fc3d942"
    assert row["configuration"]["publisher_sha1"] == "e7c2380a5222d5c1677924a1e5f804e9ced69f83"
    assert row["configuration"]["license"].startswith("Public domain")
    assert row["profile"]["author"] == setup["author"]
    assert row["profile"]["icon_png"]
    assert update_discovery_config.settings(row["configuration"]) == dict(
        method="head", endpoint=pin["source_url"], periodic=False)
    assert row["configuration"]["update_policy"] == "disabled"
    # An old unconfigured placeholder gets the defaults on an existing install.
    saved = json.loads(store.path.read_bytes())
    old = next(r for r in saved["sources"] if r["source_id"] == sid)
    old["configuration"] = {"format": "unspecified"}
    old["profile"]["title"] = "Internet Archive"
    old["profile"]["description"] = "curated offline reference collections"
    old["profile"].pop("author", None)
    store.path.write_text(json.dumps(saved))
    upgraded = store.get()
    current = next(r for r in upgraded["sources"] if r["source_id"] == sid)
    assert current["configuration"] == row["configuration"]
    assert current["profile"]["title"] == setup["title"]
    assert upgraded["groups"] == saved["groups"]
    custom = store.mutate("edit", sid, {"title": "My archive",
                                        "source_url": "https://example.org/other.pdf",
                                        "update_policy": "notify"}, upgraded["revision"])
    assert next(r for r in store.get()["sources"] if r["source_id"] == sid)["configuration"]["update_policy"] == "notify"
    assert store.get() == custom
    removed = store.mutate("remove", sid, {}, custom["revision"])
    assert store.get() == removed



def test_wikipedia_blank_icon_repair_is_one_time_and_preserves_other_sources(tmp_path):
    for index, choice in enumerate(("", source_catalog.READY_GOV_SOURCE["icon_png"])):
        store = catalog_store.CatalogStore(tmp_path / str(index) / "sources.json")
        store.get()
        saved = json.loads(store.path.read_bytes())
        saved["seed_version"] = 12
        row = next(r for r in saved["sources"] if r["source_id"] == "wikipedia-en")
        row["profile"]["title"] = "My encyclopedia"
        row["profile"]["icon_png"] = choice
        other = next(r for r in saved["sources"] if r["source_id"] == "fema-ready")
        other["profile"]["icon_png"] = ""
        store.path.write_text(json.dumps(saved))
        upgraded = store.get()
        if not choice:
            row["profile"]["icon_png"] = source_catalog.WIKIPEDIA_SOURCE["icon_png"]
        assert upgraded["sources"] == saved["sources"]
        assert upgraded["groups"] == saved["groups"]
        assert upgraded["revision"] == saved["revision"] + 1
        assert store.get() == upgraded
        cleared = store.mutate("edit", "wikipedia-en", {"icon_png": ""}, upgraded["revision"])
        assert store.get() == cleared


def test_all_packaged_artwork_is_persisted_on_fresh_install(tmp_path):
    store = catalog_store.CatalogStore(tmp_path / "sources.json")
    snapshot = store.get()
    defaults = source_catalog.source_defaults()
    for record in snapshot["sources"]:
        assert record["profile"]["icon_png"] == defaults[record["source_id"]]["icon_png"]
    assert json.loads(store.path.read_bytes())["sources"] == snapshot["sources"]


def test_imported_artwork_matches_publisher_not_title_or_generated_id(tmp_path):
    store = catalog_store.CatalogStore(tmp_path / "sources.json")
    state = store.get()
    cases = [
        ("other-wiki-edition", "zim", "https://lb.download.kiwix.org/zim/wikipedia/wikipedia_en_all_maxi_2026-11.zim", "wikipedia-en"),
        ("other-repair-edition", "zim", "https://download.kiwix.org/zim/ifixit/ifixit_en_all_2026-11.zim", "ifixit"),
        ("other-water-pdf", "pdf", source_catalog.source_defaults()["epa-water"]["setup"]["source_url"], "epa-water"),
        ("fake-wikipedia", "zim", "https://example.org/zim/wikipedia/wikipedia_en_all_maxi_2026-11.zim", None),
        ("wrong-variant", "zim", "https://download.kiwix.org/zim/wikipedia/wikipedia_en_all_nopic_2026-11.zim", None),
    ]
    for sid, kind, url, expected in cases:
        state = store.mutate("add", sid, {"title": "Wikipedia", "format": kind, "source_url": url}, state["revision"])
        row = next(r for r in state["sources"] if r["source_id"] == sid)
        if expected:
            assert row["profile"]["icon_png"] == source_catalog.source_defaults()[expected]["icon_png"]
        else:
            assert not row["profile"].get("icon_png")
        assert store.get() == state


def test_existing_generated_wikipedia_id_upgrades_without_changing_other_state(tmp_path):
    store = catalog_store.CatalogStore(tmp_path / "sources.json")
    store.get()
    saved = json.loads(store.path.read_bytes())
    saved["seed_version"] = 13
    sid = "wikipedia-english-all-maxi-2026-08"
    row = next(r for r in saved["sources"] if r["source_id"] == "wikipedia-en")
    row["source_id"] = sid
    row["profile"]["title"] = "Operator title"
    row["profile"]["icon_png"] = ""
    for group in saved["groups"]:
        group["source_ids"] = [sid if member == "wikipedia-en" else member for member in group["source_ids"]]
    store.path.write_text(json.dumps(saved))
    upgraded = store.get()
    row["profile"]["icon_png"] = source_catalog.WIKIPEDIA_SOURCE["icon_png"]
    assert upgraded["sources"] == saved["sources"]
    assert upgraded["groups"] == saved["groups"]
    assert upgraded["revision"] == saved["revision"] + 1
    assert store.get() == upgraded
    assert not any(r["source_id"] == "wikipedia-en" for r in upgraded["sources"])
    custom = source_catalog.READY_GOV_SOURCE["icon_png"]
    edited = store.mutate("edit", sid, {"icon_png": custom}, upgraded["revision"])
    assert store.get() == edited
    cleared = store.mutate("edit", sid, {"icon_png": ""}, edited["revision"])
    assert store.get() == cleared



def test_ready_artwork_upgrade_preserves_import_identity_and_custom_icons(tmp_path):
    from hashlib import sha256

    default = source_catalog.READY_GOV_SOURCE
    assert sha256(default["icon_png"].encode("ascii")).hexdigest() == "976fc3db040cffa1e9f0851525168626053205d4f8a7b6458efd3999006cca90"
    previous = "iVBORw0KGgoAAAANSUhEUgAAAGAAAABgCAYAAADimHc4AAAACXBIWXMAAAsTAAALEwEAmpwYAAAFUklEQVR4nO1dSW9cRRBuAgGxJBBEQCaeLie2EomrJZaTL7EzVWNMCHpM10wkpEiJRBLEFeXAnAjLjRuLuHBkE0hA/gdEEDgAYhEHIMJODlkgg3pmDsbg1zOe16+63/Qn1c3vub76uqvXV6NUQkJCQkJCgJhtLtU042nNeE4bugCGLgNTN9cMXbZ/238GT9l3SPOIDtNZYw8YfBOYrjsD7hQE/waD7820CKR5RQFgPAxMl8YO/AbTBtdqprEizS9o1Bif77XYgoO/vjdoQ89J8wy35RuPwV8nQuoJG7CnXZ/2kXY2T0e0WjMrD8o0tQChmd4pK/jr7C1p3kFgtrlUA8a/BAS4bmdbatKhGU+7UwZ+bceIA8dWdrjeN9eu7wTTeLK3bnCLcFJNOjTjOWfwn3ninpHf22rs0kzf5AuAn6pJh3YH6fBW3w0tOuISV006tMG1vCDZlLLVd/fSUb4Aa2rSAY48Hfr7owckAZIAEw1IPaAEdDrbgJcfA8Yz2uCHwPglGLyoDV0TWIBtGIjpmvUFmM4PfDszY+gR67OqxCrX4CvA+LN0oGFUM/ST9d3uU6nYMMXL99kDFc14VTyQPGYPYbyqDb5hOakYAE1sAdMf0oGDwnsE/m4XdipUzJ+Y3253GMUDxV7thjbUUUrdpELC1PLyHZrp8wAC1C3J3p/OsttVKC1/woLftWZnTEH0hAlIO91NRWB6MYQBd3inDX6nmc7WDC7aI8H5E/PbQ+jB9mDG+qQNvqyZvh+B0w179iDi+FxW3z3sbMeSqhl6OorFTaezbaaJTW3wh+G44a+7s4W7SvdzcHFqiFaC7z5wdPFOFRkOHFvZoQ1+HGQqGlwZdC+yDL4WxEA11hYKvu4UwODavqOL96uy0N9ecLf8qIP/bxE+GaIXnFWlIMtudu3t2JwfY9rJS0fA+IuD84+ljHHQrj/qag29Abdi0AaPu3jv5cbD3h2x27WuqWYUs51RsbBwyxAzoxeUb2jGj/IHJHrJ9Y69TdxvV5LacSBfhlkfrC/WJ5ffwPRqfuOjDwoLdI4T53MJtRoH8563RAcHIN2gzOBFlwgz3DjkEOAL5RuuxZfr0mv/1CmAgPOm+zuuS8R5Iv5WeMD/E0DH/P+hLLs193lDq+EKQKt5vs/V67flPs90RfmGi4Tr+ZgFKIJ/AALEm4IqIUDMg3AlBIh5GloZAWIGSPMXd0AY4vzFHRCGOH9xB4Qhzl/cAWGI8xd3QBji/MUdEIY4f3EHhCHO36cDs1upD1Ry/aBKCjBdZH0gz/WDKicAeKoP5Kt+UKUEqPmuD+ShflBlBCitPhC7RRilJ1RCgLLrA0GB9YMqIYBQfaBuEfWDohdAsD5Qt4j6QdELUHR9oLLrB1VBAC/1gcqqH1QBAfzVByqjflD8AnisD1RG/aDoBZAmAJH7Hz0BiNz/6AlA5P5HTwAi9987ARA23/zHRhKAkgCQekBKQZBSEKUxIA3ClAZhSLOgNA2FKk1DVfI/CRByA0o9gJMAE51Cxz5QkSYAY/z/fdnBu8V/EMJ5pOgoYhezAJrxqXwB6EIZAuTWCO3dRG41dlVNgOls6V5t8FvxHwWyV7xdJHq9pEVH/i8dxSbAXLu+07Z8d/Ct1Z/17f/gWmGQF6u6wlbeD8OBobcDINwNyWyJe1UWrNIhlBmAQEwz/anbh6ZUmYAmYkpF1L/ezvXHlQTsxw1B3PFnyQ888JSShFV/EtORtmnHUEOFgH4h716JX/8f2bF8q7dVgUvP+UN/7ch0Uhv6rH/FPJyvYGDrdkkzfmUXWXaen36DOCEhISFBFYR/ADbfbnzqhYljAAAAAElFTkSuQmCC"
    assert sha256(previous.encode("ascii")).hexdigest() == default["icon_update"]["previous_sha256"]
    for index, icon in enumerate((previous, source_catalog.WIKIPEDIA_SOURCE["icon_png"], "")):
        store = catalog_store.CatalogStore(tmp_path / str(index) / "sources.json")
        store.get()
        saved = json.loads(store.path.read_bytes())
        saved["seed_version"] = 14
        row = next(r for r in saved["sources"] if r["source_id"] == "fema-ready")
        sid = "ready-gov-imported-edition"
        row["source_id"] = sid
        row["profile"]["icon_png"] = icon
        for group in saved["groups"]:
            group["source_ids"] = [sid if member == "fema-ready" else member for member in group["source_ids"]]
        store.path.write_text(json.dumps(saved))
        upgraded = store.get()
        if icon == previous:
            row["profile"]["icon_png"] = default["icon_png"]
        assert upgraded["sources"] == saved["sources"]
        assert upgraded["groups"] == saved["groups"]
        assert store.get() == upgraded



def test_wikivoyage_artwork_upgrade_preserves_import_identity_and_custom_icons(tmp_path):
    from hashlib import sha256

    store = catalog_store.CatalogStore(tmp_path / "sources.json")
    current = store.get()
    default = next(r for r in current["sources"] if r["source_id"] == "wikivoyage")["profile"]["icon_png"]
    assert sha256(default.encode("ascii")).hexdigest() == "f7b0549ae7a8328f8363dea33fd7e0f401e2ac23e4870f074be5d70b4f166042"
    previous = "iVBORw0KGgoAAAANSUhEUgAAAGAAAABgCAYAAADimHc4AAAACXBIWXMAAAsTAAALEwEAmpwYAAAERElEQVR4nO1dy25TMRD1D1AeEhLQxlO1kfgRVGJfUVpQVDtZILGjBfEt7FoQCxASgjWPP4GWr4C2u1KCnGyiQOPc2L7jk3uP5F2SOWfG1xnPKBMhGjRo0KBBgwywvrPRklY9lVZ9lUYfktGnZPUgaBl96j5r9Jlqz9ng1pkdVrrFMhl1QFafBTvcGxB1TkZ9XO1p4tadBciqLbL6JLnjJ5Y06rhlik1RZ7Ssej7ckRU7f/xpkEY/E7Xd+YbR+WNBqN2TsNzvrHAcO3ThcaR/tczmLVEXSKtfczud/l0vRR3g0kCy6ncGDh9MrDOXjYlFh8vz/UeC+u6+I24/3rwUaq/d7yyRKbaH9wp/EHbFosNdiLzOf3T/SnS7veKqtPpoegDUJ7HomMEJW6lsU08/8AVfLDrcBWiaE9r9zlIq28PjaHoAjsWiw3cOiwW3zw5uB1ATgCYArODegbTIT0CSer5lXgj9hErr+ZY7IJn1E7jq+cS8sugnsNfzLf/TwNZPyKaeb/mDUPmTkFs9n+rWT8i0nj+oRT8h43r+oBb9hNB6vu+9IjHK2s+unxBaz0cLQHb9hNB6PmoAsuknhNbzkQPQzqGfEOpA5ADkwB9eAIHzhxdA4PzhBRA4f3gBBM4fXgCB84cXQOD84QUQOH94AQTOH14AgfOHF0Dg/OEFEDh/eAEEzh9eAIHzhxdA4PzhBRA4f3gBBM4fXgCB84cXQOD84QUQOH94AQTOH14AgfOHF0Dg/OEFEDh/eAEEzh9eAIHzhxdA4PzhBRA4f3gBBM4fXgCB84cXQOD84QUQOH94AQTOH14AgfOHF0Dg/OEFEDj/IAKjH3lPf/96wnk8MexDBqDUPCETfx5PTPtwAZh3npCMNI8ntn2oAATPEzJh83hS2GcPwKw/1I42T8jMN48nhf217p3LvqdGsI8qMMV27HlCsuQ8nlT2pVUPPa87rCIAX3wkyOh3scTTHPN4kswzMvqNNOoH/7AOo/YSOHcQax5PwnlGf/yv6TxJHoDR4x0mcHyeULvcPJ4oK5H96v4Agox+FST+P/OE5EzzeCI5P4V9ow5EVXCR9mVD88wTIs88njgrvn1p9U/Zv3tTVAmXms2T5k2bJ9T2zOOJsaLbH90VCsEBd0kpG4RpDljz5NmpA1Da/tD5ak9womU790odR6bYvuizpCfPjrIi2R8eO1w7fxLukuLy9FmKXcNJ5L3i6uRnrHQ3rvnz7PAVwf6ZNGqfuvqGyA3DquOO+jDD7jlyX3jtfmfJLbfzqnB+qP3Vnnqf/X+Nxbgn0AU7bxbx3PazQMg9gS48OtQ+in12hN0TdHCezW0/C9COUlGOAqPOXaaFZj8LzHNPoIh5Nrf9LFD6nmDj5tnc9rNAu9u5Tla9mLkpbtXbmGcut/287glW70qjP49Kwtp1rU6kVd9cM8PV01Ometz2GzRo0KBBAzGGv74d2xxX7RLSAAAAAElFTkSuQmCC"
    legacy = "iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAADe0lEQVR42q2VTWhcVRTHf+feNzP5aIwpNuLCjaDiREIhCiJoCFRpEXVR36jYlW2SBqS66UaqLyO4KnWZNJOpdCGI89CFKH5kUbIouhEkkFlUigs3VYuloWln3nv3HheTNEPzYWJydu/cc87///7n3HOFPbIa2BC8gAJMw2sWDsoeF5ZZOGTgHQOHU3jrfxeOwCiY1e9ZOFyF7yrga6AV+BZgoz9o82mL1+Rky1cu+3uDZ+EFA+8qvBQADchy4DN4eRx+bCWqCiK6TfICaBVetHDGw7MGbLNFJ+mCfBPm5uAIQNBKaSsehpauYg63zyIdHQS2l+5CD0ljPzcO/ExcatCSZ9nAn65VXAG1EGSgGZyLwYVghdGpowQdb4Dm8K4TTB/q7wPtBbpRNeQK3STNKW7uP0VxUdul+hReByop7CuASeGHUTgSgZTBByT+MpbHEYnovD9Pc2lFBQveQZAH765iJCIuOVCBMjWwACX44kKL/eeupf05QAdWBmCtoScqj5ELzmLMK2QJqEtRETq6LMmdj5kZ/4AoCiiXs/aGXIJgBLIL8CXwUA88twhaBg9gQIXhKKA6doXpt18lzSaQ4Bq5rhxgSBIF/xOoUB9YNwhToAri4ZMUPiqBaz83IMp8OSOsWVChcuI8jebzuOwrCl0G7wTN/gBRiovrAGJwAjoKl0/C9wCr7FcAViNLDkSJooCLE79x/vhRsuYoYv+G/AOb37jIEEVm/R3axHE3iUkoi+f47BOIGqpji22FCAfq8teBosyPtHoyePZY98Lpz5Z3tg/Cmv2vkMGpY/1D1fGpoZmxkTVyaxZsmR2XHFFkqNeFOHZPTZ180pnkQU30uukuPGwcz6jRN421j9CgwtZ7ZwtbWSUHp8eLNtBLIqYPrznbkUedI2umt7JEBxdOVX+/d+2Y7W0f0SiKzK8TM3VU3jf5IOedd+ntZuYz5xHRgjSXNuJsttuOcrnsh6Ph4Je5fy66Rvp10JW3qEfEGBG51ezVxkaamJ30vL/er8SxS3GnfeKum8AaBRRd6rtq3UY5OwKI49iFtdAujFWvZN5/KLnACKrGmJvz9dvprgFagxU7wtA+2neo4pvpN0FPp6D+BnHs1l6pXQAARMWixqWSA97L7qTLGNNgry2shRZgqDJ25unqRHx3nHcrUZtUHlVxNp3xiatt9uz+C9TrfAik8LMHAAAAAElFTkSuQmCC"
    for index, icon in enumerate((previous, legacy, source_catalog.WIKIPEDIA_SOURCE["icon_png"], "")):
        store = catalog_store.CatalogStore(tmp_path / str(index) / "sources.json")
        store.get()
        saved = json.loads(store.path.read_bytes())
        saved["seed_version"] = 15
        row = next(r for r in saved["sources"] if r["source_id"] == "wikivoyage")
        sid = "wikivoyage-imported-edition"
        row["source_id"] = sid
        row["profile"]["icon_png"] = icon
        for group in saved["groups"]:
            group["source_ids"] = [sid if member == "wikivoyage" else member for member in group["source_ids"]]
        store.path.write_text(json.dumps(saved))
        upgraded = store.get()
        if icon in (previous, legacy):
            row["profile"]["icon_png"] = default
        assert upgraded["sources"] == saved["sources"]
        assert upgraded["groups"] == saved["groups"]
        assert store.get() == upgraded



def test_wikibooks_artwork_upgrade_preserves_import_identity_and_custom_icons(tmp_path):
    from hashlib import sha256

    store = catalog_store.CatalogStore(tmp_path / "sources.json")
    current = store.get()
    default = next(r for r in current["sources"] if r["source_id"] == "wikibooks")["profile"]["icon_png"]
    assert sha256(default.encode("ascii")).hexdigest() == "b054551876a534f4f6d2f8eb8a4b363e88bd388e081190ffff4cf0e132f5c5c1"
    previous = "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"
    legacy = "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"
    for index, icon in enumerate((previous, legacy, source_catalog.WIKIPEDIA_SOURCE["icon_png"], "")):
        store = catalog_store.CatalogStore(tmp_path / str(index) / "sources.json")
        store.get()
        saved = json.loads(store.path.read_bytes())
        saved["seed_version"] = 16
        row = next(r for r in saved["sources"] if r["source_id"] == "wikibooks")
        sid = "wikibooks-imported-edition"
        row["source_id"] = sid
        row["profile"]["icon_png"] = icon
        for group in saved["groups"]:
            group["source_ids"] = [sid if member == "wikibooks" else member for member in group["source_ids"]]
        store.path.write_text(json.dumps(saved))
        upgraded = store.get()
        if icon in (previous, legacy):
            row["profile"]["icon_png"] = default
        assert upgraded["sources"] == saved["sources"]
        assert upgraded["groups"] == saved["groups"]
        assert store.get() == upgraded



def test_epa_artwork_upgrade_preserves_import_identity_and_custom_icons(tmp_path):
    from hashlib import sha256

    store = catalog_store.CatalogStore(tmp_path / "sources.json")
    current = store.get()
    default = next(r for r in current["sources"] if r["source_id"] == "epa-water")["profile"]["icon_png"]
    assert sha256(default.encode("ascii")).hexdigest() == "b02f40358872ba3667c5f65ec83a507e7037c0dc057e9f71aafa089a769add71"
    previous = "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"
    for index, icon in enumerate((previous, source_catalog.WIKIPEDIA_SOURCE["icon_png"], "", None)):
        store = catalog_store.CatalogStore(tmp_path / str(index) / "sources.json")
        store.get()
        saved = json.loads(store.path.read_bytes())
        saved["seed_version"] = 17
        row = next(r for r in saved["sources"] if r["source_id"] == "epa-water")
        sid = "epa-water-imported-edition"
        row["source_id"] = sid
        if icon is None:
            row["profile"].pop("icon_png")
        else:
            row["profile"]["icon_png"] = icon
        for group in saved["groups"]:
            group["source_ids"] = [sid if member == "epa-water" else member for member in group["source_ids"]]
        store.path.write_text(json.dumps(saved))
        upgraded = store.get()
        if icon == previous or icon is None:
            row["profile"]["icon_png"] = default
        assert upgraded["sources"] == saved["sources"]
        assert upgraded["groups"] == saved["groups"]
        assert store.get() == upgraded



def test_cdc_artwork_upgrade_preserves_import_identity_and_custom_icons(tmp_path):
    from hashlib import sha256

    store = catalog_store.CatalogStore(tmp_path / "sources.json")
    current = store.get()
    default = next(r for r in current["sources"] if r["source_id"] == "cdc")["profile"]["icon_png"]
    assert sha256(default.encode("ascii")).hexdigest() == "d8b05e1d640a9a06eb89d1d00a2ba27ec06ba9c13052a8cf30660e02b2f567c0"
    previous = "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"
    legacy = "iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAAEqUlEQVR42u2VS4hcRRSGv6q6r77dt3um55HMJKMZx0QzDijiZBN1o0HB1yq4EAXxgSgogitdhLgQRFAQRBfqQkXBCIoPRNGo4DMGUUOSidGYcezMo3u6e6Yft++rykXHYBB049J/UeevOnWqioLz//A//gWiH/ZIOCJg2vTjP2A3sO9Pvhv27fv7OmDM61oIYQSAI8/chAGk6Mf+cPZzjAYp+6kz3PTnSva3aQ2RPl3yyU8Lm9/8vPZwEmcFI0xmO0K0OwlKKUAjkVi2JMs0WaoZDFwqqx1sWzFU9Fisdgh8i3zOprLaw2Rabxot+jfMjr931UUjL1vLy8nQ/iO12zNhe61uD4SglHPoxSmZMaSZoZx3WFrrUQ4cVtbqrHUTZiZK9NIuv9e6jJY8MBDGGVEcsz0p4Lkr68DLliaXSmGa9WZz5IKNefPQTdtF4Fs4SvHWgQWqrYi7rz6fpWbIaMnjuxMN3vh6gUq9xcmVFlMbAu69doJtYwGupdCZzu576ahaDPJdACtwExFGmbpsaki9cO+sOTTfFI+8eojRosuWDQHbxkvs2DrMU+/O8cLHv/L4rZdwy5WTXP/Yp9TbEa88sJOJYZ/7nv+WZidh54XD5D1bCSklgBUnoBHctWuK4cDl4Vd/4OelNvNVxUeHlnnitkvQxnDwlzpvf3gc31W89uBO7rlmK98cr3HpeYM88fZRvjhapZdq9h86xVC5zI4tBQCshXqbDSWXmYkBFlY7hFFKKWfhOhapNviOhRSCVi+lMB7QiTI6Ucq2sSKtMEEbQ6MV0eolWEriOxbDxRwbBz0AJA5oY8iMwbUU+ZyFEQIlIWcrqq0eAJ6tGC56LDZCpBCshzHtXgpArRXTClNc22JyNMCSgqVGv05OFAo0OwlzlXVGSx7Tm0ssNUI6UUajE5NpQ6YNvqM4WVlnx9Yhco7i4C91fjjZRArB5dtHwAh8VzFf6/DrShvoN4LViWNcW/L0e3NMj+d59OaLCTybUt6hXHAYG/RQUnDT7GZmp8rccfUUn89V+fjHZQ6eWOXZD45z967zEULw4feLzE6V2f9TG31aJqx2HOPbivlqlzufPcB1l21i18UbybThy2M1vjpWpRVmaK0p5h3uf/EghxfWOVZZJ4wynnxnjsMLa1w6WebG2c1ESYIxhpxrYQALHBBQ9G1W2zFPvjOH7yiUFDQ6CbYSfHakihBQW484dzhPoxuTZJrpiRLdKOOZ94/h52wmhnzqrYhE5RgvjvW/SGtjpCADMksaMxI4wrElaWaIEk3BU2RAN0yZOadEZbWL1oZtYwGn6iFrYcRF5w7gKMliI6QVRllQyuMpmQFYUdqzXMcadHN51YtjEOAqi1qrx8CAj5SSbpQwPGSzvBbi5QMmB3PMr3SwcgVmxkeot2MqzR5K+WzakFcjI6MEvlUUgDU1vrF6RSieSzOdT1JXK9WXylZo4dmKXmZQ9FWz0hDMbBrgxEqHyXKB7eOD/FZr0+yCs8WllHMZK3n61HqcGwnczwx7pOg3w1nmcIYbzpZxJSA1oABxmsu/yLsxkNHPp2eduft19V872Z7pw2bv3r36f0//V/wBcLsN4SuDwioAAAAASUVORK5CYII="
    for index, icon in enumerate((previous, legacy, source_catalog.WIKIPEDIA_SOURCE["icon_png"], "", None)):
        store = catalog_store.CatalogStore(tmp_path / str(index) / "sources.json")
        store.get()
        saved = json.loads(store.path.read_bytes())
        saved["seed_version"] = 18
        row = next(r for r in saved["sources"] if r["source_id"] == "cdc")
        sid = "cdc-imported-edition"
        row["source_id"] = sid
        if icon is None:
            row["profile"].pop("icon_png")
        else:
            row["profile"]["icon_png"] = icon
        for group in saved["groups"]:
            group["source_ids"] = [sid if member == "cdc" else member for member in group["source_ids"]]
        store.path.write_text(json.dumps(saved))
        upgraded = store.get()
        if icon in (previous, legacy, None):
            row["profile"]["icon_png"] = default
        assert upgraded["sources"] == saved["sources"]
        assert upgraded["groups"] == saved["groups"]
        assert store.get() == upgraded



def test_usda_shared_artwork_and_upgrade_preserve_source_identity(tmp_path):
    from hashlib import sha256

    previous_icons = {
        "usda-preservation": "iVBORw0KGgoAAAANSUhEUgAAAGAAAABgCAYAAADimHc4AAAACXBIWXMAAAsTAAALEwEAmpwYAAAEsElEQVR4nO2dTYgcRRTHS4j4gUZUIsTMvhrDYkDxoHvw4+CARrff61U0Ms6rHiXgYUFFQRAVBAMBwYMgioLizYMX3XjRCIqe/LjkIKImevIggVwkGjHqxkRqXDXCpmt2Zrr//VE/eNfa//+96tdVPd1bxkQikUgkUgd6vU1dletJ+QlSXrEqX5Pj38nJUev4B+vkA+vkaRomV6GlNoKF5YWzrVu60Tp5ihy/T8o/WyengqH8J6m808n4GrSH2rHjgTsv7Gq6m5zstyq/jJXwMwQ5+Y2UH0Z7qgXzSXKObx/TJn39QvALaH+V5ooBX0nKB2ed+P8VIUufRPusJHTv0nWkcqTI5P8dfMJqci3ab6XYft9tl1mVw8Unf+0qUP7MGHMW2ndlIJX3ykr+v0UYyE1o35WABsmtEyZxlVQ+t8rP2QEzZenFfrlKyrdYx5+OcRW8Ms1CoZvJzaSyh5Q/9svitVjx9zFTJ6yTj8ZrG/KHVfmEVJ7tunRxS793Qf6+ITCuyuHJEy7Hzzwu/1ibIlx+/12X+s2SzZ+pftP1kN8XbGTsOV28OlTU7nBxx9QJX1/ziqkDNpNd+Wb4hE/EpOOTyqHcRGXp8iwSvs7V+pOpA+TkmUCbeHua8a3ya4FEfTmLhNe5AM8HjDw6zfhWxc0ysc1rQY5fyjUykMcnGfefljIXKHAhUaebsFV5LGDorXHGmXUPn7DtHCfH+2qTfI91iQRMHVl3x9rrbaIsXfDPdazyh9bxr4BWs2qVD/h9CGXpTru7d66pG/P9ZIt1cjK3CP5HlZjw4rBOvgpcBQfjDC+2AC8D2kczW8rYnNZS/FrcYhJ+0v+W3LqEg2+aX3Qdv9nNkuVO/4bzTGOpTsIPxBkeE17wb7iO98E2PjradO3xmzC/GTNtwiffb7tjwkGM3kgrfJbz91aTva2c4SH8I9ciWorVZC8NJd26tHQ+2mOjC9D6Hl52C4oJL/kmHBNe3quEK6e9ltHeZWEkEolEIpFIJBKJzHqjVfbzftuw2PD3A2U/77dtiXFfXSzjeX9bg8Z5eXfWz/tjyMZeX48FEHQBYguyyBYUb8KC/34gLkNllrN+tp+xhv6gaTgW7R8uAAzcP1wAGLh/uAAwcP9wAWDg/uECwMD9wwWAgfuHCwAD9w8XAAbuHy4ADNw/XAAYuH+4ADBw/3ABYOD+4QLAwP3DBYCB+4cLAAP3DxcABu4fLgAM3D9cABi4f7gAMHD/cAFg4P7hAsDA/cMFgIH7hwsAA/cPFwAG7h8uAAzcP1wAGLh/uAAwcP+h78bmh8lm01C293delOfd56ZwEeTk29xZoOndpqGQ43vyCyCHShAh+0Mi/MlGpmF0+rdfQsrf5bcgfrdwIf5wzFAfHF0lmexqQjuaHyab/cwPJ99H8mDhgrYNk87oWMCgmNbFaqefbjNlYFVer4DhU1UKUn7VlIWvdPyKXv5LvpOjNFzcasrEHyMYW5GMTu+ec8kdBgGpPBI6Ea/Rof7odPCJ3b76bWxH5NuOSmqqcygPvzj63/0tmPXW8Rul9/xxb87+AE5/TvDaEeXH4AlzU8cxcvyN32T5dX5pS81IJBKJmKbzF4JXZ1iGdi79AAAAAElFTkSuQmCC",
        "usda-canning-introduction": "iVBORw0KGgoAAAANSUhEUgAAAGAAAABgCAYAAADimHc4AAAACXBIWXMAAAsTAAALEwEAmpwYAAAFZUlEQVR4nO1dz4scRRTurEbR6M0Q1t2pN2I0GPHiHvS2KG6235shF5nMq5mcBJdIUIMX0YN9Mv4AYzz48+hRWVAQwWP+hUQhp0TQvemSNclGjW6kelaMm5np6unqruqa+uDBsLPT/b3vq3rdXT3zOooCAgICAgICAgICAgJ2oNlfPgBMp0HS98B0BSTdMBmC6U9gXAeJ5wTjKjC+1mR6IkqSGWNmJMkM9OMnQeLr6T7SXHA93bfhfLY1Ulqdnu/hY8VIS3wFJG4aJ6mXyE+C8a25fjw/aQoPdg81gPFtkPiznRzwb8H44cFO547c4gtJ31ohLXfMEIl/CMZPZmX7Pl36+zvxXmD8VH3WjRzou1wzejDy7ROH/4+mX4TEZzO5d7EHkn51j398Qr/m2yo7MjO2BFMSRdGunbwXVhZ2g6TPHOA4InDzgS4+nD36BwfcG47Hl/Odzl3/cp5tt+92pWSOCyHxlI4BP9gmCjrB+IWaCWrk10H8QeC5bAMkXbZPlDRHFL3hdtnZwZfxNx0Dxm4kMoyFlYXdDT58f4NxSUg6KSRdzJHUVi4RGC8IpjfVvtQ+1b5N51NYv6oNuAVJMtPsYlcw/mhwplxsMB0xenHnrQHbOPDc4XsF41fFDcDP9x1d2hNVBG8MuOlq/IOJxWd8d9gpa5nwy4D/TPh6kpFftfh+GhANyhFIXMtT86ssO94boCAYn9c1ID3gWoK3BkSLi7drnRkxXqjibGf6DIhSbu9olJ+TNjkKpo2R3Jg2am1AsxsfyjSg13rGJsftGz4jDMDVWhsw14/nMw3oL8/a5KhWPAd3+G4pjet6q6EOG7A/ju/M4pf/7pN5KKHVaFdrP9uxqiW+6wbUgZ/3CYLj/LxPEBzn532C4Dg/7xMEx/l5nyA4zs/7BMFxft4nCI7z8z5BcJyfQrgQswj1xWIh6ZKXSxGu8xspvi+LcS7zyxLfi+VoV/npiB8MsCx+KEGWxQ8HYcMQvdbC0Bsvw0a+pEvpz67qWmNN8yt0np637OQR31SCZQIK8ht1y1BXqFLFN5Fg2YCC/MbeNM8QrHTxTSTovgG0MYlwlYhvIsG6GwBDBKxMfBMJ1rkEwRAhKxXfRIJlAwryG/m9nRGCViq+iQTLBhjgJ460Hzf5W2Jj4ptKsEyAIX6mTDAqvskEywIY5JdrKaEK8U0nWAbAML9JZ0Ip4peRYB34NXPOhNLEn1YD8syEUsWfZgN0TChd/Gk3YFw5yi1+ksyoa450lTVfr6DpNsDEcrXoYfvmlgvqtfqb1oeDAcXQlPEiSLo+RMfr6r3MDQQDikEwnhl5DGE8k7mBYEAxCKZrow2ga5kbCAYUQ2H9ggHFEAywjGCAZQQDPDDAbtM+piuC6bw6ZVNtf4EpVj/Qzptg+qNuplgwfTTYFp0vo/d1ntD7cq6DbSsF04aQ9LFqQ5D1v6oZn2p1rK5gbfOeqG2lkPi+faI0PLRGMF61zrNI41bVch0k/mWbLHgXeHVOth7KNCCdBar2WidMfoVu824F1XFEtVy3Tlr6EvjNJF28dolea8X2mQPUOnBT9FqvFmqhlq6NSzyljuDWT1FlLeLy4HEs9J52zXcJ+44u7RH9+GBD4svbphcThOmsYHpJbdNWK8v6IklmBOPxSR5FIiT9DjJ+wWYHRW8gGJ/OY0Iqfo+ess3bKwjG4/plB4/Z5usfOp3btI4JTGdD2SkJwPGJzPLD9GJZ+596NHj50cwZ0KVHpl6ocruo01gD9nYW7wkGlAgY/9yYrSB+yYDumOcIdHEtGFBNA++tYaNfvRcMqMqELq4JTh9tuKVeB/EDAgICAgICAgICAqKa4B/rg0/ajvbDBAAAAABJRU5ErkJggg==",
        "usda-canning-fruit": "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",
        "usda-canning-tomatoes": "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",
        "usda-canning-vegetables": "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",
        "usda-canning-meat": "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",
        "usda-canning-pickles": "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",
        "usda-canning-jams": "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",
        "nchfp-freezing": "iVBORw0KGgoAAAANSUhEUgAAAGAAAABgCAYAAADimHc4AAAACXBIWXMAAAsTAAALEwEAmpwYAAADJUlEQVR4nO2dXY7UMBCE5yRdMy97AHiAIxDDM5sMZ5yjsWK5wKKgBYEgYyd2d/unSvLL7mhi1Wd77Eocn04URVEU1ZAuj9ODzNNN5un7a7mtf/Ou1xC6PE4PmKcnLOHlrzJPT4RgIJmn2z/mv5b1fxZ1GFoyh+dtAOHZu37dCxvm/yre9eteIAACGFpgD/Cdx6MAgKHXEVvzeFnCt/Mc3mkDWK+xXmvYdcTdefwSh5ADYNP8kdYR9+bxSIBwFEDM/GHWETEAiEA4AiDF/IEAbA9BSICwF0Cq+cMMQZth2pIGYQ+APeYP8yO8Sj5/eoMlfE2FgC8f3u8FINePb3NAd6+jEJAAgOYrQkDsc2z5yj1hiY/lHHYUIaBAGXLMrwWC0Hw/CELz4zrvmbvT/DZ6gvTW8i3ydCkEQcN81/sJuXm+5XAklnWyijJy83yrniAODcIkzMvN8y16gjjVwSTOzs3ztXuCODYAIwB5eX4BCC/3imfvMxmCcvP8XCFyzZLXqvZ+Qk6e3woAqT1V9YIAAwDVm+8JAcoAmjHfCwIUATRnvgcEKAFo1nxrCFAA0Lz5lhBQGEA35ltBQEEA3ZlvAQGFAFRt/p95d0oFWcI2vL33C/ZEDSwh3YPUqCI1bGMJuz1ICutS4maWcMiDpLiaAII3AA5B8ByC+CMcdADsuV/AaWgo2ertt8FqLnIQ+b4WbiqpSnuFiUIAuoRgsbxHQQBdQbDKVlAYQBcQLIMtKABoGoJ1qgglAE1C8Ih0oQigKQheeTqUATQBwfNmBgwAVA2BjyaG/4OoYX+AZsv/3fNi1y7cEqt7ONft8fRr2rCnMRxU9ni6/QYN2fGb4wnBfX9ADebDEYLr/oAatibBs06W+wNMtqlej7V8i57Q/WsvpZD5mhC61ZmvKuin5YM9oR7zweHI33wQQp75kjYlrS9Aq1VyIFWNfq7WFLM2HY20Efnsz+8mBB3zUwGsIoQN8dXFzuLLu53F19c7iwc4OItHmDiLh/hUIB5j1bCQuA6gCKBPgT2AAIaW8EBnbwATjzSvMsybBzoHzFuX3p/LoSiKok4j6AcjJnis/4/XKQAAAABJRU5ErkJggg==",
        "nchfp-drying": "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",
        "usda-extension": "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",
        "usda-fooddata-central": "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"
    }
    legacy_artwork = [
        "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"
    ]
    legacy_indices = {
        "usda-preservation": 0,
        "usda-canning-introduction": 0,
        "usda-canning-fruit": 0,
        "usda-canning-tomatoes": 0,
        "usda-canning-vegetables": 0,
        "usda-canning-meat": 0,
        "usda-canning-pickles": 0,
        "usda-canning-jams": 0,
        "nchfp-freezing": 0,
        "nchfp-drying": 0,
        "usda-extension": 1,
        "usda-fooddata-central": 2
    }
    ids = set(previous_icons)
    defaults = source_catalog.source_defaults()
    shared = defaults["usda-preservation"]["icon_png"]
    assert sha256(shared.encode("ascii")).hexdigest() == "6d80b2903a9ab513eb510530715c75ad21e2decace2dbca1ae27089a9db35485"
    nchfp_ids = {"nchfp-freezing", "nchfp-drying"}
    nchfp = defaults["nchfp-freezing"]["icon_png"]
    assert sha256(nchfp.encode("ascii")).hexdigest() == "e52547df991159db59153e43f98a73f4d23141f549bf70217077534ba2328d78"
    assert nchfp != shared
    assert {defaults[sid]["icon_png"] for sid in ids - nchfp_ids} == {shared}
    assert {defaults[sid]["icon_png"] for sid in nchfp_ids} == {nchfp}
    for sid in ids:
        hashes = defaults[sid]["icon_update"]
        assert sha256(previous_icons[sid].encode("ascii")).hexdigest() == hashes["previous_sha256"]
        assert sha256(legacy_artwork[legacy_indices[sid]].encode("ascii")).hexdigest() in hashes["additional_previous_sha256s"]
        expected = nchfp if sid in nchfp_ids else shared
        expected_notice = "The University of Georgia shield identifies National Center for Home Food Preservation publications. The Axiom is independent of and is not endorsed by the University of Georgia or NCHFP." if sid in nchfp_ids else "The USDA logo identifies USDA-related references, including a university extension publication. The Axiom is independent of and is not endorsed by the U.S. Department of Agriculture; individual publishers remain identified on their source records."
        assert source_catalog.source_artwork_notices([{"source_id": sid, "icon_png": expected}]) == [expected_notice]
    assert source_catalog.source_artwork_notices([{"source_id": sid, "icon_png": shared} for sid in ids - nchfp_ids]) == ["The USDA logo identifies USDA-related references, including a university extension publication. The Axiom is independent of and is not endorsed by the U.S. Department of Agriculture; individual publishers remain identified on their source records."]
    assert source_catalog.source_artwork_notices([{"source_id": sid, "icon_png": nchfp} for sid in nchfp_ids]) == ["The University of Georgia shield identifies National Center for Home Food Preservation publications. The Axiom is independent of and is not endorsed by the University of Georgia or NCHFP."]
    for index, scenario in enumerate(("previous", "legacy", "custom", "empty", "missing")):
        store = catalog_store.CatalogStore(tmp_path / str(index) / "sources.json")
        store.get()
        saved = json.loads(store.path.read_bytes())
        saved["seed_version"] = 19
        renamed = {sid: "imported-" + sid for sid in ids} if scenario in ("legacy", "custom", "missing") else {}
        for row in saved["sources"]:
            sid = row["source_id"]
            if sid not in ids:
                continue
            row["source_id"] = renamed.get(sid, sid)
            if scenario == "missing":
                row["profile"].pop("icon_png")
            else:
                row["profile"]["icon_png"] = {"previous": previous_icons[sid], "legacy": legacy_artwork[legacy_indices[sid]], "custom": source_catalog.WIKIPEDIA_SOURCE["icon_png"], "empty": ""}[scenario]
        for group in saved["groups"]:
            group["source_ids"] = [renamed.get(member, member) for member in group["source_ids"]]
        store.path.write_text(json.dumps(saved))
        upgraded = store.get()
        if scenario in ("previous", "legacy", "missing"):
            for row in saved["sources"]:
                if row["source_id"] in {renamed.get(sid, sid) for sid in ids}:
                    row["profile"]["icon_png"] = nchfp if row["source_id"] in {renamed.get(sid, sid) for sid in nchfp_ids} else shared
        assert upgraded["sources"] == saved["sources"]
        assert upgraded["groups"] == saved["groups"]
        assert store.get() == upgraded


def test_nchfp_corrects_intermediate_usda_artwork(tmp_path):
    store = catalog_store.CatalogStore(tmp_path / "sources.json")
    store.get()
    saved = json.loads(store.path.read_bytes())
    saved["seed_version"] = 20
    defaults = source_catalog.source_defaults()
    for row in saved["sources"]:
        if row["source_id"] in {"nchfp-freezing", "nchfp-drying"}:
            row["profile"]["icon_png"] = defaults["usda-preservation"]["icon_png"]
    store.path.write_text(json.dumps(saved))
    upgraded = store.get()
    for row in saved["sources"]:
        if row["source_id"] in {"nchfp-freezing", "nchfp-drying"}:
            row["profile"]["icon_png"] = defaults[row["source_id"]]["icon_png"]
    assert upgraded["sources"] == saved["sources"]
    assert upgraded["groups"] == saved["groups"]
    assert store.get() == upgraded



def test_foodsafety_shared_artwork_upgrade_preserves_source_identity(tmp_path):
    from hashlib import sha256

    previous = {
        "food-safety-cold-storage": "iVBORw0KGgoAAAANSUhEUgAAAGAAAABgCAYAAADimHc4AAAACXBIWXMAAAsTAAALEwEAmpwYAAAEPUlEQVR4nO2dz49URRDHix9qgHW36rFo0PXKn4B41xhDOABZTPjhdg84iRDuhIOd6RoGkHDgxo8bR2CNJuofIkSRA2v8EQ8qEbiICEvanXDA7Htvsg5dXdYn6WSzl/f9VlVXd8+8TAMYhmEYxnMkBFjd69Bb7PA4e5qPDq9HT3eio7/Y0+I4R3pGehZ7vJGenTT0fPVm0qS+CNjRG+zxVPT407gDzaMOhz8mbeFQNQPaCN2JaXZ4gT09yB5o3zgeRI/nk2bQQHS0lx39LiCwiyO1Kk+/RTe1C0rlQhdeiB4v5g4krywJj6PDsAiwCkoidDevjw6/yh1A/q+Gw6tnZ2fWQTGVryn4/umYL2ImlN52uHbgxyB+wR3BUHR0mz0Neq56J3Q2vpZmz7g1pmf0P6heT8+Mjk6yp4XWej097vupnSCRE35i0wi7nYXoaY+Ew0/SwI7ej46+bzkLfgmHN02ANIb7/DZVdPnM/lc3gDBOdza+HD19VmQrWjrhtjhkOfxE8kIWAqyOjs41t068F/ZveAWkkI7wbSpfcvCfaUmft5gJA5DAlVlY0+KznQWJbaeuHbHDn+sLCn+QsIZBf67a1qL690Bh8Bx92OSrf7DaKmHxPd601RRRKSMSAqxtsTM6BrmJjj5tqP4TUCjR4emGxfiahAX4Rn2VVG9DofQcvdswA76WsAWtPXylEy4USjhUzdRvq+nX3Bqhaf8fZuFFKJRzR+GlhvXtTwkJqN0pgAAGB6a3DL97vpdG+jv9T4U/6QIHB6a3LH0J/6/NwZ02SZDuT7xATm8+LK9vvnR/4gWyx7vL68O7pfsTL5BXqE+6P/EC2RJgCRgrNgMyYwnIjCUgM5aAzFgChCdA+4Dc5A4AWwLyB4FtBuQPBGcauTuQtaDc5K5AthmQPwhsLSh/IDjTyN2B7CCWG+kVwivUJ92feIFsCbAEjBWbAZmxBGTGEpAZS0Bm5CcA7cWsvAkgezUxJwN7OTc/A3s9vVxY+BonX6B2f+IFavcnXqB2f+IFavcnXqB2f+IFavcnXqB2f+IFavcnXqB2f+IFavcnXqB2f+IFavcnXqB2f+IFavcnXqB2f+IFavcnXqB2f+IFavcnXqB2f+IFavcnXqB2f+IFavcnXqB2f8Pf4VxWYNhXTUKhnOrSVJ235F3CrUnf1YkUe+lNC/qdanftDHB4E3LTeGeYw5sn904RFEY4OFmxp1v1M4C+AAGvfx9p6pNplqR7GUtoR2FfNTms/NrgD8dHIn5hPHr6u4VYXcPRw3QfGUiAPV7KHhD/fEe68hakkCqhaTekaURHf/S705tBEj1P7/0vWpGjR32HO0AiPIdHk0DNwWePR0AyqTo0tqOY2k6HtkMJpIs9/7kS0NFDDVUfPV0W1/PbsHRtLB5mj19Gj9+yw/vyA4732eE36ZCV9vlitpqGYRgGaOMJLzL/IRQfQPsAAAAASUVORK5CYII=",
        "food-safety-power-outage": "iVBORw0KGgoAAAANSUhEUgAAAGAAAABgCAYAAADimHc4AAAACXBIWXMAAAsTAAALEwEAmpwYAAAFHklEQVR4nO1dPW8UMRA1FZEInH0JtOnSARJfoYVQISgo6EjODhIdvyHY3lxPw8eP4AeEQAPUIIKggwSoQQlXAImUoLlclFO43bV37fWu7SetFEXJ+vY9e2Z27JlDKCIiIiIiIsIYunOT05KRZ4LiX3DBz/A7cyNEpIKz9oygZEMysjt8CUZ+RhEckT90PbP9GYIFzyd/VzK8iULFLkJHOJ24KBiRgpLXgpJ1QckfuCQjXyXDbyQlIlk4cQH+1jz5AQsgWfuaYORdPkGDi+JPCW3fNkt+gCZo8c6xU4KRl8rEH3acFK8ssfGTJsgPzgkLSk5LRtaKkj+0Gr6LTuv8f/fvtM4DqWpCkg0QC4UCoUGOKoFJp325yP0j+cysCJF8cw6xiDnqCUrgzTbOfNtmp+xqCcrmc51ohJItQckjiPcf3kdH4YKfJcWPJSXbkXy75G/whdaVtHtJ2rpaxoQFN/OFhWgkoa1zkpIfkfwc2IxGtEWguBdnPjNrFrREoLg3/J7gNbpzk9NVvQQN/MtWtP9DgIRWlYRAUk5QsqM65tI8PoN8hmR4s+poZCCC0kqA/FNWAq/xkA4E0A938QryFbJiE1Q8/YxvIB/RrdAJlxRhVXdnrTFINELEw6nkKscftY8QbgqCmV0JkLZQyB09QD6DOxZBMPwkZ9xXyHdwhyLAKYu8kBSFgMSRT1jsTI0Jlv6SBkdevHXEdRAhTwDJ8O9gBHBhjpK77Us5Y3xBoYFXKIKk+GnwTtiVCLzTms0LQwUlHIWKxKJPUN0Mgs+AQga3sBJU7ykoeR+UA65CBM17XU/9UKGBGxBBMx29jJqMroUaqzI+QfMAwHqjN2S4xRqrIitB938avSXJK6ix0iXUZbLP2xqrpODhq8aQr2vDuYMaK1Mi1I78VBtuILqQhmusyh5nrx35edHC4eiC16DGypuzoKqhWh0rTbjmSmgs+QcPAJUmfd9Qm4dV3mhvOvl1XuZJjgi1I99mTZZw9LC6QYQz+DTzG9dupm7kd+tOmEnYepWXBStNgurPIxg+azmZ1dMRIKj+PN254xOSks9FzEg/umDkr8ntQR5afx7VriNpNrxf5JB5hoYo+4Hg+vMkFN80QRyIIEvWXPHQ+vPAxrKg+ENZ8k1sD/Ia5I4qR97pLx3yy2wPihrljioF9FHLfGBKtrPK/9Ogucndq1vuqDL0m9llCoAf1yWVIXwjHwC7/FkPDZ1GytyfGxLBS/L3HHC/rWOao9uBdi+utweFj+TvCwBn3LMEgDPyJsZKfNmZMo28zoNQpmNqLK5rjkLoUmLTCY+CzdyRt2EolGyaHJOz9kzZN2ZvoFAJaKcYer59Syd35G2/nj1HTFZdzMREJ3fkS+phFKDxhCtzwENLvqVBMvKi/iJgP9LPowBn3lWbYUNzI9X27yqIAgwAZ981QsQdEyLwaIKKEwIrwUDTvI3gnfDotEF+67AyIaIINf+v/qKEe4qRibU6XBkq+UXSx6oiiEi+efKHRchKW/BOazaYmixnxxEp2YZOU7DXvNiZGoOrn+6AxheK7eMj+Q4vEWd+Jjk9HecsI/nmzM7+zDRdAirjzNcnJ552KAkToSB8kRq07Co98xn+5nUDVJutgfcSePh5cbODlxfvjU+ikGCjOTZ8maak5K0G8R9NZlMbBVvt4WFnDQ5xQR816CgLqW1x8HWya4PfPQAnHnSnqTwBgovD62SCIvkOnXAkv0IEVfYZERERERGB3OAf2EVY0F2V/SQAAAAASUVORK5CYII="
    }
    legacy = {
        "food-safety-cold-storage": "iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAYAAAAf8/9hAAAEG0lEQVR4AQEQBO/7AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAI09k/yNPZP8jT2T/I09k/yNPZP8jT2T/I09k/yNPZP8jT2T/I09k/wAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAjT2T/3vH3/97x9//e8ff/3vH3/97x9//e8ff/3vH3/97x9/8jT2T/AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAACNPZP/e8ff/3vH3/97x9//e8ff/3vH3/97x9//e8ff/3vH3/yNPZP8AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAI09k/97x9/8jT2T/3vH3/97x9//e8ff/3vH3/97x9//e8ff/I09k/wAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAjT2T/3vH3/97x9//e8ff/3vH3/97x9//e8ff/3vH3/97x9/8jT2T/AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAACNPZP8jT2T/I09k/yNPZP8jT2T/I09k/yNPZP8jT2T/I09k/yNPZP8AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAI09k/97x9//e8ff/3vH3/97x9//e8ff/3vH3/97x9//e8ff/I09k/wAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAjT2T/3vH3/yNPZP/e8ff/3vH3/97x9//e8ff/3vH3/97x9/8jT2T/AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAACNPZP/e8ff/I09k/97x9//e8ff/3vH3/97x9//e8ff/3vH3/yNPZP8AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAI09k/97x9//e8ff/3vH3/97x9//e8ff/3vH3/97x9//e8ff/I09k/wAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAjT2T/3vH3/97x9//e8ff/3vH3/97x9//e8ff/3vH3/97x9/8jT2T/AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAACNPZP/e8ff/3vH3/97x9//e8ff/3vH3/97x9//e8ff/3vH3/yNPZP8AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAI09k/97x9//e8ff/3vH3/97x9//e8ff/3vH3/97x9//e8ff/I09k/wAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAjT2T/I09k/yNPZP8jT2T/I09k/yNPZP8jT2T/I09k/yNPZP8jT2T/AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAB+QqU8SsvjzQAAAABJRU5ErkJggg==",
        "food-safety-power-outage": "iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAYAAAAf8/9hAAAEG0lEQVR4AQEQBO/7AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAI09k/yNPZP8jT2T/I09k/yNPZP8jT2T/I09k/yNPZP8jT2T/I09k/wAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAjT2T/3vH3/97x9//e8ff/3vH3/97x9//e8ff/3vH3/97x9/8jT2T/AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAACNPZP/e8ff/3vH3/97x9//e8ff/3vH3/97x9//e8ff/3vH3/yNPZP8AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAI09k/97x9/8jT2T/3vH3/97x9//e8ff/3vH3/97x9//e8ff/I09k/wAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAjT2T/3vH3/97x9//e8ff/3vH3/97x9//e8ff/3vH3/97x9/8jT2T/AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAACNPZP8jT2T/I09k/yNPZP8jT2T/I09k/yNPZP8jT2T/I09k/yNPZP8AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAI09k/97x9//e8ff/3vH3/97x9//e8ff/3vH3/97x9//e8ff/I09k/wAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAjT2T/3vH3/yNPZP/e8ff/3vH3/+aUJ//mlCf/3vH3/97x9/8jT2T/AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAACNPZP/e8ff/I09k/97x9//e8ff/5pQn/97x9//mlCf/3vH3/yNPZP8AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAI09k/97x9//e8ff/3vH3/97x9//e8ff/5pQn/+aUJ//e8ff/I09k/wAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAjT2T/3vH3/97x9//e8ff/3vH3/+aUJ//mlCf/3vH3/97x9/8jT2T/AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAACNPZP/e8ff/3vH3/97x9//e8ff/5pQn/97x9//mlCf/3vH3/yNPZP8AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAI09k/97x9//e8ff/3vH3/97x9//e8ff/3vH3/97x9//e8ff/I09k/wAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAjT2T/I09k/yNPZP8jT2T/I09k/yNPZP8jT2T/I09k/yNPZP8jT2T/AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAADEbpnK3qDt+AAAAABJRU5ErkJggg=="
    }
    ids = set(previous)
    defaults = source_catalog.source_defaults()
    shared = defaults["food-safety-cold-storage"]["icon_png"]
    assert sha256(shared.encode("ascii")).hexdigest() == "dd5b04227abd130b09a3ba6a538dea8b532e418e8cc97419266738e23c8e0573"
    assert {defaults[sid]["icon_png"] for sid in ids} == {shared}
    for sid in ids:
        hashes = defaults[sid]["icon_update"]
        assert sha256(previous[sid].encode("ascii")).hexdigest() == hashes["previous_sha256"]
        assert sha256(legacy[sid].encode("ascii")).hexdigest() in hashes["additional_previous_sha256s"]
        assert source_catalog.source_artwork_notices([{"source_id": sid, "icon_png": shared}]) == ["The FoodSafety.gov wordmark identifies publications from the federal food safety information portal. The Axiom is independent of and is not endorsed by FoodSafety.gov or its participating federal agencies."]
    assert source_catalog.source_artwork_notices([{"source_id": sid, "icon_png": shared} for sid in ids]) == ["The FoodSafety.gov wordmark identifies publications from the federal food safety information portal. The Axiom is independent of and is not endorsed by FoodSafety.gov or its participating federal agencies."]
    for index, scenario in enumerate(("previous", "legacy", "custom", "empty", "missing")):
        store = catalog_store.CatalogStore(tmp_path / str(index) / "sources.json")
        store.get()
        saved = json.loads(store.path.read_bytes())
        saved["seed_version"] = 21
        renamed = {sid: "imported-" + sid for sid in ids} if scenario in ("legacy", "custom", "missing") else {}
        for row in saved["sources"]:
            sid = row["source_id"]
            if sid not in ids:
                continue
            row["source_id"] = renamed.get(sid, sid)
            if scenario == "missing":
                row["profile"].pop("icon_png")
            else:
                row["profile"]["icon_png"] = {"previous": previous[sid], "legacy": legacy[sid], "custom": source_catalog.WIKIPEDIA_SOURCE["icon_png"], "empty": ""}[scenario]
        for group in saved["groups"]:
            group["source_ids"] = [renamed.get(member, member) for member in group["source_ids"]]
        store.path.write_text(json.dumps(saved))
        upgraded = store.get()
        if scenario in ("previous", "legacy", "missing"):
            for row in saved["sources"]:
                if row["source_id"] in {renamed.get(sid, sid) for sid in ids}:
                    row["profile"]["icon_png"] = shared
        assert upgraded["sources"] == saved["sources"]
        assert upgraded["groups"] == saved["groups"]
        assert store.get() == upgraded



def test_mdwiki_restored_vector_artwork_upgrade_preserves_source_identity(tmp_path):
    from hashlib import sha256

    previous = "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"
    legacy = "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"
    sid = "mdwiki"
    defaults = source_catalog.source_defaults()
    expected = defaults[sid]["icon_png"]
    assert sha256(expected.encode("ascii")).hexdigest() == "bb7099a9d063acda402404cb77fd3a556b18c7ce4903e4e9dfa239d5ae53b46e"
    assert sha256(previous.encode("ascii")).hexdigest() == defaults[sid]["icon_update"]["previous_sha256"]
    assert sha256(legacy.encode("ascii")).hexdigest() in defaults[sid]["icon_update"]["additional_previous_sha256s"]
    assert source_catalog.source_artwork_notices([{"source_id": sid, "icon_png": expected}]) == ["Wiki Project Med Foundation logo by Isarra, licensed CC BY-SA 3.0. The Axiom is independent of and is not endorsed by Wiki Project Med Foundation."]
    for index, choice in enumerate((previous, legacy, _LEGACY_MDWIKI_ICON, source_catalog.WIKIPEDIA_SOURCE["icon_png"], "", None)):
        store = catalog_store.CatalogStore(tmp_path / str(index) / "sources.json")
        store.get()
        saved = json.loads(store.path.read_bytes())
        saved["seed_version"] = 22
        row = next(r for r in saved["sources"] if r["source_id"] == sid)
        imported = "mdwiki-en-all-maxi-2025-11"
        row["source_id"] = imported
        for group in saved["groups"]:
            group["source_ids"] = [imported if member == sid else member for member in group["source_ids"]]
        if choice is None:
            row["profile"].pop("icon_png")
        else:
            row["profile"]["icon_png"] = choice
        store.path.write_text(json.dumps(saved))
        upgraded = store.get()
        if choice in (previous, legacy, _LEGACY_MDWIKI_ICON, None):
            row["profile"]["icon_png"] = expected
        assert upgraded["sources"] == saved["sources"]
        assert upgraded["groups"] == saved["groups"]
        assert store.get() == upgraded



def test_first_aid_heart_artwork_preserves_source_identity(tmp_path):
    from hashlib import sha256

    sid = "red-cross"
    previous = "iVBORw0KGgoAAAANSUhEUgAAAGAAAABgCAYAAADimHc4AAAACXBIWXMAAAsTAAALEwEAmpwYAAAHeUlEQVR4nO1caWxVRRS+JXGJW+KCiPSdedUKgolBqxG3EBOh95z3ikRS3pnbGreIEvUPicY/pL8lUTFuIdHgrtFgomhECH+MuBAV8ScKKG4gUgmyVaGYua/Riu2duffNXV47X3ITQtKZc843c+abMzPP8xwcHBwcHBwcHBwcHCxCyOrFgvEekPSMkLReSPpWMPYD05+C8Wj4b4k7QdKXwLhKMC4TAd18Qe+cc20T0cZdk0DiAtWH6ivsU+JOZYOyZcim/tBGSeuVzWVJd5d7Oqd5zQQR0EyQ+KiQ+KOQdCzpBxK/AkkPtHZXpiS1Rf0tMD4IkjY3Yotg+gGYHmlj/1KvoGiBAKvA+HFDjsqRPjwCjK+p2WRqDPT4M0DS6+pvU7BnAzBVlM9eEdC60L9SMG207yiNRMTKybJ6zmi2tHf7EwXTC2F6S9kekPgpBJUOLy+IW2efLJieyMJZMdxxpl0lpoX/s0dWGCT9mqUt9RmGj6tYZBp8tTCpHJ2ts/Tfj/HZdt8/STkPkp7L0xZg3DRFVi7KJPgl6V8HjL/nGnw5LA0wfpa3HUMDoh9qdE2qwRc1RCHxYO7OyqJ+eEAw+amN/CTBB8Yt4VohK6wkamv33LM6FnWc4PX1TYCgcmY5IFGW/mwh/cWC6WXB+FuKo3R32If0F6s+Vd/KBmWLsun8W+afLdi/TDBJYHxqaE8QmwTrMyHM+fHSzl91R6tXx+1rRnf3iULifLuSFjeUA7opJD4mVDBB4qsxJe2e1t657Z4N1Bc58wUXGNe01XCqjb5LXJkHknYkDTxI/F7tT6zt6iWtjUH6F0okNN5xmD4Mp15Ad3qW0d7jnwESn0+Q+lZOu2Pe6bbtAca7TFMxSHzMwiZLr/OVNk97UwKM94b1Gr3TAyrHp2lLifEKsz0HHoGF1cuT9tNissNVwc+qYCXqKuxALipkxL2QngRg+iRRByp3mqWdbLfjpVrl+pEEgfo/pdSytEVlCGA6pI1TDTF24yYqJI2cbwKlMMKSMuO+oW+VNdURE6pkrSWA6aNYjSq9rs+19EFqXjUZQOL7unjFKmXX6/nRi4stqTkWIGo0XbtPYFxm3qDmMAUkvZKqR02I+plFpCz+Ls6GIzqn9fizUveoyQABXquLm9E6pc5wNQvKN5l41HxoEYxbo0VLZZG2laED9Cgmn8zEnSaEldgN3V6ImgHSKzjaajj1eJmahWgQNQw0C/E6fSOM2yIbCWimV2C01XDq0PWS453vT5sEVXbQELBV24iuHq9q5l6BARLfipDPb6fZt7owoCFgt4kDA1GNqHq9V1BM6p1zKkg6HGH/YJp1q/CMOlq+H9Y2El3somOTq9VTvIKixJV5WgnNtDzNAaDpe7+2EbVhiGpEHeN5BQUwPa0jACTtTeOcIOy/t6tNk4K2aRsRjJ9HNaIqgF5BITQ6/F8S8L40+i8zXaWZARstFJbSPexorB6jD35IAOMWdRDvWQYw3R/dN77bcCFOHVB7BYSQuMSUgDCVykqndRsY32i4IKduJESPHtqV5HZB2hCM6+IQYDQa4yogjYQvSb/LVMsOambBAq9AO9mJ3bNP08jPkUbjUZvXCQ12wUfVnSizxpi+1jiw1ivQTrYk/a54o9++JBUSP9SsO5tiNEYP6YxP6/wVGNdEBGx1UvmZpiQVAd1gkPKWxHvOo7kCoi7F2n6kIHr8WRpHBtXji6TyMxVJ2tc3QV3C0vQxoN4uxAuGpDePG32JHLT+Ma5IKj/z+hKdIKp7nbrFOJ8PDw4fTQbyM28fBhNf3QlfLhZyROFSc/mJL6lcn5+tDZyf1+Wg/jpgDgT8onS3ifwMFRLT8pzsHCjV/AsTExDOggATKYzUv4Bu08lPRY4iSen9rN+y1cmnhz0rj/EkFe5VDEjarD2DHXYEKJjeydQ+pv3WHu8JWb0974CLkZ08ZKq9R93gpfb57NkE1MInOxkGF/c1vP7UaPpoJY5U7Y9zCy4GWnS3v/4JnlIdFi5vCcYViQmUtN3yBvEPs77xRS/VM1fGTaYkqAOKRvor93ROS7p4qvKEDZ+VD6YyVj2bTf3RdvgDGJK2ZzUTgOm9JAQYlX51fQeVDtN1I3wN2k3neZndz1c/9ZIBCRBUboyffnBAyc/Mgi9pR+Zn5UPvpPZmkY4g7s8imNxAs5R2hMSfGt5sNXgTbE/aM0FIjCmDY5R+Gxj56qJViTsv8fJEvEUq2UxoD4/76GdzAsx/W6gRXxp5Adl0MwEkLk1TfsbM+Q0rvKYjoV39GJPBA+kk8rPpg58VCcJgYxZXfo6Z4GdBgqiffg3qqp/jNviZkMC0evT0g6u88R78tElos/AAY8wHPwsSIOETpHET/Kw3ayYYd8EvEgkwXoNfBBJgvAc/TxLABT8/EsAFP8faUeDSTm4kgAt+fiSAC35+JIALfn4kgAt+fiSAC35+JIALvl2U457LZnQzY1wBYswEF/yCkwBu5Gd1QYpc8Is0E8CN/PxmArjg5zcTwAU/PxLABT+/dAQu+GP/h1kdHBwcHBwcHBwcHBw8C/gb/iJKwtJtuV4AAAAASUVORK5CYII="
    defaults = source_catalog.source_defaults()
    expected = defaults[sid]["icon_png"]
    assert sha256(expected.encode("ascii")).hexdigest() == "dbb676f90b8551378a11a1f2d3c6efab4d9dff1697c7b400b44e910ac4ce9b89"
    assert sha256(previous.encode("ascii")).hexdigest() == defaults[sid]["icon_update"]["previous_sha256"]
    assert "71e7a425749e2bb1eee9ef7ac8d6483c78b5abaefe7d8f2607f8b8b9a930f9b2" in defaults[sid]["icon_update"]["additional_previous_sha256s"]
    assert source_catalog.source_artwork_notices([{"source_id": sid, "icon_png": expected}]) == []
    for index, choice in enumerate((previous, source_catalog.WIKIPEDIA_SOURCE["icon_png"], "", None)):
        store = catalog_store.CatalogStore(tmp_path / str(index) / "sources.json")
        store.get()
        saved = json.loads(store.path.read_bytes())
        saved["seed_version"] = 23
        row = next(r for r in saved["sources"] if r["source_id"] == sid)
        imported = "imported-first-aid-guidelines"
        row["source_id"] = imported
        for group in saved["groups"]:
            group["source_ids"] = [imported if member == sid else member for member in group["source_ids"]]
        if choice is None:
            row["profile"].pop("icon_png")
        else:
            row["profile"]["icon_png"] = choice
        store.path.write_text(json.dumps(saved))
        upgraded = store.get()
        if choice in (previous, None):
            row["profile"]["icon_png"] = expected
        assert upgraded["sources"] == saved["sources"]
        assert upgraded["groups"] == saved["groups"]
        assert store.get() == upgraded



def test_distinct_wikimedia_artwork_upgrade_preserves_source_identity(tmp_path):
    from hashlib import sha256

    previous = {
        "wiktionary": "iVBORw0KGgoAAAANSUhEUgAAAGAAAABgCAYAAADimHc4AAAACXBIWXMAAAsTAAALEwEAmpwYAAADnElEQVR4nO2dvW4UMRSFXcBbkOtJA0JQsUWIhJQysZM6ayc9zwC801JG6dMh8R40BJItoAsa/oSCEv/dGV+vzye5ymbHc869Hs+1Z1YpAAAAYEK2l+YxObMiZ661tzf/NnLmevzb+BmYMJH42pnL28L/15y5hAkTMEZ3UHz/NxtWU/Sha8jZq3gD7FXt/m4cMKAyGIIqg4uwADANBQAAABgumq01aq3WFD1tbK25RmpNKTdOrTVqodaUUjporVELtSYYUBkMQZXBRVgAmIaCX+ztPdDOfghfYM3HxevFw9//BbjQ3rwLzmy8/f7o+PA5VGdGL+1TcvZbxPTyDcTnZg9DT/ZFm6P2ojH0lNeOyNuvg7M7yeKfHrwcx/Xg0OPM29Tv3kjuu3FLNYFODhdxhUDMeqJrR7EmDM7ujJ+NmfVsuf1n+SGzYcTUjkImUHTkY9aTXb6+ywRKEh9DT1Ht6LYJQ+Sw86uUbL4Mp/tPyvJ1Q6Hjoxfa28+xJvyc6SREPmXOqLoi0YR17HozQfxpTID4wk0gRH49Ewji18sEgvi8JiQ9oOHtGrMdTgNODheJuyzW4xSVsw/dklheuLl9n1C7/12KryuZwL2e0bT4emYT7iyltLKXdArx9YwmkLdn9xz/TLVCYm1nrSMvzjShCeP3ho6/5Q9eKenkFNZyCniKu9/OnAeP7cy5kkxJVZMqmqD90W78cHi0qyTCUVKmSibERL/oLOCs59PMJsSM/aKvBVMsptCMJqREv7gsKFmCDDEkLFHmztNzol9UFpQuwocY0taJV3NEv6gs4NiGwrZHyKU981US/WKygGsjFocJlGhASfSLyQLOrYilJqQMQTHRP4obY1LVLODejJttQuJFOFbYWKNUTeYu324XHi9VVPFZ0BqUKGgTWdAKOlNMZAETuUIiCxgoFRFZUEipgMiCArjEQxZkwiUcsiADbtGQBYnopbkIGcDeluYitZ8byeDs8ezi/2lu36veIW8+1TJgPLbqGc1Q7y9tXdeIiKHeX5wFvdaItIDo7zoLSED0d5sFWlD0d5kFNPMCCu6OBYiBu+PKQiALVH0Rus8Cqrx4XjsAqqKFnHztIKgGCTlxKYEwK1rYSUsJBtXrCWthAdHlyZKwoJgM8ua9xIfqYh76G/uuWodC2+MrpnooC5r4DZvyB0TqPVIayoINMcCsJL9a4N5XH7TwM1qtv1xDev+6eL3MtvD+AQAAUCL4AQxDY/ynJENDAAAAAElFTkSuQmCC",
        "wikisource": "iVBORw0KGgoAAAANSUhEUgAAAGAAAABgCAYAAADimHc4AAAACXBIWXMAAAsTAAALEwEAmpwYAAAD90lEQVR4nO1dy25TMRC1umDHcwU0sZtStRISf4HazEQUWhTVThZI7GhBvD4gfwBlUYmHxB90x0Os+YSCWuAfKtqibkoJmhSEKE0ckdw7tu8caZaOz5lj+zq5sUcpgUAgEAgEAoFAIOiBCwvTZe3gtrbwXlvcNg5/GIftpMLiN21xQzt4qy0sjTarJfZBUarXRo2FZ8bhHnuCXN4B343FF5QDluQbB9eMwx3+RCBraAvbZVubzTX5ZQd3jYV9bvEmlLCwry3eyW/kS/LbR5lQdtUrmSafHjyy7KBnOZo9n5kB2uJL9unugo/nmW01O09+foHtwGMvk50R7fN9nWsL6/SMmLo5e3yiWT1hbG2O9s59kF5UgWOCW492+Mab/BtXT/3TrlE7rR1+6t0WX6tIoLn0+Dqlkd+trWngvIfwhooIhkMPPeF7dUrLTre24/XLJz2zZ1tFhHEOPb51L+v2oSF3PWLA3xADmCEGMEMMYIYYwAwxgBliQAENyPTtVz8cKgswqS2s+r4U/k/QZ9JnUx9hGmDxI6cBlQWYNBY2s+TQCQub/ZiQuwHawWNOA7SF1cyT/2c2rAZnQKkBl7J8H+DrX1vcys8A3ArOgIMkwIoYwGjAxXr9mHb4TpYgxfjjYqs1YizeNw5281yCKkV/CB+VEO3gkXGwNowtat992oJuQwdFdIRT0xMd4dT0REc4NT3REU5NT3SEU9MTHeHU9ERHODU90RFOTc8wCFfkixifARX5KYLXAF309wH8BqC8DxADCj0DQJYgTgMq8hAeDLINZUZ0a2ZqeqIjnJqe6Ainpic6wqnpiY5wanqiI5yanugIp6YnOsKp6YmOcGp6oiOcmp7oCKemJzrCqekZNuGx5syUsbhsHH6gOz19n88eBxyJ6zIddlHRGtBqjRgHD4b99/j8b1mEFTpvoaIyoNUa8V0cFVPQYRfSpGIxwFh4yJ204c+G6r0oDBijNT/mZadrwG6/h0JYDTAOnvAnK5ugk0bhG2CzPSjOPAvWwjfApXtReC535g3BgPYg7bnBzl8MQDGAEzIDim6A73A13c2c6sWv4yHw9159bGtz3dvC9ZivPvbzh/UcSPgu/8YNuhj7cLtSffqMtvC59xSGVypQBMOfSj9598M0Sxo4T8sRBY0cP3mK6i0V4LLTGfkWvwTB/6D8iRSAMHkVfDgKVHfLPxqKFdrCU5UXyOksrpoxkYZ2+NXU8azKE1T0TMpg4e/aYzXFASp6VmgTbOeV5JLiBBU9K+JypC1usY38w6CiZ1R3qyDFQPeo8KluzpxToaFTldXhIlUf+lUKazeAhA0aO6SFNNE+n63qqkAgEAgEAoFAIFCx4CeuD+KDtr8ThAAAAABJRU5ErkJggg==",
        "wikiquote": "iVBORw0KGgoAAAANSUhEUgAAAGAAAABgCAYAAADimHc4AAAACXBIWXMAAAsTAAALEwEAmpwYAAAFHUlEQVR4nO2dz4scRRTHm0gUhfgLD647Uy/qYkDIKeQ/kOy8mnU1kXarZg+CByGJQdZTbou55KaCBBIFD57U8xr1pjeF3Py1Cq4XLxLjj00UwirKmxlMnLD9qrpruqeq3wfmOPO+3656VdX1a7JMEARBEARBEATBg0dXjnSVxReVwY+U0Ztg9DWw+h+vj9HX6LvK4ofK4Mn51V5nWoUQm95d6eT9eTB4Aaze8TbAGsS/weD7sLK4v616CwGLT4PVV4Mbsf//KIPbXdNfbpveQroWXxqW+JTNwE21Sxl9qi16+ZpUpxl7w1SZmhWb3kKoo6kjjaEwvZcfSlUvizL67abMwI3Pm6nqZYduYPGvGTC0Q6OZ1PSy0LiZC6YMfkNt7oHnl/f5/v7Cau9uMP2jw3E5b+pEanpZlNUXWTPPPXVv5TiD/n3K6m+LY+kPUtPLB2KCUE3KAgEDfYwxtJmaXhbq0YuClEnj3Xgkf+IepvZup6aXhWvngjgJGC82vc0HmEAKIPAD8QUkA6QAfJAmKPKMbT7ABNIEBX4gvoD0AVIAPkgTFHnGNh9gAmmCAj8QX0D6ACkAH6QJijxjmw8wgTRBgR+ILyB9gBSAD9IERZ6xzQeYQJqgwA/EF5A+QArAB2mCIs/Y5gNMIE1Q4AfiC0gfIAUwUxWU2+hEeyWzGTKkItObVd7qZ/pHs1kqABuX3qz6Zle9SRtVZ6gALsakl4WOYnJBhrVuoI+FSG+o3gRFpdfxuI/HgYfR2dsvlcXXOgM8WLeh+cj0ugUx+i1nQ7ecGsRzj+f57XUagsj0stCBM250waT8x9n6+p66DHUj0+sErCBWOntl9FqdhiAyvU7QIeTyZ2/xz4dX8LE6DanI9DrRtb0ny6Y3dXR1G+pGptcJtbo4R+dg/S+/wC+aMKQi0+t3C4nVJ8DihrL4NXc6XRn9e5OGOpHpLUVVQVCzodj0JmcIItObnCGITG9yhiAyvVM9uLzQ691R+H2L19usl0VZfKbK0f05u/RAYY0y+HOb9RbSyY/crwx+V5ySuFH4GwM8yBjaaqveXaE5dapJvBn69I5Xq5H4adv03sL+1cUDYPTrNIfuee8me4GRMng29C1UsendnfX1PWDxZZqk8jBxczpe4EIoi5+FmKGMUi9nhltrLUxFq3+j+Rj2qjFTPHPZebZ3OEm9HKOaVOkuzT4fQ58ufCgGf83y/LYU9fJtaPk0piW+k1yMheF4Gn8s/j18L0W9LOMOrFwaO9Qk150MrpehxqbXxdBXnmZ2lMHzkOsHXX5/bvQyc4WpmZddF8pj08sb4m+gvTqaW8cNGjf73pWprH7XoWl4JVW9LoYKg1X77d5xtmkwuE1vranqbcwQtbfgskRo9JmU9TZiaGQG/2Brk9U/zC0t3ZWy3toNjdPYaXFcDXApdb21GaLRg1MHZv9L5TfaoHfqhuilZTxuvuJuBi/R99qgd2qGRtfI0+s698aoJ81scfMwKemtbIheOGjYRYsT43n2s8rg52W2BCqjf3LZDpiSXhdD9fwViMGtEGZi0zuNV/syZi6FSuPY9LLQBtXpGsJ3Onl+Z1v1sowWnqfwnyzUeQ3Cj5tj0+sEHdsJZWS4VdzoM8HfGCPWy0IjBzq2U7EGXaZZwqATVYnodV/kNnrNZ7WJluXojy5pceLQC4f2it4A0NBLWXyVDi+M59avg8FfwOD3yuhPhgchjF4bLkiHWBNtmV5BEARBEARBELLk+RciVfpWm7FCCgAAAABJRU5ErkJggg==",
        "wikiversity": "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",
        "wikimedia-commons": "iVBORw0KGgoAAAANSUhEUgAAAGAAAABgCAYAAADimHc4AAAACXBIWXMAAAsTAAALEwEAmpwYAAAErUlEQVR4nO1du24UMRQ1LRJPQZFk115IBBUVBdQoCns9ISRBq9ibAomOBMQXwD/Q8RANJVI6IBI08AF0CAICPiEiD6qAFt0NCBLIzozHz7GPdJtkZ8Y+x897r2cISUhISEhIsIDRuYkmlXCDSlimgq8wwTeZ5L2gTfBNrMt2nWAR6+hdY2p0shEm4D6TfMs5YdK0IPCDCXjS6nJGfACTMM0k33BOjLRrVMB6U2RTTslvSrjVbxEeEMIc9QYq+E13LT9m8uUfEaz3hJH5diPGYYftYVTwtaaYGrYmAJX8ketKM//sgRXycRnGJHz3oMI9z2wLV4PGBcB1fl5hqID3OEecvjZ1gASOsfn2QSaymf6+Jl+EBeMFwg1JLvlXLx8mNQPtZkeo5B8GCwBPzRckvxDTpKZgXT6b1/iMFwI3IIMKgV2W1BRjOBwNFmDdeCHyxkFSczDX9XdeAMdwXn/nBXAM5/V3XgDH0FL/E3NwigpYwknjly3h36wVoEw8wTN/fOX6I9FMwOo/FwtYLSKCCQEaZeIJjv3xleuPrX3AMmrJeAE0xRNc+eM1CMDX9q4UXzNeAJ3xBAf++Mr1r3oDXQIwXfEEy/74WggwojmeYNMfXwsBqJl4ghV/fPACjJqLJ1jxxwcvAC0ZT/DNH18HAZZV4gm++ONrIABXjif44I8PXwChHk/wwR8ftQAnO+OHkgCmhyCRzex9LVwZLABfIYYRfg+Q/HkeiTjh7r6u0Zk4SgV8HPz8NAkXGYIW80Ts95Iun8XhCA1bfj75aO3rxDCC7wEjfTdE2og5EwDBBH+Y35rLGRVwj1hA8D0AgS6DvNVQKfIl/0rnLw4RC6iFAAg2B6BlKEJ3tGxfIpZQGwEQGEypHpCBRaKGfbSbnaWS36ECXjMBn5mEb9vGP1HBX1EJt/E3+NtaCoDA1qsyHPWHHcEzogDazcaZhDclnveWdrNOLQVAjHXax5mEu4WD8hIeq4z5Q3LyGBPwUrnHSf6ilgLsyI6QfIEK/mzbJd2Pmm1QCe9wk4XrfFWff6MLZ5iALxXIL2RBC2AKOI7/NxUnCVAv8lMP2IWW4OdwsrZFfhLAYctPAqi3/C1Mi8RrhiYn96Ox+fZ5zLJQefUCiX0SbpUgf3svARf2uhf+r+wQFrUArZLk4+913jNqAVoGyFe5d5QCtAySX/YZ0QnQskD+389KAjgi/zeSAA7JRyQBSLlNlk7ykwDELfnRC0Adkx+1ANQD8qMVgHpCfpQCUI/Ij04A6hn5UQlAPSTfCwFsvLCJekq+lvMJLvP7QyZf2/kEV/n9oZOv7XyC7fx+Ejj52s8neJzf3wvcih0UryqAqfx+FrgVPp/gY34/C9xKnU/QIYDW/H4ZuJU9n6BLAC35/TJwUzmfoFOAKvn9LHBTPp+gW4DS+f0ycKtwPsGYADn5/b3ATcv5BCsCJBRAEsAxkgCOkQRwjJg/wOAFTPvzExz68xMKwJQ/P6Egkj+f7+rx5b6foAXJn897qt9P0ILkz+fK30/QBnzle9SuZKn2/QStiN6fLx0LELM/n7kegnaIIKaGVU+G18aExUk4Mn9+z7tlaEJCQkICiQE/AbQtQT1FdkI7AAAAAElFTkSuQmCC"
    }
    legacy = {
        "wiktionary": "iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAAD2klEQVR42rWWT0hbWRTGf/clMTFFSdQGWypxo1IRUyLM0E0ILzF0XaWCXRXEjTt30l2hy7gy3Qhus7AIBkQphSQ4gppSWtJ1QcFWI3Wm0lTNe3lnFtO8SRpnKFPn7u6/75zzfefecwAQkZiIbIrIufz8OP+GFQPAMIxRwzD+EBGpVqs/jV7DME3zdxGJKxHZAX4BTMDJ1Ywa1rY6OjqqvH371tnR0aGuX79OIBDA4/H8J9Tz83NKpRLHx8ecnJxIKBQyyGQy4vV6ZXR0VJLJpLx//14syxLLsn6YltrZ/f19mZ+fl3g8Ll6vVzKZjDgBWlpaePToEbFYjEAgwDfhf9hzpRQAnZ2dTExM0N3dzatXrwDQaoeGh4fxeDykUin29vb+ItI0m8Cq1SqWZTU5YFkWbrebmzdvMjg4aBt11i4ppVhYWODx48f4/X6CwSBOZ7PmDofj0ig0TWvQouaAvepyuWhvb8ftdhMKhUgmk0xPT/P169eGizMzM0xOTlIsFu2IAFKpFA8fPuTs7Ayn09lsAGBgYIC2tjb6+/vZ399ncXGRd+/e2fuFQoFnz56RTqdZXV21+TdNkydPnrC9vY3b7baN2gY0TaNcLjM0NMTc3Bwul4v79++jaRq5XM4+/OLFC/x+PyMjI2SzWZua169fc3x8zMTEBJqm2ZTbBpRSXFxccOPGDWZnZ23R/X4/6+vrNhVra2tEo1GmpqbY3Nxkb28PEeHly5eICJFIpCGrGihSSiEiVCoVLMvC7/cTi8XY2tri5OSEw8NDisUikUiEe/fuYRgGuVwOpRQbGxt0dXURDoebxf8+n+sF0nUdwzDI5/MUCgVM00TXdYLBILdu3SKbzXJ6esrOzg7RaJSurq6mjGrKQxGxQ4xEIjgcDvL5PJZlEQwGuX37Nkop4vE4u7u7rK+vU6lU0HW9AfgfDdRz2NvbSygUYnl5GdM0efDgAS6XC4BEIsHKygpPnz6lpaUFXdcvfx/1nteoUUpRrVZpbW1F13U+fPhAqVQiGo3aF2OxGEopisUid+7coa+vz37h9a/cziKPx4NSyg6zFkUikaCnp4dwOMzdu3ftbyEQCDA2NobP52NsbAxN02x6a1gAZDIZ8fl8kk6n5eDgQMrlctNv+eXLFzk7O2taN01TPn/+LIZhiIhIuVyWg4MDSafT4vP5/v5NK5UKS0tLfPz4kfHxcbxeb4PY165du5Rfh8NBe3u7Pf/06RPPnz+3hQdQpVLp4s2bN65/Kzj12lyWdbW9ywqOEpFt4Nf/q2R+X/StKyj6Vn3Rp65t+U1EjCtoW4z6tuVPe75uZhHQJFAAAAAASUVORK5CYII=",
        "wikisource": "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",
        "wikiquote": "iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAAFJElEQVR42qVWW2xUVRRd+9zH3JnpTGlLwRAwCkh4PwRsCVVM1CJEkwLOhESkFKRYoVXgQz+MAyQSfxoeRYKGKSVgIDMhkQh+EKKUpsgbggiJoCiPKKGUzkynM3PvPWf7QcszmFD3584+a+/sx1oH6I0xEwD65OuT+XXbzm5ZFj09AwBiMdYeDRW9QKdQOC4ARtbSPwoU9luiG8aWD6MnS8JhkpEIP4RJ+B+2dPuxYQabUW+gqCydunORNZQ3vDfuBjODiPjpEkQiAgBKrg8spoC2TlN8qnXjovqa6PHBHsOzz5tXMCLd0fbt33kTKkf+Cl69mtTTJKCeqkqXNlZagWCTY2eVJuXiwxsqG2u3ninXPcZeImE6tl3RsHD896FYTIuHw/JJMyAgIroLIABMM+oC3pdqB66YVrUzl0ms1TRDSEJ9WV3TxIb3Jxxwpb3DygsKIv64+uuTRjwcVgATPQ4cEkBc3ndN0zF5dD48xi4Ag2C7M3Fi05XSZdE9VqBwtt2Z3G8U/FExesDbI3TLbBUkvELJ1+oXjDscCrEmHhk4A3GJidX5mLBwAMau9APNLgKaDqUMGL7h0MUuvPiWzyTrUyfTeVto2oxM+/Mvf7Vk0i/KcQ/68gt1h3kmACB0f03vgo+d58eoqlXIOC3IukfhtB3CqKoa/LjxJgyahVzncZj+EliDaw5vfPeSlM4e0x8UpqA5AEAGH5DSAViVVW77yYqHqWcGDEyrtCC1JkgRQVd2DNLZQcg5k6BoM0ZVrUXzhg4wfQ7lKgItxMiQKYC9bi4LEKYCIQ2ME9l00hW6MSRPPlN499BCIQ0gRptWAUnvIHVHIpWUSKUYqaSLdIoh5XKMmjcOA6cehMxeYtKGwywc2reg8KxrZzpZ8pDRc6f29fvoKincBlERUab4boJ4z4GqV+Aqhu0AWVtDOgNkHR22rcCwAP1VxMMSoIvQTQHDGvTCkOcSYJVgwXmeoLfALDYzCtwliAwBEXiEKvgJt813naTxY8vc//5+KOkSbj34xu3molBPDDVDFwTTBCxTwucFLNOF6REQnAVwCKGYBuaRcG0FJ3vt0pE/8yFEPjE6nbTTbqdsrwD5FLOjIFLdLYpLgAmdvBeCY8jroyEQ1BAMEAIBHT4/gUQ9zkfP4VrLG9CtoQR5EXb75bY7ifG66c2DoN/P725tS1v8LAsUgfk2M996oEUE/LU9C10uhK4i8Jrn4PNehcc4Dh0f4ELTZyirKYAQa6AZgqEacSFuK5YVummBmFuBuISrTbb8+TpL97IYELgNAPpDjT63Mw1gDYbWroee88OHBE5904WSuv5QYjc8vsnIpY4hd2VL2Yrtw1jRHDuTkLbt7gEAdlS50HRIpVo3zRyWC8VY0x+fZkjgckMSQPIeVZDmAJyDnbkIKebSqf1dcsrsL61gQWEundjn7XetZXnjyTFK01/PJNpdTTN+AADEHxcc7uahB8iuWeLounYgGfI6bnls5fprpbWNXxiWf1a2K9khGKuaV692XaHX+oJFASmdw5mc8zMAisehnpqupy6Lzjf8+dtdJ6tIqkUtG+Y3LW08O9009O+IhOlkMhUNiyfeo+unFpwpN/v3FR5/PROfPrJ+wbqa6PHBpmbu9wYKh6cT7Tv/yRu3oDeC8x+SaUW9wT5lXamOC+lcZvrW6pIbzLgnmb0T/VBMA5iEa8z1FxSXdaWTV6WtqrZWl16PREA94L237m9L7Y7fgnXbzmyu3XbqzSd9W/4F/wBW/TuGobcAAAAASUVORK5CYII=",
        "wikiversity": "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",
        "wikimedia-commons": "iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAAEv0lEQVR42q2VW2xVVRCGv7X27ZyeAxaQcnsBGtAWowmIQSEokhiESCTk1FAvlFDbUi+IETEYUo4PEB+MDwiUFqpUQNMTfUCFIIlaSFRIfDKgESElghCgQC20PfuyxocN9BDEqnFedrJmzf/Pv2fWDAxsCoCnt4yietMLN539A9MD3mhoUIDC88fgJtdRs20GIDQ06P+H4OgkBQiuNw8vPRjCt8i8k4ydov6Z/IH8z7QWkQ4OIaYcy1WYYCmN1S1k2ixyFdF/V5DJaEBI5V/BTU7CBAYT9mDMs9RuHkOuwgyUpHV7lyiOVhjq3x+JiaYRBV24iTKMuYjpXUEyOEliWsjYRzQn282/VdCf1XAu01TTgJgsYRCidAl2agVX0qNoz4a0Z0MybdbtlKjbnEl/EZWQabMoPyKcGbOBRLqe0AcxFxGzBxM201R34Kb7f0OgrrWgzcWhFhuW52+AA5wZnQC9Ds0ynKSLVuD7ecQ00qvfYPuSfJxbP8nNBJk2iyGXNKidKIYS6AW0VHffoqyuaRrCcyhrDhKNJZFW9F3ZhUgVl4aYws6ybgLPVURMnb8M21uJ7Y5H/FLumf0rMyuitsO7+8pBlWQy+ufWt3+T9OR9pN1zeIkHCHoH4yTuxYRnaV18mEybxdGc9CsQUSgFNVuGofX3uInx+Pl2ouBrUkOyuq9rqWmsbUFd7wlB1zXVGKeokZ6uVVjOfLzkdPy+E5hoGk21nYiAUmIDkMtpIALmYdmlBAFE/rsYOab8njJjFzl74LEzSLWAjBbZNtdKKBXlc2LYizbHCPwZaKuUMJgLtJLLWUAUExy5VkTLmYqThKtdR3DMV2rTi1cEFm30Bi3phH22CArohIrNzfVLluW7n1KAZN7roFh+IlVchpH7gdbrmDFBNhs/FBNNiF+H7iB03pTa5pLhV8+vL9qxuj5QirxIAOAp5STy3fUllesPnBtcspIwuIS2OoAyJJxQiKlv1CGejkWYCDBDEfMQtvdEoNy7ReniCCINlgbLQChKDwkcrwzLeRIl04E74ljSBZNWxbMGUWSzBqU6sB0Q/QdiVSUv/z758oevfe6J+WywiAVKC0oPErETYnZf2v7qF8nOrimIVYXQjW2Dto7H2YsCJGbK5OKvkh8J+kCiWdja7dmx6rS9bNvDaxasOdgLH1tIj4309MFHqxc2HLJqmue8fteFs9jaBTOLwAfM0ULMGLg8ExfZhPsIwy4SaRdjXlZ1GxeG6WHfnBg5vrwKFu2/b/a8/ZNmz1sMlR0jxk2MikfszZ4ZvRAxy/FSDqHfhZIvCzFVwebSZNcKdS0tOG4V+Z6rwLco9YMThDuD7t7jDB+2CwWc66x0BiVLA9etRMwURKbjpVIEvR/Q+PySGKu/yLFl43+ECRvw+07heCmUfhRFFLico7vDqMj3VBh4jOwwQdo/TxQJMBvHS+H3nsLPr+3H+qtZdJ25ZutMbGsX2hqDAvzeC2jnU6Ko+Fobd2HCBXhFdyICUXgaCRfRWHOwMPvbjOsGDVlD9YaJeOn1GHkc20miNUThtQlmg4kginpA7cXvXs3Wl365ETvgTi7ctbXNc9H2QiL/QcSMAxWBOonjfEcQfEJz7d5bYgrsT5YwJ90m86/jAAAAAElFTkSuQmCC"
    }
    expected_hashes = {
        "wiktionary": "abb9a986c06264ef30d11d9dfe1a344e184469ea2da8ba9656584bbd8db09f4f",
        "wikisource": "e0ad5500fb17ec41399917613297a751fc7ed33173433476da74baec9acf8370",
        "wikiquote": "7de2f7e0a31fe0c00fae9058dc73dab0c9621ffbfcc9fecf71a9b66a2221b310",
        "wikiversity": "9b8c71c69feec72c185d1cede7fcc0c90763a1042c60959a59f8891aa5afbd0a",
        "wikimedia-commons": "b76434a35dfe0f446592763da8cce0687540893ddd079f001d9a1f82917a2fad"
    }
    ids = set(previous)
    defaults = source_catalog.source_defaults()
    artwork = {sid: defaults[sid]["icon_png"] for sid in ids}
    assert len(set(artwork.values())) == len(ids) == 5
    for sid in ids:
        hashes = defaults[sid]["icon_update"]
        assert sha256(artwork[sid].encode("ascii")).hexdigest() == expected_hashes[sid]
        assert sha256(previous[sid].encode("ascii")).hexdigest() == hashes["previous_sha256"]
        assert sha256(legacy[sid].encode("ascii")).hexdigest() in hashes["additional_previous_sha256s"]
    for index, scenario in enumerate(("previous", "legacy", "custom", "empty", "missing")):
        store = catalog_store.CatalogStore(tmp_path / str(index) / "sources.json")
        store.get()
        saved = json.loads(store.path.read_bytes())
        saved["seed_version"] = 24
        # Commons has no configured archive identity. Use its canonical ID.
        renamed = {sid: "imported-" + sid for sid in ids - {"wikimedia-commons"}} if scenario in ("legacy", "custom", "missing") else {}
        resolved = {renamed.get(sid, sid): sid for sid in ids}
        for row in saved["sources"]:
            sid = row["source_id"]
            if sid not in ids:
                continue
            row["source_id"] = renamed.get(sid, sid)
            if scenario == "missing":
                row["profile"].pop("icon_png")
            else:
                row["profile"]["icon_png"] = {"previous": previous[sid], "legacy": legacy[sid], "custom": source_catalog.WIKIPEDIA_SOURCE["icon_png"], "empty": ""}[scenario]
        for group in saved["groups"]:
            group["source_ids"] = [renamed.get(member, member) for member in group["source_ids"]]
        store.path.write_text(json.dumps(saved))
        upgraded = store.get()
        if scenario in ("previous", "legacy", "missing"):
            for row in saved["sources"]:
                if row["source_id"] in resolved:
                    row["profile"]["icon_png"] = artwork[resolved[row["source_id"]]]
        assert upgraded["sources"] == saved["sources"]
        assert upgraded["groups"] == saved["groups"]
        assert store.get() == upgraded



def test_practical_action_and_archive_artwork_upgrade_preserves_source_identity(tmp_path):
    from hashlib import sha256

    previous = {
        "practical-action": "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",
        "internet-archive": "iVBORw0KGgoAAAANSUhEUgAAAGAAAABgCAYAAADimHc4AAAACXBIWXMAAAsTAAALEwEAmpwYAAADcElEQVR4nO2dy2oUQRSGSwWXBgVBTVLlhBhB8C2CmXNGBZUmVTN7QYOCunCZFxAvC3Hhzn12UfA5jPd3CMZoNlEilQQEL+lO5vKFnvNBbXv+//zVp6ubmm7nDMMwDMMwDMMw/uB0Z+ZsiPo4JF0KUb+FpBs29P812KrRkk/yaKwt5/c+oebnD4Ykd0OSNSu47m3SRfnpozw9VxSHd118n/SVFV57crb7pK9zTSvXP0S5Z8XX3rbaqHeq93xrOxu9n4Cy1piVqfLZn+SJzX7ty0IjX5grtB99awFon1Z68qbCGaCrFoD25wyIulIlgB0PUnqAISd0Wz8LoDssABgLAMYCgLEAYCwAGAsAxgKAsQBgLAAYC6AGAdjDuNSvh3HytTwAexy9wT6O3toB0UcRwzt80gelAeStFCHJD1psqN2Q76OpdcZVIW+l4AVrrYaPettVJe9jyVspaNGhNkMWd7UtZZsDvt26brvhtJvCr/l2674rikNur+StFD7Jw3wFtyWqVin8aq5Vrlnlnr8bygS4mhNo/7gAGNw/LgAG948LgMH94wJgcP+4ABjcPy4ABvePC4DB/Q9CQCPf/EVZyM/Py36vbORj5GNV2ptfgdoH0JiVqRBludvC/zWiLPcihNoH4KMs9Lz4v8+Ghf3uHxfgo66g+/Nh/7gAbwHQAYi1IDKAhl2E+R7YsGUoG8B+BvePC4DB/eMCYHD/uAAY3D8uAAb3jwuAwf3jAmBw/7gAGNw/LgAG948LgMH94wJgcP+4ABjcPy4ABvePC4DB/eMCYHD/uAAY3D8uAAb3jwuAwf3jAmBw/7gAGNw/LgAG948LgMH94wJgcP+4ABjcf9me/clO84irKRPF9EjX7wPqFp/0446zILauuJrik1wrCeD9AETs/G0ZH/WDb7eOupoxVlw45qN82rkFyWLfhfgoc2V9cPMsaevVOrSjiWJ6ZHPmR/1c5juk5o2+CxrtNMfshU76rwDWx4rWqBsEIerz8tkwXMMnfeYGxXi8fKoX/2AMNRk+6ZdQ6Ak3SMKsiLUi3fpaXlsuOgIf9VYWQM/AwH6qcM6RjKfmpWFsRz7qio/acvuByaJ5fPsDcOvDMOtDkhe+M3PS7TfyMiwkvZlvSHySdzV5x9xqvsP1UV/mdf7AlpqGYRiGYRiGYbi68gtihVsUJSkLzwAAAABJRU5ErkJggg=="
    }
    legacy = {
        "practical-action": "iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAAD8klEQVR42p1VQWtcVRg957v3vTFga5Jaa4ixie4CosVFk9fFCGKhSxdvoSgIQnXjvguhBH+B1YUrNwYqjhVXtRupsSVTRiJUNAhSpDq0lYaCmyYzc+89Lua9ZBIVmn7wNvfe993vO+d85xL7CwLQwsLCNICXSMbtDVIAvKSr7Xb7Zn3W9pO9LMvhebNTWZYtm9myOXfenDsPctl5vwyzcvSsx0OEB44KQJJEQAAgqe7kKAC0Wi0BgD3MBSKnK0i45xOBp+tjNab7wR/NZtMNQrhkZi/HGCNJV+0nM7OU0k+Z98dXVla2AHC/HajX6x1EVSXJ0QJZwXRkC3iyXrP9dgBgEsBEjfmu2yVIOmT9fg3Tg3NQliUBwPJ8CsABpbQXYgKQc84DmK7/2TfJSmnazBogEwAKkKp2JCWSEDm3rbiyLN3/JZufn9fS0tK2IqokczSDJJkZkNKtJOVmdliSSMLMnt2L6wPKH6Eoik98lr0TQhiYWZZSuiRp2jn3XEpp4JzLYozf9ra2Tq2trQ384uLim2bWAxBCCDCzhpnlMguI8a73/s+NjY0b6+vrfQCk2VRNKEmA/FXDDpBSqtefyrLsAIB7BmBS0jmaXcgbjQsi35Z0EDG+IvLrEGNnYnLyclEUJyspzqaKYJIgeZNSd1RJAA5VaoO12+0PAfwoCZBgZpdXV1c/Wl1dfYvSOTN7lGRB8tOiKI4DmBjRJRTjbQB3quTUMMZry7CyLHOZuZEKxirimVL6RtIgxhgBPC7yVQB5BYOloe5/AfDHyMzJzDzJmZq4uGuaSLVarVgJYBNAADlGs/uMcRbkwQoGSykJZqclzcQYQdLVUmUlVf8f07hjXOSEpIxASin1AGwBaIzW483eE4C0Z/Bq0/vXoJHsA1BZlg7ka34YJvJzSredcyYp1fXElAYxxrBroiVEafbF06czP5IYaUj0ycUTJ9Ttdo+ZWTOGsC7yq7+npj54rNv9zA2x1raZmWWVB23nGfo0Z/z165N+j7wA6VYM4Tt4f9WR74cQ7ly7du1es9l8pE8eraCoYzPGeFekJ3CYQFa7KoHxLMuOeABu5x0hBNzodDpXduF29qzdv3hxPG80nqh8R845hcHgi5DnZ7i5OZbl+Zckj8UYkyQjeSD2+zPWarX6BAbbr5INaWk2m77iyGFpKZGclDQhiSAlgIn87YeVlTudTud3SLeqAlUVmyvL5qwoineV0gs7KtbJhYWF1weDwRiAVJYlAMA59wzJcZIiYATgyY26MEl/kaSRMFJmBgLPe0k9OndmRAljZsZer2fV450wlOHPIt8wIEhilBzJKyOEf9wP4XuTegIQQ8gI3PwHpZwW7bE+1mwAAAAASUVORK5CYII=",
        "internet-archive": "iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAAD3klEQVR42rWWv09USxTHPzNzf+xeYnBFshiigQsxgQJCoLEylv4RNPSU1r5K/RtsrOz8E+iAigqyJPJDCMkGEkJ0o2aXnbt3jgWZ8S4Pi/de3mlm5szM+fk9Z0bleS5USCmF1hqlFGVZMhgMsNZyfX1NvV4HoNfrkSQJaZoSRRFRFAHgnENEEPktMqoKd84FgUVRUK/XuX//PouLiywsLLC0tISI0Gq1ODg44PPnz3z9+pVOpwNArVYjiiKMMSilbgz2HiiliOOYsbEx5ubmgtD5+XkePnzIXfTz509OTk7Y29tjf3+fVqvF2dkZvV4P59yNgpmZGbHWMj09zfr6OtPT02RZFsJRFAVFUTAYDIaEG2OIoog4jjHGYK2l2+3S6XR4+/YtrVaLer1OJCJEUcTFxQWHh4d0u90hC7y71bh6j0WEsiwREbTW1Ot1jo+POT4+Jk1TnHM3OVBKYa3lxYsXPHv2jP9CGxsbfPjwgVqthoj8ViAifPz4kYODAw4PD7HWIiI0m01GR0f58uVL8MIYw8zMDFdXV1xdXaGUIssy8jxna2sLY8xvjXmey9OnT+XBgwfy6tUrabfb8vLlSxkZGZGRkRF5//69nJ6eSp7n0mg05N69e7K8vCztdlvevHkjaZpKlmWyuroq7XZb1tbWZHx8XGZnZyXPc4mqEJ2YmGBycpKpqSl2d3dJ05Q8z5mamuLx48cAlGXJkydPmJycJM9zxsfHh3iPHj2iLEu01jjn0NWk+VDFcUxRFABorRERkiShKAqstcRxjAeHR1oUReFuFRAaQEQwxlCr1VBKBQRorQOvVquFS1WeMQbnHEmSoJQiSZKhpAcFWmviOAYgTdPA8xeSJAltwJ9LkgStdfC0Og4pqIbpT+s/zW/zbu9p/mfS1Trw1eucQymFcy7wyrIMFvp5WZZDd6od9W8eOOfo9/sAYXTOYa0NPI80v18URRB227g7FXho9vv9AE+vwI9esD/nMX/XufAe+BD59mCtDfDr9Xqho3ql19fXQ+eNMUO8Oz2ouueF9/t9nHOheHzMu91uqBfP8yH0cA5tvdFo/OUXSZJQliWbm5t0Oh2MMSRJwuXlJdvb2xRFEeoiTVN2dnY4OjoiTVO01hhj2N7e5vz8PFS2yvNcfOJev37N8vLyUOX2ej0GgwFZloUuWZYl3W6XKIpCVfsQbW5u8u7dO7Isu2knSikGgwHNZhNrLe12eyhR1Q/A7Y9BFdreK+cczWaTb9++3XwIjDF8//6d58+fs7CwwI8fP8Jj8U/IG7GyssLR0RGfPn1idHR0+NG/3aj+DYnIUH38AqZyX/Av/vAiAAAAAElFTkSuQmCC"
    }
    expected_hashes = {
        "practical-action": "07ed5d2d57a7d0fb5b5f003be1720dd90673320ab3c7fbbe7fcf716cfe97cd03",
        "internet-archive": "e2121aa9fc5eda32941ea946994f66f33b81ac3bed8a921a9b789822f6d08341"
    }
    ids = set(previous)
    defaults = source_catalog.source_defaults()
    artwork = {sid: defaults[sid]["icon_png"] for sid in ids}
    assert len(set(artwork.values())) == 2
    for sid in ids:
        hashes = defaults[sid]["icon_update"]
        assert sha256(artwork[sid].encode("ascii")).hexdigest() == expected_hashes[sid]
        assert sha256(previous[sid].encode("ascii")).hexdigest() == hashes["previous_sha256"]
        assert sha256(legacy[sid].encode("ascii")).hexdigest() in hashes["additional_previous_sha256s"]
    for index, scenario in enumerate(("previous", "legacy", "custom", "empty", "missing")):
        store = catalog_store.CatalogStore(tmp_path / str(index) / "sources.json")
        store.get()
        saved = json.loads(store.path.read_bytes())
        saved["seed_version"] = 25
        renamed = {sid: "imported-" + sid for sid in ids} if scenario in ("legacy", "custom", "missing") else {}
        resolved = {renamed.get(sid, sid): sid for sid in ids}
        for row in saved["sources"]:
            sid = row["source_id"]
            if sid not in ids:
                continue
            row["source_id"] = renamed.get(sid, sid)
            if scenario == "missing":
                row["profile"].pop("icon_png")
            else:
                row["profile"]["icon_png"] = {"previous": previous[sid], "legacy": legacy[sid], "custom": source_catalog.WIKIPEDIA_SOURCE["icon_png"], "empty": ""}[scenario]
        for group in saved["groups"]:
            group["source_ids"] = [renamed.get(member, member) for member in group["source_ids"]]
        store.path.write_text(json.dumps(saved))
        upgraded = store.get()
        if scenario in ("previous", "legacy", "missing"):
            for row in saved["sources"]:
                if row["source_id"] in resolved:
                    row["profile"]["icon_png"] = artwork[resolved[row["source_id"]]]
        assert upgraded["sources"] == saved["sources"]
        assert upgraded["groups"] == saved["groups"]
        assert store.get() == upgraded



def test_archwiki_artwork_upgrade_preserves_source_identity(tmp_path):
    from hashlib import sha256

    sid = "linux-docs"
    previous = "iVBORw0KGgoAAAANSUhEUgAAAGAAAABgCAYAAADimHc4AAAACXBIWXMAAAsTAAALEwEAmpwYAAABfUlEQVR4nO3cTW7TUBQF4Kzk2Z6wABiEJdSGMThljVlaq5YNgIwYRFWRjNT43NTfJ71JRtY58Y/k53s4AAAAAAAAvGL4Pn5o83hu8/jz7zovvwlrA0vQ3Tw+dqfp1+Vqp+mpn6fjFsewa8u//WX4SthQm6fnfxXgTChQgBKClyAlBG/CSthQ+/b1Y3eaHtaW0P24+7zl8e2CEgpQQgFKKEAJBSihACUUoIQClFCAEgpQQgFKKEAJBSihACUUoIQClFCAEgro5+n4543Zijdry2tQm7/CJbR5PF/jGHavX1nCsiVm92FdQ6+AnN4l6DbC79yE31a7//LJBq8Q4QcJP0j4QcIPEn6Q8IOEHyT8IOEHCT9I+EHCDxJ+kPCDhB8k/CDhBxlVEGZYR5hxNWEGNoUZWRZmaF8Bxlbu3HAxt3TVrrorrt3NTR3+Y2TapmsvWyfbyqGBobPh/X+/0FaMzcwVsIPvF5oC0gWMLkFJg5tw3uAxFAAAAAAAONyO3yDoa6VKrxS+AAAAAElFTkSuQmCC"
    default = source_catalog.source_defaults()[sid]
    artwork = default["icon_png"]
    assert sha256(previous.encode("ascii")).hexdigest() == default["icon_update"]["previous_sha256"]
    assert sha256(artwork.encode("ascii")).hexdigest() == "cb43ea88ece3f83152ed0430bf8be3a9c53fb2eded719b0fd265a28bc53f989d"
    for index, scenario in enumerate(("previous", "imported", "custom", "empty", "missing")):
        store = catalog_store.CatalogStore(tmp_path / str(index) / "sources.json")
        store.get()
        saved = json.loads(store.path.read_bytes())
        saved["seed_version"] = 26
        row = next(row for row in saved["sources"] if row["source_id"] == sid)
        if scenario == "imported":
            row["source_id"] = "imported-archwiki"
            for group in saved["groups"]:
                group["source_ids"] = [row["source_id"] if member == sid else member for member in group["source_ids"]]
        if scenario == "missing":
            row["profile"].pop("icon_png")
        else:
            row["profile"]["icon_png"] = {"previous": previous, "imported": previous, "custom": source_catalog.WIKIPEDIA_SOURCE["icon_png"], "empty": ""}[scenario]
        store.path.write_text(json.dumps(saved))
        upgraded = store.get()
        if scenario in ("previous", "imported", "missing"):
            row["profile"]["icon_png"] = artwork
        assert upgraded["sources"] == saved["sources"]
        assert upgraded["groups"] == saved["groups"]
        assert store.get() == upgraded



def test_open_food_facts_artwork_upgrade_preserves_identity(tmp_path):
    from hashlib import sha256
    sid = "open-food-facts"
    previous = "iVBORw0KGgoAAAANSUhEUgAAAGAAAABgCAYAAADimHc4AAAACXBIWXMAAAsTAAALEwEAmpwYAAADSklEQVR4nO2dy24TMRSG/QKUywpoYqslghdBJfaI0Iui2skCiR0ExOtwfYTuuLwJFB4CQcuuINBJNlAp42l8nJN4/k+a5cwcn2/G9oxkH6UAAAAAAAAA4ALcOtzp6mCf6mA/au+OjXc/TXB/6g7t7Yn29mjr0N5elWRTLBQTxRaLn9pIbZ212U4oB0sPeHPc7+jg3ppgf0UDntsQ+20VJFAMFMvC7aAcePe66wc3lxKwCXbXBHe6eMD/vQ1HShiKgaktJ11fDbIG2w32ufH2N0fAs6DdDyUMxcDVHsqN9u5ZviefMflFCggzCd3Qv8/e53N1O6V2Qebcg8U6Jhhv33AHWc4g7OYdr1gCpGlW0myntGloaHycdYbVZnJwNM9vkNTPNEbceTS4pAqnN+5vGF/tTb974hKeJN+QPjiiyX/44IpqGXpUXdXBfakXYN+l3yh+k13VUszI7ccezuSbxPpFeiVVS+lRdxQZ75JvEuvnVMsxufMDAfVAgDAQIMxaCvj3w0cv8GGWej7n9dZOwNxPf9/s10Tq+dzXWzsBdT+/dIOfc6nnc19vDQXM//2rG/yeTj2f+3rZBXA3ODVgw9zg1Otx5yf7K1+eAMuan+yDXmkCtpjzk33aV5qAHNPirJQoYK2AAGEgQBgIEAYChIEAYSBAGAgQBgKEgQBhIEAYCBAGAoSBAGEgQBgIEAYChIEAYSBAGAgQBgKEgQBhIEAYCBAGAoSBAGEgQBgIEAYChIEAYSBAGAhYACzQEFyggSVKwkuUsEhPeJEelqkKL1PlXkOFhdriArBVgagAbNaxAss4sV3NBWjdOtpVyw8E1AMBwkBA6QKwcet8tod3L2ffuDW6dbGv9lRL0cEe1Atwxww3cR9iN6GNrFXL6Ax3rmlvv+bfvNvbSayfm74lI7ffhn2ke+P+Bj358eTT0X/MVL4EBRyMVAEHgupkLRBAu0uYePuSLUgyyVzeo+wiPsF91+N7N1gDpSJlKGPlmtYSq1QOqEgZCrm5SPLtROWEipRxdUe6oC5o2u3kevLPQ0XKqE4WjfQYhN2Z9vaFGbrratnQ4EylmrR372elrOLV9gqoI3aqg/1EH1k0z2ebagIAAAAAAABUW/gL1ayTWpYSgu8AAAAASUVORK5CYII="
    default = source_catalog.source_defaults()[sid]
    artwork = default["icon_png"]
    assert sha256(previous.encode("ascii")).hexdigest() == default["icon_update"]["previous_sha256"]
    assert sha256(artwork.encode("ascii")).hexdigest() == "523522a1b3ffcfd3269301fa2bc9199581a47c97bb0c19e8f01a3ca47c8033b0"
    assert "f3917a39506266e81375165afc9c193987de0de2ea01644a07ca8fc75c21f062" in default["icon_update"]["additional_previous_sha256s"]
    for index, scenario in enumerate(("previous", "imported", "custom", "empty", "missing")):
        store = catalog_store.CatalogStore(tmp_path / str(index) / "sources.json")
        store.get()
        saved = json.loads(store.path.read_bytes())
        saved["seed_version"] = 27
        row = next(row for row in saved["sources"] if row["source_id"] == sid)
        if scenario == "imported":
            row["source_id"] = "imported-open-food-facts"
            for group in saved["groups"]:
                group["source_ids"] = [row["source_id"] if member == sid else member for member in group["source_ids"]]
        if scenario == "missing":
            row["profile"].pop("icon_png")
        else:
            row["profile"]["icon_png"] = {"previous": previous, "imported": previous, "custom": source_catalog.WIKIPEDIA_SOURCE["icon_png"], "empty": ""}[scenario]
        store.path.write_text(json.dumps(saved))
        upgraded = store.get()
        if scenario in ("previous", "imported", "missing"):
            row["profile"]["icon_png"] = artwork
        assert upgraded["sources"] == saved["sources"]
        assert upgraded["groups"] == saved["groups"]
        assert store.get() == upgraded



def test_amateur_radio_artwork_upgrade_preserves_identity(tmp_path):
    from hashlib import sha256
    sid = "amateur-radio"
    previous = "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"
    default = source_catalog.source_defaults()[sid]
    artwork = default["icon_png"]
    assert sha256(previous.encode("ascii")).hexdigest() == default["icon_update"]["previous_sha256"]
    assert sha256(artwork.encode("ascii")).hexdigest() == "6861e2c8dd23ffc483d2379ef20eb4a25061880e1b217bc767574ce4e7b215e6"
    for index, scenario in enumerate(("previous", "imported", "custom", "empty", "missing")):
        store = catalog_store.CatalogStore(tmp_path / str(index) / "sources.json")
        store.get()
        saved = json.loads(store.path.read_bytes())
        saved["seed_version"] = 28
        row = next(row for row in saved["sources"] if row["source_id"] == sid)
        if scenario == "imported":
            row["source_id"] = "imported-amateur-radio"
            for group in saved["groups"]:
                group["source_ids"] = [row["source_id"] if member == sid else member for member in group["source_ids"]]
        if scenario == "missing":
            row["profile"].pop("icon_png")
        else:
            row["profile"]["icon_png"] = {"previous": previous, "imported": previous, "custom": source_catalog.WIKIPEDIA_SOURCE["icon_png"], "empty": ""}[scenario]
        store.path.write_text(json.dumps(saved))
        upgraded = store.get()
        if scenario in ("previous", "imported", "missing"):
            row["profile"]["icon_png"] = artwork
        assert upgraded["sources"] == saved["sources"]
        assert upgraded["groups"] == saved["groups"]
        assert store.get() == upgraded


def test_new_managed_catalog_has_default_organization(tmp_path):
    store = catalog_store.CatalogStore(tmp_path / "sources.json")
    state = store.get()
    sid = "nps-maps"
    row = next(r for r in state["sources"] if r["source_id"] == sid)
    assert row["configuration"]["format"] == "catalog"
    assert row["configuration"]["catalog_provider"] == sid
    assert {(g["kind"], g["group_id"]) for g in state["groups"] if sid in g["source_ids"]} == {
        ("collections", "maps"), ("categories", "maps-navigation"),
        ("tags", "navigation"), ("tags", "offline-maps"), ("tags", "travel"), ("tags", "public-domain")}
    raw = json.loads(store.path.read_bytes())
    raw["seed_version"] = 29
    raw["sources"] = [r for r in raw["sources"] if r["source_id"] != sid]
    for group in raw["groups"]:
        group["source_ids"] = [s for s in group["source_ids"] if s != sid]
    raw["groups"] = [g for g in raw["groups"] if g["group_id"] != "travel"]
    store.path.write_text(json.dumps(raw))
    upgraded = store.get()
    assert upgraded["sources"][:-1] == raw["sources"]
    assert upgraded["sources"][-1] == row
    for old, new in zip(raw["groups"], upgraded["groups"]):
        assert new["source_ids"][:len(old["source_ids"])] == old["source_ids"]
    assert len(upgraded["groups"]) == len(raw["groups"])
    assert store.get() == upgraded


def test_unseeded_catalog_read_cache_validates_exact_bytes(tmp_path, monkeypatch):
    import pytest
    path = tmp_path / "items.json"
    def store(**kwargs):
        return catalog_store.CatalogStore(path, seed_defaults=False, **kwargs)

    initial = store().get()
    store().mutate("add", "example", {"title": "Example", "format": "pdf"}, initial["revision"])
    original = catalog_store.CatalogStore._validate_v2
    calls = []
    def track(self, state):
        calls.append(state["revision"])
        return original(self, state)
    monkeypatch.setattr(catalog_store.CatalogStore, "_validate_v2", track)
    first = store().get()
    first["sources"][0]["profile"]["title"] = "caller mutation"
    assert store().get()["sources"][0]["profile"]["title"] == "Example"
    assert len(calls) == 1
    # Changed bytes at an unchanged revision must be revalidated.
    state = json.loads(path.read_bytes())
    state["sources"][0]["profile"]["title"] = "Changed"
    path.write_text(json.dumps(state))
    assert store().get()["sources"][0]["profile"]["title"] == "Changed"
    assert len(calls) == 2
    with pytest.raises(catalog_store.CatalogError):
        store(max_entries=0).get()
    with pytest.raises(catalog_store.CatalogError):
        store(max_bytes=1).get()
    state["sources"][0]["profile"]["title"] = ""
    path.write_text(json.dumps(state))
    with pytest.raises(catalog_store.CatalogError):
        store().get()
    path.unlink()
    assert store().get()["sources"] == []
