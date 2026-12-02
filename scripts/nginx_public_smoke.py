#!/usr/bin/env python3
"""Single guarded public probe. Never follow redirects or bypass TLS trust.

The caller selects the mode from the expected rendered revision, not from
observed responses, and still checks the returned status against its existing
expectation. Internal loopback service checks are outside this helper.
"""
import argparse
import http.client
import ssl
import sys
from pathlib import Path
from urllib.parse import urlsplit


def probe(url, *, mode, ca=None, method="GET", data=None, content_type="application/octet-stream", timeout=10):
    parsed = urlsplit(url)
    if (parsed.scheme != "http" or not parsed.hostname or parsed.username is not None
            or parsed.password is not None or parsed.fragment
            or parsed.port not in (None, 80)):
        raise ValueError("expected public HTTP URL on port 80 without credentials or fragment")
    host = parsed.hostname
    authority = f"[{host}]" if ":" in host else host
    path = parsed.path or "/"
    if "?" in url:
        path += "?" + parsed.query
    headers = {"Host": authority}
    if data is not None:
        headers["Content-Type"] = content_type

    def request(secure, payload):
        if secure:
            connection = http.client.HTTPSConnection(
                host, 443, timeout=timeout, context=ssl.create_default_context(cafile=ca))
        else:
            connection = http.client.HTTPConnection(host, 80, timeout=timeout)
        try:
            connection.request(method, path, body=payload, headers=headers)
            response = connection.getresponse()
            return response.status, response.getheader("Location")
        finally:
            connection.close()

    if mode == "http":
        return request(False, data)[0]
    if mode != "redirect" or not ca:
        raise ValueError("redirect mode requires an explicit trusted CA")
    # The cleartext POST checks method-preserving redirection without leaking
    # any real payload. HTTPS receives the original method and body.
    status, location = request(False, None)
    expected = "https://" + authority + path
    if status != 307 or location != expected:
        raise ValueError(f"expected HTTP 307 with exact Location {expected!r}, got {status} {location!r}")
    return request(True, data)[0]


def check_ca_download(url, ca, timeout=10):
    """Verify the HTTP onboarding download is exactly the pretrusted public CA."""
    parsed = urlsplit(url)
    if (parsed.scheme != "http" or not parsed.hostname or parsed.username is not None
            or parsed.password is not None or parsed.fragment or parsed.query
            or parsed.port not in (None, 80) or parsed.path != "/theaxiom-local-ca.crt"):
        raise ValueError("expected exact public CA bootstrap HTTP URL")
    host = parsed.hostname
    authority = f"[{host}]" if ":" in host else host
    connection = http.client.HTTPConnection(host, 80, timeout=timeout)
    try:
        connection.request("GET", parsed.path, headers={"Host": authority})
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError(f"expected CA download HTTP 200, got {response.status}")
        downloaded = response.read(1024 * 1024 + 1)
    finally:
        connection.close()

    def der(cert):
        if cert.lstrip().startswith(b"-----BEGIN CERTIFICATE-----"):
            return ssl.PEM_cert_to_DER_cert(cert.decode("ascii").strip())
        return cert

    trusted = Path(ca).read_bytes()
    if len(downloaded) > 1024 * 1024 or not downloaded or der(downloaded) != der(trusted):
        raise ValueError("HTTP bootstrap certificate differs from trusted local CA")
    return 200


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("http", "redirect", "ca-download"), required=True)
    parser.add_argument("--ca")
    parser.add_argument("--method", choices=("GET", "HEAD", "POST"), default="GET")
    parser.add_argument("--data-file", type=Path)
    parser.add_argument("--content-type", default="application/octet-stream")
    parser.add_argument("url")
    args = parser.parse_args()
    try:
        data = args.data_file.read_bytes() if args.data_file else None
        if args.mode == "ca-download":
            if not args.ca or args.method != "GET" or data is not None:
                raise ValueError("CA download mode requires --ca and an ordinary GET")
            print(check_ca_download(args.url, args.ca))
        else:
            print(probe(args.url, mode=args.mode, ca=args.ca, method=args.method,
                        data=data, content_type=args.content_type))
    except (ValueError, OSError, http.client.HTTPException) as exc:
        print(f"public smoke probe failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
