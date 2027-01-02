"""Plain-English verdicts for an audit (statistical description of past trades only).

"""

from __future__ import annotations

import math
from typing import List, Optional

FOOTER = (
    "Statistical diagnostics of the trades you supplied. Not investment advice or a "
    "recommendation. Past results do not predict future results."
)

BANNED_WORDS = (
    "real edge", "profitable", "proven", "safe", "guaranteed", "will pass",
    "go live", "buy", "sell", "invest", "recommend",
)


def _num(x, digits=2) -> str:
    return f"{float(x):.{digits}f}"


def _pct(x) -> str:
    return f"{float(x):.2f}".rstrip("0").rstrip(".") if x is not None else "n/a"


def plain_english_verdicts(audit: dict, contract_size_known: Optional[bool] = None) -> List[dict]:
    """Return a list of {section, level, text, value} plus the fixed footer.

    contract_size_known: when False, the cost sentence is shown in dollars per side.
    When None, audit.get("contract_size_known") is used, defaulting to True.
    """
    out: List[dict] = []
    ov = audit.get("overfitting") or {}
    n = int(ov.get("n_trades") or 0)
    mintrl = ov.get("min_trl_trades")

    # Step 0: data sufficiency (with approved trade-count minimums: <5 no report, 5-9 descriptive only, 10-29 provisional)
    insufficient = n < 30 or mintrl is None or n < mintrl
    if insufficient:
        if n < 5:
            need_rep = 5 - n
            text = (
                f"Not enough trades to judge yet. Found {n} closed trades; at least {need_rep} more "
                "are needed to generate a report, and at least 10 for statistical tests."
            )
            value = {
                "n_trades": n,
                "min_trl_trades": None if mintrl is None else int(mintrl),
                "trades_needed_for_report": need_rep,
                "trades_needed_for_stats": 10 - n,
            }
        elif n < 10:
            need_stats = 10 - n
            text = (
                f"Not enough trades to judge yet. Descriptive summary only for {n} trades; "
                f"at least {need_stats} more are needed for statistical tests. Treat everything below as provisional."
            )
            value = {
                "n_trades": n,
                "min_trl_trades": None if mintrl is None else int(mintrl),
                "trades_needed_for_stats": need_stats,
            }
        elif mintrl is None:
            text = (
                "Not enough trades to judge yet. The minimum track record length is undefined "
                "because the per-trade Sharpe does not exceed the benchmark. Treat everything below as provisional."
            )
            value = {"n_trades": n, "min_trl_trades": None}
        else:
            more = max(int(mintrl) - n, 0)
            text = (
                f"Not enough trades to judge yet. About {more} more trades would be needed for this "
                "test to be meaningful. Treat everything below as provisional."
            )
            value = {"n_trades": n, "min_trl_trades": int(mintrl), "more_trades_needed": more}
        out.append({"section": "data_sufficiency", "level": "insufficient", "text": text, "value": value})

    # Luck test (DSR), respecting the active verdict configuration
    dsr = ov.get("dsr_pct")
    trials = ov.get("n_trials_assumed", 20)
    ev = audit.get("evidence") or {}
    use_proposed = bool(ev.get("use_proposed_thresholds", False))
    if dsr is None and n > 0:
        out.append({
            "section": "luck_test",
            "level": "unavailable",
            "text": (
                f"Deflated Sharpe Ratio is unavailable (assuming N={trials} strategy versions tried): "
                "needs at least 10 closed trades with non-zero return variance."
            ),
            "value": {"dsr_pct": None, "n_trials": trials},
        })
    elif dsr is not None:
        x = _pct(min(float(dsr), 99.99))
        if use_proposed:
            if dsr >= 95.0:
                level = "higher"
                text = (
                    f"These results are unlikely to be explained by luck alone, after allowing for {trials} "
                    f"strategy versions tried (DSR {x}%)."
                )
            elif dsr >= 90.0:
                level = "moderate"
                text = (
                    f"Limited evidence beyond luck; still inconclusive after allowing for {trials} "
                    f"strategy versions tried (DSR {x}%)."
                )
            elif dsr >= 50.0:
                level = "moderate"
                text = (
                    f"Inconclusive: luck could still explain these results after allowing for {trials} "
                    f"strategy versions tried (DSR {x}%)."
                )
            else:
                level = "lower"
                text = (
                    f"These results are consistent with luck. A random strategy tried {trials} times could "
                    f"plausibly produce them (DSR {x}%)."
                )
        else:
            if dsr >= 80.0:
                level = "higher"
                text = (
                    f"These results are unlikely to be explained by luck alone, after allowing for {trials} "
                    f"strategy versions tried (DSR {x}%)."
                )
            elif dsr >= 50.0:
                level = "moderate"
                text = (
                    f"Some evidence beyond luck, but not conclusive. Luck remains a reasonable explanation "
                    f"after allowing for {trials} strategy versions tried (DSR {x}%)."
                )
            else:
                level = "lower"
                text = (
                    f"These results are consistent with luck. A random strategy tried {trials} times could "
                    f"plausibly produce them (DSR {x}%)."
                )
        luck_value = {"dsr_pct": dsr, "n_trials": trials}
        tier = ev.get("some_evidence")
        if tier:
            level = "moderate"
            text = f"{tier['label']}. {tier['text']}"
            luck_value["some_evidence"] = dict(tier)
        elif 80.0 <= dsr < 95.0 and (
            ev.get("config_name") == "default_95_80"
            or (ov.get("verdict_rules") or {}).get("dsr_some_evidence") is not None
        ):
            level = "moderate"
            text = (
                f"Inconclusive: some evidence beyond luck after allowing for {trials} "
                f"strategy versions tried (DSR {x}%), but the trade-count or later-trade requirements are not met."
            )
        out.append({"section": "luck_test", "level": level, "text": text,
                    "value": luck_value})

    # Overfitting (PBO) only when available
    pbo = _extract_pbo(audit)
    if pbo is not None:
        x = _pct(pbo)
        if pbo < 25.0:
            level = "low"
            text = f"Low sign of overfitting. The best version in testing also tended to hold up on unseen data (PBO {x}%)."
        elif pbo < 50.0:
            level = "moderate"
            text = f"Moderate sign of overfitting. The best version in testing often slipped on unseen data (PBO {x}%)."
        else:
            level = "high"
            text = f"High sign of overfitting. The best version in testing usually did worse than average on unseen data (PBO {x}%)."
        out.append({"section": "overfitting_pbo", "level": level, "text": text, "value": {"pbo_pct": pbo}})

    # Cost sensitivity
    slip = audit.get("slippage") or {}
    known = contract_size_known
    if known is None:
        known = audit.get("contract_size_known", True)
    if not known:
        net = ov.get("net_pnl")
        per_side = (float(net) / (2.0 * n)) if net is not None and n > 0 and net > 0 else 0.0
        x = f"{per_side:.2f}"
        out.append({
            "section": "cost_sensitivity", "level": "dollars_per_side",
            "text": f"Shown in dollars per trade: results turn negative at ${x} of cost per side.",
            "value": {"breakeven_usd_per_side": round(per_side, 2)},
        })
    elif slip.get("breakeven_slippage_bps_per_side") is not None:
        b = float(slip["breakeven_slippage_bps_per_side"])
        x = _pct(b)
        if b >= 10.0:
            level = "higher"
            text = f"Results stay positive under fairly high trading costs (break-even {x} bps per side)."
        elif b >= 3.0:
            level = "moderate"
            text = f"Results are sensitive to trading costs. They turn negative at {x} bps per side."
        else:
            level = "lower"
            text = f"Results depend on near-zero costs. They turn negative at just {x} bps per side."
        out.append({"section": "cost_sensitivity", "level": level, "text": text,
                    "value": {"breakeven_slippage_bps_per_side": b}})

    # Prop-firm challenge
    props = audit.get("prop_firm_daily") or {}
    if isinstance(props, dict):
        for key, sim in props.items():
            if not isinstance(sim, dict) or sim.get("error") or sim.get("pass_prob_pct") is None:
                continue
            sims = sim.get("n_sims")
            firm = sim.get("label") or sim.get("firm") or key
            p = _pct(sim["pass_prob_pct"])
            ci = sim.get("pass_prob_ci95_pct") or [None, None]
            lo, hi = _pct(ci[0]), _pct(ci[1])
            rule = sim.get("most_common_failure_label")
            day = (sim.get("median_day_of_failure_by_rule") or {}).get(sim.get("most_common_failure"))
            if rule and day is not None:
                fail_txt = f"The most common failure was {rule}, around day {_pct(day)}."
            else:
                fail_txt = "No simulated replay broke a loss rule."
            unres = sim.get("unresolved_pct")
            horizon = (sim.get("rules") or {}).get("max_days")
            unres_txt = ""
            if unres is not None and unres > 0:
                multi_phase = len(sim.get("phases") or []) > 1 or bool((sim.get("rules") or {}).get("additional_phases"))
                per_phase = " per phase" if multi_phase else ""
                unres_txt = (f"{_pct(unres)}% neither reached the target nor broke a rule within "
                             f"{horizon} simulated trading days{per_phase}. ")
            text = (
                f"In {sims} simulated replays of your past trades under {firm} rules, {p}% reached the "
                f"profit target before breaking a rule (range {lo}–{hi}%). {fail_txt} {unres_txt}"
                "This is a simulation of past trades, not a forecast."
            )
            out.append({"section": "prop_firm", "level": key, "text": text,
                        "value": {"preset": key, "pass_prob_pct": sim["pass_prob_pct"],
                                  "unresolved_pct": unres, "ci95_pct": ci, "n_sims": sims}})

    out.extend(_stability_sentences(audit))
    out.extend(_runs_sentences(audit))
    out.extend(_live_sentences(audit))
    out.extend(_robustness_sentences(audit))
    out.extend(_rule_comparison_sentences(audit))

    if ov.get("account_depleted"):
        out.append({
            "section": "account_depletion",
            "level": "depleted",
            "text": (
                "The account balance reached zero or below at least once in this trade log. "
                "Check that the starting balance entered is correct. "
                "Maximum drawdown is reported as 100%, and ratios of return to drawdown are unavailable. "
                "This does not by itself indicate overfitting, and the overfit verdict is unchanged."
            ),
            "value": {"account_depleted": True, "max_drawdown_pct": ov.get("max_drawdown_pct")},
        })
    if "sortino_annualized" in ov and ov["sortino_annualized"] is None and n > 0:
        out.append({
            "section": "sortino",
            "level": "unavailable",
            "text": "Sortino is undefined because the downside deviation of the trades is zero.",
            "value": {"sortino_annualized": None},
        })

    out.append({"section": "footer", "level": "fixed", "text": FOOTER, "value": None})
    return out


