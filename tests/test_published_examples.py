"""Published worked examples and regression tests for statistical fixes.

Expected published values are hardcoded below; comments cite the source of each set.
"""

import json
import math
import random
import re
import unittest
from datetime import date, timedelta
from unittest.mock import patch

from quantaudit.daily import compute_daily_ratios
from quantaudit.overfitting import (
    compute_overfitting_metrics,
    expected_max_sharpe,
    min_track_record_length,
    probabilistic_sharpe_ratio,
)
from quantaudit.parsers import Trade
from quantaudit.practical import compute_practical_metrics
from quantaudit.rule_diff import compare_rule_sets, newcombe_paired_ci
from quantaudit.significance import lo_adjusted_sharpe
from quantaudit.verdicts import BANNED_WORDS, plain_english_verdicts


def make_trades(pnls):
    start = date(2025, 1, 2)
    return [
        Trade(
            timestamp=(start + timedelta(days=i)).isoformat(),
            symbol="TEST",
            side="long",
            qty=1.0,
            entry_price=100.0,
            exit_price=100.0,
            pnl=float(p),
            return_pct=0.0,
            notional=10000.0,
            commission=0.0,
        )
        for i, p in enumerate(pnls)
    ]


# Newcombe, R. G. (1998), "Improved confidence intervals for the difference between
# binomial proportions based on paired data", Statistics in Medicine 17, 2635-2650,
# Table III, pp. 2641-2642, method 10.
# https://site.uottawa.ca/~nat/Courses/csi5388/Newcombe.1998.pdf
# (e, f, g, h, lower 95% limit, upper 95% limit); published difference = (f - g) / n.
NEWCOMBE_METHOD_10 = [
    (36, 12, 2, 0, 0.0569, 0.3404),
    (20, 12, 2, 16, 0.0562, 0.3292),
    (18, 12, 2, 18, 0.0562, 0.3290),
    (36, 14, 0, 0, 0.1528, 0.4167),
    (35, 14, 0, 1, 0.1461, 0.4175),
    (18, 14, 0, 18, 0.1441, 0.3963),
    (2, 97, 1, 0, 0.8721, 0.9854),
    (1, 97, 1, 1, 0.8736, 0.9850),
    (0, 29, 1, 0, 0.6666, 0.9882),
    (2, 98, 0, 0, 0.9178, 0.9945),
    (1, 98, 0, 1, 0.9171, 0.9916),
    (0, 30, 0, 0, 0.8395, 1.0000),
    (54, 0, 0, 0, -0.0664, 0.0664),
    (53, 0, 0, 1, -0.0729, 0.0729),
    (30, 0, 0, 24, -0.0358, 0.0358),
    (27, 0, 0, 27, -0.0351, 0.0351),
]


# Tolerance is one unit in the fourth decimal: for (1, 97, 1, 1) the paper prints 0.8736,
# whereas the formula gives about 0.87367. All other limits agree to normal rounding.
class TestNewcombePublished(unittest.TestCase):
    def test_method_10_intervals(self):
        for e, f, g, h, lower, upper in NEWCOMBE_METHOD_10:
            with self.subTest(e=e, f=f, g=g, h=h):
                lo, hi = newcombe_paired_ci(a=e, b=g, c=f, d=h)
                self.assertAlmostEqual(lo, lower, delta=0.0001)
                self.assertAlmostEqual(hi, upper, delta=0.0001)

    def test_reversed_difference_mirrors_interval(self):
        for e, f, g, h, lower, upper in NEWCOMBE_METHOD_10:
            with self.subTest(e=e, f=f, g=g, h=h):
                lo, hi = newcombe_paired_ci(a=e, b=f, c=g, d=h)
                self.assertAlmostEqual(lo, -upper, delta=0.0001)
                self.assertAlmostEqual(hi, -lower, delta=0.0001)


# Bailey, D. H., & Lopez de Prado, M. (2014), "The Deflated Sharpe Ratio: Correcting
# for Selection Bias, Backtest Overfitting and Non-Normality", pp. 9-10, numerical example.
# https://www.davidhbailey.com/dhbpapers/deflated-sharpe.pdf
# Annualised SR = 2.5, 250 observations per year, T = 1250, annualised trial variance = 1/2.
DSR_SR = 2.5 / math.sqrt(250.0)
DSR_SD = math.sqrt(0.5 / 250.0)


