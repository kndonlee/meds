"""Activity log in the same shape as airctl's, so the panel can merge them:
data/events-YYYY-MM-DD.jsonl, one {"ts", "time", "type", ...} object per line, pruned after keep_days."""
import glob
import json
import os
import threading
import time
from datetime import datetime


class Events:
    def __init__(self, directory, keep_days=14):
        self.dir, self.keep_days = directory, keep_days
        os.makedirs(directory, exist_ok=True)
        self.lock = threading.Lock()
        self._pruned_day = None

    def log(self, type_, **fields):
        now = time.time()
        rec = {"ts": round(now, 1), "time": datetime.fromtimestamp(now).isoformat(timespec="seconds"),
               "type": type_, **fields}
        day = datetime.now().strftime("%Y-%m-%d")
        with self.lock:
            with open(os.path.join(self.dir, f"events-{day}.jsonl"), "a") as f:
                f.write(json.dumps(rec) + "\n")
            if self._pruned_day != day:
                self._pruned_day = day
                cutoff = now - self.keep_days * 86400
                for p in glob.glob(os.path.join(self.dir, "events-*.jsonl")):
                    if os.path.getmtime(p) < cutoff:
                        os.remove(p)

    def since(self, since):
        out = []
        for p in sorted(glob.glob(os.path.join(self.dir, "events-*.jsonl")))[-3:]:
            if os.path.getmtime(p) < since:
                continue
            with open(p) as f:
                for line in f:
                    try:
                        rec = json.loads(line)
                    except ValueError:
                        continue
                    if rec.get("ts", 0) >= since:
                        out.append(rec)
        return out
