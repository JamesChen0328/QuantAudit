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

    # Step 0: data sufficiency
    insufficient = n < 30 or mintrl is None or n < mintrl
    if insufficient:
        if mintrl is None:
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

    # Luck test (DSR)
    dsr = ov.get("dsr_pct")
    trials = ov.get("n_trials_assumed", 20)
    if dsr is not None:
        x = _pct(dsr)
        if dsr >= 80.0:
            level = "higher"
            text = (
                f"These results are unlikely to be explained by luck alone, after allowing for {trials} "
                f"strategy versions tried (DSR {x}%)."
            )
        elif dsr >= 50.0:
            level = "moderate"
            text = f"Some evidence beyond luck, but not conclusive. Luck remains a reasonable explanation (DSR {x}%)."
        else:
            level = "lower"
            text = (
                f"These results are consistent with luck. A random strategy tried {trials} times could "
                f"plausibly produce them (DSR {x}%)."
            )
        out.append({"section": "luck_test", "level": level, "text": text,
                    "value": {"dsr_pct": dsr, "n_trials": trials}})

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
                unres_txt = (f"{_pct(unres)}% neither reached the target nor broke a rule within "
                             f"{horizon} simulated trading days. ")
            text = (
                f"In {sims} simulated replays of your past trades under {firm} rules, {p}% reached the "
                f"profit target before breaking a rule (range {lo}–{hi}%). {fail_txt} {unres_txt}"
                "This is a simulation of past trades, not a forecast."
            )
            out.append({"section": "prop_firm", "level": key, "text": text,
                        "value": {"preset": key, "pass_prob_pct": sim["pass_prob_pct"],
                                  "ci95_pct": ci, "n_sims": sims}})

    out.append({"section": "footer", "level": "fixed", "text": FOOTER, "value": None})
    return out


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
