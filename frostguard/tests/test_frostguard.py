"""FrostGuard tests. Firmware is tested "software-in-the-loop": the real MicroPython firmware code runs
against fake sensors driven by the digital twin, and talks to a real MQTT broker."""
import asyncio
import hashlib
import json
import os
import sys
import threading
import time
import types

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "firmware"))

from frostguard.detect import UnitDetector  # noqa: E402
from frostguard.features import daily_raw  # noqa: E402
from frostguard.harness import run  # noqa: E402
from frostguard.twin import KINDS, Fleet  # noqa: E402

H, D = 3600, 86400


# ---------------- twin ----------------
def test_healthy_units_hold_temperature():
    f = Fleet(list(KINDS), seed=1)
    recs = f.run(2 * D)
    T = np.array([r["true_temp"] for r in recs]); C = np.array([r["comp"] for r in recs])
    assert np.all(np.abs(T.mean(0) - f.setpoint) < 0.7)
    assert np.all((C.mean(0) > 0.3) & (C.mean(0) < 0.65))           # realistic duty cycles


def test_refrigerant_leak_raises_duty_before_temperature_breaks():
    f = Fleet(["reach_in_cooler"], seed=2)
    f.add_fault(0, "refrigerant_leak", 0, days=6)
    recs = f.run(4 * D)
    C = np.array([r["comp"] for r in recs])[:, 0]; T = np.array([r["true_temp"] for r in recs])[:, 0]
    d0, d2 = C[:2880].mean(), C[2 * 2880:3 * 2880].mean()
    assert d2 > d0 + 0.1 and T[:3 * 2880].max() < 8


# ---------------- detectors ----------------
@pytest.fixture(scope="module")
def scenario():
    kinds = ["reach_in_cooler"] * 3 + ["walk_in_freezer", "display_case", "walk_in_cooler", "chest_freezer"]
    f = Fleet(kinds, seed=5)
    f.add_fault(1, "door_ajar", 2 * D + 10 * H, 70 * 60)
    f.add_fault(2, "power_outage", 2 * D + 14 * H, 3 * H)
    f.add_fault(3, "compressor_failure", 2 * D, precursor_days=1)
    f.add_fault(4, "sensor_drift", 1 * D, rate_per_day=3)
    ev, dets, _ = run(f, 4 * D)
    by = {}
    for e in ev:
        by.setdefault(e["unit"], []).append(e)
    return by


def types_of(by, u):
    return {e["type"] for e in by.get(u, [])}


def test_healthy_units_raise_no_alerts(scenario):
    for u in ("U0", "U5", "U6"):
        assert not [e for e in scenario.get(u, []) if e["level"] != "info"], u


def test_door_left_open(scenario):
    ev = scenario["U1"]
    door = [e for e in ev if e["type"] == "DOOR_OPEN"][0]
    assert 2 * D + 10 * H + 300 <= door["t"] <= 2 * D + 10 * H + 360          # within a minute of the 5-min limit
    assert "TEMP_HIGH" in types_of(scenario, "U1")


def test_power_outage_and_two_hour_rule(scenario):
    ev = scenario["U2"]
    assert {"POWER_OUTAGE", "POWER_RESTORED"} <= {e["type"] for e in ev}
    assert any(e["type"] == "TEMP_HIGH" and e["level"] == "discard" for e in ev)


def test_compressor_short_cycling_warns_before_failure(scenario):
    ev = scenario["U3"]
    sc = [e["t"] for e in ev if e["type"] == "SHORT_CYCLING"]
    hot = [e["t"] for e in ev if e["type"] == "TEMP_HIGH"]
    assert sc and hot and hot[0] - sc[0] > 6 * H


def test_sensor_drift_is_recognised_as_a_probe_problem(scenario):
    assert "SENSOR_SUSPECT" in types_of(scenario, "U4")


def test_time_to_danger_forecast_is_accurate():
    """Power cut at different times of day; score forecasts that crossed the limit while power was still off."""
    errs, rel = [], []
    for seed, hr in ((8, 3), (21, 9), (33, 17), (41, 20)):
        f = Fleet(["reach_in_cooler", "walk_in_cooler", "display_case", "walk_in_freezer", "chest_freezer"], seed=seed)
        out_start, out_end = D + hr * H, D + (hr + 4) * H
        for u in range(5):
            f.add_fault(u, "power_outage", out_start, 4 * H)
        ev, dets, recs = run(f, out_end, keep=True)
        T = np.array([r["true_temp"] for r in recs]); t = np.array([r["t"] for r in recs])
        for u in range(5):
            p = [e for e in ev if e["unit"] == f"U{u}" and e["type"] == "TIME_TO_DANGER" and e["t"] >= out_start]
            if not p:
                continue
            m = (t > p[0]["t"]) & (T[:, u] > f.limit[u])
            if not m.any():
                continue                                       # power came back first: forecast not testable
            actual = (t[m][0] - p[0]["t"]) / 60
            errs.append(abs(p[0]["minutes"] - actual)); rel.append(abs(p[0]["minutes"] - actual) <= max(5, 0.25 * actual))
            assert abs(dets[u].tau - f.tau_leak[u]) / f.tau_leak[u] < 0.15       # learned thermal constant ≈ true physics
    assert len(errs) >= 12 and np.median(errs) <= 3 and np.mean(rel) >= 0.9


