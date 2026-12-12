"""No content transfer or update authorization from structured HEAD metadata."""
import pytest

from theaxiom import (freshness_probe, structured_update_discovery,
                      update_discovery_config)


def record(kind="csv"):
    return {"source_id": "test-structured", "configuration": {
        "format": kind, "source_url": "https://example.org/archive.csv",
        "update_policy": "notify", "update_method": "head",
    }}


def test_structured_head_policy_requires_exact_endpoint():
    for kind in ("csv", "json"):
        settings = update_discovery_config.settings(record(kind)["configuration"])
        assert settings["method"] == "head"
        assert settings["periodic"]
    with pytest.raises(ValueError):
        update_discovery_config.settings({**record()["configuration"], "update_method": "kiwix"})
    automatic = {**record()["configuration"], "update_policy": "automatic"}
    assert update_discovery_config.settings(automatic)["periodic"]
    with pytest.raises(ValueError):
        update_discovery_config.settings(automatic | {"update_endpoint": "https://example.org/other"})


def test_missing_installation_makes_no_network_request(monkeypatch):
    monkeypatch.setattr(structured_update_discovery.zim_jobs, "read", lambda sid: None)
    def forbidden(*args, **kwargs):
        pytest.fail("No metadata request without installed archive")
    assert structured_update_discovery.check_installed_structured(
        record(), probe=forbidden, persist=False, installed_only=True) is None


def test_same_etag_and_changed_etag_are_not_update_authorization(monkeypatch):
    job = {"source_id": "test-structured", "state": "completed", "verified": True,
           "configuration": record()["configuration"],
           "artifact": {"sha256": "a" * 64}, "etag": '"original"'}
    monkeypatch.setattr(structured_update_discovery.zim_jobs, "read", lambda sid: job)
    monkeypatch.setattr(structured_update_discovery.zim_jobs, "matches", lambda j, c: True)
    monkeypatch.setattr(structured_update_discovery.zim_jobs, "installed", lambda j, c: j["artifact"])
    seen = []
    def probe(url, *, if_none_match):
        seen.append((url, if_none_match))
        return {"source_url": url, "status": 304, "reachable": True}
    result = structured_update_discovery.check_installed_structured(record(), probe=probe, persist=False)
    assert result["state"] == "representation_unchanged"
    assert seen == [("https://example.org/archive.csv", '"original"')]
    changed = structured_update_discovery.check_installed_structured(record(), persist=False,
        probe=lambda url, **kwargs: {"source_url": url, "status": 200,
                                   "reachable": True, "etag": '"changed"'})
    assert changed["state"] == "representation_changed"
    assert "candidate_token" not in changed
    assert "candidate_sha256" not in changed
    assert "candidate_url" not in changed


def test_missing_strong_etag_blocks_probe(monkeypatch):
    job = {"source_id": "test-structured", "state": "completed", "verified": True,
           "configuration": record()["configuration"],
           "artifact": {"sha256": "b" * 64}, "etag": 'W/"weak"'}
    monkeypatch.setattr(structured_update_discovery.zim_jobs, "read", lambda sid: job)
    monkeypatch.setattr(structured_update_discovery.zim_jobs, "matches", lambda j, c: True)
    monkeypatch.setattr(structured_update_discovery.zim_jobs, "installed", lambda j, c: j["artifact"])
    def forbidden(*args, **kwargs):
        pytest.fail("No HEAD without capture-time strong ETag")
    result = structured_update_discovery.check_installed_structured(record(), persist=False, probe=forbidden)
    assert result["state"] == "unable_to_determine"


def test_changed_validator_is_not_version_proof():
    result = freshness_probe.classify_document_origin(
        {"verified": True, "source_url": "https://example.org/data.csv",
         "sha256": "a" * 64, "etag": '"old"'},
        {"reachable": True, "source_url": "https://example.org/data.csv",
         "status": 200, "etag": '"new"'})
    assert result["state"] == "representation_changed"
    assert "candidate_sha256" not in result


def test_content_comparison_is_opt_in_and_bounded(monkeypatch):
    row = record("json")
    row["configuration"]["update_method"] = "content"
    job = {"state": "completed", "verified": True, "configuration": row["configuration"],
           "artifact": {"sha256": "a" * 64, "bytes": 1024}}
    module = structured_update_discovery
    monkeypatch.setattr(module.zim_jobs, "read", lambda sid: job)
    monkeypatch.setattr(module.zim_jobs, "matches", lambda j, c: True)
    monkeypatch.setattr(module.zim_jobs, "installed", lambda j, c: j["artifact"])
    seen = []
    def compare(url):
        seen.append(url)
        return "b" * 64, 1024
    result = module.check_installed_structured(row, content_digest=compare, persist=False)
    assert result["state"] == "representation_changed"
    assert "candidate_token" not in result
    assert result["candidate_sha256"] == "b" * 64
    assert result["candidate_bytes"] == 1024
    assert result["candidate_snapshot"] == "content"
    assert module.check_installed_structured(row, content_digest=lambda url: ("a" * 64, 1024),
                                             persist=False)["state"] == "representation_unchanged"
    job["artifact"]["bytes"] = module.MAX_CONTENT_BYTES + 1
    assert module.check_installed_structured(row, content_digest=compare, persist=False)["state"] == "unable_to_determine"
    job["artifact"]["bytes"] = 1024
    row["configuration"]["update_policy"] = "disabled"
    assert module.check_installed_structured(row, content_digest=compare, persist=False)["state"] == "unable_to_determine"
    assert len(seen) == 1


