# MuleWatch

**Real-time scam-payment and money-mule detection for instant payments.**
Live demo (the model runs in your browser): https://nilanbeigibeigi.github.io/Nilan-Portfolio/mulewatch/

Instant payments settle in seconds, and AI has turned scams into an industry. In an *authorized push payment* scam, the victim is coached into sending the money themselves, so password and login checks don't help. Industry estimates put detection of these scams at only 20–40% (Thomson Reuters, *State of Fraud 2026*), and Canada records more than $500M a year in scam losses. Fraud teams now say the winners will be the institutions that can "spot a customer paying under someone else's direction, not just verify who logged in."

MuleWatch does that in real time, and it also follows the money to the **mule accounts** that receive and launder it.

## What it does

1. **Simulates a fictional bank.** An agent-based simulation of 5,000 customers, scam crews (investment, romance, impersonation, fake invoice), 27 mule rings, SIM-swap account takeovers, plus *legit look-alikes* (marketplace sellers, car purchases, new student accounts) so the problem isn't too easy. In week 8 the crews change tactics.
2. **Streams every payment** through Kafka / Redpanda. A consumer computes features, scores the payment, decides **Allow / Friction / Hold**, attaches reason codes and publishes to a `decisions` topic. p99 scoring latency is **0.2 ms** (ONNX Runtime) or 0.8 ms (pure Python).
3. **Finds mule rings** with a nightly graph job that uses **no labels**. It looks for money arriving from *strangers* (first-time payers) and ≥ 70% of it leaving again within 12 hours. Connected groups of such accounts (Louvain for large tangles) become rings, and the ring score becomes a model feature.
4. **Decides by cost, not accuracy.** Thresholds are chosen on a validation week to minimise expected loss. A missed scam costs the amount, interrupting a real customer costs $1.50, and a review costs $12. "Friction" is a scam warning shown to the customer (assumed to stop 40%); "Hold" stops 90%.
5. **Watches for drift.** PSI per feature plus an Evidently report. When tactics change, the monitor exits with code 2, which triggers retraining in CI.

## Results (held-out data, synthetic)

| | PR-AUC | Recall @ 1% false alarms | Real customers interrupted | Money saved |
|---|---:|---:|---:|---:|
| **MuleWatch**, test week (days 43–49) | **0.906** | **94%** | 0.66% | $155,765 of $198,949 |
| Without graph features | 0.861 | 87% | 0.84% | $162,579 |
| Typical rule ("new payee + 3× usual → hold") | 0.065 | 25% | 1.64% | $97,568 |
| MuleWatch **after scammers adapt** (days 50–59) | 0.748 | 81% | 0.65% | $95,706 of $121,524 |

- **Graph features: bootstrap 95% CI.** PR-AUC gain is +0.024 to +0.074, a real improvement. The dollar effect is −$34,989 to +$7,696 and *includes zero*: one week of ~200 frauds can't prove the money effect. Rather than pick the flattering number, I report both. A bank would settle it by running the two models side by side in shadow mode.
- **Drift.** PR-AUC drops from 0.906 to 0.748 when crews switch to older bought accounts, smaller split payments and less obvious coaching. The monitor flags exactly those features (PSI > 0.25) and recommends retraining.
- **Three engines, one answer.** LightGBM, ONNX and a pure-Python tree walker agree. The pure-Python engine matches LightGBM to 1e-17, and ONNX makes the same decision on 99.996% of payments (float32 rounding). The browser cross-checks ONNX against a JS engine on load.

## Architecture

```
simulate.py ─► events ─► Kafka/Redpanda "payments" ─► stream.py consumer ─────────────► "decisions"
                               │                       ├─ features.py  (online, same code as training)
                               │                       ├─ graph.py     (nightly ring job → feature)
                               │                       ├─ ONNX Runtime / tree_eval.py (score + reasons)
                               │                       └─ policy.py    (cost-optimal Allow/Friction/Hold)
build_dataset.py (replays the same feature code) ─► train.py (LightGBM, time split, bootstrap, MLflow, ONNX)
                                                     └─► monitor.py (PSI + Evidently → retrain signal)
export_web.py ─► web/ (ONNX Runtime Web + d3 live demo)
```

## Run it

```bash
pip install -r requirements.txt
python -m mulewatch.simulate          # 215k payments, 60 days, ~3 s
python -m mulewatch.build_dataset     # online features + nightly graph, ~11 s
python -m mulewatch.train             # LightGBM + ablation + bootstrap + ONNX + MLflow (sqlite)
python -m mulewatch.monitor           # drift check (exit 2 = retrain)
pytest -q                             # 10 tests, incl. "no feature sees the future"
python -m mulewatch.stream demo --broker memory     # full pipeline in one process
mlflow ui --backend-store-uri sqlite:///mlflow.db   # browse experiments

# real streaming with Redpanda (Kafka API) + console at http://localhost:8080
docker compose up --build
```

**Tested against a real Kafka broker:** the producer and consumer were run against Apache Kafka 3.9 in KRaft mode. Redpanda speaks the same protocol.

## Files

| Path | What |
|---|---|
| `mulewatch/simulate.py` | Agent-based fictional bank with scam crews, mule rings, ATO, legit look-alikes, drift |
| `mulewatch/features.py` | 20 online features; one implementation for training and serving |
| `mulewatch/graph.py` | Unsupervised mule-ring detection (NetworkX) |
| `mulewatch/train.py` | Time-split training, cost-based thresholds, ablation, bootstrap CIs, SHAP, ONNX, MLflow |
| `mulewatch/policy.py` | Expected-cost decision policy |
| `mulewatch/monitor.py` | PSI + Evidently drift report, retrain signal |
| `mulewatch/stream.py` | Kafka/Redpanda or in-memory producer and consumer, latency stats |
| `mulewatch/tree_eval.py` | Zero-dependency scorer + reason codes |
| `artifacts/` | Trained model (LightGBM, ONNX, JSON), thresholds, metrics |
| `web/`, `index.html` | Live demo |
| `docker-compose.yml`, `Dockerfile` | Redpanda + console + producer + consumer (+ MLflow UI profile) |
| `ci/mulewatch-ci.yml` | GitHub Actions: weekly re-simulate → train → quality gate → tests → drift check. To turn it on, move it to the repo's `.github/workflows/` folder. |
| `MODEL_CARD.md` | Intended use, data, metrics, limits, fairness notes |

## Honest limits

All data is synthetic, and real fraud is rarer, messier and adversarial, so expect much lower real-world numbers. Labels arrive late in real life (victims report days later), while here they are immediate. The friction and hold effectiveness rates are assumptions to be measured with an A/B test. See `MODEL_CARD.md`.

Built by **Nilan Beigi** · Python · LightGBM · NetworkX · Kafka/Redpanda · ONNX · MLflow · Evidently · d3
