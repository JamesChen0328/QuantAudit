"""Day-level prop-firm challenge Monte Carlo (statistical simulation of past trades).

The unit of resampling is a trading DAY: whole days (with their closed trades in
order) are drawn with replacement from the supplied log. Each simulated day is
replayed trade by trade against the firm's rules. Presets are user-editable
parameters that describe published rule sets; they are not recommendations.
"""

from __future__ import annotations

import math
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
# Presets. Sources checked 2026-12-31 (UTC+8). Values marked "unverified" could
# not be confirmed on the official page. All presets are user-editable.
# ---------------------------------------------------------------------------
PROP_FIRM_PRESETS: Dict[str, dict] = {
    # FTMO 2-Step, Challenge (Phase 1). Source: https://ftmo.com/en/trading-objectives/
    # Checked 2026-12-31. Profit target 10%, max daily loss 5% of initial capital
    # (from the balance at 00:00 CE(S)T), max loss 10% static, minimum 4 trading days.
    # No time limit is stated on that page for the 2-Step (treated as none).
    "ftmo_2step_phase1": {
        "firm": "FTMO",
        "label": "FTMO 2-Step Challenge (Phase 1)",
        "account_size": 100000.0,
        "profit_target": 10000.0,
        "max_daily_loss": 5000.0,
        "daily_loss_fails": True,
        "max_overall_loss": 10000.0,
        "drawdown_mode": "static",
        "trailing_basis": "eod",
        "trailing_lock_level": None,
        "min_trading_days": 4,
        "consistency": None,
        "max_days": 60,
        "source_url": "https://ftmo.com/en/trading-objectives/",
        "checked_date": "2026-12-31",
        "unverified": ["max_days: no time limit stated for the 2-Step; 60 trading days is a simulation horizon, not a firm rule"],
        "notes": "Swing accounts bought on/after 17/12/26 in selected countries: daily loss 3% (not modelled by default).",
    },
    # Topstep Trading Combine 50K. Source: https://help.topstep.com/en/articles/8284197-trading-combine-parameters
    # Checked 2026-12-31. Target $3,000; Maximum Loss Limit $2,000 trailing on end-of-day
    # balance, locks permanently once it reaches the starting balance; consistency: best
    # day must stay below 55% of the profit target, otherwise the target increases;
    # minimum 2 trading days; no time limit. Daily Loss Limit $1,000 is optional and is
    # not a rule violation (pauses the day), so it is off by default.
    "topstep_combine_50k": {
        "firm": "Topstep",
        "label": "Topstep Trading Combine 50K",
        "account_size": 50000.0,
        "profit_target": 3000.0,
        "max_daily_loss": None,
        "daily_loss_fails": False,
        "optional_daily_loss_limit": 1000.0,
        "max_overall_loss": 2000.0,
        "drawdown_mode": "trailing",
        "trailing_basis": "eod",
        "trailing_lock_level": 50000.0,
        "min_trading_days": 2,
        "consistency": {"type": "best_day_vs_target", "cap": 0.55},
        "max_days": 60,
        "source_url": "https://help.topstep.com/en/articles/8284197-trading-combine-parameters",
        "checked_date": "2026-12-31",
        "unverified": ["max_days: no time limit; 60 trading days is a simulation horizon, not a firm rule"],
        "notes": "Optional Daily Loss Limit $1,000 can be enabled by setting max_daily_loss=1000 (pauses the day, does not fail).",
    },
    # Apex Trader Funding 50K EOD Evaluation. Sources:
    # https://apextraderfunding.com/help-center/eod-trailing-drawdown-accounts/eod-evaluations/
    # https://apextraderfunding.com/help-center/eod-trailing-drawdown-accounts/eod-drawdown-explained/
    # Checked 2026-12-31. Target $3,000; EOD trailing drawdown $2,000; DLL $1,000 pauses
    # the day but does not fail; no minimum trading days; no consistency in evaluation;
    # 30 calendar days access. Lock level depends on platform: Rithmic/Wealthcharts
    # evaluations stop trailing at the profit-target balance ($53,000); Tradovate
    # evaluations trail indefinitely. Default here: no lock (Tradovate).
    "apex_eod_50k": {
        "firm": "Apex",
        "label": "Apex 50K EOD Evaluation",
        "account_size": 50000.0,
        "profit_target": 3000.0,
        "max_daily_loss": 1000.0,
        "daily_loss_fails": False,
        "max_overall_loss": 2000.0,
        "drawdown_mode": "trailing",
        "trailing_basis": "eod",
        "trailing_lock_level": None,
        "min_trading_days": 1,
        "consistency": None,
        "max_days": 21,
        "source_url": "https://apextraderfunding.com/help-center/eod-trailing-drawdown-accounts/eod-evaluations/",
        "checked_date": "2026-12-31",
        "unverified": [
            "max_days: 30 calendar days of access approximated as 21 trading days",
            "trailing_lock_level: platform dependent (Rithmic/Wealthcharts lock at $53,000; Tradovate no lock); default none",
        ],
        "notes": "Intraday variant (real-time trailing, no DLL): https://apextraderfunding.com/help-center/evaluation-accounts-ea/intraday-trailing-drawdown-evaluations/",
    },
}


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
    basis = str(rules.get("trailing_basis", "eod")).lower()
    lock = rules.get("trailing_lock_level")
    lock = None if lock is None else float(lock)
    min_days = int(rules.get("min_trading_days") or 0)
    cons = rules.get("consistency")
    max_days = int(rules.get("max_days") or 60)
    if mode not in ("static", "trailing"):
        return {"error": f"Unsupported drawdown_mode '{mode}'"}

    rng = np.random.default_rng(seed)
    draws = rng.integers(0, n_days_src, size=(int(n_sims), max_days))

    outcomes: List[str] = []
    event_day: List[int] = []
    for s in range(int(n_sims)):
        balance = acct
        peak_eod = acct          # highest end-of-day balance (or intraday peak)
        threshold = acct - max_loss
        best_day = 0.0
        result = "unresolved"
        day_done = 0
        for d in range(max_days):
            day_start = balance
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
                if balance <= threshold + 1e-9:
                    result = "max_overall_loss"
                    break
                if dll is not None and balance <= day_start - dll + 1e-9:
                    if dll_fails:
                        result = "max_daily_loss"
                        break
                    balance = day_start - dll  # paused for the rest of the day
                    paused = True
                if _can_pass(balance, acct, target, day_done, min_days, max(best_day, balance - day_start), cons):
                    result = "pass"
                    break
            if result != "unresolved":
                break
            day_pnl = balance - day_start
            best_day = max(best_day, day_pnl)
            if mode == "trailing" and basis == "eod":
                peak_eod = max(peak_eod, balance)
                threshold = peak_eod - max_loss
                if lock is not None:
                    threshold = min(threshold, lock)
            if _can_pass(balance, acct, target, day_done, min_days, best_day, cons):
                result = "pass"
                break
        # Horizon reached without passing or breaking a loss rule: unresolved
        # (reported as "time_limit" only when the horizon is a firm time limit).
        outcomes.append(result)
        event_day.append(day_done)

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
        },
        "source_url": rules.get("source_url"),
        "checked_date": rules.get("checked_date"),
        "unverified": list(rules.get("unverified", [])),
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
        "note": "Simulation of the supplied past trades under editable rule parameters. Not a forecast or recommendation.",
    }


def _can_pass(balance, acct, target, day_no, min_days, best_day, cons) -> bool:
    """Pass requires profit >= target, minimum trading days, and the consistency rule."""
    if day_no < max(min_days, 1):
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
            if profit <= 0 or best_day > cap * profit + 1e-9:
                return False
    return True
