"""Landed-cost math for TariffPilot. Same formulas as engine.js and the dbt models.

Pure functions, standard library only, so the Lambda package needs no dependencies.
"""
from __future__ import annotations

BASE_SCENARIO = {
    "surtax": {},          # extra % on customs value, by origin country code
    "fxShockPct": 0.0,     # + = CAD weakens vs every foreign currency
    "freightPct": 0.0,
    "indiaDeal": False,    # India–Canada CEPA: MFN duty on India-origin goods -> 0
    "targetMargin": 0.32,
}

RISK_ROUTE = {"low": 0, "medium": 15, "high": 30}


def r2(x: float) -> float:
    # match JavaScript Math.round(x*100)/100 (round half up), not Python's banker's rounding
    import math
    return math.floor(x * 100 + 0.5) / 100


def merge(sc: dict | None) -> dict:
    out = dict(BASE_SCENARIO)
    out.update(sc or {})
    out["surtax"] = dict(out.get("surtax") or {})
    return out


def landed_cost(offer: dict, product: dict, fx: dict, sc: dict | None = None) -> dict:
    sc = merge(sc)
    if offer["currency"] == "CAD":
        rate = 1.0
    else:
        base = fx.get(offer["currency"])
        if not base:
            raise ValueError(f"No FX rate for {offer['currency']}")
        rate = base * (1 + sc["fxShockPct"] / 100)
    value = offer["unitCost"] * rate
    freight = offer["freightPerKg"] * product["kgPerUnit"] * (1 + sc["freightPct"] / 100)
    duty_rate = 0.0 if (sc["indiaDeal"] and offer["origin"] == "IN") else offer["dutyRate"]
    duty = value * duty_rate
    surtax_rate = sc["surtax"].get(offer["origin"], 0) / 100
    surtax = value * surtax_rate
    insurance = value * 0.005
    brokerage = offer["brokeragePerOrder"] / offer["unitsPerOrder"]
    total = value + freight + duty + surtax + insurance + brokerage
    return {"fx_rate": rate, "value": r2(value), "freight": r2(freight), "duty": r2(duty), "surtax": r2(surtax),
            "insurance": r2(insurance), "brokerage": r2(brokerage), "total": r2(total)}


def risk_score(o: dict) -> int:
    r = min(40, max(0, (o["leadDays"] - 7) * 0.8))
    r += RISK_ROUTE.get(o.get("routeRisk", "low"), 0)
    r += 10 if o["minOrderUnits"] > 2000 else 0
    r += 15 if o.get("newSupplier") else 0
    return round(min(100, r))


def status(margin: float, target: float) -> str:
    if margin < 0:
        return "losing"
    if margin < target - 0.08:
        return "thin"
    if margin < target:
        return "watch"
    return "healthy"


def evaluate(catalog: dict, fx: dict, sc: dict | None = None) -> list[dict]:
    sc = merge(sc)
    rows = []
    for p in catalog["products"]:
        cur = next(o for o in p["offers"] if o["id"] == p["currentOffer"])
        lc = landed_cost(cur, p, fx, sc)
        margin = (p["shelfPrice"] - lc["total"]) / p["shelfPrice"]
        opts = sorted(
            ({"offer": o, "landed": landed_cost(o, p, fx, sc), "risk": risk_score(o)} for o in p["offers"]),
            key=lambda x: x["landed"]["total"],
        )
        for x in opts:
            x["margin"] = (p["shelfPrice"] - x["landed"]["total"]) / p["shelfPrice"]
        best, switch = opts[0], None
        if best["offer"]["id"] != cur["id"]:
            saving = (lc["total"] - best["landed"]["total"]) / lc["total"]
            rescue = margin < 0 and best["margin"] > 0
            if saving >= 0.05 and (best["risk"] <= risk_score(cur) + 15 or rescue):
                switch = {"offer": best["offer"]["id"], "supplier": best["offer"]["supplier"], "saving": saving,
                          "per_year": r2((lc["total"] - best["landed"]["total"]) * p["unitsPerYear"])}
        rows.append({"sku": p["sku"], "name": p["name"], "landed": lc, "shelf": p["shelfPrice"], "margin": margin,
                     "status": status(margin, sc["targetMargin"]),
                     "price_for_target": r2(lc["total"] / (1 - sc["targetMargin"])), "switch": switch})
    return rows


def alerts(rows: list[dict], sc: dict | None = None) -> list[dict]:
    sc = merge(sc)
    out = []
    for e in rows:
        if e["status"] == "losing":
            out.append({"level": "critical", "sku": e["sku"],
                        "text": f"{e['name']} loses ${abs(e['shelf'] - e['landed']['total']):.2f} per unit "
                                f"(landed ${e['landed']['total']:.2f} vs shelf ${e['shelf']:.2f})."})
        elif e["status"] == "thin":
            out.append({"level": "high", "sku": e["sku"],
                        "text": f"{e['name']} margin is {e['margin'] * 100:.0f}% (target {sc['targetMargin'] * 100:.0f}%). "
                                f"Price for target: ${e['price_for_target']:.2f}."})
        if e["switch"]:
            s = e["switch"]
            out.append({"level": "opportunity", "sku": e["sku"],
                        "text": f"Switch {e['name']} to {s['supplier']}: saves {s['saving'] * 100:.0f}% (~${s['per_year']:,.0f}/yr)."})
    order = {"critical": 0, "high": 1, "opportunity": 2}
    return sorted(out, key=lambda a: order[a["level"]])
