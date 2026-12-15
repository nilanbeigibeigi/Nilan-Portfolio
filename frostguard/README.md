# FrostGuard

**Smart fridge and freezer monitoring for small food businesses: hardware + firmware + cloud + ML.**
Live demo (digital twin running in your browser): https://nilanbeigibeigi.github.io/Nilan-Portfolio/frostguard/

Refrigeration failure is one of the leading causes of food-safety violations and lost stock. Chilled food above 4 °C for more than 2 hours has to be thrown out. Enterprise monitoring exists, but small bakeries, delis and grocers still write temperatures on paper twice a day, and they find a dead freezer the next morning.

FrostGuard puts a ~$40 sensor kit on each unit and:

1. **Warns before food goes unsafe.** Real-time rules for the 2-hour rule, door left open, power cut, compressor running but not cooling, compressor not starting, and short-cycling.
2. **Says how long you have.** "Will pass 4 °C in about 12 min." This uses Newton's law of heating with each unit's *learned* thermal time constant.
3. **Predicts equipment failure up to a week ahead** from daily behaviour (night-time run-time, current draw, cycle length) compared with the unit's own baseline.
4. **Keeps working offline.** The detectors run *on the chip*: the buzzer sounds with no internet, and readings are stored on flash and replayed when Wi-Fi returns.
5. **Writes the food-safety (HACCP) log**: twice-daily checks, min/max, minutes above the limit, and every incident.
6. **Tells a bad probe from a warm fridge.** If the probe reads hot but the compressor cycles normally, the fridge's own thermostat disagrees, so it asks for an ice-water test before anyone throws food out.

## Hardware (per unit, about $40 CAD)

| Part | Job |
|---|---|
| ESP32 DevKit | Wi-Fi microcontroller running the MicroPython firmware |
| 2 × DS18B20 waterproof probes + 4.7 kΩ | Inside temperature + room temperature |
| Reed switch | Door open / closed |
| SCT-013 current clamp | Compressor current (running, short-cycling, working harder) |
| LiPo + charger, buzzer, LED | Logging and local alarm through a power cut |

The wiring for the Wokwi ESP32 simulator is in `firmware/diagram.json`.

## How it works

```
ESP32 (firmware/)                    MQTT                         Cloud (frostguard/)
─────────────────                    ────                         ───────────────────
read every 30 s ─► detectors on chip ─► frostguard/<site>/<unit>/  ─► ingest.py ─► SQLite
buzzer if critical (no internet)        telemetry | event | daily       nightly cloud model (GBM)
flash buffer when offline ◄─ replay     status (retained)               SMS / email alerts
daily features + 6-weight model         ◄── cmd: silence | ota          HACCP log (haccp.py)
OTA with SHA-256 check + rollback copy
                     ▲
twin.py: thermal physics digital twin (heat leak, door, compressor, thermostat, faults)
         generates training data, drives the fake sensors in tests and powers the web demo
```

**One detector, three places.** `frostguard/detect.py` runs in the cloud, is copied unchanged to the ESP32 (`firmware/frostguard_detect.py`, and a test checks the files are identical), and is ported to `web/detect.js` (a test replays a recorded sensor trace through both and requires identical events).

## Results (simulated; test fleet never seen in training)

**Predicting failure within 7 days.** Trained on 400 units × 50 days, tested on a *different* fleet of 250 units:

| Model | Failures caught | Median warning | False alarms / healthy unit / month | Leak · fouling · compressor |
|---|---:|---:|---:|---|
| Cloud gradient boosting (17 features) | **76/78 (97%)** | **4 days** | 0.24 | 28/28 · 22/22 · 26/28 |
| On-chip logistic regression (6 weights) | 69/78 (88%) | 3 days | 0.24 | 27/28 · 20/22 · 22/28 |
| Technician rule: night run-time +30% | 41/78 (53%) | 3 days | 0.02 | 24/28 · 17/22 · **0/28** |

**Real-time detectors.**
- False alarms on 100 healthy units over 14 days: **0.13 per unit per month**, all warn-level.
- Time-to-danger after a power cut (4 times of day × 5 unit types): **median error 1 min**, 90%+ within 5 min or 25%.
- Each unit's learned thermal time constant matches the true physics within 15%.
- Compressor short-cycling warning: 6+ hours before temperature is lost.

**Mistakes the tests caught along the way** (kept here because they show how the system was validated):
- The first failure labels counted normal door-spike minutes as "failures".
- The time-to-danger rule fired on every normal off-cycle.
- A forecast used a slope window that included the end of the previous cooling run.
- The ambient offset was added twice.
- The first evaluation counted correct early warnings as false alarms.

Each was found by a test or a scenario check and fixed.

## Run it

```bash
pip install -r requirements.txt
pytest -q                                   # 16 tests: physics, detectors, forecast accuracy, firmware (store-and-forward,
                                            # offline alarm, OTA hash check), JS == Python, real MQTT end-to-end
python -m frostguard.build_fleet            # 400 units x 50 days of training data (~25 s)
python -m frostguard.build_fleet --seed 99 --units 250 --out data/fleet_days_holdout.parquet
python -m frostguard.train                  # cloud + edge models, ops metrics, exports artifacts/edge_model.json
python -m frostguard.export_demo            # web demo data

# the whole system on one laptop (tested):
python -m frostguard.broker                 # MQTT broker (or Mosquitto)
python -m frostguard.ingest                 # cloud ingest, alerts, SQLite
python -m frostguard.device_sim --speed 600 # 6 devices running the REAL firmware code against the twin
```

**Real hardware:** flash MicroPython to an ESP32, copy everything in `firmware/` (edit `config.py`), and wire it as in `diagram.json`.

## Files

| Path | What |
|---|---|
| `frostguard/twin.py` | Vectorised thermal digital twin + 6 fault types |
| `frostguard/detect.py` | Real-time detectors (MicroPython-compatible) |
| `frostguard/features.py`, `build_fleet.py`, `train.py` | Daily health features, fleet simulation, models + ops evaluation |
| `frostguard/ingest.py`, `haccp.py`, `device_sim.py`, `broker.py` | Cloud pipeline, food-safety log, device simulator, local broker |
| `firmware/` | ESP32 MicroPython: `main.py`, `hw.py`, `edge_daily.py`, `buffer.py`, `ota.py`, `config.py`, `diagram.json` |
| `web/`, `index.html` | Live demo (JS twin + JS detector) |
| `tests/` | 16 tests, including software-in-the-loop firmware tests over a real MQTT broker |

## Honest limits

- Everything is simulated. A lumped thermal model is simpler than a real unit (defrost cycles, product load, multiple evaporators), so real deployments need a few weeks of data per site to tune.
- The cloud model's false-alarm rate (about one every 4 months per unit) suits a *maintenance hint*. Safety alarms come from the real-time rules, not the model.
- The firmware is tested software-in-the-loop with fake sensors. It has not yet been flashed onto a physical board.
- Food-safety thresholds follow common 4 °C / 2-hour guidance. Always follow your local health authority.
- The bakery, units and all data are fictional.

Built by **Nilan Beigi** · MicroPython · MQTT · Python · NumPy · scikit-learn · physics simulation · JavaScript
