"""leafd: Nanoleaf lights follow the sun; local HTTP API for the panel.

  python -m leafd run             follow the sun forever, serve the API (what the LaunchAgent runs)
  python -m leafd now             print the values for this moment
  python -m leafd table [date]    print a day's schedule (YYYY-MM-DD)
  python -m leafd demo [seconds]  sweep a whole day in ~18 s on the real lights, then restore them
  python -m leafd outages [days]  list the times a controller stopped answering (default 30 days)

Settings: config.json (gitignored; see config.example.json). Tokens: tokens.env (gitignored).
"""
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .device import Device, load_tokens
from .events import Events
from .state import FOLLOW, FOLLOW_TEMP, MANUAL, OFF, step
from .sun import target
from .web import serve

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_config():
    with open(os.path.join(HERE, "config.json")) as f:
        return json.load(f)


class Follower:
    def __init__(self, cfg):
        self.cfg = cfg
        self.tz = ZoneInfo(cfg["timezone"])
        toks = load_tokens(os.path.join(HERE, "tokens.env"))
        panels = cfg.get("panels", {})
        self.devices = {n: Device(n, toks[n], panels.get(n)) for n in cfg["devices"] if n in toks}
        self.events = Events(os.path.join(HERE, cfg.get("data_dir", "data")), cfg.get("keep_days", 14))
        self.wake = threading.Event()
        self.sun = None
        self.state_path = os.path.join(self.events.dir, "state.json")
        self._load_state()

    def _load_state(self):
        """Modes survive a restart, so a hand-dimmed light stays FOLLOW_TEMP instead of being reset."""
        try:
            with open(self.state_path) as f:
                saved = json.load(f)
        except (OSError, ValueError):
            return
        for name, st in saved.items():
            if name in self.devices:
                d = self.devices[name]
                d.mode, d.last = st.get("mode"), tuple(st["last"]) if st.get("last") else None
                d.down_since = st.get("down_since")   # an outage in progress survives a restart
                d.error = st.get("down_error")

    def _save_state(self):
        tmp = self.state_path + ".tmp"
        with open(tmp, "w") as f:
            json.dump({n: {"mode": d.mode, "last": d.last, "down_since": d.down_since,
                           "down_error": d.error if d.down_since else None}
                       for n, d in self.devices.items()}, f)
        os.replace(tmp, self.state_path)

    def log(self, msg):
        print(f"{datetime.now(self.tz):%Y-%m-%d %H:%M:%S %Z} {msg}", flush=True)

    # ---- control loop

    def tick(self, dev, bri, ct):
        with dev.lock:
            saw_off, dev.saw_off = dev.saw_off, False
            forced, dev.force_follow = dev.force_follow, False
            down_error = dev.error
            try:
                s = dev.read()
            except Exception as e:
                started = dev.down_since is None
                if started:
                    dev.down_since, dev.down_failures = time.time(), 0
                    self.events.log("unreachable", device=dev.name, error=str(e)[:200])
                dev.down_failures += 1
                dev.error = str(e)[:200]
                self.log(f"{dev.name}: {e}")
                if started:
                    self._save_state()
                return
            if dev.down_since is not None:
                self._outage_over(dev, down_error)
            was = dev.mode
            mode, last = (OFF, None) if forced else (dev.mode, dev.last)  # OFF -> on = full FOLLOW
            mode, body, last = step(mode, last, saw_off, s, bri, ct)
            if body:
                dev.put(body)
                self.log(f"{dev.name}: " + " ".join(f"{k}={v['value']}" for k, v in body.items()))
            if mode != was:
                reason = ("follow requested" if forced else
                          "turned off and on" if saw_off and mode == FOLLOW else
                          "leafd started" if was is None else
                          "turned on" if mode == FOLLOW else
                          f"brightness changed to {s['brightness']['value']}% by hand" if mode == FOLLOW_TEMP else
                          "colour, scene or another white chosen" if mode == MANUAL else "turned off")
                self.log(f"{dev.name}: {was} -> {mode} ({reason})")
                self.events.log("mode", device=dev.name, mode=mode, previous=was, reason=reason,
                                brightness=s["brightness"]["value"], ct=s["ct"]["value"])
            changed = (mode, last) != (dev.mode, dev.last)
            dev.mode, dev.last = mode, last
        if changed:
            self._save_state()

    def _outage_over(self, dev, error):
        """The controller answers again: record how long it was gone (data/outages.jsonl is kept
        for good, unlike the daily event files)."""
        start, end = dev.down_since, time.time()
        rec = {"device": dev.name, "start": round(start, 1), "end": round(end, 1),
               "start_time": datetime.fromtimestamp(start, self.tz).isoformat(timespec="seconds"),
               "seconds": round(end - start), "failed_polls": dev.down_failures, "error": error}
        dev.down_since, dev.down_failures = None, 0
        with open(os.path.join(self.events.dir, "outages.jsonl"), "a") as f:
            f.write(json.dumps(rec) + "\n")
        self.events.log("reachable", device=dev.name, seconds=rec["seconds"], error=error)
        self.log(f"{dev.name}: reachable again after {fmt_span(rec['seconds'])}")
        self._save_state()

    def run(self):
        for d in self.devices.values():
            d.listen(self.wake)
        host, port = self.cfg.get("host", "127.0.0.1"), self.cfg.get("port", 8789)
        serve(self, host, port)
        self.log(f"following the sun on {list(self.devices)}; api on {host}:{port}")
        self.events.log("start", devices=list(self.devices))
        while True:
            elev, bri, ct = target(datetime.now(timezone.utc), self.cfg)
            self.sun = {"elevation": round(elev, 1), "brightness": bri, "ct": ct}
            for d in self.devices.values():
                try:
                    self.tick(d, bri, ct)
                except Exception as e:
                    self.log(f"{d.name}: {e}")
            if self.wake.wait(self.cfg["update_seconds"]):
                time.sleep(self.cfg["settle_seconds"])  # let a fade or a burst of changes finish
                self.wake.clear()

    # ---- API

    def status(self):
        return {"sun": self.sun, "devices": [d.snapshot() for d in self.devices.values()],
                "server_ts": time.time()}

    def command(self, name, action, value=None, source="api"):
        dev = self.devices.get(name)
        if not dev:
            raise KeyError(f"no device {name}")
        with dev.lock:
            if action == "on":
                dev.put({"on": {"value": True}})
            elif action == "off":
                dev.put({"on": {"value": False}})
            elif action == "follow":
                if not (dev.state or {}).get("on", {}).get("value"):
                    dev.put({"on": {"value": True}})
                dev.force_follow = True
            elif action == "brightness":
                value = max(1, min(100, int(value)))
                dev.put({"brightness": {"value": value}})
            else:
                raise ValueError("action must be on, off, follow or brightness")
        self.events.log("command", device=name, action=action, value=value, source=source)
        self.log(f"{name}: {action}{'' if value is None else ' ' + str(value)} from {source}")
        self.wake.set()
        return {"device": name, "action": action, "value": value}


