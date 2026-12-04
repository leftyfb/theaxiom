"""Bounded original JPEG and ZIP assets for managed catalogs.

JPEG validation checks the marker/segment structure, frame limits and scan
framing, not pixel semantics. ZIPs are verified as opaque download-only
archives: no extraction, execution, or serving of their individual members.
"""
from contextlib import contextmanager
import hashlib
import re
import stat
import struct
import zipfile
import zlib

from . import acquisition_queue, catalog_store, pdf_source, pdf_transport

FORMATS = frozenset({"jpeg", "zip"})
MAX_BYTES = pdf_source.MAX_CATALOG_ASSET_BYTES
MAX_DIMENSION = 20_000
MAX_PIXELS = 160_000_000
MAX_ZIP_ENTRIES = 2048
MAX_ZIP_UNCOMPRESSED = 1024 * 1024 * 1024
MAX_ZIP_MEMBER = 512 * 1024 * 1024
CHUNK = pdf_source.CHUNK
_MARKER = re.compile(rb"\xff([\x00-\xfe])")
ROUTE_PREFIX = "/api/library/asset/"
ROUTE = re.compile(ROUTE_PREFIX + r"(catalog-item-[a-f0-9]{48})(/original)?\Z")


def _read_exact(stream, size):
    data = stream.read(size)
    if len(data) != size:
        raise ValueError("Truncated JPEG segment")
    return data


def _marker(stream):
    if _read_exact(stream, 1) != b"\xff":
        raise ValueError("Missing JPEG marker")
    while (code := _read_exact(stream, 1)[0]) == 255:
        pass
    if code == 0:
        raise ValueError("Unexpected stuffed JPEG byte")
    return code


def _scan_marker(stream):
    """Find the next real marker in bounded chunks; ignore stuffing/restarts."""
    carry = b""
    start = stream.tell()
    while block := stream.read(CHUNK):
        origin = stream.tell() - len(block) - len(carry)
        data = carry + block
        for match in _MARKER.finditer(data):
            code = match[1][0]
            if code == 0 or 0xd0 <= code <= 0xd7:
                continue
            if origin + match.start() <= start:
                raise ValueError("Empty JPEG scan")
            stream.seek(origin + match.end())
            return code
        carry = b"\xff" if data.endswith(b"\xff") else b""
    raise ValueError("Missing JPEG end marker")


