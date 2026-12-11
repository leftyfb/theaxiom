"""Bounded, direct HTTPS PDF transport. No proxies; every redirect is independently validated."""
from contextlib import contextmanager
from email.utils import parsedate_to_datetime
import errno
import http.client
import ipaddress
import re
import socket
import ssl
import time
import threading
from typing import Callable, TypeVar
from urllib.parse import urlsplit, urljoin

from . import pdf_source
from .acquisition_queue import Cancelled

TIMEOUT = 10
TOTAL_SECONDS = 25
# Managed catalogs may contain publisher-generated, larger documents.
CATALOG_TOTAL_SECONDS = 180
CATALOG_IDLE_SECONDS = 30
MAX_REDIRECTS = 3
MAX_METADATA_REDIRECTS = 3
METADATA_REDIRECT_HOST_POLICIES = {
    "static.openfoodfacts.org": frozenset({
        "openfoodfacts-ds.s3.eu-west-3.amazonaws.com",
    }),
}
RETRY_DELAYS = (1, 2, 4)
MAX_RETRY_AFTER = 30
STRONG_ETAG = re.compile(r'"[\x21\x23-\x7e]{1,200}"')
T = TypeVar("T")


class DownloadError(ValueError):
    """Sanitized remote transport failure, distinct from local storage errors."""

    def __init__(self, message, *, http_status=None):
        super().__init__(message)
        self.http_status = http_status


class MetadataRedirectError(ValueError):
    """A publisher redirect violated the explicit metadata redirect policy."""


class ResumeRangeRejected(DownloadError):
    """Publisher cannot serve the requested continuation; no bytes were appended."""


class RetryableDownloadError(DownloadError):
    def __init__(self, message, *, retry_after: float = 0, http_status=None):
        super().__init__(message, http_status=http_status)
        self.retry_after = retry_after


def _retry_after(headers):
    values = headers.get_all("Retry-After", [])
    if len(values) != 1 or len(values[0]) > 128:
        return 0
    value = values[0].strip()
    if re.fullmatch(r"[0-9]+", value):
        return min(MAX_RETRY_AFTER, int(value))
    stamp = _http_date(value)
    return min(MAX_RETRY_AFTER, max(0, stamp - time.time())) if stamp is not None else 0


def _http_date(value):
    try:
        date = parsedate_to_datetime(value)
        return date.timestamp() if date.tzinfo is not None else None
    except (ValueError, TypeError, OverflowError, OSError):
        return None


def resume_validator(etag, last_modified):
    if isinstance(etag, str) and STRONG_ETAG.fullmatch(etag):
        return etag
    if (isinstance(last_modified, str) and re.fullmatch(r"[\x20-\x7e]{1,200}", last_modified)
            and _http_date(last_modified) is not None):
        return last_modified
    return None


def _wait_for_retry(delay, stopped):
    if stopped is None:
        time.sleep(delay)
        return
    deadline = time.monotonic() + delay
    while not stopped():
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return
        time.sleep(min(0.1, remaining))
    raise Cancelled()


def run_with_download_retries(attempt: Callable[[], T], *, stopped=None, on_retry=None, wait=None, retries_used=0) -> T:
    """Run a transfer in the caller's existing job/lock, never retrying publication."""
    remaining = max(0, len(RETRY_DELAYS) - retries_used)
    for count in range(remaining + 1):
        if stopped is not None and stopped():
            raise Cancelled()
        try:
            return attempt()
        except RetryableDownloadError as exc:
            if stopped is not None and stopped():
                raise Cancelled() from exc
            if count == remaining:
                raise
            delay = max(RETRY_DELAYS[count + retries_used], min(MAX_RETRY_AFTER, exc.retry_after))
            if on_retry is not None:
                on_retry(count + 1, delay, exc)
            if wait is None:
                _wait_for_retry(delay, stopped)
            elif wait(delay):  # threading.Event.wait for ZIM workers
                raise Cancelled() from exc
    raise AssertionError("Download retry loop did not terminate")


