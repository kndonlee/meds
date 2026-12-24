"""One Nanoleaf controller over its local OpenAPI (http://Elements-XXXX.local:16021/api/v1/<token>)."""
import json
import threading
import time
import urllib.request


def load_tokens(path):
    """tokens.env lines TOKEN_<ID>=<token> -> {ID: token}. The file is gitignored."""
    out = {}
    with open(path) as f:
        for line in f:
            if line.startswith("TOKEN_") and "=" in line:
                k, v = line.strip().split("=", 1)
                out[k[len("TOKEN_"):]] = v
    return out


class Device:
    def __init__(self, name, token, panels=None):
        self.name, self.panels = name, panels
        self.base = f"http://Elements-{name}.local:16021/api/v1/{token}"
        self.lock = threading.Lock()  # one writer at a time: control loop or an API call
        self.mode = None              # OFF / FOLLOW / FOLLOW_TEMP / MANUAL (None = not seen yet)
        self.last = None              # (brightness, ct) leafd last wrote
        self.saw_off = False          # an "off" event arrived since the last tick
        self.force_follow = False     # set by the API's /follow, consumed by the next tick
        self.state = None             # last /state read
        self.seen_at = None
        self.error = None
        self.down_since = None        # start of the current outage (epoch), None while reachable
        self.down_failures = 0

    def listen(self, wake):
        """Background thread on the controller's event stream, so a quick off/on between
        polls is never missed and changes are handled at once."""
        def loop():
            while True:
                try:
                    with urllib.request.urlopen(self.base + "/events?id=1", timeout=3600) as r:
                        for raw in r:
                            line = raw.decode(errors="replace").strip()
                            if not line.startswith("data:"):
                                continue
                            for ev in json.loads(line[5:]).get("events", []):
                                if ev.get("attr") == 1 and ev.get("value") is False:
                                    self.saw_off = True
                            wake.set()
                except Exception:
                    pass
                time.sleep(5)  # stream dropped: reconnect
        threading.Thread(target=loop, daemon=True, name=f"events-{self.name}").start()

    def _req(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        with urllib.request.urlopen(req, timeout=5) as r:
            raw = r.read()
        return json.loads(raw) if raw else None

    def read(self):
        self.state = self._req("GET", "/state")
        self.seen_at = time.time()
        self.error = None
        return self.state

    def put(self, body):
        self._req("PUT", "/state", body)

    def snapshot(self):
        s = self.state or {}
        val = lambda k: (s.get(k) or {}).get("value")
        return {"id": self.name, "panels": self.panels, "mode": self.mode, "on": val("on"),
                "brightness": val("brightness"), "ct": val("ct"), "color_mode": s.get("colorMode"),
                "last_write": list(self.last) if self.last else None,
                "seen_at": self.seen_at, "error": self.error}
