"""Bounded USGS TNM product discovery for regional vector map sources.

This provider returns product metadata. The generic acquisition job remains
responsible for transfer, checksum verification and publication.
"""
import json
import logging
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

ENDPOINT = "https://tnmaccess.nationalmap.gov/api/v1/products"
DATASETS = {
    "trails": "National Transportation Dataset (NTD)",
}
MAX_PRODUCTS = 2000
MAX_RESPONSE = 2 * 1024 * 1024
DOWNLOAD_HOST = "prd-tnm.s3.amazonaws.com"


def _valid_bbox(value):
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        raise ValueError("Select a four-coordinate geographic region")
    try:
        west, south, east, north = (float(item) for item in value)
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid geographic region") from exc
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise ValueError("Invalid geographic region")
    return ",".join(str(value) for value in (west, south, east, north))


def normalize(item, role):
    """Keep only official archives with usable identity, size and region metadata."""
    if not isinstance(item, dict) or role not in DATASETS:
        raise ValueError("Invalid map product")
    url = item.get("downloadURL", "")
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or parsed.hostname != DOWNLOAD_HOST
            or parsed.username or parsed.password or parsed.port or parsed.query or parsed.fragment
            or not parsed.path.startswith("/StagedProducts/") or not parsed.path.endswith(".zip")):
        raise ValueError("Untrusted map product download URL")
    if item.get("format") not in {"FileGDB", "GeoPackage", "Shapefile"}:
        raise ValueError("Unsupported map product format")
    size = item.get("sizeInBytes")
    if type(size) is not int or not 0 < size <= 2**40:
        raise ValueError("Invalid map product size")
    product_id = item.get("sourceId", "")
    if not isinstance(product_id, str) or not re.fullmatch(r"[a-f0-9]{24}", product_id):
        raise ValueError("Invalid map product identity")
    return {"id": product_id, "role": role, "title": str(item.get("title", ""))[:240],
            "url": url, "size": size, "format": item["format"],
            "extent": item.get("extent", ""), "published": item.get("publicationDate", ""),
            "updated": item.get("lastUpdated", ""), "bounds": item.get("boundingBox")}


def list_products(role, bbox, *, limit=MAX_PRODUCTS, fetch=None):
    """Paginate an official dataset within an operator-selected bounding box."""
    if role not in DATASETS or type(limit) is not int or not 1 <= limit <= MAX_PRODUCTS:
        raise ValueError("Invalid map product selection")
    bounds = _valid_bbox(bbox)
    fetch = fetch or _fetch
    products = []
    skipped = 0
    for offset in range(0, limit, 50):
        count = min(50, limit - offset)
        query = urlencode({"datasets": DATASETS[role], "bbox": bounds,
                           "max": count, "offset": offset})
        payload = fetch(ENDPOINT + "?" + query)
        if (not isinstance(payload, dict) or not isinstance(payload.get("items"), list)
                or payload.get("errors") or payload.get("errorMessage")):
            raise ValueError("USGS product response is unavailable")
        for item in payload["items"]:
            try:
                products.append(normalize(item, role))
            except ValueError:
                # The publisher may include historical or unsupported formats
                # in an otherwise usable tile. Never expose untrusted URLs.
                skipped += 1
        if len(payload["items"]) < count:
            break
    if skipped:
        logging.getLogger(__name__).warning("USGS %s catalog skipped %d unsupported products", role, skipped)
        if not products:
            raise ValueError("USGS returned no supported GIS ZIP products for this region")
    return products


