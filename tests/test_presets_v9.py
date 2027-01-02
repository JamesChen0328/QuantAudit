import json
import unittest
from pathlib import Path

from quantaudit import load_trades, simulate_prop_firm_days
import copy
from types import SimpleNamespace
from quantaudit.import_presets import REPUTATION_RE, validate_preset
from quantaudit.propfirm import _days_with_trades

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
    "traderscale_speedy_100k",
    "hyrotrader_one_step_100k",
    "breakout_1step_classic_100k",
    "daytraders_static_50k",
    "vest_evaluation_100k_10pct_6pct",
    "propr_classic_1step_100k",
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

    def test_traderscale_official_limits(self):
        p = self.presets["traderscale_speedy_100k"]
        for rules in (p, p["funded"]):
            self.assertEqual(rules["max_daily_loss"], 4000)
            self.assertEqual(rules["daily_loss_basis"], "initial")
            self.assertEqual(rules["max_overall_loss"], 8000)
            self.assertEqual(rules["drawdown_mode"], "trailing")
            self.assertEqual(rules["trailing_lock_level"], 100000)
        f = p["funded"]
        self.assertEqual(f["min_profit"], 250)
        self.assertEqual(f["withdrawal"]["minimum"], 250)
        self.assertEqual(f["min_trading_days"], 10)
        self.assertEqual(f["min_calendar_days_after_first_trade"], 30)
        self.assertEqual(f["consistency"], {"type": "best_day_share_of_profit", "cap": 0.4, "strict": True})

    def test_batch_five_markets_and_validation(self):
        crypto = {
            "hyrotrader_one_step_100k",
            "breakout_1step_classic_100k",
            "vest_evaluation_100k_10pct_6pct",
            "propr_classic_1step_100k",
        }
        for key in crypto:
            self.assertEqual(self.presets[key]["market"], "crypto")
            self.assertTrue(any(
                "date recorded" in e["text"] and "weekends" in e["text"]
                for e in self.presets[key]["not_modelled"]
            ))
        self.assertEqual(self.presets["daytraders_static_50k"]["market"], "futures")
        schema = json.loads((ROOT / "docs/prop_presets.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(schema["$defs"]["preset"]["properties"]["market"]["enum"], ["futures", "cfd", "crypto"])
        fmt = (ROOT / "docs/prop_presets_format.md").read_text(encoding="utf-8")
        identity = next(line for line in fmt.splitlines() if line.startswith("- **Identity**:"))
        self.assertIn('"crypto"', identity)
        for market in ("futures", "cfd", "crypto"):
            key = "hyrotrader_one_step_100k"
            p = copy.deepcopy(self.presets[key])
            p["market"] = market
            self.assertEqual(validate_preset(key, p), [])
        key = "hyrotrader_one_step_100k"
        p = copy.deepcopy(self.presets[key])
        p["market"] = "unknown"
        self.assertTrue(any("market must be" in e for e in validate_preset(key, p)))
        for key, reset in (
            ("hyrotrader_one_step_100k", "00:00 UTC"),
            ("breakout_1step_classic_100k", "00:30 UTC"),
            ("propr_classic_1step_100k", "00:00 UTC"),
        ):
            self.assertTrue(any(reset in e["text"] for e in self.presets[key]["not_modelled"]))

    def test_batch_five_daily_loss_and_payout_thresholds(self):
        expected = {
            "hyrotrader_one_step_100k": (4000, "initial", 31.25),
            "breakout_1step_classic_100k": (3000, "day_start", 62.50),
            "vest_evaluation_100k_10pct_6pct": (None, None, 1.25),
            "propr_classic_1step_100k": (3000, "day_start", 20),
        }
        for key, (loss, basis, minimum) in expected.items():
            p = self.presets[key]
            for rules in (p, p["funded"]):
                self.assertEqual(rules.get("max_daily_loss"), loss)
                self.assertEqual(rules.get("daily_loss_basis"), basis)
            self.assertEqual(p["funded"]["withdrawal"]["minimum"], minimum)
        daytraders = self.presets["daytraders_static_50k"]
        self.assertEqual(daytraders["account_size"], 50000)
        self.assertIsNone(daytraders["max_daily_loss"])
        self.assertEqual(daytraders["funded"]["min_profit"], 2600)
        self.assertEqual(daytraders["funded"]["withdrawal"], {"retain": 2000, "minimum": 500, "max_amount": 2000})

    def test_crypto_days_include_weekends_using_recorded_dates(self):
        trades = [
            SimpleNamespace(timestamp="2027-01-02T00:15:00+08:00", pnl=100),
            SimpleNamespace(timestamp="2027-01-02T12:00:00+08:00", pnl=50),
            SimpleNamespace(timestamp="2027-01-03T12:00:00+08:00", pnl=-20),
        ]
        days, undated = _days_with_trades(trades)
        self.assertEqual(days, [[100.0, 50.0], [-20.0]])
        self.assertEqual(undated, 0)
        for key in ("hyrotrader_one_step_100k", "breakout_1step_classic_100k",
                    "vest_evaluation_100k_10pct_6pct", "propr_classic_1step_100k"):
            result = simulate_prop_firm_days(trades, preset=key, starting_cash=100000, n_sims=100, seed=42)
            self.assertNotIn("error", result)
            self.assertEqual(result["rules"]["account_size"], 100000)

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
