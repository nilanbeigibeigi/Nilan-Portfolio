"""Cloud ingest: MQTT -> SQLite (TimescaleDB-compatible schema) -> nightly cloud model -> alerts.

  python -m frostguard.ingest --host localhost --db frostguard.db

Devices already run the real-time detectors on the chip (so alarms work offline); the cloud stores
everything, keeps the food-safety log, and adds the stronger nightly failure model.
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import threading
import time

import numpy as np

SCHEMA = """
create table if not exists readings (unit text, t real, temp real, amb real, door int, i real, mains int);
create index if not exists readings_unit_t on readings(unit, t);
create table if not exists events (unit text, t real, type text, level text, msg text, payload text);
create table if not exists daily (unit text, t real, source text, p real, alert int, payload text);
create table if not exists devices (unit text primary key, site text, last_seen real, online int, buffered int);
"""


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.executescript(SCHEMA)
        self.lock = threading.Lock()

    def add(self, site, unit, kind, p):
        with self.lock:
            c = self.db
            if kind == "telemetry":
                c.execute("insert into readings values (?,?,?,?,?,?,?)", (unit, p["t"], p.get("temp"), p.get("amb"), int(bool(p.get("door"))), p.get("i"), int(bool(p.get("mains", True)))))
            elif kind == "event":
                c.execute("insert into events values (?,?,?,?,?,?)", (unit, p["t"], p["type"], p["level"], p["msg"], json.dumps(p)))
            elif kind == "daily":
                c.execute("insert into daily values (?,?,?,?,?,?)", (unit, p["t"], "edge", p.get("p"), int(bool(p.get("alert"))), json.dumps(p)))
            elif kind == "status":
                c.execute("insert or replace into devices values (?,?,?,?,?)", (unit, site, time.time(), int(bool(p.get("online"))), p.get("buffered", 0)))
            if kind != "status":
                c.execute("insert into devices(unit, site, last_seen, online, buffered) values (?,?,?,1,0) "
                          "on conflict(unit) do update set last_seen=excluded.last_seen", (unit, site, time.time()))
            c.commit()

    def q(self, sql, args=()):
        with self.lock:
            return self.db.execute(sql, args).fetchall()


class Notifier:
    """Console always; email (SMTP_*) and SMS (TWILIO_*) when the environment is configured."""

    def __init__(self):
        self.sent = []

    def send(self, unit, level, msg):
        line = f"[{level.upper()}] {unit}: {msg}"
        self.sent.append(line)
        print(line, flush=True)
        if os.environ.get("TWILIO_SID") and level in ("critical", "discard"):      # pragma: no cover - needs account
            import base64
            import urllib.parse
            import urllib.request
            sid, tok = os.environ["TWILIO_SID"], os.environ["TWILIO_TOKEN"]
            body = urllib.parse.urlencode({"From": os.environ["TWILIO_FROM"], "To": os.environ["ALERT_PHONE"], "Body": line[:300]}).encode()
            req = urllib.request.Request(f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json", body)
            req.add_header("Authorization", "Basic " + base64.b64encode(f"{sid}:{tok}".encode()).decode())
            urllib.request.urlopen(req, timeout=10)


def handle(store, notifier, topic, payload):
    parts = topic.split("/")
    if len(parts) != 4 or parts[0] != "frostguard":
        return
    _, site, unit, kind = parts
    try:
        p = json.loads(payload)
    except ValueError:
        return
    store.add(site, unit, kind, p)
    if kind == "event" and p.get("level") in ("warn", "critical", "discard"):
        notifier.send(unit, p["level"], p["msg"])
    if kind == "daily" and p.get("alert"):
        notifier.send(unit, "warn", "Health check: this unit looks like it is developing an equipment fault (risk %.0f%%). Book a refrigeration technician this week." % (100 * p["p"]))


def cloud_daily(store, unit, day_start, limit, model_path="artifacts/cloud_model.joblib", baseline_days=5):
    """Nightly cloud model for one unit on one local day, from stored readings."""
    import joblib
    from .features import add_trends, daily_raw, relative
    m = joblib.load(model_path)
    days = []
    for d in range(-(baseline_days + 5), 1):
        rows = store.q("select t, temp, door, i, amb, mains from readings where unit=? and t>=? and t<? order by t", (unit, day_start + d * 86400, day_start + (d + 1) * 86400))
        if len(rows) < 100:
            continue
        a = np.array(rows, dtype=float)
        hours = (a[:, 0] % 86400) / 3600
        raw = daily_raw(a[:, 1:2], a[:, 2:3].astype(bool), a[:, 3:4], a[:, 4], hours, np.array([limit]), mains=a[:, 5:6].astype(bool))
        days.append(raw)
    if len(days) < baseline_days + 1:
        return None
    base = {k: np.median(np.stack([d[k] for d in days[:baseline_days]]), 0) for k in days[0]}
    rels = [relative(d, base, np.array([limit])) for d in days[baseline_days:]]
    f = add_trends(rels)
    x = np.array([[float(f[k][0]) for k in m["features"]]])
    p = float(m["model"].predict_proba(x)[0, 1])
    store.db.execute("insert into daily values (?,?,?,?,?,?)", (unit, day_start, "cloud", p, int(p >= m["threshold"]), json.dumps({k: float(f[k][0]) for k in m["features"]})))
    store.db.commit()
    return p


def main():  # pragma: no cover - long-running service
    import paho.mqtt.client as mqtt
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="localhost")
    ap.add_argument("--port", type=int, default=1883)
    ap.add_argument("--db", default="frostguard.db")
    a = ap.parse_args()
    store, notifier = Store(a.db), Notifier()
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="frostguard-ingest")
    c.on_connect = lambda cl, u, f, rc, props=None: cl.subscribe("frostguard/#", qos=1)
    c.on_message = lambda cl, u, m: handle(store, notifier, m.topic, m.payload)
    c.connect(a.host, a.port, 60)
    c.loop_forever()


if __name__ == "__main__":
    main()
