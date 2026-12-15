"""FrostGuard firmware for ESP32 (MicroPython).

Every 30 s: read probe, ambient, door, compressor current and mains -> run the SAME detectors as the cloud
(frostguard_detect.py) -> sound the local buzzer for critical events even with no internet -> publish over
MQTT, or store to flash and replay later. At midnight: daily health features + on-device failure model.
Commands on <base>/cmd: {"cmd": "silence"}, {"cmd": "ota", "url": ..., "sha256": ...}, {"cmd": "ping"}.
"""
try:
    import ujson as json
    import utime as time
except ImportError:
    import json
    import time

from buffer import FlashBuffer
from edge_daily import DailyHealth
from frostguard_detect import UnitDetector


class Device:
    def __init__(self, cfg, hw, mqtt_factory, clock=None, model=None, fs_prefix="/"):
        self.cfg, self.hw, self.mqtt_factory = cfg, hw, mqtt_factory
        self.clock = clock or time.time
        self.base = "frostguard/%s/%s" % (cfg.SITE, cfg.UNIT_ID)
        self.det = UnitDetector(cfg.UNIT_ID, cfg.LIMIT, cfg.SETPOINT, cfg.HYST, freezer=cfg.FREEZER)
        if model is None:
            with open(fs_prefix + "edge_model.json") as f:
                model = json.load(f)
        self.health = DailyHealth(cfg.LIMIT, model, baseline_path=fs_prefix + "baseline.json")
        self.buf = FlashBuffer(fs_prefix + "buffer.jsonl")
        self.client = None
        self.silenced_until = 0
        self.alarm_on = False
        self.last_day = None
        self.sent = 0
        self.ota_requested = None

    # ---------- network ----------
    def connect(self):
        try:
            self.client = self.mqtt_factory(self.cfg)
            self.client.set_callback(self.on_cmd)
            self.client.connect()
            self.client.subscribe((self.base + "/cmd").encode())
            self.publish("status", {"online": True, "buffered": self.buf.count}, retain=True)
            return True
        except Exception:
            self.client = None
            return False

    def publish(self, kind, payload, retain=False):
        if self.client is None:
            return False
        try:
            self.client.publish((self.base + "/" + kind).encode(), json.dumps(payload).encode(), retain)
            self.sent += 1
            return True
        except Exception:
            self.client = None
            return False

    def on_cmd(self, topic, msg):
        try:
            c = json.loads(msg)
        except ValueError:
            return
        if c.get("cmd") == "silence":
            self.silenced_until = self.clock() + c.get("minutes", 30) * 60
            self.hw.alarm(False)
        elif c.get("cmd") == "ota":
            self.ota_requested = c                  # handled by ota.py at a safe point in the loop
        elif c.get("cmd") == "ping":
            self.publish("status", {"online": True, "buffered": self.buf.count, "i_on": self.det.i_on})

    # ---------- one sample ----------
    def tick(self):
        t = self.clock()
        r = self.hw.read()
        if r["temp"] is None:
            ev = [{"unit": self.cfg.UNIT_ID, "type": "SENSOR_FAULT", "level": "warn", "t": t, "msg": "Probe not responding."}]
        else:
            ev = self.det.update(t, r["temp"], r["door"], r["current"], r["ambient"], r["mains"])
        msg = {"t": t, "temp": r["temp"], "amb": r["ambient"], "door": r["door"], "i": round(r["current"], 2), "mains": r["mains"]}
        # local alarm: works with no internet at all
        crit = any(e["level"] in ("critical", "discard") for e in ev)
        if crit and t >= self.silenced_until:
            self.alarm_on = True
        if self.alarm_on and (self.det.exc_level == 0 and not self.det.flags.get("not_cooling") and not self.det.flags.get("no_comp")):
            self.alarm_on = False
        self.hw.alarm(self.alarm_on and t >= self.silenced_until)
        # daily health at local midnight
        local = t + self.cfg.TZ_OFFSET_H * 3600
        day, hour = int(local // 86400), (local % 86400) / 3600
        if self.last_day is not None and day != self.last_day:
            out = self.health.end_of_day()
            if out is not None:
                self._emit("daily", dict(out, t=t))
        self.last_day = day
        if r["temp"] is not None:
            self.health.add(r["temp"], r["current"], hour)
        # send (or buffer) telemetry + events
        if self.client is None:
            self.connect()
        if self.client is not None and self.buf.count:
            self.buf.drain(lambda m: self.publish(m.pop("_k"), m))
        self._emit("telemetry", msg)
        for e in ev:
            self._emit("event", e)
        if self.client is not None:
            try:
                self.client.check_msg()
            except Exception:
                self.client = None
        return ev

    def _emit(self, kind, payload):
        if not self.publish(kind, payload):
            p = dict(payload)
            p["_k"] = kind
            self.buf.push(p)


def run():                                       # pragma: no cover - real hardware entry point
    import machine
    import network
    import ntptime
    from umqtt.simple import MQTTClient
    import config as cfg
    from hw import Hardware

    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    wlan.connect(cfg.WIFI_SSID, cfg.WIFI_PASS)
    for _ in range(20):
        if wlan.isconnected():
            break
        time.sleep(1)
    try:
        ntptime.settime()
    except Exception:
        pass
    factory = lambda c: MQTTClient(c.UNIT_ID, c.MQTT_HOST, c.MQTT_PORT, c.MQTT_USER, c.MQTT_PASS, keepalive=90)
    dev = Device(cfg, Hardware(cfg), factory, clock=lambda: time.time() + 946684800)   # MicroPython epoch is 2000
    wdt = machine.WDT(timeout=90000)
    while True:
        t0 = time.ticks_ms()
        dev.tick()
        if dev.ota_requested:
            import ota
            ota.apply(dev.ota_requested)           # verifies sha256, writes main.py.new, swaps, resets
        wdt.feed()
        time.sleep_ms(max(0, cfg.SAMPLE_S * 1000 - time.ticks_diff(time.ticks_ms(), t0)))


if __name__ == "__main__":
    run()
