"""TariffPilot weekly alert Lambda.

Trigger: EventBridge schedule (Mondays 07:00 Pacific).
1. Read catalog.json and scenario.json from S3.
2. Fetch the latest Bank of Canada exchange rates (Valet API, public data).
3. Re-price every product, find margin breaches and supplier switches.
4. Write a dated snapshot back to S3 and email the owner through SNS if anything needs attention.

Environment variables: BUCKET, SNS_TOPIC_ARN, (optional) CATALOG_KEY, SCENARIO_KEY.
Runs locally without AWS: `python handler.py --local` (uses ../sample and prints the email).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import urllib.request

import landed_cost as lc

CURRENCIES = ["USD", "EUR", "INR", "TRY", "CNY"]
VALET = "https://www.bankofcanada.ca/valet/observations/{}/json?recent=1"


def fetch_fx(timeout: int = 10) -> tuple[dict, str]:
    series = ",".join(f"FX{c}CAD" for c in CURRENCIES)
    with urllib.request.urlopen(VALET.format(series), timeout=timeout) as r:
        data = json.load(r)
    obs = data["observations"][-1]
    rates = {k[2:5]: float(v["v"]) for k, v in obs.items() if k.startswith("FX")}
    rates["CAD"] = 1.0
    return rates, obs["d"]


def build_email(rows: list[dict], al: list[dict], fx_date: str, scenario_name: str) -> str:
    at_risk = sum(1 for r in rows if r["status"] != "healthy")
    lines = [f"TariffPilot weekly check — Bank of Canada rates of {fx_date}, scenario: {scenario_name}",
             f"{at_risk} of {len(rows)} products are below your target margin.", ""]
    icon = {"critical": "🔴", "high": "🟠", "opportunity": "🟢"}
    lines += [f"{icon[a['level']]} {a['text']}" for a in al]
    lines += ["", "Open your dashboard to try other scenarios."]
    return "\n".join(lines)


def run(catalog: dict, scenario: dict, fx: dict, fx_date: str) -> dict:
    rows = lc.evaluate(catalog, fx, scenario)
    al = lc.alerts(rows, scenario)
    return {"run_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "fx_date": fx_date, "fx": fx,
            "scenario": scenario.get("name", "custom"), "products_checked": len(rows), "rows": rows, "alerts": al,
            "email": build_email(rows, al, fx_date, scenario.get("name", "custom"))}


def lambda_handler(event, context):  # pragma: no cover - needs AWS
    import boto3  # available in the Lambda runtime

    s3, sns = boto3.client("s3"), boto3.client("sns")
    bucket = os.environ["BUCKET"]
    get = lambda key: json.loads(s3.get_object(Bucket=bucket, Key=key)["Body"].read())
    catalog = get(os.environ.get("CATALOG_KEY", "catalog.json"))
    scenario = get(os.environ.get("SCENARIO_KEY", "scenario.json"))
    fx, fx_date = fetch_fx()
    result = run(catalog, scenario, fx, fx_date)
    s3.put_object(Bucket=bucket, Key=f"snapshots/{fx_date}.json", Body=json.dumps(result, indent=1).encode(),
                  ContentType="application/json")
    sent = False
    if result["alerts"]:
        sns.publish(TopicArn=os.environ["SNS_TOPIC_ARN"], Subject="TariffPilot: margins need attention",
                    Message=result["email"])
        sent = True
    return {"products_checked": result["products_checked"], "alerts": len(result["alerts"]), "email_sent": sent,
            "fx_date": fx_date}


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    sample = os.path.join(here, "..", "sample")
    catalog = json.load(open(os.path.join(sample, "catalog.json"), encoding="utf-8"))
    scenario = json.load(open(os.path.join(sample, "scenario.json"), encoding="utf-8"))
    try:
        fx, fx_date = fetch_fx()
    except Exception as e:  # offline: use the saved rates
        print(f"(offline: {e.__class__.__name__}, using saved 2026-12-14 rates)", file=sys.stderr)
        fx, fx_date = {"USD": 1.4428, "EUR": 1.5506, "INR": 0.01565, "TRY": 0.0282, "CNY": 0.2155, "CAD": 1.0}, "2026-12-14"
    print(run(catalog, scenario, fx, fx_date)["email"])
