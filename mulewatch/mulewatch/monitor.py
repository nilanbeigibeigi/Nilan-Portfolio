"""Drift monitoring: did the scammers change tactics?

Compares the last stable week (reference, days 43–49) with the newest data (current, days 50–59):
  1. Evidently data-drift report (HTML) on every model feature
  2. Our own Population Stability Index (PSI) per feature, so the alarm is explainable
  3. Performance on labelled outcomes as they arrive (fraud reports lag in real life)
Writes reports/drift_report.html and reports/drift_summary.json; exits non-zero if retraining is needed,
so a scheduler / CI job can trigger it.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score

from .features import FEATURES


def psi(ref, cur, bins=10):
    ref, cur = np.asarray(ref, float), np.asarray(cur, float)
    qs = np.unique(np.quantile(ref, np.linspace(0, 1, bins + 1)))
    if len(qs) < 3:                                            # (near-)binary feature: compare rates
        r, c = (ref > qs[0]).mean(), (cur > qs[0]).mean()
        r, c = np.clip([r, 1 - r], 1e-4, 1), np.clip([c, 1 - c], 1e-4, 1)
        return float(np.sum((c - r) * np.log(c / r)))
    r = np.histogram(np.clip(ref, qs[0], qs[-1]), qs)[0] / len(ref)
    c = np.histogram(np.clip(cur, qs[0], qs[-1]), qs)[0] / len(cur)
    r, c = np.clip(r, 1e-4, 1), np.clip(c, 1e-4, 1)
    return float(np.sum((c - r) * np.log(c / r)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data")
    ap.add_argument("--artifacts", default="artifacts")
    ap.add_argument("--out", default="reports")
    ap.add_argument("--pr_auc_drop", type=float, default=0.05, help="retrain if PR-AUC falls by more than this")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    df = pd.read_parquet(os.path.join(a.data, "features.parquet"))
    ref, cur = df[(df.day >= 43) & (df.day < 50)], df[df.day >= 50]
    model = lgb.Booster(model_file=os.path.join(a.artifacts, "model.txt"))

    # drift where it matters: among payments the fraud team actually looks at (new payee or flagged)
    fraud_ref, fraud_cur = ref[ref.is_fraud == 1], cur[cur.is_fraud == 1]
    per_feature = []
    for f in FEATURES:
        per_feature.append({"feature": f, "psi_all": round(psi(ref[f], cur[f]), 4),
                            "psi_fraud": round(psi(fraud_ref[f], fraud_cur[f]), 4) if len(fraud_cur) > 10 else None,
                            "fraud_mean_ref": round(float(fraud_ref[f].mean()), 3), "fraud_mean_cur": round(float(fraud_cur[f].mean()), 3)})
    per_feature.sort(key=lambda r: -(r["psi_fraud"] or 0))
    pr_ref = average_precision_score(ref.is_fraud, model.predict(ref[FEATURES]))
    pr_cur = average_precision_score(cur.is_fraud, model.predict(cur[FEATURES]))
    moved = [r for r in per_feature if (r["psi_fraud"] or 0) > 0.25]
    retrain = (pr_ref - pr_cur) > a.pr_auc_drop or len(moved) >= 3
    summary = {"reference_days": "43-49", "current_days": "50-59", "pr_auc_reference": round(pr_ref, 4), "pr_auc_current": round(pr_cur, 4),
               "pr_auc_drop": round(pr_ref - pr_cur, 4), "fraud_features_shifted": [r["feature"] for r in moved],
               "verdict": "RETRAIN: scam tactics changed" if retrain else "OK: no meaningful drift", "per_feature": per_feature}

    # Evidently HTML report (fraud payments only: that is where tactics shift)
    try:
        from evidently import Report
        from evidently.presets import DataDriftPreset
        snap = Report([DataDriftPreset()]).run(reference_data=fraud_ref[FEATURES], current_data=fraud_cur[FEATURES])
        snap.save_html(os.path.join(a.out, "drift_report.html"))
        summary["evidently_report"] = "reports/drift_report.html"
    except Exception as e:
        summary["evidently_report"] = f"skipped: {e}"
    json.dump(summary, open(os.path.join(a.out, "drift_summary.json"), "w"), indent=1)
    print(json.dumps({k: v for k, v in summary.items() if k != "per_feature"}, indent=1))
    for r in per_feature[:6]:
        print("  ", r)
    sys.exit(2 if retrain else 0)


if __name__ == "__main__":
    main()
