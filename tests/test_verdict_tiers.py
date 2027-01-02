"""Default 95% verdict, intermediate evidence tier, and legacy configuration."""

import copy
import json
import re
import unittest
from unittest.mock import patch

import numpy as np

from quantaudit import (
    DEFAULT_VERDICT_CONFIG,
    LEGACY_VERDICT_CONFIG,
    PROPOSED_VERDICT_CONFIG,
    SOME_EVIDENCE,
    compute_evidence_breakdown,
    compute_overfitting_metrics,
    plain_english_verdicts,
    run_full_audit,
)
from quantaudit.evidence import build_some_evidence
from quantaudit.overfitting import probabilistic_sharpe_ratio
from quantaudit.verdicts import BANNED_WORDS
from test_evidence_and_features import _make_trades


class TestVerdictTiers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rng = np.random.default_rng(11)
        cls.trades = _make_trades(rng.normal(240.0, 900.0, size=120).tolist())
        cls.audit = run_full_audit(
            cls.trades, starting_cash=100000.0, n_paths=100, prop_n_sims=100
        )

    def _with_dsr(self, dsr, cfg=DEFAULT_VERDICT_CONFIG):
        def fake(sr, benchmark, n, skew, kurt):
            ov = self.audit["overfitting"]
            if abs(benchmark - ov["sr0_deflated_threshold"]) < 0.000051 and benchmark != 0:
                return dsr
            return probabilistic_sharpe_ratio(sr, benchmark, n, skew, kurt)

        with patch("quantaudit.overfitting.probabilistic_sharpe_ratio", side_effect=fake):
            return compute_overfitting_metrics(self.trades, starting_cash=100000.0, verdict_config=cfg)

    def test_exact_dsr_boundaries_in_engine_and_evidence(self):
        cases = [
            (0.499999, "HIGH OVERFIT RISK"),
            (0.50, "MODERATE / UNDER-SAMPLED"),
            (0.799999, "MODERATE / UNDER-SAMPLED"),
            (0.80, SOME_EVIDENCE),
            (0.949999, SOME_EVIDENCE),
            (0.95, "LOW OVERFIT RISK"),
            (1.0, "LOW OVERFIT RISK"),
        ]
        for dsr, expected in cases:
            with self.subTest(dsr=dsr):
                ov = self._with_dsr(dsr)
                self.assertEqual(ov["verdict"], expected)
                audit = copy.deepcopy(self.audit)
                audit["overfitting"] = ov
                ev = compute_evidence_breakdown(audit)
                self.assertEqual(ev["overall_state"], expected)

    def test_full_audit_outputs_are_consistent(self):
        a = run_full_audit(self.trades, n_trials=20, n_paths=100, prop_n_sims=100)
        self.assertEqual(SOME_EVIDENCE, "Some evidence, more trades needed")
        self.assertEqual(DEFAULT_VERDICT_CONFIG.name, "default_95_80")
        self.assertEqual(a["overfitting"]["verdict"], SOME_EVIDENCE)
        ev = a["evidence"]
        self.assertEqual(ev["overall_state"], SOME_EVIDENCE)
        tier = ev["some_evidence"]
        d = a["sample_sufficiency"]["vs_deflated"]
        self.assertEqual(tier["mintrl_trades"], d["mintrl_trades"])
        self.assertEqual(tier["additional_trades_needed"], d["trades_needed"])
        self.assertEqual(tier, self.audit["overfitting"]["some_evidence"])
        standalone = compute_overfitting_metrics(self.trades)
        self.assertEqual(standalone["some_evidence"], tier)
        luck = next(v for v in a["verdicts"] if v["section"] == "luck_test")
        sig = next(c for c in ev["checks"] if c["id"] == "return_significance")
        self.assertEqual(sig["status"], "weakens")
        for text in (a["one_line_summary"]["text"], sig["detail"], luck["text"], ev["what_would_change_state"][0]):
            self.assertIn("N=20", text)
            self.assertIn(tier["additional_trades_text"], text)
        self.assertEqual(a["one_line_summary"]["key"], "some_evidence_more_trades")
        conf = ev["verdict_confidence"]
        self.assertEqual(conf["level"], "low")
        self.assertEqual(conf["simulated_noise_fp_rate_pct"], 1.0)
        self.assertEqual(conf["simulated_detection_sr020_pct"], 8.0)
        self.assertEqual(conf["simulated_noise_some_evidence_rate_pct"], 4.4)
        self.assertEqual(conf["simulated_detection_some_evidence_sr020_pct"], 17.0)
        text = json.dumps({"evidence": ev, "summary": a["one_line_summary"]}, ensure_ascii=False)
        for word in (*BANNED_WORDS, "replay_json"):
            self.assertIsNone(re.search(r"" + re.escape(word) + r"", text, re.I), word)

    def test_failed_later_trade_requirements_fall_to_moderate(self):
        failures = [
            {"is_sharpe_per_trade": 0.4, "oos_sharpe_per_trade": 0.1, "oos_to_is_retention": 0.25},
            {"is_sharpe_per_trade": 0.4, "oos_sharpe_per_trade": -0.2, "oos_to_is_retention": -0.5},
            {"is_sharpe_per_trade": -0.4, "oos_sharpe_per_trade": -0.4, "oos_to_is_retention": 1.0},
            "cpcv",
        ]
        for dsr in (80.0, 90.0, 95.0, 99.0):
            for failure in failures:
                with self.subTest(dsr=dsr, failure=failure):
                    a = copy.deepcopy(self.audit)
                    ov = a["overfitting"]
                    ov.pop("verdict_rules", None)
                    ov.pop("later_trades_meet_requirements", None)
                    ov["dsr_pct"] = dsr
                    if failure == "cpcv":
                        ov["cpcv_stability"] = {"status": "OK", "prob_oos_negative_pct": 25.01}
                    else:
                        ov["walk_forward"].update(failure)
                    a["evidence"] = compute_evidence_breakdown(a)
                    ov["verdict"] = a["evidence"]["overall_state"]
                    self.assertEqual(a["evidence"]["overall_state"], "MODERATE / UNDER-SAMPLED")
                    self.assertIsNone(a["evidence"]["some_evidence"])
                    self.assertTrue(a["evidence"]["one_line_summary"]["text"].startswith("Inconclusive"))
                    if 80.0 <= dsr < 95.0:
                        luck = next(v for v in plain_english_verdicts(a) if v["section"] == "luck_test")
                        self.assertTrue(luck["text"].startswith("Inconclusive"))

    def test_engine_downgrades_failed_cross_validation(self):
        with patch("quantaudit.overfitting.compute_cpcv_stability",
                   return_value={"status": "OK", "prob_oos_negative_pct": 30.0}):
            for dsr, expected in (
                (0.9, "MODERATE / UNDER-SAMPLED"),
                (0.96, "MODERATE / UNDER-SAMPLED"),
            ):
                self.assertEqual(self._with_dsr(dsr)["verdict"], expected)

    def test_custom_trial_count_and_short_history(self):
        rng = np.random.default_rng(11)
        pnls = rng.normal(240.0, 900.0, size=120)
        tr = _make_trades(pnls.tolist())
        ov = compute_overfitting_metrics(tr, n_trials=10)
        if ov["verdict"] == SOME_EVIDENCE:
            self.assertEqual(ov["some_evidence"]["n_trials_assumed"], 10)
        # Find a log in the intermediate band with a non-default trial count.
        found = False
        for shift in np.linspace(-100, 200, 61):
            tr2 = _make_trades((pnls + shift).tolist())
            ov = compute_overfitting_metrics(tr2, n_trials=35)
            if ov["verdict"] == SOME_EVIDENCE:
                a = run_full_audit(tr2, n_trials=35, n_paths=100, prop_n_sims=100)
                self.assertEqual(a["evidence"]["some_evidence"]["n_trials_assumed"], 35)
                self.assertIn("N=35", a["one_line_summary"]["text"])
                self.assertEqual(a["overfitting"]["some_evidence"], a["evidence"]["some_evidence"])
                found = True
                break
        self.assertTrue(found)

        a = copy.deepcopy(self.audit)
        a["overfitting"].pop("verdict_rules", None)
        a["overfitting"]["n_trades"] = 29
        self.assertEqual(compute_evidence_breakdown(a)["overall_state"], "MODERATE / UNDER-SAMPLED")

    def test_additional_trade_estimates_and_fallbacks(self):
        def make(needed, **kw):
            return build_some_evidence(
                100, 85.0, 20,
                {"benchmark_sharpe": 0.1, "mintrl_trades": 100 + needed, "is_infinite": False, **kw},
            )
        self.assertEqual(make(1)["additional_trades_text"],
                         "About 1 more trade is needed to reach 95% DSR, if the observed results persist.")
        self.assertEqual(make(12)["additional_trades_approx"], 10)
        self.assertEqual(make(13)["additional_trades_approx"], 15)
        self.assertEqual(make(15)["additional_trades_approx"], 15)
        self.assertEqual(make(126)["additional_trades_approx"], 130)
        self.assertEqual(make(1000)["estimate_status"], "available")
        self.assertEqual(make(1001)["estimate_status"], "very_large")
        self.assertIsNone(make(1001)["additional_trades_approx"])
        self.assertEqual(make(0)["estimate_status"], "already_reached")
        inf = build_some_evidence(100, 85.0, 20, {"is_infinite": True, "mintrl_trades": None})
        self.assertEqual(inf["estimate_status"], "infinite")
        self.assertIn("do not allow a finite estimate", inf["text"])
        missing = build_some_evidence(100, 85.0, 20, None)
        self.assertEqual(missing["estimate_status"], "unavailable")
        self.assertIn("unavailable", missing["text"])

    def test_legacy_and_historical_study_options(self):
        legacy = run_full_audit(self.trades, n_paths=100, prop_n_sims=100,
                                verdict_config=LEGACY_VERDICT_CONFIG)
        self.assertEqual(legacy["evidence"]["config_name"], "current_80_50")
        self.assertEqual(legacy["overfitting"]["verdict"], "LOW OVERFIT RISK")
        self.assertEqual(legacy["evidence"]["overall_state"], "LOW OVERFIT RISK")
        self.assertEqual(legacy["one_line_summary"]["key"], "low_overfit_risk")
        self.assertIsNone(legacy["evidence"]["some_evidence"])
        self.assertEqual(legacy["evidence"]["verdict_confidence"]["simulated_noise_fp_rate_pct"], 5.4)
        self.assertNotIn("simulated_noise_some_evidence_rate_pct", legacy["evidence"]["verdict_confidence"])

        study = compute_overfitting_metrics(self.trades, verdict_config=PROPOSED_VERDICT_CONFIG)
        self.assertEqual(study["verdict"], "MODERATE / UNDER-SAMPLED")
        self.assertIsNone(study["some_evidence"])


