#!/usr/bin/env python3
"""paneld: the room's control panel. Serves index.html and forwards /api/<service>/... to the
daemons that own the devices. It holds no device state, so a daemon that is down only greys out
its own section.

  /                       index.html (read from disk per request: edit and reload)
  /api/kasa/<path>        -> kasad   127.0.0.1:8787  outlets + shades
  /api/air/<path>         -> airctl  127.0.0.1:8788  climate, vent/AC, heater relay
  /api/leaf/<path>        -> leafd   127.0.0.1:8789  Nanoleaf sun follower
  /api/health             which daemons answer

Access: listens on the home Wi-Fi (0.0.0.0:8780). The iMac itself (127.0.0.1) needs nothing.
Any other device needs the key once: open /?key=<key> and the page stores it as a cookie
(HttpOnly, SameSite=Strict, ~10 years) and redirects to /. Requests without it get 401.
The key lives in panel.key (gitignored, chmod 600, created on first run); `./panelctl link`
prints the link to open on a new device, and deleting panel.key revokes every device.
Reads are GET; anything that changes a device must be a POST from the page, so another site
can't trigger the heater through a link or an image tag.

The daemons themselves stay on 127.0.0.1; paneld is the only door in from the network.
Stdlib only.
"""
import hmac
import json
import os
import re
import secrets
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
HOST, PORT = os.environ.get("PANEL_HOST", "0.0.0.0"), int(os.environ.get("PANEL_PORT", 8780))
KEY_PATH = os.path.join(HERE, "panel.key")
COOKIE = "panel_key"
# GETs that only read. Everything else under /api/ changes a device and must be a POST.
READ_ONLY = re.compile(r"^/api/(air/(status|history|healthz|heater/status)|kasa/(list|healthz|state/.+)"
                       r"|leaf/(status|history|healthz)|health)(\?.*)?$")


def load_key():
    if not os.path.exists(KEY_PATH):
        fd = os.open(KEY_PATH, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_urlsafe(24) + "\n")
    with open(KEY_PATH) as f:
        return f.read().strip()


KEY = load_key()
SERVICES = {"kasa": 8787, "air": 8788, "leaf": 8789}
TIMEOUT = 20   # a heater press waits on the IR board; a shade command on the bridge


def forward(service, path):
    """The daemons take GET for everything (the Stream Deck keys use GET), so forward as GET."""
    url = f"http://127.0.0.1:{SERVICES[service]}{path}"
    req = urllib.request.Request(url)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.status, r.headers.get("Content-Type", "application/json"), r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Content-Type", "application/json"), e.read()
    except Exception as e:
        body = json.dumps({"ok": False, "error": f"{service} is not answering ({e.__class__.__name__})"})
        return 502, "application/json", body.encode()


def health():
    def one(name):
        code, _, _ = forward(name, "/healthz")
        return name, code == 200
    with ThreadPoolExecutor(len(SERVICES)) as pool:
        return dict(pool.map(one, SERVICES))


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, ctype, body):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self):
        if self.client_address[0] in ("127.0.0.1", "::1"):
            return True
        for part in self.headers.get("Cookie", "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == COOKIE and hmac.compare_digest(value, KEY):
                return True
        return False

    def _route(self):
        path = self.path
        given = re.search(r"[?&]key=([^&]+)", path)
        if given and path.split("?")[0] in ("/", "/index.html"):
            if not hmac.compare_digest(given.group(1), KEY):
                return self._send(401, "text/plain; charset=utf-8", b"Wrong key.\n")
            self.send_response(302)
            self.send_header("Set-Cookie", f"{COOKIE}={KEY}; Max-Age=315360000; Path=/; HttpOnly; SameSite=Strict")
            self.send_header("Location", "/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if not self._authorized():
            if path.startswith("/api/"):
                return self._send(401, "application/json", b'{"ok": false, "error": "not authorized: open the panel link with its key"}')
            return self._send(401, "text/plain; charset=utf-8",
                              b"Not authorized. Open the panel once with its link (ask for it; on the iMac run ./panelctl link).\n")
        if path.startswith("/api/") and self.command != "POST" and not READ_ONLY.match(path):
            return self._send(405, "application/json", b'{"ok": false, "error": "changes must be POST"}')
        if path in ("/", "/index.html"):
            with open(os.path.join(HERE, "index.html"), "rb") as f:
                return self._send(200, "text/html; charset=utf-8", f.read())
        if path == "/api/health":
            return self._send(200, "application/json", json.dumps(health()).encode())
        parts = path.split("/", 3)   # ['', 'api', service, rest]
        if len(parts) >= 3 and parts[1] == "api" and parts[2].split("?")[0] in SERVICES:
            service = parts[2].split("?")[0]
            rest = "/" + (parts[3] if len(parts) > 3 else "")
            return self._send(*forward(service, rest))
        return self._send(404, "application/json", b'{"ok": false, "error": "not found"}')

    do_GET = do_POST = _route

    def log_message(self, fmt, *args):
        if self.command == "POST" or "/on" in self.path or "/off" in self.path or "press" in self.path:
            sys.stderr.write("%s %s\n" % (self.log_date_time_string(), fmt % args))


if __name__ == "__main__":
    print(f"panel on http://{HOST}:{PORT}/", flush=True)
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
