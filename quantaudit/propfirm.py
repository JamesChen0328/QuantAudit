"""Day-level prop-firm challenge Monte Carlo (statistical simulation of past trades).

The unit of resampling is a trading DAY: whole days (with their closed trades in
order) are drawn with replacement from the supplied log. Each simulated day is
replayed trade by trade against the firm's rules. Presets are user-editable
parameters that describe published rule sets; they are not recommendations.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np

from .daily import daily_pnl_series
from .practical import _parse_date

Z95 = 1.959963984540054

RULE_LABELS = {
    "max_overall_loss": "maximum overall loss",
    "max_daily_loss": "maximum daily loss",
    "time_limit": "time limit",
}

# ---------------------------------------------------------------------------
# Presets loaded from quantaudit/data/prop_presets.json.
# ---------------------------------------------------------------------------
def _load_preset_store() -> dict:
    path = Path(__file__).resolve().parent / "data" / "prop_presets.json"
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


_PRESET_STORE: dict = _load_preset_store()
PROP_PRESETS_SCHEMA_VERSION: str = str(_PRESET_STORE.get("schema_version", "1.0.0"))
DEFAULT_PROP_PRESETS: tuple[str, ...] = tuple(
    k for k in _PRESET_STORE.get("default_presets", ())
    if _PRESET_STORE["presets"].get(k, {}).get("status", "active") != "retired"
)
PROP_FIRM_PRESETS: Dict[str, dict] = _PRESET_STORE["presets"]


def active_prop_presets() -> List[str]:
    """Return all preset keys whose status is not 'retired'."""
    return [k for k, v in PROP_FIRM_PRESETS.items() if v.get("status", "active") != "retired"]


def get_prop_preset_fees(preset: str) -> dict:
    """Return a copy of the recorded fee data without converting currencies."""
    import copy

    if preset not in PROP_FIRM_PRESETS:
        raise ValueError(f"Unknown preset '{preset}'.")
    rules = PROP_FIRM_PRESETS[preset]
    return {
        "challenge_fee": copy.deepcopy(rules.get("challenge_fee")),
        "reset_fee": copy.deepcopy(rules.get("reset_fee")),
        "activation_fee": copy.deepcopy(rules.get("activation_fee")),
        "activation_timing": rules.get("activation_timing", "all_evaluation_phases"),
        "free_retry": copy.deepcopy(rules.get("free_retry")),
    }


def _copy_not_modelled(rules: dict) -> List[dict]:
    return [dict(e, source_urls=list(e.get("source_urls", []))) for e in (rules.get("not_modelled") or [])]


def wilson_interval(k: int, n: int, z: float = Z95) -> tuple[float, float]:
    """Wilson score interval for a binomial proportion."""
    if n <= 0:
        return (0.0, 1.0)
    p = k / n
    denom = 1.0 + z * z / n
    centre = (p + z * z / (2.0 * n)) / denom
    half = z * math.sqrt(p * (1.0 - p) / n + z * z / (4.0 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def _days_with_trades(trades) -> tuple[list, int]:
    """Group trades by recorded close date, keeping each day's trades in order."""
    buckets: Dict[object, List[float]] = {}
    undated = 0
    for t in trades:
        d = _parse_date(getattr(t, "timestamp", None))
        if d is None:
            undated += 1
            continue
        try:
            p = float(t.pnl)
        except (TypeError, ValueError):
            p = 0.0
        if not math.isfinite(p):
            p = 0.0
        buckets.setdefault(d, []).append(p)
    return [buckets[d] for d in sorted(buckets)], undated


def _resolve_rules(preset: Optional[str], overrides: dict) -> dict:
    if preset is not None:
        if preset not in PROP_FIRM_PRESETS:
            raise ValueError(f"Unknown preset '{preset}'. Choose from {sorted(PROP_FIRM_PRESETS)}.")
        rules = dict(PROP_FIRM_PRESETS[preset])
    else:
        rules = {
            "firm": "Custom",
            "label": "Custom rules",
            "account_size": 100000.0,
            "profit_target": 10000.0,
            "max_daily_loss": 5000.0,
            "daily_loss_fails": True,
            "max_overall_loss": 10000.0,
            "drawdown_mode": "static",
            "trailing_basis": "eod",
            "trailing_lock_level": None,
            "min_trading_days": 0,
            "consistency": None,
            "max_days": 60,
        }
    rules.update({k: v for k, v in overrides.items() if v is not None or k in (
        "max_daily_loss", "trailing_lock_level", "consistency")})
    rules["preset"] = preset
    return rules


