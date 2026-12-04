"""Read-only official asset evidence; no production files or publication."""
from html.parser import HTMLParser
import hashlib
import http.client
import re
import tempfile
import html
import time
from urllib.parse import urljoin, urlsplit
import zipfile

from theaxiom import nps_catalog, pdf_transport, catalog_asset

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
        text = html.unescape(raw.decode("utf-8"))
        parser.feed(text)
        # Some detail links are rendered in onclick/data attributes or JS.
        paths = re.findall(r"/(?:HFC/)?GetAsset/" + re.escape(item["id"]) + r"/[A-Za-z0-9._-]+", text, re.I)
        hints = re.findall(r"[^<>\r\n]{0,80}(?:original\.(?:jpeg|jpg|zip)|Original (?:jpeg|zip) Version)[^<>\r\n]{0,80}", text, re.I)
        print("DETAIL HINTS", item["id"], hints[:12], flush=True)
        return sorted(set(urljoin("https://" + HOST, path) for path in paths))
    finally:
        conn.close()

def sample(url, kind):
    with tempfile.TemporaryFile() as target:
        digest = hashlib.sha256()
        count = 0
        with pdf_transport.open_pdf(url, format_name=kind, limit=LIMIT, total_seconds=180, idle_seconds=30) as stream:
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
            target.seek(0)
            catalog_asset.verify_zip(target)
            print("ZIP VALIDATOR VERIFIED", flush=True)
        else:
            assert prefix.startswith(b"\xff\xd8\xff"), "Not JPEG"
            print("JPEG DIMENSIONS", catalog_asset.jpeg_dimensions(target), flush=True)

# Exact original inventory IDs and confirmed public-domain rights from
# the previous probe run 47408308620. Do not refresh all 965 records again.
ids = {
    "jpeg": ["1fe70b41-8920-4744-a1b6-203c12fe84eb",
             "d3feef07-e16b-4577-b9d5-d930364807b4",
             "ddee1b01-fde0-4565-9db5-088cc7ec4866",
             "7679d85d-818a-4ddd-98e6-e33f5ae09ae1",
             "ef9dafd7-d34c-4a85-a44c-dd199bbf9a44",
             "9f92fbf9-d848-46dc-a718-2545e20058b5",
             "d5fe3848-014a-40a8-a3f2-cafb9794c86e",
             "8f79c4f4-1b64-4cfb-ac60-0a8b645b432d"],
    "zip": ["aeb8eaba-a260-4928-8b27-62ebe1ef1fee",
            "163a73b8-070e-415a-930b-842c1873d53e",
            "4bb3b9f0-136c-44fe-a24e-e515d3c3fe10",
            "7eee590a-73b6-468f-9667-92e1c55a4298"],
}
failed = []
for kind, asset_ids in ids.items():
    candidates = []
    for aid in asset_ids:
        item = dict(id=aid, detail_url=f"https://{HOST}/HFC/AssetDetail/{aid}")
        try:
            links = detail(item)
            print("ASSET LINKS", aid, kind, links, flush=True)
            candidates.extend(u for u in links if u.rsplit("/", 1)[-1].lower() in {"original." + kind, "original.jpg" if kind == "jpeg" else "original.zip"})
        except (OSError, ValueError, http.client.HTTPException) as exc:
            print("DETAIL FAILED", aid, str(exc), flush=True)
    # Actual official JPEG link was independently observed on Yosemite detail.
    # Probe the corresponding original URL for ZIP; a successful real ZIP
    # payload is evidence, not just a filename assumption.
    candidates.extend(f"https://{HOST}/HFC/GetAsset/{aid}/original.{kind}" for aid in asset_ids)
    for url in dict.fromkeys(candidates):
        print("PROBE", kind, url, flush=True)
        try:
            sample(url, kind)
            print("VERIFIED ORIGINAL", kind, url, flush=True)
            break
        except (OSError, ValueError, zipfile.BadZipFile, AssertionError) as exc:
            print("PAYLOAD FAILED", kind, str(exc), flush=True)
    else:
        failed.append(kind)
if failed:
    raise SystemExit("No verified representative payload for " + ", ".join(failed))
