"""Local HTTP API (stdlib, threaded). Bound to 127.0.0.1: the panel proxies to it.

  GET /status                          sun target + each controller's state and mode
  GET /history?hours=24                {"events": [...]} (mode changes, commands, reachability)
  GET /healthz
  POST|GET /device/<id>/on|off|follow  follow = take full control again (turns the light on if off)
  POST|GET /device/<id>/brightness?value=40
"""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse


def serve(follower, host, port):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, code, body):
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _route(self):
            url = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            parts = [p for p in url.path.split("/") if p]
            if url.path == "/healthz":
                return self._send(200, {"ok": True})
            if url.path == "/status":
                return self._send(200, follower.status())
            if url.path == "/history":
                hours = min(float(q.get("hours", 24)), 24 * 14)
                return self._send(200, {"events": follower.events.since(time.time() - hours * 3600)})
            if len(parts) == 3 and parts[0] == "device":
                try:
                    out = follower.command(parts[1], parts[2], q.get("value"), q.get("source", "api")[:40])
                except KeyError as e:
                    return self._send(404, {"ok": False, "error": str(e)})
                except (ValueError, TypeError) as e:
                    return self._send(400, {"ok": False, "error": str(e)})
                except Exception as e:
                    return self._send(502, {"ok": False, "error": f"device: {e}"})
                return self._send(200, {"ok": True, **out})
            return self._send(404, {"ok": False, "error": "not found"})

        do_GET = do_POST = _route

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer((host, port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True, name="api").start()
    return server