def simulate_prop_firm_days(
    trades,
    starting_cash: float = 100000.0,
    preset: Optional[str] = "ftmo_2step_phase1",
    n_sims: int = 10000,
    seed: int = 42,
    scale_to_account: bool = True,
    open_trade_dip_pct: float = 0.0,
    include_payout: bool = True,
    funded_rules: Optional[dict] = None,
    **overrides,
) -> dict:
    """Simulate a prop-firm challenge by bootstrapping trading days.

    Rules (all in the preset account's dollars): profit_target, max_daily_loss
    (daily_loss_fails=False means the limit only pauses the day, as Topstep/Apex),
    max_overall_loss with drawdown_mode 'static' or 'trailing' (trailing_basis 'eod'
    or 'intraday'; trailing_lock_level caps the threshold, e.g. the starting balance),
    min_trading_days, consistency {type: best_day_share_of_profit | best_day_vs_target, cap},
    and max_days (simulation horizon).

    Trade P&L is scaled by account_size / starting_cash when scale_to_account is True,
    so the log's percentage results are replayed on the preset's account size.

    open_trade_dip_pct: extra adverse excursion within a trade, as a percentage of the
    current balance, subtracted only when checking the daily and overall loss limits
    (closed balance is unchanged). Default 0.

    include_payout: after a simulated pass, continue into the funded phase using the
    preset's "funded" rules (or funded_rules) and report P(first payout).
    """
    trades = list(trades) if trades is not None else []
    if not trades:
        return {"error": "No trades supplied"}
    try:
        rules = _resolve_rules(preset, overrides)
    except ValueError as e:
        return {"error": str(e)}
    days, undated = _days_with_trades(trades)
    if len(days) < 2:
        return {"error": f"Day-level simulation needs at least 2 distinct trading days; found {len(days)}.",
                "n_days": len(days), "n_undated_trades": undated}

    acct = float(rules["account_size"])
    scale = (acct / float(starting_cash)) if scale_to_account else 1.0
    days = [[p * scale for p in day] for day in days]
    n_days_src = len(days)

    target = float(rules["profit_target"])
    dll = rules.get("max_daily_loss")
    dll = None if dll is None else float(dll)
    dll_fails = bool(rules.get("daily_loss_fails", True))
    max_loss = float(rules["max_overall_loss"])
    mode = str(rules.get("drawdown_mode", "static")).lower()
    basis = _trailing_basis(rules)
    lock = rules.get("trailing_lock_level")
    lock = None if lock is None else float(lock)
    min_days = int(rules.get("min_trading_days") or 0)
    cons = rules.get("consistency")
    max_days = int(rules.get("max_days") or 60)
    if mode not in ("static", "trailing"):
        return {"error": f"Unsupported drawdown_mode '{mode}'"}
    if rules.get("breach_check", "intraday") not in ("intraday", "eod"):
        return {"error": f"Unsupported breach_check '{rules.get('breach_check')}'"}
    dll_basis = str(rules.get("daily_loss_basis", "initial")).lower()
    if dll_basis not in ("initial", "day_start"):
        return {"error": f"Unsupported daily_loss_basis '{dll_basis}'"}
    dip = float(open_trade_dip_pct or 0.0)
    if not math.isfinite(dip) or dip < 0:
        return {"error": "open_trade_dip_pct must be a non-negative number"}

    def low(bal: float) -> float:
        return bal - abs(bal) * dip / 100.0

    rng = np.random.default_rng(seed)
    draws = rng.integers(0, n_days_src, size=(int(n_sims), max_days))

    outcomes, event_day = _simulate_evaluation(days, draws, rules, acct, dip)

    phase_results = []
    additional = rules.get("additional_phases") or []
    if additional:
        phase_results.append(_phase_summary(rules.get("phase_label", "Phase 1"), rules, outcomes, seed))
        for i, phase in enumerate(additional, start=2):
            pr = _phase_rules(rules, phase)
            ph_mode = str(pr.get("drawdown_mode", "static")).lower()
            if ph_mode not in ("static", "trailing"):
                return {"error": f"Unsupported drawdown_mode '{ph_mode}'"}
            if str(pr.get("breach_check", "intraday")) not in ("intraday", "eod"):
                return {"error": f"Unsupported breach_check '{pr.get('breach_check')}'"}
            ph_days = int(pr.get("max_days") or 60)
            ph_seed = int(seed) + i
            ph_draws = np.random.default_rng(ph_seed).integers(0, n_days_src, size=(int(n_sims), ph_days))
            ph_out, ph_event = _simulate_evaluation(days, ph_draws, pr, acct, dip, active=outcomes)
            phase_results.append(_phase_summary(pr.get("phase_label", f"Phase {i}"), pr, ph_out, ph_seed))
            for s_i, o in enumerate(outcomes):
                if o == "pass":
                    outcomes[s_i] = ph_out[s_i]
                    event_day[s_i] += ph_event[s_i]

    payout = None
    payout_available = bool(rules.get("payout_available", True))
    funded = funded_rules if funded_rules is not None else rules.get("funded")
    if include_payout:
        if funded_rules is not None:
            payout = _simulate_payout(days, draws, outcomes, rules, funded_rules, acct, dip, trades, seed)
        elif not payout_available:
            payout = {
                "available": False,
                "reason": rules.get("payout_unavailable_reason"),
                "first_payout_prob_pct": None,
                "first_payout_ci95_pct": None,
                "first_payout_given_pass_pct": None,
            }
        elif funded:
            payout = _simulate_payout(days, draws, outcomes, rules, funded, acct, dip, trades, seed)

    n = int(n_sims)
    passed = sum(1 for o in outcomes if o == "pass")
    lo, hi = wilson_interval(passed, n)
    fail_by_rule = {}
    median_fail_day = {}
    for rule in ("max_overall_loss", "max_daily_loss", "time_limit"):
        ds = [event_day[i] for i, o in enumerate(outcomes) if o == rule]
        fail_by_rule[rule] = round(len(ds) / n * 100.0, 2)
        median_fail_day[rule] = float(np.median(ds)) if ds else None
    pass_days = [event_day[i] for i, o in enumerate(outcomes) if o == "pass"]
    unresolved = sum(1 for o in outcomes if o == "unresolved")
    fail_counts = {r: sum(1 for o in outcomes if o == r) for r in ("max_overall_loss", "max_daily_loss", "time_limit")}
    most_common = max(fail_counts, key=lambda r: (fail_counts[r], r)) if any(fail_counts.values()) else None

    return {
        "preset": preset,
        "firm": rules.get("firm"),
        "label": rules.get("label"),
        "rules": {
            "account_size": acct,
            "profit_target": target,
            "max_daily_loss": dll,
            "daily_loss_fails": dll_fails,
            "max_overall_loss": max_loss,
            "drawdown_mode": mode,
            "trailing_basis": basis if mode == "trailing" else None,
            "trailing_lock_level": lock,
            "min_trading_days": min_days,
            "consistency": cons,
            "max_days": max_days,
            **({"breach_check": "eod"} if rules.get("breach_check") == "eod" else {}),
            **({"daily_loss_basis": dll_basis} if dll_basis != "initial" else {}),
            **({"min_profitable_days": int(rules["min_profitable_days"]), "profitable_day_min": float(rules.get("profitable_day_min") or 0.0)} if int(rules.get("min_profitable_days") or 0) > 0 else {}),
        },
        "source_url": rules.get("source_url"),
        "checked_date": rules.get("checked_date"),
        "unverified": list(rules.get("unverified", [])),
        "not_modelled": _copy_not_modelled(rules),
        "n_sims": n,
        "seed": int(seed),
        "pnl_scale": round(scale, 6),
        "n_source_days": n_days_src,
        "n_undated_trades": undated,
        "bootstrap": "iid resampling of trading days",
        "pass_count": passed,
        "pass_prob_pct": round(passed / n * 100.0, 2),
        "pass_prob_ci95_pct": [round(lo * 100.0, 2), round(hi * 100.0, 2)],
        "unresolved_pct": round(unresolved / n * 100.0, 2),
        "fail_prob_by_rule_pct": fail_by_rule,
        "median_day_of_failure_by_rule": median_fail_day,
        "median_days_to_pass": float(np.median(pass_days)) if pass_days else None,
        "most_common_failure": most_common,
        "most_common_failure_label": RULE_LABELS.get(most_common) if most_common else None,
        "open_trade_dip_pct": dip,
        "payout_available": payout_available if funded_rules is None else True,
        **({"payout_unavailable_reason": rules.get("payout_unavailable_reason")} if (funded_rules is None and not payout_available) else {}),
        "payout": payout,
        **({"phases": phase_results} if phase_results else {}),
        **({"source_urls": list(rules["source_urls"])} if rules.get("source_urls") else {}),
        "note": "Simulation of the supplied past trades under editable rule parameters. Not a forecast or recommendation.",
    }


