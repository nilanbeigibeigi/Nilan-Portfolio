"""Run N simulated ESP32 devices (the REAL firmware code, fake sensors driven by the digital twin)
against an MQTT broker.

  python -m frostguard.broker                      # terminal 1: a local MQTT broker (or use Mosquitto)
  python -m frostguard.ingest --port 1883          # terminal 2: cloud ingest + alerts
  python -m frostguard.device_sim --speed 600      # terminal 3: 6 fridges at 10 simulated minutes per second
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "firmware"))

from .export_demo import SITE  # noqa: E402
from .twin import Fleet  # noqa: E402


class PahoAsUmqtt:
    """The firmware's umqtt.simple API on top of paho-mqtt."""

    def __init__(self, cfg, host, port):
        import paho.mqtt.client as mqtt
        self.c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=cfg.UNIT_ID)
        self.host, self.port = host, port

    def set_callback(self, cb):
        self.c.on_message = lambda cl, u, m: cb(m.topic.encode(), m.payload)

    def connect(self):
        self.c.connect(self.host, self.port)
        self.c.loop_start()

    def subscribe(self, t):
        self.c.subscribe(t.decode())

    def check_msg(self):
        pass

    def publish(self, topic, msg, retain=False):
        self.c.publish(topic.decode(), msg, qos=1, retain=retain)


class TwinHW:
    def __init__(self, unit):
        self.u, self.rec, self.alarm_state = unit, None, False

    def read(self):
        r, u = self.rec, self.u
        return {"temp": float(r["temp"][u]), "ambient": float(r["ambient"][u]), "door": bool(r["door"][u]),
                "current": float(r["current"][u]), "mains": bool(r["power"][u])}

    def alarm(self, on):
        self.alarm_state = on


def main():
    import main as firmware
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=1883)
    ap.add_argument("--speed", type=float, default=600, help="simulated seconds per real second")
    ap.add_argument("--hours", type=float, default=24)
    ap.add_argument("--state", default="/tmp/frostguard-devices")
    a = ap.parse_args()
    os.makedirs(a.state, exist_ok=True)
    kinds = [k for _, k in SITE["units"]]
    f = Fleet(kinds, seed=2027)
    f.add_fault(1, "door_ajar", 3 * 3600, 60 * 60)
    model = json.load(open(os.path.join(ROOT, "artifacts", "edge_model.json")))
    devs = []
    for u, (name, kind) in enumerate(SITE["units"]):
        cfg = types.SimpleNamespace(UNIT_ID=name.lower().replace(" ", "-").replace("#", "").replace("(", "").replace(")", ""), SITE="juniper-street",
                                    SETPOINT=float(f.setpoint[u]), HYST=float(f.hyst[u]), LIMIT=float(f.limit[u]), FREEZER=bool(f.limit[u] < 0), TZ_OFFSET_H=0)
        hw = TwinHW(u)
        devs.append((firmware.Device(cfg, hw, lambda c: PahoAsUmqtt(c, a.host, a.port), clock=lambda: f.t, model=model,
                                     fs_prefix=os.path.join(a.state, cfg.UNIT_ID + "_")), hw))
    steps = int(a.hours * 3600 / f.dt)
    for _ in range(steps):
        r = f.step()
        for dev, hw in devs:
            hw.rec = r
            for e in dev.tick():
                print(f"[device {dev.cfg.UNIT_ID}] {e['level']}: {e['msg']}", flush=True)
        time.sleep(f.dt / a.speed)


if __name__ == "__main__":
    main()
