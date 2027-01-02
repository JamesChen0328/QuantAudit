"""Round 5: additional prop-firm presets and generalised rule mechanics.

Synthetic examples below are invented solely for testing.
"""
from __future__ import annotations

import copy
import json
import re
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from quantaudit import load_trades
from quantaudit.parsers import Trade
from quantaudit.propfirm import PROP_FIRM_PRESETS, _can_pass, _simulate_payout, simulate_prop_firm_days
from quantaudit.rule_diff import compare_rule_sets, replay
from quantaudit.verdicts import BANNED_WORDS

ROOT = Path(__file__).resolve().parents[1]
NEW = {
    "tradeify_select_50k": "tradeify.co",
    "fundednext_stellar_2step_100k": "fundednext.com",
    "myfundedfutures_rapid_50k": "myfundedfutures.com",
    "takeprofittrader_classic_50k": "takeprofittraderhelp.zendesk.com",
    "lucidflex_50k": "lucidtrading.com",
}


def days(*seq):
    out = []
    i = 0
    for d in seq:
        row = []
        for p in (d if isinstance(d, (list, tuple)) else [d]):
            row.append((float(p), i))
            i += 1
        out.append(row)
    return out


def trades_from(seq):
    out = []
    for i, d in enumerate(seq):
        for p in (d if isinstance(d, (list, tuple)) else [d]):
            out.append(Trade(timestamp=(date(2026, 1, 5) + timedelta(days=i)).isoformat(), symbol="X",
                             side="long", qty=1.0, entry_price=100.0, exit_price=100.0, pnl=float(p),
                             return_pct=0.0, notional=1000.0, commission=0.0))
    return out


def funded_result(key_or_rules, seq, acct=50000.0):
    """SYNTHETIC deterministic funded path, following seq in order."""
    f = PROP_FIRM_PRESETS[key_or_rules]["funded"] if isinstance(key_or_rules, str) else key_or_rules
    f = dict(f, max_days=len(seq))
    ds = [[float(p) for p in (d if isinstance(d, (list, tuple)) else [d])] for d in seq]

    class Fixed:
        def integers(self, low, high, size):
            return np.tile(np.arange(size[1]), (size[0], 1))

    fake = SimpleNamespace(random=SimpleNamespace(default_rng=lambda seed: Fixed()), median=np.median)
    with patch("quantaudit.propfirm.np", fake):
        return _simulate_payout(ds, np.zeros((1, 1), dtype=int), ["pass"], {}, f, acct, 0.0,
                                trades_from(seq), 42)


def passed(r):
    return r["first_payout_count"] == 1


