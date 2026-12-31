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
        # First payout on the FTMO Account (2-Step). Source: https://ftmo.com/en/faq/how-do-i-withdraw-my-profits/
        # and https://ftmo.com/en/trading-objectives/ (2-Step FTMO Account: daily loss 5%, max loss 10% static).
        # Checked 2026-12-31. Reward can be claimed on the 14th day or later after the first trade on the account.
        "funded": {
            "label": "FTMO Account (2-Step)",
            "start_balance": "account_size",
            "max_daily_loss": 5000.0,
            "daily_loss_fails": True,
            "max_overall_loss": 10000.0,
            "drawdown_mode": "static",
            "trailing_basis": "eod",
            "trailing_lock_level": None,
            "min_calendar_days_after_first_trade": 14,
            "min_profitable_days": 0,
            "profitable_day_min": 0.0,
            "min_profit": 20.0,
            "consistency": None,
            "max_days": 60,
            "source_urls": ["https://ftmo.com/en/faq/how-do-i-withdraw-my-profits/", "https://ftmo.com/en/trading-objectives/"],
            "checked_date": "2026-12-31",
            "unverified": [
                "min_profit: $20 is the minimum for bank wire / card withdrawals ($50 crypto); no other minimum profit stated",
                "14 days are calendar days; converted with the log's average calendar days per trading day",
            ],
        },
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
        # First payout on the Express Funded Account, Standard path. Sources:
        # https://help.topstep.com/en/articles/8284233-topstep-payout-policy
        # https://help.topstep.com/en/articles/8284204-what-is-the-maximum-loss-limit
        # Checked 2026-12-31. XFA balance starts at $0; MLL starts at -$2,000 (50K), trails the
        # end-of-day balance and locks at $0. Standard path: 5 winning days of $150+ net P&L;
        # minimum payout $125; first payout has no extra profit requirement.
        "funded": {
            "label": "Topstep Express Funded Account 50K (Standard path)",
            "start_balance": 0.0,
            "max_daily_loss": None,
            "daily_loss_fails": False,
            "max_overall_loss": 2000.0,
            "drawdown_mode": "trailing",
            "trailing_basis": "eod",
            "trailing_lock_level": 0.0,
            "min_calendar_days_after_first_trade": 0,
            "min_profitable_days": 5,
            "profitable_day_min": 150.0,
            "min_profit": 125.0,
            "consistency": None,
            "max_days": 60,
            "source_urls": ["https://help.topstep.com/en/articles/8284233-topstep-payout-policy",
                            "https://help.topstep.com/en/articles/8284204-what-is-the-maximum-loss-limit"],
            "checked_date": "2026-12-31",
            "unverified": ["max_days: no time limit stated; 60 trading days is a simulation horizon"],
        },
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
        # First payout on the EOD Performance Account 50K. Sources:
        # https://apextraderfunding.com/help-center/additional-helpful-items/eod-payouts/
        # https://apextraderfunding.com/help-center/eod-trailing-drawdown-accounts/eod-performance-accounts-pa/
        # https://apextraderfunding.com/help-center/eod-trailing-drawdown-accounts/eod-drawdown-explained/
        # Checked 2026-12-31. 5 trading days with >= $250 net profit each; 50% consistency
        # (no single day >= 50% of profit since last payout); minimum balance to request $52,600;
        # EOD trailing drawdown $2,000, which on a PA stops at starting balance + $100 ($50,100).
        "funded": {
            "label": "Apex 50K EOD Performance Account",
            "start_balance": "account_size",
            "max_daily_loss": None,
            "daily_loss_fails": False,
            "max_overall_loss": 2000.0,
            "drawdown_mode": "trailing",
            "trailing_basis": "eod",
            "trailing_lock_level": 50100.0,
            "min_calendar_days_after_first_trade": 0,
            "min_profitable_days": 5,
            "profitable_day_min": 250.0,
            "min_profit": 2600.0,
            "consistency": {"type": "best_day_share_of_profit", "cap": 0.5, "strict": True},
            "max_days": 60,
            "source_urls": ["https://apextraderfunding.com/help-center/additional-helpful-items/eod-payouts/",
                            "https://apextraderfunding.com/help-center/eod-trailing-drawdown-accounts/eod-performance-accounts-pa/",
                            "https://apextraderfunding.com/help-center/eod-trailing-drawdown-accounts/eod-drawdown-explained/"],
            "checked_date": "2026-12-31",
            "unverified": [
                "max_daily_loss: PA daily loss limit is tier based; tier amounts not confirmed, so not modelled",
                "max_days: no deadline stated; 60 trading days is a simulation horizon",
            ],
        },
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
    basis = str(rules.get("trailing_basis", "eod")).lower()
    lock = rules.get("trailing_lock_level")
    lock = None if lock is None else float(lock)
    min_days = int(rules.get("min_trading_days") or 0)
    cons = rules.get("consistency")
    max_days = int(rules.get("max_days") or 60)
    if mode not in ("static", "trailing"):
        return {"error": f"Unsupported drawdown_mode '{mode}'"}
    dip = float(open_trade_dip_pct or 0.0)
    if not math.isfinite(dip) or dip < 0:
        return {"error": "open_trade_dip_pct must be a non-negative number"}

    def low(bal: float) -> float:
        return bal - abs(bal) * dip / 100.0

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
                if low(balance) <= threshold + 1e-9:
                    result = "max_overall_loss"
                    break
                if dll is not None and low(balance) <= day_start - dll + 1e-9:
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

    payout = None
    funded = funded_rules if funded_rules is not None else rules.get("funded")
    if include_payout and funded:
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
        "open_trade_dip_pct": dip,
        "payout": payout,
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
    max_loss = float(funded["max_overall_loss"])
    mode = str(funded.get("drawdown_mode", "static")).lower()
    basis = str(funded.get("trailing_basis", "eod")).lower()
    lock = funded.get("trailing_lock_level")
    lock = None if lock is None else float(lock)
    need_days = int(funded.get("min_profitable_days") or 0)
    day_min = float(funded.get("profitable_day_min") or 0.0)
    min_profit = float(funded.get("min_profit") or 0.0)
    cal_needed = int(funded.get("min_calendar_days_after_first_trade") or 0)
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
                if low(bal) <= threshold + 1e-9:
                    state = "max_overall_loss"
                    break
                if dll is not None and low(bal) <= day_start - dll + 1e-9:
                    if dll_fails:
                        state = "max_daily_loss"
                        break
                    bal = day_start - dll
                    paused = True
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