def _p(x) -> str:
    v = float(x)
    return "< 0.001" if v < 0.001 else f"{v:.3f}"


def _p_clause(x) -> str:
    v = float(x)
    return "p < 0.001" if v < 0.001 else f"p = {v:.3f}"


def _detect(p) -> str:
    return "statistically detectable" if float(p) < 0.05 else "not detectable"


def _stability_sentences(audit: dict) -> List[dict]:
    st = audit.get("stability") or {}
    out: List[dict] = []
    h = st.get("halves") or {}
    if h.get("status") == "OK" and h.get("welch_p_value") is not None:
        o, nw = h["older"], h["newer"]
        p = h["welch_p_value"]
        so = "n/a" if o.get("sharpe_per_trade") is None else f"{o['sharpe_per_trade']:.3f}"
        sn = "n/a" if nw.get("sharpe_per_trade") is None else f"{nw['sharpe_per_trade']:.3f}"
        side = "above zero" if h.get("newer_half_above_zero") else "at or below zero"
        text = (
            f"Comparing the older and newer halves of the log, the difference in average return per trade is "
            f"{_detect(p)} (Welch {_p_clause(p)}). Per-trade Sharpe was {so} in the older half and {sn} in the newer half, "
            f"and the newer half finished {side} on its own."
        )
        out.append({"section": "edge_decay", "level": _detect(p).replace(" ", "_"), "text": text,
                    "value": {"welch_p_value": p, "newer_half_above_zero": h.get("newer_half_above_zero"),
                              "sharpe_change_pct": h.get("sharpe_change_pct"),
                              "change_test": h.get("change_test"),
                              "change_p_value": h.get("change_p_value"),
                              "change_detectable": h.get("change_detectable", False),
                              "plain_summary": h.get("plain_summary")}})
    c = st.get("cusum") or {}
    if c.get("status") == "OK":
        if c.get("alarm"):
            direction = "downward" if c.get("direction") == "downward" else "upward"
            text = (f"The drift check (CUSUM) flagged a {direction} shift in per-trade results at trade "
                    f"{c.get('alarm_trade_index')} ({c.get('alarm_date')}).")
            level = "flagged"
        else:
            text = "The drift check (CUSUM) did not flag a shift in per-trade results after the first half of the log."
            level = "not_flagged"
        out.append({"section": "drift_cusum", "level": level, "text": text,
                    "value": {"alarm": c.get("alarm"), "trade_index": c.get("alarm_trade_index"),
                              "date": c.get("alarm_date")}})
    return out


