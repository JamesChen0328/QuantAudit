"""Tests for 2027-01-02b engine and display fixes."""
import json
import unittest
from pathlib import Path

from quantaudit import Trade, load_trades, run_full_audit
from quantaudit.overfitting import compute_overfitting_metrics
from quantaudit.risk import run_slippage_sweep
from quantaudit.verdicts import plain_english_verdicts

ROOT = Path(__file__).resolve().parent.parent


def _synth(pnls, notional=10000.0):
    out = []
    for i, p in enumerate(pnls):
        day = f"2026-01-{(i % 28) + 1:02d}"
        out.append(Trade(timestamp=f"{day}T11:00:00Z", symbol="SYNTH", side="long", qty=1.0, entry_price=100.0, exit_price=100.0, pnl=float(p), return_pct=0.0, notional=notional))
    return out


class TestFixes20270102b(unittest.TestCase):
    def test_slippage_0bps_matches_headline_sharpe(self):
        for sample in ("robust_momentum_180.csv", "overfit_scalper_120.csv"):
            trades, cash = load_trades(str(ROOT / "samples" / sample))
            c = float(cash or 100000.0)
            ov = compute_overfitting_metrics(trades, starting_cash=c)
            sw = run_slippage_sweep(trades, starting_cash=c)
            row0 = next(r for r in sw["sweep"] if r["slippage_bps_per_side"] == 0.0)
            self.assertEqual(row0["sharpe_annualized"], ov["sharpe_annualized"])

    def test_slippage_depleted_excludes_post_depletion_and_handles_undefined(self):
        # First 2 trades lose 100k total (balance hits 0); remaining trades start <= 0.
        # With 1 valid trade before depletion -> undefined -> None.
        t_one = _synth([-100000.0, -5000.0, -5000.0])
        sw1 = run_slippage_sweep(t_one, starting_cash=100000.0, bps_grid=[0.0])
        self.assertIsNone(sw1["sweep"][0]["sharpe_annualized"])

        # With 5 valid trades before depletion (varying returns) -> finite Sharpe, ignoring post-depletion.
        t_five = _synth([-15000.0, -25000.0, -20000.0, -20000.0, -20000.0, -20000.0, -20000.0])
        sw5 = run_slippage_sweep(t_five, starting_cash=100000.0, bps_grid=[0.0])
        sr5 = sw5["sweep"][0]["sharpe_annualized"]
        self.assertIsNotNone(sr5)
        self.assertLess(sr5, 0.0)

    def test_verdicts_p_format_dsr_cap_per_phase_and_wording(self):
        all_wins = _synth([500.0 + (i % 3) * 100.0 for i in range(40)])
        audit_w = run_full_audit(all_wins, starting_cash=100000.0, n_paths=100, prop_n_sims=100, prop_seed=42)
        all_text = " ".join(v["text"] for v in audit_w["verdicts"])
        self.assertNotIn("p = < 0.001", all_text)
        self.assertNotIn("(DSR 100%)", all_text)
        self.assertNotIn("(DSR 100.0%)", all_text)
        self.assertIn("DSR 99.99%", all_text)

        mom, mom_c = load_trades(str(ROOT / "samples" / "robust_momentum_180.csv"))
        audit_m = run_full_audit(mom, starting_cash=float(mom_c or 100000.0), n_paths=100, prop_n_sims=100, prop_seed=42)
        ftmo_v = next(v["text"] for v in audit_m["verdicts"] if v.get("section") == "prop_firm" and v.get("level") == "ftmo_2step_phase1")
        if "simulated trading days" in ftmo_v:
            self.assertIn("simulated trading days per phase", ftmo_v)

        sca, sca_c = load_trades(str(ROOT / "samples" / "overfit_scalper_120.csv"))
        audit_s = run_full_audit(sca, starting_cash=float(sca_c or 100000.0), n_paths=100, prop_n_sims=100, prop_seed=42)
        sca_text = " ".join(v["text"] for v in audit_s["verdicts"])
        self.assertNotIn("finished not above zero", sca_text)
        self.assertNotIn("p = < 0.001", sca_text)

    def test_preset_user_facing_notes_have_no_internal_field_names(self):
        store = json.loads((ROOT / "quantaudit" / "data" / "prop_presets.json").read_text(encoding="utf-8"))
        for k, pr in store["presets"].items():
            texts = [pr.get("notes", "")] + list(pr.get("unverified") or [])
            for h in pr.get("history") or []:
                texts.append(h.get("notes", ""))
                texts.extend(h.get("unverified") or [])
            for nm in pr.get("not_modelled") or []:
                texts.append(nm.get("text", ""))
            blob = " ".join(str(x) for x in texts)
            for tok in ("valid_to", "valid_from", "open_trade_dip_pct"):
                self.assertNotIn(tok, blob, f"{k} user-facing text still mentions {tok}")


if __name__ == "__main__":
    unittest.main()
