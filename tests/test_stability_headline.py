"""Stability headline reports a change only for a detectable difference between halves."""

import json
import unittest
from pathlib import Path
from unittest.mock import patch

from quantaudit import compute_stability, load_trades, run_full_audit
from test_evidence_and_features import _make_trades

ROOT = Path(__file__).resolve().parents[1]
NONE = "No clear change between the older and newer halves."


def trades(old, new, n=20):
    return _make_trades(
        [old + (i % 5 - 2) * 10 for i in range(n)]
        + [new + (i % 5 - 2) * 10 for i in range(n)]
    )


class TestStabilityHeadline(unittest.TestCase):
    def test_undetectable_change_keeps_numeric_data(self):
        tr, cash = load_trades(ROOT / "samples/verdict_tier/synthetic_some_evidence_120.csv")
        a = run_full_audit(tr, starting_cash=cash, n_paths=100, prop_n_sims=100)
        h = a["stability"]["halves"]
        self.assertEqual(h["sharpe_change_pct"], 83.3)
        self.assertEqual(h["change_test"], "Welch two-sided t-test")
        self.assertAlmostEqual(h["change_p_value"], 0.3608020122892235)
        self.assertEqual(h["change_p_value"], h["welch_p_value"])
        self.assertIs(h["change_detectable"], False)
        expected = "Newer half about 83% stronger, but the difference could be chance."
        self.assertEqual(h["plain_summary"], expected)
        check = next(c for c in a["evidence"]["checks"] if c["id"] == "stability_drift")
        self.assertTrue(check["detail"].startswith(expected))
        self.assertIs(check["sub_metrics"]["change_detectable"], False)
        self.assertEqual(a["overfitting"]["verdict"], "Some evidence, more trades needed")
        json.dumps(h, allow_nan=False)

    def test_detectable_directions(self):
        down = compute_stability(trades(300, 100))["halves"]
        self.assertTrue(down["change_detectable"])
        self.assertIn("lower", down["plain_summary"])
        self.assertIn("%", down["plain_summary"])

        up = compute_stability(trades(100, 300))["halves"]
        self.assertTrue(up["change_detectable"])
        self.assertIn("higher", up["plain_summary"])
        self.assertIn("%", up["plain_summary"])

        negative = compute_stability(trades(-300, -100))["halves"]
        self.assertTrue(negative["change_detectable"])
        self.assertIsNone(negative["sharpe_change_pct"])
        self.assertNotIn("%", negative["plain_summary"])
        self.assertNotEqual(negative["plain_summary"], NONE)

    def test_threshold_and_undefined_test(self):
        tr = trades(300, 100)
        for p, expected in ((0.0499, True), (0.05, False), (0.8, False)):
            with self.subTest(p=p):
                w = {"status": "OK", "t": -2.0, "df": 30.0, "p_value": p, "mean_diff": -0.002}
                with patch("quantaudit.stability.welch_t_test", return_value=w):
                    h = compute_stability(tr)["halves"]
                self.assertIs(h["change_detectable"], expected)
                if not expected:
                    self.assertRegex(h["plain_summary"], r"^Newer half about [0-9]+% weaker, but the difference could be chance[.]$")
                else:
                    self.assertIn("lower", h["plain_summary"])
                    self.assertNotIn("could be chance", h["plain_summary"])

        constant = compute_stability(_make_trades([0.0] * 20))["halves"]
        self.assertIsNone(constant["change_p_value"])
        self.assertIs(constant["change_detectable"], False)
        self.assertEqual(constant["plain_summary"], NONE)

        short = compute_stability(_make_trades([10.0, 20.0, 30.0]))["halves"]
        self.assertEqual(short["status"], "NA")
        self.assertIsNone(short["change_p_value"])
        self.assertIs(short["change_detectable"], False)

        undated = _make_trades([10.0] * 20)
        for t in undated:
            t.timestamp = "not a date"
        h = compute_stability(undated)["halves"]
        self.assertEqual(h["status"], "NA")
        self.assertIs(h["change_detectable"], False)

    def test_nondetectable_wording_boundaries(self):
        tr = trades(300, 100)
        nonsig = {"status": "OK", "t": -1.0, "df": 30.0, "p_value": 0.05, "mean_diff": -0.002}
        undefined = {"status": "NA", "reason": "undefined"}
        cases = [
            (0.4, 0.28, "Newer half about 30% weaker, but the difference could be chance."),
            (0.4, 0.52, "Newer half about 30% stronger, but the difference could be chance."),
            (0.4, 0.284, NONE),
            (0.4, 0.516, NONE),
            (0.4, 0.2, "Newer half about 50% weaker, but the difference could be chance."),
            (0.0, 0.1, "Per-trade Sharpe was 0.000 in the older half and 0.100 in the newer half, but the difference could be chance."),
            (-0.2, -0.3, "Per-trade Sharpe was -0.200 in the older half and -0.300 in the newer half, but the difference could be chance."),
            (-0.2, -0.11, NONE),
            (None, 0.5, NONE),
            (-0.2, None, NONE),
        ]
        for w in (nonsig, undefined):
            for old, new, expected in cases:
                with self.subTest(w=w["status"], old=old, new=new):
                    with patch("quantaudit.stability.welch_t_test", return_value=w), \
                         patch("quantaudit.stability._sharpe", side_effect=[old, new]):
                        h = compute_stability(tr)["halves"]
                    self.assertFalse(h["change_detectable"])
                    self.assertEqual(h["plain_summary"], expected)

    def test_opposite_sharpe_direction_describes_mean_return(self):
        w = {"status": "OK", "t": 3.0, "df": 30.0, "p_value": 0.01, "mean_diff": 0.002}
        with patch("quantaudit.stability.welch_t_test", return_value=w):
            h = compute_stability(trades(300, 100))["halves"]
        self.assertEqual(
            h["plain_summary"],
            "Average return per trade was higher in the newer half, and the difference is statistically detectable.",
        )

    def test_walk_forward_summary_names_its_separate_check(self):
        tr, cash = load_trades(ROOT / "samples/overfit_scalper_120.csv")
        a = run_full_audit(tr, starting_cash=cash, n_paths=100, prop_n_sims=100)
        self.assertEqual(a["overfitting"]["verdict"], "MODERATE / UNDER-SAMPLED")
        self.assertEqual(a["evidence"]["overall_state"], "MODERATE / UNDER-SAMPLED")
        self.assertEqual(a["one_line_summary"]["key"], "moderate_later_weaker")
        self.assertEqual(
            a["one_line_summary"]["text"],
            "Inconclusive: the last 40% of trades fell short of the earlier results.",
        )
        checks = {c["id"]: c for c in a["evidence"]["checks"]}
        self.assertIn("not statistical significance", checks["walk_forward"]["detail"])
        self.assertIn("Newer half about 70% weaker, but the difference could be chance.", checks["stability_drift"]["detail"])
        self.assertIn("possible decline", checks["stability_drift"]["detail"])


if __name__ == "__main__":
    unittest.main()
