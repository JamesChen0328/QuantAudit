"""Preset update 2027-01-02: FTMO Verification, Apex legacy note, user-facing limitations."""
from __future__ import annotations

import glob
import json
import re
import unittest
from datetime import date, timedelta
from pathlib import Path

from quantaudit import load_replay_json, load_trades
from quantaudit.parsers import Trade
from quantaudit.propfirm import PROP_FIRM_PRESETS, simulate_prop_firm_days
from quantaudit.report import _default_rule_comparison
from quantaudit.rule_diff import compare_rule_sets, replay
from quantaudit.verdicts import BANNED_WORDS

ROOT = Path(__file__).resolve().parents[1]

EXPECTED = {
    "robust_momentum_180": (66.72, 66.71),
    "overfit_scalper_120": (1.13, 1.11),
    "replay": (100.0, 100.0),
}


def synthetic(pnls):
    # SYNTHETIC trades.
    return [Trade(timestamp=(date(2026, 1, 5) + timedelta(days=i)).isoformat(), symbol="X", side="long",
                  qty=1.0, entry_price=100.0, exit_price=100.0, pnl=float(p), return_pct=0.0,
                  notional=1000.0, commission=0.0) for i, p in enumerate(pnls)]


def indexed(seq):
    return [[(float(p), i)] for i, p in enumerate(seq)]


class PresetUpdateTests(unittest.TestCase):
    def test_ftmo_verification_rules(self):
        p = PROP_FIRM_PRESETS["ftmo_2step_phase1"]
        self.assertEqual(p["label"], "FTMO 2-Step (Phases 1 and 2)")
        v = p["additional_phases"][0]
        self.assertEqual(v["profit_target"], 5000.0)
        self.assertEqual(v["min_trading_days"], 4)
        self.assertNotIn("max_days", v)
        phase1 = [2500] * 4
        self.assertEqual(replay(indexed(phase1), p)["outcome"], "unresolved")
        self.assertEqual(replay(indexed(phase1 + [2500, 2500]), p)["outcome"], "unresolved")
        done = replay(indexed(phase1 + [1250] * 4), p)
        self.assertEqual((done["outcome"], done["day"]), ("pass", 8))
        # Verification resets to the original balance and applies the same loss limits.
        self.assertEqual(replay(indexed(phase1 + [-5000]), p)["outcome"], "max_daily_loss")
        self.assertEqual(replay(indexed(phase1 + [-4000, -4000, -2000]), p)["outcome"], "max_overall_loss")

    def test_ftmo_reference_values(self):
        logs = {
            "robust_momentum_180": load_trades(str(ROOT / "samples/robust_momentum_180.csv")),
            "overfit_scalper_120": load_trades(str(ROOT / "samples/overfit_scalper_120.csv")),
        }
        g = sorted(glob.glob(str(ROOT / "samples" / "sample_replay_*.json")))
        if g:
            logs["replay"] = load_replay_json(g)
        for name, (t, c) in logs.items():
            r = simulate_prop_firm_days(t, c, preset="ftmo_2step_phase1")
            self.assertEqual((r["pass_prob_pct"], r["payout"]["first_payout_prob_pct"]), EXPECTED[name], name)
            self.assertEqual([x["max_days"] for x in r["phases"]], [60, 60])
            self.assertEqual([x["seed"] for x in r["phases"]], [42, 44])
            self.assertEqual(r["pass_count"], r["phases"][1]["pass_count"])
        t, c = logs["robust_momentum_180"]
        first = simulate_prop_firm_days(t, c, preset="ftmo_2step_phase1", additional_phases=[])
        self.assertEqual(first["pass_prob_pct"], 68.24)
        self.assertEqual(first["payout"]["first_payout_prob_pct"], 68.23)
        cmp_ = compare_rule_sets(t, "ftmo_2step_phase1", {"preset": "ftmo_2step_phase1"},
                                 n_sims=300, starting_cash=c)
        short = simulate_prop_firm_days(t, c, preset="ftmo_2step_phase1", n_sims=300, include_payout=False)
        self.assertEqual(cmp_["old"]["pass_prob_pct"], short["pass_prob_pct"])

    def test_apex_legacy_availability(self):
        h = PROP_FIRM_PRESETS["apex_eod_50k"]["history"][0]
        self.assertIn("no longer generally sold since March 1, 2026", h["notes"])
        self.assertIn("limited promotions", h["notes"])
        self.assertNotIn("retired", h["notes"])
        self.assertEqual(h["valid_to"], "2026-03-01")
        self.assertTrue(h["may_return_in_promotions"])
        t, c = load_trades(str(ROOT / "samples/robust_momentum_180.csv"))
        r = _default_rule_comparison(t, c, 50, 42, 0.0, None)
        self.assertEqual(r["old"]["history_notes"], h["notes"])
        self.assertEqual(r["old"]["history_valid_to"], "2026-03-01")
        self.assertTrue(r["old"]["history_may_return_in_promotions"])

    def test_every_preset_lists_limitations(self):
        t = synthetic([100, 200, -50])
        for key, p in PROP_FIRM_PRESETS.items():
            entries = p["not_modelled"]
            self.assertTrue(entries, key)
            for e in entries:
                self.assertEqual(set(e), {"status", "scope", "text", "source_url", "source_urls"})
                self.assertIn(e["status"], ("not_modelled", "unconfirmed", "approximated"))
                self.assertIn(e["scope"], ("evaluation", "funded", "legacy", "all"))
                self.assertTrue(e["text"])
                if e["source_url"] is None:
                    self.assertEqual(e["source_urls"], [])
                else:
                    self.assertEqual(e["source_url"], e["source_urls"][0])
                for u in e["source_urls"]:
                    self.assertTrue(u.startswith("https://"))
                self.assertNotIn("gr" + "ok", e["text"].lower())
                for w in BANNED_WORDS:
                    pattern = r"\b" + re.escape(w) + r"\b"
                    self.assertIsNone(re.search(pattern, e["text"], re.I), (key, w))
            r = simulate_prop_firm_days(t, 100000, preset=key, n_sims=5, max_days=2)
            self.assertEqual(r["not_modelled"], entries)
            json.dumps(r)
            r["not_modelled"][0]["text"] = "changed"
            self.assertNotEqual(p["not_modelled"][0]["text"], "changed")

    def test_audit_unconfirmed_items_are_listed(self):
        required = {
            "apex_eod_50k": ["tier", "legacy evaluation rules began"],
            "fundednext_stellar_2step_100k": ["On-Demand", "minimum withdrawal"],
            "takeprofittrader_classic_50k": ["minimum trading days", "legacy evaluation rules began"],
            "lucidflex_50k": ["optional daily loss limit"],
        }
        for key, phrases in required.items():
            text = " ".join(e["text"] for e in PROP_FIRM_PRESETS[key]["not_modelled"]).lower()
            for phrase in phrases:
                self.assertIn(phrase.lower(), text, (key, phrase))
