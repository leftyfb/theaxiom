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
        self.assertEqual(groups["collections", "maps"], ["openstreetmap-world", "openstreetmap"])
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
    assert seed["icon_update"]["previous_sha256"] == sha256(_LEGACY_MDWIKI_ICON.encode("ascii")).hexdigest()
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
        method="head", endpoint=pin["source_url"], periodic=True)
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
        "source_url": "https://example.org/other.pdf"}, upgraded["revision"])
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
