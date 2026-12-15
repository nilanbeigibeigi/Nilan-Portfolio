import json
import os
import random

import lightgbm as lgb
import numpy as np
import pytest

from mulewatch.features import FEATURES, FeatureEngine
from mulewatch.graph import mule_scores
from mulewatch.policy import decide, event_cost, optimise
from mulewatch.simulate import simulate
from mulewatch.stream import MemoryBroker, Pipeline, Scorer, run_consumer, run_producer
from mulewatch.tree_eval import TreeModel

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ART = os.path.join(ROOT, "artifacts")
needs_model = pytest.mark.skipif(not os.path.exists(os.path.join(ART, "model.json")), reason="train first")


@pytest.fixture(scope="module")
def small():
    ev, meta = simulate(n_customers=400, days=20, seed=3, drift_day=15)
    return ev, meta


def test_simulator_is_deterministic():
    a, _ = simulate(n_customers=200, days=10, seed=11)
    b, _ = simulate(n_customers=200, days=10, seed=11)
    assert [e["tx_id"] for e in a] == [e["tx_id"] for e in b] and a[-1]["amount"] == b[-1]["amount"]


def test_simulator_has_every_kind(small):
    kinds = {e["kind"] for e in small[0]}
    assert {"legit", "mule_passthrough", "account_takeover"} <= kinds and any(k.startswith("scam_") for k in kinds)


def test_no_future_leakage(small):
    """Features of event i must not change when later events exist."""
    ev = small[0][:3000]
    e1 = FeatureEngine(); full = [e1.process(e) for e in ev]
    e2 = FeatureEngine(); part = [e2.process(e) for e in ev[:1500]]
    assert full[:1500] == part


def test_features_have_fixed_width(small):
    eng = FeatureEngine()
    assert all(len(eng.process(e)) == len(FEATURES) for e in small[0][:500])


def test_graph_finds_a_planted_ring():
    rng = random.Random(0); edges = []; t = 0.0
    ring = ["M1", "M2", "M3", "M4"]
    for i in range(20):                                   # strangers pay mules, mules pass it on fast
        m = ring[i % 4]; t += 600
        edges.append((t, f"V{i}", m, 900.0, True))
        edges.append((t + 1800, m, ring[(i + 1) % 4] if i % 3 else "EXT-X", 800.0, True))
    for i in range(300):                                  # normal friends paying each other
        a, b = f"C{rng.randrange(40)}", f"C{rng.randrange(40)}"
        if a != b:
            edges.append((t + i * 50, a, b, rng.uniform(10, 200), False))
    scores, rings = mule_scores(edges)
    assert rings and set(ring) <= set(rings[0]["core"]) | set(rings[0]["members"])
    assert min(scores[m] for m in ring) > max(scores.get(f"C{i}", 0) for i in range(40))


def test_policy_costs_and_optimiser():
    assert decide(0.9, 0.2, 0.6) == "hold" and decide(0.3, 0.2, 0.6) == "friction" and decide(0.1, 0.2, 0.6) == "allow"
    assert event_cost("allow", True, 1000) == 1000 and event_cost("hold", False, 1000) == 12
    p = np.r_[np.full(990, 0.01), np.full(10, 0.95)]; y = np.r_[np.zeros(990), np.ones(10)]; amt = np.full(1000, 2000.0)
    best = optimise(p, y, amt)
    assert best["t_hold"] <= 0.95 and best["cost"] < 10 * 2000


@needs_model
def test_pure_python_matches_lightgbm():
    booster = lgb.Booster(model_file=os.path.join(ART, "model.txt"))
    tm = TreeModel(os.path.join(ART, "model.json"))
    X = np.random.default_rng(0).random((200, len(FEATURES))) * [10, 20, 5, 9, 1, 999, 1, 30, 8, 1, 1, 1, 1, 9, 6, 1.5, 1, 1, 15, 1]
    assert np.allclose(booster.predict(X), [tm.predict(list(x)) for x in X], atol=1e-9)


@needs_model
def test_onnx_matches_lightgbm():
    ort = pytest.importorskip("onnxruntime")
    booster = lgb.Booster(model_file=os.path.join(ART, "model.txt"))
    sess = ort.InferenceSession(os.path.join(ART, "model.onnx"))
    X = (np.random.default_rng(1).random((200, len(FEATURES))) * 5).astype(np.float32)
    p = sess.run([sess.get_outputs()[1].name], {"features": X})[0][:, 1]
    assert np.max(np.abs(p - booster.predict(X))) < 1e-3     # float32 vs float64


@needs_model
def test_stream_end_to_end_is_fast(small):
    b = MemoryBroker()
    n = run_producer(b, small[0][:5000])
    pipe = Pipeline(Scorer())
    got, counts = run_consumer(b, pipe, expect=n)
    assert got == n == sum(counts.values())
    assert pipe.stats()["p99_ms"] < 50
    d = b.poll("decisions")
    assert set(d) >= {"tx_id", "p_fraud", "decision", "reasons"}


@needs_model
def test_reasons_explain_held_payments():
    pd = pytest.importorskip("pandas")
    df = pd.read_parquet(os.path.join(ROOT, "data", "features.parquet")).query("is_fraud == 1").head(200)
    sc = Scorer(prefer_onnx=False)
    held = [r for r in df[FEATURES].values.tolist() if sc.score(r) > 0.5]
    assert len(held) > 50                                  # most known fraud scores high
    assert all(len(sc.reasons(r)) >= 1 for r in held)     # and every flagged payment gets a reason
