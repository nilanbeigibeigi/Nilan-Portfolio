"""On-device daily health features + the 6-weight failure model (MicroPython-compatible).

Collects one day of samples in compact arrays (~46 KB for 2,880 samples), then at midnight computes
EXACTLY the same features as frostguard/features.py (a test proves it) and scores the edge model.
The first 5 days are the unit's healthy baseline (saved to flash so a reboot doesn't forget it).
"""
import math

try:
    import ujson as json
except ImportError:
    import json
from array import array

ON_A = 1.2          # same "compressor on" threshold as training


def _median(xs):
    s = sorted(xs)
    n = len(s)
    if n == 0:
        return 0.0
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def _percentile(xs, q):
    """Linear interpolation, identical to numpy.percentile default."""
    s = sorted(xs)
    if not s:
        return 0.0
    pos = (len(s) - 1) * q / 100.0
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


class DailyHealth:
    def __init__(self, limit, model, baseline_path=None, baseline_days=5):
        self.limit = limit
        self.model = model
        self.baseline_path = baseline_path
        self.baseline_days = baseline_days
        self.history = []                     # raw dicts of the commissioning days
        self.base = None
        if baseline_path:
            try:
                with open(baseline_path) as f:
                    d = json.load(f)
                self.base, self.history = d.get("base"), d.get("history", [])
            except (OSError, ValueError):
                pass
        self.reset()

    def reset(self):
        self.temp = array("f")
        self.cur = array("f")
        self.on = bytearray()
        self.night = bytearray()

    def add(self, temp, current, hour):
        self.temp.append(temp)
        self.cur.append(current)
        self.on.append(1 if current > ON_A else 0)
        self.night.append(1 if 0 <= hour < 5 else 0)

    def raw(self):
        n = len(self.on)
        if n == 0:
            return None
        on_n = sum(self.on)
        starts = 0
        for k in range(1, n):
            if self.on[k] and not self.on[k - 1]:
                starts += 1
        runs_total = on_n * 30.0 / 60.0
        mean_run = runs_total / starts if starts > 0 else runs_total
        night_idx = [k for k in range(n) if self.night[k]]
        night_duty = (sum(self.on[k] for k in night_idx) / len(night_idx)) if night_idx else on_n / n
        on_cur = [self.cur[k] for k in range(n) if self.on[k]]
        return {"duty": on_n / n, "night_duty": night_duty, "starts": float(starts), "mean_run_min": mean_run,
                "on_current": _median(on_cur) if on_cur else 0.0, "p95_temp": _percentile(list(self.temp), 95)}

    def features(self, r):
        b, eps = self.base, 1e-6
        return {"duty_ratio": r["duty"] / (b["duty"] + eps),
                "night_duty_ratio": (r["night_duty"] + 0.02) / (b["night_duty"] + 0.02),
                "starts_ratio": (r["starts"] + 1) / (b["starts"] + 1),
                "run_len_ratio": (r["mean_run_min"] + 1) / (b["mean_run_min"] + 1),
                "current_ratio": r["on_current"] / (b["on_current"] + 0.1),
                "p95_margin": self.limit - r["p95_temp"]}

    def score(self, feats):
        m = self.model
        z = m["bias"] + sum(w * feats[k] for w, k in zip(m["weights"], m["features"]))
        z = max(-30.0, min(30.0, z))
        return 1.0 / (1.0 + math.exp(-z))

    def end_of_day(self):
        """Call at midnight. Returns None while learning the baseline, else {features, p, alert}."""
        r = self.raw()
        self.reset()
        if r is None:
            return None
        if self.base is None:
            self.history.append(r)
            if len(self.history) >= self.baseline_days:
                self.base = {k: _median([h[k] for h in self.history]) for k in r}
            self._save()
            return {"learning": True, "days": len(self.history)}
        f = self.features(r)
        p = self.score(f)
        return {"features": f, "p": p, "alert": p >= self.model["threshold"], "raw": r}

    def _save(self):
        if not self.baseline_path:
            return
        try:
            with open(self.baseline_path, "w") as f:
                json.dump({"base": self.base, "history": self.history}, f)
        except OSError:
            pass
