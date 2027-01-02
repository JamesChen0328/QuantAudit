"""Tests for periods/year inference, daily ratios, unified moments, day-level prop
simulation, plain-English verdicts, DSR trials curve and check-our-numbers."""

from __future__ import annotations

import glob
import json
import math
import re
import unittest
from pathlib import Path

import numpy as np

from quantaudit import load_replay_json, load_trades, run_full_audit
from quantaudit.check_numbers import check_our_numbers
from quantaudit.daily import compute_daily_ratios
from quantaudit.frequency import infer_periods_per_year
from quantaudit.moments import sample_moments
from quantaudit.overfitting import compute_overfitting_metrics, expected_max_sharpe, probabilistic_sharpe_ratio
from quantaudit.practical import compute_practical_metrics
from quantaudit.propfirm import PROP_FIRM_PRESETS, simulate_prop_firm_days, wilson_interval
from quantaudit.parsers import Trade
from quantaudit.verdicts import BANNED_WORDS, FOOTER, plain_english_verdicts

ROOT = Path(__file__).resolve().parents[1]


def _trade(ts, pnl, commission=0.0):
    return Trade(timestamp=ts, symbol="X", side="long", qty=1.0, entry_price=100.0,
                 exit_price=100.0, pnl=float(pnl), return_pct=0.0, notional=1000.0,
                 commission=commission)


def _samples():
    out = {Path(f).name: load_trades(f) for f in sorted(glob.glob(str(ROOT / "samples" / "*.csv")))}
    g = sorted(glob.glob(str(ROOT / "samples" / "sample_replay_*.json")))
    if g:
        out["replay_json"] = load_replay_json(g)
    return out


class TestPeriodsPerYear(unittest.TestCase):
    def test_inferred_from_span(self):
        t, c = load_trades(ROOT / "samples" / "robust_momentum_180.csv")
        f = infer_periods_per_year(t)
        self.assertEqual(f["periods_per_year_source"], "inferred_from_log")
        self.assertAlmostEqual(f["periods_per_year"], 180 / (f["span_days"] / 365.25), places=9)
        m = compute_overfitting_metrics(t, starting_cash=c)
        self.assertEqual(m["periods_per_year_source"], "inferred_from_log")
        self.assertAlmostEqual(m["sharpe_annualized"], round(m["sharpe_per_trade"] * math.sqrt(f["periods_per_year"]), 3), places=3)

    def test_short_span_falls_back_to_252(self):
        t, c = load_trades(ROOT / "samples" / "sample_ibkr_flex.csv")
        m = compute_overfitting_metrics(t, starting_cash=c)
        self.assertEqual(m["periods_per_year"], 252.0)
        self.assertEqual(m["periods_per_year_source"], "fallback_252_span_under_7_days")

    def test_missing_dates_fallback_and_override(self):
        ts = [_trade("", 10), _trade("", -5), _trade("", 3)]
        f = infer_periods_per_year(ts)
        self.assertEqual(f["periods_per_year_source"], "fallback_252_missing_dates")
        f2 = infer_periods_per_year(ts, override=100)
        self.assertEqual(f2["periods_per_year"], 100.0)
        self.assertEqual(f2["periods_per_year_source"], "user_supplied")

    def test_seven_day_boundary(self):
        six = [_trade("2026-01-01", 1), _trade("2026-01-07", 1)]
        seven = [_trade("2026-01-01", 1), _trade("2026-01-08", 1)]
        self.assertEqual(infer_periods_per_year(six)["periods_per_year_source"], "fallback_252_span_under_7_days")
        self.assertEqual(infer_periods_per_year(seven)["periods_per_year_source"], "inferred_from_log")