# ---------------- firmware ----------------
def test_firmware_detector_is_the_same_file():
    a = open(os.path.join(ROOT, "frostguard", "detect.py")).read()
    b = open(os.path.join(ROOT, "firmware", "frostguard_detect.py")).read()
    assert a == b


def test_edge_features_match_training_features():
    from edge_daily import DailyHealth
    f = Fleet(["walk_in_cooler"], seed=4)
    recs = f.run(D)
    temp = np.array([r["temp"] for r in recs]); cur = np.array([r["current"] for r in recs])
    door = np.array([r["door"] for r in recs]); hours = np.array([(r["t"] / 3600) % 24 for r in recs])
    ref = daily_raw(temp, door, cur, np.full(len(recs), 21.0), hours, f.limit)
    dh = DailyHealth(4.0, json.load(open(os.path.join(ROOT, "artifacts", "edge_model.json"))))
    for k in range(len(recs)):
        dh.add(float(temp[k, 0]), float(cur[k, 0]), hours[k])
    r = dh.raw()
    for k in ("duty", "night_duty", "starts", "mean_run_min", "on_current", "p95_temp"):
        assert abs(r[k] - float(ref[k][0])) < 1e-3 * max(1, abs(r[k])), k


class TwinHW:
    """Fake sensors: reads one unit of a shared twin fleet (the fleet is stepped by the test)."""

    def __init__(self, fleet, unit):
        self.f, self.u, self.alarm_state = fleet, unit, False
        self.rec = None

    def read(self):
        r, u = self.rec, self.u
        return {"temp": float(r["temp"][u]), "ambient": float(r["ambient"][u]), "door": bool(r["door"][u]),
                "current": float(r["current"][u]), "mains": bool(r["power"][u])}

    def alarm(self, on):
        self.alarm_state = on


class Cfg(types.SimpleNamespace):
    pass


def cfg_for(fleet, u, name):
    return Cfg(UNIT_ID=name, SITE="test", SETPOINT=float(fleet.setpoint[u]), HYST=float(fleet.hyst[u]), LIMIT=float(fleet.limit[u]),
               FREEZER=bool(fleet.limit[u] < 0), TZ_OFFSET_H=0, SAMPLE_S=30)


class NoNetwork:
    def __init__(self, cfg):
        raise OSError("wifi down")


class MemMQTT:
    log = []
    up = True

    def __init__(self, cfg):
        if not MemMQTT.up:
            raise OSError("broker unreachable")
        self.cb = None

    def set_callback(self, cb): self.cb = cb
    def connect(self): pass
    def subscribe(self, t): pass
    def check_msg(self): pass

    def publish(self, topic, msg, retain=False):
        if not MemMQTT.up:
            raise OSError("lost")
        MemMQTT.log.append((topic.decode(), json.loads(msg)))


def make_device(tmp_path, fleet, u, name, factory):
    import main as fw
    model = json.load(open(os.path.join(ROOT, "artifacts", "edge_model.json")))
    hw = TwinHW(fleet, u)
    dev = fw.Device(cfg_for(fleet, u, name), hw, factory, clock=lambda: fleet.t, model=model, fs_prefix=str(tmp_path) + "/" + name + "_")
    return dev, hw


def step_all(fleet, pairs):
    r = fleet.step()
    out = []
    for dev, hw in pairs:
        hw.rec = r
        out += dev.tick()
    return out


def test_local_alarm_works_with_no_internet(tmp_path):
    f = Fleet(["reach_in_cooler"], seed=3)
    f.add_fault(0, "door_ajar", 6 * H, 90 * 60)
    dev, hw = make_device(tmp_path, f, 0, "u0", NoNetwork)
    buzzed = False
    for _ in range(int(9 * H / f.dt)):
        step_all(f, [(dev, hw)])
        buzzed |= hw.alarm_state
    assert buzzed and dev.buf.count > 0                     # alarm sounded locally; data kept on flash