class TestBaileyLopezDePradoPublished(unittest.TestCase):
    def test_expected_maximum_sharpe(self):
        self.assertAlmostEqual(expected_max_sharpe(100, DSR_SD), 0.1132, delta=0.00005)

    def test_deflated_sharpe_non_normal(self):
        # (trials, published DSR), skewness -3, Pearson kurtosis 10.
        for trials, expected in ((100, 0.9004), (46, 0.9505)):
            with self.subTest(trials=trials):
                threshold = expected_max_sharpe(trials, DSR_SD)
                value = probabilistic_sharpe_ratio(DSR_SR, threshold, 1250, -3.0, 10.0)
                self.assertAlmostEqual(value, expected, delta=0.00005)

    def test_deflated_sharpe_normal(self):
        threshold = expected_max_sharpe(88, DSR_SD)
        value = probabilistic_sharpe_ratio(DSR_SR, threshold, 1250, 0.0, 3.0)
        self.assertAlmostEqual(value, 0.9505, delta=0.00005)

    def test_minimum_track_record_length(self):
        # Bailey, D. H., & Lopez de Prado, M. (2012), "The Sharpe Ratio Efficient
        # Frontier", Section 5, p. 11, Figures 8-11.
        # https://www.davidhbailey.com/dhbpapers/sharpe-frontier.pdf
        # Annualised SR = 2 versus benchmark 1, 95% confidence.
        # (periods per year, skewness, Pearson kurtosis, published years)
        cases = [
            (252, 0.0, 3.0, 2.73),
            (52, 0.0, 3.0, 2.83),
            (12, 0.0, 3.0, 3.24),
            (12, -0.72, 5.78, 4.99),
        ]
        for freq, skew, kurt, years in cases:
            with self.subTest(freq=freq, skew=skew, kurt=kurt):
                sr, bench = 2.0 / math.sqrt(freq), 1.0 / math.sqrt(freq)
                n = min_track_record_length(sr, bench, skew, kurt, alpha=0.05)
                self.assertAlmostEqual(n / freq, years, delta=0.005)
                # MinTRL is the length at which PSR equals the confidence level.
                whole = int(round(n))
                psr = probabilistic_sharpe_ratio(sr, bench, whole, skew, kurt)
                self.assertAlmostEqual(psr, 0.95, delta=0.01)


# Lo, A. W. (2002), "The Statistics of Sharpe Ratios", Financial Analysts Journal 58(4),
# Table 2, p. 41: scale factors for AR(1) returns.
# https://traders.studentorg.berkeley.edu/papers/The-Statistics-of-Sharpe-Ratios.pdf
class TestLoPublished(unittest.TestCase):
    def test_ar1_scale_factors(self):
        trades = make_trades([100, -50, 80, 20, -30, 60] * 5)
        # (rho, aggregation q, published eta(q)); q <= 6 needs no truncated lags.
        cases = [
            (0.90, 2, 1.03), (0.90, 6, 1.10),
            (0.50, 3, 1.28), (0.50, 6, 1.60),
            (0.40, 4, 1.49), (0.40, 6, 1.75),
            (0.00, 2, 1.41), (0.00, 6, 2.45), (0.00, 12, 3.46),
            (-0.20, 4, 2.33), (-0.20, 6, 2.90),
            (-0.50, 2, 2.00), (-0.50, 6, 3.84),
        ]
        for rho, q, expected in cases:
            with self.subTest(rho=rho, q=q):
                with patch("quantaudit.significance.autocorr", side_effect=lambda r, lag, rho=rho: rho ** lag):
                    out = lo_adjusted_sharpe(trades, trades_per_year=float(q))
                self.assertEqual(out["status"], "OK")
                self.assertAlmostEqual(out["annualization_factor_lo"], expected, delta=0.0051)

    def test_ar1_scale_factor_from_simulated_log(self):
        # Published eta(12) for rho = 40% is 2.36 (Lo 2002, Table 2, p. 41).
        # QuantAudit truncates at lag 10; for rho = 0.4 the omitted lag 11 changes
        # eta by much less than the sampling tolerance used here.
        rng = random.Random(2002)
        x = 0.0
        pnls = []
        for _ in range(20000):
            x = 0.4 * x + rng.gauss(0.0, 1.0)
            pnls.append(x + 0.1)
        out = lo_adjusted_sharpe(make_trades(pnls), starting_cash=1e10, trades_per_year=12.0)
        self.assertAlmostEqual(out["annualization_factor_lo"], 2.36, delta=0.06)


class TestSortinoUndefined(unittest.TestCase):
    def test_no_downside_returns_none(self):
        cases = {
            "all wins": [100.0 + 5.0 * i for i in range(30)],
            "constant wins": [50.0] * 30,
            "all zero": [0.0] * 30,
            "wins and zero": [100.0, 0.0] * 15,
            "single win": [100.0],
        }
        for name, pnls in cases.items():
            with self.subTest(name=name):
                out = compute_overfitting_metrics(make_trades(pnls))
                self.assertIn("sortino_annualized", out)
                self.assertIsNone(out["sortino_annualized"])
                json.dumps(out, allow_nan=False)
                sections = {v["section"]: v for v in plain_english_verdicts({"overfitting": out})}
                self.assertEqual(sections["sortino"]["level"], "unavailable")

    def test_negative_returns_keep_numeric_sortino(self):
        # Hand calculation with starting cash: +100, then -100 * 1.001.
        # r1 = 100/100000 = 0.001; second equity base = 100100.
        trades = make_trades([100.0, -200.2])
        out = compute_overfitting_metrics(trades, trades_per_year=100.0)
        r = [0.001, -0.002]
        downside = math.sqrt((0.002 ** 2) / 2)
        expected = (sum(r) / 2) / downside * 10
        self.assertAlmostEqual(out["sortino_annualized"], expected, delta=0.0005)

    def test_all_wins_keeps_other_metrics_and_verdict(self):
        out = compute_overfitting_metrics(make_trades([100.0 + 5.0 * i for i in range(30)]))
        self.assertGreater(out["sharpe_annualized"], 0.0)
        self.assertEqual(out["verdict"], "LOW OVERFIT RISK")
        self.assertFalse(out["account_depleted"])


