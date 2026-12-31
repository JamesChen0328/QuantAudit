"""Hand-computed tests for practical trading diagnostics."""

import json
import math
import unittest
from datetime import date, timedelta

import numpy as np

import quantaudit
from quantaudit.parsers import Trade
from quantaudit.practical import compute_practical_metrics
from quantaudit.report import run_full_audit


def _trades(pnls, dates=None):
    if dates is None:
        dates = [(date(2026, 1, 1) + timedelta(days=i)).isoformat() for i in range(len(pnls))]
    return [
        Trade(timestamp=d, symbol="SPY", side="long", qty=1,
              entry_price=100.0, exit_price=100.0, pnl=p,
              return_pct=0.0, notional=100.0)
        for p, d in zip(pnls, dates)
    ]


def _from_returns(returns, starting_cash=100000.0):
    equity = starting_cash
    pnls = []
    for r in returns:
        p = equity * r
        pnls.append(p)
        equity += p
    return _trades(pnls)


class TestPracticalTradeStats(unittest.TestCase):
    def test_empty_input(self):
        self.assertIn("error", compute_practical_metrics([]))
        self.assertIn("error", compute_practical_metrics(None))

    def test_profit_factor_no_losses_display(self):
        s = compute_practical_metrics(_trades([100, 250, 0]))["trade_stats"]
        self.assertIsNone(s["profit_factor"])
        self.assertEqual(s["profit_factor_display"], "no losses")
        self.assertIsNone(s["payoff_ratio"])
        self.assertEqual(s["worst_losing_streak_usd"], 0.0)

        loss_only = compute_practical_metrics(_trades([-100, -50]))["trade_stats"]
        self.assertEqual(loss_only["profit_factor"], 0.0)
        self.assertIsNone(loss_only["payoff_ratio"])

        flat = compute_practical_metrics(_trades([0, 0]))["trade_stats"]
        self.assertIsNone(flat["profit_factor"])
        self.assertEqual(flat["profit_factor_display"], "n/a")

    def test_breakevens_payoff_and_streaks(self):
        pnls = [100, 300, 0, 200, -100, -300, 1e-10, -50, 400]
        s = compute_practical_metrics(_trades(pnls))["trade_stats"]
        self.assertEqual((s["n_trades"], s["n_wins"], s["n_losses"], s["n_breakeven"]), (9, 4, 3, 2))
        self.assertAlmostEqual(s["win_rate_pct"], round(4 / 9 * 100, 3))
        self.assertEqual(s["avg_win_usd"], 250.0)
        self.assertEqual(s["avg_loss_usd"], -150.0)
        self.assertEqual(s["payoff_ratio"], round(250 / 150, 3))
        self.assertEqual(s["profit_factor"], round(1000 / 450, 3))
        self.assertEqual(s["profit_factor_display"], "2.222")
        self.assertAlmostEqual(s["expectancy_usd"], round(550 / 9, 2))
        self.assertEqual(s["largest_win_usd"], 400.0)
        self.assertEqual(s["largest_loss_usd"], -300.0)
        self.assertEqual(s["max_win_streak"], 2)
        self.assertEqual(s["max_loss_streak"], 2)
        self.assertEqual(s["worst_losing_streak_usd"], -400.0)

    def test_worst_losing_streak_is_by_dollars_not_length(self):
        pnls = [-100, -100, -100, -100, 50, -700, -200, 0, -600, -200]
        s = compute_practical_metrics(_trades(pnls))["trade_stats"]
        self.assertEqual(s["max_loss_streak"], 4)
        self.assertEqual(s["worst_losing_streak_usd"], -900.0)

    def test_invalid_pnl_is_treated_as_zero(self):
        m = compute_practical_metrics(_trades([100, float("nan"), float("inf"), -float("inf"), None, -40]))
        s = m["trade_stats"]
        self.assertEqual(s["n_invalid_pnl"], 4)
        self.assertEqual(s["n_breakeven"], 4)
        self.assertEqual(m["drawdown"]["net_profit_usd"], 60.0)
        json.dumps(m, allow_nan=False)

    def test_invalid_parameters(self):
        t = _trades([10])
        for kwargs in ({"starting_cash": 0}, {"starting_cash": float("nan")},
                       {"daily_loss_limit_pct": -1}, {"var_alpha": 1.0}, {"var_alpha": 0}):
            self.assertIn("error", compute_practical_metrics(t, **kwargs))