def test_content_configuration_requires_exact_url_and_supported_format():
    config = {**record()["configuration"], "update_method": "content"}
    assert update_discovery_config.settings(config)["method"] == "content"
    assert update_discovery_config.cache_identity(config, "a" * 64) != "a" * 64
    for changes in ({"update_endpoint": "https://example.org/other"}, {"format": "pdf"}, {"update_policy": "invalid"}):
        with pytest.raises(ValueError):
            update_discovery_config.settings({**config, **changes})


def test_changed_head_with_exact_size_offers_reviewable_snapshot(monkeypatch):
    row = record("csv")
    job = {"state": "completed", "verified": True, "configuration": row["configuration"],
           "artifact": {"sha256": "a" * 64, "bytes": 1024}, "etag": '"old"'}
    module = structured_update_discovery
    monkeypatch.setattr(module.zim_jobs, "read", lambda sid: job)
    monkeypatch.setattr(module.zim_jobs, "matches", lambda j, c: True)
    monkeypatch.setattr(module.zim_jobs, "installed", lambda j, c: j["artifact"])
    evidence = module.check_installed_structured(row, persist=False, probe=lambda url, **kw: {
        "source_url": url, "status": 200, "reachable": True, "etag": '"new"', "content_length": "2048"})
    assert evidence["state"] == "representation_changed"
    assert evidence["candidate_snapshot"] == "head"
    assert evidence["candidate_bytes"] == 2048
    assert evidence["candidate_etag"] == '"new"'
    assert len(evidence["candidate_token"]) == 64
    from theaxiom import update_check_store, admin_api, zim_source
    update_check_store._validated(row["source_id"], "a" * 64, 1800000000, evidence)
    monkeypatch.setattr(update_check_store, "load", lambda *args: evidence)
    fields, base, size = admin_api._reviewed_structured_snapshot(row, evidence["candidate_token"])
    assert fields["map_etag"] == '"new"'
    assert size == 2048 and base == job["artifact"]
    assert zim_source.candidate(row["configuration"] | fields)[1] == 2048
    with pytest.raises(ValueError):
        admin_api._reviewed_structured_snapshot(row, "c" * 64)


def test_activated_pinned_snapshot_can_check_again_without_transfer(monkeypatch):
    row = record()
    row["configuration"].update(map_etag='"published"', expected_size_bytes="2048")
    job = {"state": "completed", "verified": True, "configuration": row["configuration"],
           "artifact": {"sha256": "a" * 64, "bytes": 2048}}
    module = structured_update_discovery
    monkeypatch.setattr(module.zim_jobs, "read", lambda sid: job)
    monkeypatch.setattr(module.zim_jobs, "matches", lambda j, c: True)
    monkeypatch.setattr(module.zim_jobs, "installed", lambda j, c: j["artifact"])
    seen = []
    def probe(url, *, if_none_match):
        seen.append(if_none_match)
        return {"source_url": url, "status": 200, "reachable": True,
                "etag": '"published"', "content_length": "2048"}
    result = module.check_installed_structured(row, probe=probe, persist=False)
    assert result["state"] == "representation_unchanged"
    assert seen == ['"published"']
    job["etag"] = '"conflicting"'
    assert module.check_installed_structured(row, probe=probe, persist=False)["state"] == "unable_to_determine"
    assert len(seen) == 1
    job.pop("etag")
    job["configuration"] = {**job["configuration"], "map_etag": 'W/"weak"'}
    assert module.installed_etag(job) is None



def test_verified_equivalent_representation_is_not_offered_again(monkeypatch):
    row = record()
    module = structured_update_discovery
    job = {"state": "completed", "verified": True, "configuration": row["configuration"],
           "artifact": {"sha256": "a" * 64, "bytes": 1024}, "etag": '"old"'}
    known = {"state": "equivalent", "equivalence_finalized": True, "configuration": {"map_etag": '"new"'}}
    evidence = {"candidate_sha256": "b" * 64, "staging_identity": {"bytes": 2048}}
    monkeypatch.setattr(module.zim_jobs, "read", lambda sid: job)
    monkeypatch.setattr(module.zim_jobs, "matches", lambda j, c: True)
    monkeypatch.setattr(module.zim_jobs, "installed", lambda j, c: j["artifact"])
    monkeypatch.setattr(module.zim_jobs, "read_candidate", lambda sid: known)
    monkeypatch.setattr(module.zim_jobs, "equivalent_evidence", lambda *args: evidence)
    def probe(url, **kwargs):
        assert kwargs["if_none_match"] == '"old"'
        return {"source_url": url, "status": 200, "reachable": True,
                "etag": '"new"', "content_length": "2048"}
    result = module.check_installed_structured(row, probe=probe, persist=False)
    assert result["state"] == "representation_unchanged"
    assert "candidate_token" not in result
    assert module.installed_etag(job) == '"old"'
    monkeypatch.setattr(module.zim_jobs, "equivalent_evidence", lambda *args: None)
    assert module.check_installed_structured(row, probe=probe, persist=False)["state"] == "representation_changed"
