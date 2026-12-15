"""Export what the browser demo needs: the ONNX model, a compact copy of the trees (for reason codes
and as a second engine to cross-check ONNX), the test-week stream and the rings found that week."""
from __future__ import annotations

import argparse
import json
import os
import shutil

import pandas as pd

from .features import FEATURES
from .graph import mule_scores


def compact_trees(model_json):
    out = []
    for t in model_json["tree_info"]:
        nodes = []

        def walk(n):
            i = len(nodes); nodes.append(None)
            if "leaf_value" in n:
                nodes[i] = [round(n["leaf_value"], 6)]
            else:
                l = walk(n["left_child"]); r = walk(n["right_child"])
                nodes[i] = [n["split_feature"], round(n["threshold"], 6), l, r, round(n["internal_value"], 6), 1 if n.get("default_left", True) else 0]
            return i
        walk(t["tree_structure"])
        out.append(nodes)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data")
    ap.add_argument("--artifacts", default="artifacts")
    ap.add_argument("--out", default="web")
    ap.add_argument("--legit", type=int, default=4500)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    df = pd.read_parquet(os.path.join(a.data, "features.parquet"))
    week = df[(df.day >= 43) & (df.day < 50)]
    ring_accts = set()
    events = [json.loads(l) for l in open(os.path.join(a.data, "events.jsonl"))]
    by_id = {e["tx_id"]: e for e in events}
    edges = [(e["ts"], e["sender"], e["receiver"], float(e["amount"]), bool(e.get("new_payee"))) for e in events if 42 * 86400 <= e["ts"] < 50 * 86400]
    scores, rings = mule_scores(edges)
    for r in rings:
        ring_accts |= set(r["core"])
    keep = week[(week.is_fraud == 1) | week.sender.isin(ring_accts) | week.receiver.isin(ring_accts)]
    legit = week[(week.is_fraud == 0) & ~week.index.isin(keep.index)].sample(a.legit, random_state=7)
    s = pd.concat([keep, legit]).sort_values("ts")
    rows = []
    for r in s.itertuples(index=False):
        e = by_id[r.tx_id]
        rows.append({"id": r.tx_id, "ts": round(r.ts), "from": r.sender, "to": r.receiver, "amt": r.amount,
                     "x": [round(float(getattr(r, f)), 4) for f in FEATURES], "truth": r.kind, "ring": r.ring if isinstance(r.ring, str) else None,
                     "age": e.get("sender_age_band")})
    json.dump(rows, open(os.path.join(a.out, "stream.json"), "w"), separators=(",", ":"))
    ring_out = [{"core": r["core"], "members": r["members"], "cashout": r.get("cashout", []), "score": r["score"], "inflow": r["inflow"]} for r in rings]
    ring_edges = [(s_, r_, round(a_, 2)) for _, s_, r_, a_, _ in edges if (s_ in ring_accts or r_ in ring_accts)]
    json.dump({"rings": ring_out, "edges": ring_edges, "scores": {k: v for k, v in scores.items() if k in ring_accts}},
              open(os.path.join(a.out, "rings.json"), "w"), separators=(",", ":"))
    mj = json.load(open(os.path.join(a.artifacts, "model.json")))
    json.dump({"features": FEATURES, "trees": compact_trees(mj)}, open(os.path.join(a.out, "trees.json"), "w"), separators=(",", ":"))
    shutil.copy(os.path.join(a.artifacts, "model.onnx"), os.path.join(a.out, "model.onnx"))
    for f in ("model_spec.json", "metrics.json"):
        shutil.copy(os.path.join(a.artifacts, f), os.path.join(a.out, f))
    drift = os.path.join("reports", "drift_summary.json")
    if os.path.exists(drift):
        shutil.copy(drift, os.path.join(a.out, "drift_summary.json"))
    print(f"stream: {len(rows)} payments ({int((s.is_fraud == 1).sum())} fraud), rings: {len(rings)}, ring edges: {len(ring_edges)}")
    for f in sorted(os.listdir(a.out)):
        print(f"  {f:22s} {os.path.getsize(os.path.join(a.out, f)) / 1024:8.0f} KB")


if __name__ == "__main__":
    main()
