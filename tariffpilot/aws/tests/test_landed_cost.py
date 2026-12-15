"""Run: python -m unittest discover -s aws/tests   (from the tariffpilot folder)

The golden file is exported from the JavaScript engine, so these tests prove the Lambda
and the browser demo give the same answer for every scenario.
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambda"))
import landed_cost as lc  # noqa: E402
import handler  # noqa: E402

GOLD = json.load(open(os.path.join(HERE, "golden.json"), encoding="utf-8"))
CATALOG = json.load(open(os.path.join(HERE, "..", "sample", "catalog.json"), encoding="utf-8"))


class MatchesJavaScript(unittest.TestCase):
    def test_every_preset_matches_js_engine(self):
        for preset in GOLD["presets"]:
            rows = lc.evaluate(CATALOG, GOLD["fx"], preset["sc"])
            for got, want in zip(rows, GOLD["golden"][preset["key"]]):
                with self.subTest(preset=preset["key"], sku=want["sku"]):
                    self.assertAlmostEqual(got["landed"]["total"], want["total"], places=2)
                    self.assertEqual(got["status"], want["status"])
                    self.assertEqual(got["switch"]["offer"] if got["switch"] else None, want["switch"])


class Rules(unittest.TestCase):
    def test_cad_priced_goods_ignore_fx_shock(self):
        p = next(x for x in CATALOG["products"] if x["sku"] == "HON-500")
        ca = next(o for o in p["offers"] if o["origin"] == "CA")
        self.assertEqual(lc.landed_cost(ca, p, GOLD["fx"], {"fxShockPct": 15})["value"], 5.6)

    def test_missing_rate_raises(self):
        with self.assertRaises(ValueError):
            lc.landed_cost({"currency": "XYZ", "unitCost": 1}, {"kgPerUnit": 1}, GOLD["fx"])

    def test_email_lists_losses_first(self):
        sc = dict(json.load(open(os.path.join(HERE, "..", "sample", "scenario.json"), encoding="utf-8")))
        out = handler.run(CATALOG, sc, GOLD["fx"], "2026-12-14")
        self.assertEqual(out["alerts"][0]["level"], "critical")
        self.assertIn("🔴", out["email"].splitlines()[3])
        self.assertEqual(out["products_checked"], 13)


if __name__ == "__main__":
    unittest.main()