class TestDailyRatios(unittest.TestCase):
    def test_manual_daily_sharpe_sortino(self):
        trades = [
            _trade("2026-01-01 10:00", 100), _trade("2026-01-01 12:00", -40),
            _trade("2026-01-02 10:00", -50),
            _trade("2026-01-05 10:00", 200),
        ]
        cash = 10000.0
        d = compute_daily_ratios(trades, cash)
        eq = cash
        rets = []
        for p in (60.0, -50.0, 200.0):
            rets.append(p / eq)
            eq += p
        r = np.array(rets)
        sr = r.mean() / r.std(ddof=1) * math.sqrt(252)
        so = r.mean() / math.sqrt(np.mean(np.minimum(r, 0) ** 2)) * math.sqrt(252)
        self.assertEqual(d["n_days"], 3)
        self.assertAlmostEqual(d["sharpe_daily"], sr, places=12)
        self.assertAlmostEqual(d["sortino_daily"], so, places=12)

    def test_requires_two_days(self):
        d = compute_daily_ratios([_trade("2026-01-01 10:00", 5), _trade("2026-01-01 11:00", -2)], 1000)
        self.assertEqual(d["status"], "NA")
        self.assertIsNone(d["sharpe_daily"])
        self.assertIn("2 distinct trading days", d["reason"])

    def test_no_down_day_sortino_na(self):
        replays = sorted(glob.glob(str(ROOT / "samples" / "sample_replay_*.json")))
        if not replays:
            self.skipTest("Replay JSON samples (samples/sample_replay_*.json) are absent.")
        t, c = load_replay_json(replays)
        d = compute_daily_ratios(t, c)
        self.assertIsNone(d["sortino_daily"])
        self.assertIsNotNone(d["sharpe_daily"])
        self.assertIn("Sortino", d["reason"])


class TestUnifiedMoments(unittest.TestCase):
    def test_matches_definition(self):
        x = np.array([0.0, 0.0, 0.0, 0.04])
        c = x - x.mean()
        m2 = np.mean(c ** 2)
        g1 = np.mean(c ** 3) / m2 ** 1.5
        skew, kurt = sample_moments(x)
        self.assertAlmostEqual(skew, math.sqrt(12) / 2 * g1, places=12)
        self.assertAlmostEqual(kurt, np.mean(c ** 4) / m2 ** 2, places=12)

    def test_overfitting_and_practical_agree(self):
        for name, (t, c) in _samples().items():
            o = compute_overfitting_metrics(t, starting_cash=c)
            p = compute_practical_metrics(t, starting_cash=c)["tail_risk"]
            self.assertAlmostEqual(o["skewness"], p["skewness"], places=3, msg=name)
            self.assertAlmostEqual(o["kurtosis_pearson"], p["kurtosis_pearson"], places=3, msg=name)
            self.assertAlmostEqual(o["excess_kurtosis"], o["kurtosis_pearson"] - 3.0, places=3, msg=name)


class TestDsrTrials(unittest.TestCase):
    def test_curve_and_default_label(self):
        t, c = load_trades(ROOT / "samples" / "robust_momentum_180.csv")
        m = compute_overfitting_metrics(t, starting_cash=c)
        dt = m["dsr_trials"]
        self.assertEqual([r["n_trials"] for r in dt["curve"]], [1, 2, 5, 10, 20, 50, 100, 200, 500])
        self.assertEqual(dt["variance_source"], "default")
        vals = [r["dsr_pct"] for r in dt["curve"]]
        self.assertTrue(all(a >= b for a, b in zip(vals, vals[1:])))
        self.assertAlmostEqual(dt["curve"][4]["dsr_pct"], m["dsr_pct"], places=2)
        self.assertAlmostEqual(dt["curve"][0]["dsr_pct"], m["psr_pct"], places=2)

    def test_user_variance(self):
        t, c = load_trades(ROOT / "samples" / "robust_momentum_180.csv")
        m = compute_overfitting_metrics(t, starting_cash=c, n_trials=50, trial_sharpe_variance=0.04)
        dt = m["dsr_trials"]
        self.assertEqual(dt["variance_source"], "user_supplied_variance")
        self.assertAlmostEqual(dt["trial_sharpe_std"], 0.2, places=9)
        sr0 = expected_max_sharpe(50, sr_std=0.2)
        self.assertAlmostEqual(m["sr0_deflated_threshold"], round(sr0, 4), places=4)
        exp = probabilistic_sharpe_ratio(m["sharpe_per_trade"], sr0, 180, m["skewness"], m["kurtosis_pearson"]) * 100
        self.assertAlmostEqual(m["dsr_pct"], round(exp, 2), places=1)