class MechanicsTests(unittest.TestCase):
    def setUp(self):
        # SYNTHETIC rule set.
        self.r = dict(account_size=50000.0, profit_target=10000.0, max_daily_loss=None,
                      drawdown_mode="trailing", trailing_basis="eod", trailing_lock_level=None,
                      max_overall_loss=2000.0, min_trading_days=1, consistency=None, max_days=30)

    def test_eod_floor_enforced_during_day(self):
        # Day 1 ends +1,500: floor becomes 49,500. Day 2 dips to 49,500 and recovers.
        seq = days(1500, [-2000, 2100])
        for basis in ("eod", "eod_realtime"):
            r = {**self.r, "trailing_basis": basis}
            self.assertEqual(replay(seq, r)["outcome"], "max_overall_loss")
            self.assertEqual(replay(seq, r)["day"], 2)
        close = {**self.r, "breach_check": "eod"}
        self.assertEqual(replay(seq, close)["outcome"], "unresolved")

    def test_intraday_peak_does_not_raise_eod_floor(self):
        seq = days([1500, -2500])
        self.assertEqual(replay(seq, {**self.r, "trailing_basis": "eod_realtime"})["outcome"], "unresolved")
        self.assertEqual(replay(seq, {**self.r, "trailing_basis": "intraday"})["outcome"], "max_overall_loss")

    def test_close_only_checks_in_monte_carlo_and_funded(self):
        # Two identical SYNTHETIC days: fall to the floor, then recover.
        t = trades_from([[-2000, 2100], [-2000, 2100]])
        opts = dict(self.r)
        real = simulate_prop_firm_days(t, 50000, preset=None, n_sims=20, include_payout=False, **opts)
        close = simulate_prop_firm_days(t, 50000, preset=None, n_sims=20, include_payout=False,
                                        **{**opts, "breach_check": "eod", "profit_target": 300})
        self.assertEqual(real["fail_prob_by_rule_pct"]["max_overall_loss"], 100)
        self.assertEqual(close["pass_prob_pct"], 100)
        self.assertEqual(close["median_days_to_pass"], 3)
        alias = simulate_prop_firm_days(t, 50000, preset=None, n_sims=20, include_payout=False,
                                        **{**opts, "trailing_basis": "eod_realtime"})
        self.assertEqual(alias["pass_count"], real["pass_count"])
        self.assertEqual(alias["fail_prob_by_rule_pct"], real["fail_prob_by_rule_pct"])
        f = copy.deepcopy(PROP_FIRM_PRESETS["tradeify_select_50k"]["funded"])
        f.update(min_profitable_days=0)
        seq = [[-2000, 3000]]
        self.assertFalse(passed(funded_result(f, seq)))
        self.assertTrue(passed(funded_result({**f, "breach_check": "eod"}, seq)))
        bad = simulate_prop_firm_days(t, 50000, preset=None, n_sims=5, breach_check="weekly", **opts)
        self.assertIn("error", bad)

    def test_configurable_and_strict_consistency(self):
        for cap in (0.30, 0.40, 0.50):
            c = {"type": "best_day_share_of_profit", "cap": cap}
            best = 3000 * cap
            self.assertTrue(_can_pass(53000, 50000, 3000, 3, 1, best, c))
            self.assertFalse(_can_pass(53000, 50000, 3000, 3, 1, best + 1, c))
            self.assertFalse(_can_pass(53000, 50000, 3000, 3, 1, best, {**c, "strict": True}))

    def test_sequential_phases_reset_and_override(self):
        # SYNTHETIC: 600 per day. Phase 1 target 1,000 needs 2 days; phase 2 starts again.
        r = {**self.r, "drawdown_mode": "static", "profit_target": 1000,
             "additional_phases": [{"phase_label": "Phase 2", "profit_target": 1000}]}
        one = days(600, 600, 600)
        self.assertEqual(replay(one, r)["outcome"], "unresolved")
        two = replay(days(600, 600, 600, 600), r)
        self.assertEqual((two["outcome"], two["day"]), ("pass", 4))

        t = trades_from([600, 600])
        sim = simulate_prop_firm_days(t, 50000, preset=None, n_sims=30, include_payout=False, **r)
        self.assertEqual(sim["pass_prob_pct"], 100)
        self.assertEqual(sim["median_days_to_pass"], 4)
        self.assertEqual([p["label"] for p in sim["phases"]], ["Phase 1", "Phase 2"])
        self.assertEqual([p["seed"] for p in sim["phases"]], [42, 44])
        off = simulate_prop_firm_days(t, 50000, preset=None, n_sims=30, include_payout=False,
                                      **{**r, "additional_phases": []})
        self.assertEqual(off["median_days_to_pass"], 2)
        self.assertNotIn("phases", off)

    def test_second_phase_failure_is_counted(self):
        # SYNTHETIC phase 2 has an impossible target within a 1-day horizon... use a loss below.
        t = trades_from([600, 700, -2500])
        r = {**self.r, "drawdown_mode": "static", "profit_target": 1000, "max_days": 10,
             "additional_phases": [{"profit_target": 1000, "max_days": 10}]}
        sim = simulate_prop_firm_days(t, 50000, preset=None, n_sims=300, include_payout=False, **r)
        p1, p2 = sim["phases"]
        self.assertGreater(p1["pass_count"], p2["pass_count"])
        self.assertEqual(sim["pass_count"], p2["pass_count"])
        total = sim["pass_prob_pct"] + sim["unresolved_pct"] + sum(sim["fail_prob_by_rule_pct"].values())
        self.assertAlmostEqual(total, 100, places=1)
        cmp_ = compare_rule_sets(t, {**r, "profit_target": 1000}, r, n_sims=300, starting_cash=50000)
        self.assertEqual(cmp_["new"]["pass_prob_pct"], sim["pass_prob_pct"])

    def test_withdrawal_constraints(self):
        # SYNTHETIC funded rules derived from a preset.
        f = copy.deepcopy(PROP_FIRM_PRESETS["lucidflex_50k"]["funded"])
        f["min_profitable_days"] = 0
        self.assertFalse(passed(funded_result(f, [999])))
        self.assertTrue(passed(funded_result(f, [1000])))
        f["withdrawal"] = {"minimum": 500, "retain": 2100, "profit_share": None}
        self.assertFalse(passed(funded_result(f, [2599])))
        self.assertTrue(passed(funded_result(f, [2600])))