@contextmanager
def _network_errors():
    """Classify only exceptions raised by network operations, not by consumers."""
    try:
        yield
    except socket.gaierror as exc:
        error = RetryableDownloadError if exc.errno == socket.EAI_AGAIN else DownloadError
        raise error("Publisher DNS lookup failed") from exc
    except ssl.SSLEOFError as exc:
        raise RetryableDownloadError("Publisher interrupted the TLS connection") from exc
    except ssl.SSLError as exc:
        raise DownloadError("Publisher TLS validation or handshake failed") from exc
    except (TimeoutError, ConnectionError, http.client.IncompleteRead, http.client.RemoteDisconnected) as exc:
        raise RetryableDownloadError("Publisher connection interrupted or timed out") from exc
    except OSError as exc:
        error = (RetryableDownloadError if exc.errno in {
            errno.ETIMEDOUT, errno.ENETDOWN, errno.ENETUNREACH, errno.ENETRESET, errno.EHOSTUNREACH,
        } else DownloadError)
        raise error("Publisher network connection failed") from exc
    except http.client.HTTPException as exc:
        raise DownloadError("Invalid publisher HTTP response") from exc


def _public_addresses(host):
    results = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
    addresses = []
    for family, kind, proto, _, sockaddr in results:
        ip = ipaddress.ip_address(sockaddr[0])
        if (family not in (socket.AF_INET, socket.AF_INET6) or not ip.is_global
                or ip.is_multicast or ip.is_reserved or ip.is_loopback
                or ip.is_link_local or getattr(ip, "ipv4_mapped", None)
                or getattr(ip, "sixtofour", None) or getattr(ip, "teredo", None)
                or ip in ipaddress.ip_network("64:ff9b::/96")
                or ip in ipaddress.ip_network("64:ff9b:1::/48")):
            raise ValueError("PDF host resolves to a non-public or unsupported address")
        addresses.append((family, kind, proto, sockaddr))
    if not addresses:
        raise ValueError("PDF host has no usable public address")
    return addresses


class _PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host, address, deadline, *, idle_seconds=TIMEOUT):
        super().__init__(host, timeout=idle_seconds, context=ssl.create_default_context())
        self.address = address
        self.deadline = deadline

    def connect(self):
        family, kind, proto, sockaddr = self.address
        raw = socket.socket(family, kind, proto)
        try:
            raw.settimeout(min(self.timeout, _remaining(self.deadline)))
            raw.connect(sockaddr)
            raw.settimeout(min(self.timeout, _remaining(self.deadline)))
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


def _remaining(deadline):
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError("PDF download deadline exceeded")
    return left


class _BoundedBody:
    def __init__(self, response, deadline, length, limit=None, *, etag=None, last_modified=None, total_size=None):
        self.response = response
        self.etag = etag
        self.last_modified = last_modified
        self.total_size = total_size
        self.deadline = deadline
        self.length = length
        self.count = 0
        self.finished = False
        self.limit = pdf_source.MAX_BYTES if limit is None else limit

    def read(self, size):
        # read1 avoids waiting to fill a large buffer under a slow-drip response.
        with _network_errors():
            _remaining(self.deadline)
            data = self.response.read1(size)
            _remaining(self.deadline)
        self.count += len(data)
        if self.count > self.limit:
            raise ValueError("PDF exceeds download limit")
        if not data and self.length is not None and self.count < self.length:
            raise RetryableDownloadError("Publisher response body is incomplete")
        if not data:
            self.finished = True
        return data


class ConnectionPool:
    """Acquisition-local, bounded idle connections; never share active sockets."""
    def __init__(self, maximum=8):
        self.maximum = maximum
        self.lock = threading.Lock()
        self.idle = []

    def take(self, host, addresses, deadline):
        with self.lock:
            for index, (origin, connection) in enumerate(self.idle):
                if origin == host and connection.address in addresses:
                    self.idle.pop(index)
                    connection.deadline = deadline
                    connection.sock.settimeout(min(TIMEOUT, _remaining(deadline)))
                    return connection
        return _PinnedHTTPS(host, addresses[0], deadline)

    def release(self, host, connection):
        with self.lock:
            if len(self.idle) < self.maximum and connection.sock is not None:
                self.idle.append((host, connection))
                return
        connection.close()

    def close(self):
        with self.lock:
            for _, connection in self.idle:
                connection.close()
            self.idle.clear()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