class TestPracticalDrawdown(unittest.TestCase):
    def test_recovery_factor_and_one_year_calmar(self):
        # Equity: 100000 -> 110000 -> 99000 -> 120000
        t = _trades([10000, -11000, 21000], ["2025-01-01", "2025-06-01", "2026-01-01"])
        d = compute_practical_metrics(t)["drawdown"]
        self.assertEqual(d["net_profit_usd"], 20000.0)
        self.assertEqual(d["max_drawdown_usd"], 11000.0)
        self.assertEqual(d["max_drawdown_pct"], 10.0)
        self.assertEqual(d["recovery_factor"], round(20000 / 11000, 3))
        self.assertEqual(d["span_days"], 365)
        cagr = ((120000 / 100000) ** (365.25 / 365) - 1) * 100
        self.assertEqual(d["cagr_pct"], round(cagr, 3))
        self.assertEqual(d["calmar_ratio"], round(cagr / 10.0, 3))
        self.assertTrue(d["drawdown_recovered"])

    def test_two_year_calmar_and_negative_calmar(self):
        start = date(2025, 1, 1)
        # Use a span whose fractional year is exact in the formula below.
        t = _trades([-20000, 0], [start.isoformat(), (start + timedelta(days=730)).isoformat()])
        d = compute_practical_metrics(t)["drawdown"]
        cagr = (0.8 ** (365.25 / 730) - 1) * 100
        self.assertEqual(d["cagr_pct"], round(cagr, 3))
        self.assertEqual(d["calmar_ratio"], round(cagr / 20.0, 3))
        self.assertEqual(d["recovery_factor"], -1.0)

    def test_calmar_requires_30_day_span(self):
        short = compute_practical_metrics(_trades([-100, 300], ["2026-01-01", "2026-01-07"]))["drawdown"]
        self.assertIsNone(short["calmar_ratio"])
        self.assertIn("at least 30", short["calmar_note"])
        ok = compute_practical_metrics(_trades([-100, 300], ["2026-01-01", "2026-01-31"]))["drawdown"]
        self.assertIsNotNone(ok["calmar_ratio"])

    def test_calmar_undefined_cases(self):
        same = compute_practical_metrics(_trades([-100, 50], ["2026-01-01 09:00", "2026-01-01T17:00:00"]))["drawdown"]
        self.assertIsNone(same["calmar_ratio"])
        self.assertIn("fewer than 2", same["calmar_note"])

        none = compute_practical_metrics(_trades([-100, 50], ["", "bad"]))["drawdown"]
        self.assertIsNone(none["calmar_ratio"])
        self.assertTrue(none["calmar_note"])
        self.assertIsNone(none["longest_drawdown_days"])

        no_dd = compute_practical_metrics(_trades([100, 200]))["drawdown"]
        self.assertEqual(no_dd["max_drawdown_usd"], 0.0)
        self.assertIsNone(no_dd["recovery_factor"])
        self.assertIsNone(no_dd["calmar_ratio"])
        self.assertEqual(no_dd["longest_drawdown_trades"], 0)
        self.assertEqual(no_dd["longest_drawdown_days"], 0)
        self.assertTrue(no_dd["drawdown_recovered"])

    def test_longest_drawdown_recovered_and_not_recovered(self):
        # Peak on trade index 1 (day 1). Three trades later equity recovers exactly.
        # Then a final unrecovered drawdown lasts two trades.
        days = ["2026-01-01", "2026-01-02", "2026-01-03", "2026-01-04",
                "2026-01-12", "2026-01-13", "2026-01-15"]
        pnls = [0, 1000, -600, 300, 300, -100, -50]
        # index: 0.. ; trade 1 is a flat start; trade 2 sets peak 101000 on Jan 2.
        d = compute_practical_metrics(_trades(pnls[:2] + pnls[2:5], days[:5]))["drawdown"]
        self.assertEqual(d["longest_drawdown_trades"], 3)
        self.assertEqual(d["longest_drawdown_days"], 10)
        self.assertTrue(d["drawdown_recovered"])

        full = compute_practical_metrics(_trades(pnls, days))["drawdown"]
        self.assertEqual(full["longest_drawdown_trades"], 3)
        self.assertEqual(full["max_drawdown_usd"], 600.0)
        # The maximum drawdown episode itself recovered, even though a later one did not.
        self.assertTrue(full["drawdown_recovered"])

        open_d = compute_practical_metrics(
            _trades([100, -50, 200, -500, 100, 0],
                    ["2026-02-01", "2026-02-02", "2026-02-03", "2026-02-04", "2026-02-05", "2026-02-10"])
        )["drawdown"]
        self.assertEqual(open_d["longest_drawdown_trades"], 3)
        self.assertEqual(open_d["longest_drawdown_days"], 7)
        self.assertFalse(open_d["drawdown_recovered"])
        self.assertIn("not yet recovered", open_d["drawdown_note"])

    def test_drawdown_from_initial_capital(self):
        d = compute_practical_metrics(_trades([-1000, 500], ["2026-01-01", "2026-01-04"]))["drawdown"]
        self.assertEqual(d["max_drawdown_usd"], 1000.0)
        self.assertEqual(d["max_drawdown_pct"], 1.0)
        self.assertEqual(d["longest_drawdown_trades"], 2)
        self.assertEqual(d["longest_drawdown_days"], 3)
        self.assertFalse(d["drawdown_recovered"])

    def test_dollar_and_percentage_drawdowns_are_separate_maxima(self):
        # 100 -> 80 is -20 (-20%); 200 -> 170 is -30 (-15%).
        d = compute_practical_metrics(_trades([-20, 120, -30]), starting_cash=100)["drawdown"]
        self.assertEqual(d["max_drawdown_usd"], 30.0)
        self.assertEqual(d["max_drawdown_pct"], 20.0)
        self.assertTrue(d["drawdown_recovered"])

    def test_total_loss(self):
        m = compute_practical_metrics(_trades([-100, -10], ["2026-01-01", "2026-03-01"]), starting_cash=100)
        self.assertEqual(m["drawdown"]["cagr_pct"], -100.0)
        self.assertEqual(m["tail_risk"]["var_95_per_trade_pct"], 100.0)
        self.assertEqual(m["tail_risk"]["n_excluded_nonpositive_equity"], 1)
        json.dumps(m, allow_nan=False)