class TestPropFirmDays(unittest.TestCase):
    def test_wilson(self):
        lo, hi = wilson_interval(50, 100)
        self.assertAlmostEqual(lo, 0.4038, places=3)
        self.assertAlmostEqual(hi, 0.5962, places=3)

    def test_presets_have_sources(self):
        for k, p in PROP_FIRM_PRESETS.items():
            self.assertTrue(p["source_url"].startswith("https://"), k)
            self.assertRegex(p["checked_date"], r"^202[67]-\d{2}-\d{2}$")
        self.assertEqual(PROP_FIRM_PRESETS["ftmo_2step_phase1"]["drawdown_mode"], "static")
        self.assertEqual(PROP_FIRM_PRESETS["topstep_combine_50k"]["trailing_lock_level"], 50000.0)

    def test_deterministic_and_outputs(self):
        t, c = load_trades(ROOT / "samples" / "robust_momentum_180.csv")
        a = simulate_prop_firm_days(t, c, preset="topstep_combine_50k", n_sims=500, seed=42)
        b = simulate_prop_firm_days(t, c, preset="topstep_combine_50k", n_sims=500, seed=42)
        self.assertEqual(a, b)
        for k in ("pass_prob_pct", "pass_prob_ci95_pct", "fail_prob_by_rule_pct",
                  "median_day_of_failure_by_rule", "median_days_to_pass", "unresolved_pct"):
            self.assertIn(k, a)
        total = a["pass_prob_pct"] + a["unresolved_pct"] + sum(a["fail_prob_by_rule_pct"].values())
        self.assertAlmostEqual(total, 100.0, places=1)
        lo, hi = a["pass_prob_ci95_pct"]
        self.assertLessEqual(lo, a["pass_prob_pct"])
        self.assertGreaterEqual(hi, a["pass_prob_pct"])

    def test_static_overall_loss_fails(self):
        # Every day loses 3,000 on a 100k account: static 10% loss is hit on day 4.
        trades = [_trade(f"2026-01-{d:02d}", -3000) for d in range(1, 11)]
        r = simulate_prop_firm_days(trades, 100000.0, preset=None, n_sims=50,
                                    account_size=100000.0, profit_target=10000.0,
                                    max_overall_loss=10000.0, max_daily_loss=None,
                                    drawdown_mode="static", max_days=20)
        self.assertEqual(r["pass_prob_pct"], 0.0)
        self.assertEqual(r["fail_prob_by_rule_pct"]["max_overall_loss"], 100.0)
        self.assertEqual(r["median_day_of_failure_by_rule"]["max_overall_loss"], 4.0)

    def test_trailing_lock_at_starting_balance(self):
        # Day 1 +3,000 (EOD peak 53,000), day 2 -2,500 (balance 50,500), then flat.
        # Unlocked EOD trailing: threshold 51,000 -> day 2 fails.
        # Locked at the starting balance: threshold min(51,000, 50,000) = 50,000 -> survives.
        seq = [3000.0, -2500.0, 0.0, 0.0]
        trades = [_trade(f"2026-02-{i+1:02d}", p) for i, p in enumerate(seq)]
        common = dict(account_size=50000.0, profit_target=100000.0, max_overall_loss=2000.0,
                      max_daily_loss=None, drawdown_mode="trailing", trailing_basis="eod", max_days=4)
        locked = simulate_prop_firm_days(trades, 50000.0, preset=None, n_sims=20, seed=1,
                                         trailing_lock_level=50000.0, **common)
        unlocked = simulate_prop_firm_days(trades, 50000.0, preset=None, n_sims=20, seed=1,
                                           trailing_lock_level=None, **common)
        # Days are resampled, so compare rates: locking can only make the rule less strict.
        lf = locked["fail_prob_by_rule_pct"]["max_overall_loss"]
        uf = unlocked["fail_prob_by_rule_pct"]["max_overall_loss"]
        self.assertLess(lf, uf)
        self.assertGreater(lf, 0.0)

    def test_min_trading_days_delays_pass(self):
        trades = [_trade(f"2026-03-{d:02d}", 5000) for d in range(1, 6)]
        r = simulate_prop_firm_days(trades, 100000.0, preset="ftmo_2step_phase1", additional_phases=[], n_sims=20)
        self.assertEqual(r["pass_prob_pct"], 100.0)
        self.assertEqual(r["median_days_to_pass"], 4.0)

    def test_too_few_days(self):
        r = simulate_prop_firm_days([_trade("2026-01-01", 1)], 1000.0)
        self.assertIn("error", r)