@contextmanager
def open_pdf(url, *, format_name="pdf", limit=None, total_seconds=None, offset=0, validator=None, required_etag=None, media_type=None, pool=None, idle_seconds=None, reviewed_archive_redirects=False):
    if format_name not in {"pdf", "epub", "zim", "jpeg", "zip"} or (format_name == "zim" and (limit is None or total_seconds is None)):
        raise ValueError("Unsupported document format")
    if offset and (format_name != "zim" or type(offset) is not int or not 0 < offset < limit
                   or not isinstance(validator, str) or not validator
                   or not re.fullmatch(r"[\x20-\x7e]{1,202}", validator)):
        raise ValueError("Safe ZIM resume requires a validated offset and upstream validator")
    if required_etag is not None and (format_name not in {"pdf", "epub", "zim"} or (offset and validator != required_etag) or not isinstance(required_etag, str) or not STRONG_ETAG.fullmatch(required_etag)):
        raise ValueError("Document replacement requires a strong ETag")
    if reviewed_archive_redirects and (format_name != "zim" or required_etag is None):
        raise ValueError("Reviewed archive redirect policy requires a pinned archive")
    approved_hosts = (METADATA_REDIRECT_HOST_POLICIES.get(urlsplit(url).hostname, frozenset())
                      if reviewed_archive_redirects else frozenset())
    limit = pdf_source.MAX_BYTES if limit is None else limit
    deadline = time.monotonic() + (TOTAL_SECONDS if total_seconds is None else total_seconds)
    visited = set()
    for hop in range(MAX_REDIRECTS + 1):
        if not isinstance(url, str) or not pdf_source.valid_source_url(url):
            raise ValueError("PDF download requires a direct plain HTTPS document URL")
        canonical = urlsplit(url)
        key = (canonical.hostname, canonical.path)
        if key in visited:
            raise ValueError("PDF redirect loop")
        visited.add(key)
        with _network_errors():
            _remaining(deadline)
            addresses = _public_addresses(canonical.hostname)
            _remaining(deadline)
        # Each hop has its own DNS validation, numeric socket pin and TLS identity.
        connection = (pool.take(canonical.hostname, addresses, deadline) if pool is not None
                      else _PinnedHTTPS(canonical.hostname, addresses[0], deadline,
                          **({"idle_seconds": idle_seconds} if idle_seconds is not None else {})))
        reusable = False
        try:
            headers = {
                "Accept": (media_type or {"epub": "application/epub+zip", "pdf": "application/pdf", "zim": "application/octet-stream",
                                    "jpeg": "image/jpeg", "zip": "application/zip"}[format_name]) + ", application/octet-stream",
                "Accept-Encoding": "identity", "Connection": "keep-alive" if pool is not None else "close",
                "User-Agent": "The-Axiom PDF acquisition",
            }
            if required_etag is not None:
                headers["If-Match"] = required_etag
            if offset:
                headers["Range"] = f"bytes={offset}-"
                headers["If-Range"] = validator
            with _network_errors():
                connection.request("GET", canonical.path, headers=headers)
                response = connection.getresponse()
            try:
                with _network_errors():
                    _remaining(deadline)
                if response.status in (301, 302, 303, 307, 308):
                    if required_etag is not None and not approved_hosts:
                        raise ValueError("Reviewed document URL redirected; check again")
                    locations = response.headers.get_all("Location", [])
                    if hop == MAX_REDIRECTS:
                        raise ValueError("PDF redirect limit exceeded")
                    if (len(locations) != 1 or not locations[0] or len(locations[0]) > 2048
                            or any(ord(c) <= 32 or ord(c) >= 127 for c in locations[0])
                            or "\\" in locations[0]):
                        raise ValueError("Invalid PDF redirect location")
                    if required_etag is not None:
                        # Use the same explicit publisher trust policy as metadata
                        # discovery, never unrestricted redirects for reviewed bytes.
                        url, _ = _metadata_redirect_url(url, locations[0], approved_hosts)
                    else:
                        url = urljoin(url, locations[0])
                    continue
                if response.status in (408, 429) or 500 <= response.status <= 599:
                    raise RetryableDownloadError(f"Publisher returned HTTP {response.status}",
                                                 retry_after=_retry_after(response.headers), http_status=response.status)
                if offset:
                    if response.status == 200:
                        raise ValueError("Publisher ignored HTTP Range; partial archive preserved")
                    if response.status == 416:
                        raise ResumeRangeRejected("Publisher rejected download resume (HTTP 416)", http_status=416)
                    if response.status != 206:
                        raise DownloadError(f"Download resume rejected by publisher (HTTP {response.status})", http_status=response.status)
                elif response.status != 200:
                    raise DownloadError(f"PDF server returned HTTP {response.status}", http_status=response.status)
                encoding = response.getheader("Content-Encoding")
                if encoding and encoding.strip().lower() != "identity":
                    raise ValueError("Encoded PDF responses are unsupported")
                lengths = response.headers.get_all("Content-Length", [])
                transfers = response.headers.get_all("Transfer-Encoding", [])
                if transfers and (lengths or transfers != ["chunked"]):
                    raise ValueError("Ambiguous PDF response framing")
                length = None
                if lengths:
                    if len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit() or len(lengths[0]) > (20 if format_name == "zim" else 10):
                        raise ValueError("Invalid PDF response size")
                    length = int(lengths[0])
                    if not 0 < length <= limit:
                        raise ValueError("PDF response size exceeds limits")
                etags = response.headers.get_all("ETag", [])
                modified = response.headers.get_all("Last-Modified", [])
                if len(etags) > 1 or len(modified) > 1:
                    raise ValueError("Ambiguous publisher validator")
                etag = etags[0] if etags and STRONG_ETAG.fullmatch(etags[0]) else None
                if required_etag is not None and etag != required_etag:
                    raise ValueError("Publisher document changed since update check")
                last_modified = modified[0] if modified and re.fullmatch(r"[\x20-\x7e]{1,200}", modified[0]) else None
                if format_name == "zim" and last_modified and _http_date(last_modified) is None:
                    last_modified = None
                total_size = length
                if offset:
                    ranges = response.headers.get_all("Content-Range", [])
                    match = re.fullmatch(r"bytes ([0-9]+)-([0-9]+)/([0-9]+)", ranges[0]) if len(ranges) == 1 else None
                    if not match:
                        raise ValueError("Missing or malformed Download Content-Range")
                    first, last, total_size = map(int, match.groups())
                    if first != offset or last < first or total_size > limit or total_size != last + 1:
                        raise ValueError("Download Content-Range does not match saved offset")
                    if length is not None and length != last - first + 1:
                        raise ValueError("Download Content-Range length mismatch")
                    length = last - first + 1
                    if validator != etag and validator != last_modified:
                        raise ValueError("Publisher changed download identity since partial download")
                body = _BoundedBody(response, deadline, length, limit - offset,
                                   etag=etag if format_name == "zim" or hop == 0 else None, last_modified=last_modified, total_size=total_size)
                yield body
                reusable = (pool is not None and body.finished and not response.will_close
                            and (length is not None or transfers == ["chunked"]))
                return
            finally:
                response.close()
        finally:
            if reusable:
                pool.release(canonical.hostname, connection)
            else:
                connection.close()


