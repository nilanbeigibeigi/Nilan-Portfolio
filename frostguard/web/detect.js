/* JavaScript port of frostguard/detect.py (the same detectors that run on the ESP32 and in the cloud).
 * tests/test_frostguard.py replays a recorded sensor trace through both and requires identical events. */
(function (root) {
  'use strict';
  const fmt = (x, d) => Number(x).toFixed(d);
  const ip = (x) => Math.trunc(x); // Python "%d"

  class UnitDetector {
    constructor(id, limit, setpoint, hyst = 2.0, freezer = false, iOn = null) {
      Object.assign(this, { id, limit, setpoint, freezer });
      this.cutIn = setpoint + hyst / 2;
      this.doorLimit = freezer ? 180 : 300;
      this.iOn = iOn; this._iSamples = [];
      this.aboveS = 0; this.belowS = 0; this.excStart = null; this.excMax = -1e9; this.excLevel = 0;
      this.doorSince = null; this.doorAlerted = false;
      this.runSince = null; this.offSince = null; this.starts = []; this.shortRuns = []; this.lastOn = false;
      this.hist = []; this.stuckSince = null; this.lastTemp = null; this.prevT = null;
      this.mainsDownSince = null; this.outageMax = -1e9; this.flags = {}; this.ttdLast = null;
      this.onhist = []; this.lastDoorT = -1e9; this.notCoolingT = -1e9; this.tau = null;
    }
    _compOn(i) { return this.iOn === null ? i > 1.2 : i > 0.45 * this.iOn; }
    _slope(since = null) {
      const h = since === null ? this.hist : this.hist.filter((x) => x[0] >= since);
      if (h.length < 6) return 0;
      const n = h.length; let mt = 0, mT = 0;
      for (const x of h) { mt += x[0]; mT += x[1]; }
      mt /= n; mT /= n;
      let num = 0, den = 0;
      for (const x of h) { num += (x[0] - mt) * (x[1] - mT); den += (x[0] - mt) ** 2; }
      return den ? (num / den) * 60 : 0;
    }
    minutesToLimit(temp, ambient, slope, useLearned = true) {
      if (ambient <= temp || temp >= this.limit) return null;
      const ratio = (ambient - temp) / (ambient - this.limit);
      if (ratio <= 1) return null;
      const taus = [];
      if (useLearned && this.tau) taus.push(this.tau);
      if (slope > 0.002) taus.push((ambient - temp) / slope);
      if (!taus.length) return null;
      this.tauUsed = Math.min(...taus);
      return this.tauUsed * Math.log(ratio);
    }
    _ev(type, level, t, msg, extra) { return Object.assign({ unit: this.id, type, level, t, msg }, extra || {}); }

    update(t, temp, door, current, ambient = 21, mains = true) {
      const ev = [];
      const dt = this.prevT !== null ? t - this.prevT : 0;
      this.prevT = t;
      const on = this._compOn(current) && mains;
      if (on && this.iOn === null) {
        this._iSamples.push(current);
        if (this._iSamples.length >= 120) { const s = [...this._iSamples].sort((a, b) => a - b); this.iOn = s[Math.floor(s.length / 2)]; }
      }
      this.hist.push([t, temp]);
      while (this.hist.length && this.hist[0][0] < t - 900) this.hist.shift();

      // power
      if (!mains && this.mainsDownSince === null) { this.mainsDownSince = t; this.outageMax = temp; ev.push(this._ev('POWER_OUTAGE', 'warn', t, 'Power lost. Logging on battery.')); }
      if (this.mainsDownSince !== null) {
        this.outageMax = Math.max(this.outageMax, temp);
        if (mains) {
          const mins = (t - this.mainsDownSince) / 60;
          ev.push(this._ev('POWER_RESTORED', 'info', t, `Power back after ${ip(mins)} min. Max temp ${fmt(this.outageMax, 1)}°C.`, { minutes: Math.round(mins), max_temp: +fmt(this.outageMax, 1) }));
          this.mainsDownSince = null;
        }
      }
      // door
      if (door) this.lastDoorT = t;
      if (door) {
        if (this.doorSince === null) this.doorSince = t;
        else if (!this.doorAlerted && t - this.doorSince >= this.doorLimit) { this.doorAlerted = true; ev.push(this._ev('DOOR_OPEN', 'warn', t, `Door open for ${Math.floor((t - this.doorSince) / 60)} min.`)); }
      } else {
        if (this.doorAlerted) ev.push(this._ev('DOOR_CLOSED', 'info', t, `Door closed after ${Math.floor((t - this.doorSince) / 60)} min.`));
        this.doorSince = null; this.doorAlerted = false;
      }
      // excursion
      if (temp > this.limit) {
        if (this.excStart === null) this.excStart = t;
        this.aboveS += dt; this.belowS = 0; this.excMax = Math.max(this.excMax, temp);
        const mins = this.aboveS / 60;
        const dutyH = this.onhist.filter((x) => x[1]).length / Math.max(1, this.onhist.length);
        const cycling = dutyH > 0.15 && dutyH < 0.8 && this.starts.length >= 2;
        if (mins >= 30 && cycling && mains && t - this.lastDoorT >= 1800 && !this.flags.suspect) {
          this.flags.suspect = true;
          ev.push(this._ev('SENSOR_SUSPECT', 'warn', t, `Probe says ${fmt(temp, 1)}°C but the compressor is cycling normally, so the fridge's own thermostat disagrees. Check the probe with an ice-water test (should read 0°C) before discarding food.`));
        }
        for (const [lvl, th, msg] of [[1, 30, 'warn'], [2, 60, 'critical'], [3, 120, 'discard']]) {
          if (mins >= th && this.excLevel < lvl) {
            this.excLevel = lvl;
            const txt = { warn: `Above ${fmt(this.limit, 0)}°C for ${ip(mins)} min.`, critical: `Above ${fmt(this.limit, 0)}°C for ${ip(mins)} min. Move food to another unit now.`,
              discard: `Above ${fmt(this.limit, 0)}°C for 2 h+ (max ${fmt(this.excMax, 1)}°C). Food-safety rule: discard or have a supervisor evaluate high-risk food.` }[msg];
            ev.push(this._ev('TEMP_HIGH', msg, t, txt, { minutes_above: Math.round(mins), max_temp: +fmt(this.excMax, 1) }));
          }
        }
      } else if (this.excStart !== null) {
        this.belowS += dt;
        if (this.belowS >= 900) {
          if (this.excLevel) ev.push(this._ev('TEMP_OK', 'info', t, `Back below ${fmt(this.limit, 0)}°C. Excursion lasted ${ip(this.aboveS / 60)} min above the limit, max ${fmt(this.excMax, 1)}°C.`, { minutes_above: Math.round(this.aboveS / 60) }));
          this.excStart = null; this.aboveS = 0; this.excLevel = 0; this.excMax = -1e9; this.flags.suspect = false;
        }
      }
      // compressor
      const slope = this._slope();
      if (on && !this.lastOn) { this.starts.push(t); this.runSince = t; this.offSince = null; }
      if (!on && this.lastOn) { if (this.runSince !== null && t - this.runSince <= 180) this.shortRuns.push(t); this.offSince = t; this.runSince = null; }
      if (!on && this.offSince === null) this.offSince = t;
      this.lastOn = on;
      this.starts = this.starts.filter((s) => s > t - 3600);
      this.onhist.push([t, on]);
      while (this.onhist.length && this.onhist[0][0] < t - 3600) this.onhist.shift();
      const doorQuiet = t - this.lastDoorT >= 900;
      if (on && this.runSince !== null && t - this.runSince >= 2700 && slope > 0.01 && doorQuiet && t - this.notCoolingT >= 12 * 3600) {
        this.notCoolingT = t;
        ev.push(this._ev('NOT_COOLING', 'critical', t, `Compressor has run ${Math.floor((t - this.runSince) / 60)} min but the temperature keeps rising (${fmt(slope, 2)}°C/min). Likely refrigerant leak or a failed fan/valve. Call a technician.`));
      }
      if (mains && !on && this.offSince !== null && t - this.offSince >= 2400 && temp > this.cutIn + 0.5) {
        if (!this.flags.no_comp) { this.flags.no_comp = true; ev.push(this._ev('NO_COMPRESSOR', 'critical', t, `Power is on, it's warm (${fmt(temp, 1)}°C), but the compressor hasn't started for ${Math.floor((t - this.offSince) / 60)} min. Compressor or relay failure likely.`)); }
      } else if (on) this.flags.no_comp = false;
      this.shortRuns = this.shortRuns.filter((s) => s > t - 7200);
      if (this.shortRuns.length >= 4 || this.starts.length > 10) {
        if (!this.flags.short_cycle) { this.flags.short_cycle = true; ev.push(this._ev('SHORT_CYCLING', 'warn', t, `Compressor keeps stopping within 3 minutes of starting (${this.shortRuns.length} times in 2 h). Short-cycling often comes before a compressor failure. Book a service visit.`)); }
      } else if (!this.shortRuns.length && this.starts.length <= 4) this.flags.short_cycle = false;
      // sensor sanity
      if (this.lastTemp !== null && Math.abs(temp - this.lastTemp) > 5 && dt <= 120) ev.push(this._ev('SENSOR_FAULT', 'warn', t, `Impossible jump ${fmt(this.lastTemp, 1)} → ${fmt(temp, 1)}°C. Check the probe cable.`));
      if (this.lastTemp !== null && Math.abs(temp - this.lastTemp) < 0.005) {
        if (this.stuckSince === null) this.stuckSince = t;
        else if (t - this.stuckSince >= 3600 && this.starts.length >= 1 && !this.flags.stuck) { this.flags.stuck = true; ev.push(this._ev('SENSOR_FAULT', 'warn', t, `Reading frozen at ${fmt(temp, 2)}°C for 60 min while the compressor cycles. Probe may be faulty.`)); }
      } else { this.stuckSince = null; this.flags.stuck = false; }
      this.lastTemp = temp;
      // learn thermal time constant
      if (mains && !on && !door && this.offSince !== null && t - this.offSince > 300 && t - this.lastDoorT > 600 && ambient > temp + 3) {
        const sOff = this._slope(Math.max(this.offSince + 60, this.lastDoorT + 60));
        const obs = sOff > 0.003 ? (ambient - temp) / sOff : 0;
        if (obs > 15 && obs < 3000) this.tau = this.tau === null ? obs : 0.95 * this.tau + 0.05 * obs;
      }
      // time to danger
      this.ttdLast = null;
      const noCooling = !mains || (!on && !door && temp > this.cutIn + 1.0 && this.offSince !== null && t - this.offSince > 1200);
      const abnormal = noCooling || (on && this.runSince !== null && t - this.runSince > 1200 && slope > 0.005) ||
        (door && this.doorSince !== null && t - this.doorSince > this.doorLimit / 2);
      const doorSpike = !door && t - this.lastDoorT < 120;
      const ttdT = this.flags.ttd_t === undefined ? -1e9 : this.flags.ttd_t;
      if (abnormal && !doorSpike && temp < this.limit && t - ttdT >= 7200) {
        const m = this.minutesToLimit(temp, ambient, slope, noCooling);
        if (m !== null && m < 90) {
          this.ttdLast = m;
          if (!this.flags.ttd) { this.flags.ttd = true; this.flags.ttd_t = t; ev.push(this._ev('TIME_TO_DANGER', 'warn', t, `Warming about ${fmt((ambient - temp) / this.tauUsed, 2)}°C/min. Will pass ${fmt(this.limit, 0)}°C in about ${ip(m)} min if nothing changes.`, { minutes: Math.round(m) })); }
        }
      }
      if (temp < this.cutIn - 0.3) this.flags.ttd = false;
      return ev;
    }
  }
  const api = { UnitDetector };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.FGDetect = api;
})(typeof window !== 'undefined' ? window : globalThis);
