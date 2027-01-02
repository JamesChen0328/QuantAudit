"""Prop-rule time machine: compare two rule sets on identical simulated paths
(common random numbers) and on the trader's actual chronological sequence.

Statistical description of past trades under editable rule parameters only.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

import numpy as np

from .practical import _parse_date
from .propfirm import PROP_FIRM_PRESETS, _can_pass, _phase_rules, _trailing_basis, wilson_interval

RULE_TEXT = {
    "max_overall_loss": "maximum overall loss",
    "max_daily_loss": "maximum daily loss",
    "pass": "profit target",
    "unresolved": "end of the sequence without passing",
}


def resolve_rule_set(spec) -> dict:
    """spec: preset name, or dict with optional 'preset' plus overrides, or a history entry."""
    if isinstance(spec, str):
        if spec not in PROP_FIRM_PRESETS:
            raise ValueError(f"Unknown preset '{spec}'")
        return dict(PROP_FIRM_PRESETS[spec])
    spec = dict(spec or {})
    base = {}
    if spec.get("preset"):
        base = dict(PROP_FIRM_PRESETS[spec["preset"]])
    base.update({k: v for k, v in spec.items() if k not in ("preset", "changes")})
    base.update(spec.get("changes") or {})
    base.setdefault("account_size", 100000.0)
    return base


def _days_indexed(trades) -> Tuple[list, list, int]:
    """Days as lists of (pnl, original_trade_index), plus the date of each day."""
    buckets: Dict[object, list] = {}
    undated = 0
    for i, t in enumerate(trades):
        d = _parse_date(getattr(t, "timestamp", None))
        if d is None:
            undated += 1
            continue
        try:
            p = float(t.pnl)
        except (TypeError, ValueError):
            p = 0.0
        buckets.setdefault(d, []).append((p if math.isfinite(p) else 0.0, i))
    dates = sorted(buckets)
    return [buckets[d] for d in dates], dates, undated


def replay(days_seq, rules: dict, dip_pct: float = 0.0) -> dict:
    """Replay a continuous sequence of days under one rule set, including any later
    evaluation phases. The full sequence is used without a per-phase horizon cap."""
    additional = rules.get("additional_phases") or []
    first = _replay_phase(days_seq, rules, dip_pct)
    if not additional or first["outcome"] != "pass":
        return first
    combined = first
    offset = int(first["day"])
    phases = [rules] + [_phase_rules(rules, ph) for ph in additional]
    for k in range(1, len(phases)):
        for j, (dn, ti, st) in enumerate(combined["trace"]):
            if st == "pass":
                combined["trace"][j] = (dn, ti, "unresolved")
        remaining = days_seq[offset:]
        if not remaining:
            combined["outcome"] = "unresolved"
            return combined
        nxt = _replay_phase(remaining, phases[k], dip_pct)
        combined["trace"].extend((dn + offset, ti, st) for dn, ti, st in nxt["trace"])
        combined["outcome"] = nxt["outcome"]
        combined["day"] = offset + int(nxt["day"]) if nxt["day"] is not None else offset
        combined["trade_index"] = nxt["trade_index"]
        if nxt["outcome"] != "pass":
            return combined
        offset = int(combined["day"])
    return combined


def _replay_phase(days_seq, rules: dict, dip_pct: float = 0.0) -> dict:
    """Replay one evaluation phase.

    days_seq: list of days, each a list of (pnl, trade_index).
    Returns outcome ('pass', 'max_overall_loss', 'max_daily_loss', 'unresolved'),
    day number, trade index, and a per-step trace of (day, trade_index, outcome_so_far).
    """
    acct = float(rules["account_size"])
    target = float(rules["profit_target"])
    dll = rules.get("max_daily_loss")
    dll = None if dll is None else float(dll)
    dll_fails = bool(rules.get("daily_loss_fails", True))
    max_loss = float(rules["max_overall_loss"])
    mode = str(rules.get("drawdown_mode", "static")).lower()
    basis = _trailing_basis(rules)
    close_only = rules.get("breach_check", "intraday") == "eod"
    lock = rules.get("trailing_lock_level")
    lock = None if lock is None else float(lock)
    min_days = int(rules.get("min_trading_days") or 0)
    min_prof_days = int(rules.get("min_profitable_days") or 0)
    prof_day_min = float(rules.get("profitable_day_min") or 0.0)
    dll_basis = str(rules.get("daily_loss_basis", "initial")).lower()
    cons = rules.get("consistency")

    def low(b):
        return b - abs(b) * dip_pct / 100.0

    balance = acct
    peak = acct
    threshold = acct - max_loss
    best_day = 0.0
    qual_days = 0
    result, ev_day, ev_trade = "unresolved", None, None
    trace = []
    for d, day in enumerate(days_seq):
        day_no = d + 1
        day_start = balance
        day_dll = (day_start * dll / acct) if (dll is not None and dll_basis == "day_start") else dll
        paused = False
        for p, ti in day:
            if paused:
                break
            balance += p
            if mode == "trailing" and basis == "intraday":
                peak = max(peak, balance)
                threshold = peak - max_loss
                if lock is not None:
                    threshold = min(threshold, lock)
            if not close_only and low(balance) <= threshold + 1e-9:
                result = "max_overall_loss"
            elif not close_only and day_dll is not None and low(balance) <= day_start - day_dll + 1e-9:
                if dll_fails:
                    result = "max_daily_loss"
                else:
                    balance = day_start - day_dll
                    paused = True
            if not close_only and min_prof_days == 0 and result == "unresolved" and _can_pass(
                    balance, acct, target, day_no, min_days, max(best_day, balance - day_start), cons):
                result = "pass"
            trace.append((day_no, ti, result))
            if result != "unresolved":
                break
        if result != "unresolved":
            ev_day, ev_trade = day_no, ti
            break
        if close_only:
            end_result = "unresolved"
            if low(balance) <= threshold + 1e-9:
                end_result = "max_overall_loss"
            elif day_dll is not None and low(balance) <= day_start - day_dll + 1e-9:
                if dll_fails:
                    end_result = "max_daily_loss"
                else:
                    balance = day_start - day_dll
            if end_result != "unresolved":
                ev_day, ev_trade = day_no, day[-1][1] if day else None
                trace.append((day_no, ev_trade, end_result))
                return {"outcome": end_result, "day": ev_day, "trade_index": ev_trade, "trace": trace}
        day_pnl = balance - day_start
        if min_prof_days > 0 and day_pnl >= prof_day_min - 1e-9 and day_pnl > 0:
            qual_days += 1
        best_day = max(best_day, day_pnl)
        if mode == "trailing" and basis == "eod":
            peak = max(peak, balance)
            threshold = peak - max_loss
            if lock is not None:
                threshold = min(threshold, lock)
        if _can_pass(balance, acct, target, day_no, min_days, best_day, cons, qual_days, min_prof_days):
            result = "pass"
            ev_day, ev_trade = day_no, day[-1][1] if day else None
            trace.append((day_no, ev_trade, result))
            break
        ev_day = day_no
    return {"outcome": result, "day": ev_day, "trade_index": ev_trade, "trace": trace}


def newcombe_paired_ci(a: int, b: int, c: int, d: int, z: float = 1.959963984540054) -> Tuple[float, float]:
    """Newcombe (1998) method 10 CI for p_new - p_old from paired binary outcomes.

    a = pass both, b = old pass & new fail, c = old fail & new pass, d = fail both.
    """
    n = a + b + c + d
    if n == 0:
        return (0.0, 0.0)
    p_old = (a + b) / n
    p_new = (a + c) / n
    l1, u1 = wilson_interval(a + b, n, z)
    l2, u2 = wilson_interval(a + c, n, z)
    # correlation estimate
    denom = math.sqrt((a + b) * (c + d) * (a + c) * (b + d))
    if denom == 0:
        phi = 0.0
    else:
        num = a * d - b * c
        if num > 0:
            num = max(num - n / 2.0, 0.0)
        phi = num / denom
        phi = max(-1.0, min(1.0, phi))
    diff = p_new - p_old
    dl_old, du_old = p_old - l1, u1 - p_old
    dl_new, du_new = p_new - l2, u2 - p_new
    lo = diff - math.sqrt(max(0.0, dl_new ** 2 - 2 * phi * dl_new * du_old + du_old ** 2))
    hi = diff + math.sqrt(max(0.0, du_new ** 2 - 2 * phi * du_new * dl_old + dl_old ** 2))
    return (max(-1.0, lo), min(1.0, hi))


def compare_rule_sets(trades, rules_old, rules_new, seed: int = 42, n_sims: int = 10000,
                     starting_cash: float = 100000.0, scale_to_account: bool = True,
                     open_trade_dip_pct: float = 0.0) -> dict:
    trades = list(trades) if trades is not None else []
    if not trades:
        return {"error": "No trades supplied"}
    try:
        old = resolve_rule_set(rules_old)
        new = resolve_rule_set(rules_new)
    except (ValueError, KeyError) as e:
        return {"error": str(e)}
    days, dates, undated = _days_indexed(trades)
    if len(days) < 2:
        return {"error": f"Day-level simulation needs at least 2 distinct trading days; found {len(days)}.",
                "n_days": len(days)}

    def scaled(rules):
        acct = float(rules["account_size"])
        s = acct / float(starting_cash) if scale_to_account else 1.0
        return [[(p * s, i) for p, i in day] for day in days], s

    days_old, scale_old = scaled(old)
    days_new, scale_new = scaled(new)
    h_old = int(old.get("max_days") or 60)
    h_new = int(new.get("max_days") or 60)
    horizon = max(h_old, h_new)
    rng = np.random.default_rng(seed)
    draws = rng.integers(0, len(days), size=(int(n_sims), horizon))

    extra_horizons = []
    for rr in (old, new):
        hs = [int(_phase_rules(rr, ph).get("max_days") or 60) for ph in (rr.get("additional_phases") or [])]
        extra_horizons.append(hs)
    extra_draws = []
    for i in range(max((len(h) for h in extra_horizons), default=0)):
        width = max(h[i] for h in extra_horizons if len(h) > i)
        extra_draws.append(np.random.default_rng(int(seed) + i + 2).integers(0, len(days), size=(int(n_sims), width)))

    def run(days_r, h):
        outs = []
        rr = rules_r_current[0]
        additional = rr.get("additional_phases") or []
        for s in range(int(n_sims)):
            seq = [days_r[j] for j in draws[s, :h]]
            if not additional:
                outs.append(replay(seq, rr, open_trade_dip_pct)["outcome"])
                continue
            outcome = _replay_phase(seq, rr, open_trade_dip_pct)["outcome"]
            for i, ph in enumerate(additional):
                if outcome != "pass":
                    break
                pr = _phase_rules(rr, ph)
                width = int(pr.get("max_days") or 60)
                pseq = [days_r[j] for j in extra_draws[i][s, :width]]
                outcome = _replay_phase(pseq, pr, open_trade_dip_pct)["outcome"]
            outs.append(outcome)
        return outs

    rules_r_current = [old]
    out_old = run(days_old, h_old)
    rules_r_current[0] = new
    out_new = run(days_new, h_new)

    po = np.array([o == "pass" for o in out_old])
    pn = np.array([o == "pass" for o in out_new])
    a = int(np.sum(po & pn))
    b = int(np.sum(po & ~pn))
    c = int(np.sum(~po & pn))
    d = int(np.sum(~po & ~pn))
    n = int(n_sims)
    lo, hi = newcombe_paired_ci(a, b, c, d)

    flip_rules: Dict[str, int] = {}
    for i in range(n):
        if po[i] and not pn[i]:
            key = f"new rules: {RULE_TEXT.get(out_new[i], out_new[i])}"
            flip_rules[key] = flip_rules.get(key, 0) + 1
        elif pn[i] and not po[i]:
            key = f"old rules: {RULE_TEXT.get(out_old[i], out_old[i])}"
            flip_rules[key] = flip_rules.get(key, 0) + 1
    top_flip = max(flip_rules, key=lambda k: (flip_rules[k], k)) if flip_rules else None

    # McNemar exact-ish chi-square with continuity correction
    mcnemar_p = None
    if b + c > 0:
        chi = (abs(b - c) - 1) ** 2 / (b + c) if b + c > 0 else 0.0
        mcnemar_p = math.erfc(math.sqrt(max(chi, 0.0) / 2.0))

    # Deterministic replay of the actual chronological sequence (full log, no horizon cap).
    rep_old = replay(days_old, old, open_trade_dip_pct)
    rep_new = replay(days_new, new, open_trade_dip_pct)
    divergence = None
    if rep_old["outcome"] != rep_new["outcome"]:
        # Walk the actual trades in order. Each replay's state is its outcome once it
        # has ended, otherwise "unresolved". The divergence is the first trade at which
        # the two states differ.
        def states(rep):
            st, cur, out = {}, "unresolved", []
            ended = False
            for dn, ti, r in rep["trace"]:
                if not ended:
                    cur = r
                    if r != "unresolved":
                        ended = True
                st[(dn, ti)] = cur
            return st, cur
        so_map, so_final = states(rep_old)
        sn_map, sn_final = states(rep_new)
        order = []
        for dn, day in enumerate(days, start=1):
            for _, ti in day:
                order.append((dn, ti))
        last_o = last_n = "unresolved"
        for dn, ti in order:
            last_o = so_map.get((dn, ti), last_o)
            last_n = sn_map.get((dn, ti), last_n)
            if last_o != last_n:
                if last_n != "unresolved":
                    trig, which = last_n, "new"
                elif last_o != "unresolved":
                    trig, which = last_o, "old"
                else:
                    trig, which = "unresolved", None
                divergence = {
                    "day_number": dn,
                    "date": dates[dn - 1].isoformat(),
                    "trade_index": int(ti + 1),
                    "rule": RULE_TEXT.get(trig, trig),
                    "under": which,
                }
                break

    def brief(r):
        return {"outcome": r["outcome"], "day": r["day"],
                "trade_index": None if r["trade_index"] is None else int(r["trade_index"] + 1),
                "date": dates[r["day"] - 1].isoformat() if r["day"] else None}

    return {
        "status": "OK",
        "seed": int(seed),
        "n_sims": n,
        "common_random_numbers": True,
        "n_source_days": len(days),
        "n_undated_trades": undated,
        "old": {"label": old.get("label"), "pass_prob_pct": round(float(po.mean()) * 100, 2),
                 "horizon_days": h_old, "pnl_scale": round(scale_old, 6)},
        "new": {"label": new.get("label"), "pass_prob_pct": round(float(pn.mean()) * 100, 2),
                 "horizon_days": h_new, "pnl_scale": round(scale_new, 6)},
        "difference_points": round((float(pn.mean()) - float(po.mean())) * 100, 2),
        "difference_ci95_points": [round(lo * 100, 2), round(hi * 100, 2)],
        "ci_method": "Newcombe (1998) method 10 for paired proportions",
        "paired_counts": {"pass_both": a, "old_pass_new_fail": b, "old_fail_new_pass": c, "fail_both": d},
        "flip_pass_to_fail_pct": round(b / n * 100, 2),
        "flip_fail_to_pass_pct": round(c / n * 100, 2),
        "flip_causes": flip_rules,
        "most_common_flip_cause": top_flip,
        "mcnemar_p_value": mcnemar_p,
        "actual_sequence": {
            "old": brief(rep_old),
            "new": brief(rep_new),
            "diverges": divergence is not None,
            "divergence": divergence,
            "note": "Replays the supplied days in recorded order once; the full log is used without a horizon cap.",
        },
    }
