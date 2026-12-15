"""Simulate a large fictional fleet and produce one row per unit-day with features + labels.

Label = 1 if an EQUIPMENT failure (leak, fouling, compressor) makes the unit spend >= 60 min above its
limit within the next 3 days. Door, power and sensor problems are distractors, not equipment failures.
Baseline = the unit's first 5 days (commissioning period, assumed healthy).
"""
from __future__ import annotations

import argparse
import os
import time

import numpy as np
import pandas as pd

from .features import FEATURES, add_trends, daily_raw, relative
from .twin import KINDS, Fleet

D = 86400


def simulate(n_units=400, days=50, seed=11):
    rng = np.random.default_rng(seed)
    kinds = list(rng.choice(list(KINDS), n_units, p=[0.15, 0.3, 0.2, 0.15, 0.2]))
    f = Fleet(kinds, seed=seed)
    fault = np.array(["none"] * n_units, dtype=object)
    fault_start = np.full(n_units, np.inf)
    for u in range(n_units):
        r = rng.random()
        if r < 0.32:
            kind = rng.choice(["refrigerant_leak", "condenser_fouling", "compressor_failure"], p=[0.4, 0.35, 0.25])
            start = rng.uniform(8, 40) * D
            params = {"refrigerant_leak": {"days": rng.uniform(4, 12)}, "condenser_fouling": {"days": rng.uniform(10, 25)},
                      "compressor_failure": {"precursor_days": rng.uniform(1, 2.5)}}[kind]
            f.add_fault(u, kind, start, **params)
            fault[u] = kind
            fault_start[u] = start / D
        if rng.random() < 0.15:
            f.add_fault(u, "door_ajar", rng.uniform(6, days - 1) * D, rng.uniform(15, 90) * 60)
        if rng.random() < 0.12:
            f.add_fault(u, "power_outage", rng.uniform(6, days - 1) * D, rng.uniform(1, 4) * 3600)
        if rng.random() < 0.05:
            f.add_fault(u, "sensor_drift", rng.uniform(6, days - 5) * D, rate_per_day=rng.uniform(0.5, 3))
    per_day = int(D / f.dt)
    raws, longest_equip = [], []
    t0 = time.time()
    for d in range(days):
        buf = {k: np.zeros((per_day, n_units)) for k in ("temp", "door", "current", "power")}
        hours = np.zeros(per_day); amb = np.zeros(per_day)
        run_above = np.zeros(n_units); longest = np.zeros(n_units)
        for k in range(per_day):
            r = f.step()
            buf["temp"][k], buf["door"][k], buf["current"][k], buf["power"][k] = r["temp"], r["door"], r["current"], r["power"]
            hours[k] = (r["t"] / 3600) % 24; amb[k] = float(np.mean(r["ambient"]))
            st = f.fault_state()
            equip = st["leak"] | st["fouling"] | st["compressor"]
            # a real failure = one CONTINUOUS stretch above the limit (true temperature) while an equipment fault is active
            run_above = np.where((r["true_temp"] > f.limit) & equip & r["power"], run_above + f.dt / 60, 0.0)
            longest = np.maximum(longest, run_above)
        raw = daily_raw(buf["temp"], buf["door"].astype(bool), buf["current"], amb, hours, f.limit, mains=buf["power"].astype(bool))
        raws.append(raw)
        longest_equip.append(longest)
    print(f"simulated {n_units} units x {days} days in {time.time() - t0:.0f}s")
    base = {k: np.median(np.stack([raws[d][k] for d in range(5)]), 0) for k in raws[0]}
    rows = []
    onset = np.full(n_units, np.inf)
    for d in range(days):
        onset = np.where((longest_equip[d] >= 30) & ~np.isfinite(onset), d, onset)
    rels = [relative(raws[d], base, f.limit) for d in range(days)]
    for d in range(5, days):
        rel = add_trends(rels[max(0, d - 4):d + 1])
        for u in range(n_units):
            if d >= onset[u]:
                continue                                              # already failed: not a prediction target
            rows.append({"unit": u, "kind": kinds[u], "day": d, "fault": fault[u], "onset": onset[u],
                         "y": int(d + 1 <= onset[u] <= d + 7), "days_to_onset": onset[u] - d,
                         "fault_active": int(d + 1 > fault_start[u]), "fault_start": fault_start[u],
                         **{k: float(rel[k][u]) for k in FEATURES}, **{"raw_" + k: float(raws[d][k][u]) for k in raws[d]}})
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--units", type=int, default=400)
    ap.add_argument("--days", type=int, default=50)
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--out", default="data/fleet_days.parquet")
    a = ap.parse_args()
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    df = simulate(a.units, a.days, a.seed)
    df.to_parquet(a.out, index=False)
    print(len(df), "unit-days,", int(df.y.sum()), "positive;", df.groupby("fault").onset.apply(lambda s: np.isfinite(s).mean()).round(2).to_dict())


if __name__ == "__main__":
    main()
