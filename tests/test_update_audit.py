from __future__ import annotations

import base64
import json
import sqlite3
import zlib
from pathlib import Path

from theaxiom import update_audit


def _record(source_id, *, fmt="zim", method="manual", policy="notify"):
    return {
        "source_id": source_id,
        "profile": {"title": source_id.title(), "edition": "2026-08"},
        "configuration": {
            "format": fmt,
            "source_url": "https://publisher.example/data" if fmt != "zim" else
                "https://download.kiwix.org/zim/wikipedia/wikipedia_en_all_maxi_2026-08.zim",
            "update_method": method,
            "update_policy": policy,
        },
    }


def _check_record(source_id, digest, checked_at, result):
    return {
        "source_id": source_id,
        "installed_sha256": digest,
        "checked_at": checked_at,
        "result": result,
    }


def test_check_summary_reports_available_update_for_matching_install(tmp_path):
    now = 1_800_000_000.0
    digest = "a" * 64
    root = tmp_path / "update-checks"
    root.mkdir()
    (root / "wikipedia-en.json").write_text(json.dumps(_check_record(
        "wikipedia-en", digest, now - 10, {
            "state": "update_available",
            "evidence": "A newer publisher edition is listed",
            "candidate_edition": "2026-12",
            "candidate_url": "https://publisher.example/archive.zim?token=private",
            "candidate_sha256": "b" * 64,
            "candidate_bytes": 100,
        })))
    result = update_audit._check_summary("wikipedia-en", digest, root, now=now)
    assert result["status"] == "update_available"
    assert result["candidate_edition"] == "2026-12"
    assert result["update_available"] is True
    assert result["checked_at"] is not None


def test_check_summary_marks_old_evidence_stale(tmp_path):
    now = 1_800_000_000.0
    digest = "a" * 64
    root = tmp_path / "update-checks"
    root.mkdir()
    (root / "wikipedia-en.json").write_text(json.dumps(_check_record(
        "wikipedia-en", digest, now - update_audit.MAX_CHECK_AGE - 1, {
            "state": "up_to_date", "evidence": "No newer edition listed",
        })))
    result = update_audit._check_summary("wikipedia-en", digest, root, now=now)
    assert result["status"] == "stale"
    assert result["update_available"] is False


def test_failed_current_check_retains_last_success_time_and_edition(tmp_path):
    now = 1_800_000_000.0
    digest = "a" * 64
    root = tmp_path / "update-checks"
    root.mkdir()
    (root / "wikipedia-en.json").write_text(json.dumps(_check_record(
        "wikipedia-en", digest, now - 10, {
            "state": "unable_to_determine", "evidence": "Catalog parse failed",
        })))
    (root / "wikipedia-en.last-success.json").write_text(json.dumps(_check_record(
        "wikipedia-en", digest, now - 100, {
            "state": "update_available",
            "evidence": "Newer edition",
            "candidate_edition": "2026-12",
            "candidate_url": "https://publisher.example/archive.zim",
            "candidate_sha256": "b" * 64,
            "candidate_bytes": 100,
        })))
    result = update_audit._check_summary("wikipedia-en", digest, root, now=now)
    assert result["status"] == "unable_to_determine"
    assert result["candidate_edition"] == "2026-12"
    assert result["last_successful_check_at"] is not None
    assert result["evidence"] == "Catalog parse failed"


def test_endpoint_label_removes_credentials_query_and_fragment():
    assert update_audit._endpoint_label(
        "https://user:secret@publisher.example/path?token=private#fragment"
    ) == "https://publisher.example/path"


def test_inventory_classifies_manual_and_disabled_sources(tmp_path, monkeypatch):
    now = 1_800_000_000.0
    settings = tmp_path / "storage.json"
    settings.write_text("{}")
    catalog = tmp_path / "sources.json"
    catalog.write_text(json.dumps({
        "revision": 17,
        "sources": [
            _record("manual-data", fmt="csv", method="manual"),
            _record("disabled-zim", method="kiwix", policy="disabled"),
        ],
    }))
    monkeypatch.setenv("THEAXIOM_STORAGE_SETTINGS", str(settings))
    monkeypatch.delenv("THEAXIOM_SOURCE_CATALOG", raising=False)
    result = update_audit.inventory(now=now, catalog_path=catalog)
    rows = {row["source_id"]: row for row in result["configured_sources"]}
    assert result["catalog_revision"] == 17
    assert rows["manual-data"]["status"] == "unsupported"
    assert rows["manual-data"]["update_method"] == "manual"
    assert rows["disabled-zim"]["status"] == "disabled"
    assert result["network_requests"] == result["content_transfers"] == result["writes"] == 0



