"""Tests for evidence breakdown, trade minimums, multi-version analysis,
time concentration, sample sufficiency, cost scenarios, and proposed-rules switch."""

from __future__ import annotations

import csv
import json
import re
import unittest
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from quantaudit import (
    COST_SCENARIOS,
    DEFAULT_VERDICT_CONFIG,
    PROPOSED_VERDICT_CONFIG,
    Trade,
    classify_report_status,
    compute_all_cost_scenarios,
    compute_cost_scenarios,
    compute_evidence_breakdown,
    compute_multi_version_analysis,
    compute_sample_sufficiency,
    compute_time_concentration,
    load_trades,
    run_full_audit,
)
from quantaudit.verdicts import BANNED_WORDS

ROOT = Path(__file__).resolve().parents[1]


def _make_trades(pnls, start_date=date(2025, 1, 2), step_days=2, commission=0.0, notional=10000.0):
    out = []
    for i, p in enumerate(pnls):
        d = start_date + timedelta(days=i * step_days)
        out.append(Trade(
            timestamp=d.isoformat(),
            symbol="TEST",
            side="long",
            qty=100.0,
            entry_price=100.0,
            exit_price=100.0 + p / 100.0,
            pnl=float(p),
            return_pct=float(p) / notional * 100.0,
            notional=float(notional),
            commission=float(commission),
            exit_reason="rule",
            regime="trend",
        ))
    return out


class TestTradeMinimumsAndThresholds(unittest.TestCase):
    def test_report_status_tiers(self):
        self.assertEqual(classify_report_status(3)["report_status"], "NO_REPORT")
        self.assertEqual(classify_report_status(3)["trades_needed_for_report"], 2)
        self.assertEqual(classify_report_status(7)["report_status"], "DESCRIPTIVE_ONLY")
        self.assertEqual(classify_report_status(7)["trades_needed_for_stats"], 3)
        self.assertEqual(classify_report_status(18)["report_status"], "PROVISIONAL")
        self.assertTrue(classify_report_status(18)["provisional"])
        self.assertEqual(classify_report_status(45)["report_status"], "FULL")
        self.assertFalse(classify_report_status(45)["provisional"])

    def test_under_10_and_zero_variance_psr_dsr_na(self):
        for n, expected_verdict in ((3, "NO REPORT"), (7, "DESCRIPTIVE ONLY")):
            tr = _make_trades([100.0 + i * 10 for i in range(n)])
            a = run_full_audit(tr, starting_cash=100000.0, n_paths=200, prop_n_sims=100)
            self.assertIsNone(a["overfitting"]["psr_pct"])
            self.assertIsNone(a["overfitting"]["dsr_pct"])
            self.assertEqual(a["overfitting"]["verdict"], expected_verdict)
            self.assertTrue(all(pt["dsr_pct"] is None for pt in a["overfitting"]["dsr_trials"]["curve"]))

        # Zero variance on 20 trades (all P&L = 0 -> zero variance returns)
        tr_zv = _make_trades([0.0] * 20)
        a_zv = run_full_audit(tr_zv, starting_cash=100000.0, n_paths=200, prop_n_sims=100)
        self.assertIsNone(a_zv["overfitting"]["psr_pct"])
        self.assertIsNone(a_zv["overfitting"]["dsr_pct"])
        self.assertEqual(a_zv["overfitting"]["verdict"], "INSUFFICIENT DATA")
        self.assertEqual(a_zv["one_line_summary"]["key"], "breakeven")

    def test_default_95_and_historical_study_config(self):
        self.assertTrue(DEFAULT_VERDICT_CONFIG.use_proposed_thresholds)
        self.assertTrue(PROPOSED_VERDICT_CONFIG.use_proposed_thresholds)
        # Construct a strategy with DSR between 80% and 95%
        rng = np.random.default_rng(11)
        pnls = (rng.normal(240.0, 900.0, size=120)).tolist()
        tr = _make_trades(pnls)
        a_def = run_full_audit(tr, starting_cash=100000.0, n_paths=200, prop_n_sims=100)
        a_prop = run_full_audit(
            tr, starting_cash=100000.0, n_paths=200, prop_n_sims=100,
            verdict_config=PROPOSED_VERDICT_CONFIG,
        )
        self.assertEqual(a_def["evidence"]["config_name"], "default_95_80")
        self.assertEqual(a_prop["evidence"]["config_name"], "proposed_90_95")
        self.assertTrue(a_def["evidence"]["use_proposed_thresholds"])
        self.assertTrue(a_prop["evidence"]["use_proposed_thresholds"])