class TestVerdicts(unittest.TestCase):
    def test_no_banned_words_any_sample(self):
        pats = [re.compile(r"\b" + re.escape(w) + r"\b", re.IGNORECASE) for w in BANNED_WORDS]
        for name, (t, c) in _samples().items():
            a = run_full_audit(t, starting_cash=c, prop_n_sims=300)
            self.assertEqual(a["verdicts"][-1]["text"], FOOTER)
            for v in a["verdicts"]:
                for w, p in zip(BANNED_WORDS, pats):
                    self.assertIsNone(p.search(v["text"]), f"{name}: banned '{w}' in {v['text']}")
            for v in plain_english_verdicts(a, contract_size_known=False):
                for w, p in zip(BANNED_WORDS, pats):
                    self.assertIsNone(p.search(v["text"]), f"{name}: banned '{w}'")

    def test_insufficient_first(self):
        t, c = load_trades(ROOT / "samples" / "sample_ibkr_flex.csv")
        v = run_full_audit(t, starting_cash=c, prop_n_sims=100)["verdicts"]
        self.assertEqual(v[0]["section"], "data_sufficiency")
        self.assertTrue(v[0]["text"].startswith("Not enough trades to judge yet. Found 3 closed trades; at least 2 more"))

    def test_thresholds(self):
        base = {"overfitting": {"n_trades": 100, "min_trl_trades": 10, "n_trials_assumed": 20, "net_pnl": 1000.0}}
        for dsr, frag in ((80.0, "unlikely to be explained by luck alone"), (79.99, "not conclusive"),
                          (50.0, "not conclusive"), (49.99, "consistent with luck")):
            a = dict(base)
            a["overfitting"] = dict(base["overfitting"], dsr_pct=dsr)
            txt = [v for v in plain_english_verdicts(a) if v["section"] == "luck_test"][0]["text"]
            self.assertIn(frag, txt)
        for b, frag in ((10.0, "fairly high"), (9.99, "sensitive"), (3.0, "sensitive"), (2.99, "near-zero")):
            a = dict(base, slippage={"breakeven_slippage_bps_per_side": b})
            txt = [v for v in plain_english_verdicts(a) if v["section"] == "cost_sensitivity"][0]["text"]
            self.assertIn(frag, txt)
        a = dict(base, slippage={"breakeven_slippage_bps_per_side": 10.0})
        txt = [v for v in plain_english_verdicts(a, contract_size_known=False) if v["section"] == "cost_sensitivity"][0]["text"]
        self.assertEqual(txt, "Shown in dollars per trade: results turn negative at $5.00 of cost per side.")
        for pbo, frag in ((0.10, "Low sign"), (0.25, "Moderate sign"), (0.50, "High sign")):
            a = dict(base, pbo={"pbo": pbo})
            txt = [v for v in plain_english_verdicts(a) if v["section"] == "overfitting_pbo"][0]["text"]
            self.assertIn(frag, txt)
        self.assertFalse(any(v["section"] == "overfitting_pbo" for v in plain_english_verdicts(base)))


class TestCheckNumbers(unittest.TestCase):
    def test_plain_json_and_consistency(self):
        t, c = load_trades(ROOT / "samples" / "robust_momentum_180.csv")
        a = run_full_audit(t, starting_cash=c, prop_n_sims=100)
        cn = a["check_numbers"]
        json.dumps(cn)
        o = a["overfitting"]
        self.assertEqual(cn["n_trades"], 180)
        self.assertAlmostEqual(cn["per_trade_returns"]["sharpe_per_trade"], o["sharpe_per_trade"], places=3)
        self.assertAlmostEqual(cn["per_trade_returns"]["skewness_sample"], o["skewness"], places=3)
        self.assertAlmostEqual(cn["expected_max_sharpe"]["sr0"], o["sr0_deflated_threshold"], places=4)
        self.assertEqual(cn["periods_per_year_source"], o["periods_per_year_source"])
        tot = cn["totals"]
        self.assertAlmostEqual(tot["gross_pnl"], tot["net_pnl"] + tot["fees"], places=6)
        self.assertAlmostEqual(tot["net_pnl"], o["net_pnl"], places=2)


if __name__ == "__main__":
    unittest.main()