def test_kolibri_identity_uses_acknowledged_native_manifest_read_only(tmp_path, monkeypatch):
    root = tmp_path / "kolibri-state"
    jobs = root / "jobs"
    jobs.mkdir(parents=True)
    source_id = "kolibri"
    channel_id = "c9d7f950ab6b5a1199e3d6c10d7f0103"
    manifest = "a" * 64
    metadata = "b" * 64
    identity = {"channel_id": channel_id, "version": 5, "manifest_sha256": manifest}
    selection = {"channel_id": channel_id, "version": 5, "metadata_sha256": metadata}
    registry_path = root / "publications.json"
    registry_path.write_text(json.dumps({
        "schema": 2, "installed": {source_id: identity},
        "published": {source_id: identity},
    }))
    database = tmp_path / "db.sqlite3"
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE content_channelmetadata (id TEXT, version INTEGER)")
        connection.execute("CREATE TABLE content_contentnode (channel_id TEXT, available INTEGER)")
        connection.execute("INSERT INTO content_channelmetadata VALUES (?, ?)", (channel_id, 5))
    (jobs / "kolibri.json").write_text(json.dumps({
        "source_id": source_id, "state": "completed",
        "installed": {"selection": selection, "manifest_sha256": manifest},
    }))
    monkeypatch.setenv("THEAXIOM_KOLIBRI_PUBLICATIONS", str(root))
    monkeypatch.setenv("THEAXIOM_KOLIBRI_DATABASE", str(database))
    record = {"source_id": source_id, "configuration": {
        "format": "kolibri", "kolibri_channel_id": channel_id}}
    assert update_audit._installed_identity(record) == (manifest, "5", None)

    # The registry still accepts the legacy published-only representation.
    registry_path.write_text(json.dumps({source_id: identity}))
    assert update_audit._installed_identity(record) == (manifest, "5", None)

    job_path = jobs / "kolibri.json"
    legacy_job = json.loads(job_path.read_text())
    job_path.write_text(json.dumps(dict(legacy_job, verified=False)))
    assert update_audit._installed_identity(record) == (None, None, None)
    assert {path.name for path in root.iterdir()} == {"jobs", "publications.json"}

def test_kolibri_identity_fails_closed_during_pending_publication(tmp_path, monkeypatch):
    root = tmp_path / "kolibri-state"
    jobs = root / "jobs"
    jobs.mkdir(parents=True)
    channel_id = "c9d7f950ab6b5a1199e3d6c10d7f0103"
    manifest = "a" * 64
    (root / "publications.json").write_text(json.dumps({
        "schema": 2, "installed": {"kolibri": {"channel_id": channel_id, "version": 5,
        "manifest_sha256": manifest}}, "published": {}}))
    (jobs / "kolibri.json").write_text(json.dumps({
        "source_id": "kolibri", "state": "completed", "verified": True,
        "installed": {"selection": {"channel_id": channel_id, "version": 5,
        "metadata_sha256": "b" * 64}, "manifest_sha256": manifest}}))
    (root / "publication-pending").write_text("pending")
    monkeypatch.setenv("THEAXIOM_KOLIBRI_PUBLICATIONS", str(root))
    monkeypatch.setenv("THEAXIOM_KOLIBRI_DATABASE", str(tmp_path / "db.sqlite3"))
    record = {"source_id": "kolibri", "configuration": {
        "format": "kolibri", "kolibri_channel_id": channel_id}}
    assert update_audit._installed_identity(record) == (None, None, None)


