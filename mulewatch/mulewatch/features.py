"""Online feature engine: ONE implementation used for training (replaying history) and for live
scoring (Kafka consumer). Features for an event are computed from state *before* the event is
applied, so training never sees the future (no train/serve skew, no label leakage).

Pure Python + standard library, so the consumer runs anywhere.
"""
from __future__ import annotations

import bisect
import math
from collections import defaultdict, deque

DAY = 86_400.0
HOUR = 3_600.0

FEATURES = [
    "log_amount",                # size of the payment
    "amount_vs_usual",           # amount / sender's median of last 50 payments
    "sender_tx_24h",             # how many payments the sender made in the last 24 h
    "sender_amount_24h_log",     # how much they sent in the last 24 h
    "new_payee",                 # first time paying this recipient
    "payee_added_min_ago",       # minutes since the payee was added (999 if old payee)
    "pasted_payee",              # payee details pasted, not typed (coaching sign)
    "session_minutes",           # length of the banking session
    "app_switches",              # switching away mid-payment (someone on the phone / chat)
    "new_device",                # device never seen for this sender
    "phone_changed_recently",    # phone number changed < 72 h ago (SIM-swap sign)
    "night",                     # 00:00–05:59
    "external_receiver",         # leaves the bank (exchange, other bank)
    "receiver_age_days_log",     # how new the receiving account is
    "receiver_senders_24h",      # distinct people who paid this receiver in 24 h (fan-in)
    "receiver_passthrough_24h",  # receiver's outflow / inflow in 24 h (money passing straight through)
    "receiver_graph_score",      # mule score of the receiver from the nightly graph job
    "sender_graph_score",        # mule score of the sender (mules paying out)
    "sender_tenure_years",
    "sender_65_plus",
]


class FeatureEngine:
    def __init__(self, graph_scores: dict | None = None):
        self.sent = defaultdict(lambda: deque())          # sender -> deque[(ts, amount)] last 24 h
        self.amounts = defaultdict(lambda: deque(maxlen=50))
        self.devices = defaultdict(set)
        self.recv_in = defaultdict(lambda: deque())        # receiver -> deque[(ts, sender, amount)] 24 h
        self.out = defaultdict(lambda: deque())            # account -> deque[(ts, amount)] outflows 24 h
        self.graph_scores = graph_scores or {}

    @staticmethod
    def _trim(dq, now, window):
        while dq and dq[0][0] < now - window:
            dq.popleft()

    def features(self, e: dict) -> list[float]:
        now, s, r, amt = e["ts"], e["sender"], e["receiver"], float(e["amount"])
        self._trim(self.sent[s], now, DAY)
        self._trim(self.recv_in[r], now, DAY)
        self._trim(self.out[r], now, DAY)
        hist = self.amounts[s]
        usual = sorted(hist)[len(hist) // 2] if hist else amt
        in_amt = sum(x[2] for x in self.recv_in[r])
        out_amt = sum(x[1] for x in self.out[r])
        hour = int((now % DAY) // HOUR)
        rage = e.get("receiver_age_days")
        pc = e.get("phone_changed_hours_ago")
        pam = e.get("payee_added_min_ago")
        return [
            math.log1p(amt),
            amt / max(usual, 1.0),
            float(len(self.sent[s])),
            math.log1p(sum(x[1] for x in self.sent[s])),
            1.0 if e.get("new_payee") else 0.0,
            float(pam) if (e.get("new_payee") and pam is not None) else 999.0,
            1.0 if e.get("pasted_payee") else 0.0,
            float(e.get("session_seconds", 0)) / 60.0,
            float(e.get("app_switches", 0)),
            0.0 if (not self.devices[s] or e.get("device") in self.devices[s]) else 1.0,
            1.0 if (pc is not None and pc < 72) else 0.0,
            1.0 if hour < 6 else 0.0,
            1.0 if str(r).startswith("EXT") else 0.0,
            math.log1p(rage) if rage is not None else math.log1p(9999),
            float(len({x[1] for x in self.recv_in[r]})),
            (out_amt / in_amt) if in_amt > 0 else 0.0,
            float(self.graph_scores.get(r, 0.0)),
            float(self.graph_scores.get(s, 0.0)),
            float(e.get("sender_tenure_days", 0)) / 365.0,
            1.0 if e.get("sender_age_band") == "65+" else 0.0,
        ]

    def update(self, e: dict) -> None:
        now, s, r, amt = e["ts"], e["sender"], e["receiver"], float(e["amount"])
        self.sent[s].append((now, amt))
        self.amounts[s].append(amt)
        self.devices[s].add(e.get("device"))
        self.recv_in[r].append((now, s, amt))
        self.out[s].append((now, amt))

    def process(self, e: dict) -> list[float]:
        f = self.features(e)
        self.update(e)
        return f
