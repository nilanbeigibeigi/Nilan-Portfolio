"""Real-time detectors for one fridge/freezer. Plain Python that also runs as MicroPython,
so the SAME file runs on the ESP32 (offline alarms) and in the cloud ingest service.

Feed one reading at a time:  det.update(t, temp, door, current, ambient, mains)
and collect the events it returns. Each event: {"type", "level", "t", "msg", ...}.

Rules (food-safety logic, BC / FDA-style "2-hour rule" for chilled food):
  TEMP_HIGH        time above the limit, counted across short dips: warn at 30 min, critical at 60,
                   "discard or evaluate" at 120 min. Brief spikes from door openings are ignored.
  DOOR_OPEN        door open continuously for > 5 min (coolers) / 3 min (freezers)
  NOT_COOLING      compressor drawing current for 45+ min while the temperature keeps rising
  NO_COMPRESSOR    mains OK, temperature above the cut-in point, and no compressor current for 40+ min
  SHORT_CYCLING    4+ runs that stop within 3 min in 2 h, or > 10 starts/hour (classic sign before a compressor dies)
  POWER_OUTAGE     mains lost / restored (battery keeps the logger running), with max temp reached
  SENSOR_FAULT     reading frozen for 60 min while the compressor cycles, or an impossible jump
  TIME_TO_DANGER   when warming and not recovering: minutes until the limit, from Newton's law of
                   heating  T(t) = Ta - (Ta - T0) * exp(-t / tau)
"""
import math


