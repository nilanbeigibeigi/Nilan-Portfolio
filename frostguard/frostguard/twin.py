"""Digital twin of commercial fridges and freezers (vectorised over many units with numpy).

Physics (per unit, every dt seconds), a lumped thermal model:
    dT/dt = (T_ambient - T) / tau_leak                        heat leaking in through walls and gaskets
          + door_open * (T_ambient - T) / tau_door            warm air rushing in while the door is open
          - compressor_on * capacity * efficiency             cooling when the compressor runs
Thermostat: compressor turns on above setpoint + h/2 and off below setpoint - h/2 (min off-time 3 min).
Compressor current rises when efficiency drops (a fouled condenser makes it work harder).

Faults (ground truth for testing the detectors and the predictive model):
  refrigerant_leak     capacity fades over 4-12 days -> longer and longer run times -> can't hold temperature
  condenser_fouling    efficiency fades over 10-25 days, current draw creeps up
  compressor_failure   hard-start spikes and short-cycling for 1-2 days, then capacity = 0
  door_ajar            door left open 15-90 min (human error)
  power_outage         no power (and no Wi-Fi) for 1-4 h
  sensor_drift         probe reading drifts away from the truth (data-quality problem)
Everything is fictional and synthetic.
"""
from __future__ import annotations

import numpy as np

KINDS = {
    #             setpoint  hyst  tau_leak(min) capacity(°C/min) tau_door(min) limit  current(A)  ambient offset
    "walk_in_cooler": (2.5, 2.0, 240.0, 0.20, 45.0, 4.0, 6.5, 0.0),
    "reach_in_cooler": (3.0, 2.0, 150.0, 0.30, 35.0, 4.0, 3.2, 0.0),
    "display_case": (3.0, 2.0, 90.0, 0.50, 30.0, 4.0, 4.0, 1.0),
    "walk_in_freezer": (-20.0, 2.5, 300.0, 0.34, 40.0, -12.0, 8.0, 0.0),
    "chest_freezer": (-19.0, 2.5, 420.0, 0.25, 30.0, -12.0, 2.4, 0.0),
}


def ambient(t_s, base=21.0, swing=3.0, rng_noise=None):
    """Back-of-house temperature: warmer during business hours (ovens, people)."""
    hour = (t_s / 3600.0) % 24
    a = base + swing * np.clip(np.sin((hour - 7) / 14 * np.pi), 0, None)
    return a


