"""Exercise the pinned native incremental importer against a local test publisher.

Only an isolated Kolibri home and synthetic media are ever used. No production
service, library mount, network publisher, or learner database is touched.
"""
import hashlib
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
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
        fixture_file = root / "fixture.json"
        fixture_file.write_text(json.dumps(fixture))

        def manage(*args):
            subprocess.run([executable, "manage", *args], env=env, check=True, timeout=120)

        def available():
            with sqlite3.connect(home / "db.sqlite3") as conn:
                return {row[0] for row in conn.execute(
                    "SELECT id FROM content_contentnode WHERE channel_id=? "
                    "AND available=1 AND kind!='topic'", (CID,))}

        def snapshot():
            return {str(path.relative_to(home)): (
                path.stat().st_ino, path.stat().st_mtime_ns, path.stat().st_size)
                for path in (home / "content/storage").rglob("*") if path.is_file()}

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
            manage("importcontent", "--node_ids", VIDEO + "," + EXERCISE,
                   "--fail-on-error", "network", CID, "--baseurl",
                   f"http://127.0.0.1:{server.server_port}")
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


if __name__ == "__main__":
    run()
