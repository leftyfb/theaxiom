"""Official Harpers Ferry Center cartography discovery adapter.

The publisher embeds a JSON search snapshot in its public results page.
Decode data only; never execute page scripts or follow asset-supplied URLs.
"""
import http.client
import json
import re
import time
import uuid
from datetime import datetime
from html.parser import HTMLParser
from urllib.parse import urlencode, urljoin, urlsplit

from . import item_catalog, pdf_transport

PROVIDER = "nps-maps"
HOST = "npgallery.nps.gov"
COLLECTION = "HFC Cartography"
PAGE_SIZE = 60
MAX_PAGE_BYTES = 2 * 1024 * 1024
MAX_SECONDS = 300
PAGE_ATTEMPTS = 3
PAGE_TIMEOUT = 30
SUPPORTED_FORMATS = frozenset({"pdf", "jpeg", "zip"})


def _clean(value):
    return " ".join(value.split())[:item_catalog.MAX_FIELD] if isinstance(value, str) else ""


def _strings(values):
    return list(dict.fromkeys(_clean(v) for v in values if _clean(v)))[:64]


HFC_POLICY = "https://www.nps.gov/subjects/hfc/map-information.htm"
PUBLIC_DOMAIN_NOTICE = "NPS Harpers Ferry Center Carto maps are in the public domain. Publisher policy: " + HFC_POLICY


def _rights(asset):
    """Use the explicit item classification and Carto-wide publisher policy.

    Older records need not repeat the optional grant or copyright text.
    Never override an explicit non-public-domain constraint or restricted grant.
    """
    constraints = asset.get("ConstraintsInformation") or {}
    grant = constraints.get("GrantingRights")
    rights = _clean(asset.get("Copyright"))
    # Older HFC records explicitly grant redistribution in their copyright
    # statement while the separate structured GrantingRights field is Unknown.
    explicit_carto_notice = (asset.get("AssetType") == "HFC Carto File"
                             and asset.get("Publisher") == "U.S. National Park Service"
                             and "the national park service maps are government produced and are in the public domain" in rights.casefold()
                             and "distribute copies or digitally transfer the work to the public" in rights.casefold())
    confirmed = (constraints.get("Constraint") == "Public domain"
                 and (grant in (None, "", "Full") or (grant == "Unknown" and explicit_carto_notice)))
    if confirmed:
        rights = (PUBLIC_DOMAIN_NOTICE + (" " + rights if rights else ""))[:item_catalog.MAX_FIELD]
    return rights, confirmed


def parse_page(raw, page, count):
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_PAGE_BYTES:
        raise ValueError("Invalid NPS metadata response size")
    try:
        text = raw.decode("utf-8")
        matches = list(re.finditer(r"\bvar\s+search\s*=\s*(?=\{)", text))
        if len(matches) != 1:
            raise ValueError("NPS search data missing or ambiguous")
        data, _ = json.JSONDecoder().raw_decode(text[matches[0].end():])
        total = data["ResultCount"]
        pages = data["PageCount"]
        results = data["Results"]
        operand = data["Operand"]
        if (data["Page"] != page or data["PageSize"] != count
                or operand != {"MatchType": "ContainsText", "Term": "RelatedCollections",
                               "Attribute": COLLECTION}
                or type(total) is not int or not 1 <= total <= item_catalog.MAX_ITEMS
                or pages != (total + count - 1) // count or not 1 <= page <= pages
                or not isinstance(results, list)
                or len(results) != min(count, total - (page - 1) * count)):
            raise ValueError("Incomplete or unexpected NPS catalog page")
        rows = []
        for index, row in enumerate(results, (page - 1) * count + 1):
            if row["ItemNumber"] != index:
                raise ValueError("Unexpected NPS catalog order")
            asset = row["Asset"]
            if COLLECTION not in asset.get("RelatedCollections", []):
                raise ValueError("Asset outside cartography collection")
            aid = str(uuid.UUID(asset["AssetID"]))
            if aid != asset["AssetID"].lower():
                raise ValueError("Invalid NPS asset identity")
            places = _strings([u.get("Name") for u in (asset.get("NPSUnits") or [])])
            keywords = _strings((asset.get("Keywords") or []) + [
                u.get("Code") for u in (asset.get("NPSUnits") or [])] + [
                f.get("Value") for f in (asset.get("CustomTextFields") or [])
                if f.get("Name") == "HFC-CARTO-TYPE"])
            date = _clean((asset.get("ImageCreateDate") or {}).get("Date"))
            try:
                date = datetime.strptime(date, "%m/%d/%Y").date().isoformat()
            except ValueError:
                date = ""
            rights, confirmed = _rights(asset)
            item = dict(id=aid, title=_clean(asset["Title"]),
                        description=_clean(asset.get("AltText") or asset.get("Description")),
                        places=places, keywords=keywords, edition=date,
                        format=_clean(asset.get("ResourceFormat") or asset.get("SubType")).lower(),
                        rights=rights, rights_confirmed=confirmed,
                        detail_url=f"https://{HOST}/HFC/AssetDetail/{aid}")
            rows.append(item_catalog.validate_item(item))
        return total, pages, rows
    except (KeyError, TypeError, AttributeError, UnicodeError, RecursionError) as exc:
        raise ValueError("Invalid NPS catalog response") from exc


def _fetch(page, count, deadline):
    """Pinned public HTTPS; a fixed upstream path and generated query only."""
    path = "/HFC/SearchResults?" + urlencode(dict(collection=COLLECTION, view="list",
                                                   PageSize=count, Page=page))
    return _fetch_path(path, deadline)