class Fleet:
    def __init__(self, kinds, seed=0, dt=30.0):
        self.rng = np.random.default_rng(seed)
        self.n = len(kinds)
        self.kinds = list(kinds)
        p = np.array([KINDS[k] for k in kinds], dtype=float)
        jitter = lambda scale: 1 + self.rng.normal(0, scale, self.n)
        self.setpoint, self.hyst = p[:, 0], p[:, 1]
        self.tau_leak = p[:, 2] * jitter(0.08)
        self.capacity0 = p[:, 3] * jitter(0.06)
        self.tau_door = p[:, 4] * jitter(0.1)
        self.limit = p[:, 5]
        self.i_nom = p[:, 6] * jitter(0.05)
        self.amb_off = p[:, 7]
        self.dt = dt
        self.t = 0.0
        self.T = self.setpoint + self.rng.normal(0, 0.3, self.n)
        self.comp = np.zeros(self.n, bool)
        self.off_since = np.zeros(self.n)
        self.capacity = self.capacity0.copy()
        self.eff = np.ones(self.n)
        self.door = np.zeros(self.n, bool)
        self.door_until = np.zeros(self.n)
        self.power = np.ones(self.n, bool)
        self.sensor_offset = np.zeros(self.n)
        self.faults = [[] for _ in range(self.n)]       # (kind, start_s, end_s, params)
        self.busy_door_rate = np.array([{"walk_in_cooler": 8, "reach_in_cooler": 12, "display_case": 15,
                                         "walk_in_freezer": 5, "chest_freezer": 4}[k] for k in kinds], float)  # openings / business hour

    def add_fault(self, unit, kind, start_s, duration_s=None, **params):
        self.faults[unit].append((kind, start_s, start_s + (duration_s or 0), params))
        self._compiled = None

    def _compile(self):
        """Turn the fault list into arrays so every step is vectorised."""
        n, inf = self.n, np.inf
        c = {k: np.full(n, inf) for k in ("leak_s", "foul_s", "fail_s", "drift_s")}
        c.update(leak_d=np.ones(n), foul_d=np.ones(n), pre_d=np.ones(n), drift_r=np.zeros(n))
        intervals = {"door_ajar": [], "power_outage": []}
        for u, fl in enumerate(self.faults):
            for kind, s, e, p in fl:
                if kind == "refrigerant_leak":
                    c["leak_s"][u], c["leak_d"][u] = s, p.get("days", 8)
                elif kind == "condenser_fouling":
                    c["foul_s"][u], c["foul_d"][u] = s, p.get("days", 18)
                elif kind == "compressor_failure":
                    c["fail_s"][u], c["pre_d"][u] = s, p.get("precursor_days", 1.5)
                elif kind == "sensor_drift":
                    c["drift_s"][u], c["drift_r"][u] = s, p.get("rate_per_day", 1.5)
                elif kind in intervals:
                    intervals[kind].append((u, s, e))
        for k, v in intervals.items():
            c[k] = np.array(v, dtype=float).reshape(-1, 3)
        self._compiled = c

    def _apply_faults(self):
        if getattr(self, "_compiled", None) is None:
            self._compile()
        c, t = self._compiled, self.t
        leak = np.clip((t - c["leak_s"]) / (c["leak_d"] * 86400), 0, 1)
        foul = np.clip((t - c["foul_s"]) / (c["foul_d"] * 86400), 0, 1)
        failed = t >= c["fail_s"] + c["pre_d"] * 86400
        self.capacity = np.where(failed, 0.0, self.capacity0 * (1 - 0.75 * leak))
        self.eff = 1 - 0.55 * foul
        since = np.where(np.isfinite(c["drift_s"]), t - c["drift_s"], -1.0)
        self.sensor_offset = np.where(since >= 0, c["drift_r"] * since / 86400, 0.0)
        self.precursor = (t >= c["fail_s"]) & ~failed
        self.power[:] = True
        for u, s, e in c["power_outage"]:
            if s <= t < e:
                self.power[int(u)] = False
        for u, s, e in c["door_ajar"]:
            if s <= t < e:
                self.door_until[int(u)] = max(self.door_until[int(u)], t + self.dt)

    def fault_state(self):
        """Ground truth per unit right now: which equipment fault is active (for labels)."""
        c = self._compiled
        t = self.t
        return {"leak": t >= c["leak_s"], "fouling": t >= c["foul_s"], "compressor": t >= c["fail_s"], "drift": t >= c["drift_s"]}

    def step(self):
        dt_min = self.dt / 60.0
        self._apply_faults()
        amb = ambient(self.t) + self.amb_off
        hour = (self.t / 3600.0) % 24
        business = 7 <= hour < 21
        # normal door openings (short), Poisson during business hours
        p_open = self.busy_door_rate * (self.dt / 3600.0) * (1.0 if business else 0.05)
        opens = self.rng.random(self.n) < p_open
        dur = self.rng.uniform(4, 30, self.n)
        self.door_until = np.where(opens, np.maximum(self.door_until, self.t + dur), self.door_until)
        self.door = self.t < self.door_until
        # thermostat (min off-time 3 min)
        on_cond = (self.T > self.setpoint + self.hyst / 2) & (self.t - self.off_since >= 180)
        off_cond = self.T < self.setpoint - self.hyst / 2
        self.comp = np.where(on_cond, True, np.where(off_cond, False, self.comp))
        sc = self.precursor
        trip = sc & self.comp & (self.rng.random(self.n) < 0.07)
        self.comp = np.where(trip, False, self.comp)
        self.comp &= self.power
        door_frac = np.clip((self.door_until - self.t) / self.dt, 0, 1) * self.door
        dT = (amb - self.T) / self.tau_leak + door_frac * (amb - self.T) / self.tau_door - self.comp * self.capacity * self.eff
        self.T = self.T + dT * dt_min
        # current: fans ~0.3 A always (if powered), compressor nominal / efficiency, hard-start spikes
        i = np.where(self.comp, self.i_nom * (1 + 0.8 * (1 - self.eff)), 0.0) + 0.3 * self.power
        i = i * np.where(sc & self.comp, self.rng.uniform(1.4, 2.2, self.n), 1.0)
        i = i + self.rng.normal(0, 0.05, self.n) * self.power
        reading = self.T + self.sensor_offset + self.rng.normal(0, 0.08, self.n)
        rec = {"t": self.t, "temp": np.round(reading, 2), "true_temp": self.T.copy(), "door": self.door.copy(),
               "current": np.round(np.clip(i, 0, None), 2), "comp": self.comp.copy(), "power": self.power.copy(), "ambient": amb}
        # track when the compressor turned off (for min-off-time)
        self._prev_comp = getattr(self, "_prev_comp", self.comp.copy())
        turned_off = self._prev_comp & ~self.comp
        self.off_since = np.where(turned_off, self.t, self.off_since)
        self._prev_comp = self.comp.copy()
        self.t += self.dt
        return rec

    def run(self, seconds, every=1):
        out = []
        for k in range(int(seconds / self.dt)):
            r = self.step()
            if k % every == 0:
                out.append(r)
        return out
