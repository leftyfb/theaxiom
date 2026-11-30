"""Exercise the pinned native incremental importer against a local test publisher.

Only an isolated Kolibri home and synthetic media are ever used. No production
service, library mount, network publisher, or learner database is touched.
"""
import hashlib
import copy
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import secrets
import sys
from threading import Thread

CID = "6199dde695db4ee4ab392222d5af1e5c"
VIDEO = "32a941fb77c2576e8f6b294cde4c3b0c"
EXERCISE = "2b6926ed22025518a8b9da91745b51d3"


def run():
    import kolibri

    assert kolibri.__version__ == "0.19.5"
    executable = shutil.which("kolibri")
    assert executable
    fixture_path = Path(kolibri.__file__).parent / "core/content/fixtures/content_test.json"
    fixture = json.loads(fixture_path.read_text())
    with tempfile.TemporaryDirectory(prefix="axiom-native-lifecycle-") as temporary:
        root = Path(temporary)
        home = root / "home"
        home.mkdir()
        publisher = root / "publisher"
        env = dict(os.environ, KOLIBRI_HOME=str(home))
        ids = {}
        for obj in fixture:
            if obj["model"] == "content.localfile":
                # Replace fixture checksums with hashes of original synthetic
                # media; no upstream video or learner data is used.
                data = ("Axiom native fixture " + obj["pk"]).encode() * 4096
                digest = hashlib.md5(data, usedforsecurity=False).hexdigest()
                ids[obj["pk"]] = digest
                obj["pk"] = digest
                fields = obj["fields"]
                fields["extension"] = fields["extension"] or "perseus"
                fields["file_size"] = len(data)
                fields["available"] = False
                path = publisher / "content/storage" / digest[0] / digest[1] / (
                    digest + "." + fields["extension"])
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
        for obj in fixture:
            if obj["model"] == "content.file":
                obj["fields"]["local_file"] = ids[obj["fields"]["local_file"]]
            elif obj["model"] == "content.contentnode":
                obj["fields"]["available"] = False
        # A second channel with independent media tests cross-channel retention.
        # Reuse the upstream shape, not its identifiers or any actual content.
        secondary = copy.deepcopy(fixture)
        mapping = {obj["pk"]: hashlib.md5(("second:" + obj["pk"]).encode(),
                    usedforsecurity=False).hexdigest() for obj in secondary
                   if obj["model"] in ("content.contentnode", "content.channelmetadata", "content.file")}
        second_cid = mapping[CID]
        second_video = mapping[VIDEO]
        second_fixture = []
        for obj in secondary:
            if obj["model"] not in ("content.contentnode", "content.channelmetadata", "content.file"):
                continue
            obj["pk"] = mapping[obj["pk"]]
            fields = obj["fields"]
            if obj["model"] == "content.contentnode":
                fields["tree_id"] += 100
            for key in ("channel_id", "parent", "root", "contentnode"):
                if fields.get(key) in mapping:
                    fields[key] = mapping[fields[key]]
            # A second channel deliberately shares the video media, as native
            # Kolibri's content-addressed store permits.
            second_fixture.append(obj)
        fixture_file = root / "fixture.json"
        fixture_file.write_text(json.dumps(fixture + second_fixture))

        def manage(*args):
            subprocess.run([executable, "manage", *args], env=env, check=True, timeout=120)

        def available(channel=CID):
            with sqlite3.connect(home / "db.sqlite3") as conn:
                return {row[0] for row in conn.execute(
                    "SELECT id FROM content_contentnode WHERE channel_id=? "
                    "AND available=1 AND kind!='topic'", (channel,))}

        def snapshot():
            return {str(path.relative_to(home)): (
                path.stat().st_ino, path.stat().st_mtime_ns, path.stat().st_size)
                for path in (home / "content/storage").rglob("*") if path.is_file()}

        manage("provisiondevice", "--noinput", "--facility", "Native lifecycle probe",
               "--preset", "informal", "--language_id", "en", "--superusername", "probe",
               "--superuserpassword", secrets.token_urlsafe(24))
        manage("loaddata", str(fixture_file))
        manage("importcontent", "--node_ids", VIDEO, "--fail-on-error",
               "disk", CID, str(publisher))
        first = snapshot()
        assert first and available() == {VIDEO}
        requested = []

        class Publisher(SimpleHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def __init__(self, *args, **kwargs):
                super().__init__(*args, directory=str(publisher), **kwargs)

            def do_GET(self):
                if self.path.startswith("/api/public/info"):
                    data = json.dumps({"application": "studio"}).encode()
                elif self.path.startswith("/api/public/v1/channels/lookup/"):
                    data = json.dumps([{"id": CID, "public": True, "version": 0}]).encode()
                else:
                    requested.append(self.path)
                    return super().do_GET()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Publisher)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            from theaxiom import kolibri_import_progress
            progress_file = root/"native-network-progress.json"
            subprocess.run([sys.executable, kolibri_import_progress.__file__, "manage",
                            "importcontent", "--node_ids", VIDEO + "," + EXERCISE,
                            "--fail-on-error", "network", CID, "--baseurl",
                            f"http://127.0.0.1:{server.server_port}"],
                           env=dict(env, AXIOM_NATIVE_PROGRESS_FILE=str(progress_file)),
                           check=True, timeout=120)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

        second = snapshot()
        assert available() == {VIDEO, EXERCISE}
        assert all(second[key] == info for key, info in first.items())
        new_names = {Path(key).name for key in second.keys() - first.keys()}
        assert new_names
        assert len(requested) == len(new_names)
        assert {Path(path).name for path in requested} == new_names
        progress = json.loads(progress_file.read_text())
        measured_bytes = sum(second[key][2] for key in second.keys()-first.keys())
        assert progress["transfer_done"] == progress["transfer_total"] == measured_bytes
        assert progress["phase"] == "annotating"
        print("NATIVE NETWORK PROGRESS PASSED", measured_bytes, flush=True)
        print("NATIVE INCREMENTAL NETWORK ADD PASSED", len(first), len(new_names), flush=True)

        manage("deletecontent", "--node_ids", EXERCISE, CID)
        assert available() == {VIDEO}
        assert snapshot() == first
        print("NATIVE SCOPED REMOVAL PASSED", len(first), flush=True)

        # Native metadata visibility operations do not delete resources or
        # change the learner database. Axiom must still independently validate
        # the visibility of every channel before opening public reader routes.
        manage("shell", "-c", "from kolibri.core.content.utils.annotation "
               "import set_content_invisible; "
               f"set_content_invisible({CID!r}, None, None, False)")
        assert available() == set()
        assert snapshot() == first
        manage("shell", "-c", "from kolibri.core.content.utils.annotation "
               "import update_content_metadata; "
               f"update_content_metadata({CID!r}, node_ids=[{VIDEO!r}])")
        assert available() == {VIDEO}
        assert snapshot() == first
        print("NATIVE VISIBILITY WITHOUT MEDIA COPYING PASSED", flush=True)

        # Import a selection in a second channel, then hide it. Before native
        # global unused-file collection, temporarily restore every retained
        # hidden selection inside a closed publication transaction.
        manage("importcontent", "--node_ids", second_video, "--fail-on-error",
               "disk", second_cid, str(publisher))
        assert available(second_cid) == {second_video}
        manage("shell", "-c", "from kolibri.core.content.utils.annotation "
               "import set_content_invisible; "
               f"set_content_invisible({second_cid!r}, None, None, False)")
        assert available(second_cid) == set()
        assert snapshot() == first

        # The runtime's real contentnode API must not serve a hidden
        # channel's lessons when another channel remains published.
        manage("shell", "-c", f"""
from django.test import Client
c = Client(HTTP_HOST='localhost')
visible = c.get('/api/content/contentnode/{VIDEO}/')
hidden = c.get('/api/content/contentnode/{second_video}/')
assert visible.status_code == 200, visible.status_code
assert hidden.status_code == 404, hidden.status_code
print('NATIVE HIDDEN LESSON API ISOLATION PASSED', flush=True)
""")
        manage("shell", "-c", "from kolibri.core.content.utils.annotation "
               "import update_content_metadata; "
               f"update_content_metadata({second_cid!r}, node_ids=[{second_video!r}])")
        # Removing the original channel must not delete files still retained
        # by the other channel. Neither operation changes the underlying store.
        manage("deletechannel", CID)
        assert available(second_cid) == {second_video}
        assert snapshot() == first
        manage("shell", "-c", "from kolibri.core.content.utils.annotation "
               "import set_content_invisible; "
               f"set_content_invisible({second_cid!r}, None, None, False)")
        assert available(second_cid) == set()
        assert snapshot() == first
        print("NATIVE CROSS-CHANNEL SHARED MEDIA RETENTION PASSED", flush=True)


if __name__ == "__main__":
    run()
