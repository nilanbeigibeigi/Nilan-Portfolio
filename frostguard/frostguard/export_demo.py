"""Export the live demo's data: a fictional shop's 30-day history scored by the edge + cloud models,
detector events, metrics, and a reading sequence used to prove the JS detector == the Python detector."""
from __future__ import annotations

import json
import os

import joblib
import numpy as np

from .detect import UnitDetector
from .features import FEATURES, add_trends, daily_raw, relative
from .harness import detectors_for
from .twin import KINDS, Fleet

D, H = 86400, 3600
SITE = {"name": "Juniper Street Bakery & Deli (fictional)", "units": [
    ("Walk-in cooler", "walk_in_cooler"), ("Reach-in #1 (sandwich line)", "reach_in_cooler"), ("Reach-in #2 (dairy)", "reach_in_cooler"),
    ("Pastry display case", "display_case"), ("Walk-in freezer", "walk_in_freezer"), ("Chest freezer (ice cream)", "chest_freezer")]}


def history(days=30, seed=2027):
    kinds = [k for _, k in SITE["units"]]
    f = Fleet(kinds, seed=seed)
    f.add_fault(2, "condenser_fouling", 9 * D, days=12)          # dairy reach-in slowly loses efficiency
    f.add_fault(4, "compressor_failure", 24.4 * D, precursor_days=1.6)
    f.add_fault(3, "door_ajar", 13 * D + 15 * H, 50 * 60)        # staff left the display open
    f.add_fault(1, "power_outage", 18 * D + 2 * H, 2.5 * H)
    dets = detectors_for(f)
    edge = json.load(open("artifacts/edge_model.json"))
    cloud = joblib.load("artifacts/cloud_model.joblib")
    per_day = int(D / f.dt)
    raws, daily_T, events = [], [], []
    for d in range(days):
        buf = {k: np.zeros((per_day, f.n)) for k in ("temp", "door", "current", "power")}
        hours, amb = np.zeros(per_day), np.zeros(per_day)
        for k in range(per_day):
            r = f.step()
            for key, src in (("temp", "temp"), ("door", "door"), ("current", "current"), ("power", "power")):
                buf[key][k] = r[src]
            hours[k] = (r["t"] / 3600) % 24; amb[k] = float(np.mean(r["ambient"]))
            a = r["ambient"]
            for u, det in enumerate(dets):
                for e in det.update(r["t"], float(r["temp"][u]), bool(r["door"][u]), float(r["current"][u]), float(a[u]), bool(r["power"][u])):
                    if e["level"] != "info" or e["type"] in ("POWER_RESTORED", "TEMP_OK", "DOOR_CLOSED"):
                        events.append({k: (round(v, 2) if isinstance(v, float) else v) for k, v in e.items()})
        raws.append(daily_raw(buf["temp"], buf["door"].astype(bool), buf["current"], amb, hours, f.limit, mains=buf["power"].astype(bool)))
        daily_T.append({"min": np.round(buf["temp"].min(0), 1).tolist(), "max": np.round(buf["temp"].max(0), 1).tolist(),
                        "duty": np.round(raws[-1]["duty"], 3).tolist()})
    base = {k: np.median(np.stack([raws[d][k] for d in range(5)]), 0) for k in raws[0]}
    rels = [relative(r, base, f.limit) for r in raws]
    out = []
    for d in range(days):
        row = {"day": d, **daily_T[d]}
        if d >= 5:
            feat = add_trends(rels[max(0, d - 4):d + 1])
            import pandas as pd
            X = pd.DataFrame({k: feat[k] for k in cloud["features"]})
            row["cloud_p"] = np.round(cloud["model"].predict_proba(X)[:, 1], 3).tolist()
            z = edge["bias"] + sum(w * feat[k] for w, k in zip(edge["weights"], edge["features"]))
            row["edge_p"] = np.round(1 / (1 + np.exp(-np.clip(z, -30, 30))), 3).tolist()
            row["night_duty_ratio"] = np.round(feat["night_duty_ratio"], 3).tolist()
        out.append(row)
    return {"site": SITE, "limits": f.limit.tolist(), "setpoints": f.setpoint.tolist(), "days": out, "events": events,
            "faults": {"Reach-in #2 (dairy)": "condenser fouling from day 9", "Walk-in freezer": "compressor failure on day 26 (warning signs from day 24)",
                       "Pastry display case": "door left open 50 min on day 13", "Reach-in #1 (sandwich line)": "2.5 h power cut on day 18"},
            "thresholds": {"cloud": cloud["threshold"], "edge": edge["threshold"]}}


def parity_trace(seed=5):
    """Readings for a few units through every fault type, plus the Python detector's events."""
    kinds = ["reach_in_cooler", "reach_in_cooler", "walk_in_freezer", "display_case"]
    f = Fleet(kinds, seed=seed)
    f.add_fault(0, "door_ajar", 1 * D + 10 * H, 70 * 60)
    f.add_fault(1, "power_outage", 1 * D + 14 * H, 3 * H)
    f.add_fault(2, "compressor_failure", 1 * D, precursor_days=1)
    f.add_fault(3, "sensor_drift", 0.5 * D, rate_per_day=3)
    dets = detectors_for(f)
    readings, events = [], []
    for _ in range(int(3 * D / f.dt)):
        r = f.step()
        a = r["ambient"]
        row = []
        for u, det in enumerate(dets):
            x = [r["t"], float(r["temp"][u]), bool(r["door"][u]), float(r["current"][u]), round(float(a[u]), 4), bool(r["power"][u])]
            row.append(x)
            for e in det.update(*x):
                events.append([e["unit"], e["type"], e["level"], e["t"]])
        readings.append(row)
    units = [{"id": f"U{u}", "limit": float(f.limit[u]), "setpoint": float(f.setpoint[u]), "hyst": float(f.hyst[u]), "freezer": bool(f.limit[u] < 0)} for u in range(f.n)]
    return {"units": units, "readings": readings, "events": events}


def main():
    os.makedirs("web", exist_ok=True)
    json.dump(history(), open("web/history.json", "w"), separators=(",", ":"))
    json.dump({"kinds": KINDS}, open("web/kinds.json", "w"))
    m = json.load(open("artifacts/predict_metrics.json"))
    json.dump(m, open("web/predict_metrics.json", "w"))
    json.dump(json.load(open("artifacts/edge_model.json")), open("web/edge_model.json", "w"))
    os.makedirs("tests/fixtures", exist_ok=True)
    json.dump(parity_trace(), open("tests/fixtures/parity_trace.json", "w"), separators=(",", ":"))
    h = json.load(open("web/history.json"))
    for d in h["days"][5:]:
        flags = [SITE["units"][u][0] for u, p in enumerate(d["cloud_p"]) if p >= h["thresholds"]["cloud"]]
        if flags:
            print("day", d["day"], "cloud alert:", flags)
    print(len(h["events"]), "events;", sorted(os.listdir("web")))


if __name__ == "__main__":
    main()
