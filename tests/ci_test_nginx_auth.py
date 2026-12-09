"""End-to-end Nginx auth_request smoke test on isolated CI loopback ports.

Uses the real deployment Nginx site with only environment-specific paths
and ports replaced. No host Nginx is started, reloaded or modified.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import http.client
from pathlib import Path
import shutil
import socket
import ssl
import subprocess
import tempfile
import threading
import time

SITE = Path(__file__).resolve().parents[1] / "deploy/nginx/theaxiom.conf"
NAME = "ready." + "a" * 64


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Gate(BaseHTTPRequestHandler):
    def do_GET(self):
        uri = self.headers.get("X-Axiom-Original-URI", "")
        permitted = uri.startswith("/zim/content/" + NAME + "/") or uri == "/zim/viewer"
        self.send_response(204 if permitted else 403)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *_):
        pass


class Archive(BaseHTTPRequestHandler):
    requests = []

    def do_GET(self):
        self.requests.append(self.path)
        if (self.headers.get("X-Forwarded-Proto") == "https"
                and self.path in ("/admin", "/admin/add-content", "/admin/maps", "/api/sources")
                and self.headers.get("Authorization") != "Basic fixture"):
            self.send_response(401)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        body = ((SITE.parent.parent.parent / "templates" / self.path.lstrip("/")).read_bytes()
                if self.path in ("/favicon.png","/favicon.ico") else b"archive reached")
        self.send_response(200)
        if self.path == "/zim/viewer":
            body = b"<html><body>archive reached</body></html>"
            self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def start_server(port, handler):
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def request(port, path, *, host=None, method="GET", tls=None, details=False, headers=None):
    connection = (http.client.HTTPSConnection("127.0.0.1", port, timeout=3, context=tls)
                  if tls else http.client.HTTPConnection("127.0.0.1", port, timeout=3))
    try:
        request_headers = dict(headers or {})
        if host:
            request_headers["Host"] = host
        connection.request(method, path, headers=request_headers)
        response = connection.getresponse()
        body = response.read()
        if details:
            return response.status, response.getheader("Location"), body
        return response.status, body
    finally:
        connection.close()



def check_tls(nginx, base, site, front_port, conf):
    """Real TLS listener, temporary CA, no changes to the system service."""
    tls_port = free_port()
    cert, key = base / "ca.pem", base / "key.pem"
    subprocess.run([
        "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
        "-days", "1", "-subj", "/CN=127.0.0.1",
        "-addext", "subjectAltName=IP:127.0.0.1",
        "-keyout", str(key), "-out", str(cert),
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
    context = ssl.create_default_context(cafile=str(cert))
    # Mimic the exact local TLS include without modifying any real host files.
    snippet = base / "local-tls.conf"
    snippet.write_text(
        f"listen 127.0.0.1:{tls_port} ssl;\n"
        f"ssl_certificate {cert};\nssl_certificate_key {key};\n"
        f"location = /theaxiom-local-ca.crt {{ alias {cert}; }}\n")
    marker = "    set $axiom_tls_redirect 0;"
    assert site.count(marker) == 1
    tls_site = site.replace(marker, "    set $axiom_tls_redirect 1;\n"
                            f"    include {snippet};")
    conf.write_text(f"pid {base / 'nginx.pid'};\nevents {{ worker_connections 64; }}\n"
                    f"http {{ access_log off; error_log {base / 'logs' / 'error.log'} warn;\n"
                    + tls_site + "\n}\n")
    subprocess.run([nginx, "-t", "-p", str(base) + "/", "-c", str(conf)],
                   check=True, timeout=15)
    process = subprocess.Popen(
        [nginx, "-p", str(base) + "/", "-c", str(conf), "-g", "daemon off;"],
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        for _ in range(50):
            if process.poll() is not None:
                raise RuntimeError("TLS nginx exited: " + process.stderr.read().decode())
            try:
                request(tls_port, "/health", tls=context)
                break
            except OSError:
                time.sleep(0.1)
        else:
            raise RuntimeError("isolated TLS nginx failed to listen")
        paths = ["/", "/admin", "/admin/add-content", "/admin/maps", "/admin/login?next=%2Fadmin%2Fsources",
                 "/api/sources?x=1&x=%2F", "/favicon.svg", "/health",
                 "/zim/viewer", "/zim/content/" + NAME + "/index.html",
                 "/read/zim/example", "/kolibri/", "/_publication_zim"]
        calls = len(Archive.requests)
        for host, expected in [("library.local:80", "library.local"),
                               ("library.tailnet.ts.net", "library.tailnet.ts.net"),
                               ("100.64.0.5", "100.64.0.5"),
                               ("[fd7a:115c:a1e0::1]:80", "[fd7a:115c:a1e0::1]")]:
            for path in paths:
                status, location, _ = request(front_port, path, host=host, details=True)
                assert (status, location) == (307, "https://" + expected + path), (host, path, status, location)
        status, location, _ = request(front_port, "/api/pdf-upload?x=1",
                                      host="library.local", method="POST", details=True)
        assert (status, location) == (307, "https://library.local/api/pdf-upload?x=1")
        assert len(Archive.requests) == calls, "cleartext requests reached backend"
        for host in ("bad@evil.test", "_", "bad%40evil.test"):
            status, location, _ = request(front_port, "/admin", host=host, details=True)
            assert status == 400 and location is None, (host, status, location)
        assert request(front_port, "/theaxiom-local-ca.crt?download=1") == (200, cert.read_bytes())
        assert request(tls_port, "/", tls=context) == (200, b"archive reached")
        for path in ("/admin", "/admin/add-content", "/admin/maps", "/api/sources"):
            assert request(tls_port, path, tls=context)[0] == 401
            assert request(tls_port, path, tls=context, headers={"Authorization": "Basic fixture"}) == (200, b"archive reached")
        status, location, _ = request(front_port, "/admin", host="library.local", details=True,
                                      headers={"X-Forwarded-Host": "other.example", "X-Forwarded-Proto": "https"})
        assert (status, location) == (307, "https://library.local/admin")
        assert request(tls_port, "/zim/content/" + NAME + "/index.html", tls=context) == (200, b"archive reached")
        assert request(tls_port, "/zim/content/other." + "b" * 64 + "/index.html", tls=context)[0] == 403
        print("PASS real Nginx HTTP-only and TLS redirect, CA bootstrap, trusted HTTPS and publication gate")
    finally:
        process.terminate()
        try:
            process.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate(timeout=5)


def main():
    nginx = shutil.which("nginx") or "/usr/sbin/nginx"
    front_port, gate_port, content_port = free_port(), free_port(), free_port()
    gate = start_server(gate_port, Gate)
    archive = start_server(content_port, Archive)
    try:
        site = SITE.read_text().replace(
            "listen 80;", f"listen 127.0.0.1:{front_port};")
        site = site.replace("listen [::]:80;", "")
        # Keep real static icon routing, using checkout content rather than
        # any deployed host path. This runner must never contact the production host.
        site = site.replace("/opt/theaxiom/app/deploy/www",
                            str(SITE.parent.parent / "www"))
        site = site.replace("/opt/theaxiom/app/templates/kiwix-navigation.js",
                            str(SITE.parents[2] / "templates/kiwix-navigation.js"))
        backend = (SITE.parents[2] / "templates/theaxiom-backend.conf").read_text()
        backend = backend.replace("127.0.0.1:8080", f"127.0.0.1:{content_port}")
        site = site.replace("include /opt/theaxiom/app/templates/theaxiom-backend.conf;", backend)
        site = site.replace("proxy_pass http://127.0.0.1:8080/internal/publication/zim;",
                            f"proxy_pass http://127.0.0.1:{gate_port}/internal/publication/zim;")
        site = site.replace("proxy_pass http://127.0.0.1:8081;",
                            f"proxy_pass http://127.0.0.1:{content_port};")
        with tempfile.TemporaryDirectory(prefix="axiom-nginx-auth-") as tmp:
            base = Path(tmp)
            (base / "logs").mkdir()
            site = site.replace("/var/log/nginx/theaxiom-sources-timing.log",
                                str(base / "logs" / "theaxiom-sources-timing.log"))
            conf = base / "nginx.conf"
            conf.write_text(f"pid {base / 'nginx.pid'};\nevents {{ worker_connections 64; }}\n"
                            f"http {{ access_log off; error_log {base / 'logs' / 'error.log'} warn;\n"
                            + site + "\n}\n")
            process = subprocess.Popen(
                [nginx, "-p", str(base) + "/", "-c", str(conf), "-g", "daemon off;"],
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            )
            try:
                for _ in range(50):
                    if process.poll() is not None:
                        raise RuntimeError("isolated nginx exited: " + process.stderr.read().decode())
                    try:
                        request(front_port, "/health")
                        break
                    except (ConnectionRefusedError, OSError):
                        time.sleep(0.1)
                else:
                    raise RuntimeError("isolated nginx failed to listen")
                routes = ("/admin", "/admin/sources", "/admin/add-content", "/admin/maps", "/api/sources", "/api/map-overlay-status")
                for route in routes:
                    for suffix in ("", "/"):
                        path = route + suffix + "?source=private-query-marker"
                        assert request(front_port, path, headers={
                            "Authorization": "Basic private-auth-marker",
                            "Cookie": "private-cookie-marker",
                        }) == (200, b"archive reached")
                assert request(front_port, "/api/unrelated-private-path") == (200, b"archive reached")
                for page in ("organization", "appearance", "groupings"):
                    for suffix in ("", "/"):
                        path = "/admin/" + page + suffix
                        assert request(front_port, path) == (200, b"archive reached"), path
                        assert Archive.requests[-1] == path
                for icon, magic in [
                    ("favicon.svg", b"<svg"),
                    ("favicon.png", bytes.fromhex("89504e470d0a1a0a")),
                    ("favicon.ico", bytes.fromhex("00000100")),
                ]:
                    status, body = request(front_port, "/" + icon)
                    assert status == 200 and body.startswith(magic), (
                        f"unauthenticated Nginx icon {icon} failed: {status}")
                assert request(front_port, "/no-such-icon.ico")[0] == 404
                assert request(front_port, "/zim/content/" + NAME + "/index.html") == (200, b"archive reached")
                calls = len(Archive.requests)
                denied = request(front_port, "/zim/content/other." + "b" * 64 + "/index.html")
                assert denied[0] == 403, denied
                assert len(Archive.requests) == calls, "unpublished archive reached upstream"
                status, viewer = request(front_port, "/zim/viewer")
                assert status == 200 and b'<script src="/zim/axiom-navigation.js"></script>' in viewer
                status, script = request(front_port, "/zim/axiom-navigation.js")
                assert status == 200 and b"followArticle" in script
                timing = (base / "logs" / "theaxiom-sources-timing.log").read_text().splitlines()
                assert len(timing) == 12, timing
                for route, lines in zip(("/admin/sources", "/admin/sources", "/admin/sources", "/admin/sources", "/api/sources", "/api/map-overlay-status"),
                                        (timing[0:2], timing[2:4], timing[4:6], timing[6:8], timing[8:10], timing[10:12])):
                    for line in lines:
                        fields = line.split()
                        assert fields[1:4] == ["GET", "200", "route=" + route], line
                        assert len(fields) == 8, line
                        for field, key in zip(fields[4:], ("request", "upstream_connect",
                                                          "upstream_header", "upstream")):
                            name, value = field.split("=", 1)
                            assert name == key and float(value) >= 0, line
                        assert "private-" not in line and "127.0.0.1" not in line, line
                print("PASS real Nginx icons, publication gate, reader and source timings")
            finally:
                process.terminate()
                try:
                    process.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.communicate(timeout=5)
            check_tls(nginx, base, site, front_port, conf)
    finally:
        gate.shutdown()
        archive.shutdown()


if __name__ == "__main__":
    main()