class TestEvidenceBreakdownAndApprovedFixes(unittest.TestCase):
    def test_evidence_structure_and_no_banned_words(self):
        pats = [re.compile(r"\b" + re.escape(w) + r"\b", re.IGNORECASE) for w in BANNED_WORDS]
        for fname in ("robust_momentum_180.csv", "overfit_scalper_120.csv"):
            tr, cash = load_trades(ROOT / "samples" / fname)
            a = run_full_audit(tr, starting_cash=cash, n_paths=200, prop_n_sims=200)
            ev = a["evidence"]
            self.assertEqual(ev["total_count"], 7)
            self.assertEqual(ev["coverage_label"], f"based on {ev['assessed_count']} of {ev['total_count']} checks")
            # PSR/DSR/clustered t-stat are grouped into one check
            ids = [c["id"] for c in ev["checks"]]
            self.assertEqual(len(ids), len(set(ids)))
            self.assertIn("return_significance", ids)
            self.assertTrue(ev["what_would_change_state"])
            self.assertIn("level", ev["verdict_confidence"])
            self.assertEqual(a["one_line_summary"], ev["one_line_summary"])
            # Assumed n_trials exposed beside DSR
            self.assertIn("N=20", a["overfitting"]["dsr_trials_note"])
            # Unresolved share exposed in prop verdicts
            prop_vs = [v for v in a["verdicts"] if v["section"] == "prop_firm"]
            self.assertTrue(prop_vs)
            for pv in prop_vs:
                self.assertIn("unresolved_pct", pv["value"])
            # No banned words or forbidden token anywhere in evidence or verdicts
            blob = json.dumps(ev) + json.dumps(a["verdicts"])
            self.assertNotIn("gr" + "ok", blob.lower())
            for w, p in zip(BANNED_WORDS, pats):
                self.assertIsNone(p.search(blob), f"Banned word '{w}' found in {fname}")

    def test_stability_plain_summary_and_negative_older_omits_pct(self):
        tr, cash = load_trades(ROOT / "samples" / "overfit_scalper_120.csv")
        a = run_full_audit(tr, starting_cash=cash, n_paths=200, prop_n_sims=100)
        h = a["stability"]["halves"]
        self.assertEqual(h["sharpe_change_pct"], -69.5)
        self.assertFalse(h["change_detectable"])
        self.assertEqual(h["plain_summary"], "Newer half about 70% weaker, but the difference could be chance.")

        # Losing log: older Sharpe <= 0 must omit percentage
        tr_loss = _make_trades([-100.0 - (i % 5) * 20.0 for i in range(40)])
        a_loss = run_full_audit(tr_loss, starting_cash=100000.0, n_paths=200, prop_n_sims=100)
        h_loss = a_loss["stability"]["halves"]
        self.assertIsNone(h_loss["sharpe_change_pct"])
        self.assertNotIn("%", h_loss["plain_summary"])
        # Profit concentration for losing log
        sk = a_loss["robustness"]["smallest_k_best_removed_net_le_zero"]
        self.assertEqual(sk["status"], "NO_NET_PROFIT")
        self.assertEqual(sk["headline"], "No net profit to remove")
        self.assertEqual(a_loss["one_line_summary"]["key"], "net_loss")


class TestMultiVersionAnalysis(unittest.TestCase):
    def test_rejects_single_strategy_no_pseudo_pbo(self):
        single = np.random.default_rng(1).normal(0.001, 0.01, size=(60, 1))
        res = compute_multi_version_analysis(single)
        self.assertEqual(res["status"], "NA")
        self.assertIn("never computed for a single strategy", res["reason"])

    def test_sample_csv_matrix_and_robust_sensitivity(self):
        with open(ROOT / "samples" / "multi_version" / "sample_strategy_versions.csv", newline="") as f:
            rows = list(csv.reader(f))
        mat = np.array(rows[1:], dtype=float)
        res = compute_multi_version_analysis(mat)
        self.assertEqual(res["status"], "OK")
        self.assertEqual(res["n_periods"], 60)
        self.assertEqual(res["n_versions"], 5)
        self.assertIn("pbo_pct", res)
        self.assertIn("degradation_slope", res)
        self.assertIn("prob_oos_loss_pct", res)
        sens = res["sensitivity"]
        self.assertNotIn("cv", sens)
        self.assertIn("share_positive_sharpe_pct", sens)
        self.assertIn("iqr", sens["sharpe_distribution"])
        self.assertIn("half_split_spearman", sens["rank_stability"])
        json.dumps(res, allow_nan=False)

        # Also works wired through run_full_audit
        tr, cash = load_trades(ROOT / "samples" / "robust_momentum_180.csv")
        a = run_full_audit(tr, starting_cash=cash, n_paths=200, prop_n_sims=100, strategy_versions=mat)
        self.assertEqual(a["multi_version"]["status"], "OK")