class NewPresetTests(unittest.TestCase):
    def assertRules(self, key, **expected):
        p = PROP_FIRM_PRESETS[key]
        for k, v in expected.items():
            self.assertEqual(p[k], v, f"{key}.{k}")

    def test_metadata(self):
        for key, domain in NEW.items():
            p = PROP_FIRM_PRESETS[key]
            self.assertEqual(p["checked_date"], "2026-12-31")
            self.assertIsInstance(p["history"], list)
            self.assertTrue(p["unverified"])
            for u in [p["source_url"], *p["source_urls"]]:
                self.assertTrue(u.startswith("https://" + domain) or
                                (domain in u.split("/")[2]), (key, u))
            self.assertEqual(p["funded"]["checked_date"], "2026-12-31")
            text = json.dumps(p).lower()
            self.assertNotIn("gr" + "ok", text)
            for w in BANNED_WORDS:
                self.assertIsNone(re.search(r"\b" + re.escape(w) + r"\b", text), (key, w))

    def test_tradeify_select_50k(self):
        k = "tradeify_select_50k"
        r = PROP_FIRM_PRESETS[k]
        self.assertRules(k, account_size=50000, profit_target=3000, max_daily_loss=None,
                         max_overall_loss=2000, trailing_basis="eod_realtime",
                         trailing_lock_level=None, min_trading_days=3, time_limit_days=None)
        self.assertEqual(r["consistency"]["cap"], 0.40)
        # SYNTHETIC sequences.
        self.assertEqual(replay(days(1500, 1500), r)["outcome"], "unresolved")
        self.assertEqual(replay(days(1200, 600, 1200), r)["outcome"], "pass")
        self.assertEqual(replay(days(1300, 900, 800), r)["outcome"], "unresolved")
        self.assertEqual(replay(days(1300, 900, 800, 250), r)["outcome"], "pass")
        # Evaluation floor keeps trailing above the starting balance.
        self.assertEqual(replay(days(2500, -2100), r)["outcome"], "max_overall_loss")
        self.assertEqual(r["funded"]["trailing_lock_level"], 50100)
        self.assertTrue(passed(funded_result(k, [150, 150, 150, 150, 150])))
        self.assertFalse(passed(funded_result(k, [150, 150, 150, 150, 149])))
        self.assertFalse(passed(funded_result(k, [150, 150, 150, 150, -10, 100])))

    def test_fundednext_stellar_2step_100k(self):
        k = "fundednext_stellar_2step_100k"
        r = PROP_FIRM_PRESETS[k]
        self.assertRules(k, account_size=100000, profit_target=8000, max_daily_loss=5000,
                         daily_loss_fails=True, max_overall_loss=10000, drawdown_mode="static",
                         min_trading_days=5, consistency=None, time_limit_days=None)
        self.assertEqual(r["additional_phases"][0]["profit_target"], 5000)
        self.assertEqual(replay(days([-5000]), r)["outcome"], "max_daily_loss")
        self.assertEqual(replay(days(-4000, -4000, -2000), r)["outcome"], "max_overall_loss")
        # SYNTHETIC: 4 large days are not enough for Phase 1; each phase needs 5 days.
        self.assertEqual(replay(days(*([2000] * 4)), r)["outcome"], "unresolved")
        five = [2000] * 5
        self.assertEqual(replay(days(*five), r)["outcome"], "unresolved")
        done = replay(days(*(five + [1000] * 5)), r)
        self.assertEqual((done["outcome"], done["day"]), ("pass", 10))
        f = r["funded"]
        self.assertEqual((f["max_daily_loss"], f["max_overall_loss"], f["min_calendar_days_after_first_trade"]),
                         (5000, 10000, 21))
        early = funded_result(k, [100] * 20, acct=100000)
        self.assertFalse(passed(early))
        self.assertTrue(passed(funded_result(k, [100] * 21, acct=100000)))

    def test_myfundedfutures_rapid_50k(self):
        k = "myfundedfutures_rapid_50k"
        r = PROP_FIRM_PRESETS[k]
        self.assertRules(k, account_size=50000, profit_target=3000, max_daily_loss=None,
                         max_overall_loss=2000, trailing_basis="eod_realtime",
                         trailing_lock_level=50100, min_trading_days=2, time_limit_days=None)
        self.assertEqual(r["consistency"]["cap"], 0.5)
        # SYNTHETIC sequences.
        self.assertEqual(replay(days(1500, 1500), r)["outcome"], "pass")
        self.assertEqual(replay(days(1600, 1400), r)["outcome"], "unresolved")
        f = r["funded"]
        self.assertEqual((f["start_balance"], f["trailing_basis"], f["trailing_lock_level"]), (0, "intraday", 100))
        self.assertFalse(passed(funded_result(k, [3000])))  # 24-hour wait
        self.assertTrue(passed(funded_result(k, [1000, 1600])))
        self.assertFalse(passed(funded_result(k, [1000, 1500])))
        # Intraday peak +1,500 raises floor to -500; then -1,500 touches it.
        out = funded_result(k, [[1500, -2000], 100])
        self.assertEqual(out["funded_fail_pct"]["max_overall_loss"], 100)

    def test_takeprofittrader_classic_50k(self):
        k = "takeprofittrader_classic_50k"
        r = PROP_FIRM_PRESETS[k]
        self.assertRules(k, account_size=50000, profit_target=3000, max_daily_loss=None,
                         max_overall_loss=2000, trailing_basis="eod_realtime",
                         trailing_lock_level=50000, min_trading_days=3, time_limit_days=None)
        # SYNTHETIC sequences.
        self.assertEqual(replay(days(1500, 1000, 500), r)["outcome"], "unresolved")
        self.assertEqual(replay(days(1500, 1000, 501), r)["outcome"], "pass")
        self.assertEqual(replay(days([1500, -3500]), r)["outcome"], "max_overall_loss")
        f = r["funded"]
        self.assertEqual((f["trailing_basis"], f["trailing_lock_level"]), ("intraday", 50000))
        self.assertTrue(passed(funded_result(k, [2000])))
        self.assertFalse(passed(funded_result(k, [1999])))
        self.assertEqual(funded_result(k, [[1500, -2000]])["funded_fail_pct"]["max_overall_loss"], 100)
        h = r["history"]
        self.assertEqual(len(h), 1)
        self.assertEqual(h[0]["valid_to"], "2026-11-23")
        self.assertTrue(h[0]["source_url"].startswith("https://takeprofittraderhelp.zendesk.com/"))
        for other in NEW:
            if other != k:
                self.assertEqual(PROP_FIRM_PRESETS[other]["history"], [])

    def test_lucidflex_50k(self):
        k = "lucidflex_50k"
        r = PROP_FIRM_PRESETS[k]
        self.assertRules(k, account_size=50000, profit_target=3000, max_daily_loss=None,
                         max_overall_loss=2000, trailing_basis="eod_realtime",
                         trailing_lock_level=50100, min_trading_days=3, time_limit_days=None)
        self.assertEqual(r["consistency"]["cap"], 0.4)
        # SYNTHETIC sequences.
        self.assertEqual(replay(days(1200, 900, 900), r)["outcome"], "pass")
        self.assertEqual(replay(days(1200, 1500), r)["outcome"], "unresolved")
        self.assertEqual(replay(days(1000, [1400, -3400, 2000]), r)["outcome"], "max_overall_loss")
        self.assertTrue(passed(funded_result(k, [200] * 5)))
        self.assertFalse(passed(funded_result(k, [150] * 5)))  # only $750
        self.assertFalse(passed(funded_result(k, [300] * 4)))

    def test_reference_values_and_comparison(self):
        doc = (ROOT / "docs" / "reference_numbers_v5.md").read_text()
        for name in ("robust_momentum_180", "overfit_scalper_120"):
            t, c = load_trades(str(ROOT / "samples" / f"{name}.csv"))
            for k in NEW:
                sim = simulate_prop_firm_days(t, c, preset=k)
                self.assertEqual(sim["pass_prob_pct"], EXPECTED[(k, name)][0], (name, k))
                self.assertEqual(sim["payout"]["first_payout_prob_pct"], EXPECTED[(k, name)][1], (name, k))
                self.assertIn(k, doc)
                short = simulate_prop_firm_days(t, c, preset=k, n_sims=300, include_payout=False)
                cmp_ = compare_rule_sets(t, k, {"preset": k}, n_sims=300, starting_cash=c)
                self.assertEqual(short["pass_prob_pct"], cmp_["old"]["pass_prob_pct"], (name, k))
                self.assertEqual(cmp_["flip_pass_to_fail_pct"], 0)


EXPECTED = {('tradeify_select_50k', 'robust_momentum_180'): (95.34, 95.25),
    ('fundednext_stellar_2step_100k', 'robust_momentum_180'): (84.3, 84.28),
    ('myfundedfutures_rapid_50k', 'robust_momentum_180'): (95.35, 92.78),
    ('takeprofittrader_classic_50k', 'robust_momentum_180'): (95.37, 94.51),
    ('lucidflex_50k', 'robust_momentum_180'): (95.35, 95.18),
    ('tradeify_select_50k', 'overfit_scalper_120'): (33.55, 31.66),
    ('fundednext_stellar_2step_100k', 'overfit_scalper_120'): (5.86, 5.76),
    ('myfundedfutures_rapid_50k', 'overfit_scalper_120'): (33.55, 15.22),
    ('takeprofittrader_classic_50k', 'overfit_scalper_120'): (33.55, 21.07),
    ('lucidflex_50k', 'overfit_scalper_120'): (33.55, 29.5)}
