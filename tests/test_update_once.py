"""One-time publication belongs to a specific reviewed job."""
from contextlib import nullcontext
import json
import threading
import unittest
from unittest.mock import Mock, patch

from theaxiom import admin_api as api


class UpdateOnceTests(unittest.TestCase):
    def setUp(self):
        self.handler = object.__new__(api.AdminAPIHandler)
        self.handler.headers = {"Origin": "https://example.invalid"}
        self.handler._send_json = Mock()
        self.body = dict(operation="download-update", revision=1,
                         selection={"first": "a"*64, "second": "b"*64}, publish_once=["second"])

    def test_invalid_opt_in_is_rejected_before_execution(self):
        for extra in (dict(publish_once=["other"]), dict(publish_once=["first"]*2),
                      dict(publish_once=True), dict(publish_once=[{}]), dict(operation="publish-update")):
            self.handler._queue_update_batch(self.body | extra)
            self.assertEqual(self.handler._send_json.call_args.args[0], 400)

    def test_mixed_selection_and_new_attempt(self):
        records = [dict(source_id=sid, configuration=dict(format="zim", update_policy="notify"))
                   for sid in self.body["selection"]]

        def build(record, digest, operation):
            return dict(source_id=record["source_id"], configuration={"original": record["configuration"]})

        with (patch.object(api, "SOURCE_CATALOG") as catalog,
              patch.object(api, "acquisition_queue") as queue,
              patch.object(api, "_publisher_update_job", side_effect=build),
              patch.object(api.update_discovery_config, "policy", return_value=("notify", None)),
              patch.object(api.storage_settings, "load_settings", return_value={}),
              patch.object(api, "_batch_available", return_value=100)):
            catalog.get.return_value = dict(revision=1, sources=records)
            queue.status.return_value = []
            queue.enqueue.return_value = ["one", "two"]
            self.handler._queue_update_batch(self.body)
            first, second = queue.enqueue.call_args.args[0]
            self.assertNotIn("publish_once", first["configuration"])
            self.assertIs(second["configuration"]["publish_once"], True)
            self.assertEqual(second["configuration"]["digest"], "b"*64)
            self.body.pop("publish_once")
            self.handler._queue_update_batch(self.body)
            self.assertNotIn("publish_once", queue.enqueue.call_args.args[0][1]["configuration"])
            self.assertEqual(records[1]["configuration"], dict(format="zim", update_policy="notify"))

    def test_only_owned_verified_download_can_activate(self):
        config = dict(format="json", update_policy="notify")
        payload = dict(original=config, fields={}, base={"sha256":"f"*64}, publish_once=True)
        job = dict(source_id="first", operation="download-update", id="owned", storage="{}",
                   configuration=json.dumps(payload), state="running")
        with (patch.object(api, "SOURCE_CATALOG") as catalog,
              patch.object(api, "zim_jobs") as zim,
              patch.object(api.update_discovery_config, "migrate_periodic", side_effect=lambda c: c),
              patch.object(api.update_discovery_config, "policy", return_value=("notify", None)),
              patch.object(api.storage_settings, "load_settings", return_value={}),
              patch.object(api, "_publish_queued_update", return_value=False) as publish):
            catalog.get.return_value = dict(revision=1, sources=[dict(source_id="first", configuration=config)])
            zim.identity.return_value = config
            zim.ACTIVE = {"downloading"}
            candidate = dict(automatic_job="owned", configuration=config, base_artifact=payload["base"])
            for state in ("failed", "cancelled", "interrupted", "verified"):
                zim.candidate_status.return_value = dict(candidate, state=state)
                outcome, _ = api._execute_batch_job(job, lambda: False, threading.Event())
                if state == "verified":
                    self.assertEqual(outcome, "completed")
                    publish.assert_called_once()
                else:
                    self.assertEqual(outcome, state)
                    publish.assert_not_called()

    def test_staged_native_publication_uses_exact_download_token(self):
        manager = Mock(active=set(), lock=threading.RLock())
        manager.read.return_value = {"installed": {"version": 1}}
        manager.download.return_value = "fresh-package"
        with (patch.object(api.kolibri_admin.threading, "Thread") as thread,
              patch.object(api.acquisition_queue, "direct_acquisition", return_value=nullcontext()) as admission):
            api.kolibri_admin.start_download(manager, {"source_id": "lessons"}, Mock(media_bytes=100),
                                             update=True, publish_once=True)
            admission.assert_called_once()
            self.assertEqual(admission.call_args.args[0], "lessons")
            thread.call_args.kwargs["target"]()
        manager.switch.assert_called_once_with("lessons", expected_token="fresh-package")