class UnitDetector:
    def __init__(self, unit_id, limit, setpoint, hyst=2.0, freezer=False, i_on=None):
        self.id = unit_id
        self.limit = limit
        self.setpoint = setpoint
        self.cut_in = setpoint + hyst / 2
        self.freezer = freezer
        self.door_limit_s = 180 if freezer else 300
        self.i_on = i_on              # learned "compressor running" current; None until learned
        self._i_samples = []
        self.above_s = 0.0
        self.below_s = 0.0
        self.exc_start = None
        self.exc_max = -1e9
        self.exc_level = 0
        self.door_since = None
        self.door_alerted = False
        self.run_since = None
        self.off_since = None
        self.starts = []              # compressor start times (last hour)
        self.short_runs = []          # times of runs that ended within 3 minutes (last 2 h)
        self.last_on = False
        self.hist = []                # (t, temp) last ~15 min for slope
        self.stuck_since = None
        self.last_temp = None
        self.prev_t = None
        self.mains_down_since = None
        self.outage_max = -1e9
        self.flags = {}
        self.ttd_last = None
        self.onhist = []              # (t, on) last hour, for duty
        self.last_door_t = -1e9
        self.not_cooling_t = -1e9
        self.tau = None               # learned thermal time constant (minutes), from normal off-cycles

    # ---------- helpers ----------
    def _comp_on(self, current):
        if self.i_on is None:
            return current > 1.2       # fans draw ~0.3 A, compressors > 2 A
        return current > 0.45 * self.i_on

    def _slope(self, since=None):
        """°C per minute over the recent window (least squares), optionally only readings after `since`."""
        h = self.hist if since is None else [x for x in self.hist if x[0] >= since]
        if len(h) < 6:
            return 0.0
        n = len(h)
        mt = sum(x[0] for x in h) / n
        mT = sum(x[1] for x in h) / n
        num = sum((x[0] - mt) * (x[1] - mT) for x in h)
        den = sum((x[0] - mt) ** 2 for x in h)
        return (num / den) * 60.0 if den else 0.0

    def minutes_to_limit(self, temp, ambient, slope, use_learned=True):
        """Newton's law of heating, T(t) = Ta - (Ta - T0)·exp(-t/tau), solved for the limit.
        tau comes from this unit's learned off-cycle behaviour (instant, robust) and/or the measured
        warming rate (catches extra heat, e.g. an open door). The faster of the two wins."""
        if ambient <= temp or temp >= self.limit:
            return None
        ratio = (ambient - temp) / (ambient - self.limit)
        if ratio <= 1:
            return None
        taus = []
        if use_learned and self.tau:
            taus.append(self.tau)
        if slope > 0.002:
            taus.append((ambient - temp) / slope)
        if not taus:
            return None
        self.tau_used = min(taus)
        return self.tau_used * math.log(ratio)

    def _ev(self, typ, level, t, msg, **kw):
        e = {"unit": self.id, "type": typ, "level": level, "t": t, "msg": msg}
        e.update(kw)
        return e

    # ---------- main ----------
    def update(self, t, temp, door, current, ambient=21.0, mains=True):
        ev = []
        dt = (t - self.prev_t) if self.prev_t is not None else 0.0
        self.prev_t = t
        on = self._comp_on(current) and mains
        if on and self.i_on is None:
            self._i_samples.append(current)
            if len(self._i_samples) >= 120:                 # learn nominal running current (~1 h of runtime)
                s = sorted(self._i_samples)
                self.i_on = s[len(s) // 2]
        self.hist.append((t, temp))
        while self.hist and self.hist[0][0] < t - 900:
            self.hist.pop(0)

        # --- power ---
        if not mains and self.mains_down_since is None:
            self.mains_down_since = t
            self.outage_max = temp
            ev.append(self._ev("POWER_OUTAGE", "warn", t, "Power lost. Logging on battery."))
        if self.mains_down_since is not None:
            self.outage_max = max(self.outage_max, temp)
            if mains:
                mins = (t - self.mains_down_since) / 60
                ev.append(self._ev("POWER_RESTORED", "info", t, "Power back after %d min. Max temp %.1f°C." % (mins, self.outage_max),
                                   minutes=round(mins), max_temp=round(self.outage_max, 1)))
                self.mains_down_since = None

        # --- door ---
        if door:
            self.last_door_t = t
        if door:
            if self.door_since is None:
                self.door_since = t
            elif not self.door_alerted and t - self.door_since >= self.door_limit_s:
                self.door_alerted = True
                ev.append(self._ev("DOOR_OPEN", "warn", t, "Door open for %d min." % ((t - self.door_since) // 60)))
        else:
            if self.door_alerted:
                ev.append(self._ev("DOOR_CLOSED", "info", t, "Door closed after %d min." % ((t - self.door_since) // 60)))
            self.door_since, self.door_alerted = None, False

        # --- excursion above the limit (cumulative, tolerant of short dips) ---
        if temp > self.limit:
            if self.exc_start is None:
                self.exc_start = t
            self.above_s += dt
            self.below_s = 0.0
            self.exc_max = max(self.exc_max, temp)
            mins = self.above_s / 60
            cycling = 0.15 < (sum(1 for x in self.onhist if x[1]) / max(1, len(self.onhist))) < 0.8 and len(self.starts) >= 2
            if mins >= 30 and cycling and mains and t - self.last_door_t >= 1800 and not self.flags.get("suspect"):
                self.flags["suspect"] = True
                ev.append(self._ev("SENSOR_SUSPECT", "warn", t, "Probe says %.1f°C but the compressor is cycling normally, so the fridge's own thermostat disagrees. Check the probe with an ice-water test (should read 0°C) before discarding food." % temp))
            for lvl, th, msg in ((1, 30, "warn"), (2, 60, "critical"), (3, 120, "discard")):
                if mins >= th and self.exc_level < lvl:
                    self.exc_level = lvl
                    txt = {"warn": "Above %.0f°C for %d min." % (self.limit, mins),
                           "critical": "Above %.0f°C for %d min. Move food to another unit now." % (self.limit, mins),
                           "discard": "Above %.0f°C for 2 h+ (max %.1f°C). Food-safety rule: discard or have a supervisor evaluate high-risk food." % (self.limit, self.exc_max)}[msg]
                    ev.append(self._ev("TEMP_HIGH", msg, t, txt, minutes_above=round(mins), max_temp=round(self.exc_max, 1)))
        elif self.exc_start is not None:
            self.below_s += dt
            if self.below_s >= 900:                         # 15 min safely back below the limit ends the excursion
                if self.exc_level:
                    ev.append(self._ev("TEMP_OK", "info", t, "Back below %.0f°C. Excursion lasted %d min above the limit, max %.1f°C."
                                       % (self.limit, self.above_s / 60, self.exc_max), minutes_above=round(self.above_s / 60)))
                self.exc_start, self.above_s, self.exc_level, self.exc_max = None, 0.0, 0, -1e9
                self.flags["suspect"] = False

        # --- compressor behaviour ---
        slope = self._slope()
        if on and not self.last_on:
            self.starts.append(t)
            self.run_since, self.off_since = t, None
        if not on and self.last_on:
            if self.run_since is not None and t - self.run_since <= 180:
                self.short_runs.append(t)
            self.off_since, self.run_since = t, None
        if not on and self.off_since is None:
            self.off_since = t
        self.last_on = on
        self.starts = [s for s in self.starts if s > t - 3600]
        self.onhist.append((t, on))
        while self.onhist and self.onhist[0][0] < t - 3600:
            self.onhist.pop(0)
        duty = sum(1 for x in self.onhist if x[1]) / len(self.onhist)
        door_quiet = t - self.last_door_t >= 900
        if (on and self.run_since is not None and t - self.run_since >= 2700 and slope > 0.01 and door_quiet
                and t - self.not_cooling_t >= 12 * 3600):
            self.not_cooling_t = t
            ev.append(self._ev("NOT_COOLING", "critical", t, "Compressor has run %d min but the temperature keeps rising (%.2f°C/min). Likely refrigerant leak or a failed fan/valve. Call a technician." % ((t - self.run_since) // 60, slope)))
        if mains and not on and self.off_since is not None and t - self.off_since >= 2400 and temp > self.cut_in + 0.5:
            if not self.flags.get("no_comp"):
                self.flags["no_comp"] = True
                ev.append(self._ev("NO_COMPRESSOR", "critical", t, "Power is on, it's warm (%.1f°C), but the compressor hasn't started for %d min. Compressor or relay failure likely." % (temp, (t - self.off_since) // 60)))
        elif on:
            self.flags["no_comp"] = False
        self.short_runs = [s for s in self.short_runs if s > t - 7200]
        if len(self.short_runs) >= 4 or len(self.starts) > 10:
            if not self.flags.get("short_cycle"):
                self.flags["short_cycle"] = True
                ev.append(self._ev("SHORT_CYCLING", "warn", t, "Compressor keeps stopping within 3 minutes of starting (%d times in 2 h). Short-cycling often comes before a compressor failure. Book a service visit." % len(self.short_runs)))
        elif not self.short_runs and len(self.starts) <= 4:
            self.flags["short_cycle"] = False

        # --- sensor sanity ---
        if self.last_temp is not None and abs(temp - self.last_temp) > 5 and dt <= 120:
            ev.append(self._ev("SENSOR_FAULT", "warn", t, "Impossible jump %.1f → %.1f°C. Check the probe cable." % (self.last_temp, temp)))
        if self.last_temp is not None and abs(temp - self.last_temp) < 0.005:
            if self.stuck_since is None:
                self.stuck_since = t
            elif t - self.stuck_since >= 3600 and len(self.starts) >= 1 and not self.flags.get("stuck"):
                self.flags["stuck"] = True
                ev.append(self._ev("SENSOR_FAULT", "warn", t, "Reading frozen at %.2f°C for 60 min while the compressor cycles. Probe may be faulty." % temp))
        else:
            self.stuck_since, self.flags["stuck"] = None, False
        self.last_temp = temp

        # --- learn the thermal time constant from normal off-cycles (door shut, power on) ---
        if (mains and not on and not door and self.off_since is not None and t - self.off_since > 300
                and t - self.last_door_t > 600 and ambient > temp + 3):
            s_off = self._slope(since=max(self.off_since + 60, self.last_door_t + 60))
            obs = (ambient - temp) / s_off if s_off > 0.003 else 0
            if 15 < obs < 3000:
                self.tau = obs if self.tau is None else 0.95 * self.tau + 0.05 * obs

        # --- time to danger: only when warming is ABNORMAL (normal off-cycles warm too) ---
        self.ttd_last = None
        no_cooling = (not mains) or (not on and not door and temp > self.cut_in + 1.0 and self.off_since is not None
                                     and t - self.off_since > 1200)
        abnormal = (no_cooling or
                    (on and self.run_since is not None and t - self.run_since > 1200 and slope > 0.005) or
                    (door and self.door_since is not None and t - self.door_since > self.door_limit_s / 2))
        door_spike = (not door) and t - self.last_door_t < 120       # warm air from a normal opening: transient
        if abnormal and not door_spike and temp < self.limit and t - self.flags.get("ttd_t", -1e9) >= 7200:
            m = self.minutes_to_limit(temp, ambient, slope, use_learned=no_cooling)
            if m is not None and m < 90:
                self.ttd_last = m
                if not self.flags.get("ttd"):
                    self.flags["ttd"] = True
                    self.flags["ttd_t"] = t
                    ev.append(self._ev("TIME_TO_DANGER", "warn", t, "Warming about %.2f°C/min. Will pass %.0f°C in about %d min if nothing changes." % ((ambient - temp) / self.tau_used, self.limit, m), minutes=round(m)))
        if temp < self.cut_in - 0.3:
            self.flags["ttd"] = False
        return ev

    def status(self):
        return {"unit": self.id, "minutes_above": round(self.above_s / 60, 1), "excursion_level": self.exc_level,
                "minutes_to_limit": None if self.ttd_last is None else round(self.ttd_last), "i_on": self.i_on,
                "door_open_s": 0 if self.door_since is None else (self.prev_t - self.door_since)}
