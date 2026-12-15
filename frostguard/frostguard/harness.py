"""Run the twin and feed every unit's readings through the real-time detectors."""
from __future__ import annotations

import numpy as np

from .detect import UnitDetector
from .twin import KINDS, Fleet


def detectors_for(fleet: Fleet):
    return [UnitDetector(f"U{u}", float(fleet.limit[u]), float(fleet.setpoint[u]), float(fleet.hyst[u]),
                         freezer=fleet.limit[u] < 0) for u in range(fleet.n)]


def run(fleet: Fleet, seconds: float, dets=None, keep=False):
    dets = dets or detectors_for(fleet)
    events, recs = [], []
    for _ in range(int(seconds / fleet.dt)):
        r = fleet.step()
        amb = r["ambient"]
        for u, d in enumerate(dets):
            for e in d.update(r["t"], float(r["temp"][u]), bool(r["door"][u]), float(r["current"][u]), float(amb[u]), bool(r["power"][u])):
                events.append(e)
        if keep:
            recs.append(r)
    return events, dets, recs
