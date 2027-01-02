"""Round 4: robustness panel, prop-rule time machine, preset history, wiring."""
from __future__ import annotations

import glob
import json
import re
import unittest
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from quantaudit import load_replay_json, load_trades, run_full_audit
from quantaudit.parsers import Trade
from quantaudit.propfirm import PROP_FIRM_PRESETS, simulate_prop_firm_days
from quantaudit.robustness import compute_robustness
from quantaudit.rule_diff import compare_rule_sets, newcombe_paired_ci, replay
from quantaudit.verdicts import BANNED_WORDS

ROOT = Path(__file__).resolve().parents[1]


def _t(ts, pnl):
    return Trade(timestamp=ts, symbol="X", side="long", qty=1.0, entry_price=100.0, exit_price=100.0,
                 pnl=float(pnl), return_pct=0.0, notional=1000.0, commission=0.0)


def _series(pnls, start=date(2026, 1, 5)):
    return [_t((start + timedelta(days=i)).isoformat(), p) for i, p in enumerate(pnls)]


class RobustnessTests(unittest.TestCase):
    def test_hand_computed_removal(self):
        pnls = [100, -50, 300, 20, -80, 40, 10, -30, 60, -10, 25, 15]
        trades = _series(pnls)
        r = compute_robustness(trades, 10000.0, n_boot=200, seed=1)
        self.assertEqual(r["status"], "OK")
        net = sum(pnls)
        self.assertAlmostEqual(r["baseline"]["net_pnl"], net)
        best = sorted(pnls, reverse=True)
        worst = sorted(pnls)
        rows = {x["label"]: x for x in r["remove_best"]}
        self.assertAlmostEqual(rows["1"]["net_pnl"], net - best[0])
        self.assertAlmostEqual(rows["3"]["net_pnl"], net - sum(best[:3]))
        self.assertAlmostEqual(rows["5"]["net_pnl"], net - sum(best[:5]))
        self.assertEqual(rows["10%"]["k"], 1)  # round(1.2) = 1
        wrows = {x["label"]: x for x in r["remove_worst"]}
        self.assertAlmostEqual(wrows["3"]["net_pnl"], net - sum(worst[:3]))
        arr = np.array(pnls)
        kept = np.delete(arr, int(np.argmax(arr)))
        eq = 10000.0 + np.cumsum(kept)
        prev = np.concatenate([[10000.0], eq[:-1]])
        rets = kept / prev
        self.assertAlmostEqual(rows["1"]["sharpe_per_trade"], rets.mean() / rets.std(ddof=1))
        gp = sum(p for p in kept if p > 0)
        gl = -sum(p for p in kept if p < 0)
        self.assertAlmostEqual(rows["1"]["profit_factor"], gp / gl)

    def test_smallest_k(self):
        # net 40; best trades 50, 30 -> removing 2 leaves -40.
        pnls = [50, 30, -10, -10, -5, -5, -5, -5, 5, -5]
        r = compute_robustness(_series(pnls), 10000.0, n_boot=100)
        self.assertEqual(r["smallest_k_best_removed_net_le_zero"]["k"], 1)
        self.assertAlmostEqual(r["smallest_k_best_removed_net_le_zero"]["pct_of_log"], 10.0)
        r2 = compute_robustness(_series([10] * 10 + [-1] * 2), 10000.0, n_boot=100)
        self.assertIsNone(r2["smallest_k_best_removed_net_le_zero"]["k"])
        self.assertIn("none up to 20%", r2["smallest_k_best_removed_net_le_zero"]["note"])

    def test_random_drop_deterministic_and_bounds(self):
        t, c = load_trades(str(ROOT / "samples/overfit_scalper_120.csv"))
        a = compute_robustness(t, c)["random_drop"]
        b = compute_robustness(t, c)["random_drop"]
        self.assertEqual(a, b)
        self.assertEqual(a["n_boot"], 2000)
        for x in a["results"]:
            self.assertGreaterEqual(x["prob_net_pnl_le_zero"], 0.0)
            self.assertLessEqual(x["prob_net_pnl_le_zero"], 1.0)
        # all-positive log: dropping any trades never makes net <= 0
        z = compute_robustness(_series([5.0] * 20), 10000.0, n_boot=200)["random_drop"]
        self.assertTrue(all(x["prob_net_pnl_le_zero"] == 0.0 for x in z["results"]))

    def test_periods_and_concentration(self):
        trades = [_t("2024-02-01", 100), _t("2024-08-01", -20)] + \
                 [_t("2025-03-01", 50), _t("2025-09-01", -80)] + \
                 [_t("2026-01-10", 10), _t("2026-06-10", 5)] * 3
        r = compute_robustness(trades, 10000.0, n_boot=100)
        bp = r["by_period"]
        self.assertEqual(bp["period_type"], "year")
        self.assertEqual([p["period"] for p in bp["periods"]], ["2024", "2025", "2026"])
        self.assertAlmostEqual(bp["periods"][1]["net_pnl"], -30)
        self.assertAlmostEqual(bp["share_above_zero"], 2 / 3)
        q = compute_robustness(_series([10, -5, 20, 3, -1, 4, 6, -2, 8, 1]), 10000.0, n_boot=100)
        self.assertEqual(q["by_period"]["period_type"], "quarter")
        cc = r["concentration"]
        pn = np.array([t.pnl for t in trades])
        self.assertAlmostEqual(cc["top5_trades_share"], np.sort(pn)[::-1][:5].sum() / pn.sum())

    def test_small_sample_na(self):
        r = compute_robustness(_series([1, 2, 3]), 10000.0)
        self.assertEqual(r["status"], "NA")
        self.assertIn("at least", r["reason"])