class TestPracticalCalendar(unittest.TestCase):
    def test_daily_grouping_limit_breach_and_consistency(self):
        t = _trades(
            [6000, -2000, -3000, 1000, 4000, -1000],
            ["2026-03-03 09:00", "2026-03-01T10:00:00Z", "2026-03-01 15:00",
             "2026-03-02", "2026-03-03T16:00", "2026-03-04"],
        )
        d = compute_practical_metrics(t, daily_loss_limit_pct=5.0)["daily"]
        self.assertEqual(d["status"], "OK")
        self.assertEqual(d["daily_pnl"], [
            {"date": "2026-03-01", "pnl_usd": -5000.0},
            {"date": "2026-03-02", "pnl_usd": 1000.0},
            {"date": "2026-03-03", "pnl_usd": 10000.0},
            {"date": "2026-03-04", "pnl_usd": -1000.0},
        ])
        self.assertEqual(d["n_days"], 4)
        self.assertEqual(d["worst_day"], {"date": "2026-03-01", "pnl_usd": -5000.0, "pct_of_start": -5.0})
        self.assertTrue(d["worst_day_breaches_limit"])  # equality is a breach
        self.assertEqual(d["days_breaching_limit"], 1)
        self.assertEqual(d["best_day"], {"date": "2026-03-03", "pnl_usd": 10000.0})
        self.assertEqual(d["best_day_share_of_total_profit_pct"], 200.0)  # 10000 / 5000
        self.assertEqual(d["consistency"]["best_day_share_of_total_profit_pct"], 200.0)

        relaxed = compute_practical_metrics(t, daily_loss_limit_pct=5.1)["daily"]
        self.assertFalse(relaxed["worst_day_breaches_limit"])
        self.assertEqual(relaxed["days_breaching_limit"], 0)

        strict = compute_practical_metrics(t, daily_loss_limit_pct=1.0)["daily"]
        self.assertEqual(strict["days_breaching_limit"], 2)

    def test_consistency_undefined_without_net_profit(self):
        for pnls in ([100, -100], [100, -300]):
            d = compute_practical_metrics(_trades(pnls))["daily"]
            self.assertIsNone(d["best_day_share_of_total_profit_pct"])
            self.assertTrue(d["consistency_note"])
        zero_limit = compute_practical_metrics(_trades([0, 100]), daily_loss_limit_pct=0)["daily"]
        self.assertFalse(zero_limit["worst_day_breaches_limit"])

    def test_monthly_grouping_and_returns(self):
        t = _trades(
            [-11000, 10000, 0, 9800, 5000, 0],
            ["2026-02-10", "2026-01-05", "2026-01-20", "2026-03-01", "2026-01-31", "2026-04-01"],
        )
        m = compute_practical_metrics(t)["monthly"]
        rows = [{k: row[k] for k in ("month", "pnl_usd", "return_pct")} for row in m["monthly"]]
        self.assertEqual(rows, [
            {"month": "2026-01", "pnl_usd": 15000.0, "return_pct": 15.0},
            {"month": "2026-02", "pnl_usd": -11000.0, "return_pct": round(-11000 / 115000 * 100, 3)},
            {"month": "2026-03", "pnl_usd": 9800.0, "return_pct": round(9800 / 104000 * 100, 3)},
            {"month": "2026-04", "pnl_usd": 0.0, "return_pct": 0.0},
        ])
        self.assertEqual(m["n_months"], 4)
        self.assertEqual(m["best_month"]["month"], "2026-01")
        self.assertEqual(m["worst_month"]["month"], "2026-02")
        self.assertEqual(m["pct_positive_months"], 50.0)

    def test_no_dates_and_partial_dates(self):
        m = compute_practical_metrics(_trades([100, -50, 20], ["", "not a date", None]))
        self.assertEqual(m["daily"]["status"], "NO_DATES")
        self.assertEqual(m["monthly"]["status"], "NO_DATES")
        self.assertEqual(m["trade_stats"]["n_trades"], 3)
        self.assertEqual(m["drawdown"]["net_profit_usd"], 70.0)

        p = compute_practical_metrics(_trades([100, 30, -50], ["2026-01-01", "bad", "2026-01-02"]))
        self.assertEqual(p["daily"]["n_undated_trades"], 1)
        self.assertEqual(p["daily"]["n_days"], 2)
        self.assertEqual(p["monthly"]["monthly"][0]["pnl_usd"], 50.0)

    def test_supported_broker_date_formats(self):
        dates = [
            "2026-11-03", "2026-11-03 10:00", "2026-11-03T23:30:00-05:00",
            "2026-11-03;15:10:04", "2026.11.03 14:30:00", "11/03/2026 10:20",
            "2026/11/03 10:20",
        ]
        d = compute_practical_metrics(_trades([1] * len(dates), dates))["daily"]
        self.assertEqual(d["daily_pnl"], [{"date": "2026-11-03", "pnl_usd": 7.0}])


