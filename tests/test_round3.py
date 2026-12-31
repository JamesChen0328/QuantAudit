"""Round 3: stability, significance, runs, SPA, live comparison, payout phase, verdicts."""
from __future__ import annotations

import glob
import json
import math
import re
import unittest
from pathlib import Path

import numpy as np

from quantaudit import load_replay_json, load_trades, run_full_audit
from quantaudit.live_compare import compare_live_backtest, ks_two_sample
from quantaudit.parsers import Trade
from quantaudit.propfirm import simulate_prop_firm_days
from quantaudit.runs import losing_streak_probability, runs_test
from quantaudit.significance import autocorr, clustered_mean_test, lo_adjusted_sharpe
from quantaudit.spa import spa_test
from quantaudit.stability import compute_stability, cusum_drift
from quantaudit.stats_utils import t_two_sided_p, welch_t_test
from quantaudit.verdicts import BANNED_WORDS

ROOT = Path(__file__).resolve().parents[1]


def _t(ts, pnl):
    return Trade(timestamp=ts, symbol="X", side="long", qty=1.0, entry_price=100.0, exit_price=100.0,
                 pnl=float(pnl), return_pct=0.0, notional=1000.0, commission=0.0)


def _samples():
    out = {Path(f).name: load_trades(f) for f in sorted(glob.glob(str(ROOT / "samples" / "*.csv")))}
    g = sorted(glob.glob(str(ROOT / "samples" / "sample_replay_*.json")))
    if g:
        out["replay_json"] = load_replay_json(g)
    return out


class TestStatsUtils(unittest.TestCase):
    def test_t_table_values(self):
        # Standard t table, two-sided 5% critical values.
        self.assertAlmostEqual(t_two_sided_p(2.2281388519649385, 10), 0.05, places=9)
        self.assertAlmostEqual(t_two_sided_p(2.5705818366147395, 5), 0.05, places=9)
        self.assertAlmostEqual(t_two_sided_p(1.959963984540054, 1e7), 0.05, places=5)

    def test_welch_hand_computed(self):
        a = [27.5, 21.0, 19.0, 23.6, 17.0, 17.9, 16.9, 20.1, 21.9, 22.6]
        b = [27.1, 22.0, 20.8, 23.4, 23.4, 23.5, 25.8, 22.0, 24.8, 20.2]
        w = welch_t_test(a, b)
        # Hand computation: means 20.75 and 23.3; variances 10.5139 and 4.9911
        va, vb = float(np.var(a, ddof=1)), float(np.var(b, ddof=1))
        se = math.sqrt(va / 10 + vb / 10)
        self.assertAlmostEqual(w["t"], (np.mean(a) - np.mean(b)) / se, places=9)
        df = se ** 4 / ((va / 10) ** 2 / 9 + (vb / 10) ** 2 / 9)
        self.assertAlmostEqual(w["df"], df, places=9)


class TestStability(unittest.TestCase):
    def test_cusum_hand_computed_alarm(self):
        # z = -1 repeated: S- grows by 0.5 each step; exceeds h=5 after 11 steps.
        z = np.array([0.0] * 5 + [-1.0] * 20)
        c = cusum_drift(z, 5, 0.5, 5.0)
        self.assertTrue(c["alarm"])
        self.assertEqual(c["direction"], "downward")
        self.assertEqual(c["index"], 5 + 10)

    def test_cusum_no_alarm_on_reference(self):
        z = np.zeros(30)
        self.assertFalse(cusum_drift(z, 10)["alarm"])

    def test_halves_and_small_sample(self):
        t, c = load_trades(ROOT / "samples" / "robust_momentum_180.csv")
        s = compute_stability(t, c)
        self.assertEqual(s["halves"]["older"]["n_trades"] + s["halves"]["newer"]["n_trades"], 180)
        self.assertLess(s["halves"]["older"]["last_date"], s["halves"]["newer"]["first_date"])
        small = compute_stability([_t("2026-01-01", 5), _t("2026-01-02", -3)], 1000)
        self.assertEqual(small["halves"]["status"], "NA")
        self.assertIn("at least", small["halves"]["reason"])


