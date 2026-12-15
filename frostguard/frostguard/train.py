"""Train the "equipment failure within 7 days" model and evaluate it the way a maintenance manager would.

Train/validate on fleet A (split by UNIT, so no fridge appears in both), test on fleet B: a completely
different simulated fleet (other seed), so nothing about the test units was seen in training.

Operational metrics, not just AUC:
  failures caught      share of failing units that got >= 1 alert in the 7 days before failure
  lead time            days between the first alert and the failure (more = time to book a technician)
  false alarms         alerts on healthy unit-days, expressed per unit per month
"""
from __future__ import annotations

import argparse
import json
import os

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.preprocessing import StandardScaler

from .features import FEATURES

EDGE = ["duty_ratio", "night_duty_ratio", "current_ratio", "run_len_ratio", "starts_ratio", "p95_margin"]


def ops_metrics(df, p, threshold):
    d = df.assign(p=p, alert=p >= threshold)
    fail_units = d[np.isfinite(d.onset)].groupby("unit")
    caught, leads = 0, []
    for u, g in fail_units:
        w = g[(g.days_to_onset >= 1) & (g.days_to_onset <= 7)]
        hit = w[w.alert]
        if len(hit):
            caught += 1
            leads.append(float(hit.days_to_onset.max()))
    n_fail = fail_units.ngroups
    healthy = d[d.fault_active == 0]                         # no equipment fault at all: any alert here is a false alarm
    fa_per_unit_month = healthy.alert.sum() / max(1, len(healthy)) * 30
    degrading = d[(d.fault_active == 1) & ~((d.days_to_onset >= 1) & (d.days_to_onset <= 7))]
    early = degrading.groupby("unit").alert.any().mean() if len(degrading) else 0.0
    return {"failures": n_fail, "caught": caught, "catch_rate": round(caught / max(1, n_fail), 3),
            "median_lead_days": float(np.median(leads)) if leads else 0.0,
            "false_alarms_per_unit_month": round(float(fa_per_unit_month), 3),
            "degrading_units_flagged_early": round(float(early), 3)}


def pick_threshold(df, p, max_fa=0.25):
    """Highest catch rate with at most `max_fa` false alarms per healthy unit per month (about 1 every 4 months)."""
    best = None
    for t in np.linspace(0.05, 0.95, 91):
        m = ops_metrics(df, p, t)
        if m["false_alarms_per_unit_month"] <= max_fa and (best is None or m["catch_rate"] > best[1]["catch_rate"]):
            best = (float(t), m)
    return best or (0.5, ops_metrics(df, p, 0.5))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--train", default="data/fleet_days.parquet")
    ap.add_argument("--test", default="data/fleet_days_holdout.parquet")
    ap.add_argument("--out", default="artifacts")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    A, B = pd.read_parquet(a.train), pd.read_parquet(a.test)
    units = A.unit.unique()
    rng = np.random.default_rng(0)
    val_units = set(rng.choice(units, int(0.3 * len(units)), replace=False))
    tr, va = A[~A.unit.isin(val_units)], A[A.unit.isin(val_units)]
    res = {"rows": {"train": len(tr), "valid": len(va), "test_fleet": len(B)}, "positives_train": int(tr.y.sum())}

    models = {}
    # 1) logistic regression on 6 edge features (small enough for the ESP32)
    sc = StandardScaler().fit(tr[EDGE])
    lr = LogisticRegression(C=1.0, class_weight="balanced", max_iter=2000).fit(sc.transform(tr[EDGE]), tr.y)
    models["edge_logistic"] = (lambda X: lr.predict_proba(sc.transform(X[EDGE]))[:, 1])
    # 2) gradient boosting on all features (cloud)
    gb = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.06, max_leaf_nodes=15, l2_regularization=1.0,
                                        class_weight="balanced", random_state=0).fit(tr[FEATURES], tr.y)
    models["cloud_gbm"] = (lambda X: gb.predict_proba(X[FEATURES])[:, 1])
    # 3) the rule a technician might set: night duty 30% above normal
    models["rule_night_duty_+30pct"] = (lambda X: (X["night_duty_ratio"] > 1.3).astype(float).values * 0.99)

    for name, f in models.items():
        pva, pte = f(va), f(B)
        t, mva = pick_threshold(va, pva) if "rule" not in name else (0.5, ops_metrics(va, pva, 0.5))
        res[name] = {"threshold": round(t, 2), "valid": mva, "test_fleet": ops_metrics(B, pte, t),
                     "test_pr_auc": round(float(average_precision_score(B.y, pte)), 3),
                     "test_roc_auc": round(float(roc_auc_score(B.y, pte)), 3)}
        by = {}
        pB = pte >= t
        for k, g in B.assign(alert=pB).groupby("fault"):
            if k == "none":
                continue
            fu = g[np.isfinite(g.onset)]
            caught = fu[(fu.days_to_onset <= 7) & fu.alert].unit.nunique()
            by[k] = f"{caught}/{fu.unit.nunique()}"
        res[name]["test_caught_by_fault"] = by

    # export the edge model (weights for MicroPython firmware + browser)
    w = lr.coef_[0] / sc.scale_
    b = float(lr.intercept_[0] - np.sum(lr.coef_[0] * sc.mean_ / sc.scale_))
    edge = {"features": EDGE, "weights": [round(float(x), 6) for x in w], "bias": round(b, 6),
            "threshold": res["edge_logistic"]["threshold"],
            "note": "p = 1 / (1 + exp(-(bias + sum(w_i * x_i)))) on raw (unscaled) relative features"}
    json.dump(edge, open(os.path.join(a.out, "edge_model.json"), "w"), indent=1)
    # sanity: exported formula == sklearn
    z = B[EDGE].values @ np.array(edge["weights"]) + edge["bias"]
    res["edge_export_max_diff"] = float(np.max(np.abs(1 / (1 + np.exp(-z)) - models["edge_logistic"](B))))
    import joblib
    joblib.dump({"model": gb, "features": FEATURES, "threshold": res["cloud_gbm"]["threshold"]}, os.path.join(a.out, "cloud_model.joblib"))
    json.dump(res, open(os.path.join(a.out, "predict_metrics.json"), "w"), indent=1)
    for k in ("edge_logistic", "cloud_gbm", "rule_night_duty_+30pct"):
        r = res[k]
        print(f"{k:24s} thr {r['threshold']:.2f} | test PR-AUC {r['test_pr_auc']} | {r['test_fleet']} | {r['test_caught_by_fault']}")
    print("edge export diff", res["edge_export_max_diff"])


if __name__ == "__main__":
    main()