def _runs_sentences(audit: dict) -> List[dict]:
    r = audit.get("runs_test") or {}
    if r.get("status") != "OK":
        return []
    p = r["p_value_two_sided"]
    sp = r.get("losing_streak_probability")
    streak_txt = ""
    if sp is not None:
        streak_txt = (f" The longest losing streak was {r['longest_losing_streak']} trades; with this win/loss mix, "
                      f"a streak at least that long appears in {_pct(sp * 100.0)}% of random orderings of the same length.")
    dep = ("a statistically detectable departure" if float(p) < 0.05 else "no statistically detectable departure")
    text = (f"The order of wins and losses showed {dep} from a random sequence "
            f"({r['runs']} runs, {r['expected_runs']:.1f} expected, {_p_clause(p)})." + streak_txt)
    return [{"section": "runs_test", "level": _detect(p).replace(" ", "_"), "text": text,
             "value": {"runs": r["runs"], "p_value": p, "longest_losing_streak": r["longest_losing_streak"],
                       "losing_streak_probability": sp}}]


def _live_sentences(audit: dict) -> List[dict]:
    lv = audit.get("live_comparison") or {}
    if lv.get("status") != "OK":
        return []
    pw, pk = lv.get("welch_p_value"), lv.get("ks_p_value")
    parts = []
    if pw is not None:
        parts.append(f"the difference in average return per trade is {_detect(pw)} (Welch {_p_clause(pw)})")
    if pk is not None:
        parts.append(f"the difference between their distributions is {_detect(pk)} (KS {_p_clause(pk)})")
    sb, sl = lv.get("sharpe_per_trade_backtest"), lv.get("sharpe_per_trade_live")
    ci = lv.get("sharpe_difference_ci95")
    sr_txt = ""
    if sb is not None and sl is not None and ci:
        sr_txt = (f" Per-trade Sharpe was {sl:.3f} live and {sb:.3f} in the backtest "
                  f"(bootstrap 95% range for the difference {ci[0]:.3f} to {ci[1]:.3f}).")
    pb = lv.get("prob_live_mean_or_worse")
    pb_txt = ""
    if pb is not None:
        pb_txt = (f" If live trades behaved like the backtest, an average live result this low or lower "
                  f"would occur in about {_pct(pb * 100.0)}% of cases.")
    text = ("Comparing the live log with the backtest log, " + "; ".join(parts) + "." + sr_txt + pb_txt
            + " This describes the supplied past trades only.")
    level = "statistically_detectable" if any(x is not None and x < 0.05 for x in (pw, pk)) else "not_detectable"
    return [{"section": "live_comparison", "level": level, "text": text,
             "value": {"welch_p_value": pw, "ks_p_value": pk, "prob_live_mean_or_worse": pb}}]