def jpeg_dimensions(stream):
    stream.seek(0)
    if _read_exact(stream, 2) != b"\xff\xd8":
        raise ValueError("Invalid JPEG signature")
    dimensions, components, frame = None, set(), None
    quant_tables, huffman_tables = set(), set()
    scans = 0
    marker = _marker(stream)
    while marker != 0xd9:
        if marker in {0xd8, 0x01} or 0xd0 <= marker <= 0xd7:
            raise ValueError("Unexpected standalone JPEG marker")
        length = int.from_bytes(_read_exact(stream, 2), "big")
        if length < 2:
            raise ValueError("Invalid JPEG segment length")
        data = _read_exact(stream, length - 2)
        if marker in {0xc0, 0xc1, 0xc2}:
            if dimensions or len(data) < 6 or data[0] != 8:
                raise ValueError("Unsupported or duplicate JPEG frame")
            height, width = int.from_bytes(data[1:3], "big"), int.from_bytes(data[3:5], "big")
            count = data[5]
            if (not 0 < width <= MAX_DIMENSION or not 0 < height <= MAX_DIMENSION
                    or width * height > MAX_PIXELS or count not in {1, 3, 4}
                    or len(data) != 6 + 3 * count):
                raise ValueError("JPEG frame dimensions or components exceed limits")
            components = set(data[6::3])
            if len(components) != count or any(
                    not 1 <= data[i] >> 4 <= 4 or not 1 <= data[i] & 15 <= 4
                    or data[i+1] > 3 for i in range(7, len(data), 3)):
                raise ValueError("Invalid JPEG frame components")
            dimensions, frame = (width, height), marker
        elif marker == 0xdb:
            pos = 0
            while pos < len(data):
                table = data[pos]
                precision, ident = table >> 4, table & 15
                size = 64 * (precision + 1)
                if precision > 1 or ident > 3 or pos + 1 + size > len(data):
                    raise ValueError("Invalid JPEG quantization table")
                values = data[pos+1:pos+1+size]
                if (not precision and 0 in values) or (precision and any(
                        values[i:i+2] == b"\x00\x00" for i in range(0, size, 2))):
                    raise ValueError("Zero JPEG quantization value")
                quant_tables.add(ident)
                pos += size + 1
            if not data:
                raise ValueError("Empty JPEG quantization segment")
        elif marker == 0xc4:
            pos = 0
            while pos < len(data):
                ident = data[pos]
                lengths = data[pos+1:pos+17]
                count = sum(lengths)
                if (ident >> 4 > 1 or ident & 15 > 3 or len(lengths) != 16
                        or not 0 < count <= 256 or pos + 17 + count > len(data)):
                    raise ValueError("Invalid JPEG Huffman table")
                available = 1
                for n in lengths:
                    available = available * 2 - n
                    if available < 0:
                        raise ValueError("Oversubscribed JPEG Huffman table")
                huffman_tables.add(ident)
                pos += 17 + count
            if not data:
                raise ValueError("Empty JPEG Huffman segment")
        elif marker == 0xda:
            if not dimensions or not quant_tables or not huffman_tables or not data:
                raise ValueError("JPEG scan precedes required tables/frame")
            count = data[0]
            if not 1 <= count <= len(components) or len(data) != 1 + 2*count + 3:
                raise ValueError("Invalid JPEG scan components")
            ids = set(data[1:1+2*count:2])
            selectors = data[2:1+2*count:2]
            first, last, approximation = data[-3:]
            if (len(ids) != count or not ids <= components
                    or any(s >> 4 > 3 or s & 15 > 3 for s in selectors)
                    or not 0 <= first <= last <= 63 or approximation >> 4 > 13
                    or approximation & 15 > 13):
                raise ValueError("Invalid JPEG scan parameters")
            if frame != 0xc2 and (first, last, approximation) != (0, 63, 0):
                raise ValueError("Invalid sequential JPEG scan")
            scans += 1
            if scans > 1024:
                raise ValueError("Too many JPEG scans")
            marker = _scan_marker(stream)
            continue
        elif marker == 0xdd:
            if len(data) != 2:
                raise ValueError("Invalid JPEG restart interval")
        elif not (0xe0 <= marker <= 0xef or marker == 0xfe):
            raise ValueError("Unsupported JPEG marker")
        marker = _marker(stream)
    if not scans or stream.read(1):
        raise ValueError("Missing JPEG scans or trailing data")
    stream.seek(0)
    return dimensions


def _zip_directory_count(stream):
    # Bound central-directory allocation before zipfile parses member objects.
    stream.seek(0, 2)
    length = stream.tell()
    stream.seek(max(0, length - 65557))
    tail = stream.read()
    pos = tail.rfind(b"PK\x05\x06")
    while pos >= 0:
        if len(tail) - pos >= 22:
            _, disk, cd_disk, disk_count, count, size, offset, comment = struct.unpack(
                "<4s4H2IH", tail[pos:pos+22])
            if pos + 22 + comment == len(tail):
                if (disk or cd_disk or disk_count != count or not 1 <= count <= MAX_ZIP_ENTRIES
                        or size > 8 * 1024 * 1024 or offset + size != length - len(tail) + pos):
                    raise ValueError("ZIP directory exceeds limits or uses unsupported spanning")
                return count
        pos = tail.rfind(b"PK\x05\x06", 0, pos)
    raise ValueError("Missing ZIP end record")


def verify_zip(stream, *, stopped=None):
    """Verify bounded, opaque original archive without writing its members."""
    stream.seek(0)
    if stream.read(4) != b"PK\x03\x04":
        raise ValueError("Invalid ZIP signature or empty archive")
    count = _zip_directory_count(stream)
    stream.seek(0)
    try:
        with zipfile.ZipFile(stream) as archive:
            entries = archive.infolist()
            if len(entries) != count:
                raise ValueError("ZIP entry count exceeds limit")
            total, seen, files = 0, set(), 0
            for member in entries:
                if stopped and stopped():
                    raise acquisition_queue.Cancelled()
                name = member.orig_filename
                parts = name.rstrip("/").split("/")
                mode = stat.S_IFMT(member.external_attr >> 16)
                if (not name or len(name) > 1024 or name != member.filename
                        or name.startswith("/") or "\\" in name
                        or any(not part or part in {".", ".."} or ":" in part
                               or any(ord(c) < 32 or ord(c) == 127 for c in part) for part in parts)
                        or mode not in {0, stat.S_IFREG, stat.S_IFDIR}
                        or (mode == stat.S_IFDIR and not member.is_dir())
                        or (mode == stat.S_IFREG and member.is_dir())
                        or "/".join(parts).casefold() in seen
                        or member.flag_bits & 1
                        or member.compress_type not in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}):
                    raise ValueError("Unsafe ZIP member or unsupported compression")
                seen.add("/".join(parts).casefold())
                if member.is_dir():
                    if member.file_size:
                        raise ValueError("Nonempty ZIP directory")
                    continue
                files += 1
                total += member.file_size
                if (member.file_size > MAX_ZIP_MEMBER or total > MAX_ZIP_UNCOMPRESSED
                        or member.file_size > max(1, member.compress_size) * 1000):
                    raise ValueError("ZIP expanded size exceeds limits")
                size = 0
                with archive.open(member) as entry:
                    while block := entry.read(CHUNK):
                        if stopped and stopped():
                            raise acquisition_queue.Cancelled()
                        size += len(block)
                        if size > member.file_size:
                            raise ValueError("ZIP member exceeds declared size")
                if size != member.file_size:
                    raise ValueError("Incomplete ZIP member")
            if not files:
                raise ValueError("ZIP contains no files")
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError, zlib.error) as exc:
        raise ValueError("Invalid ZIP archive") from exc
    stream.seek(0)


