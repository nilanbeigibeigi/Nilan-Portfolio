"""Decision policy: turn a fraud probability into Allow / Friction / Hold, choosing the two
thresholds that minimise expected cost, not maximise accuracy.

Costs (editable; defaults are illustrative):
  legit payment  · friction  $1.50  (customer answers "Did someone ask you to send this?")
                 · hold      $12    (analyst review + annoyed customer)
  fraud payment  · allow     the full amount is lost
                 · friction  stops 40% of scams (the warning works sometimes)
                 · hold      stops 90% (+ $12 review)
"""
from __future__ import annotations

DEFAULT_COSTS = {"friction_legit": 1.5, "hold_legit": 12.0, "review": 12.0, "friction_stop": 0.40, "hold_stop": 0.90}


def decide(p: float, t_friction: float, t_hold: float) -> str:
    if p >= t_hold:
        return "hold"
    if p >= t_friction:
        return "friction"
    return "allow"


def event_cost(decision: str, is_fraud: bool, amount: float, c=DEFAULT_COSTS) -> float:
    if not is_fraud:
        return {"allow": 0.0, "friction": c["friction_legit"], "hold": c["hold_legit"]}[decision]
    if decision == "allow":
        return amount
    if decision == "friction":
        return amount * (1 - c["friction_stop"])
    return amount * (1 - c["hold_stop"]) + c["review"]


def total_cost(probs, y, amounts, t_f, t_h, c=DEFAULT_COSTS):
    return sum(event_cost(decide(p, t_f, t_h), bool(t), a, c) for p, t, a in zip(probs, y, amounts))


def optimise(probs, y, amounts, c=DEFAULT_COSTS):
    """Grid search over threshold pairs (t_friction < t_hold)."""
    grid = [0.01, 0.02, 0.03, 0.05, 0.08, 0.1, 0.15, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]
    best = None
    import numpy as np
    p, yy, aa = np.asarray(probs), np.asarray(y).astype(bool), np.asarray(amounts)
    for i, tf in enumerate(grid):
        for th in grid[i:]:
            hold = p >= th
            fr = (p >= tf) & ~hold
            al = ~(hold | fr)
            cost = (c["friction_legit"] * (fr & ~yy).sum() + c["hold_legit"] * (hold & ~yy).sum()
                    + aa[al & yy].sum() + (aa[fr & yy] * (1 - c["friction_stop"])).sum()
                    + (aa[hold & yy] * (1 - c["hold_stop"])).sum() + c["review"] * (hold & yy).sum())
            if best is None or cost < best[0]:
                best = (float(cost), tf, th)
    return {"cost": best[0], "t_friction": best[1], "t_hold": best[2]}
