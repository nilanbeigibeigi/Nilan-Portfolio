"""Real ESP32 hardware (MicroPython). Tests replace this with a fake driven by the digital twin."""
import time

import machine
import onewire
import ds18x20


class Hardware:
    def __init__(self, cfg):
        self.cfg = cfg
        self.ow = ds18x20.DS18X20(onewire.OneWire(machine.Pin(cfg.PIN_ONEWIRE)))
        roms = self.ow.scan()
        self.probe = roms[0] if roms else None
        self.amb_probe = roms[1] if len(roms) > 1 else None
        self.door = machine.Pin(cfg.PIN_DOOR, machine.Pin.IN, machine.Pin.PULL_UP)
        self.mains = machine.Pin(cfg.PIN_MAINS, machine.Pin.IN)
        self.ct = machine.ADC(machine.Pin(cfg.PIN_CT))
        self.ct.atten(machine.ADC.ATTN_11DB)
        self.buzzer = machine.Pin(cfg.PIN_BUZZER, machine.Pin.OUT)
        self.led = machine.Pin(cfg.PIN_LED, machine.Pin.OUT)

    def read(self):
        self.ow.convert_temp()
        time.sleep_ms(750)
        temp = self.ow.read_temp(self.probe) if self.probe else None
        amb = self.ow.read_temp(self.amb_probe) if self.amb_probe else 21.0
        return {"temp": temp, "ambient": amb, "door": self.door.value() == 1,
                "current": self.current_rms(), "mains": self.mains.value() == 1}

    def current_rms(self, n=400):
        """RMS of the clamp signal around its DC bias (~1.65 V), over ~3 mains cycles."""
        s = [self.ct.read_uv() for _ in range(n)]
        mean = sum(s) / n
        rms_uv = (sum((x - mean) ** 2 for x in s) / n) ** 0.5
        return rms_uv / 1e6 * self.cfg.CT_AMPS_PER_VOLT

    def alarm(self, on):
        self.buzzer.value(1 if on else 0)
        self.led.value(1 if on else 0)
