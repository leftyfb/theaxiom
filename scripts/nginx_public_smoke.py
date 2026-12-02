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


def probe(url, *, mode, ca=None, method="GET", data=None, timeout=10):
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
        headers["Content-Type"] = "application/octet-stream"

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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("http", "redirect"), required=True)
    parser.add_argument("--ca")
    parser.add_argument("--method", choices=("GET", "HEAD", "POST"), default="GET")
    parser.add_argument("--data-file", type=Path)
    parser.add_argument("url")
    args = parser.parse_args()
    try:
        data = args.data_file.read_bytes() if args.data_file else None
        print(probe(args.url, mode=args.mode, ca=args.ca, method=args.method, data=data))
    except (ValueError, OSError, http.client.HTTPException) as exc:
        print(f"public smoke probe failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