# ---- one-shot commands

def fmt_span(seconds):
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    return f"{h}h {m:02d}m" if h else f"{m}m {s:02d}s" if m else f"{s}s"


def outages(cfg, days=30.0):
    path = os.path.join(HERE, cfg.get("data_dir", "data"), "outages.jsonl")
    cutoff, rows = time.time() - days * 86400, []
    try:
        with open(path) as f:
            for line in f:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if rec.get("end", 0) >= cutoff:
                    rows.append(rec)
    except OSError:
        pass
    if not rows:
        print(f"no outages recorded in the last {days:g} days")
        return
    for r in rows:
        print(f"{r['start_time']}  {r['device']}  {fmt_span(r['seconds']):>9}  {r.get('error') or ''}")
    print()
    for name in sorted({r["device"] for r in rows}):
        mine = [r["seconds"] for r in rows if r["device"] == name]
        print(f"{name}: {len(mine)} outages, {fmt_span(sum(mine))} in total, longest {fmt_span(max(mine))}")


def demo(f, seconds=18.0):
    devs = list(f.devices.values())
    before = {d.name: d.read() for d in devs}
    steps, pool = 60, ThreadPoolExecutor(len(devs))
    day = datetime.now(f.tz).replace(hour=0, minute=0, second=0, microsecond=0)
    for d in devs:
        d.put({"on": {"value": True}})
    try:
        for i in range(steps + 1):
            t0 = time.monotonic()
            when = day + timedelta(minutes=i * 1440 / steps)
            elev, bri, ct = target(when.astimezone(timezone.utc), f.cfg)
            list(pool.map(lambda d: d.put({"brightness": {"value": bri}, "ct": {"value": ct}}), devs))
            print(f"{when:%H:%M}  sun {elev:6.1f} deg  {bri:3d}%  {ct}K", flush=True)
            time.sleep(max(0.0, seconds / steps - (time.monotonic() - t0)))
    finally:
        for d in devs:
            s = before[d.name]
            body = {"brightness": {"value": s["brightness"]["value"]}}
            if s["colorMode"] == "ct":
                body["ct"] = {"value": s["ct"]["value"]}
            else:
                body["hue"], body["sat"] = {"value": s["hue"]["value"]}, {"value": s["sat"]["value"]}
            d.put(body)
            d.put({"on": {"value": s["on"]["value"]}})
        print("restored previous state")


def table(cfg, tz, date_str=None):
    day = (datetime.strptime(date_str, "%Y-%m-%d") if date_str else datetime.now(tz)).replace(
        hour=0, minute=0, second=0, microsecond=0, tzinfo=tz)
    print(f"{day:%Y-%m-%d} ({day:%Z})")
    for i in range(48):
        when = day + timedelta(minutes=30 * i)
        elev, bri, ct = target(when.astimezone(timezone.utc), cfg)
        print(f"{when:%H:%M}  sun {elev:6.1f} deg  {bri:3d}%  {ct}K")


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "now"
    cfg = load_config()
    tz = ZoneInfo(cfg["timezone"])
    if cmd == "run":
        Follower(cfg).run()
    elif cmd == "demo":
        demo(Follower(cfg), float(sys.argv[2]) if len(sys.argv) > 2 else 18.0)
    elif cmd == "outages":
        outages(cfg, float(sys.argv[2]) if len(sys.argv) > 2 else 30.0)
    elif cmd == "table":
        table(cfg, tz, sys.argv[2] if len(sys.argv) > 2 else None)
    else:
        elev, bri, ct = target(datetime.now(timezone.utc), cfg)
        print(f"{datetime.now(tz):%H:%M %Z}  sun {elev:.1f} deg  {bri}%  {ct}K")


if __name__ == "__main__":
    main()