def statewide_products(role, bbox, region):
    """Keep interactive discovery inside the proxy budget, including fallback."""
    from hashlib import sha256
    from . import pdf_transport

    if role != "trails" or not re.fullmatch(r"[A-Za-z]+(?: [A-Za-z]+){0,4}", region) or len(region) > 48:
        raise ValueError("Invalid trail region")
    _valid_bbox(bbox)
    deadline = time.monotonic() + 8

    def page(url):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("USGS catalog deadline exceeded")
        return _fetch(url, timeout=remaining, attempts=1)

    try:
        return list_products(role, bbox, fetch=page)
    except (OSError, ValueError):
        logging.getLogger(__name__).info("USGS catalog unavailable for %s; checking archive headers", region)

    # A catalog timeout is not evidence of absent coverage. Only offer the
    # standard NTD object if the official host confirms the exact ZIP and size.
    slug = region.replace(" ", "_")
    url = f"https://{DOWNLOAD_HOST}/StagedProducts/Tran/GPKG/TRAN_{slug}_State_GPKG.zip"
    headers = pdf_transport.probe_document_metadata(url, total_seconds=7)
    if (not headers.get("reachable") or headers.get("status") != 200
            or headers.get("source_url") != url or not headers.get("content_length")):
        raise ValueError("USGS statewide metadata unavailable")
    size = int(headers["content_length"])
    if not 96 <= size <= 2**40:
        raise ValueError("Invalid USGS archive size")
    return [dict(role=role, format="GeoPackage", size=size, url=url,
                 title=f"USGS National Transportation Dataset (NTD) for {region}",
                 id=sha256(url.encode()).hexdigest()[:24], identity="archive",
                 updated=headers.get("last_modified", ""), published="")]


def _fetch(url, *, timeout=20, attempts=3):
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "TheAxiom/1 map product discovery"})
    for attempt in range(attempts):
        try:
            with urlopen(request, timeout=timeout) as response:
                if response.geturl().split("?", 1)[0] != ENDPOINT:
                    raise ValueError("USGS product endpoint redirected")
                body = response.read(MAX_RESPONSE + 1)
                if len(body) > MAX_RESPONSE:
                    raise ValueError("USGS product response is too large")
                return json.loads(body)
        except HTTPError as exc:
            if exc.code not in {429, 500, 502, 503, 504} or attempt + 1 == attempts:
                raise
        except (URLError, TimeoutError):
            if attempt + 1 == attempts:
                raise
        time.sleep(2 ** attempt)


def official_archive_url(url):
    """Recognize a pinned staged GIS product, never an arbitrary download host."""
    try:
        parsed = urlsplit(url)
        return (parsed.scheme == "https" and parsed.netloc == DOWNLOAD_HOST
                and parsed.path.startswith("/StagedProducts/")
                and parsed.path.endswith(".zip") and not parsed.query
                and not parsed.fragment and not any(
                    part in {".", ".."} for part in parsed.path.split("/")))
    except (TypeError, ValueError):
        return False


def check_archive_representation(installed, *, probe=None):
    """Check the exact regional product without pretending an ETag is a hash."""
    from hashlib import sha256
    from . import pdf_transport
    unknown = dict(state="unable_to_determine",
                   evidence="GIS publisher representation could not be verified")
    try:
        url = installed["source_url"]
        old = installed["etag"]
        if (installed.get("verified") is not True or not official_archive_url(url)
                or not pdf_transport.STRONG_ETAG.fullmatch(old)):
            return unknown
        response = (probe or pdf_transport.probe_document_metadata)(url, if_none_match=old)
        if not response["reachable"] or response["source_url"] != url:
            return unknown
        if response["status"] == 304 or response["etag"] == old:
            return dict(state="up_to_date", evidence="Publisher representation validator unchanged")
        tag = response["etag"]
        size = int(response["content_length"])
        if (not pdf_transport.STRONG_ETAG.fullmatch(tag) or not 96 <= size <= 2**40):
            return unknown
        token = sha256(f"{url}\0{tag}\0{size}".encode()).hexdigest()
        return dict(state="update_available", evidence="Publisher changed the regional GIS archive",
                    candidate_url=url, candidate_bytes=size, candidate_etag=tag,
                    candidate_token=token, candidate_edition=response.get("last_modified") or tag)
    except (OSError, ValueError, TypeError, KeyError):
        return unknown
