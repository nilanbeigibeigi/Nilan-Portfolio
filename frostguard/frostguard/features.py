"""Daily health features per unit (vectorised: arrays shaped [samples_in_day, units]).

The interesting signals are RELATIVE to the unit's own healthy baseline (its first days in service):
a walk-in freezer running 55% of the time is normal; the same freezer at 80% is in trouble.
Night-time (00:00-05:00) duty is the cleanest signal: no door openings, stable kitchen temperature.
"""
from __future__ import annotations

import numpy as np

RAW = ["duty", "night_duty", "starts", "mean_run_min", "short_runs", "on_current", "spike_ratio",
       "mean_temp", "p95_temp", "minutes_above", "pulldown", "ambient"]
REL = ["duty_ratio", "night_duty_ratio", "starts_ratio", "run_len_ratio", "current_ratio", "pulldown_ratio", "p95_margin"]
CONTEXT = ["door_minutes", "outage_minutes"]
TREND = ["night_duty_ratio_3d", "duty_ratio_3d", "current_ratio_3d", "night_duty_trend"]
FEATURES = REL + ["short_runs", "spike_ratio", "night_duty"] + CONTEXT + TREND


def daily_raw(temp, door, current, ambient, hour, limit, dt=30.0, on_threshold=1.2, mains=None):
    on = current > on_threshold
    T = temp
    n_t = T.shape[0]
    starts = (on[1:] & ~on[:-1]).sum(0)
    runs_total = on.sum(0) * dt / 60
    mean_run = np.where(starts > 0, runs_total / np.maximum(starts, 1), runs_total)
    # short runs: compressor started and stopped within 3 minutes
    short = np.zeros(T.shape[1])
    run_len = np.zeros(T.shape[1])
    for k in range(n_t):
        run_len = np.where(on[k], run_len + dt, run_len)
        ended = ~on[k] & (run_len > 0)
        short += ended & (run_len <= 180)
        run_len = np.where(on[k], run_len, 0)
    night = (hour >= 0) & (hour < 5)
    night_duty = on[night].mean(0) if night.any() else on.mean(0)
    on_i = np.where(on, current, np.nan)
    med_on = np.nanmedian(np.where(np.isnan(on_i).all(0, keepdims=True), 0, on_i), 0)
    spike = np.nanmax(np.where(on, current, 0), 0) / np.maximum(med_on, 0.1)
    dT = np.diff(T, axis=0) / (dt / 60)
    quiet = on[1:] & ~door[1:] & ~door[:-1]
    pull = np.where(quiet, -dT, np.nan)
    pulldown = np.nan_to_num(np.nanmean(pull, 0), nan=0.0)
    return {"duty": on.mean(0), "night_duty": night_duty, "starts": starts.astype(float), "mean_run_min": mean_run,
            "short_runs": short, "on_current": np.nan_to_num(med_on), "spike_ratio": np.nan_to_num(spike),
            "mean_temp": T.mean(0), "p95_temp": np.percentile(T, 95, axis=0), "minutes_above": (T > limit).sum(0) * dt / 60,
            "pulldown": pulldown, "ambient": np.mean(ambient) * np.ones(T.shape[1]),
            "door_minutes": door.sum(0) * dt / 60,
            "outage_minutes": ((~mains).sum(0) * dt / 60) if mains is not None else np.zeros(T.shape[1])}


def relative(raw: dict, base: dict, limit):
    eps = 1e-6
    return {
        "duty_ratio": raw["duty"] / (base["duty"] + eps),
        "night_duty_ratio": (raw["night_duty"] + 0.02) / (base["night_duty"] + 0.02),
        "starts_ratio": (raw["starts"] + 1) / (base["starts"] + 1),
        "run_len_ratio": (raw["mean_run_min"] + 1) / (base["mean_run_min"] + 1),
        "current_ratio": raw["on_current"] / (base["on_current"] + 0.1),
        "pulldown_ratio": (raw["pulldown"] + 0.01) / (base["pulldown"] + 0.01),
        "p95_margin": limit - raw["p95_temp"],
        "short_runs": raw["short_runs"], "spike_ratio": raw["spike_ratio"], "night_duty": raw["night_duty"],
        "door_minutes": raw["door_minutes"], "outage_minutes": raw["outage_minutes"],
    }


def add_trends(rel_days: list):
    """rel_days: list of relative-feature dicts for consecutive days (oldest first); adds 3-day means and a 5-day slope
    to the LAST day. Days with an outage are skipped so one bad day doesn't look like a trend."""
    cur = dict(rel_days[-1])
    recent = rel_days[-3:]
    for k in ("night_duty_ratio", "duty_ratio", "current_ratio"):
        cur[k + "_3d"] = np.mean([r[k] for r in recent], axis=0)
    last5 = rel_days[-5:]
    y = np.stack([r["night_duty_ratio"] for r in last5])
    x = np.arange(len(last5)) - (len(last5) - 1) / 2
    cur["night_duty_trend"] = (x[:, None] * (y - y.mean(0))).sum(0) / max((x ** 2).sum(), 1e-9) if len(last5) > 1 else np.zeros_like(y[0])
    return cur