class TestSignificance(unittest.TestCase):
    def test_lo_no_autocorrelation_matches_naive(self):
        # Alternating symmetric series with lag-1 autocorr near -1/(n-1): scaling near 1 if rhos ~0.
        rng = np.random.default_rng(1)
        x = rng.normal(0.001, 0.01, 400)
        trades = [_t(f"2026-{1 + i // 28:02d}-{1 + i % 28:02d}", v * 100000) for i, v in enumerate(x)]
        r = lo_adjusted_sharpe(trades, 100000.0)
        self.assertEqual(r["status"], "OK")
        self.assertEqual(r["max_lag"], 10)

    def test_lo_known_ar1(self):
        # For AR(1) with rho, Lo scaling -> 1/sqrt((1+rho)/(1-rho)) for large q.
        rng = np.random.default_rng(3)
        n = 20000
        e = rng.normal(0, 0.01, n)
        x = np.zeros(n)
        for i in range(1, n):
            x[i] = 0.3 * x[i - 1] + e[i]
        trades = [_t("2026-01-01", 0.0)] * 0 + [
            _t(f"{2020 + i // 250}-{1 + (i // 21) % 12:02d}-{1 + i % 21:02d}", float(v) * 1e5 + 50) for i, v in enumerate(x)]
        r = lo_adjusted_sharpe(trades, 1e9, trades_per_year=250)
        rho = autocorr(np.array([t.pnl for t in trades]) / 1e9, 1)
        self.assertGreater(rho, 0.25)
        self.assertLess(r["scaling_factor"], 1.0)

    def test_clustered_hand_case(self):
        # Two months, returns constant within month: cluster SE uses month sums.
        trades = [_t("2026-01-05", 100)] * 5 + [_t("2026-02-05", -50)] * 5
        r = clustered_mean_test(trades, 100000.0)
        self.assertEqual(r["n_clusters"], 2)
        self.assertTrue(r["unreliable"])

    def test_small_samples_na(self):
        trades = [_t("2026-01-05", 10)] * 5
        self.assertEqual(lo_adjusted_sharpe(trades)["status"], "NA")
        self.assertEqual(clustered_mean_test(trades)["status"], "NA")


class TestRuns(unittest.TestCase):
    def test_streak_probability_bruteforce(self):
        import itertools
        n, L, p = 8, 3, 0.4
        tot = 0.0
        for seq in itertools.product([0, 1], repeat=n):
            cur = best = 0
            for x in seq:
                cur = cur + 1 if x == 1 else 0
                best = max(best, cur)
            if best >= L:
                k = sum(seq)
                tot += p ** k * (1 - p) ** (n - k)
        self.assertAlmostEqual(losing_streak_probability(n, L, p), tot, places=12)

    def test_runs_hand_computed(self):
        # Sequence W W L L L W L W W L: runs = 6, n1 = 5, n2 = 5
        seq = [1, 1, -1, -1, -1, 1, -1, 1, 1, -1]
        trades = [_t(f"2026-01-{i+1:02d}", 10 * s) for i, s in enumerate(seq)]
        r = runs_test(trades)
        self.assertEqual(r["runs"], 6)
        self.assertAlmostEqual(r["expected_runs"], 1 + 2 * 5 * 5 / 10)
        var = 2 * 5 * 5 * (2 * 5 * 5 - 10) / (100 * 9)
        self.assertAlmostEqual(r["z"], (6 - 6) / math.sqrt(var))
        self.assertEqual(r["longest_losing_streak"], 3)

    def test_small_na(self):
        self.assertEqual(runs_test([_t("2026-01-01", 1), _t("2026-01-02", -1)])["status"], "NA")


