"""Unit tests for QuantAudit statistical overfitting, Monte Carlo, slippage, and drift engines."""

import tempfile
import unittest
from pathlib import Path

import numpy as np

from quantaudit.overfitting import compute_overfitting_metrics, probabilistic_sharpe_ratio
from quantaudit.parsers import Trade, load_replay_json, load_trades
from quantaudit.pbo import compute_pbo_cpcv
from quantaudit.risk import compute_live_drift, compute_regime_attribution, run_monte_carlo, run_slippage_sweep


def _make_trades(pnls, notional=15000.0):
    return [
        Trade(
            timestamp=f"2026-12-{(i % 28) + 1:02d}",
            symbol="SPY",
            side="long",
            qty=100,
            entry_price=notional / 100.0,
            exit_price=notional / 100.0 + p / 100.0,
            pnl=float(p),
            return_pct=(float(p) / notional) * 100.0,
            notional=notional,
        )
        for i, p in enumerate(pnls)
    ]


class TestQuantAudit(unittest.TestCase):
    def test_dsr_penalizes_multiple_testing(self):
        rng = np.random.default_rng(7)
        trades = _make_trades(rng.normal(120.0, 450.0, size=120))
        low_n = compute_overfitting_metrics(trades, starting_cash=100000.0, n_trials=1)
        high_n = compute_overfitting_metrics(trades, starting_cash=100000.0, n_trials=500)
        self.assertGreater(low_n["dsr_pct"], high_n["dsr_pct"])
        self.assertAlmostEqual(low_n["psr_pct"], low_n["dsr_pct"], places=1)

    def test_psr_bounds(self):
        p = probabilistic_sharpe_ratio(sr=0.35, sr_benchmark=0.0, n_obs=100, skew=0.0, kurt=3.0)
        self.assertGreater(p, 0.99)
        p_neg = probabilistic_sharpe_ratio(sr=-0.2, sr_benchmark=0.0, n_obs=100, skew=0.0, kurt=3.0)
        self.assertLess(p_neg, 0.05)

    def test_monte_carlo_probabilities_sum_to_100(self):
        rng = np.random.default_rng(11)
        trades = _make_trades(rng.normal(180.0, 500.0, size=80))
        mc = run_monte_carlo(trades, starting_cash=100000.0, n_paths=2000, seed=99)
        s = mc["survival"]
        total = s["pass_prob_pct"] + s["fail_max_dd_pct"] + s["fail_daily_loss_pct"] + s["unresolved_pct"]
        self.assertAlmostEqual(total, 100.0, places=1)
        self.assertGreaterEqual(mc["drawdown_dist_pct"]["p99"], mc["drawdown_dist_pct"]["p95"])

    def test_slippage_sweep_monotonically_reduces_pnl(self):
        trades = _make_trades([300.0, -100.0, 250.0, 150.0, -80.0] * 10, notional=20000.0)
        sw = run_slippage_sweep(trades, starting_cash=100000.0)
        self.assertGreater(sw["breakeven_slippage_bps_per_side"], 0.0)
        pnls = [row["net_pnl_usd"] for row in sw["sweep"]]
        self.assertEqual(pnls, sorted(pnls, reverse=True))

    def test_live_drift_flags_degradation(self):
        rng = np.random.default_rng(3)
        bt = _make_trades(rng.normal(250.0, 300.0, size=80))
        live_bad = _make_trades(rng.normal(-180.0, 350.0, size=30))
        live_ok = _make_trades(rng.normal(240.0, 300.0, size=30))
        d_bad = compute_live_drift(bt, live_bad)
        d_ok = compute_live_drift(bt, live_ok)
        self.assertTrue(d_bad["alert"])
        self.assertFalse(d_ok["alert"])

    def test_tradingview_csv_parser(self):
        tv_csv = (
            "Trade #,Type,Signal,Date/Time,Price USD,Contracts,Profit USD,Profit %\n"
            "1,Entry long,Buy,2026-12-01 09:30,100.00,10,,\n"
            "1,Exit long,TP,2026-12-01 11:00,105.00,10,50.00,5.00%\n"
            "2,Entry short,Sell,2026-12-02 09:30,105.00,10,,\n"
            "2,Exit short,SL,2026-12-02 10:15,107.00,10,-20.00,-1.90%\n"
        )
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "tv.csv"
            p.write_text(tv_csv, encoding="utf-8")
            trades, _ = load_trades(p)
        self.assertEqual(len(trades), 2)
        self.assertAlmostEqual(trades[0].pnl, 50.0)
        self.assertEqual(trades[1].side, "short")
        self.assertAlmostEqual(trades[1].pnl, -20.0)

    def test_replay_json_parse(self):
        replays = sorted((Path(__file__).resolve().parents[1] / "samples").glob("sample_replay_*.json"))
        if not replays:
            self.skipTest("Replay JSON samples (samples/sample_replay_*.json) are absent.")
        trades, cash = load_replay_json(replays)
        self.assertGreater(len(trades), 0)
        self.assertGreater(cash, 0)


    def test_pbo_cpcv_noise_vs_true_edge(self):
        rng = np.random.default_rng(42)
        noise = rng.normal(0.0, 0.01, size=(120, 16))
        pbo_noise = compute_pbo_cpcv(noise, n_splits=8, purge_bars=1, embargo_bars=1, seed=7)
        self.assertGreaterEqual(pbo_noise["pbo"], 0.30)

        with_edge = noise.copy()
        with_edge[:, 0] = rng.normal(0.015, 0.01, size=120)
        pbo_edge = compute_pbo_cpcv(with_edge, n_splits=8, purge_bars=1, embargo_bars=1, seed=7)
        self.assertLess(pbo_edge["pbo"], 0.15)
        self.assertIn("logit_summary", pbo_edge)

    def test_block_bootstrap_mc_vs_iid(self):
        pnls = ([500.0] * 8 + [-600.0] * 6) * 4
        trades = _make_trades(pnls)
        mc_iid = run_monte_carlo(trades, n_paths=2000, horizon_trades=60, bootstrap_method="iid", seed=19)
        mc_blk = run_monte_carlo(trades, n_paths=2000, horizon_trades=60, bootstrap_method="stationary", block_size=6, seed=19)
        self.assertEqual(mc_blk["bootstrap"]["avg_block_size"], 6)
        self.assertGreater(mc_blk["drawdown_dist_pct"]["p95"], mc_iid["drawdown_dist_pct"]["p95"])

    def test_regime_and_exit_reason_attribution(self):
        trades = _make_trades([300.0, 250.0, -100.0, -80.0, 400.0, -120.0] * 3)
        for i, t in enumerate(trades):
            t.regime = "trend" if i % 2 == 0 else "chop"
            t.exit_reason = "take_profit" if t.pnl > 0 else "stop_loss"
        attr = compute_regime_attribution(trades, starting_cash=100000.0)
        self.assertTrue(attr["has_explicit_regimes"])
        self.assertEqual(set(attr["by_regime"].keys()), {"trend", "chop"})
        self.assertEqual(set(attr["by_exit_reason"].keys()), {"take_profit", "stop_loss"})
        self.assertGreater(attr["by_exit_reason"]["take_profit"]["win_rate_pct"], 99.0)
        self.assertEqual(attr["by_exit_reason"]["stop_loss"]["win_rate_pct"], 0.0)


if __name__ == "__main__":
    unittest.main()
