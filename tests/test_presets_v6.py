"""Tests for v6 shared presets store, 12 Batch 1 firms, new mechanics, and tracker importer."""
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from quantaudit import (
    DEFAULT_PROP_PRESETS,
    PROP_FIRM_PRESETS,
    Trade,
    active_prop_presets,
    load_trades,
    run_full_audit,
    simulate_prop_firm_days,
)
from quantaudit.import_presets import import_intake_file, validate_store

ROOT = Path(__file__).resolve().parent.parent
STORE_PATH = ROOT / "quantaudit" / "data" / "prop_presets.json"

BATCH1_KEYS = [
    "earn2trade_tcp_25k",
    "bulenox_qual_50k",
    "fundingpips_2step_standard_100k",
    "the5ers_high_stakes_100k",
    "alpha_capital_pro8_100k",
    "e8_markets_one_100k",
    "blue_guardian_2step_100k",
    "funderpro_classic_2step_100k",
    "funded_trading_plus_2step_classic_100k",
    "maven_standard_2step_100k",
    "goat_funded_2step_100k",
    "instant_funding_1phase_pro_100k",
]


def _make_daily_trades(pnls):
    """Build synthetic 1-trade-per-day list for mechanic unit tests."""
    out = []
    for i, pnl in enumerate(pnls):
        day = f"2026-01-{(i % 28) + 1:02d}"
        if i >= 28:
            day = f"2026-02-{(i - 28) + 1:02d}"
        out.append(Trade(
            timestamp=f"{day}T11:00:00Z",
            symbol="SYNTH",
            side="long",
            qty=1.0,
            entry_price=100.0,
            exit_price=100.0,
            pnl=float(pnl),
            return_pct=0.0,
            notional=100.0,
        ))
    return out