def _trailing_basis(rules: dict) -> str:
    """'eod' and 'eod_realtime' both update the floor at the close."""
    basis = str(rules.get("trailing_basis", "eod")).lower()
    return "eod" if basis == "eod_realtime" else basis


def _phase_rules(base: dict, phase: dict) -> dict:
    """A later evaluation phase inherits the first phase's rules unless it overrides them."""
    merged = dict(base)
    merged.update(phase)
    merged.pop("additional_phases", None)
    return merged


def _withdrawal_ok(profit: float, w: Optional[dict]) -> bool:
    """Check whether the minimum withdrawal is available above a retained buffer
    and within an optional cap expressed as a share of profit."""
    if not w:
        return True
    retain = w.get("retain")
    if retain is None:
        retain = w.get("keep_buffer")
    available = profit - float(retain or 0.0)
    share = w.get("profit_share")
    if share is None:
        share = w.get("max_share_of_profit")
    if share is not None:
        available = min(available, profit * float(share))
    minimum = w.get("minimum")
    if minimum is None:
        minimum = w.get("min_amount")
    minimum = float(minimum or 0.0)
    if w.get("strict"):
        return available > minimum + 1e-9
    return available >= minimum - 1e-9


def _can_pass(balance, acct, target, day_no, min_days, best_day, cons,
              qual_days: int = 0, min_profitable_days: int = 0) -> bool:
    """Pass requires profit >= target, minimum trading/profitable days, and consistency."""
    if day_no < max(min_days, 1):
        return False
    if min_profitable_days > 0 and qual_days < min_profitable_days:
        return False
    profit = balance - acct
    if profit < target - 1e-9:
        return False
    if cons:
        cap = float(cons.get("cap", 0.0))
        kind = cons.get("type")
        if kind == "best_day_vs_target":
            # Best day must stay below cap x profit target; otherwise the target
            # rises to best_day / cap, i.e. profit must exceed best_day / cap.
            if cap > 0 and best_day >= cap * target and not (profit > best_day / cap + 1e-9):
                return False
        elif kind == "best_day_share_of_profit":
            if profit <= 0:
                return False
            if cons.get("strict"):
                # TPT: best day must be strictly below cap x total net profit.
                if not (best_day < cap * profit - 1e-12):
                    return False
            elif best_day > cap * profit + 1e-9:
                return False
    return True


