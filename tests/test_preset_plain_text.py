import copy
import json
import unittest
from pathlib import Path

from quantaudit.import_presets import validate_preset

ROOT = Path(__file__).resolve().parent.parent


class PlainPresetTextTests(unittest.TestCase):
    def setUp(self):
        self.store = json.loads((ROOT / "quantaudit/data/prop_presets.json").read_text(encoding="utf-8"))

    def test_all_current_presets_use_plain_text(self):
        for key, preset in self.store["presets"].items():
            with self.subTest(key=key):
                self.assertEqual(validate_preset(key, preset), [])

    def test_snake_case_is_rejected_in_each_user_facing_field(self):
        key = "apex_eod_50k"
        base = self.store["presets"][key]
        setters = {
            "notes": lambda p, s: p.__setitem__("notes", s),
            "unverified": lambda p, s: p["unverified"].append(s),
            "not_modelled": lambda p, s: p["not_modelled"][0].__setitem__("text", s),
            "status_reason": lambda p, s: p.__setitem__("status_reason", s),
            "funded.notes": lambda p, s: p["funded"].__setitem__("notes", s),
            "funded.unverified": lambda p, s: p["funded"].setdefault("unverified", []).append(s),
            "history.notes": lambda p, s: p["history"][0].__setitem__("notes", s),
            "history.unverified": lambda p, s: p["history"][0].setdefault("unverified", []).append(s),
        }
        for name, setter in setters.items():
            with self.subTest(field=name):
                p = copy.deepcopy(base)
                setter(p, "This refers to max_days.")
                errors = validate_preset(key, p)
                self.assertTrue(any("max_days" in e and "plain language" in e for e in errors), errors)

        fee = next(x['challenge_fee'] for x in self.store['presets'].values() if x.get('challenge_fee'))
        p = copy.deepcopy(base)
        p['challenge_fee'] = copy.deepcopy(fee)
        p['challenge_fee']['notes'] = 'See max_days.'
        errors = validate_preset(key, p)
        self.assertTrue(any('challenge_fee.notes' in e and 'plain language' in e for e in errors), errors)

        for token in ("MAX_DAYS", "custom_field", "funded.trailing_lock_level", "max_daily_loss=1000"):
            p = copy.deepcopy(base)
            p["notes"] = "See " + token
            self.assertTrue(any("plain language" in e for e in validate_preset(key, p)), token)

        p = copy.deepcopy(self.store["presets"]["bulenox_qual_50k"])
        p["payout_unavailable_reason"] = "The min_profit value is unknown."
        errors = validate_preset("bulenox_qual_50k", p)
        self.assertTrue(any("min_profit" in e and "plain language" in e for e in errors), errors)

    def test_links_and_machine_readable_values_are_allowed(self):
        key = "ftmo_2step_phase1"
        p = copy.deepcopy(self.store["presets"][key])
        p["notes"] = "See https://example.com/help/some_rule?account_type=standard for details."
        p["source_url"] = "https://example.com/some_rule"
        self.assertEqual(validate_preset(key, p), [])
        p["notes"] += " The daily loss uses max_daily_loss."
        self.assertTrue(any("plain language" in e for e in validate_preset(key, p)))


if __name__ == "__main__":
    unittest.main()
