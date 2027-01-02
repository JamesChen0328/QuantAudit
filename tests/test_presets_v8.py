"""Tests for v8 presets and strict funded/payout field validation."""
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from quantaudit import PROP_FIRM_PRESETS, load_trades, simulate_prop_firm_days
from quantaudit.import_presets import (
    FUNDED_FIELDS, WITHDRAWAL_FIELDS, CONSISTENCY_FIELDS, KNOWN_PRESET_FIELDS,
    import_intake_file, validate_preset, validate_store,
)

ROOT = Path(__file__).resolve().parent.parent
STORE_PATH = ROOT / "quantaudit" / "data" / "prop_presets.json"
KEYS = [
    "blueberry_funded_prime_100k",
    "fundedelite_2step_free_retry_100k",
    "orion_funded_standard_100k",
    "moneta_funded_2step_100k",
    "rzr_funded_enhanced_2step_100k",
    "bem_funding_one_100k",
    "iq_capital_core_cfd_50k",
    "city_traders_imperium_2step_100k",
    "traders_launch_premium_100k",
]
UNAVAILABLE = [
    "orion_funded_standard_100k",
    "rzr_funded_enhanced_2step_100k",
    "bem_funding_one_100k",
    "traders_launch_premium_100k",
]


class TestPresetsV8(unittest.TestCase):
    def test_new_presets_simulate_and_screening_is_internal(self):
        store = json.loads(STORE_PATH.read_text(encoding="utf-8"))
        screening = set(KEYS)
        mom, cash = load_trades(str(ROOT / "samples" / "robust_momentum_180.csv"))
        doc = (ROOT / "docs" / "reference_numbers_v8.md").read_text(encoding="utf-8")
        for k in KEYS:
            with self.subTest(k=k):
                p = store["presets"][k]
                self.assertNotIn("screening", p)
                self.assertIn(k, screening)
                self.assertIn(k, doc)
                res = simulate_prop_firm_days(mom, preset=k, starting_cash=float(cash or 100000), n_sims=100, seed=42)
                self.assertNotIn("error", res)
                if k in UNAVAILABLE:
                    self.assertFalse(res["payout"]["available"])
                    self.assertIsNone(res["payout"]["first_payout_prob_pct"])
                else:
                    self.assertIsNotNone(res["payout"]["first_payout_prob_pct"])
        self.assertEqual(PROP_FIRM_PRESETS["city_traders_imperium_2step_100k"]["daily_loss_basis"], "initial")
        self.assertEqual(PROP_FIRM_PRESETS["city_traders_imperium_2step_100k"]["funded"]["daily_loss_basis"], "initial")
        self.assertEqual(PROP_FIRM_PRESETS["traders_launch_premium_100k"]["additional_phases"][0]["profit_target"], 1000)

    def test_unknown_funded_and_payout_fields_rejected(self):
        base = PROP_FIRM_PRESETS["blueberry_funded_prime_100k"]
        self.assertEqual(validate_preset(base["key"], base), [])
        mutations = {
            "funded typo": lambda p: p["funded"].update({"min_profitt": 100}),
            "funded alias": lambda p: p["funded"].update({"min_calendar_days": 14}),
            "withdrawal": lambda p: p["funded"]["withdrawal"].update({"keep_buffer": 500}),
            "consistency": lambda p: p["funded"].update({"consistency": {"type": "best_day_share_of_profit", "cap": 0.5, "extra": 1}}),
            "top level": lambda p: p.update({"minimum_payout": 100}),
            "top payout object": lambda p: p.update({"payout": {"minimum": 100}}),
            "phase": lambda p: p["additional_phases"][0].update({"min_calendar_days": 10}),
            "history rules": lambda p: p["history"].append({"rules": {"funded": {"buffer_above_start": 100}}}),
            "history changes": lambda p: p["history"].append({"changes": {"payout_minimum": 100}}),
        }
        for name, mutate in mutations.items():
            with self.subTest(name=name):
                p = copy.deepcopy(base)
                mutate(p)
                errs = validate_preset(p["key"], p)
                self.assertTrue(any("unknown" in e for e in errs), errs)

        unavailable = copy.deepcopy(PROP_FIRM_PRESETS["orion_funded_standard_100k"])
        unavailable["funded"] = {"minimum_withdrawal": 100}
        self.assertTrue(any("unknown" in e for e in validate_preset(unavailable["key"], unavailable)))

    def test_unknown_fields_block_import_and_cli_validation(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            original = STORE_PATH.read_text(encoding="utf-8")
            store = td / "store.json"
            store.write_text(original, encoding="utf-8")
            intake = td / "intake.json"
            p = copy.deepcopy(PROP_FIRM_PRESETS["blueberry_funded_prime_100k"])
            p["key"] = "example_unknown_payout_100k"
            p["funded"]["first_payout_days"] = 10
            intake.write_text(json.dumps({"presets": {p["key"]: p}}), encoding="utf-8")
            added, errors = import_intake_file(intake, store_path=store)
            self.assertEqual(added, [])
            self.assertTrue(any("first_payout_days" in e for e in errors), errors)
            self.assertEqual(store.read_text(encoding="utf-8"), original)

            data = json.loads(original)
            data["presets"]["blueberry_funded_prime_100k"]["funded"]["withdrawal"]["maximum"] = 500
            self.assertTrue(validate_store(data))
            store.write_text(json.dumps(data), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, "-m", "quantaudit.import_presets", "--validate", "--store", str(store)],
                cwd=str(ROOT), capture_output=True, text=True,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("maximum", proc.stderr)

    def test_validator_fields_match_schema(self):
        defs = json.loads((ROOT / "docs" / "prop_presets.schema.json").read_text(encoding="utf-8"))["$defs"]
        self.assertEqual(set(FUNDED_FIELDS), set(defs["funded_rules"]["oneOf"][1]["properties"]))
        self.assertEqual(set(WITHDRAWAL_FIELDS), set(defs["withdrawal_rules"]["oneOf"][1]["properties"]))
        self.assertEqual(set(CONSISTENCY_FIELDS), set(defs["consistency_rule"]["oneOf"][1]["properties"]))
        self.assertEqual(set(KNOWN_PRESET_FIELDS), set(defs["preset"]["properties"]))
