/* Browser port of frostguard/twin.py (same equations and parameters), one object per unit. */
(function (root) {
  'use strict';
  const KINDS = {
    walk_in_cooler: [2.5, 2.0, 240, 0.20, 45, 4.0, 6.5, 0.0], reach_in_cooler: [3.0, 2.0, 150, 0.30, 35, 4.0, 3.2, 0.0],
    display_case: [3.0, 2.0, 90, 0.50, 30, 4.0, 4.0, 1.0], walk_in_freezer: [-20.0, 2.5, 300, 0.34, 40, -12.0, 8.0, 0.0],
    chest_freezer: [-19.0, 2.5, 420, 0.25, 30, -12.0, 2.4, 0.0],
  };
  const DOOR_RATE = { walk_in_cooler: 8, reach_in_cooler: 12, display_case: 15, walk_in_freezer: 5, chest_freezer: 4 };
  function rng(seed) { return () => { seed |= 0; seed = (seed + 0x6D2B79F5) | 0; let t = Math.imul(seed ^ (seed >>> 15), 1 | seed); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }
  const gauss = (r) => { let u = 0, v = 0; while (!u) u = r(); v = r(); return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v); };
  const ambient = (t) => { const h = (t / 3600) % 24; return 21 + 3 * Math.max(0, Math.sin(((h - 7) / 14) * Math.PI)); };

  class Unit {
    constructor(name, kind, seed) {
      const p = KINDS[kind], r = rng(seed);
      this.r = r; this.name = name; this.kind = kind;
      const j = (s) => 1 + gauss(r) * s;
      [this.setpoint, this.hyst] = [p[0], p[1]];
      this.tauLeak = p[2] * j(0.08); this.cap0 = p[3] * j(0.06); this.tauDoor = p[4] * j(0.1);
      this.limit = p[5]; this.iNom = p[6] * j(0.05); this.ambOff = p[7]; this.doorRate = DOOR_RATE[kind];
      this.T = this.setpoint + gauss(r) * 0.3; this.comp = false; this.offSince = -1e9; this.doorUntil = 0;
      this.faults = []; this.freezer = this.limit < 0;
    }
    addFault(kind, start, opts = {}) { this.faults.push(Object.assign({ kind, start }, opts)); }
    clearFaults() { this.faults = []; }
    step(t, dt) {
      let cap = this.cap0, eff = 1, power = true, offset = 0, precursor = false;
      for (const f of this.faults) {
        if (t < f.start) continue;
        if (f.kind === 'refrigerant_leak') cap *= 1 - 0.75 * Math.min(1, (t - f.start) / (f.days * 86400));
        else if (f.kind === 'condenser_fouling') eff *= 1 - 0.55 * Math.min(1, (t - f.start) / (f.days * 86400));
        else if (f.kind === 'compressor_failure') { if (t >= f.start + f.precursorDays * 86400) cap = 0; else precursor = true; }
        else if (f.kind === 'power_outage' && t < f.start + f.duration) power = false;
        else if (f.kind === 'door_ajar' && t < f.start + f.duration) this.doorUntil = Math.max(this.doorUntil, t + dt);
        else if (f.kind === 'sensor_drift') offset += f.rate * (t - f.start) / 86400;
      }
      const amb = ambient(t) + this.ambOff, r = this.r;
      const h = (t / 3600) % 24, business = h >= 7 && h < 21;
      if (r() < this.doorRate * (dt / 3600) * (business ? 1 : 0.05)) this.doorUntil = Math.max(this.doorUntil, t + 4 + r() * 26);
      const door = t < this.doorUntil;
      if (this.T > this.setpoint + this.hyst / 2 && t - this.offSince >= 180) this.comp = true;
      else if (this.T < this.setpoint - this.hyst / 2) this.comp = false;
      if (precursor && this.comp && r() < 0.07) this.comp = false;
      const wasOn = this._prev || false;
      if (!power) this.comp = false;
      const doorFrac = door ? Math.min(1, Math.max(0, (this.doorUntil - t) / dt)) : 0;
      const dT = (amb - this.T) / this.tauLeak + doorFrac * (amb - this.T) / this.tauDoor - (this.comp ? cap * eff : 0);
      this.T += dT * (dt / 60);
      let i = (this.comp ? this.iNom * (1 + 0.8 * (1 - eff)) : 0) + (power ? 0.3 : 0);
      if (precursor && this.comp) i *= 1.4 + r() * 0.8;
      i = Math.max(0, i + (power ? gauss(r) * 0.05 : 0));
      if (wasOn && !this.comp) this.offSince = t;
      this._prev = this.comp;
      return { t, temp: Math.round((this.T + offset + gauss(r) * 0.08) * 100) / 100, trueTemp: this.T, door, current: Math.round(i * 100) / 100, comp: this.comp, power, ambient: amb };
    }
  }
  const api = { Unit, KINDS, ambient };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.FGTwin = api;
})(typeof window !== 'undefined' ? window : globalThis);
