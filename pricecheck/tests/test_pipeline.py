import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import fetch_statcan as F
import validate as V

ROOT = Path(__file__).resolve().parents[1]


def test_coord_pads_to_ten_dimensions():
    assert F.coord(10, 20) == "10.20.0.0.0.0.0.0.0.0"


def test_parse_points_keeps_months_and_drops_suppressed():
    resp = [{"status": "SUCCESS", "object": {"coordinate": "10.20.0.0.0.0.0.0.0.0", "vectorDataPoint": [
        {"refPer": "2026-09-01", "value": 5.61}, {"refPer": "2026-10-01", "value": None}]}},
        {"status": "FAILED", "object": "bad coordinate"}]
    assert F.parse_points(resp) == {"10.20.0.0.0.0.0.0.0.0": {"2026-09": 5.61}}


def test_members_by_name():
    meta = {"object": {"dimension": [{"member": [{"memberNameEn": "Canada ", "memberId": 11}]}]}}
    assert F.members_by_name(meta, 0) == {"Canada": 11}


def test_published_data_passes_validation():
    d = json.loads((ROOT / "data" / "prices.json").read_text(encoding="utf-8"))
    assert V.check(d) == []


def test_validation_catches_bad_data():
    d = {"months": ["2026-01"], "latest": "2026-02", "cpi": {}, "items": [
        {"id": "x", "prices": {"Canada": {"2026-01": 0}}}]}
    errs = V.check(d)
    assert any("13 months" in e for e in errs) and any("non-positive" in e for e in errs) and any("CPI" in e for e in errs)


def test_catalog_ids_unique_and_member_ids_valid():
    c = json.loads((ROOT / "pipeline" / "catalog.json").read_text(encoding="utf-8"))
    ids = [i["id"] for i in c["items"]]
    assert len(ids) == len(set(ids))
    assert all(isinstance(i["m"], int) and i["kg"] > 0 and i["fa"] for i in c["items"])
