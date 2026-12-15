"""Food-safety temperature log (HACCP-style) from stored readings and events.

One row per unit per day: the twice-daily checks inspectors expect (08:00 and 16:00 readings),
min / max, minutes above the limit, and every excursion with the corrective action field.
"""
from __future__ import annotations

import csv
import io
import time


def reading_at(rows, t_target):
    best = min(rows, key=lambda r: abs(r[0] - t_target)) if rows else None
    return None if best is None or abs(best[0] - t_target) > 900 else best[1]


def daily_log(store, units_limits: dict, day_start, tz_offset_h=0):
    out = []
    for unit, limit in units_limits.items():
        rows = store.q("select t, temp from readings where unit=? and t>=? and t<? and temp is not null order by t", (unit, day_start, day_start + 86400))
        ev = store.q("select t, type, level, msg from events where unit=? and t>=? and t<? and level in ('critical','discard','warn') order by t", (unit, day_start, day_start + 86400))
        temps = [r[1] for r in rows]
        above = sum(1 for x in temps if x > limit) * 30 / 60
        am, pm = reading_at(rows, day_start + (8 - tz_offset_h) * 3600), reading_at(rows, day_start + (16 - tz_offset_h) * 3600)
        out.append({"date": time.strftime("%Y-%m-%d", time.gmtime(day_start)), "unit": unit, "limit_c": limit,
                    "check_08_00": None if am is None else round(am, 1), "check_16_00": None if pm is None else round(pm, 1),
                    "min_c": round(min(temps), 1) if temps else None, "max_c": round(max(temps), 1) if temps else None,
                    "minutes_above_limit": round(above), "status": "OK" if not ev and above < 30 else "ACTION NEEDED",
                    "events": " | ".join(f"{time.strftime('%H:%M', time.gmtime(e[0]))} {e[3]}" for e in ev[:6]),
                    "corrective_action": "", "checked_by": ""})
    return out


def to_csv(rows):
    buf = io.StringIO()
    if rows:
        w = csv.DictWriter(buf, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return buf.getvalue()
