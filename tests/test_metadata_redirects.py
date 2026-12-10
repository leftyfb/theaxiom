"""Constrained redirects for metadata-only publisher HEAD checks."""
from email.message import Message

import pytest

from theaxiom import pdf_transport, structured_update_discovery

SOURCE = "https://static.openfoodfacts.org/data/en.openfoodfacts.org.products.csv.gz"
MIRROR = "https://openfoodfacts-ds.s3.eu-west-3.amazonaws.com/en.openfoodfacts.org.products.csv.gz"


class Response:
    def __init__(self, status, headers=()):
        self.status = status
        self.headers = Message()
        for name, value in headers:
            self.headers[name] = value

    def getheader(self, name):
        return self.headers.get(name)

    def close(self):
        pass


def setup_chain(monkeypatch, responses):
    hosts = []
    requests = []

    class Connection:
        def __init__(self, host, address, deadline):
            self.host = host
            hosts.append(host)

        def request(self, method, path, headers):
            requests.append((self.host, method, path, dict(headers)))

        def getresponse(self):
            return responses.pop(0)

        def close(self):
            pass

    monkeypatch.setattr(pdf_transport, "_public_addresses",
                        lambda host: [(2, 1, 6, "", (host, 443))])
    monkeypatch.setattr(pdf_transport, "_PinnedHTTPS", Connection)
    return hosts, requests


def test_open_food_facts_redirect_is_metadata_only_and_keeps_source_identity(monkeypatch):
    hosts, requests = setup_chain(monkeypatch, [
        Response(302, [("Location", MIRROR)]),
        Response(200, [("ETag", '"dataset-v1"'), ("Content-Length", "123456")]),
    ])
    result = pdf_transport.probe_document_metadata(SOURCE, if_none_match='"dataset-v0"')

    assert hosts == ["static.openfoodfacts.org", "openfoodfacts-ds.s3.eu-west-3.amazonaws.com"]
    assert requests[0][1] == requests[1][1] == "HEAD"
    assert requests[0][3]["If-None-Match"] == '"dataset-v0"'
    assert "If-None-Match" not in requests[1][3]
    assert requests[1][2] == "/en.openfoodfacts.org.products.csv.gz"
    assert result["source_url"] == SOURCE
    assert result["reachable"] is True
    assert result["status"] == 200
    assert result["etag"] == '"dataset-v1"'
    assert result["validator_kind"] == "strong"


def test_redirect_policy_failure_is_visible_in_installed_source_evidence(monkeypatch):
    config = {"format": "csv", "source_url": SOURCE, "update_method": "head",
              "update_policy": "notify"}
    artifact = {"sha256": "a" * 64}
    job = {"source_id": "open-food-facts", "state": "completed", "verified": True,
           "configuration": config, "artifact": artifact, "etag": '"dataset-v0"'}
    monkeypatch.setattr(structured_update_discovery.zim_jobs, "read", lambda sid: job)
    monkeypatch.setattr(structured_update_discovery.zim_jobs, "matches", lambda j, c: True)
    monkeypatch.setattr(structured_update_discovery.zim_jobs, "installed", lambda j, c: artifact)
    monkeypatch.setattr(structured_update_discovery.update_check_store,
                        "pending_recheck_token", lambda sid: None)

    def denied(*args, **kwargs):
        raise pdf_transport.MetadataRedirectError("Publisher metadata redirect host is not authorized")

    result = structured_update_discovery.check_installed_structured(
        {"source_id": "open-food-facts", "configuration": config},
        probe=denied, persist=False)
    assert result["state"] == "unable_to_determine"
    assert result["evidence"] == "Publisher metadata redirect host is not authorized"


def test_cross_host_redirect_requires_explicit_publisher_policy(monkeypatch):
    hosts, _ = setup_chain(monkeypatch, [
        Response(302, [("Location", "https://unapproved.example/data.csv")]),
        Response(200, [("ETag", '"should-not-run"')]),
    ])
    with pytest.raises(ValueError, match="redirect host is not authorized"):
        pdf_transport.probe_document_metadata(
            "https://publisher.org/data.csv",
            allowed_redirect_hosts={"trusted.publisher.net"})
    assert hosts == ["publisher.org"]


@pytest.mark.parametrize("location, message", [
    ("http://openfoodfacts-ds.s3.eu-west-3.amazonaws.com/data.csv",
     "failed HTTPS URL validation"),
    ("https://evil.example/data.csv", "redirect host is not authorized"),
    ("https://user:pass@openfoodfacts-ds.s3.eu-west-3.amazonaws.com/data.csv",
     "failed HTTPS URL validation"),
])
def test_redirect_rejects_downgrade_unapproved_hosts_and_credentials(monkeypatch, location, message):
    setup_chain(monkeypatch, [Response(302, [("Location", location)])])
    with pytest.raises(ValueError, match=message):
        pdf_transport.probe_document_metadata(SOURCE)


def test_redirect_loop_and_redirect_limit_fail_clearly(monkeypatch):
    loop = "https://static.openfoodfacts.org/data/loop"
    setup_chain(monkeypatch, [
        Response(302, [("Location", loop)]),
        Response(302, [("Location", SOURCE)]),
    ])
    with pytest.raises(ValueError, match="redirect loop"):
        pdf_transport.probe_document_metadata(SOURCE)

    redirects = [Response(302, [("Location", f"https://static.openfoodfacts.org/data/{i}")])
                 for i in range(5)]
    setup_chain(monkeypatch, redirects)
    with pytest.raises(ValueError, match="redirect limit"):
        pdf_transport.probe_document_metadata(SOURCE)