def test_kolibri_identity_diagnostics_distinguish_registry_states(tmp_path, monkeypatch):
    class Registry:
        def __init__(self):
            self.root = tmp_path
            self.pending = tmp_path / "publication-pending"
            self.installed = {}
            self.published = {}
            self.acknowledged_records = {}

        def read_state(self):
            return self.installed, self.published

        def acknowledged(self):
            return self.acknowledged_records

    record = {"source_id": "kolibri", "configuration": {
        "format": "kolibri", "kolibri_channel_id": "c9d7f950ab6b5a1199e3d6c10d7f0103"}}
    monkeypatch.setattr(update_audit.kolibri_publication, "configured_registry", lambda: None)
    assert update_audit._kolibri_identity_evidence(record) == "native publication registry is not configured"

    registry = Registry()
    monkeypatch.setattr(update_audit.kolibri_publication, "configured_registry", lambda: registry)
    registry.pending.write_text("pending")
    assert update_audit._kolibri_identity_evidence(record) == "native publication is pending recovery"
    registry.pending.unlink()
    assert update_audit._kolibri_identity_evidence(record) == "no installed registry identity exists for this source"

    identity = {"channel_id": record["configuration"]["kolibri_channel_id"],
                "version": 5, "manifest_sha256": "a" * 64}
    registry.installed = {"kolibri": identity}
    assert update_audit._kolibri_identity_evidence(record) == "installed channel is not acknowledged as published"
    registry.published = {"kolibri": identity}
    assert update_audit._kolibri_identity_evidence(record) == "published registry identity does not match acknowledged native database state"
    registry.acknowledged_records = {"kolibri": identity}
    (tmp_path / "jobs").mkdir()
    assert update_audit._kolibri_identity_evidence(record) == "completed native job ledger is missing or invalid"


def test_compressed_report_blob_round_trips_full_inventory():
    result = {
        "generated_at": "2026-12-09T00:00:00+00:00",
        "configured_source_count": 1,
        "status_counts": {"unable_to_determine": 1},
        "configured_sources": [{"source_id": "sample", "status": "unable_to_determine"}],
        "shipped_source_count": 0,
        "shipped_sources": [],
        "network_requests": 0,
        "content_transfers": 0,
        "writes": 0,
    }
    output = update_audit.compressed_report(result)
    assert output["encoding"] == "zlib+base64"
    assert output["configured_source_count"] == 1
    decoded = json.loads(zlib.decompress(base64.b64decode(output["report_zlib_base64"])))
    assert decoded == result


def test_probe_source_uses_only_metadata_and_does_not_write(tmp_path, monkeypatch):
    catalog = tmp_path / "sources.json"
    record = _record("open-food-facts", fmt="csv", method="head")
    record["configuration"]["source_url"] = "https://publisher.org/data.csv.gz"
    catalog.write_text(json.dumps({"sources": [record]}))
    calls = []
    monkeypatch.setattr(update_audit.pdf_transport, "probe_document_metadata",
                        lambda url: (calls.append(url) or
                                     {"reachable": True, "status": 200, "etag": '"strong"'}))
    result = update_audit.probe_source("open-food-facts", catalog_path=catalog)
    assert calls == ["https://publisher.org/data.csv.gz"]
    assert result["reachable"] and result["strong_etag"]
    assert result["content_transfers"] == result["writes"] == 0
    assert list(tmp_path.iterdir()) == [catalog]


def test_probe_source_rejects_disabled_or_manual_sources(tmp_path, monkeypatch):
    import pytest
    catalog = tmp_path / "sources.json"
    called = []
    monkeypatch.setattr(update_audit.pdf_transport, "probe_document_metadata",
                        lambda url: called.append(url))
    for method, policy in (("head", "disabled"), ("manual", "notify")):
        catalog.write_text(json.dumps({"sources": [
            _record("open-food-facts", fmt="csv", method=method, policy=policy)]}))
        with pytest.raises(ValueError):
            update_audit.probe_source("open-food-facts", catalog_path=catalog)
    assert called == []


