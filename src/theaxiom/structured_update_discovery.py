"""Read-only publisher representation checks for verified structured archives.

A strong ETag change is not a newer licensed edition, checksum, or
authorization to transfer. The existing archive and publication stay intact.
"""
from __future__ import annotations

import re
from hashlib import sha256

from . import (zim_source, freshness_probe, pdf_transport, update_check_store,
               update_diagnostics, update_discovery_config, zim_jobs, reviewed_content_cache)

UNKNOWN = {"state": "unable_to_determine",
           "evidence": "no comparable installed structured archive origin"}


MAX_CONTENT_BYTES = reviewed_content_cache.MAX_BYTES
CONTENT_TIMEOUT = 30


def _content_digest(url, *, capture=None):
    """Hash a bounded publisher response; optionally capture the exact bytes."""
    digest = sha256()
    count = 0
    with pdf_transport.open_pdf(url, format_name="zim", limit=MAX_CONTENT_BYTES,
                                total_seconds=CONTENT_TIMEOUT,
                                media_type="application/json, text/csv") as stream:
        while chunk := stream.read(min(65536, MAX_CONTENT_BYTES - count + 1)):
            count += len(chunk)
            if count > MAX_CONTENT_BYTES:
                raise ValueError("Content comparison exceeds transfer limit")
            digest.update(chunk)
            if capture is not None:
                capture.extend(chunk)
    if not count:
        raise ValueError("Empty publisher response")
    return digest.hexdigest(), count


def installed_etag(job):
    """Resolve a verified installed snapshot's capture-time validator.

    Activation historically omits transfer metadata from the serving job.
    A reviewed strong ETag in the installed acquisition configuration was
    enforced by the downloader. Never infer a validator from current HEAD
    metadata or from an uninstalled catalog configuration.
    """
    tag = job.get("etag")
    pinned = job.get("configuration", {}).get("map_etag")
    if tag:
        return tag if isinstance(tag, str) and pdf_transport.STRONG_ETAG.fullmatch(tag) and (not pinned or tag == pinned) else None
    if isinstance(pinned, str) and pdf_transport.STRONG_ETAG.fullmatch(pinned):
        return pinned
    return None


def supported_methods(config, job):
    """Methods the verified local snapshot can compare, independent of policy."""
    if (not job or job.get("state") != "completed" or job.get("verified") is not True
            or job.get("active") is not False or not zim_jobs.matches(job, config)):
        return []
    artifact = job.get("artifact") or {}
    size = artifact.get("bytes")
    if (type(size) is not int or size <= 0
            or not re.fullmatch("[a-f0-9]{64}", artifact.get("sha256") or "")
            or config.get("sha256") and config["sha256"].lower() != artifact["sha256"]):
        return []
    methods = ["head"] if installed_etag(job) else []
    if size <= MAX_CONTENT_BYTES:
        methods.append("content")
    return methods


def installed_identity(config, job):
    if update_discovery_config.settings(config)["method"] not in supported_methods(config, job):
        return None
    return dict(sha256=job["artifact"]["sha256"], configuration=job["configuration"],
                etag=installed_etag(job))


def snapshot_token(url, tag, size):
    return sha256(f"{url}\0{tag}\0{size}".encode()).hexdigest()


def failed_content_base(sid, config, job, candidate):
    """A failed content pin may differ from the serving job only by size and hash."""
    if (not job or job.get("source_id") != sid or job.get("active") is not False or job.get("verified") is not True
            or job.get("state") != "completed" or not job.get("artifact")
            or not candidate or candidate.get("source_id") != sid or candidate.get("state") != "failed" or candidate.get("artifact")
            or candidate.get("base_artifact") != job["artifact"]
            or config.get("format") not in {"json", "csv"} or not config.get("sha256")
            or not zim_jobs.matches(candidate, config)):
        return False
    selected = update_discovery_config.settings(config)
    if (selected["method"] != "content" or not selected["periodic"]
            or selected["endpoint"] != config["source_url"]):
        return False
    live = job["configuration"]
    return candidate["configuration"] == dict(live, sha256=config["sha256"],
                                               expected_size_bytes=config["expected_size_bytes"])