class TestTimeConcentration(unittest.TestCase):
    def test_concentrated_vs_uniform_and_edge_cases(self):
        # Concentrated: 10 months, 10 trades/month, one month has huge profits
        pnls = []
        for m in range(10):
            for _ in range(10):
                pnls.append(500.0 if m == 4 else 10.0)
        tr_conc = _make_trades(pnls, step_days=3)
        res_conc = compute_time_concentration(tr_conc, n_perms=400, seed=42)
        self.assertEqual(res_conc["status"], "OK")
        self.assertTrue(res_conc["flagged"])
        self.assertLess(res_conc["best_quarter"]["p_value"], 0.05)

        # Uniform positive: should not be flagged as unusual
        tr_unif = _make_trades([100.0 + (i % 3) * 5.0 for i in range(100)], step_days=3)
        res_unif = compute_time_concentration(tr_unif, n_perms=400, seed=42)
        self.assertEqual(res_unif["status"], "OK")
        self.assertFalse(res_unif["flagged"])

        # Net <= 0
        tr_neg = _make_trades([-50.0] * 30, step_days=5)
        res_neg = compute_time_concentration(tr_neg)
        self.assertEqual(res_neg["status"], "NA")
        self.assertFalse(res_neg["flagged"])

        # Short span (1 month, 1 quarter)
        tr_short = _make_trades([100.0] * 10, step_days=1)
        res_short = compute_time_concentration(tr_short)
        self.assertEqual(res_short["status"], "NA")
        self.assertEqual(res_short["best_3_months"]["status"], "NA")
        self.assertEqual(res_short["best_quarter"]["status"], "NA")


class TestSampleSufficiency(unittest.TestCase):
    def test_zero_and_deflated_benchmarks_and_infinite(self):
        tr, cash = load_trades(ROOT / "samples" / "robust_momentum_180.csv")
        res = compute_sample_sufficiency(tr, starting_cash=cash, n_trials=20)
        self.assertEqual(res["status"], "OK")
        self.assertFalse(res["vs_zero"]["is_infinite"])
        self.assertFalse(res["vs_deflated"]["is_infinite"])
        self.assertGreaterEqual(res["vs_deflated"]["mintrl_trades"], res["vs_zero"]["mintrl_trades"])
        self.assertIsNotNone(res["vs_zero"]["calendar_days_needed"])

        # Losing log -> both infinite
        tr_loss = _make_trades([-100.0 - (i % 4) * 10.0 for i in range(40)])
        res_loss = compute_sample_sufficiency(tr_loss)
        self.assertTrue(res_loss["vs_zero"]["is_infinite"])
        self.assertTrue(res_loss["vs_deflated"]["is_infinite"])
        self.assertIsNone(res_loss["vs_zero"]["mintrl_trades"])


class TestCostScenarios(unittest.TestCase):
    def test_asset_classes_and_no_double_counting(self):
        self.assertEqual(set(COST_SCENARIOS.keys()), {"futures", "fx_majors", "large_cap_stocks", "crypto"})
        # Log with 0 commissions vs log with 2 bps/side already recorded ($4 per $10k trade round trip)
        pnls = [150.0 if i % 3 != 0 else -80.0 for i in range(60)]
        tr_zero_comm = _make_trades(pnls, commission=0.0, notional=10000.0)
        tr_with_comm = _make_trades(pnls, commission=4.0, notional=10000.0)  # 4 / (2*10000) * 10000 = 2.0 bps/side

        sc0 = compute_cost_scenarios(tr_zero_comm, asset_class="futures")
        sc2 = compute_cost_scenarios(tr_with_comm, asset_class="futures")
        self.assertTrue(sc0["assumptions_editable"])
        self.assertTrue(sc0["source_url"].startswith("https://"))
        # Futures low=0.5, typical=1.5 are already covered by 2.0 bps/side log commission
        self.assertTrue(sc2["scenarios"]["low"]["already_covered_by_log_commissions"])
        self.assertEqual(sc2["scenarios"]["low"]["added_cost_usd"], 0.0)
        self.assertTrue(sc2["scenarios"]["typical"]["already_covered_by_log_commissions"])
        self.assertEqual(sc2["scenarios"]["typical"]["added_cost_usd"], 0.0)
        # Futures high=4.0 applies only incremental 2.0 bps/side, NOT 4.0
        self.assertAlmostEqual(sc2["scenarios"]["high"]["incremental_bps_per_side"], 2.0, places=3)
        self.assertAlmostEqual(sc0["scenarios"]["high"]["incremental_bps_per_side"], 4.0, places=3)

        all_sc = compute_all_cost_scenarios(tr_zero_comm)
        self.assertEqual(set(all_sc["by_asset_class"].keys()), set(COST_SCENARIOS.keys()))


if __name__ == "__main__":
    unittest.main()
