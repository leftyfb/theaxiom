"""Guarded public probes must never mistake a redirect or untrusted TLS for success."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

spec = importlib.util.spec_from_file_location(
    "nginx_public_smoke", Path(__file__).resolve().parents[1] / "scripts/nginx_public_smoke.py")
smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke)


def fake_response(status, location=None, body=b""):
    return SimpleNamespace(status=status, getheader=lambda _: location, read=lambda *_: body)


def install_connections(monkeypatch, http_response, https_response=None):
    http, https = Mock(), Mock()
    http.getresponse.return_value = http_response
    https.getresponse.return_value = https_response
    http_factory, https_factory = Mock(return_value=http), Mock(return_value=https)
    context = Mock()
    monkeypatch.setattr(smoke.http.client, "HTTPConnection", http_factory)
    monkeypatch.setattr(smoke.http.client, "HTTPSConnection", https_factory)
    monkeypatch.setattr(smoke.ssl, "create_default_context", context)
    return http, https, http_factory, https_factory, context


def test_direct_http_does_not_follow_redirect(monkeypatch):
    _, _, _, https, _ = install_connections(monkeypatch, fake_response(307, "https://library.local/"))
    assert smoke.probe("http://library.local/", mode="http") == 307
    https.assert_not_called()


def test_exact_redirect_and_verified_https_post(monkeypatch):
    path = "/api/pdf-upload?x=%2F&y=1"
    http, https, _, factory, context = install_connections(
        monkeypatch, fake_response(307, "https://library.local" + path), fake_response(401))
    data = b"x" * 32768
    assert smoke.probe("http://library.local" + path, mode="redirect", ca="trusted.pem",
                       method="POST", data=data, content_type="application/pdf") == 401
    context.assert_called_once_with(cafile="trusted.pem")
    factory.assert_called_once_with("library.local", 443, timeout=10, context=context.return_value)
    headers = {"Host": "library.local", "Content-Type": "application/pdf"}
    http.request.assert_called_once_with("POST", path, body=None, headers=headers)
    https.request.assert_called_once_with("POST", path, body=data, headers=headers)


@pytest.mark.parametrize("status,location", [
    (200, None), (301, "https://library.local/admin"),
    (307, "https://evil.example/admin"), (307, "https://library.local/"),
    (307, "http://library.local/admin"), (307, None),
])
def test_wrong_redirect_never_reaches_https(monkeypatch, status, location):
    _, _, _, https, _ = install_connections(monkeypatch, fake_response(status, location))
    with pytest.raises(ValueError, match="exact Location"):
        smoke.probe("http://library.local/admin", mode="redirect", ca="trusted.pem")
    https.assert_not_called()


def test_no_tls_trust_bypass(monkeypatch):
    _, https, _, _, _ = install_connections(
        monkeypatch, fake_response(307, "https://library.local/"))
    https.request.side_effect = smoke.ssl.SSLCertVerificationError("wrong certificate")
    with pytest.raises(smoke.ssl.SSLCertVerificationError):
        smoke.probe("http://library.local/", mode="redirect", ca="trusted.pem")


def test_ca_bootstrap(monkeypatch, tmp_path):
    ca = tmp_path / "ca.crt"
    ca.write_bytes(b"fixture DER")
    http, _, _, _, _ = install_connections(monkeypatch, fake_response(200, body=b"fixture DER"))
    assert smoke.check_ca_download("http://library.local/theaxiom-local-ca.crt", ca) == 200
    http.getresponse.return_value = fake_response(200, body=b"wrong DER")
    with pytest.raises(ValueError, match="differs"):
        smoke.check_ca_download("http://library.local/theaxiom-local-ca.crt", ca)
    http.getresponse.return_value = fake_response(307, "https://library.local/theaxiom-local-ca.crt")
    with pytest.raises(ValueError, match="HTTP 200"):
        smoke.check_ca_download("http://library.local/theaxiom-local-ca.crt", ca)