STATIC = {"label": "synthetic static", "account_size": 50000.0, "profit_target": 3000.0,
          "max_overall_loss": 2000.0, "drawdown_mode": "static", "max_daily_loss": None,
          "min_trading_days": 1, "consistency": None, "max_days": 30}


class RuleDiffTests(unittest.TestCase):
    def test_newcombe_hand_value(self):
        # a=70, b=20, c=5, d=5, n=100: old 0.90, new 0.75, diff -0.15
        lo, hi = newcombe_paired_ci(70, 20, 5, 5)
        self.assertLess(lo, -0.15)
        self.assertGreater(hi, -0.15)
        self.assertLess(hi, 0.0)
        lo2, hi2 = newcombe_paired_ci(50, 0, 0, 50)
        self.assertLessEqual(lo2, 0.0)
        self.assertGreaterEqual(hi2, 0.0)
        self.assertAlmostEqual(lo2, -hi2)

    def test_identical_rules_no_difference(self):
        t, c = load_trades(str(ROOT / "samples/robust_momentum_180.csv"))
        r = compare_rule_sets(t, "topstep_combine_50k", "topstep_combine_50k", n_sims=1000, starting_cash=c)
        self.assertEqual(r["difference_points"], 0.0)
        self.assertEqual(r["flip_pass_to_fail_pct"], 0.0)
        self.assertEqual(r["flip_fail_to_pass_pct"], 0.0)
        self.assertFalse(r["actual_sequence"]["diverges"])
        sim = simulate_prop_firm_days(t, starting_cash=c, preset="topstep_combine_50k", n_sims=1000, seed=42)
        self.assertAlmostEqual(r["old"]["pass_prob_pct"], sim["pass_prob_pct"], places=2)

    def test_synthetic_history_flip_and_divergence(self):
        # SYNTHETIC example (not a real firm rule change): static max loss $2,000 vs $500.
        # Days: +1000, -800, -800 -> cumulative 1000, 200, -600.
        # Old ($2,000 static floor 48,000): survives, never reaches 3,000 target -> unresolved.
        # New ($500 floor 49,500): day 2 ends at 200 profit, balance 50,200 > 49,500; day 3 -> 49,400 fails.
        trades = _series([1000, -800, -800])
        old = dict(STATIC)
        new = {**STATIC, "max_overall_loss": 500.0, "label": "synthetic new"}
        r = compare_rule_sets(trades, old, new, n_sims=500, starting_cash=50000.0)
        act = r["actual_sequence"]
        self.assertEqual(act["old"]["outcome"], "unresolved")
        self.assertEqual(act["new"]["outcome"], "max_overall_loss")
        self.assertTrue(act["diverges"])
        self.assertEqual(act["divergence"]["date"], "2026-01-07")
        self.assertEqual(act["divergence"]["trade_index"], 3)
        self.assertEqual(act["divergence"]["rule"], "maximum overall loss")
        self.assertEqual(act["divergence"]["under"], "new")

    def test_replay_matches_engine_rules_on_pass(self):
        days = [[(1500.0, 0)], [(1600.0, 1)]]
        res = replay(days, STATIC)
        self.assertEqual(res["outcome"], "pass")
        self.assertEqual(res["day"], 2)

    def test_history_entries(self):
        for key in ("ftmo_2step_phase1", "topstep_combine_50k", "apex_eod_50k"):
            self.assertIn("history", PROP_FIRM_PRESETS[key])
        h = PROP_FIRM_PRESETS["apex_eod_50k"]["history"]
        self.assertEqual(len(h), 1)
        for k in ("valid_from", "valid_to", "changes", "source_url", "checked_date"):
            self.assertIn(k, h[0])
        self.assertEqual(h[0]["changes"]["max_overall_loss"], 2500.0)
        self.assertEqual(h[0]["changes"]["min_trading_days"], 7)
        self.assertTrue(h[0]["source_url"].startswith("https://apextraderfunding.com/"))