def check_installed_structured(record, *, probe=None, content_digest=None, persist=True, installed_only=False):
    if not isinstance(record, dict) or not isinstance(record.get("configuration"), dict):
        return dict(UNKNOWN)
    sid, config = record.get("source_id"), record["configuration"]
    if config.get("format") not in {"csv", "json"}:
        return dict(UNKNOWN)
    try:
        selected = update_discovery_config.settings(config)
        if selected["method"] not in {"head", "content"}:
            return dict(UNKNOWN)
        job = zim_jobs.read(sid)
        if (not job or job.get("state") != "completed" or job.get("verified") is not True
                or not (zim_jobs.matches(job, config) or (
                    selected["method"] == "content" and failed_content_base(
                        sid, config, job, zim_jobs.read_candidate(sid))))
                or not zim_jobs.installed(job, job["configuration"])):
            return None if installed_only else dict(UNKNOWN)
        artifact = job["artifact"]
        digest = artifact["sha256"]
        url = job["configuration"]["source_url"]
        cache_id = update_discovery_config.cache_identity(config, digest)
        recheck = update_check_store.pending_recheck_token(sid)
        etag = installed_etag(job)
        known = zim_jobs.read_candidate(sid)
        equivalent = (zim_jobs.equivalent_evidence(sid, job, known)
                      if known and known["state"] == "equivalent" and known["equivalence_finalized"] else None)
        if selected["method"] == "content":
            if (not selected["periodic"] or selected["endpoint"] != url
                    or type(artifact.get("bytes")) is not int
                    or not 0 < artifact["bytes"] <= MAX_CONTENT_BYTES
                    or not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest)):
                result = dict(UNKNOWN, evidence="Content comparison requires an enabled exact-URL verified archive within 16 MiB")
            else:
                try:
                    capture = bytearray() if persist and content_digest is None else None
                    candidate, count = (content_digest(url) if content_digest is not None else
                                        _content_digest(url, capture=capture))
                    if (not isinstance(candidate, str) or not re.fullmatch(r"[a-f0-9]{64}", candidate)
                            or type(count) is not int or not 0 < count <= MAX_CONTENT_BYTES):
                        raise ValueError("Invalid publisher digest")
                    same = candidate == digest or bool(equivalent and candidate == equivalent["candidate_sha256"]
                                                      and count == equivalent["staging_identity"]["bytes"])
                    result = {"state": "representation_unchanged" if same else "representation_changed",
                              "evidence": "Publisher content matches installed or verified equivalent archive" if same else
                              "Bounded publisher content SHA-256 differs; newer edition not independently verified"}
                    if not same:
                        result.update(candidate_snapshot="content", candidate_url=url,
                                      candidate_sha256=candidate, candidate_bytes=count)
                        if capture is not None:
                            # A mutable endpoint may change before the operator acts.
                            reviewed_content_cache.store(sid, url, capture)
                except (OSError, ValueError):
                    result = dict(UNKNOWN, evidence="Publisher content comparison failed or exceeded 16 MiB")
        elif (selected["endpoint"] != url or not isinstance(etag, str)
                or re.fullmatch(r'"[\x21\x23-\x7e]{1,200}"', etag) is None):
            result = dict(UNKNOWN, evidence="No strong capture-time ETag for the exact installed archive URL")
        else:
            probe = pdf_transport.probe_document_metadata if probe is None else probe
            try:
                update_diagnostics.mark("document_head")
                response = probe(url, if_none_match=etag)
                update_diagnostics.mark("document_compare" if response.get("reachable") else "document_head",
                                        http_status=response.get("status"))
                result = freshness_probe.classify_document_origin(
                    {"verified": True, "source_url": url, "sha256": digest, "etag": etag}, response)
                if (result["state"] == "representation_changed" and equivalent
                        and response.get("etag") == known["configuration"].get("map_etag")
                        and response.get("content_length") == str(equivalent["staging_identity"]["bytes"])):
                    result = dict(state="representation_unchanged",
                                  evidence="Publisher ETag matches previously verified equivalent expanded content")
                if result["state"] == "representation_changed" and selected["periodic"]:
                    tag, size = response.get("etag"), response.get("content_length", "")
                    if (isinstance(tag, str) and pdf_transport.STRONG_ETAG.fullmatch(tag)
                            and isinstance(size, str) and re.fullmatch(r"[1-9][0-9]{0,19}", size)
                            and int(size) <= zim_source.byte_limit(config["format"], config)):
                        token = snapshot_token(url, tag, size)
                        result.update(candidate_snapshot="head", candidate_url=url,
                                      candidate_etag=tag, candidate_bytes=int(size), candidate_token=token)
                if response.get("head_status"):
                    result["evidence"] = ("HEAD returned HTTP %s; conditional range GET returned HTTP %s. " %
                                          (response["head_status"], response.get("status"))) + result["evidence"]
                elif not response.get("reachable") and type(response.get("status")) is int:
                    result["evidence"] = "Publisher metadata unavailable (HTTP %s)" % response["status"]
            except pdf_transport.MetadataRedirectError as exc:
                result = dict(UNKNOWN, evidence=str(exc))
            except (OSError, ValueError):
                result = dict(UNKNOWN, evidence="Publisher metadata request failed validation or timed out")
        if persist:
            update_check_store.save(sid, cache_id, result,
                                    **({"recheck_token": recheck} if recheck is not None else {}))
        return result
    except (OSError, ValueError, TypeError, KeyError):
        return dict(UNKNOWN)
