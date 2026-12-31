"""Rigorous mathematical verification tests for PBO/CPCV, Block-Bootstrap Monte Carlo, and Regime Attribution."""

import math
import unittest
from pathlib import Path

import numpy as np

from quantaudit import (
    Trade,
    compute_cpcv_stability,
    compute_overfitting_metrics,
    compute_pbo_cpcv,
    compute_regime_attribution,
    estimate_optimal_block_size,
    load_replay_json,
    min_track_record_length,
    run_full_audit,
    run_monte_carlo,
)
from quantaudit.overfitting import _build_purged_embargoed_indices


def _make_trades(pnls, notional=15000.0, regimes=None, sides=None, symbols=None):
    out = []
    for i, p in enumerate(pnls):
        out.append(
            Trade(
                timestamp=f"2026-12-{(i % 28) + 1:02d} 10:00",
                symbol=symbols[i] if symbols else "SPY",
                side=sides[i] if sides else "long",
                qty=100,
                entry_price=notional / 100.0,
                exit_price=notional / 100.0 + float(p) / 100.0,
                pnl=float(p),
                return_pct=(float(p) / notional) * 100.0,
                notional=notional,
                regime=regimes[i] if regimes else "",
            )
        )
    return out


class TestPBOCPCV(unittest.TestCase):
    def test_pbo_high_on_pure_noise_trials(self):
        rng = np.random.default_rng(101)
        # 160 periods x 24 pure zero-mean Gaussian noise trials
        noise_mat = rng.normal(0.0, 0.01, size=(160, 24))
        res = compute_pbo_cpcv(noise_mat, n_splits=10, purge_bars=1, embargo_bars=1, seed=42)
        self.assertNotIn("error", res)
        self.assertGreaterEqual(res["pbo"], 0.35)
        self.assertLessEqual(res["pbo"], 0.70)
        self.assertEqual(res["n_combinations_evaluated"], math.comb(10, 5))

    def test_pbo_low_when_true_edge_exists(self):
        rng = np.random.default_rng(202)
        mat = rng.normal(0.0, 0.01, size=(160, 20))
        # Trial 7 has genuine persistent positive alpha across all time blocks
        mat[:, 7] = rng.normal(0.012, 0.01, size=160)
        res = compute_pbo_cpcv(mat, n_splits=8, purge_bars=2, embargo_bars=1, seed=42)
        self.assertNotIn("error", res)
        self.assertLess(res["pbo"], 0.10)
        self.assertEqual(res["verdict"], "LOW OVERFIT RISK")
        self.assertGreater(res["mean_oos_selected_score"], 0.5)

    def test_pbo_tied_trials_unbiased_half(self):
        rng = np.random.default_rng(303)
        base = rng.normal(0.002, 0.01, size=(80, 1))
        tied = np.repeat(base, 5, axis=1)
        res = compute_pbo_cpcv(tied, n_splits=8, purge_bars=0, embargo_bars=0)
        self.assertAlmostEqual(res["pbo"], 0.5, places=4)

    def test_purge_and_embargo_boundary_isolation(self):
        # 4 blocks of 20 obs each: [0..20), [20..40), [40..60), [60..80)
        slices = [(0, 20), (20, 40), (40, 60), (60, 80)]
        # IS = {0, 2}, OOS = {1, 3} -> boundaries at 20, 40, 60
        is_idx, oos_idx = _build_purged_embargoed_indices(
            slices, is_blocks={0, 2}, purge_bars=3, embargo_bars=2
        )
        # Zero overlap
        self.assertEqual(len(set(is_idx).intersection(set(oos_idx))), 0)
        # Block 0 right edge purged: max < 17
        self.assertNotIn(17, is_idx)
        self.assertNotIn(18, is_idx)
        self.assertNotIn(19, is_idx)
        self.assertIn(16, is_idx)
        # Block 1 follows IS block 0 -> start embargoed by 2 (20, 21 excluded, 22 included)
        self.assertNotIn(20, oos_idx)
        self.assertNotIn(21, oos_idx)
        self.assertIn(22, oos_idx)
        # Block 2 touches OOS on both sides -> purged 3 on left (40..42) and 3 on right (57..59)
        self.assertNotIn(42, is_idx)
        self.assertIn(43, is_idx)
        self.assertIn(56, is_idx)
        self.assertNotIn(57, is_idx)

    def test_pbo_sortino_and_mean_metrics_and_guards(self):
        rng = np.random.default_rng(404)
        mat = rng.normal(0.001, 0.01, size=(64, 6))
        for m in ("sharpe", "sortino", "mean"):
            res = compute_pbo_cpcv(mat, n_splits=6, metric=m)
            self.assertEqual(res["metric"], m)
            self.assertTrue(0.0 <= res["pbo"] <= 1.0)
        self.assertIn("error", compute_pbo_cpcv(mat[:, :1]))
        self.assertIn("error", compute_pbo_cpcv(mat[:10, :]))

    def test_single_strategy_cpcv_stability(self):
        rng = np.random.default_rng(505)
        strong = rng.normal(0.008, 0.01, size=100)
        res = compute_cpcv_stability(strong, n_splits=8, purge_bars=1, embargo_bars=1)
        self.assertEqual(res["status"], "OK")
        self.assertLess(res["prob_oos_negative_pct"], 5.0)
        self.assertGreater(res["oos_sharpe_median"], 0.4)


