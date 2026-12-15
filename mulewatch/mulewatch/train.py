"""Train, evaluate honestly, explain, export and track the MuleWatch model.

Splits are by TIME (never random: that leaks the future):
  train  days 0–34 · validation 35–42 (early stopping + threshold choice) · test 43–49 · drift 50–59
"""
from __future__ import annotations

import argparse
import json
import os
import time

os.environ.setdefault("MLFLOW_DISABLE_TELEMETRY", "true")
os.environ.setdefault("DO_NOT_TRACK", "true")
os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score, roc_curve

from .features import FEATURES
from .policy import DEFAULT_COSTS, optimise, total_cost

REASONS = {
    "log_amount": "Large payment", "amount_vs_usual": "Much bigger than this customer usually sends",
    "sender_tx_24h": "Many payments in 24 h", "sender_amount_24h_log": "High total sent today",
    "new_payee": "First payment to this person", "payee_added_min_ago": "Payee added minutes ago",
    "pasted_payee": "Payee details pasted (often dictated by a scammer)", "session_minutes": "Unusually long session",
    "app_switches": "Switching apps mid-payment (on a call or chat)", "new_device": "New device",
    "phone_changed_recently": "Phone number changed in the last 72 h (SIM swap)", "night": "Night-time payment",
    "external_receiver": "Money leaving the bank", "receiver_age_days_log": "Receiving account is very new",
    "receiver_senders_24h": "Receiver got money from many people today", "receiver_passthrough_24h": "Receiver passes money straight on",
    "receiver_graph_score": "Receiver looks like part of a mule ring", "sender_graph_score": "Sender looks like a mule paying out",
    "sender_tenure_years": "Customer tenure", "sender_65_plus": "Customer is 65+ (targeted by impersonation scams)",
}
PARAMS = dict(objective="binary", learning_rate=0.05, num_leaves=31, min_child_samples=40, feature_fraction=0.85,
              bagging_fraction=0.8, bagging_freq=1, lambda_l2=1.0, scale_pos_weight=15, verbose=-1, seed=42)


def recall_at_fpr(y, p, fpr_target):
    fpr, tpr, _ = roc_curve(y, p)
    return float(np.interp(fpr_target, fpr, tpr))


def evaluate(y, p, amounts, kinds, t_f, t_h):
    from .policy import decide
    dec = np.array([decide(x, t_f, t_h) for x in p])
    flagged = dec != "allow"
    by_kind = {}
    for k in sorted(set(kinds)):
        m = (kinds == k)
        if k != "legit":
            by_kind[k] = {"n": int(m.sum()), "caught": round(float(flagged[m].mean()), 3), "held": round(float((dec[m] == "hold").mean()), 3)}
    legit = kinds == "legit"
    fraud_amt = float(amounts[y == 1].sum())
    cost = float(total_cost(p, y, amounts, t_f, t_h))
    return {"pr_auc": round(float(average_precision_score(y, p)), 4), "roc_auc": round(float(roc_auc_score(y, p)), 4),
            "recall_at_0.5pct_fpr": round(recall_at_fpr(y, p, 0.005), 3), "recall_at_1pct_fpr": round(recall_at_fpr(y, p, 0.01), 3),
            "legit_friction_rate": round(float((dec[legit] == "friction").mean()), 4), "legit_hold_rate": round(float((dec[legit] == "hold").mean()), 4),
            "fraud_amount": round(fraud_amt, 2), "cost_with_model": round(cost, 2), "cost_without_model": round(fraud_amt, 2),
            "money_saved": round(fraud_amt - cost, 2), "by_kind": by_kind}