class ProgressBody:
    """Report actual received bytes, never the storage reservation."""
    def __init__(self, stream, progress):
        self.stream, self.progress = stream, progress
        self.total = getattr(stream, "total_size", None)
        self.received = 0
        self.progress("downloading", 0, self.total)

    def read(self, size):
        data = self.stream.read(size)
        self.received += len(data)
        self.progress("downloading" if data else "verifying", self.received, self.total)
        return data


def download(source_id, url, *, expected_size=None, expected_sha256=None, capture_validator=False, stop=None, limit=None,
             progress=None, total_seconds=None, idle_seconds=None):
    options = {"max_bytes": limit} if limit is not None else {}
    transport = {key: value for key, value in dict(limit=limit, total_seconds=total_seconds,
                                                   idle_seconds=idle_seconds).items() if value is not None}
    with open_pdf(url, **transport) as stream:
        body = ProgressBody(stream, progress) if progress else stream
        artifact = pdf_source.install_stream(source_id, body, expected_size=expected_size,
                                             expected_sha256=expected_sha256, **options, **({"stop": stop} if stop else {}))
        # Only expose the validator from the exact successful GET that was
        # installed. It is not independent evidence of a newer edition.
        return (artifact, stream.etag) if capture_validator else artifact


def _metadata_redirect_url(current_url, location, allowed_hosts):
    if not isinstance(location, str) or not location or len(location) > 4096:
        raise MetadataRedirectError("Publisher metadata redirect has an invalid Location")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in location):
        raise MetadataRedirectError("Publisher metadata redirect has an invalid Location")
    target = urljoin(current_url, location)
    try:
        parsed = urlsplit(target)
        host = parsed.hostname or ""
        valid_host = (len(host) <= 253 and "." in host
                      and all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                              for label in host.split(".")))
        valid_path = (parsed.path.startswith("/") and len(parsed.path) <= 2048
                      and not any(part in {".", ".."} for part in parsed.path.split("/")))
        valid_query = (len(parsed.query) <= 2048
                       and not any(ord(ch) < 32 or ord(ch) == 127 for ch in parsed.query))
        if (parsed.scheme != "https" or not valid_host or parsed.username or parsed.password
                or parsed.port not in (None, 443) or parsed.fragment
                or not valid_path or not valid_query or parsed.netloc.lower() != host):
            raise MetadataRedirectError("Publisher metadata redirect target failed HTTPS URL validation")
        current_host = urlsplit(current_url).hostname
        if host != current_host and host not in allowed_hosts:
            raise MetadataRedirectError("Publisher metadata redirect host is not authorized")
        return target, host
    except ValueError as exc:
        if str(exc).startswith("Publisher metadata"):
            raise
        raise ValueError("Publisher metadata redirect target failed HTTPS URL validation") from exc