class TestPracticalTailRisk(unittest.TestCase):
    def test_var_cvar_known_returns(self):
        # 21 evenly spaced returns from -10% to +10%, step 1%.
        returns = [i / 100 for i in range(-10, 11)]
        m = compute_practical_metrics(_from_returns(returns))["tail_risk"]
        self.assertTrue(m["per_trade"])
        self.assertAlmostEqual(m["var_95_per_trade_pct"], 9.0, places=3)
        self.assertAlmostEqual(m["cvar_95_per_trade_pct"], 9.5, places=3)

        other = compute_practical_metrics(_from_returns(returns), var_alpha=0.90)["tail_risk"]
        self.assertEqual(other["var_alpha"], 0.90)
        self.assertAlmostEqual(other["var_per_trade_pct"], 8.0, places=3)
        self.assertAlmostEqual(other["cvar_per_trade_pct"], 9.0, places=3)

    def test_var_uses_linear_interpolation_and_account_equity(self):
        # Returns: +50%, -20%, -10%, +30%. 5th percentile position = 0.15.
        returns = [0.50, -0.20, -0.10, 0.30]
        t = _from_returns(returns)
        m = compute_practical_metrics(t)["tail_risk"]
        q = -20.0 + 0.15 * 10.0
        self.assertAlmostEqual(m["var_95_per_trade_pct"], -q, places=3)
        self.assertAlmostEqual(m["cvar_95_per_trade_pct"], 20.0, places=3)

    def test_small_sample_warning_boundary(self):
        a = compute_practical_metrics(_trades([10, -5] * 49 + [10]))["tail_risk"]
        b = compute_practical_metrics(_trades([10, -5] * 50))["tail_risk"]
        self.assertEqual(a["n_returns"], 99)
        self.assertTrue(a["small_sample_warning"])
        self.assertIn("100", a["small_sample_message"])
        self.assertEqual(b["n_returns"], 100)
        self.assertFalse(b["small_sample_warning"])
        self.assertEqual(b["small_sample_message"], "")

    def test_normal_sample_moments(self):
        rng = np.random.default_rng(42)
        returns = rng.normal(0.0, 0.001, size=10000)
        m = compute_practical_metrics(_from_returns(returns))["tail_risk"]
        self.assertLess(abs(m["skewness"]), 0.1)
        self.assertLess(abs(m["kurtosis_pearson"] - 3.0), 0.2)
        self.assertAlmostEqual(m["excess_kurtosis"], m["kurtosis_pearson"] - 3.0, places=3)

    def test_exact_moments_and_degenerate_samples(self):
        x = np.array([0.0, 0.0, 0.0, 0.04])
        m = compute_practical_metrics(_from_returns(x))["tail_risk"]
        c = x - x.mean()
        m2 = np.mean(c ** 2)
        g1 = np.mean(c ** 3) / m2 ** 1.5
        expected_skew = math.sqrt(4 * 3) / 2 * g1
        expected_kurt = np.mean(c ** 4) / m2 ** 2
        self.assertAlmostEqual(m["skewness"], round(float(expected_skew), 3), places=3)
        self.assertAlmostEqual(m["kurtosis_pearson"], round(float(expected_kurt), 3), places=3)

        for pnls in ([100], [0, 0, 0]):
            flat = compute_practical_metrics(
                _trades(pnls) if len(pnls) > 1 else _trades([0])
            )["tail_risk"]
            self.assertIsNone(flat["skewness"])
            self.assertIsNone(flat["kurtosis_pearson"])
            self.assertEqual(flat["var_95_per_trade_pct"], 0.0)


