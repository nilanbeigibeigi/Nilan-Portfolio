# Model card: MuleWatch payment-risk model

**Model:** LightGBM gradient-boosted trees (226 trees, 31 leaves), binary classifier.
**Output:** probability that an instant payment is fraud (scam victim payment, mule pass-through or account takeover), mapped to Allow / Friction / Hold by a cost-optimised policy (friction ≥ 0.01, hold ≥ 0.03).
**Formats:** `artifacts/model.txt` (LightGBM), `model.onnx` (ONNX opset 15), `model.json` (tree dump for the pure-Python scorer).

## Intended use
- A real-time decision aid for a retail bank's instant-payment channel: show a scam warning (friction) or route to review (hold).
- **Not** for closing accounts, denying service or reporting to authorities without human review.
- Demonstration and portfolio project. Trained on synthetic data only.

## Data
- Synthetic "Cedar Coast Credit Union" (fictional), seed 7: 215,882 payments over 60 days, fraud rate ≈ 0.4–0.5%.
- Fraud types: investment, romance, impersonation and fake-invoice scams; mule pass-through; SIM-swap account takeover.
- Legit look-alikes included on purpose: marketplace sellers (fan-in + quick payout), large first-time payments (car, deposit), new student accounts, long busy sessions.
- Splits by **time**: train days 0–34 (126,701 payments), validation 35–42, test 43–49, drift 50–59 (tactics change).

## Features (20)
Payment size and how unusual it is for the sender, 24 h velocity, new payee and how recently it was added, pasted payee details, session length, app switches, new device, phone number changed < 72 h (SIM-swap), night, external receiver, receiving-account age, receiver fan-in and pass-through, graph mule scores (receiver/sender), customer tenure, customer 65+.

## Performance (synthetic, held-out)
| Split | PR-AUC | ROC-AUC | Recall @ 1% FPR | Legit interrupted |
|---|---:|---:|---:|---:|
| Test (days 43–49) | 0.906 | 0.994 | 0.938 | 0.66% |
| Drift (days 50–59) | 0.748 | 0.976 | 0.805 | 0.65% |

Graph-feature effect (bootstrap 95% CI, 300 resamples): PR-AUC +0.024 to +0.074; dollar effect −$34,989 to +$7,696 (inconclusive).

## Monitoring
`monitor.py` computes PSI on fraud-payment features and an Evidently data-drift report. It recommends retraining when PR-AUC drops by > 0.05 or ≥ 3 features shift (PSI > 0.25). In the drift window it flagged receiving-account age, tenure, amount, session length and amount-vs-usual, which matches the simulated tactic change.

## Fairness and ethics
- **Age (65+)** is used as a context signal because impersonation scams target older customers. This can raise friction rates for older customers. A real deployment must measure friction and hold rates by age band, and either justify the difference or remove the feature. The policy should only ever *add protection* (a warning), never deny service.
- No protected attributes beyond age band are used. Device, phone-change and location-type signals can be proxies, so review them too.
- Every flagged payment carries human-readable reasons. Customers must be able to get a held payment reviewed quickly.

## Limits
- Synthetic data is cleaner than reality, and real-world metrics will be much lower.
- Labels arrive late in practice (fraud reports take days or weeks), so the drift monitor would rely on proxy signals and partial labels.
- Friction and hold effectiveness (40% / 90%) are assumptions and must be measured in an A/B test.
- Adversaries adapt. Retraining cadence and feature freshness matter more than any single model.