class TestDepletedAccount(unittest.TestCase):
    def assert_depleted(self, pnls):
        trades = make_trades(pnls)
        out = compute_overfitting_metrics(trades)
        self.assertTrue(out["account_depleted"])
        self.assertEqual(out["max_drawdown_pct"], 100.0)
        self.assertIsNone(out["return_to_drawdown"])
        pr = compute_practical_metrics(trades)["drawdown"]
        self.assertTrue(pr["account_depleted"])
        self.assertEqual(pr["max_drawdown_pct"], 100.0)
        self.assertIsNone(pr["calmar_ratio"])
        self.assertIn("zero or below", pr["calmar_note"])
        verdicts = plain_english_verdicts({"overfitting": out})
        section = [v for v in verdicts if v["section"] == "account_depletion"]
        self.assertEqual(len(section), 1)
        self.assertIn("balance reached zero or below", section[0]["text"])
        self.assertIn("starting balance entered", section[0]["text"])
        for v in verdicts:
            for word in BANNED_WORDS:
                self.assertIsNone(re.search(r"\b" + re.escape(word) + r"\b", v["text"], re.I), v["text"])
        self.assertEqual(verdicts[-1]["section"], "footer")
        json.dumps(out, allow_nan=False)
        return out

    def test_negative_equity(self):
        out = self.assert_depleted([-20000.0] * 10)
        # Dollar equity and total return still show the full recorded loss.
        self.assertEqual(out["ending_equity"], -100000.0)
        self.assertEqual(out["total_return_pct"], -200.0)
        self.assertEqual(compute_daily_ratios(make_trades([-20000.0] * 10))["status"], "NA")

    def test_exact_zero_equity(self):
        out = self.assert_depleted([-50000.0, -50000.0])
        # Under approved trade minimums (<5 trades), no statistical report is generated and DSR is unavailable.
        self.assertEqual(out["verdict"], "NO REPORT")
        self.assertIsNone(out["dsr_pct"])
        self.assertEqual(out["trades_needed_for_report"], 3)

    def test_later_recovery_remains_depleted(self):
        pnls = [5000.0] * 5 + [-200000.0] + [3000.0 + i * 40 for i in range(60)]
        out = self.assert_depleted(pnls)
        self.assertGreater(out["ending_equity"], 0.0)
        # Depletion alone does not change the DSR-based overfitting verdict.
        self.assertEqual(out["verdict"], "LOW OVERFIT RISK")

    def test_positive_equity_unchanged(self):
        # Start 100,000 -> 110,000 -> 99,000 -> 104,000.
        # Max drawdown = 11,000 / 110,000 = 10%; total return = 4%.
        out = compute_overfitting_metrics(make_trades([10000.0, -11000.0, 5000.0]))
        self.assertFalse(out["account_depleted"])
        self.assertEqual(out["max_drawdown_pct"], 10.0)
        self.assertEqual(out["return_to_drawdown"], 0.4)
        pr = compute_practical_metrics(make_trades([10000.0, -11000.0, 5000.0]))["drawdown"]
        self.assertFalse(pr["account_depleted"])
        self.assertEqual(pr["max_drawdown_pct"], 10.0)
        sections = [v["section"] for v in plain_english_verdicts({"overfitting": out})]
        self.assertNotIn("account_depletion", sections)

    def test_small_positive_equity(self):
        out = compute_overfitting_metrics(make_trades([-99999.0]))
        self.assertFalse(out["account_depleted"])
        self.assertAlmostEqual(out["max_drawdown_pct"], 99.999, places=3)


class TestRuleComparisonUsesInterval(unittest.TestCase):
    def test_comparison_interval(self):
        trades = make_trades([400.0 if i % 3 else -300.0 for i in range(40)])
        strict = {"account_size": 100000.0, "profit_target": 2000.0, "max_overall_loss": 600.0,
                  "max_daily_loss": None, "drawdown_mode": "static", "min_trading_days": 0, "max_days": 40}
        loose = dict(strict, max_overall_loss=2000.0)
        out = compare_rule_sets(trades, strict, loose, n_sims=200, seed=42, scale_to_account=False)
        self.assertEqual(out["status"], "OK")
        c = out["paired_counts"]
        lo, hi = newcombe_paired_ci(c["pass_both"], c["old_pass_new_fail"], c["old_fail_new_pass"], c["fail_both"])
        self.assertEqual(out["difference_ci95_points"], [round(lo * 100, 2), round(hi * 100, 2)])
        self.assertLessEqual(out["difference_ci95_points"][0], out["difference_points"])
        self.assertGreaterEqual(out["difference_ci95_points"][1], out["difference_points"])


if __name__ == "__main__":
    unittest.main()
