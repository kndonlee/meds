#!/usr/bin/env python3
"""paneld: the room's control panel. Serves index.html and forwards /api/<service>/... to the
daemons that own the devices. It holds no device state, so a daemon that is down only greys out
its own section.

  /                       index.html (read from disk per request: edit and reload)
  /api/kasa/<path>        -> kasad   127.0.0.1:8787  outlets + shades
  /api/air/<path>         -> airctl  127.0.0.1:8788  climate, vent/AC, heater relay
  /api/leaf/<path>        -> leafd   127.0.0.1:8789  Nanoleaf sun follower
  /api/health             which daemons answer

Stdlib only. Listens on 127.0.0.1:8780: this Mac only.
"""
import json
import os
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
HOST, PORT = "127.0.0.1", int(os.environ.get("PANEL_PORT", 8780))
SERVICES = {"kasa": 8787, "air": 8788, "leaf": 8789}
TIMEOUT = 20   # a heater press waits on the IR board; a shade command on the bridge


def forward(service, path, method):
    url = f"http://127.0.0.1:{SERVICES[service]}{path}"
    req = urllib.request.Request(url, method=method, data=b"" if method == "POST" else None)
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
        code, _, _ = forward(name, "/healthz", "GET")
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

    def _route(self):
        path = self.path
        if path in ("/", "/index.html"):
            with open(os.path.join(HERE, "index.html"), "rb") as f:
                return self._send(200, "text/html; charset=utf-8", f.read())
        if path == "/api/health":
            return self._send(200, "application/json", json.dumps(health()).encode())
        parts = path.split("/", 3)   # ['', 'api', service, rest]
        if len(parts) >= 3 and parts[1] == "api" and parts[2].split("?")[0] in SERVICES:
            service = parts[2].split("?")[0]
            rest = "/" + (parts[3] if len(parts) > 3 else "")
            return self._send(*forward(service, rest, self.command))
        return self._send(404, "application/json", b'{"ok": false, "error": "not found"}')

    do_GET = do_POST = _route

    def log_message(self, fmt, *args):
        if self.command == "POST" or "/on" in self.path or "/off" in self.path or "press" in self.path:
            sys.stderr.write("%s %s\n" % (self.log_date_time_string(), fmt % args))


if __name__ == "__main__":
    print(f"panel on http://{HOST}:{PORT}/", flush=True)
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