def _fetch_path(path, deadline):
    addresses = pdf_transport._public_addresses(HOST)
    pdf_transport._remaining(deadline)
    conn = pdf_transport._PinnedHTTPS(HOST, addresses[0], min(deadline, time.monotonic() + PAGE_TIMEOUT))
    try:
        conn.connect()
        conn.sock.settimeout(min(PAGE_TIMEOUT, pdf_transport._remaining(deadline)))
        conn.request("GET", path, headers={"Accept": "text/html", "Accept-Encoding": "identity",
                     "Connection": "close", "User-Agent": "The Axiom catalog browser"})
        response = conn.getresponse()
        try:
            if response.status in {429, 500, 502, 503, 504}:
                raise TimeoutError("NPS catalog temporarily unavailable")
            if (response.status != 200
                    or (response.getheader("Content-Encoding") or "identity").lower() != "identity"):
                raise ValueError("NPS catalog request failed")
            lengths = response.headers.get_all("Content-Length", [])
            transfers = response.headers.get_all("Transfer-Encoding", [])
            if (len(lengths) > 1 or len(transfers) > 1 or (lengths and transfers)
                    or (transfers and transfers[0].strip().lower() != "chunked")):
                raise ValueError("Invalid NPS response framing")
            expected = None
            if lengths:
                if not lengths[0].isascii() or not lengths[0].isdecimal():
                    raise ValueError("Invalid NPS content length")
                expected = int(lengths[0])
                if not 0 < expected <= MAX_PAGE_BYTES:
                    raise ValueError("NPS metadata exceeds byte limit")
            body = bytearray()
            while True:
                pdf_transport._remaining(deadline)
                chunk = response.read1(min(8192, MAX_PAGE_BYTES + 1 - len(body)))
                if not chunk:
                    break
                body.extend(chunk)
                if len(body) > MAX_PAGE_BYTES:
                    raise ValueError("NPS metadata exceeds byte limit")
            if not body or (expected is not None and len(body) != expected):
                raise ValueError("Incomplete NPS catalog response")
            return bytes(body)
        finally:
            response.close()
    finally:
        conn.close()


def _read_page(page, count, deadline):
    for attempt in range(PAGE_ATTEMPTS):
        pdf_transport._remaining(deadline)
        try:
            return parse_page(_fetch(page, count, deadline), page, count)
        except (TimeoutError, ConnectionError, http.client.IncompleteRead, http.client.RemoteDisconnected):
            if attempt + 1 == PAGE_ATTEMPTS:
                raise
            delay = min(2 ** attempt, pdf_transport._remaining(deadline))
            time.sleep(delay)


def refresh():
    """Fetch a complete inventory or leave the last good snapshot untouched."""
    deadline = time.monotonic() + MAX_SECONDS
    total, pages, items = _read_page(1, PAGE_SIZE, deadline)
    for page in range(2, pages + 1):
        pdf_transport._remaining(deadline)
        found, page_count, rows = _read_page(page, PAGE_SIZE, deadline)
        if (found, page_count) != (total, pages):
            raise ValueError("NPS catalog changed during refresh; retry")
        items.extend(rows)
    if len(items) != total:
        raise ValueError("Incomplete NPS catalog")
    return item_catalog.replace(PROVIDER, items)


def document_candidate(item):
    kind = item["format"]
    if kind not in SUPPORTED_FORMATS or not item["rights_confirmed"]:
        raise ValueError("Original supported asset or confirmed redistribution rights unavailable")
    aid = str(uuid.UUID(item["id"]))
    if aid != item["id"] or item["detail_url"] != f"https://{HOST}/HFC/AssetDetail/{aid}":
        raise ValueError("Invalid NPS asset provenance")
    return dict(format=kind, title=item["title"][:512],
                description=" · ".join([item["description"], *item["places"], *item["keywords"]])[:512],
                publisher="U.S. National Park Service", edition=item["edition"],
                license=item["rights"][:512], provenance="Official NPGallery HFC asset: " + item["detail_url"],
                source_url=f"https://{HOST}/HFC/GetAsset/{aid}/original.{kind}",
                update_method="manual", update_policy="disabled")


class _OriginalLinks(HTMLParser):
    def __init__(self, aid, kind):
        super().__init__()
        self.links = set()
        extensions = ("jpeg", "jpg") if kind == "jpeg" else (kind,)
        self.paths = {f"/HFC/GetAsset/{aid}/original.{ext}" for ext in extensions}

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        href = dict(attrs).get("href")
        if not isinstance(href, str):
            return
        try:
            parsed = urlsplit(urljoin(f"https://{HOST}/", href))
        except ValueError:
            return
        if (parsed.scheme == "https" and parsed.netloc == HOST
                and parsed.path in self.paths and not parsed.query and not parsed.fragment):
            self.links.add(f"https://{HOST}{parsed.path}")


def parse_original_link(raw, item):
    """Accept only the original link for the exact reviewed official asset ID."""
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_PAGE_BYTES:
        raise ValueError("Invalid original asset detail size")
    document_candidate(item)
    parser = _OriginalLinks(item["id"], item["format"])
    try:
        parser.feed(raw.decode("utf-8"))
        parser.close()
    except (UnicodeError, ValueError) as exc:
        raise ValueError("Invalid original asset detail") from exc
    if len(parser.links) != 1:
        raise ValueError("Official original asset link missing or ambiguous")
    return next(iter(parser.links))


def resolve_candidate(item, candidate):
    """Resolve non-PDF originals at acquisition, never during offline browse.

    NPGallery advertises both original.jpg and original.jpeg for JPEG assets.
    The detail link is authoritative; preserve the actual verified URL.
    """
    if item["format"] == "pdf":
        return candidate
    document_candidate(item)
    raw = _fetch_path(urlsplit(item["detail_url"]).path, time.monotonic() + PAGE_TIMEOUT)
    return dict(candidate, source_url=parse_original_link(raw, item))