def _money(x) -> str:
    v = float(x)
    return f"-${abs(v):,.2f}" if v < 0 else f"${v:,.2f}"


def _robustness_sentences(audit: dict) -> List[dict]:
    rb = audit.get("robustness") or {}
    if rb.get("status") != "OK":
        return []
    best = {row["label"]: row for row in rb.get("remove_best") or []}
    row3 = best.get("3")
    brk = rb.get("smallest_k_best_removed_net_le_zero") or {}
    n = rb.get("n_trades")
    parts = []
    if row3 and row3.get("status") == "OK":
        parts.append(f"Removing the best 3 trades leaves net P&L at {_money(row3['net_pnl'])}")
    if brk.get("k") == 0:
        parts.append("net P&L for the full log was already at or below zero")
    elif brk.get("k") is not None:
        parts.append(f"net P&L reached zero or below after removing the best {brk['k']} trades "
                     f"({_pct(brk['pct_of_log'])}% of the {n}-trade log)")
    else:
        parts.append("net P&L stayed above zero after removing the best trades, up to 20% of the log")
    text = "; ".join(parts) + "."
    rd = [x for x in (rb.get("random_drop") or {}).get("results") or [] if x.get("status") == "OK"]
    for x in rd:
        if abs(x["drop_fraction"] - 0.10) < 1e-9:
            text += (f" Dropping 10% of trades at random, net P&L was at or below zero in "
                     f"{_pct(x['prob_net_pnl_le_zero'] * 100.0)}% of resamples.")
    bp = rb.get("by_period") or {}
    if bp.get("status") == "OK" and bp.get("n_periods"):
        unit = "quarters" if bp.get("period_type") == "quarter" else "years"
        above = sum(1 for q in bp["periods"] if q["net_pnl"] > 0)
        text += f" {above} of {bp['n_periods']} calendar {unit} in the log finished above zero."
    cc = rb.get("concentration") or {}
    if cc.get("status") == "OK":
        text += (f" The top 5 trades accounted for {_pct(cc['top5_trades_share'] * 100.0)}% of net P&L, "
                 f"and the best day for {_pct(cc['top_day_share'] * 100.0)}%.")
    text += " This describes the supplied past trades only."
    level = "held_up" if brk.get("k") is None else "depended_on_best_trades"
    return [{"section": "robustness", "level": level, "text": text,
             "value": {"remove_best_3_net_pnl": row3.get("net_pnl") if row3 else None,
                        "smallest_k": brk.get("k")}}]