def rules_baseline(df):
    """What a typical hand-written rule does: new payee AND > 3x usual amount -> hold."""
    return ((df["new_payee"] == 1) & (df["amount_vs_usual"] > 3)).astype(float).values * 0.95


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data")
    ap.add_argument("--out", default="artifacts")
    ap.add_argument("--mlflow", default="mlflow")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    df = pd.read_parquet(os.path.join(a.data, "features.parquet"))
    tr, va, te, dr = (df[df.day < 35], df[(df.day >= 35) & (df.day < 43)], df[(df.day >= 43) & (df.day < 50)], df[df.day >= 50])
    t0 = time.time()
    dtr = lgb.Dataset(tr[FEATURES], tr.is_fraud, feature_name=FEATURES)
    dva = lgb.Dataset(va[FEATURES], va.is_fraud, reference=dtr)
    model = lgb.train(PARAMS, dtr, num_boost_round=600, valid_sets=[dva], callbacks=[lgb.early_stopping(50, verbose=False)])
    pva, pte, pdr = (model.predict(x[FEATURES], num_iteration=model.best_iteration) for x in (va, te, dr))
    pol = optimise(pva, va.is_fraud.values, va.amount.values)
    tf, th = pol["t_friction"], pol["t_hold"]
    res = {
        "trained_in_s": round(time.time() - t0, 1), "best_iteration": model.best_iteration, "thresholds": {"friction": tf, "hold": th},
        "rows": {"train": len(tr), "valid": len(va), "test": len(te), "drift": len(dr)},
        "fraud_rate_train": round(float(tr.is_fraud.mean()), 5),
        "test": evaluate(te.is_fraud.values, pte, te.amount.values, te.kind.values, tf, th),
        "drift": evaluate(dr.is_fraud.values, pdr, dr.amount.values, dr.kind.values, tf, th),
    }
    # ablation: does the graph job earn its keep?
    no_graph = [f for f in FEATURES if "graph" not in f]
    m2 = lgb.train(PARAMS, lgb.Dataset(tr[no_graph], tr.is_fraud), num_boost_round=600,
                   valid_sets=[lgb.Dataset(va[no_graph], va.is_fraud)], callbacks=[lgb.early_stopping(50, verbose=False)])
    p2 = m2.predict(te[no_graph], num_iteration=m2.best_iteration)
    pol2 = optimise(m2.predict(va[no_graph], num_iteration=m2.best_iteration), va.is_fraud.values, va.amount.values)
    res["ablation_without_graph_test"] = evaluate(te.is_fraud.values, p2, te.amount.values, te.kind.values, pol2["t_friction"], pol2["t_hold"])
    # bootstrap: is the graph's effect real or noise? (resample the test week 300 times)
    rng = np.random.default_rng(0)
    yv, av = te.is_fraud.values, te.amount.values
    diffs_pr, diffs_cost = [], []
    for _ in range(300):
        idx = rng.integers(0, len(te), len(te))
        if yv[idx].sum() < 5:
            continue
        diffs_pr.append(average_precision_score(yv[idx], pte[idx]) - average_precision_score(yv[idx], p2[idx]))
        diffs_cost.append(total_cost(p2[idx], yv[idx], av[idx], pol2["t_friction"], pol2["t_hold"]) - total_cost(pte[idx], yv[idx], av[idx], tf, th))
    q = lambda v: [round(float(np.percentile(v, 2.5)), 4), round(float(np.percentile(v, 97.5)), 4)]
    res["graph_effect_bootstrap_95ci"] = {"pr_auc_gain": q(diffs_pr), "dollars_saved": q(diffs_cost)}
    rb = rules_baseline(te)
    res["rules_baseline_test"] = evaluate(te.is_fraud.values, rb, te.amount.values, te.kind.values, 0.5, 0.9)
    # explanations: LightGBM's built-in TreeSHAP
    contrib = model.predict(te[FEATURES], num_iteration=model.best_iteration, pred_contrib=True)[:, :-1]
    imp = pd.Series(np.abs(contrib).mean(0), index=FEATURES).sort_values(ascending=False)
    res["global_importance"] = {k: round(float(v), 4) for k, v in imp.items()}

    # ---- exports ----
    model.save_model(os.path.join(a.out, "model.txt"), num_iteration=model.best_iteration)
    json.dump(model.dump_model(num_iteration=model.best_iteration), open(os.path.join(a.out, "model.json"), "w"))
    from onnxmltools import convert_lightgbm
    from onnxmltools.convert.common.data_types import FloatTensorType
    onx = convert_lightgbm(model, initial_types=[("features", FloatTensorType([None, len(FEATURES)]))], zipmap=False, target_opset=15)
    open(os.path.join(a.out, "model.onnx"), "wb").write(onx.SerializeToString())
    import onnxruntime as ort
    sess = ort.InferenceSession(os.path.join(a.out, "model.onnx"))
    x = te[FEATURES].values.astype(np.float32)
    p_onnx = sess.run([sess.get_outputs()[1].name], {"features": x})[0][:, 1]
    res["onnx_max_abs_diff"] = float(np.max(np.abs(p_onnx - pte)))      # float32 inputs: tiny differences expected
    from .policy import decide as _d
    res["onnx_decision_agreement"] = float(np.mean([_d(x, tf, th) == _d(y, tf, th) for x, y in zip(p_onnx, pte)]))
    from .tree_eval import TreeModel
    tm = TreeModel(os.path.join(a.out, "model.json"))
    sample = te.sample(500, random_state=1)
    res["pure_python_max_abs_diff"] = float(max(abs(tm.predict(list(r)) - p) for r, p in zip(sample[FEATURES].values.tolist(), model.predict(sample[FEATURES], num_iteration=model.best_iteration))))
    spec = {"features": FEATURES, "reasons": REASONS, "thresholds": {"friction": tf, "hold": th}, "costs": DEFAULT_COSTS,
            "onnx_input": "features", "onnx_output": "probabilities[:,1]"}
    json.dump(spec, open(os.path.join(a.out, "model_spec.json"), "w"), indent=1)
    json.dump(res, open(os.path.join(a.out, "metrics.json"), "w"), indent=1)

    # ---- MLflow tracking (local file store; `mlflow ui` to browse) ----
    try:
        import mlflow
        mlflow.set_tracking_uri("sqlite:///" + os.path.abspath(a.mlflow + ".db"))
        mlflow.set_experiment("mulewatch")
        with mlflow.start_run(run_name=f"lgbm-{time.strftime('%Y%m%d-%H%M')}"):
            mlflow.log_params({k: v for k, v in PARAMS.items() if k != "verbose"})
            mlflow.log_params({"t_friction": tf, "t_hold": th, "best_iteration": model.best_iteration})
            for split in ("test", "drift"):
                for k, v in res[split].items():
                    if isinstance(v, (int, float)):
                        mlflow.log_metric(f"{split}_{k.replace('.', '_').replace('%', 'pct')}", v)
            for f in ("model.onnx", "model_spec.json", "metrics.json"):
                mlflow.log_artifact(os.path.join(a.out, f))
        res["mlflow"] = "logged"
    except Exception as e:  # tracking must never break training
        res["mlflow"] = f"skipped: {e}"
    print(json.dumps({k: res[k] for k in ("thresholds", "onnx_max_abs_diff", "onnx_decision_agreement", "pure_python_max_abs_diff", "mlflow")}, indent=1))
    for s in ("test", "drift", "ablation_without_graph_test", "rules_baseline_test"):
        print(s, {k: v for k, v in res[s].items() if k != "by_kind"})
        print("   ", res[s]["by_kind"])
    print("graph effect 95% CI:", res["graph_effect_bootstrap_95ci"])
    print("top features:", list(res["global_importance"])[:8])


if __name__ == "__main__":
    main()
