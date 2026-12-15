"""Agent-based simulator for a FICTIONAL bank ("Cedar Coast Credit Union") and its instant payments.

Everything is synthetic: customers, accounts, scam crews and mule rings are generated from a seed.
It produces the event stream the rest of MuleWatch consumes.

Agents
  customers   pay rent, bills, friends and shops on their own rhythm (amount, hour, payee habits)
  scam crews  run investment, romance, impersonation ("your bank / CRA") and invoice scams.
              A victim is *coached*: long session, payee details pasted, app switching,
              often a brand-new payee, sometimes several payments.
  mule rings  3–8 accounts (new accounts + recruited real customers) receive victims' money and
              pass 80–95% on within hours to other mules or an external crypto off-ramp
  ATO         account takeover after a SIM swap: new device + phone number changed hours ago

Drift: from day 50 crews switch tactics (aged "bought" mule accounts, smaller split payments,
less obvious coaching). The monitoring step should notice.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
from dataclasses import dataclass, field

DAY = 86_400
SCAM_TYPES = ["investment", "romance", "impersonation", "invoice"]


@dataclass
class Customer:
    acct: str
    age_band: str
    tenure_days: int
    base_amount: float
    active_hour: int
    payees: list = field(default_factory=list)
    device: str = ""
    rate: float = 1.0          # payments per day
    is_mule: bool = False


def _pick_hour(rng, center):
    return int(min(23, max(6, rng.gauss(center, 2.5))))


def simulate(n_customers=5000, days=60, seed=7, drift_day=50):
    rng = random.Random(seed)
    accts = [f"CC{100000 + i}" for i in range(n_customers)]
    customers = []
    for a in accts:
        age = rng.choices(["18-29", "30-44", "45-64", "65+"], [0.22, 0.30, 0.31, 0.17])[0]
        customers.append(Customer(
            acct=a, age_band=age, tenure_days=int(rng.uniform(30, 6000)),
            base_amount=math.exp(rng.gauss(4.2, 0.7)), active_hour=rng.choice([9, 12, 18, 20]),
            device=f"D{rng.randrange(10**8)}", rate=rng.uniform(0.15, 1.2)))
    by_acct = {c.acct: c for c in customers}
    for c in customers:                                   # social graph: each has 3–12 regular payees
        c.payees = rng.sample(accts, rng.randint(3, 12))
        if c.acct in c.payees:
            c.payees.remove(c.acct)

    # ---- mule rings ----
    rings = []
    new_id = n_customers
    for r in range(max(3, n_customers // 180)):
        size = rng.randint(3, 8)
        members = []
        for _ in range(size):
            if rng.random() < 0.55:                          # freshly opened account
                acct = f"CC{100000 + new_id}"; new_id += 1
                opened_day = rng.uniform(-20, 40)
                c = Customer(acct=acct, age_band=rng.choice(["18-29", "18-29", "30-44"]), tenure_days=0,
                             base_amount=80, active_hour=rng.choice([1, 2, 22, 23, 14]), device=f"D{rng.randrange(10**8)}",
                             rate=0.05, is_mule=True)
                c.opened_day = opened_day
                customers.append(c); by_acct[acct] = c
            else:                                            # recruited existing customer ("money job")
                c = rng.choice([x for x in customers[:n_customers] if not x.is_mule])
                c.is_mule = True; c.opened_day = -c.tenure_days
            members.append(c.acct)
        rings.append({"ring": f"R{r:02d}", "members": members, "start_day": rng.uniform(0, days - 6),
                      "aged": rng.random() < 0.15, "offramp": f"EXT-XCHG-{rng.randrange(1000, 9999)}"})
    for c in customers:
        if not hasattr(c, "opened_day"):
            c.opened_day = -c.tenure_days

    # marketplace sellers: get paid by strangers, then quickly pay their supplier (legit fan-in + pass-through)
    pool_ok = [x for x in customers[:n_customers] if not x.is_mule]
    sellers = [c.acct for c in rng.sample(pool_ok, min(150, len(pool_ok) // 30))]
    seller_supplier = {a: (rng.choice(accts) if rng.random() < 0.5 else f"EXT-SUPPLIER-{rng.randrange(100, 999)}") for a in sellers}
    # new students / newcomers: brand-new accounts that receive money from family
    students = []
    for _ in range(max(5, n_customers // 20)):
        acct = f"CC{100000 + new_id}"; new_id += 1
        c = Customer(acct=acct, age_band="18-29", tenure_days=0, base_amount=60, active_hour=21, device=f"D{rng.randrange(10**8)}", rate=0.3)
        c.opened_day = rng.uniform(-10, days - 5)
        customers.append(c); by_acct[acct] = c; students.append(c)

    events = []
    tid = 0

    def emit(**kw):
        nonlocal tid
        tid += 1
        kw["tx_id"] = f"T{tid:07d}"
        events.append(kw)

    def acct_age_days(acct, t):
        c = by_acct.get(acct)
        return None if c is None else max(0.0, t / DAY - c.opened_day)

    # ---- normal activity ----
    for c in customers[:n_customers]:
        t = rng.uniform(0, DAY / max(c.rate, 0.05))
        while t < days * DAY:
            day = int(t // DAY)
            hour = _pick_hour(rng, c.active_hour)
            ts = day * DAY + hour * 3600 + rng.uniform(0, 3600)
            big_new = rng.random() < 0.012                    # legit: car from a private seller, rent deposit, contractor
            new_payee = big_new or rng.random() < 0.06
            if new_payee:
                pool = sellers if (sellers and rng.random() < 0.35) else accts
                payee = rng.choice(pool) if rng.random() < 0.8 else f"EXT-BILL-{rng.randrange(1, 400)}"
            else:
                payee = rng.choice(c.payees)
            amt = c.base_amount * math.exp(rng.gauss(0, 0.6)) * (6 if rng.random() < 0.03 else 1)
            if big_new:
                amt *= rng.uniform(6, 35)
            busy = rng.random() < 0.06                        # legit: long session, checking other apps
            emit(ts=ts, sender=c.acct, receiver=payee, amount=round(amt, 2), channel=rng.choice(["mobile", "mobile", "web"]),
                 device=c.device if rng.random() > 0.015 else f"D{rng.randrange(10**8)}",
                 session_seconds=round(rng.lognormvariate(5.4 if (busy or big_new) else 4.0, 0.5)),
                 pasted_payee=rng.random() < (0.5 if big_new else 0.25 if new_payee else 0.03),
                 app_switches=rng.randint(2, 6) if busy else rng.choice([0, 0, 0, 1, 1, 2]), new_payee=new_payee,
                 payee_added_min_ago=round(rng.uniform(0.5, 30), 1) if new_payee else None,
                 phone_changed_hours_ago=None, label=0, kind="legit", ring=None)
            t += rng.expovariate(c.rate) * DAY

    # sellers forward part of what they receive to their supplier within hours
    seller_set = set(sellers)
    for e in [x for x in events if x["receiver"] in seller_set]:
        if rng.random() < 0.6:
            sd = by_acct[e["receiver"]]
            emit(ts=e["ts"] + rng.uniform(1800, 10 * 3600), sender=sd.acct, receiver=seller_supplier[sd.acct],
                 amount=round(e["amount"] * rng.uniform(0.6, 0.9), 2), channel="web", device=sd.device,
                 session_seconds=round(rng.lognormvariate(4.0, 0.5)), pasted_payee=False, app_switches=0, new_payee=False,
                 payee_added_min_ago=None, phone_changed_hours_ago=None, label=0, kind="legit", ring=None)
    for st in students:
        family = rng.sample(accts, rng.randint(1, 3))
        for k in range(rng.randint(2, 6)):
            ts = (st.opened_day + rng.uniform(0.2, 20)) * DAY
            if 0 < ts < days * DAY:
                f = by_acct[rng.choice(family)]
                emit(ts=ts, sender=f.acct, receiver=st.acct, amount=round(rng.uniform(150, 1500), 2), channel="mobile", device=f.device,
                     session_seconds=round(rng.lognormvariate(4.3, 0.5)), pasted_payee=rng.random() < 0.3, app_switches=rng.randint(0, 2),
                     new_payee=k == 0, payee_added_min_ago=round(rng.uniform(1, 60), 1), phone_changed_hours_ago=None, label=0, kind="legit", ring=None)
                if rng.random() < 0.5:   # pays rent/tuition quickly
                    emit(ts=ts + rng.uniform(3600, 30 * 3600), sender=st.acct, receiver=f"EXT-BILL-{rng.randrange(1, 400)}", amount=round(rng.uniform(100, 1200), 2),
                         channel="mobile", device=st.device, session_seconds=round(rng.lognormvariate(4.0, 0.5)), pasted_payee=False, app_switches=0,
                         new_payee=rng.random() < 0.3, payee_added_min_ago=round(rng.uniform(1, 60), 1), phone_changed_hours_ago=None, label=0, kind="legit", ring=None)

    # ---- scams: victim → mule ring → pass-through → off-ramp ----
    victims_pool = [c for c in customers[:n_customers] if not c.is_mule]
    for ring in rings:
        start = ring["start_day"] * DAY
        n_victims = rng.randint(4, 14)
        for _ in range(n_victims):
            v = rng.choice(victims_pool)
            stype = rng.choices(SCAM_TYPES, [0.35, 0.2, 0.3, 0.15])[0]
            t0 = start + rng.uniform(0, 6 * DAY)
            drifted = t0 / DAY >= drift_day
            n_pay = rng.choice([1, 1, 2, 3]) if not drifted else rng.choice([2, 3, 4])
            for k in range(n_pay):
                ts = t0 + k * rng.uniform(600, 2 * DAY)
                if ts >= days * DAY:
                    break
                mule = rng.choice(ring["members"])
                amt = v.base_amount * math.exp(rng.uniform(math.log(1.5), math.log(40))) * (1.6 if stype == "investment" else 1)
                if drifted:
                    amt *= rng.uniform(0.25, 0.45)                       # split into smaller payments
                coached = rng.random() < (0.7 if not drifted else 0.35)
                emit(ts=ts, sender=v.acct, receiver=mule, amount=round(amt, 2), channel="mobile",
                     device=v.device, session_seconds=round(rng.lognormvariate(6.1 if coached else 4.6, 0.4)),
                     pasted_payee=rng.random() < (0.85 if coached else 0.35), app_switches=rng.randint(3, 9) if coached else rng.randint(0, 3),
                     new_payee=(k == 0 and rng.random() < 0.85) or rng.random() < 0.3, payee_added_min_ago=round(rng.uniform(0.3, 6) if coached else rng.uniform(2, 240), 1),
                     phone_changed_hours_ago=None, label=1, kind=f"scam_{stype}", ring=ring["ring"])
                # mule passes it on fast
                hop = by_acct[mule]
                remaining = amt * rng.uniform(0.5, 0.95)
                ts2 = ts + rng.uniform(900, 20 * 3600) * (2 if drifted else 1)
                nxt = rng.choice(ring["members"] + [ring["offramp"]] * 2)
                if nxt == mule:
                    nxt = ring["offramp"]
                if ts2 < days * DAY and rng.random() < 0.9:
                    emit(ts=ts2, sender=mule, receiver=nxt, amount=round(remaining, 2), channel=rng.choice(["mobile", "web"]),
                         device=hop.device, session_seconds=round(rng.lognormvariate(3.6, 0.4)), pasted_payee=rng.random() < 0.6,
                         app_switches=rng.randint(0, 2), new_payee=rng.random() < 0.4, payee_added_min_ago=round(rng.uniform(1, 600), 1),
                         phone_changed_hours_ago=None, label=2, kind="mule_passthrough", ring=ring["ring"])
        if ring["aged"] or ring["start_day"] >= drift_day:
            for m in ring["members"]:            # bought / aged accounts look older after drift
                by_acct[m].opened_day = min(by_acct[m].opened_day, -rng.uniform(200, 900))

    # ---- account takeover after SIM swap ----
    for _ in range(max(3, n_customers // 70)):
        v = rng.choice(victims_pool)
        ts = rng.uniform(1, days - 0.1) * DAY
        dev = f"D{rng.randrange(10**8)}" if rng.random() < 0.85 else v.device
        sim = rng.random() < 0.65
        for k in range(rng.randint(1, 3)):
            emit(ts=ts + k * rng.uniform(120, 1800), sender=v.acct, receiver=f"EXT-XCHG-{rng.randrange(1000, 9999)}",
                 amount=round(v.base_amount * rng.uniform(8, 30), 2), channel="mobile", device=dev,
                 session_seconds=round(rng.lognormvariate(3.3, 0.4)), pasted_payee=True, app_switches=0, new_payee=True,
                 payee_added_min_ago=round(rng.uniform(0.2, 3), 1), phone_changed_hours_ago=round(rng.uniform(0.5, 30), 1) if sim else None,
                 label=3, kind="account_takeover", ring=None)

    events = [e for e in events if e["ts"] < days * DAY]
    events.sort(key=lambda e: e["ts"])
    for e in events:
        e["receiver_age_days"] = None if e["receiver"].startswith("EXT") else round(acct_age_days(e["receiver"], e["ts"]), 1)
        c = by_acct[e["sender"]]
        e["sender_age_band"] = c.age_band
        e["sender_tenure_days"] = round(max(0.0, e["ts"] / DAY - c.opened_day), 1)
        e["ts"] = round(e["ts"], 1)
    meta = {"bank": "Cedar Coast Credit Union (fictional)", "customers": n_customers, "days": days, "seed": seed,
            "drift_day": drift_day, "rings": [{k: v for k, v in r.items()} for r in rings],
            "mules": sorted({m for r in rings for m in r["members"]})}
    return events, meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--customers", type=int, default=5000)
    ap.add_argument("--days", type=int, default=60)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", default="data")
    a = ap.parse_args()
    ev, meta = simulate(a.customers, a.days, a.seed)
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "events.jsonl"), "w") as f:
        for e in ev:
            f.write(json.dumps(e) + "\n")
    json.dump(meta, open(os.path.join(a.out, "meta.json"), "w"), indent=1)
    from collections import Counter
    print(len(ev), "events", Counter(e["kind"] for e in ev).most_common())


if __name__ == "__main__":
    main()