class WiringTests(unittest.TestCase):
    def _audits(self):
        out = {}
        for name in ("robust_momentum_180", "overfit_scalper_120"):
            t, c = load_trades(str(ROOT / f"samples/{name}.csv"))
            out[name] = run_full_audit(t, starting_cash=c, n_paths=500, prop_n_sims=500)
        g = load_replay_json(sorted(glob.glob(str(ROOT / "samples" / "sample_replay_*.json"))))
        out["replay"] = run_full_audit(g[0], starting_cash=g[1], n_paths=500, prop_n_sims=500)
        return out

    def test_audit_keys_and_json(self):
        for name, a in self._audits().items():
            self.assertEqual(a["robustness"]["status"], "OK", name)
            self.assertEqual(a["rule_comparison"]["status"], "OK", name)
            self.assertIn("robustness_inputs", a["check_numbers"], name)
            self.assertIn("rule_comparison_inputs", a["check_numbers"], name)
            secs = [v["section"] for v in a["verdicts"]]
            self.assertIn("robustness", secs, name)
            self.assertIn("rule_comparison", secs, name)
            self.assertEqual(secs[-1], "footer")
            json.dumps(a, default=str)

    def test_banned_words(self):
        for name, a in self._audits().items():
            for v in a["verdicts"]:
                if v["section"] not in ("robustness", "rule_comparison"):
                    continue
                low = v["text"].lower()
                for w in BANNED_WORDS:
                    self.assertIsNone(re.search(r"\b" + re.escape(w) + r"\b", low), (name, w, v["text"]))

    def test_custom_rule_sets(self):
        t, c = load_trades(str(ROOT / "samples/robust_momentum_180.csv"))
        a = run_full_audit(t, starting_cash=c, n_paths=200, prop_n_sims=500,
                           rule_sets=("topstep_combine_50k",
                                      {"preset": "topstep_combine_50k", "max_overall_loss": 1500.0}))
        rc = a["rule_comparison"]
        self.assertLessEqual(rc["new"]["pass_prob_pct"], rc["old"]["pass_prob_pct"])
        self.assertEqual(rc["flip_fail_to_pass_pct"], 0.0)


if __name__ == "__main__":
    unittest.main()
