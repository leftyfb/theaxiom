"""PMTiles v3 vector archive envelope checks and publication projection."""
import re
import struct
import hashlib
import json
import os
from pathlib import Path
from uuid import uuid4
from . import publication, zim_jobs, pdf_source

ROUTE = re.compile(r"/api/library/pmtiles/([a-z0-9-]{1,63})(/map\.pmtiles)?\Z")


def check_header(header, size):
    """Validate the v3 vector header and all file section bounds."""
    if len(header) != 127 or header[:8] != b"PMTiles\x03":
        raise ValueError("Invalid PMTiles v3 header")
    root, root_len, metadata, metadata_len, leaves, leaves_len, tiles, tiles_len = struct.unpack_from("<8Q", header, 8)
    sections = sorted((start, start + length) for start, length in ((root, root_len), (metadata, metadata_len), (leaves, leaves_len), (tiles, tiles_len)) if length)
    if (not 127 <= root < size or not root_len or not tiles_len
            or any(start < 127 or end > size for start, end in sections)
            or any(previous[1] > following[0] for previous, following in zip(sections, sections[1:]))
            or header[99] != 1
            or header[97] not in (1, 2) or header[98] not in (1, 2)
            or not 0 <= header[100] <= header[101] <= 30):
        raise ValueError("Invalid PMTiles section bounds or vector tile type")


def overlay_name(source_id, digest, config):
    projection = json.dumps([1, config["map_input_layer"], config["map_overlay_layer"]],
                            separators=(",", ":"))
    return f"{source_id}.{digest}.{hashlib.sha256(projection.encode()).hexdigest()[:16]}.pmtiles"


def prepare_overlay(fd, source_id, digest, config, *, available, check_mount, stopped,
                    progress=lambda stage: None):
    """Convert the verified GIS ZIP before its source edition is promoted."""
    from . import map_conversion
    name = overlay_name(source_id, digest, config)
    with pdf_source._directory("library", writing=True, format_name="pmtiles") as (root, mount, _):
        try:
            info = os.stat(name, dir_fd=root, follow_symlinks=False)
            with pdf_source._file(root, mount, name, info.st_size) as stream:
                check_header(stream.read(127), info.st_size)
                sha = hashlib.sha256()
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    if stopped():
                        raise InterruptedError("Map conversion cancelled")
                    sha.update(block)
            progress("ready")
            return {"filename": name, "sha256": sha.hexdigest(), "bytes": info.st_size}
        except FileNotFoundError:
            pass
        temp = ".overlay-" + uuid4().hex
        target = Path(f"/proc/self/fd/{root}/{temp}")
        def check_storage():
            check_mount()
            if pdf_source._mount_id(root) != mount or available() < 0:
                raise ValueError("Map conversion exceeded storage reserve")
        try:
            check_storage()
            result = map_conversion.build(
                f"/proc/self/fd/{fd}", target, input_layer=config["map_input_layer"],
                output_layer=config["map_overlay_layer"],
                provenance=config.get("provenance") or f'{config["source_url"]} (SHA-256: {digest})',
                stopped=stopped, check_storage=check_storage,
                source_is_zip=True, write_manifest=False, progress=progress)
            if stopped():
                raise InterruptedError("Map conversion cancelled")
            check_storage()
            os.link(temp, name, src_dir_fd=root, dst_dir_fd=root, follow_symlinks=False)
            os.fsync(root)
            progress("ready")
            return {"filename": name, "sha256": result["sha256"], "bytes": result["bytes"]}
        finally:
            try:
                os.unlink(temp, dir_fd=root)
            except FileNotFoundError:
                pass


def installed_overlay(job, *, checked_directory=None):
    """Pin the derived map belonging to the verified source edition."""
    if not job or job.get("configuration", {}).get("format") != "zip":
        return None
    artifact = job.get("artifact", {}).get("map_overlay_artifact", {})
    source = job.get("artifact", {}).get("sha256")
    if (not isinstance(source, str) or not re.fullmatch(r"[a-f0-9]{64}", source)
            or artifact.get("filename") != overlay_name(job.get("source_id"), source, job["configuration"])
            or not re.fullmatch(r"[a-f0-9]{64}", artifact.get("sha256", ""))
            or type(artifact.get("bytes")) is not int):
        return None
    def verify(root, mount):
        with pdf_source._file(root, mount, artifact["filename"], artifact["bytes"]) as stream:
            check_header(stream.read(127), artifact["bytes"])
        return artifact

    try:
        if checked_directory is not None:
            return verify(*checked_directory)
        with pdf_source._directory("library", format_name="pmtiles") as (root, mount, _):
            return verify(root, mount)
    except (OSError, ValueError):
        return None


def remove_overlay_for(job):
    """Remove only the derived archive recorded for an explicitly deleted edition."""
    artifact = installed_overlay(job)
    if not artifact:
        return False
    with pdf_source._directory("library", writing=True, format_name="pmtiles") as (root, mount, _):
        with pdf_source._file(root, mount, artifact["filename"], artifact["bytes"]) as stream:
            pdf_source.unlink_managed_file(root, stream, artifact["filename"])
        os.fsync(root)
    return True


def status(record, *, verified=None):
    sid = record["source_id"]
    path = "/api/library/pmtiles/" + sid
    result = dict(enabled=False, verified=False, serving=False, published=False,
                  path=path, entry_path=path, publication_reason="")
    try:
        enabled = publication.load().get(sid, False)
        if verified is None:
            job = zim_jobs.status(sid)
            kind = record["configuration"].get("format")
            verified = bool(job and job.get("verified") is True and job.get("active") is False
                            and kind in {"pmtiles", "zip"}
                            and zim_jobs.installed(job, job["configuration"])
                            and (kind != "zip" or installed_overlay(job)))
        else:
            verified = bool(verified)
        rights = bool(record["configuration"].get("license", "").strip())
        ready = enabled and verified and rights
        return dict(result, enabled=enabled, verified=verified, serving=ready, published=ready,
                    ready_for_publication=verified, requires_rights_acknowledgement=verified and not rights)
    except (OSError, ValueError, KeyError, TypeError):
        return dict(result, error="PMTiles publication state unavailable")


def published_overlays(records):
    """List only verified published PMTiles whose catalog declares a vector overlay."""
    result = []
    for record in records:
        config = record["configuration"]
        role = config.get("map_overlay")
        layer = config.get("map_overlay_layer")
        if (role == "contours" or config.get("format") not in {"pmtiles", "zip"} or not isinstance(role, str)
                or not re.fullmatch(r"[a-z][a-z0-9_-]{0,30}", role)
                or not isinstance(layer, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,62}", layer)):
            continue
        state = status(record)
        if state["published"]:
            title = record["profile"]["title"]
            region = re.search(r"\bfor ([^(]+?) \(published ", title, re.IGNORECASE)
            result.append({"id": record["source_id"], "role": role, "layer": layer,
                           "title": title, "provider": record["profile"].get("publisher") or "Other",
                           "coverage": config.get("coverage") or config.get("map_region") or (region.group(1).strip() if region else title),
                           "edition": record["profile"].get("edition") or "",
                           "attribution": config.get("provenance") or record["profile"].get("publisher") or "",
                           "archive": state["path"] + "/map.pmtiles"})
    return result
