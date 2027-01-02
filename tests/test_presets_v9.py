import json
import unittest
from pathlib import Path

from quantaudit import load_trades, simulate_prop_firm_days
from quantaudit.import_presets import REPUTATION_RE

ROOT = Path(__file__).resolve().parent.parent
NEW = [
    "brightfunded_2step_bright_100k",
    "aquafunded_2step_standard_100k",
    "fortraders_classic_100k",
    "funded_family_one_velocity_100k",
    "audacity_ability_challenge_100k",
    "atlas_funded_2step_100k",
    "funded_trader_markets_2step_plus_100k",
    "atmos_funded_2step_standard_100k",
]
UPDATED = ["rzr_funded_enhanced_2step_100k"]


class TestPresetsV9(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.presets = json.loads((ROOT / "quantaudit/data/prop_presets.json").read_text(encoding="utf-8"))["presets"]
        cls.screening = set(cls.presets)

    def test_new_and_updated_presets_simulate_payouts(self):
        trades, cash = load_trades(str(ROOT / "samples/robust_momentum_180.csv"))
        doc = (ROOT / "docs/reference_numbers_v9.md").read_text(encoding="utf-8")
        for key in NEW + UPDATED:
            with self.subTest(key=key):
                p = self.presets[key]
                self.assertIn(key, doc)
                self.assertTrue(p["payout_available"])
                self.assertIsNone(p["payout_unavailable_reason"])
                self.assertNotIn("screening", p)
                self.assertIn(key, self.screening)
                result = simulate_prop_firm_days(trades, preset=key, starting_cash=float(cash or 100000), n_sims=100, seed=42)
                self.assertNotIn("error", result)
                self.assertIsNotNone(result["payout"]["first_payout_prob_pct"])
                public = " ".join(
                    [p["notes"], *p["unverified"], p["funded"].get("notes", ""), (p.get("challenge_fee") or {}).get("notes", "")]
                    + [e["text"] for e in p["not_modelled"]]
                )
                self.assertIsNone(REPUTATION_RE.search(public), (key, public))

    def test_confirmed_and_missing_payout_rules(self):
        audacity = self.presets["audacity_ability_challenge_100k"]
        self.assertEqual(audacity["funded"]["max_daily_loss"], 5000)
        self.assertIn("https://audacity.capital/terms-and-conditions/", audacity["funded"]["source_urls"])
        orion = self.presets["orion_funded_standard_100k"]
        self.assertFalse(orion["payout_available"])
        self.assertIsNone(orion["funded"])
        self.assertIn("doesn't publish a minimum payout", orion["payout_unavailable_reason"])
        trades, cash = load_trades(str(ROOT / "samples/robust_momentum_180.csv"))
        result = simulate_prop_firm_days(trades, preset="orion_funded_standard_100k", starting_cash=float(cash or 100000), n_sims=100, seed=42)
        self.assertFalse(result["payout"]["available"])
        self.assertIsNone(result["payout"]["first_payout_prob_pct"])
        self.assertTrue(any(e["status"] == "unconfirmed" and e["scope"] == "funded" for e in orion["not_modelled"]))
        rzr = self.presets["rzr_funded_enhanced_2step_100k"]["funded"]
        self.assertEqual(rzr["withdrawal"]["minimum"], 20)
        self.assertEqual(rzr["min_profitable_days"], 3)
        self.assertEqual(rzr["profitable_day_min"], 500)
        for key in ("bulenox_qual_50k", "bem_funding_one_100k", "traders_launch_premium_100k"):
            self.assertFalse(self.presets[key]["payout_available"])
        for key in ("rzr_funded_enhanced_2step_100k", "funded_family_one_velocity_100k"):
            self.assertTrue(self.presets[key]["payout_available"])

    def test_new_preset_reference_numbers(self):
        doc = (ROOT / "docs/reference_numbers_v9.md").read_text(encoding="utf-8")
        trades, cash = load_trades(str(ROOT / "samples/robust_momentum_180.csv"))
        for key in NEW + UPDATED + ["orion_funded_standard_100k"]:
            with self.subTest(key=key):
                tick = chr(96)
                rows = [line for line in doc.splitlines() if line.startswith("| " + tick + key + tick + " |")]
                self.assertEqual(len(rows), 1)
                cells = [c.strip() for c in rows[0].strip("|").split("|")]
                result = simulate_prop_firm_days(trades, preset=key, starting_cash=float(cash or 100000), n_sims=10000, seed=42, include_payout=True)
                self.assertEqual(cells[1], format(result["pass_prob_pct"], ".2f") + "%")
                payout = result["payout"]["first_payout_prob_pct"]
                self.assertEqual(cells[2], "n/a" if payout is None else format(payout, ".2f") + "%")


if __name__ == "__main__":
    unittest.main()
