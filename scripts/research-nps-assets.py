"""Read-only official asset evidence; no production files or publication."""
from collections import Counter
from html.parser import HTMLParser
import hashlib
import http.client
import pathlib
import re
import tempfile
import time
from urllib.parse import urljoin, urlsplit
import zipfile

from theaxiom import item_catalog, nps_catalog, pdf_transport, storage_settings

HOST = nps_catalog.HOST
LIMIT = 256 * 1024 * 1024

class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href", "")
            self.links.append(urljoin("https://" + HOST, href))

def detail(item):
    deadline = time.monotonic() + 60
    conn = pdf_transport._PinnedHTTPS(HOST, pdf_transport._public_addresses(HOST)[0], deadline, idle_seconds=30)
    try:
        conn.request("GET", urlsplit(item["detail_url"]).path, headers={
            "Accept-Encoding": "identity", "Connection": "close", "User-Agent": "The Axiom catalog evidence"})
        with conn.getresponse() as response:
            if response.status != 200:
                raise ValueError(f"Detail HTTP {response.status}")
            raw = response.read(2 * 1024 * 1024 + 1)
            if len(raw) > 2 * 1024 * 1024:
                raise ValueError("Detail exceeds limit")
        parser = Links()
        parser.feed(raw.decode("utf-8"))
        return sorted(set(link for link in parser.links if re.fullmatch(
            r"https://" + re.escape(HOST) + r"/(?:HFC/)?GetAsset/" + re.escape(item["id"]) + r"/[A-Za-z0-9._-]+", link)))
    finally:
        conn.close()

def sample(url, kind):
    with tempfile.TemporaryFile() as target:
        digest = hashlib.sha256()
        count = 0
        with pdf_transport.open_pdf(url, limit=LIMIT, total_seconds=180, idle_seconds=30) as stream:
            while block := stream.read(128 * 1024):
                count += len(block)
                digest.update(block)
                target.write(block)
        target.seek(0)
        prefix = target.read(16)
        target.seek(0)
        print("PAYLOAD", kind, count, digest.hexdigest(), "signature", prefix.hex(), flush=True)
        if kind == "zip":
            with zipfile.ZipFile(target) as archive:
                entries = archive.infolist()
                print("ZIP ENTRIES", len(entries), "uncompressed", sum(i.file_size for i in entries), flush=True)
                print("ZIP MEMBERS", [(i.filename, i.file_size, i.compress_size) for i in entries[:100]], flush=True)
        else:
            assert prefix.startswith(b"\xff\xd8\xff"), "Not JPEG"

with tempfile.TemporaryDirectory() as directory:
    storage_settings.SETTINGS_PATH = pathlib.Path(directory) / "settings.json"
    nps_catalog.refresh()
    _, _, items = item_catalog.selection(nps_catalog.PROVIDER)
    print("INVENTORY", Counter(i["format"] for i in items.values()), flush=True)
    candidates = {"jpeg": [], "zip": []}
    for item in items.values():
        kind = item["format"]
        if kind not in candidates:
            continue
        try:
            links = detail(item)
            print("ASSET", item["id"], repr(item["title"]), kind, item["rights_confirmed"], links, flush=True)
            originals = [u for u in links if u.rsplit("/", 1)[-1].lower() in {"original." + kind, "original.jpg" if kind == "jpeg" else "original.zip"}]
            if item["rights_confirmed"] and len(originals) == 1:
                candidates[kind].append(originals[0])
        except (OSError, ValueError, http.client.HTTPException) as exc:
            print("DETAIL FAILED", item["id"], str(exc), flush=True)
    for kind, urls in candidates.items():
        for url in urls:
            print("PROBE", kind, url, flush=True)
            try:
                sample(url, kind)
                break
            except (OSError, ValueError, zipfile.BadZipFile) as exc:
                print("PAYLOAD FAILED", kind, str(exc), flush=True)
        else:
            raise SystemExit("No verified representative payload for " + kind)