class TestPracticalIntegration(unittest.TestCase):
    def test_full_audit_includes_practical_metrics(self):
        self.assertIn("compute_practical_metrics", quantaudit.__all__)
        self.assertIs(quantaudit.compute_practical_metrics, compute_practical_metrics)
        t = _trades([500, -300, 0, 800, -1200, 400] * 3)
        audit = run_full_audit(t, starting_cash=50000.0, n_paths=100, daily_loss_limit_pct=2.0)
        for key in ("strategy_name", "generated_at_utc", "overfitting", "monte_carlo",
                    "slippage", "exit_attribution", "regime_attribution", "live_drift", "trades"):
            self.assertIn(key, audit)
        self.assertEqual(
            audit["practical"],
            compute_practical_metrics(t, starting_cash=50000.0, daily_loss_limit_pct=2.0),
        )
        self.assertEqual(audit["practical"]["daily"]["daily_loss_limit_pct"], 2.0)
        json.dumps(audit["practical"], allow_nan=False)



class TestPracticalFeesAndTime(unittest.TestCase):
    def test_gross_vs_net_fees(self):
        tr = _trades([100.0, -50.0, 30.0])
        for x, c in zip(tr, [2.0, 3.0, -1.0]):
            x.commission = c
        f = compute_practical_metrics(tr)["fees"]
        self.assertTrue(f["fees_reported"])
        self.assertEqual(f["total_fees_usd"], 6.0)
        self.assertEqual(f["net_pnl_usd"], 80.0)
        self.assertEqual(f["gross_pnl_usd"], 86.0)
        self.assertEqual(f["fees_pct_of_gross_profit"], round(6.0 / 86.0 * 100, 3))
        self.assertEqual(f["avg_fee_per_trade_usd"], 2.0)

    def test_no_fees(self):
        f = compute_practical_metrics(_trades([10.0, -5.0]))["fees"]
        self.assertFalse(f["fees_reported"])
        self.assertEqual(f["gross_pnl_usd"], f["net_pnl_usd"])

    def test_hour_and_weekday_breakdowns(self):
        # 2026-01-05 is a Monday
        ts = ["2026-01-05 09:30", "2026-01-05T09:45:00", "2026-01-06 14:10", "2026-01-06 14:59:59"]
        b = compute_practical_metrics(_trades([100.0, -40.0, 20.0, 0.0], ts))["time_breakdowns"]
        self.assertEqual(b["hour_status"], "OK")
        self.assertEqual(set(b["by_hour"].keys()), {"09:00", "14:00"})
        self.assertEqual(b["by_hour"]["09:00"]["n_trades"], 2)
        self.assertEqual(b["by_hour"]["09:00"]["net_pnl_usd"], 60.0)
        self.assertEqual(b["by_hour"]["14:00"]["win_rate_pct"], 50.0)
        self.assertEqual(list(b["by_weekday"].keys()), ["Mon", "Tue"])
        self.assertEqual(b["by_weekday"]["Mon"]["expectancy_usd"], 30.0)

    def test_date_only_timestamps_have_no_hours(self):
        b = compute_practical_metrics(_trades([1.0, 2.0]))["time_breakdowns"]
        self.assertEqual(b["hour_status"], "NO_TIMES")
        self.assertEqual(b["by_hour"], {})
        self.assertEqual(sum(v["n_trades"] for v in b["by_weekday"].values()), 2)