def test_store_and_forward_replays_everything_in_order(tmp_path):
    MemMQTT.log, MemMQTT.up = [], True
    f = Fleet(["walk_in_cooler"], seed=6)
    dev, hw = make_device(tmp_path, f, 0, "u0", MemMQTT)
    n = int(2 * H / f.dt)
    for k in range(n):
        MemMQTT.up = not (n // 4 <= k < n // 2)              # broker down for 30 minutes
        if not MemMQTT.up:
            dev.client = None
        step_all(f, [(dev, hw)])
    ts = [m["t"] for topic, m in MemMQTT.log if topic.endswith("/telemetry")]
    assert len(ts) == n and ts == sorted(ts) and dev.buf.count == 0


def test_silence_command(tmp_path):
    MemMQTT.log, MemMQTT.up = [], True
    f = Fleet(["reach_in_cooler"], seed=3)
    f.add_fault(0, "door_ajar", 1 * H, 120 * 60)
    dev, hw = make_device(tmp_path, f, 0, "u0", MemMQTT)
    for _ in range(int(2.5 * H / f.dt)):
        step_all(f, [(dev, hw)])
    assert hw.alarm_state
    dev.on_cmd(b"x", json.dumps({"cmd": "silence", "minutes": 30}).encode())
    step_all(f, [(dev, hw)])
    assert not hw.alarm_state


def test_ota_rejects_bad_hash_and_swaps_on_good(tmp_path, monkeypatch):
    import ota
    new = b"print('v2')\n"
    target = tmp_path / "main.py"; target.write_text("print('v1')\n")

    class R:
        content = new
        def close(self): pass
    monkeypatch.setattr(ota, "requests", types.SimpleNamespace(get=lambda url: R()))
    resets = []
    assert not ota.apply({"url": "x", "sha256": "0" * 64}, str(target), reset=lambda: resets.append(1))
    assert target.read_text() == "print('v1')\n" and not resets
    assert ota.apply({"url": "x", "sha256": hashlib.sha256(new).hexdigest()}, str(target), reset=lambda: resets.append(1))
    assert target.read_bytes() == new and resets == [1] and (tmp_path / "main.py.bak").exists()


# ---------------- end to end over a real MQTT broker ----------------
@pytest.fixture(scope="module")
def broker():
    from amqtt.broker import Broker
    loop = asyncio.new_event_loop()
    port = 18832

    async def start():
        b = Broker({"listeners": {"default": {"type": "tcp", "bind": f"127.0.0.1:{port}"}}})
        await b.start()
        return b

    def runner():
        asyncio.set_event_loop(loop)
        loop.run_until_complete(start())
        loop.run_forever()
    threading.Thread(target=runner, daemon=True).start()
    time.sleep(1.5)
    yield port


class PahoAsUmqtt:
    """umqtt.simple API on top of paho, so the firmware's MQTT code talks to a real broker."""

    def __init__(self, cfg, port):
        import paho.mqtt.client as mqtt
        self.c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=cfg.UNIT_ID)
        self.port, self.cb = port, None

    def set_callback(self, cb):
        self.cb = cb
        self.c.on_message = lambda cl, u, m: cb(m.topic.encode(), m.payload)

    def connect(self):
        self.c.connect("127.0.0.1", self.port)
        self.c.loop_start()

    def subscribe(self, t): self.c.subscribe(t.decode())
    def check_msg(self): pass

    def publish(self, topic, msg, retain=False):
        self.c.publish(topic.decode(), msg, qos=1, retain=retain).wait_for_publish(2)


def test_end_to_end_devices_mqtt_ingest_haccp(tmp_path, broker):
    import paho.mqtt.client as mqtt
    from frostguard.haccp import daily_log, to_csv
    from frostguard.ingest import Notifier, Store, handle
    store, notifier = Store(str(tmp_path / "fg.db")), Notifier()
    sub = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="ingest-test")
    sub.on_message = lambda c, u, m: handle(store, notifier, m.topic, m.payload)
    sub.connect("127.0.0.1", broker); sub.subscribe("frostguard/#", qos=1); sub.loop_start(); time.sleep(0.5)
    f = Fleet(["reach_in_cooler", "walk_in_freezer", "display_case"], seed=9)
    f.add_fault(0, "door_ajar", 2 * H, 60 * 60)
    pairs = [make_device(tmp_path, f, u, f"unit{u}", lambda c: PahoAsUmqtt(c, broker)) for u in range(3)]
    steps = int(6 * H / f.dt)
    for _ in range(steps):
        step_all(f, pairs)
    time.sleep(2)
    n = store.q("select unit, count(*) from readings group by unit")
    assert dict(n) == {"unit0": steps, "unit1": steps, "unit2": steps}
    ev = store.q("select type from events where unit='unit0'")
    assert ("DOOR_OPEN",) in ev and ("SENSOR_SUSPECT",) not in ev and any("Door open" in s for s in notifier.sent)
    log = daily_log(store, {"unit0": 4.0, "unit1": -12.0, "unit2": 4.0}, 0)
    assert log[0]["status"] == "ACTION NEEDED" and log[1]["status"] == "OK"
    assert "check_08_00" in to_csv(log)
    sub.loop_stop()


def test_javascript_detector_matches_python():
    """The browser demo runs web/detect.js; it must make exactly the same decisions as the Python/firmware detector."""
    import shutil
    import subprocess
    if not shutil.which("node"):
        pytest.skip("node not installed")
    tr = json.load(open(os.path.join(ROOT, "tests", "fixtures", "parity_trace.json")))
    js = json.loads(subprocess.check_output(["node", os.path.join(ROOT, "tests", "js_parity.js")], cwd=ROOT))
    assert len(tr["events"]) > 10
    assert js == tr["events"]
