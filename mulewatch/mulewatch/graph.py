"""Nightly graph job: find mule rings from the shape of money flows (no labels used).

A mule account looks like this in a payments graph:
  * fan-in   : money arrives from many unrelated people
  * pass-through : most of it leaves again within hours
  * ring     : it is densely connected to other accounts that do the same
We build a directed, amount-weighted graph of the last 7 days, compute per-account signals,
run Louvain community detection, and score each community by how "mule-like" its members are.
The job only sees payments made *before* the night it runs, so the score is safe to use as a feature.
"""
from __future__ import annotations

import bisect
from collections import defaultdict

import networkx as nx

DAY = 86_400.0


def account_signals(edges):
    """edges: iterable of (ts, sender, receiver, amount, new_payee).

    For each internal account:
      new_fan_in  : distinct people who paid it for the FIRST time (strangers sending money)
      quick_pass  : share of incoming money that left again (>= 70% of it) within 12 h
      passthrough : total out / total in
    """
    edges = sorted(edges)
    inflows, outflows = defaultdict(list), defaultdict(list)
    new_senders = defaultdict(set)
    for ts, s, r, a, newp in edges:
        inflows[r].append((ts, a)); outflows[s].append((ts, a))
        if newp:
            new_senders[r].add(s)
    sig = {}
    for acct in set(inflows) | set(outflows):
        if str(acct).startswith("EXT"):
            continue
        ins, outs = inflows.get(acct, []), outflows.get(acct, [])
        tin, tout = sum(a for _, a in ins), sum(a for _, a in outs)
        passed = 0.0
        out_ts = [t for t, _ in outs]
        for t, a in ins:
            lo = bisect.bisect_right(out_ts, t)
            hi = bisect.bisect_right(out_ts, t + 12 * 3600)
            if sum(outs[k][1] for k in range(lo, hi)) >= 0.7 * a:
                passed += a
        sig[acct] = {"new_fan_in": len(new_senders.get(acct, ())), "quick_pass": passed / tin if tin else 0.0,
                     "passthrough": min(tout / tin, 1.5) if tin else 0.0, "inflow": tin}
    return sig


def _local(s):
    if not s:
        return 0.0
    fan = min(s["new_fan_in"] / 3.0, 1.0)
    return round(fan * (0.7 * s["quick_pass"] + 0.3 * min(s["passthrough"], 1.0)), 4)


def mule_scores(edges, min_core=0.35):
    """Return ({account: score 0..1}, rings). No labels are used."""
    edges = list(edges)
    sig = account_signals(edges)
    scores = {a: _local(v) for a, v in sig.items()}
    # Ring graph: links BETWEEN suspicious accounts, plus the external cash-out accounts they share.
    # Victims are left out on purpose: they connect to one mule each and would split the ring apart.
    def keep(x):
        return str(x).startswith("EXT") or scores.get(x, 0) > 0.2
    g = nx.Graph()
    for ts, s, r, a, _ in edges:
        if str(s).startswith("EXT") and str(r).startswith("EXT"):
            continue
        if keep(s) and keep(r):
            w = g.get_edge_data(s, r, {}).get("weight", 0.0)
            g.add_edge(s, r, weight=w + a)
    g.remove_nodes_from([n for n in list(g) if str(n).startswith("EXT") and g.degree(n) < 2])
    rings = []
    if g.number_of_edges():
        groups = []
        for comp in nx.connected_components(g):            # small connected groups are one ring;
            if len(comp) <= 15:                           # Louvain only splits big tangled ones
                groups.append(comp)
            else:
                groups.extend(nx.community.louvain_communities(g.subgraph(comp), weight="weight", seed=1))
        for c in groups:
            core = sorted(m for m in c if not str(m).startswith("EXT") and scores.get(m, 0) >= min_core)
            if len(core) < 2:
                continue
            ring_score = sum(scores[m] for m in core) / len(core)
            rings.append({"members": sorted(m for m in c if not str(m).startswith("EXT")), "cashout": sorted(m for m in c if str(m).startswith("EXT")), "core": core, "score": round(ring_score, 3),
                          "inflow": round(sum(sig[m]["inflow"] for m in core), 2)})
            for m in core:                                       # being part of a mule-like ring raises your score
                scores[m] = round(min(1.0, 0.6 * scores[m] + 0.5 * ring_score), 4)
    rings.sort(key=lambda r: -r["score"])
    return scores, rings


class NightlyGraph:
    """Keeps a 7-day edge window and recomputes scores once per simulated day."""

    def __init__(self, window_days=7):
        self.window = window_days * DAY
        self.edges = []
        self.day = None
        self.scores, self.rings = {}, []

    def maybe_run(self, now):
        d = int(now // DAY)
        if self.day is None:
            self.day = d
        if d != self.day:
            self.day = d
            cutoff = d * DAY - self.window
            self.edges = [e for e in self.edges if e[0] >= cutoff]
            self.scores, self.rings = mule_scores(self.edges)
            return True
        return False

    def add(self, e):
        self.edges.append((e["ts"], e["sender"], e["receiver"], float(e["amount"]), bool(e.get("new_payee"))))