from pathlib import Path as _Path
from quantaudit import load_trades as _load_trades


class TestCommittedMiddleTierSample(unittest.TestCase):
    def test_sample_is_inside_middle_tier(self):
        path = _Path(__file__).resolve().parents[1] / "samples" / "verdict_tier" / "synthetic_some_evidence_120.csv"
        trades, cash = _load_trades(path, starting_cash=100000.0)
        a = run_full_audit(trades, starting_cash=cash, n_paths=100, prop_n_sims=100)
        o, e = a["overfitting"], a["evidence"]
        self.assertEqual(o["n_trades"], 120)
        self.assertEqual(o["n_trials_assumed"], 20)
        self.assertGreaterEqual(o["dsr_pct"], 87.0)
        self.assertLessEqual(o["dsr_pct"], 90.0)
        self.assertEqual(o["dsr_pct"], 88.49)
        self.assertEqual(o["psr_pct"], 99.88)
        self.assertEqual(o["verdict"], SOME_EVIDENCE)
        self.assertEqual(e["overall_state"], SOME_EVIDENCE)
        self.assertEqual(e["some_evidence"], o["some_evidence"])
        self.assertEqual(e["some_evidence"]["mintrl_trades"], 225)
        self.assertEqual(e["some_evidence"]["additional_trades_needed"], 105)
        self.assertEqual(e["some_evidence"]["additional_trades_approx"], 110)
        self.assertEqual(a["one_line_summary"]["key"], "some_evidence_more_trades")
        self.assertEqual(e["verdict_confidence"]["level"], "low")
        self.assertEqual(
            compute_overfitting_metrics(trades, starting_cash=cash, verdict_config=LEGACY_VERDICT_CONFIG)["verdict"],
            "LOW OVERFIT RISK",
        )


if __name__ == "__main__":
    unittest.main()
