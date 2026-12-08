#!/usr/bin/env python3
"""Offline HTTP rejection tests for the admin API.

All requests use an isolated localhost server. Process creation is blocked
to ensure these tests never start a real acquisition.
"""
import json
import subprocess
import tempfile
import threading
import urllib.error
import urllib.request
import unittest
from pathlib import Path
from unittest import mock

from theaxiom import admin_api, catalog_store
from theaxiom.admin_api import AdminAPIHandler, ThreadingHTTPServer


class AdminAPIValidationTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(mock.patch.object(admin_api, "SOURCE_CATALOG",
                                           catalog_store.CatalogStore(Path(directory) / "sources.json")))

    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), AdminAPIHandler)
        monitor = mock.Mock()
        monitor.snapshot.return_value = {"stale": False, "acquisitions": []}
        setattr(cls.server, "acquisition_monitor", monitor)
        cls.server.daemon_threads = True
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(
            target=cls.server.serve_forever,
            daemon=True,
        )
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)

    def post_raw(self, data, content_type="application/json", path="/api/action"):
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=data,
            headers={"Content-Type": content_type},
            method="POST",
        )

        # Mock subprocess creation during every HTTP request, not merely
        # around expected-valid actions.
        with mock.patch.object(
            subprocess, "Popen",
            side_effect=AssertionError("Acquisition subprocess forbidden"),
        ), mock.patch.object(
            subprocess, "run",
            side_effect=AssertionError("Acquisition subprocess forbidden"),
        ):
            try:
                with urllib.request.urlopen(request, timeout=5) as response:
                    status = response.status
                    body = response.read()
            except urllib.error.HTTPError as exc:
                status = exc.code
                body = exc.read()

        try:
            parsed = json.loads(body)
        except (ValueError, UnicodeDecodeError):
            parsed = body

        return status, parsed

    def test_storage_settings_get_and_save_persist(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from theaxiom import admin_api

        with TemporaryDirectory() as directory, mock.patch.object(
            admin_api.storage_settings, "SETTINGS_PATH", Path(directory) / "storage.json"
        ):
            defaults = admin_api.storage_settings.DEFAULT_SETTINGS
            updated = dict(defaults, storage_root="/tmp/library", minimum_free_bytes=1234)
            status, saved = self.post_raw(
                json.dumps(updated).encode(), path="/api/storage-settings"
            )
            self.assertEqual(status, 200, saved)
            self.assertEqual(saved, updated)
            with urllib.request.urlopen(
                f"http://127.0.0.1:{self.port}/api/storage-settings", timeout=5
            ) as response:
                status = response.status
                loaded = json.loads(response.read())
            self.assertEqual(status, 200)
            self.assertEqual(loaded, updated)

    def test_invalid_storage_settings_save_does_not_replace_existing(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from theaxiom import admin_api

        with TemporaryDirectory() as directory, mock.patch.object(
            admin_api.storage_settings, "SETTINGS_PATH", Path(directory) / "storage.json"
        ):
            valid = admin_api.storage_settings.DEFAULT_SETTINGS.copy()
            admin_api.storage_settings.save_settings(valid)
            invalid = dict(valid, storage_mount="/../escape")
            status, body = self.post_raw(
                json.dumps(invalid).encode(), path="/api/storage-settings"
            )
            self.assertEqual(status, 400)
            self.assertEqual(body, {"error": "invalid storage settings"})
            self.assertEqual(admin_api.storage_settings.load_settings(), valid)

    def post_source(self, payload, headers=None):
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/sources",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{self.port}", **(headers or {})},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def test_client_disconnect_does_not_write_a_second_source_status_response(self):
        handler = AdminAPIHandler.__new__(AdminAPIHandler)
        handler.path = "/api/sources"
        handler.headers = {}
        handler._guard = mock.Mock(return_value=True)
        handler._require_admin = mock.Mock(return_value=True)
        handler._source_profiles = mock.Mock(return_value={"sources": []})
        handler._send_json = mock.Mock(side_effect=BrokenPipeError)

        handler.do_GET()

        handler._send_json.assert_called_once_with(200, {"sources": []}, timings=mock.ANY)
        self.assertIn("total", handler._send_json.call_args.kwargs["timings"])

    def test_source_catalog_api_crud_persists_and_preserves_content(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from theaxiom import admin_api, catalog_store

        with TemporaryDirectory() as directory, mock.patch.object(
            admin_api, "SOURCE_CATALOG", catalog_store.CatalogStore(Path(directory) / "sources.json")
        ):
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/sources") as response:
                initial = json.loads(response.read())
            status, added = self.post_source({
                "operation": "add", "source_id": "field-guide", "revision": initial["revision"],
                "fields": {"title": "Field Guide", "description": "Candidate", "source_url": "https://example.org/guide.pdf", "publisher": "Example", "edition": "2026 edition", "language": "en", "expected_size_bytes": "1536", "sha256": "b" * 64, "provenance": "Publisher catalog", "license": "CC BY 4.0"},
            })
            self.assertEqual(status, 200)
            self.assertIsNone(next(s for s in added["sources"] if s["source_id"] == "field-guide")["artifact"])
            status, stale = self.post_source({"operation": "edit", "source_id": "field-guide", "revision": initial["revision"], "fields": {"title": "Stale"}})
            self.assertEqual(status, 409)
            self.assertEqual(stale, {"error": "catalog revision changed"})
            status, edited = self.post_source({"operation": "edit", "source_id": "field-guide", "revision": added["revision"], "fields": {"title": "Updated Guide"}})
            self.assertEqual(status, 200)
            self.assertEqual(next(s for s in edited["sources"] if s["source_id"] == "field-guide")["profile"]["title"], "Updated Guide")
            status, removed = self.post_source({"operation": "remove", "source_id": "field-guide", "revision": edited["revision"], "fields": {}})
            self.assertEqual(status, 200)
            self.assertNotIn("field-guide", [s["source_id"] for s in removed["sources"]])

    def test_source_catalog_api_rejects_cross_origin_and_invalid_fields(self):
        payload = {"operation": "add", "source_id": "candidate", "fields": {"title": "Candidate"}, "revision": 0}
        status, body = self.post_source(payload, {"Origin": "https://evil.example"})
        self.assertEqual(status, 403)
        self.assertEqual(body, {"error": "cross-origin request rejected"})
        status, body = self.post_source({**payload, "source_id": "../bad"})
        self.assertEqual(status, 400)
        self.assertIn("invalid source ID", body["error"])

    def test_source_catalog_api_rejects_busy_source(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from theaxiom import admin_api, catalog_store

        class Busy:
            def snapshot(self):
                return {"stale": False, "acquisitions": [{"source_id": "field-guide", "state": "downloading", "active": True}]}

        with TemporaryDirectory() as directory, mock.patch.object(
            admin_api, "SOURCE_CATALOG", catalog_store.CatalogStore(Path(directory) / "sources.json")
        ), mock.patch.object(self.server, "acquisition_monitor", Busy(), create=True):
            status, body = self.post_source({"operation": "add", "source_id": "field-guide", "revision": 0, "fields": {"title": "Guide"}})
        self.assertEqual(status, 400)
        self.assertIn("active or unresolved", body["error"])

    def post_action(self, source_id, action):
        return self.post_raw(
            json.dumps({
                "source_id": source_id,
                "action": action,
                "revision": 0,
            }).encode("utf-8")
        )

    def test_valid_action_is_disabled_without_subprocess(self):
        with mock.patch.object(admin_api.subprocess, "Popen") as probe:
            for action in ("download", "redownload", "update"):
                status, body = self.post_action("wikipedia-en", action)
                self.assertEqual(status, 409)
                assert isinstance(body, dict)
                self.assertFalse(body["accepted"])
                self.assertIn("Use the ZIM Download action", body["error"])
            probe.assert_not_called()

    def test_unknown_action(self):
        status, _ = self.post_action("wikipedia-en", "delete")
        self.assertEqual(status, 400)

    def test_admin_page_is_served_and_connects_to_api(self):
        with urllib.request.urlopen(
            f"http://127.0.0.1:{self.port}/admin", timeout=5
        ) as response:
            body = response.read().decode("utf-8")
            self.assertEqual(response.status, 200)
            self.assertIn("text/html", response.headers["Content-Type"])
        self.assertIn("<h1 class="sources-heading">Sources</h1>", body)
        self.assertIn('data-source-id="wikipedia-en"', body)
        self.assertIn("axiomFetch('/api/sources'", body)
        self.assertIn("action:'epub-add-download'", body)
        for action in ("download", "redownload", "update"):
            self.assertNotIn(f'data-action="{action}" disabled', body)
        self.assertIn("data-zim-update-check", body)
        with urllib.request.urlopen(
            f"http://127.0.0.1:{self.port}/api/acquisitions", timeout=5
        ) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(json.loads(response.read()), {"acquisitions": [], "stale": False})

    def test_builtin_planned_sources_render_edit_and_remove_controls(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from theaxiom import admin_api, catalog_store
        with TemporaryDirectory() as directory, mock.patch.object(
            admin_api, "SOURCE_CATALOG", catalog_store.CatalogStore(Path(directory) / "sources.json")
        ):
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/admin") as response:
                body = response.read().decode()
            self.assertIn('data-catalog-edit="internet-archive"', body)
            self.assertIn('data-catalog-remove="internet-archive"', body)
            self.assertIn('data-catalog-edit="wikipedia-en"', body)
            self.assertIn('data-catalog-remove="wikipedia-en"', body)

    def test_corrupt_catalog_admin_page_returns_503_without_replacement(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from theaxiom import admin_api, catalog_store
        with TemporaryDirectory() as directory:
            path = Path(directory) / "sources.json"
            path.write_text("not-json")
            with mock.patch.object(admin_api, "SOURCE_CATALOG", catalog_store.CatalogStore(path)):
                request = urllib.request.Request(f"http://127.0.0.1:{self.port}/admin")
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    urllib.request.urlopen(request)
                self.assertEqual(caught.exception.code, 503)
            self.assertEqual(path.read_text(), "not-json")

    def test_stale_monitor_refuses_builtin_mutation(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from theaxiom import admin_api, catalog_store
        monitor = getattr(self.server, "acquisition_monitor")
        with TemporaryDirectory() as directory, mock.patch.object(
            admin_api, "SOURCE_CATALOG", catalog_store.CatalogStore(Path(directory) / "sources.json")
        ):
            before = admin_api.SOURCE_CATALOG.get()
            source = next(item for item in before["sources"] if item["source_id"] == "food-reference")
            self.assertEqual(source["configuration"]["format"], "unspecified")
            self.addCleanup(setattr, monitor.snapshot, "return_value", monitor.snapshot.return_value)
            monitor.snapshot.return_value = {"stale": True, "acquisitions": []}
            status, _ = self.post_source({"operation": "edit", "source_id": source["source_id"], "revision": before["revision"], "fields": {"title": "Changed"}})
            self.assertNotEqual(status, 200)
            self.assertEqual(admin_api.SOURCE_CATALOG.get(), before)

    def test_published_wikipedia_removal_unpublishes(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from theaxiom import admin_api, catalog_store
        with TemporaryDirectory() as directory, mock.patch.object(
            admin_api, "SOURCE_CATALOG", catalog_store.CatalogStore(Path(directory) / "sources.json")
        ), mock.patch.object(admin_api.publication, "load", return_value={"wikipedia-en": True}), mock.patch.object(
            admin_api.publication, "save"
        ) as save:
            before = admin_api.SOURCE_CATALOG.get()
            status, _ = self.post_source({"operation": "remove", "source_id": "wikipedia-en", "revision": before["revision"], "fields": {}})
            self.assertEqual(status, 200)
            save.assert_called_once_with("wikipedia-en", False)
            self.assertNotIn("wikipedia-en", [item["source_id"] for item in admin_api.SOURCE_CATALOG.get()["sources"]])

    def test_unknown_source_id(self):
        status, _ = self.post_action("nonexistent-source", "download")
        self.assertEqual(status, 400)

    def test_empty_action(self):
        status, _ = self.post_action("wikipedia-en", "")
        self.assertEqual(status, 400)

    def test_empty_source_id(self):
        status, _ = self.post_action("", "download")
        self.assertEqual(status, 400)

    def test_malformed_json(self):
        status, _ = self.post_raw(b'{"source_id":')
        self.assertEqual(status, 400)

    def test_missing_action(self):
        status, _ = self.post_raw(
            json.dumps({"source_id": "wikipedia-en"}).encode()
        )
        self.assertEqual(status, 400)

    def test_missing_source_id(self):
        status, _ = self.post_raw(
            json.dumps({"action": "download"}).encode()
        )
        self.assertEqual(status, 400)

    def test_json_array_instead_of_object(self):
        status, _ = self.post_raw(b'[]')
        self.assertEqual(status, 400)

    def test_json_null_instead_of_object(self):
        status, _ = self.post_raw(b'null')
        self.assertEqual(status, 400)


if __name__ == "__main__":
    unittest.main(verbosity=2)