def metadata_failure_evidence(exc):
    """Return fixed, non-sensitive diagnostic text, never raw network errors."""
    safe = {
        "Metadata check requires a plain HTTPS source URL",
        "Conditional HEAD requires a strong, safe ETag",
        "Invalid metadata check deadline",
        "Invalid metadata redirect host policy",
        "Publisher metadata redirect has an invalid Location",
        "Publisher metadata redirect target failed HTTPS URL validation",
        "Publisher metadata redirect host is not authorized",
        "Publisher metadata redirect limit exceeded",
        "Publisher metadata redirect loop detected",
        "PDF host resolves to a non-public or unsupported address",
        "PDF host has no usable public address",
        "Encoded metadata response refused",
        "Unexpected transfer framing on metadata response",
        "Ambiguous metadata response headers",
        "Invalid document metadata length",
        "Unexpected document probe range",
        "Unsolicited conditional response",
    }
    cause = exc
    for _ in range(4):
        if isinstance(cause, ValueError) and str(cause) in safe:
            return str(cause)
        if isinstance(cause, socket.gaierror):
            return "Publisher DNS lookup failed"
        if isinstance(cause, ssl.SSLError):
            return "Publisher TLS validation or handshake failed"
        if isinstance(cause, TimeoutError):
            return "Publisher metadata request timed out"
        if isinstance(cause, http.client.HTTPException):
            return "Invalid publisher HTTP response"
        if cause.__cause__ is None:
            break
        cause = cause.__cause__
    if isinstance(cause, OSError):
        return "Publisher network connection failed"
    return "Publisher metadata request failed HTTPS, public address, response, or timeout checks"


