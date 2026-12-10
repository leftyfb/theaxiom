"""Read-only publisher representation checks for verified structured archives.

A strong ETag change is not a newer licensed edition, checksum, or
authorization to transfer. The existing archive and publication stay intact.
"""
from __future__ import annotations

import re

from . import (freshness_probe, pdf_transport, update_check_store,
               update_diagnostics, update_discovery_config, zim_jobs)

UNKNOWN = {"state": "unable_to_determine",
           "evidence": "no comparable installed structured archive origin"}


def check_installed_structured(record, *, probe=None, persist=True, installed_only=False):
    if not isinstance(record, dict) or not isinstance(record.get("configuration"), dict):
        return dict(UNKNOWN)
    sid, config = record.get("source_id"), record["configuration"]
    if config.get("format") not in {"csv", "json"}:
        return dict(UNKNOWN)
    try:
        selected = update_discovery_config.settings(config)
        if selected["method"] != "head":
            return dict(UNKNOWN)
        job = zim_jobs.read(sid)
        if (not job or job.get("state") != "completed" or job.get("verified") is not True
                or not zim_jobs.matches(job, config) or not zim_jobs.installed(job, config)):
            return None if installed_only else dict(UNKNOWN)
        artifact = job["artifact"]
        digest = artifact["sha256"]
        url = job["configuration"]["source_url"]
        cache_id = update_discovery_config.cache_identity(config, digest)
        recheck = update_check_store.pending_recheck_token(sid)
        etag = job.get("etag")
        if (selected["endpoint"] != url or not isinstance(etag, str)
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
