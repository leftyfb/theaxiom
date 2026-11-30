"""Process-local publisher connection restrictions for the native importer.

Uses only stdlib plus Kolibri's requests dependency; runs in its own venv.
The parent has already reviewed the HTTPS publisher and exact metadata.
"""
import ipaddress
import socket
from urllib.parse import urlsplit


def publisher_host(base):
    parsed = urlsplit(base)
    hostname = parsed.hostname
    if (parsed.scheme != "https" or not hostname or parsed.netloc != hostname
            or parsed.username or parsed.password or parsed.query or parsed.fragment):
        raise ValueError("Native publisher must be a plain HTTPS origin")
    return hostname


def validate_target(url, host):
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or parsed.hostname != host or parsed.netloc != host
            or parsed.username or parsed.password):
        raise ValueError("Native publisher request left the reviewed HTTPS origin")


def public_addresses(host, resolve=socket.getaddrinfo):
    addresses = resolve(host, 443, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
    for family, _, _, _, sockaddr in addresses:
        ip = ipaddress.ip_address(sockaddr[0])
        if (family not in (socket.AF_INET, socket.AF_INET6) or not ip.is_global
                or ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local
                or getattr(ip, "ipv4_mapped", None) or getattr(ip, "sixtofour", None)
                or getattr(ip, "teredo", None)
                or ip in ipaddress.ip_network("64:ff9b::/96")
                or ip in ipaddress.ip_network("64:ff9b:1::/48")):
            raise ValueError("Native publisher resolved to an unsupported address")
    if not addresses:
        raise ValueError("Native publisher has no public addresses")
    return addresses


def install(base):
    """Restrict the child process's native network requests to a pinned origin."""
    import requests

    host = publisher_host(base)
    addresses = public_addresses(host)
    original_resolve = socket.getaddrinfo
    original_send = requests.Session.send

    def pinned_resolve(name, port, family=0, type=0, proto=0, flags=0):
        if name != host or port not in (443, "443"):
            raise socket.gaierror("Native publisher DNS target rejected")
        result = [row for row in addresses
                  if (not family or row[0] == family) and (not type or row[1] == type)
                  and (not proto or row[2] == proto)]
        if not result:
            raise socket.gaierror("Native publisher has no matching pinned address")
        return result

    def guarded_send(session, request, **kwargs):
        try:
            validate_target(request.url, host)
        except ValueError as exc:
            raise requests.exceptions.ConnectionError(str(exc)) from exc
        # Do not let an inherited proxy or per-request setting bypass the pin.
        kwargs["proxies"] = {}
        kwargs["verify"] = True
        return original_send(session, request, **kwargs)

    socket.getaddrinfo = pinned_resolve
    requests.Session.send = guarded_send
    # The guard is deliberately scoped to the short-lived importer subprocess.
    return original_resolve, original_send