def probe_document_metadata(url, *, if_none_match=None, total_seconds=15,
                            allowed_redirect_hosts=None):
    """Read representation headers through a bounded, explicitly trusted HTTPS redirect chain.

    Every hop is independently validated and DNS-pinned. Only the configured
    publisher host's explicit redirect policy can authorize a cross-origin
    target. No response body is read and metadata never authorizes an update.
    """
    if not isinstance(url, str) or not pdf_source.valid_source_url(url):
        raise ValueError("Metadata check requires a plain HTTPS source URL")
    if (if_none_match is not None and
            (not isinstance(if_none_match, str)
             or re.fullmatch(r'"[\x21\x23-\x7e]{1,200}"', if_none_match) is None)):
        raise ValueError("Conditional HEAD requires a strong, safe ETag")
    if (type(total_seconds) not in (float, int)
            or not 0 < total_seconds <= TOTAL_SECONDS):
        raise ValueError("Invalid metadata check deadline")
    initial_host = urlsplit(url).hostname
    if allowed_redirect_hosts is None:
        allowed_redirect_hosts = METADATA_REDIRECT_HOST_POLICIES.get(initial_host, frozenset())
    if (not isinstance(allowed_redirect_hosts, (set, frozenset))
            or any(not isinstance(host, str) or not re.fullmatch(
                r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+",
                host) for host in allowed_redirect_hosts)):
        raise ValueError("Invalid metadata redirect host policy")
    allowed_redirect_hosts = frozenset(allowed_redirect_hosts)
    deadline = time.monotonic() + total_seconds
    headers = {"Accept-Encoding": "identity", "Connection": "close",
               "User-Agent": "The-Axiom document metadata check"}
    if if_none_match is not None:
        headers["If-None-Match"] = if_none_match
    current = url
    visited = {current}
    redirects = 0
    while True:
        parsed = urlsplit(current)
        addresses = _public_addresses(parsed.hostname)
        _remaining(deadline)
        result = _metadata_request_addresses(current, parsed, addresses, deadline, "HEAD", headers)
        location = result.pop("redirect_location", None)
        if location is None:
            break
        if redirects >= MAX_METADATA_REDIRECTS:
            raise MetadataRedirectError("Publisher metadata redirect limit exceeded")
        if not allowed_redirect_hosts:
            # Preserve the historical fail-closed behavior for sources that
            # have no publisher-specific cross-origin redirect policy.
            result.pop("redirect_location", None)
            result["error"] = "metadata unavailable"
            break
        target, target_host = _metadata_redirect_url(current, location, allowed_redirect_hosts)
        if target in visited:
            raise MetadataRedirectError("Publisher metadata redirect loop detected")
        visited.add(target)
        if target_host != parsed.hostname:
            # Conditional validators are representation-specific. Do not send
            # even safe origin-bound headers across a host boundary.
            headers = {key: value for key, value in headers.items() if key != "If-None-Match"}
        current = target
        redirects += 1
    if ("If-None-Match" in headers and result.get("status") in (403, 405, 501)):
        head_status = result["status"]
        parsed = urlsplit(current)
        addresses = _public_addresses(parsed.hostname)
        result = _metadata_request_addresses(
            current, parsed, addresses, deadline, "GET",
            dict(headers, Range="bytes=0-0"))
        result["head_status"] = head_status
    result["source_url"] = url
    return result