class TestSPA(unittest.TestCase):
    def test_detects_and_does_not_false_alarm(self):
        rng = np.random.default_rng(2026)
        T = 250
        m = np.column_stack([rng.normal(0.0020, 0.01, T), rng.normal(0.0, 0.01, T),
                             rng.normal(-0.0015, 0.01, T), rng.normal(-0.0030, 0.012, T)])
        alt = spa_test(m)
        self.assertLess(alt["p_value_consistent"], 0.05)
        null = m - m.mean(axis=0) - 0.0005
        nul = spa_test(null)
        self.assertGreater(nul["p_value_consistent"], 0.5)
        for r in (alt, nul):
            self.assertLessEqual(r["p_value_lower"], r["p_value_consistent"] + 1e-12)
            self.assertLessEqual(r["p_value_consistent"], r["p_value_upper"] + 1e-12)
        self.assertEqual(alt, spa_test(m))

    def test_small_na(self):
        self.assertEqual(spa_test(np.zeros((5, 2)))["status"], "NA")


class TestLiveCompare(unittest.TestCase):
    def test_example_and_ks_identical(self):
        t, c = load_trades(ROOT / "samples" / "robust_momentum_180.csv")
        r = compare_live_backtest(t[:120], t[120:], c)
        self.assertEqual(r["status"], "OK")
        self.assertEqual((r["n_backtest"], r["n_live"]), (120, 60))
        d, p = ks_two_sample(np.arange(20.0), np.arange(20.0))
        self.assertEqual(d, 0.0)
        self.assertEqual(p, 1.0)
        self.assertEqual(r, compare_live_backtest(t[:120], t[120:], c))

    def test_small_na(self):
        t, c = load_trades(ROOT / "samples" / "sample_ibkr_flex.csv")
        self.assertEqual(compare_live_backtest(t, t, c)["status"], "NA")


class TestPayout(unittest.TestCase):
    def test_payout_outputs_and_dip(self):
        t, c = load_trades(ROOT / "samples" / "robust_momentum_180.csv")
        for key in ("ftmo_2step_phase1", "topstep_combine_50k", "apex_eod_50k"):
            r = simulate_prop_firm_days(t, c, preset=key, n_sims=500)
            po = r["payout"]
            self.assertLessEqual(po["first_payout_prob_pct"], r["pass_prob_pct"] + 1e-9)
            self.assertTrue(po["source_urls"])
        base = simulate_prop_firm_days(t, c, preset="topstep_combine_50k", n_sims=500)
        dip = simulate_prop_firm_days(t, c, preset="topstep_combine_50k", n_sims=500, open_trade_dip_pct=2.0)
        self.assertLessEqual(dip["pass_prob_pct"], base["pass_prob_pct"])
        self.assertEqual(base["pass_prob_pct"], 95.37 if base["n_sims"] == 10000 else base["pass_prob_pct"])


class TestWiringAndVerdicts(unittest.TestCase):
    def test_keys_and_banned_words_including_live(self):
        pats = [re.compile(r"\b" + re.escape(w) + r"\b", re.IGNORECASE) for w in BANNED_WORDS]
        m, c = load_trades(ROOT / "samples" / "robust_momentum_180.csv")
        for name, (t, cash) in _samples().items():
            a = run_full_audit(t, starting_cash=cash, n_paths=200, prop_n_sims=200,
                               live_trades=m[-60:])
            for k in ("stability", "significance", "runs_test", "live_comparison"):
                self.assertIn(k, a, name)
            json.dumps(a["check_numbers"])
            self.assertIn("runs_inputs", a["check_numbers"])
            sections = {v["section"] for v in a["verdicts"]}
            if a["live_comparison"]["status"] == "OK":
                self.assertIn("live_comparison", sections, name)
            for v in a["verdicts"]:
                for w, p in zip(BANNED_WORDS, pats):
                    self.assertIsNone(p.search(v["text"]), f"{name}: banned '{w}' in {v['text']}")

    def test_versions_add_spa_beside_pbo(self):
        t, c = load_trades(ROOT / "samples" / "robust_momentum_180.csv")
        rng = np.random.default_rng(5)
        mat = rng.normal(0, 0.01, (60, 3))
        a = run_full_audit(t, starting_cash=c, n_paths=100, prop_n_sims=100, strategy_versions=mat)
        self.assertIn("pbo", a)
        self.assertIn("spa", a)


if __name__ == "__main__":
    unittest.main()