def test_live_kolibri_environment_uses_running_service_settings_and_restores(tmp_path, monkeypatch):
    import os
    proc = tmp_path / "123"
    proc.mkdir()
    (proc / "cmdline").write_bytes(b"/opt/theaxiom/app/.venv/bin/python\0-m\0theaxiom.admin_api\0")
    (proc / "environ").write_bytes(
        b"THEAXIOM_KOLIBRI_PUBLICATIONS=/private/publications\0"
        b"THEAXIOM_KOLIBRI_DATABASE=/private/db.sqlite3\0"
        b"THEAXIOM_KOLIBRI_EXECUTABLE=/usr/bin/kolibri\0"
        b"THEAXIOM_KOLIBRI_HOME=/private/home\0SECRET=redacted\0")
    monkeypatch.setenv("THEAXIOM_KOLIBRI_DATABASE", "/stale/database")
    with update_audit.live_service_kolibri_environment(proc_root=tmp_path, service_pid="123"):
        assert os.environ["THEAXIOM_KOLIBRI_DATABASE"] == "/private/db.sqlite3"
        assert os.environ["THEAXIOM_KOLIBRI_HOME"] == "/private/home"
        assert "SECRET" not in os.environ
    assert os.environ["THEAXIOM_KOLIBRI_DATABASE"] == "/stale/database"
    assert "THEAXIOM_KOLIBRI_HOME" not in os.environ


def test_live_kolibri_environment_rejects_wrong_service_command(tmp_path):
    import pytest
    proc = tmp_path / "123"
    proc.mkdir()
    (proc / "cmdline").write_bytes(b"/usr/bin/python3\0-m\0other.module\0")
    (proc / "environ").write_bytes(b"THEAXIOM_KOLIBRI_HOME=/private/home\0")
    with pytest.raises(ValueError, match="command mismatch"):
        with update_audit.live_service_kolibri_environment(proc_root=tmp_path, service_pid="123"):
            pass


def test_live_kolibri_environment_rejects_oversized_command(tmp_path):
    import pytest
    proc = tmp_path / "123"
    proc.mkdir()
    (proc / "cmdline").write_bytes(b"x" * 4097)
    with pytest.raises(ValueError, match="command unavailable"):
        with update_audit.live_service_kolibri_environment(proc_root=tmp_path, service_pid="123"):
            pass


def test_probe_source_sanitizes_transport_failure(tmp_path, monkeypatch):
    import pytest
    catalog = tmp_path / "sources.json"
    record = _record("guide", fmt="pdf", method="head")
    record["configuration"]["source_url"] = "https://publisher.org/guide.pdf"
    catalog.write_text(json.dumps({"sources": [record]}))
    def denied(url):
        raise ValueError("Unexpected transfer framing on metadata response")
    monkeypatch.setattr(update_audit.pdf_transport, "probe_document_metadata", denied)
    with pytest.raises(ValueError, match="Unexpected transfer framing"):
        update_audit.probe_source("guide", catalog_path=catalog)


def test_inventory_uses_discovery_specific_cache_identity(tmp_path, monkeypatch):
    from theaxiom import update_discovery_config
    now = 1_800_000_000.0
    digest = "a" * 64
    rows = [_record("small-export", fmt="json", method="content"),
            _record("alternate-metadata", fmt="csv", method="head")]
    for row in rows:
        row["configuration"]["source_url"] = "https://publisher.org/data"
    rows[1]["configuration"]["update_endpoint"] = "https://publisher.org/metadata"
    catalog = tmp_path / "sources.json"
    catalog.write_text(json.dumps({"sources": rows}))
    monkeypatch.setenv("THEAXIOM_STORAGE_SETTINGS", str(tmp_path / "storage.json"))
    monkeypatch.setattr(update_audit, "_installed_identity", lambda record: (digest, "snapshot", 1024))
    root = tmp_path / "update-checks"
    root.mkdir()
    for row in rows:
        sid = row["source_id"]
        cache_id = update_discovery_config.cache_identity(row["configuration"], digest)
        assert cache_id != digest
        (root / f"{sid}.json").write_text(json.dumps(_check_record(
            sid, cache_id, now - 10, {"state": "representation_changed", "evidence": "Publisher changed"})))
    result = update_audit.inventory(now=now, catalog_path=catalog)
    for row in result["configured_sources"]:
        assert row["installed"]
        assert row["status"] == "representation_changed"
        assert row["checked_at"] is not None
        assert not row["update_available"]