def _rule_comparison_sentences(audit: dict) -> List[dict]:
    rc = audit.get("rule_comparison") or {}
    if rc.get("status") != "OK":
        return []
    o, nw = rc["old"], rc["new"]
    lo_name = o.get("label") or "the old rules"
    nw_name = nw.get("label") or "the new rules"
    ci = rc.get("difference_ci95_points") or [None, None]
    text = (f"Under {lo_name}, {_pct(o['pass_prob_pct'])}% of simulated replays passed; under {nw_name}, "
            f"{_pct(nw['pass_prob_pct'])}% (difference {_pct(rc['difference_points'])} points, 95% range "
            f"{_pct(ci[0])} to {_pct(ci[1])} points).")
    if rc.get("most_common_flip_cause"):
        text += (f" {_pct(rc['flip_pass_to_fail_pct'])}% of paths passed under the first rule set but not the second, and "
                 f"{_pct(rc['flip_fail_to_pass_pct'])}% did the reverse; the most common cause of a changed outcome was "
                 f"{rc['most_common_flip_cause']}.")
    act = rc.get("actual_sequence") or {}
    ao, an = act.get("old") or {}, act.get("new") or {}
    def word(x):
        return "passed" if x == "pass" else ("did not finish" if x == "unresolved" else "failed")
    text += (f" Replaying your actual sequence of days, the log {word(ao.get('outcome'))} under {lo_name} and "
             f"{word(an.get('outcome'))} under {nw_name}")
    dv = act.get("divergence")
    if dv:
        text += (f"; the outcome changes on {dv['date']} (trade {dv['trade_index']}), when the {dv['rule']} "
                 f"under the {dv['under']} rules decided it.")
    else:
        text += "; the outcome did not change between the two rule sets."
    text += " This is a simulation of past trades, not a forecast."
    return [{"section": "rule_comparison", "level": "changed" if dv else "unchanged", "text": text,
             "value": {"old_pass_prob_pct": o["pass_prob_pct"], "new_pass_prob_pct": nw["pass_prob_pct"],
                        "difference_points": rc["difference_points"], "divergence": dv}}]


def _extract_pbo(audit: dict) -> Optional[float]:
    """PBO in percent, only when a multi-variant PBO result is present."""
    for key in ("pbo", "pbo_cpcv"):
        block = audit.get(key)
        if isinstance(block, dict):
            for k in ("pbo_pct", "pbo"):
                v = block.get(k)
                if isinstance(v, (int, float)) and math.isfinite(v):
                    return float(v) * (100.0 if k == "pbo" and v <= 1.0 else 1.0)
        elif isinstance(block, (int, float)) and math.isfinite(block):
            return float(block) * (100.0 if block <= 1.0 else 1.0)
    return None