class TestBlockBootstrapMonteCarlo(unittest.TestCase):
    def test_block_bootstrap_captures_clustered_drawdown_vs_iid(self):
        # Construct strongly autocorrelated winning/losing streaks (8-trade streaks)
        # Positive mean overall (+$50/trade), but losses cluster in 8-trade runs (-$600 each)
        pattern = [500.0] * 10 + [-600.0] * 8 + [550.0] * 10 + [-550.0] * 8
        pnls = pattern * 3  # 108 trades
        trades = _make_trades(pnls)

        step_rets = np.array(pnls) / 100000.0
        auto_b, rho_r, _ = estimate_optimal_block_size(step_rets)
        self.assertGreater(rho_r, 0.6)
        self.assertGreaterEqual(auto_b, 4)

        mc_iid = run_monte_carlo(
            trades, starting_cash=100000.0, n_paths=4000, horizon_trades=80,
            bootstrap_method="iid", seed=123
        )
        mc_stat = run_monte_carlo(
            trades, starting_cash=100000.0, n_paths=4000, horizon_trades=80,
            bootstrap_method="stationary", seed=123
        )
        mc_circ = run_monte_carlo(
            trades, starting_cash=100000.0, n_paths=4000, horizon_trades=80,
            bootstrap_method="circular", seed=123
        )

        # Autocorrelation-preserving block bootstraps must show materially higher tail drawdown
        self.assertGreater(mc_stat["drawdown_dist_pct"]["p95"], mc_iid["drawdown_dist_pct"]["p95"])
        self.assertGreater(mc_circ["drawdown_dist_pct"]["p95"], mc_iid["drawdown_dist_pct"]["p95"])
        self.assertGreater(mc_stat["drawdown_dist_pct"]["cvar95"], mc_iid["drawdown_dist_pct"]["cvar95"])

        # Probabilities sum to 100% for all methods
        for mc in (mc_iid, mc_stat, mc_circ):
            s = mc["survival"]
            total = s["pass_prob_pct"] + s["fail_max_dd_pct"] + s["fail_daily_loss_pct"] + s["unresolved_pct"]
            self.assertAlmostEqual(total, 100.0, places=1)

    def test_static_vs_trailing_prop_firm_drawdown_mode(self):
        rng = np.random.default_rng(77)
        trades = _make_trades(rng.normal(250.0, 900.0, size=80))
        mc_trailing = run_monte_carlo(
            trades, n_paths=3000, drawdown_mode="trailing", seed=55
        )
        mc_static = run_monte_carlo(
            trades, n_paths=3000, drawdown_mode="static", seed=55
        )
        # Trailing DD is always at least as strict as static DD from initial equity
        self.assertGreaterEqual(
            mc_trailing["survival"]["fail_max_dd_pct"],
            mc_static["survival"]["fail_max_dd_pct"],
        )