class TestPresetsV6(unittest.TestCase):
    def test_store_validates_all_20_presets(self):
        store = json.loads(STORE_PATH.read_text(encoding="utf-8"))
        errs = validate_store(store)
        self.assertEqual(errs, [], f"Store validation errors: {errs}")
        self.assertEqual(len(store["presets"]), 51)
        self.assertEqual(len(DEFAULT_PROP_PRESETS), 8)
        for k in BATCH1_KEYS:
            self.assertIn(k, PROP_FIRM_PRESETS)
            self.assertIn(k, active_prop_presets())

    def test_cli_validate_gate(self):
        proc = subprocess.run(
            [sys.executable, "-m", "quantaudit.import_presets", "--validate"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "bad.json"
            bad.write_text(json.dumps({"schema_version": "1.0.0", "updated_date": "bad", "default_presets": [], "presets": {}}))
            proc_bad = subprocess.run(
                [sys.executable, "-m", "quantaudit.import_presets", "--validate", "--store", str(bad)],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(proc_bad.returncode, 0)

    def test_smoke_each_batch1_preset(self):
        mom, cash = load_trades(str(ROOT / "samples" / "robust_momentum_180.csv"))
        for k in BATCH1_KEYS:
            res = simulate_prop_firm_days(
                mom, preset=k, starting_cash=float(cash or 100000.0),
                n_sims=200, seed=42, include_payout=True,
            )
            self.assertNotIn("error", res, f"{k} failed: {res}")
            self.assertGreaterEqual(res["pass_prob_pct"], 0.0)
            self.assertLessEqual(res["pass_prob_pct"], 100.0)
            pay = res["payout"]
            self.assertIsNotNone(pay)
            if k == "bulenox_qual_50k":
                self.assertFalse(pay["available"])
                self.assertIsNone(pay["first_payout_prob_pct"])
                self.assertTrue(pay["reason"])
            else:
                self.assertTrue(pay.get("available", True))
                self.assertIsNotNone(pay["first_payout_prob_pct"])

    def test_default_audit_uses_8_and_accepts_custom_list(self):
        mom, cash = load_trades(str(ROOT / "samples" / "robust_momentum_180.csv"))
        default_res = run_full_audit(mom, starting_cash=float(cash or 100000.0), n_paths=200, prop_n_sims=200, prop_seed=42)
        self.assertEqual(set(default_res["prop_firm_daily"].keys()), set(DEFAULT_PROP_PRESETS))
        custom_res = run_full_audit(
            mom, starting_cash=float(cash or 100000.0), n_paths=200, prop_n_sims=200, prop_seed=42,
            prop_presets=["the5ers_high_stakes_100k", "bulenox_qual_50k"],
        )
        self.assertEqual(set(custom_res["prop_firm_daily"].keys()), {"the5ers_high_stakes_100k", "bulenox_qual_50k"})

    def test_day_start_daily_loss_basis_mechanic(self):
        # Synthetic: account 100k, day 1 loses $4,500 (balance -> 95.5k), day 2 loses $4,900.
        # Under initial 5% ($5,000), -4,900 survives. Under day_start 5% ($4,775), -4,900 breaches.
        trades = _make_daily_trades([-4500.0, -4900.0, 2000.0, 2000.0])
        base = dict(
            account_size=100000.0, profit_target=10000.0, max_daily_loss=5000.0,
            daily_loss_fails=True, max_overall_loss=20000.0, drawdown_mode="static",
            trailing_basis="eod", trailing_lock_level=None, min_trading_days=1,
            consistency=None, max_days=10,
        )
        r_init = simulate_prop_firm_days(trades, preset=None, starting_cash=100000.0, n_sims=500, seed=7, include_payout=False, daily_loss_basis="initial", **base)
        r_day = simulate_prop_firm_days(trades, preset=None, starting_cash=100000.0, n_sims=500, seed=7, include_payout=False, daily_loss_basis="day_start", **base)
        self.assertGreater(r_day["fail_prob_by_rule_pct"]["max_daily_loss"], r_init["fail_prob_by_rule_pct"]["max_daily_loss"])

    def test_eval_min_profitable_days_mechanic(self):
        # Synthetic: every day earns $400 (below $500 qualifying threshold).
        # Without min_profitable_days -> passes easily; with 3 qualifying days >= $500 -> 0% pass.
        trades = _make_daily_trades([400.0] * 10)
        base = dict(
            account_size=100000.0, profit_target=2000.0, max_daily_loss=5000.0,
            daily_loss_fails=True, max_overall_loss=10000.0, drawdown_mode="static",
            trailing_basis="eod", trailing_lock_level=None, min_trading_days=3,
            consistency=None, max_days=10,
        )
        r_no = simulate_prop_firm_days(trades, preset=None, starting_cash=100000.0, n_sims=200, seed=7, include_payout=False, **base)
        r_req = simulate_prop_firm_days(trades, preset=None, starting_cash=100000.0, n_sims=200, seed=7, include_payout=False, min_profitable_days=3, profitable_day_min=500.0, **base)
        self.assertEqual(r_no["pass_prob_pct"], 100.0)
        self.assertEqual(r_req["pass_prob_pct"], 0.0)

    def test_importer_history_archival_and_reviewed_guard(self):
        with tempfile.TemporaryDirectory() as td:
            tmp_store = Path(td) / "store.json"
            tmp_store.write_text(STORE_PATH.read_text(encoding="utf-8"), encoding="utf-8")
            store = json.loads(tmp_store.read_text(encoding="utf-8"))

            # 1. Attempting to retire without --reviewed must fail
            mod = copy.deepcopy(store["presets"]["earn2trade_tcp_25k"])
            mod["status"] = "retired"
            mod["status_reason"] = "Program discontinued"
            intake_retire = Path(td) / "retire.json"
            intake_retire.write_text(json.dumps({"presets": {"earn2trade_tcp_25k": mod}}))
            added, errs = import_intake_file(intake_retire, store_path=tmp_store, update_existing=True, reviewed=False)
            self.assertEqual(added, [])
            self.assertTrue(any("--reviewed" in e for e in errs))

            # 2. With reviewed=True and a rule change, old rules archive into history + change_log
            mod["profit_target"] = 2000.0
            mod["checked_date"] = "2027-02-01"
            intake_retire.write_text(json.dumps({"presets": {"earn2trade_tcp_25k": mod}}))
            added, errs = import_intake_file(intake_retire, store_path=tmp_store, update_existing=True, reviewed=True)
            self.assertEqual(errs, [])
            self.assertEqual(added, ["earn2trade_tcp_25k"])

            updated = json.loads(tmp_store.read_text(encoding="utf-8"))["presets"]["earn2trade_tcp_25k"]
            self.assertEqual(updated["status"], "retired")
            self.assertEqual(len(updated["history"]), 1)
            self.assertEqual(updated["history"][0]["valid_to"], "2027-02-01")
            self.assertEqual(updated["history"][0]["rules"]["profit_target"], 1750.0)
            self.assertTrue(any(c["field"] == "profit_target" and c["old"] == 1750.0 and c["new"] == 2000.0 for c in updated["change_log"]))


if __name__ == "__main__":
    unittest.main()


BATCH2_KEYS = [
    "fxify_2phase_standard_100k",
    "tradeday_quick_pay_intraday_50k",
    "fintokei_protrader_100k",
    "top_one_futures_elite_daily_50k",
    "hola_prime_2step_prime_100k",
    "lark_funding_1step_100k",
    "thinkcapital_dual_step_intraday_100k",
    "blusky_launch_50k",
]


class TestCleanupAndBatch2(unittest.TestCase):
    def test_public_store_has_no_screening_and_statuses_are_active(self):
        store = json.loads(STORE_PATH.read_text(encoding="utf-8"))
        self.assertEqual(len(store["presets"]), 51)
        firms = {p["firm"] for p in store["presets"].values()}
        self.assertEqual(len(firms), 51)
        self.assertNotIn("screening", store)
        for key, preset in store["presets"].items():
            self.assertNotIn("screening", preset, key)
            self.assertEqual(preset.get("status"), "active", key)
            self.assertEqual(preset.get("last_reviewed"), "2027-01-02", key)
            reason = preset.get("status_reason")
            if isinstance(reason, str):
                self.assertNotRegex(reason.lower(), r"trustpilot|screening|reputation")
        if not (ROOT / "validation" / "firm_screening.json").exists():
            return
        screening = json.loads((ROOT / "validation" / "firm_screening.json").read_text(encoding="utf-8"))
        for key in (
            "alpha_capital_pro8_100k",
            "e8_markets_one_100k",
            "blue_guardian_2step_100k",
            "funderpro_classic_2step_100k",
            "funded_trading_plus_2step_classic_100k",
            "maven_standard_2step_100k",
            "goat_funded_2step_100k",
            "instant_funding_1phase_pro_100k",
        ):
            rec = screening["firms"][key]
            self.assertEqual(rec["outcome"], "add", key)
            self.assertEqual(rec["review_flags"], [], key)

    def test_importer_moves_screening_out_of_public_store(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            store = td / "store.json"
            store.write_text(STORE_PATH.read_text(encoding="utf-8"), encoding="utf-8")
            screening = td / "screening.json"
            intake = td / "intake.json"
            sample = copy.deepcopy(json.loads(STORE_PATH.read_text(encoding="utf-8"))["presets"]["fxify_2phase_standard_100k"])
            sample["key"] = "example_screening_firm_100k"
            sample["firm"] = "Example Screening Firm"
            sample["screening"] = {
                "score": 80,
                "gates": {
                    "active_and_documented": "pass",
                    "pays_out": "pass",
                    "relevant_and_usable": "pass",
                },
                "review_flags": [],
                "outcome": "add",
                "checked_date": "2027-01-02",
                "evidence_links": ["https://example.com/rules"],
            }
            intake.write_text(json.dumps({"presets": {sample["key"]: sample}}), encoding="utf-8")
            added, errors = import_intake_file(
                intake, store_path=store, screening_path=screening, dry_run=False
            )
            self.assertEqual(errors, [])
            self.assertIn("example_screening_firm_100k", added)
            saved = json.loads(store.read_text(encoding="utf-8"))
            self.assertNotIn("screening", saved["presets"]["example_screening_firm_100k"])
            internal = json.loads(screening.read_text(encoding="utf-8"))
            self.assertEqual(internal["firms"]["example_screening_firm_100k"]["score"], 80)

    def test_funded_payout_aliases_apply_minimums(self):
        mom, cash = load_trades(str(ROOT / "samples" / "robust_momentum_180.csv"))
        base = simulate_prop_firm_days(
            mom, preset="fundingpips_2step_standard_100k", starting_cash=float(cash or 100000.0),
            n_sims=400, seed=42, include_payout=True,
        )
        funded = copy.deepcopy(PROP_FIRM_PRESETS["fundingpips_2step_standard_100k"]["funded"])
        funded["min_profit"] = 20000
        hard = simulate_prop_firm_days(
            mom, preset="fundingpips_2step_standard_100k", starting_cash=float(cash or 100000.0),
            n_sims=400, seed=42, include_payout=True,
            funded_rules=funded,
        )
        self.assertLess(hard["payout"]["first_payout_prob_pct"], base["payout"]["first_payout_prob_pct"])
        alias_rules = copy.deepcopy(PROP_FIRM_PRESETS["fundingpips_2step_standard_100k"]["funded"])
        alias_rules["min_profit"] = 0
        alias_rules["min_calendar_days_after_first_trade"] = 0
        alias_rules.pop("min_profitable_days", None)
        alias_rules.pop("profitable_day_min", None)
        alias_rules["min_winning_days"] = 40
        alias_rules["winning_day_min"] = 500
        alias = simulate_prop_firm_days(
            mom, preset="fundingpips_2step_standard_100k", starting_cash=float(cash or 100000.0),
            n_sims=400, seed=42, include_payout=True,
            funded_rules=alias_rules,
        )
        self.assertLess(alias["payout"]["first_payout_prob_pct"], base["pass_prob_pct"])

    def test_batch2_imported_and_previously_held_firms_added(self):
        for key in BATCH2_KEYS:
            self.assertIn(key, PROP_FIRM_PRESETS)
        self.assertIn("city_traders_imperium_2step_100k", PROP_FIRM_PRESETS)
        self.assertIn("traders_launch_premium_100k", PROP_FIRM_PRESETS)
        phases = PROP_FIRM_PRESETS["blusky_launch_50k"].get("additional_phases") or []
        self.assertEqual(phases[0].get("phase_label"), "Buffer Zone")
        self.assertEqual(phases[0].get("profit_target"), 3000)