def _phase_summary(label, rules, outcomes, seed) -> dict:
    n = len(outcomes)
    reached = sum(1 for o in outcomes if o != "not_reached")
    passed = sum(1 for o in outcomes if o == "pass")
    return {
        "label": label,
        "profit_target": float(rules["profit_target"]),
        "min_trading_days": int(rules.get("min_trading_days") or 0),
        "max_days": int(rules.get("max_days") or 60),
        "seed": int(seed),
        "pass_count": passed,
        "pass_prob_pct": round(passed / n * 100.0, 2) if n else None,
        "pass_given_reached_pct": round(passed / reached * 100.0, 2) if reached else None,
    }


def _simulate_evaluation(days, draws, rules: dict, acct: float, dip: float, active=None):
    """Run one evaluation phase from a fresh balance. Inactive paths keep no outcome."""
    max_days = draws.shape[1]
    target = float(rules["profit_target"])
    dll = rules.get("max_daily_loss")
    dll = None if dll is None else float(dll)
    dll_fails = bool(rules.get("daily_loss_fails", True))
    max_loss = float(rules["max_overall_loss"])
    mode = str(rules.get("drawdown_mode", "static")).lower()
    basis = _trailing_basis(rules)
    lock = rules.get("trailing_lock_level")
    lock = None if lock is None else float(lock)
    min_days = int(rules.get("min_trading_days") or 0)
    min_prof_days = int(rules.get("min_profitable_days") or 0)
    prof_day_min = float(rules.get("profitable_day_min") or 0.0)
    dll_basis = str(rules.get("daily_loss_basis", "initial")).lower()
    cons = rules.get("consistency")
    close_only = rules.get("breach_check", "intraday") == "eod"

    def low(bal: float) -> float:
        return bal - abs(bal) * dip / 100.0

    outcomes: List[str] = []
    event_day: List[int] = []
    for s in range(draws.shape[0]):
        if active is not None and active[s] != "pass":
            outcomes.append("not_reached")
            event_day.append(0)
            continue
        balance = acct
        peak_eod = acct          # highest end-of-day balance (or intraday peak)
        threshold = acct - max_loss
        best_day = 0.0
        qual_days = 0
        result = "unresolved"
        day_done = 0
        for d in range(max_days):
            day_start = balance
            day_dll = (day_start * dll / acct) if (dll is not None and dll_basis == "day_start") else dll
            day_done = d + 1
            paused = False
            for p in days[draws[s, d]]:
                if paused:
                    break
                balance += p
                if mode == "trailing" and basis == "intraday":
                    peak_eod = max(peak_eod, balance)
                    threshold = peak_eod - max_loss
                    if lock is not None:
                        threshold = min(threshold, lock)
                # Overall loss: touching the threshold fails.
                if not close_only and low(balance) <= threshold + 1e-9:
                    result = "max_overall_loss"
                    break
                if not close_only and day_dll is not None and low(balance) <= day_start - day_dll + 1e-9:
                    if dll_fails:
                        result = "max_daily_loss"
                        break
                    balance = day_start - day_dll  # paused for the rest of the day
                    paused = True
                if not close_only and min_prof_days == 0 and _can_pass(balance, acct, target, day_done, min_days, max(best_day, balance - day_start), cons):
                    result = "pass"
                    break
            if result != "unresolved":
                break
            if close_only:
                if low(balance) <= threshold + 1e-9:
                    result = "max_overall_loss"
                    break
                if day_dll is not None and low(balance) <= day_start - day_dll + 1e-9:
                    if dll_fails:
                        result = "max_daily_loss"
                        break
                    balance = day_start - day_dll
            day_pnl = balance - day_start
            if min_prof_days > 0 and day_pnl >= prof_day_min - 1e-9 and day_pnl > 0:
                qual_days += 1
            best_day = max(best_day, day_pnl)
            if mode == "trailing" and basis == "eod":
                peak_eod = max(peak_eod, balance)
                threshold = peak_eod - max_loss
                if lock is not None:
                    threshold = min(threshold, lock)
            if _can_pass(balance, acct, target, day_done, min_days, best_day, cons, qual_days, min_prof_days):
                result = "pass"
                break
        # Horizon reached without passing or breaking a loss rule: unresolved
        # (reported as "time_limit" only when the horizon is a firm time limit).
        outcomes.append(result)
        event_day.append(day_done)

    return outcomes, event_day