class TestRegimeAttributionAndEdgeCases(unittest.TestCase):
    def test_explicit_regime_conservation_and_concentration(self):
        # 85% of positive PnL comes from TREND_UP; CHOP is negative
        pnls = [400.0] * 10 + [-100.0] * 10 + [60.0] * 10
        regimes = ["TREND_UP"] * 10 + ["CHOP"] * 10 + ["HIGH_VOL"] * 10
        sides = ["long"] * 15 + ["short"] * 15
        symbols = ["NVDA"] * 20 + ["SPY"] * 10
        trades = _make_trades(pnls, regimes=regimes, sides=sides, symbols=symbols)

        attr = compute_regime_attribution(trades, starting_cash=100000.0)
        self.assertTrue(attr["has_explicit_regimes"])
        self.assertEqual(sum(v["n_trades"] for v in attr["by_regime"].values()), len(trades))
        self.assertAlmostEqual(
            sum(v["net_pnl"] for v in attr["by_regime"].values()), sum(pnls), places=2
        )
        self.assertEqual(attr["regime_concentration"]["dominant_bucket"], "TREND_UP")
        self.assertTrue(attr["regime_concentration"]["concentrated_flag"])
        self.assertEqual(sum(v["n_trades"] for v in attr["by_volatility_regime"].values()), len(trades))
        self.assertEqual(set(attr["by_side"].keys()), {"long", "short"})
        self.assertEqual(set(attr["by_symbol"].keys()), {"NVDA", "SPY"})

    def test_outlier_dependency_flag(self):
        # One lucky +$5000 trade masking 19 losing -$100 trades (net +$3100, but negative ex top 5%)
        pnls = [5000.0] + [-100.0] * 19
        trades = _make_trades(pnls)
        attr = compute_regime_attribution(trades)
        tail = attr["tail_and_concentration"]
        self.assertFalse(tail["profitable_ex_top_5pct"])
        self.assertAlmostEqual(tail["net_pnl_ex_top_5pct_usd"], -1900.0, places=2)
        self.assertEqual(tail["max_loss_streak"], 19)

    def test_identical_stop_loss_sortino_and_edge_cases(self):
        # Identical stop-losses (-$200) previously caused conditional std(losses) == 0 -> Sortino == 0 bug
        pnls = [400.0, -200.0, 500.0, -200.0, 350.0, -200.0] * 6
        trades = _make_trades(pnls)
        m = compute_overfitting_metrics(trades, starting_cash=100000.0, n_trials=10)
        self.assertGreater(m["sortino_annualized"], 0.0)
        self.assertIn("cpcv_stability", m)
        self.assertEqual(m["cpcv_stability"]["status"], "OK")

        # Single trade guard
        m1 = compute_overfitting_metrics(_make_trades([100.0]))
        self.assertEqual(m1["n_trades"], 1)
        self.assertEqual(min_track_record_length(-0.1, 0.0, 0.0, 3.0), float("inf"))

    def test_full_audit_end_to_end_on_replay_json(self):
        replays = sorted((Path(__file__).resolve().parents[1] / "samples").glob("sample_replay_*.json"))
        if not replays:
            self.skipTest("Replay JSON samples (samples/sample_replay_*.json) are absent.")
        trades, cash = load_replay_json(replays)
        audit = run_full_audit(trades, strategy_name="Replay JSON sample", starting_cash=cash, n_paths=1000)
        self.assertIn("cpcv_stability", audit["overfitting"])
        self.assertIn("bootstrap", audit["monte_carlo"])
        self.assertIn("regime_attribution", audit)


if __name__ == "__main__":
    unittest.main()
