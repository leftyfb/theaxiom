"""No content transfer or update authorization from structured HEAD metadata."""
import pytest

from theaxiom import (freshness_probe, structured_update_discovery,
                      update_discovery_config)


def record(kind="csv"):
    return {"source_id": "test-structured", "configuration": {
        "format": kind, "source_url": "https://example.org/archive.csv",
        "update_policy": "notify", "update_method": "head",
    }}


def test_structured_head_config_is_explicitly_metadata_only():
    for kind in ("csv", "json"):
        settings = update_discovery_config.settings(record(kind)["configuration"])
        assert settings["method"] == "head"
        assert settings["periodic"]
    with pytest.raises(ValueError):
        update_discovery_config.settings({**record()["configuration"], "update_method": "kiwix"})
    # No unattended acquisition is authorized by a HEAD result.
    with pytest.raises(ValueError):
        update_discovery_config.settings({**record()["configuration"], "update_policy": "automatic"})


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