class TestPracticalRMultiples(unittest.TestCase):
    def test_r_multiples_full_and_partial(self):
        tr = _trades([200.0, -100.0, -150.0, 0.0])
        for x, r in zip(tr, [100.0, 100.0, 100.0, 50.0]):
            x.risk = r
        r = compute_practical_metrics(tr)["r_multiples"]
        self.assertEqual(r["status"], "OK")
        self.assertEqual(r["expectancy_r"], round((2 - 1 - 1.5 + 0) / 4, 4))
        self.assertEqual(r["total_r"], -0.5)
        self.assertEqual(r["avg_win_r"], 2.0)
        self.assertEqual(r["avg_loss_r"], -1.25)
        self.assertEqual(r["largest_loss_r"], -1.5)
        self.assertEqual(r["pct_trades_below_minus_1r"], 25.0)
        self.assertFalse(r["implausible_r_flag"])

        tr2 = _trades([100.0, -50.0])
        tr2[0].risk = 50.0
        tr2[1].risk = None
        r2 = compute_practical_metrics(tr2)["r_multiples"]
        self.assertEqual(r2["status"], "PARTIAL")
        self.assertEqual(r2["coverage_pct"], 50.0)
        self.assertEqual(r2["expectancy_r"], 2.0)
        self.assertIsNone(r2["avg_loss_r"])

    def test_no_risk_data(self):
        tr = _trades([10.0, -5.0])
        tr[0].risk = 0.0
        r = compute_practical_metrics(tr)["r_multiples"]
        self.assertEqual(r["status"], "NO_RISK_DATA")

    def test_implausible_r_flag(self):
        tr = _trades([400.0])
        tr[0].risk = 5.0
        r = compute_practical_metrics(tr)["r_multiples"]
        self.assertTrue(r["implausible_r_flag"])
        self.assertIn("contract size", r["implausible_r_message"])


if __name__ == "__main__":
    unittest.main()