def _simulate_payout(days, draws, outcomes, rules, funded, acct, dip, trades, seed) -> dict:
    """Continue each passing path into the funded phase and test first-payout eligibility."""
    n_sims, max_eval_days = draws.shape
    f_days = int(funded.get("max_days") or 60)
    rng = np.random.default_rng(int(seed) + 1)
    n_src = len(days)
    fdraws = rng.integers(0, n_src, size=(n_sims, f_days))

    start = funded.get("start_balance", "account_size")
    start_bal = acct if start == "account_size" else float(start)
    dll = funded.get("max_daily_loss")
    dll = None if dll is None else float(dll)
    dll_fails = bool(funded.get("daily_loss_fails", True))
    f_dll_basis = str(funded.get("daily_loss_basis", "initial")).lower()
    max_loss = float(funded["max_overall_loss"])
    mode = str(funded.get("drawdown_mode", "static")).lower()
    basis = _trailing_basis(funded)
    close_only = funded.get("breach_check", "intraday") == "eod"
    withdrawal = funded.get("withdrawal")
    f_min_days = int(funded.get("min_trading_days") or 0)
    lock = funded.get("trailing_lock_level")
    lock = None if lock is None else float(lock)
    need_days = int(funded.get("min_profitable_days") or funded.get("min_winning_days") or 0)
    day_min = float(funded.get("profitable_day_min") or funded.get("winning_day_min") or 0.0)
    min_profit = float(funded.get("min_profit") or 0.0)
    cal_needed = int(funded.get("min_calendar_days_after_first_trade") or funded.get("min_calendar_days") or 0)
    cons = funded.get("consistency")

    # Calendar days per trading day from the log, for calendar-day payout waits.
    cal_per_trading = 7.0 / 5.0
    ds = sorted({d for d in (_parse_date(getattr(t, "timestamp", None)) for t in trades) if d is not None})
    if len(ds) >= 2:
        cal_per_trading = max(1.0, (ds[-1] - ds[0]).days / (len(ds) - 1))
    trading_wait = math.ceil(cal_needed / cal_per_trading) if cal_needed else 0

    def low(bal: float) -> float:
        return bal - abs(bal) * dip / 100.0

    reached = 0
    failed = {"max_overall_loss": 0, "max_daily_loss": 0}
    unresolved = 0
    payout_days = []
    for s in range(n_sims):
        if outcomes[s] != "pass":
            continue
        bal = start_bal
        peak = start_bal
        threshold = start_bal - max_loss
        qual = 0
        best_day = 0.0
        state = "unresolved"
        for d in range(f_days):
            day_no = d + 1
            day_start = bal
            day_dll = (day_start * dll / acct) if (dll is not None and f_dll_basis == "day_start" and acct > 0) else dll
            paused = False
            for p in days[fdraws[s, d]]:
                if paused:
                    break
                bal += p
                if mode == "trailing" and basis == "intraday":
                    peak = max(peak, bal)
                    threshold = peak - max_loss
                    if lock is not None:
                        threshold = min(threshold, lock)
                if not close_only and low(bal) <= threshold + 1e-9:
                    state = "max_overall_loss"
                    break
                if not close_only and day_dll is not None and low(bal) <= day_start - day_dll + 1e-9:
                    if dll_fails:
                        state = "max_daily_loss"
                        break
                    bal = day_start - day_dll
                    paused = True
            if state != "unresolved":
                break
            if close_only:
                if low(bal) <= threshold + 1e-9:
                    state = "max_overall_loss"
                elif day_dll is not None and low(bal) <= day_start - day_dll + 1e-9:
                    if dll_fails:
                        state = "max_daily_loss"
                    else:
                        bal = day_start - day_dll
            if state != "unresolved":
                break
            day_pnl = bal - day_start
            if day_pnl >= day_min and day_pnl > 0:
                qual += 1
            best_day = max(best_day, day_pnl)
            if mode == "trailing" and basis == "eod":
                peak = max(peak, bal)
                threshold = peak - max_loss
                if lock is not None:
                    threshold = min(threshold, lock)
            profit = bal - start_bal
            ok = (qual >= need_days and day_no >= trading_wait and profit >= min_profit - 1e-9
                  and profit > 0)
            if ok and f_min_days and day_no < f_min_days:
                ok = False
            if ok and withdrawal:
                ok = _withdrawal_ok(profit, withdrawal)
            if ok and cons:
                cap = float(cons.get("cap", 0.5))
                if cons.get("strict"):
                    ok = best_day < cap * profit - 1e-12
                else:
                    ok = best_day <= cap * profit + 1e-9
            if ok:
                state = "payout"
                payout_days.append(day_no)
                break
        if state == "payout":
            reached += 1
        elif state in failed:
            failed[state] += 1
        else:
            unresolved += 1

    passed = sum(1 for o in outcomes if o == "pass")
    lo, hi = wilson_interval(reached, n_sims)
    return {
        "label": funded.get("label"),
        "rules": {
            "start_balance": start_bal,
            "max_daily_loss": dll,
            "daily_loss_fails": dll_fails,
            "max_overall_loss": max_loss,
            "drawdown_mode": mode,
            "trailing_basis": basis if mode == "trailing" else None,
            "trailing_lock_level": lock,
            "min_profitable_days": need_days,
            "profitable_day_min": day_min,
            "min_profit": min_profit,
            "min_calendar_days_after_first_trade": cal_needed,
            "calendar_wait_trading_days": trading_wait,
            "calendar_days_per_trading_day": round(cal_per_trading, 4),
            "consistency": cons,
            "max_days": f_days,
            **({"withdrawal": dict(withdrawal)} if withdrawal else {}),
            **({"min_trading_days": f_min_days} if f_min_days else {}),
            **({"breach_check": "eod"} if close_only else {}),
        },
        "source_urls": list(funded.get("source_urls", [])),
        "checked_date": funded.get("checked_date"),
        "unverified": list(funded.get("unverified", [])),
        "passed_count": passed,
        "first_payout_count": reached,
        "first_payout_prob_pct": round(reached / n_sims * 100.0, 2),
        "first_payout_ci95_pct": [round(lo * 100.0, 2), round(hi * 100.0, 2)],
        "first_payout_given_pass_pct": round(reached / passed * 100.0, 2) if passed else None,
        "funded_fail_pct": {k: round(v / n_sims * 100.0, 2) for k, v in failed.items()},
        "funded_unresolved_pct": round(unresolved / n_sims * 100.0, 2),
        "median_funded_days_to_first_payout": float(np.median(payout_days)) if payout_days else None,
        "seed_funded": int(seed) + 1,
    }