def _metadata_request_addresses(url, parsed, addresses, deadline, method, headers):
    """Try a bounded set of validated DNS addresses within the original deadline.

    Only connection/timeout failures permit another address. TLS certificate,
    HTTP framing and policy failures remain fail-closed. Never read a body.
    """
    candidates = list(dict.fromkeys(addresses))
    # Prefer a different address family for the second attempt, if available.
    if len(candidates) > 1:
        alternate = next((i for i, address in enumerate(candidates)
                          if address[0] != candidates[0][0]), None)
        if alternate is not None:
            candidates.insert(1, candidates.pop(alternate))
    for index, address in enumerate(candidates[:3]):
        try:
            remaining = _remaining(deadline)
            # Reserve time for an alternative address rather than spending
            # the entire budget on a single unreachable publisher address.
            attempt_deadline = (time.monotonic() + min(remaining, 5)
                                if index + 1 < min(len(candidates), 3)
                                else deadline)
            return _document_metadata_request(url, parsed, address,
                                              attempt_deadline, method, headers)
        except DownloadError as exc:
            cause = exc.__cause__
            if (index + 1 >= min(len(candidates), 3)
                    or not isinstance(cause, OSError)
                    or isinstance(cause, (ssl.SSLError, socket.gaierror))):
                raise
    raise AssertionError("No validated metadata address")


def _document_metadata_request(url, parsed, address, deadline, method, headers):
    _remaining(deadline)
    connection = _PinnedHTTPS(parsed.hostname, address, deadline)
    try:
        path = parsed.path + ("?" + parsed.query if parsed.query else "")
        connection.request(method, path, headers=headers)
        response = connection.getresponse()
        try:
            _remaining(deadline)
            if response.status in (301, 302, 303, 307, 308):
                locations = response.headers.get_all("Location", [])
                if len(locations) != 1 or not locations[0]:
                    return {"source_url": url, "reachable": False, "status": response.status,
                            "etag": "", "last_modified": "", "content_length": "",
                            "error": "metadata unavailable"}
                return {"source_url": url, "reachable": False, "status": response.status,
                        "etag": "", "last_modified": "", "content_length": "",
                        "redirect_location": locations[0], "error": "metadata redirect"}
            expected = (200, 304) if method == "HEAD" else (206, 304)
            if response.status not in expected:
                return {"source_url": url, "reachable": False,
                        "status": response.status, "etag": "",
                        "last_modified": "", "content_length": "",
                        "error": "metadata unavailable"}
            if response.getheader("Content-Encoding") not in (None, "identity"):
                raise ValueError("Encoded metadata response refused")
            if response.headers.get_all("Transfer-Encoding", []):
                raise ValueError("Unexpected transfer framing on metadata response")
            etags = response.headers.get_all("ETag", [])
            modified = response.headers.get_all("Last-Modified", [])
            lengths = response.headers.get_all("Content-Length", [])
            if max(len(etags), len(modified), len(lengths)) > 1:
                raise ValueError("Ambiguous metadata response headers")
            etag = (etags[0] if etags and
                    re.fullmatch(r'"[\x21\x23-\x7e]{1,200}"', etags[0])
                    else "")
            last_modified = (modified[0] if modified and
                             re.fullmatch(r"[\x20-\x7e]{1,200}", modified[0])
                             else "")
            size = ""
            if lengths:
                if (not lengths[0].isascii() or not lengths[0].isdecimal()
                        or len(lengths[0]) > 20):
                    raise ValueError("Invalid document metadata length")
                size = lengths[0]
            if response.status == 206:
                ranges = response.headers.get_all("Content-Range", [])
                content_range = (re.fullmatch(r"bytes 0-0/([1-9][0-9]{0,19})", ranges[0])
                                 if len(ranges) == 1 else None)
                if not content_range or size != "1":
                    raise ValueError("Unexpected document probe range")
                size = content_range[1]
            if response.status == 304 and "If-None-Match" not in headers:
                raise ValueError("Unsolicited conditional response")
            return {"source_url": url, "reachable": True, "status": response.status,
                    "etag": etag, "last_modified": last_modified,
                    "validator_kind": "strong" if etag else "weak" if etags and etags[0].startswith("W/") else "missing",
                    "content_length": size, "error": ""}
        finally:
            response.close()
    except (OSError, TimeoutError, http.client.HTTPException) as exc:
        raise DownloadError("Document metadata connection failed or timed out") from exc
    finally:
        connection.close()
