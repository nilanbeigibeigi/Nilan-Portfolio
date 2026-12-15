"""Replay the event stream through the SAME online feature engine the live consumer uses,
running the graph job every simulated midnight. Output: one feature row per payment."""
from __future__ import annotations

import argparse
import json
import os
import time

import pandas as pd

from .features import FEATURES, FeatureEngine
from .graph import NightlyGraph


def replay(events):
    eng, graph = FeatureEngine(), NightlyGraph()
    rows = []
    for e in events:
        if graph.maybe_run(e["ts"]):
            eng.graph_scores = graph.scores
        f = eng.process(e)
        graph.add(e)
        rows.append([e["tx_id"], e["ts"], e["sender"], e["receiver"], e["amount"], e["label"], e["kind"], e["ring"]] + f)
    cols = ["tx_id", "ts", "sender", "receiver", "amount", "label", "kind", "ring"] + FEATURES
    df = pd.DataFrame(rows, columns=cols)
    df["day"] = (df["ts"] // 86_400).astype(int)
    df["is_fraud"] = (df["label"] > 0).astype(int)
    return df, graph


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data")
    a = ap.parse_args()
    t = time.time()
    events = [json.loads(l) for l in open(os.path.join(a.data, "events.jsonl"))]
    df, graph = replay(events)
    df.to_parquet(os.path.join(a.data, "features.parquet"), index=False)
    print(f"{len(df)} rows, {df.is_fraud.sum()} fraud, {time.time() - t:.1f}s; rings found last night: {len(graph.rings)}")


if __name__ == "__main__":
    main()
