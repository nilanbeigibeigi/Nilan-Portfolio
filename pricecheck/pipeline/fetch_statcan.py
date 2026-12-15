"""Fetch real grocery prices and CPI from Statistics Canada and write data/prices.json.

Standard library only, so it runs anywhere (laptop, GitHub Actions) with no installs.

Sources (Statistics Canada Open Licence):
  * Table 18-10-0245-01  Monthly average retail prices for selected products
  * Table 18-10-0004-01  Consumer Price Index, monthly, not seasonally adjusted

Usage:
    python pipeline/fetch_statcan.py              # writes data/prices.json
    python pipeline/fetch_statcan.py --months 25
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
import urllib.request
from pathlib import Path

WDS = "https://www150.statcan.gc.ca/t1/wds/rest/"
ROOT = Path(__file__).resolve().parents[1]
CPI_PRODUCTS = {"all": "All-items", "food": "Food", "food_store": "Food purchased from stores"}


def post(endpoint: str, payload, tries: int = 4):
    body = json.dumps(payload).encode()
    for attempt in range(tries):
        try:
            req = urllib.request.Request(
                WDS + endpoint, data=body,
                headers={"Content-Type": "application/json", "User-Agent": "PriceCheck/1.0 (open-data demo)"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:  # network hiccup or rate limit: back off and retry
            if attempt == tries - 1:
                raise
            wait = 2 ** attempt * 2
            print(f"  retry {endpoint} in {wait}s ({e})", file=sys.stderr)
            time.sleep(wait)


def members_by_name(meta: dict, dim_index: int) -> dict[str, int]:
    dim = meta["object"]["dimension"][dim_index]
    return {m["memberNameEn"].strip(): m["memberId"] for m in dim["member"]}


def coord(*ids: int) -> str:
    parts = list(ids) + [0] * (10 - len(ids))
    return ".".join(str(p) for p in parts)


def parse_points(resp: list) -> dict[str, dict[str, float]]:
    """WDS data response -> {coordinate: {"YYYY-MM": value}}. Suppressed values are dropped."""
    out: dict[str, dict[str, float]] = {}
    for entry in resp:
        if entry.get("status") != "SUCCESS":
            continue
        obj = entry["object"]
        series = {}
        for p in obj.get("vectorDataPoint", []):
            v = p.get("value")
            if v is None:
                continue
            series[p["refPer"][:7]] = round(float(v), 2)
        out[obj["coordinate"]] = series
    return out


def fetch_series(pid: int, coords: list[str], months: int, batch: int = 100) -> dict:
    result: dict = {}
    for i in range(0, len(coords), batch):
        chunk = coords[i:i + batch]
        resp = post("getDataFromCubePidCoordAndLatestNPeriods",
                    [{"productId": pid, "coordinate": c, "latestN": months} for c in chunk])
        result.update(parse_points(resp))
        print(f"  table {pid}: {min(i + batch, len(coords))}/{len(coords)} series", file=sys.stderr)
        time.sleep(0.4)
    return result


def build(months: int = 25) -> dict:
    cat = json.loads((ROOT / "pipeline" / "catalog.json").read_text(encoding="utf-8"))
    geos = cat["geos"]

    # --- retail prices -------------------------------------------------------
    meta = post("getCubeMetadata", [{"productId": cat["table"]}])[0]
    geo_ids = members_by_name(meta, 0)
    missing_geo = [g for g in geos if g not in geo_ids]
    if missing_geo:
        raise SystemExit(f"Unknown geographies in price table: {missing_geo}")
    coords = {(g, it["id"]): coord(geo_ids[g], it["m"]) for g in geos for it in cat["items"]}
    raw = fetch_series(cat["table"], list(coords.values()), months)

    items = []
    for it in cat["items"]:
        series = {g: raw.get(coords[(g, it["id"])], {}) for g in geos}
        series = {g: s for g, s in series.items() if s}
        items.append({k: it[k] for k in ("id", "cat", "en", "fa", "size", "kg")} | {"prices": series})

    # --- CPI -------------------------------------------------------------------
    cmeta = post("getCubeMetadata", [{"productId": cat["cpi_table"]}])[0]
    cgeo = members_by_name(cmeta, 0)
    cprod = members_by_name(cmeta, 1)
    for name in CPI_PRODUCTS.values():
        if name not in cprod:
            raise SystemExit(f"CPI product not found: {name}")
    ccoords = {(g, k): coord(cgeo[g], cprod[n]) for g in geos if g in cgeo for k, n in CPI_PRODUCTS.items()}
    craw = fetch_series(cat["cpi_table"], list(ccoords.values()), months)
    cpi: dict = {}
    for (g, k), c in ccoords.items():
        if craw.get(c):
            cpi.setdefault(g, {})[k] = craw[c]

    all_months = sorted({m for it in items for s in it["prices"].values() for m in s})
    return {
        "generated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
        "latest": all_months[-1] if all_months else None,
        "months": all_months,
        "geos": geos,
        "source": {
            "prices": "Statistics Canada. Table 18-10-0245-01 Monthly average retail prices for selected products",
            "cpi": "Statistics Canada. Table 18-10-0004-01 Consumer Price Index, monthly, not seasonally adjusted",
            "licence": "Statistics Canada Open Licence",
        },
        "items": items,
        "cpi": cpi,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--months", type=int, default=25)
    ap.add_argument("--out", default=str(ROOT / "data" / "prices.json"))
    a = ap.parse_args()
    data = build(a.months)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    n = sum(len(s) for it in data["items"] for s in it["prices"].values())
    print(f"wrote {out} - {len(data['items'])} items, {n} prices, latest {data['latest']}")


if __name__ == "__main__":
    main()