def _verify_digest(stream, artifact, *, stopped=None):
    digest, count = hashlib.sha256(), 0
    stream.seek(0)
    while block := stream.read(CHUNK):
        if stopped and stopped():
            raise acquisition_queue.Cancelled()
        count += len(block)
        if count > artifact["bytes"]:
            raise ValueError("Catalog asset size differs from pin")
        digest.update(block)
    if count != artifact["bytes"] or digest.hexdigest() != artifact["sha256"]:
        raise ValueError("Catalog asset size or SHA-256 differs from pin")
    stream.seek(0)


def pin(source_id, config, *, max_bytes=MAX_BYTES):
    kind = config.get("format")
    size, digest, url = (config.get(k, "") for k in ("expected_size_bytes", "sha256", "source_url"))
    if (kind not in FORMATS or not catalog_store.ID_RE.fullmatch(source_id)
            or not pdf_source.valid_source_url(url) or not config.get("license", "").strip()
            or not config.get("provenance", "").strip()
            or not re.fullmatch(r"[1-9][0-9]{0,8}", size) or int(size) > max_bytes
            or not re.fullmatch(r"[a-fA-F0-9]{64}", digest)):
        raise ValueError("Catalog asset requires verified size, digest, provenance and rights")
    return dict(filename=f"{source_id}.{digest.lower()}.{kind}", format=kind,
                bytes=int(size), sha256=digest.lower(), source_url=url)


def install_stream(source_id, kind, stream, *, expected_size=None, expected_sha256=None, stop=None):
    if kind not in FORMATS:
        raise ValueError("Unsupported original catalog asset")
    def verify(target, artifact):
        _verify_digest(target, artifact, stopped=stop)
        if kind == "jpeg":
            jpeg_dimensions(target)
        else:
            verify_zip(target, stopped=stop)
    artifact = pdf_source._install_stream(source_id, stream, format_name=kind, verify=verify,
        expected_size=expected_size, expected_sha256=expected_sha256, stop=stop, max_bytes=MAX_BYTES)
    return dict(artifact, format=kind)


@contextmanager
def installed(artifact, *, verify=False):
    kind = artifact["format"]
    if kind not in FORMATS or not re.fullmatch(
            r"[a-z0-9-]{1,63}\.[a-f0-9]{64}\." + kind, artifact["filename"]):
        raise ValueError("Invalid catalog asset filename")
    with pdf_source._directory("library", format_name=kind) as (directory, mount, _):
        with pdf_source._file(directory, mount, artifact["filename"], artifact["bytes"]) as stream:
            if verify:
                _verify_digest(stream, artifact)
            yield stream


def ready(artifact, *, verify=False):
    if artifact:
        try:
            with installed(artifact, verify=verify):
                return True
        except (OSError, ValueError):
            pass
    return False


def download(source_id, kind, url, *, expected_size=None, expected_sha256=None, stop=None, progress=None):
    if kind not in FORMATS:
        raise ValueError("Unsupported catalog asset")
    with pdf_transport.open_pdf(url, format_name=kind, limit=MAX_BYTES,
            total_seconds=pdf_transport.CATALOG_TOTAL_SECONDS,
            idle_seconds=pdf_transport.CATALOG_IDLE_SECONDS) as stream:
        body = pdf_transport.ProgressBody(stream, progress) if progress else stream
        return install_stream(source_id, kind, body, expected_size=expected_size,
                              expected_sha256=expected_sha256, stop=stop)
