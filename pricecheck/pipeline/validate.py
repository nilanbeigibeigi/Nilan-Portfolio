"""Sanity checks on data/prices.json before it is published. Exits 1 on failure (CI stops the commit)."""
import json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def check(data: dict) -> list[str]:
    errs = []
    months = data.get("months", [])
    if len(months) < 13:
        errs.append(f"need >= 13 months for a year-over-year rate, got {len(months)}")
    if data.get("latest") != (months[-1] if months else None):
        errs.append("latest month does not match the month list")
    for it in data.get("items", []):
        ca = it["prices"].get("Canada", {})
        if len(ca) < len(months) - 1:
            errs.append(f"{it['id']}: Canada series has {len(ca)}/{len(months)} months")
        for geo, s in it["prices"].items():
            vals = [s[m] for m in sorted(s)]
            if any(v <= 0 for v in vals):
                errs.append(f"{it['id']} {geo}: non-positive price")
            for a, b in zip(vals, vals[1:]):
                if b > a * 2 or b < a / 2:
                    errs.append(f"{it['id']} {geo}: month-over-month jump {a} -> {b}")
                    break
    for geo in ("Canada", "British Columbia"):
        if "food_store" not in data.get("cpi", {}).get(geo, {}):
            errs.append(f"CPI food_store missing for {geo}")
    return errs


if __name__ == "__main__":
    d = json.loads((ROOT / "data" / "prices.json").read_text(encoding="utf-8"))
    problems = check(d)
    for p in problems:
        print("FAIL", p)
    print(f"{len(d['items'])} items, {len(d['months'])} months, latest {d['latest']}: {'OK' if not problems else str(len(problems)) + ' problems'}")
    sys.exit(1 if problems else 0)
