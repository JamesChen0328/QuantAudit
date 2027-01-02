"""Evidence breakdown, configurable verdict rules, one-line summary, and study-grounded confidence.

Reads all thresholds from a single VerdictConfig. Defaults to 95% DSR for the top
verdict and an intermediate tier from 80% to below 95%; the legacy 80% configuration
remains available. Uses the approved trade-count minimums (<5 no report, 5-9 descriptive only,
10-29 provisional, PSR/DSR n/a under 10 or zero variance).

Pure statistical diagnostics of supplied past trades; no signals or advice.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Dict, List, Optional, Tuple


@dataclass(frozen=True)
class VerdictConfig:
    """Single source of truth for verdict thresholds and trade-count tiers."""

    name: str = "current_80_50"
    # DSR cut-offs (as proportions in [0, 1])
    dsr_low_risk: float = 0.80
    dsr_moderate: float = 0.50
    dsr_cautious_high: float = 0.80  # text band upper bound before strong wording
    # Trade-count minimums (approved defaults)
    min_trades_report: int = 5
    min_trades_stats: int = 10
    min_trades_full: int = 30
    # Walk-forward & cross-validation cut-offs
    min_wf_retention: float = 0.50
    require_oos_sharpe_positive: bool = False
    max_cpcv_prob_neg_pct: float = 25.0
    max_pbo_pct: float = 25.0
    # Cost survival cut-off (bps per side)
    min_breakeven_bps: float = 3.0
    # Flag indicating whether strict 95% thresholds (including positive OOS Sharpe) are active
    use_proposed_thresholds: bool = False
    # Lower bound of the optional intermediate tier; None disables it
    dsr_some_evidence: Optional[float] = None


SOME_EVIDENCE = "Some evidence, more trades needed"

LEGACY_VERDICT_CONFIG = VerdictConfig()

DEFAULT_VERDICT_CONFIG = VerdictConfig(
    name="default_95_80",
    dsr_low_risk=0.95,
    dsr_moderate=0.50,
    dsr_cautious_high=0.95,
    min_wf_retention=0.50,
    require_oos_sharpe_positive=True,
    use_proposed_thresholds=True,
    dsr_some_evidence=0.80,
)

PROPOSED_VERDICT_CONFIG = VerdictConfig(
    name="proposed_90_95",
    dsr_low_risk=0.95,
    dsr_moderate=0.50,
    dsr_cautious_high=0.90,
    min_trades_report=5,
    min_trades_stats=10,
    min_trades_full=30,
    min_wf_retention=0.50,
    require_oos_sharpe_positive=True,
    max_cpcv_prob_neg_pct=25.0,
    max_pbo_pct=25.0,
    min_breakeven_bps=3.0,
    use_proposed_thresholds=True,
)


# Empirical false-positive and detection rates from validation/verdict_validation_results.json
# (Part A: M=500 multiple-testing noise selection N=20 with n_trials=20; M=1,000 single-strategy SR=0.20).
_VALIDATION_CONFIDENCE_TABLE = {
    "current_80_50": [
        # (max_n, noise_fp_n20_pct, detection_sr020_pct, label)
        (59, 7.0, 4.4, "Low statistical power at n=30-59"),
        (119, 4.6, 10.3, "Moderate noise control, modest power at n=60-119"),
        (249, 5.4, 25.0, "Moderate noise control and power at n=120-249"),
        (10**9, 1.2, 40.9, "Stronger noise control at n>=250"),
    ],
    "proposed_90_95": [
        (59, 1.0, 0.9, "Strict noise control, very low power at n=30-59"),
        (119, 0.8, 1.5, "Strict noise control, low power at n=60-119"),
        (249, 1.0, 8.0, "Strict noise control, modest power at n=120-249"),
        (10**9, 0.2, 17.9, "Strict noise control, moderate power at n>=250"),
    ],
}


# Derived after the study: legacy 80% top-verdict rate minus 95% top-verdict rate.
_TIER_CONFIDENCE = [
    (59, 6.0, 3.5),
    (119, 3.8, 8.8),
    (249, 4.4, 17.0),
    (499, 1.0, 23.0),
    (10**9, 0.0, 29.2),
]


def build_some_evidence(n: int, dsr_pct: float, trials: int, deflated: Optional[dict]) -> dict:
    """Build the intermediate-tier explanation from MinTRL against the deflated benchmark."""
    d = deflated or {}
    req = d.get("mintrl_trades")
    needed = None
    approx = None
    if d.get("is_infinite"):
        status = "infinite"
        req = None
        more = "The current results do not allow a finite estimate of how many more trades are needed."
    elif req is None or not isinstance(req, (int, float)) or not math.isfinite(float(req)):
        status = "unavailable"
        req = None
        more = "An estimate of the additional trades needed is unavailable; more trades are needed to reassess these results."
    else:
        req = int(req)
        needed = max(req - n, 0)
        if needed == 0:
            status = "already_reached"
            more = "These results are close to 95% DSR; add more trades and reassess."
        elif needed > 1000:
            status = "very_large"
            more = "The current results suggest that a very large number of additional trades (more than 1,000) would be needed."
        else:
            status = "available"
            step = 1 if needed < 10 else (5 if needed < 100 else 10)
            approx = int(math.floor(needed / step + 0.5) * step)
            phrase = "About 1 more trade is needed" if approx == 1 else f"About {approx:,} more trades are needed"
            more = f"{phrase} to reach 95% DSR, if the observed results persist."
    return {
        "key": "some_evidence_more_trades",
        "label": SOME_EVIDENCE,
        "n_trials_assumed": int(trials),
        "dsr_trials_note": f"assuming N={int(trials)} strategy versions tried",
        "benchmark_sharpe": d.get("benchmark_sharpe"),
        "mintrl_trades": req,
        "additional_trades_needed": needed,
        "additional_trades_approx": approx,
        "estimate_status": status,
        "additional_trades_text": more,
        "text": (
            f"DSR is {float(dsr_pct):.2f}% assuming N={int(trials)} strategy versions tried, "
            f"and the last 40% of trades held up. {more}"
        ),
    }


def _verdict_confidence(n_trades: int, overall_state: str, config: VerdictConfig) -> dict:
    result = _base_verdict_confidence(n_trades, overall_state, config)
    if config.dsr_some_evidence is None or result["simulated_noise_fp_rate_pct"] is None:
        return result
    for max_n, noise, detection in _TIER_CONFIDENCE:
        if n_trades <= max_n:
            break
    result["simulated_noise_some_evidence_rate_pct"] = noise
    result["simulated_detection_some_evidence_sr020_pct"] = detection
    if overall_state == SOME_EVIDENCE:
        result["level"] = "low"
    result["note"] += (
        f' The "{SOME_EVIDENCE}" tier, added after the study, accounted for {noise}% '
        f"of the corresponding noise cases and {detection}% of detection cases. "
        "This tier is intermediate evidence, not the top verdict."
    )
    return result


def _later_trades_ok(audit: dict, config: VerdictConfig) -> bool:
    wf = (audit.get("overfitting") or {}).get("walk_forward") or {}
    stored = (audit.get("overfitting") or {}).get("later_trades_meet_requirements")
    if stored is not None and (audit.get("overfitting") or {}).get("verdict_rules") == asdict(config):
        return bool(stored)
    is_sr = float(wf.get("is_sharpe_per_trade") or 0.0)
    oos_sr = float(wf.get("oos_sharpe_per_trade") or 0.0)
    wf_ret = float(wf.get("oos_to_is_retention") or 0.0)
    return is_sr > 0.0 and oos_sr > 0.0 and wf_ret >= config.min_wf_retention


def classify_report_status(n_trades: int, config: VerdictConfig = DEFAULT_VERDICT_CONFIG) -> dict:
    """Return report status tier and how many more trades are needed."""
    n = max(0, int(n_trades))
    if n < config.min_trades_report:
        need = config.min_trades_report - n
        return {
            "report_status": "NO_REPORT",
            "provisional": True,
            "min_trades_required": config.min_trades_report,
            "trades_needed_for_report": need,
            "trades_needed_for_stats": max(0, config.min_trades_stats - n),
            "trades_needed_for_full": max(0, config.min_trades_full - n),
            "message": (
                f"At least {config.min_trades_report} closed trades are needed to generate a report; "
                f"found {n} (need {need} more)."
            ),
        }
    if n < config.min_trades_stats:
        need_stats = config.min_trades_stats - n
        return {
            "report_status": "DESCRIPTIVE_ONLY",
            "provisional": True,
            "min_trades_required": config.min_trades_report,
            "trades_needed_for_report": 0,
            "trades_needed_for_stats": need_stats,
            "trades_needed_for_full": max(0, config.min_trades_full - n),
            "message": (
                f"Descriptive summary only: found {n} trades; at least {config.min_trades_stats} "
                f"trades are needed for statistical tests (need {need_stats} more)."
            ),
        }
    if n < config.min_trades_full:
        need_full = config.min_trades_full - n
        return {
            "report_status": "PROVISIONAL",
            "provisional": True,
            "min_trades_required": config.min_trades_report,
            "trades_needed_for_report": 0,
            "trades_needed_for_stats": 0,
            "trades_needed_for_full": need_full,
            "message": (
                f"Provisional results: found {n} trades; at least {config.min_trades_full} "
                f"trades are needed for a full verdict (need {need_full} more)."
            ),
        }
    return {
        "report_status": "FULL",
        "provisional": False,
        "min_trades_required": config.min_trades_report,
        "trades_needed_for_report": 0,
        "trades_needed_for_stats": 0,
        "trades_needed_for_full": 0,
        "message": "",
    }


def _base_verdict_confidence(n_trades: int, overall_state: str, config: VerdictConfig) -> dict:
    """Empirical confidence context grounded in validation/verdict_validation_results.json."""
    if n_trades < config.min_trades_stats or overall_state in ("NO REPORT", "DESCRIPTIVE ONLY", "INSUFFICIENT DATA"):
        return {
            "level": "unavailable",
            "basis": "validation/verdict_validation_results.json",
            "simulated_noise_fp_rate_pct": None,
            "simulated_detection_sr020_pct": None,
            "note": (
                f"Fewer than {config.min_trades_stats} trades or zero return variance; "
                "statistical verdict confidence cannot be estimated."
            ),
        }
    if n_trades < config.min_trades_full:
        return {
            "level": "low",
            "basis": "validation/verdict_validation_results.json",
            "simulated_noise_fp_rate_pct": None,
            "simulated_detection_sr020_pct": None,
            "note": (
                f"Provisional sample ({n_trades} trades, under {config.min_trades_full}). "
                "Small samples have wide sampling error and low detection power."
            ),
        }
    key = "proposed_90_95" if config.use_proposed_thresholds else "current_80_50"
    rows = _VALIDATION_CONFIDENCE_TABLE[key]
    fp, det, band_note = rows[-1][1], rows[-1][2], rows[-1][3]
    for max_n, r_fp, r_det, r_note in rows:
        if n_trades <= max_n:
            fp, det, band_note = r_fp, r_det, r_note
            break
    if n_trades >= 250:
        level = "higher"
    elif n_trades >= 120:
        level = "moderate"
    else:
        level = "low"
    return {
        "level": level,
        "basis": "validation/verdict_validation_results.json",
        "simulated_noise_fp_rate_pct": fp,
        "simulated_detection_sr020_pct": det,
        "note": (
            f"{band_note}. In the seeded validation study (best of 20 pure-noise strategies, "
            f"assuming N=20), LOW OVERFIT RISK false positives were {fp}% and detection at "
            f"true per-trade Sharpe 0.20 was {det}%. Simulation context only, not a forecast."
        ),
    }


def _evaluate_overall_state(audit: dict, config: VerdictConfig) -> str:
    ov = audit.get("overfitting") or {}
    # Reuse the engine's decision, which classified unrounded values under the same rules.
    if config.dsr_some_evidence is not None and ov.get("verdict_rules") == asdict(config) and ov.get("verdict"):
        return str(ov["verdict"])
    n = int(ov.get("n_trades") or 0)
    if n < config.min_trades_report:
        return "NO REPORT"
    if n < config.min_trades_stats:
        return "DESCRIPTIVE ONLY"
    dsr_pct = ov.get("dsr_pct")
    if dsr_pct is None or not math.isfinite(float(dsr_pct)):
        return "INSUFFICIENT DATA"

    dsr = float(dsr_pct) / 100.0
    wf = ov.get("walk_forward") or {}
    is_sr = float(wf.get("is_sharpe_per_trade") or 0.0)
    oos_sr = float(wf.get("oos_sharpe_per_trade") or 0.0)
    wf_ret = float(wf.get("oos_to_is_retention") or 0.0)
    cpcv = ov.get("cpcv_stability") or {}
    cpcv_ok = (cpcv.get("status") != "OK") or (
        float(cpcv.get("prob_oos_negative_pct", 0.0)) <= config.max_cpcv_prob_neg_pct
    )

    oos_ok = (oos_sr > 0.0) if config.require_oos_sharpe_positive else True
    wf_ok = (wf_ret >= config.min_wf_retention) or (not config.use_proposed_thresholds and n < 15)
    # Guard against misleading positive retention when both IS and OOS Sharpe are negative
    if config.require_oos_sharpe_positive and is_sr <= 0.0:
        wf_ok = False

    if dsr >= config.dsr_low_risk and n >= config.min_trades_full and wf_ok and oos_ok and cpcv_ok:
        return "LOW OVERFIT RISK"
    if (config.dsr_some_evidence is not None and config.dsr_some_evidence <= dsr
            and n >= config.min_trades_full and wf_ok and oos_ok and cpcv_ok):
        return SOME_EVIDENCE
    if dsr >= config.dsr_moderate:
        return "MODERATE / UNDER-SAMPLED"
    return "HIGH OVERFIT RISK"


def _effective_trials(ov: dict) -> int:
    dt = ov.get("dsr_trials") or {}
    return int(dt.get("n_trials") or ov.get("n_trials_assumed") or 20)


def _some_evidence_for_audit(audit: dict) -> dict:
    ov = audit.get("overfitting") or {}
    n = int(ov.get("n_trades") or 0)
    suff = audit.get("sample_sufficiency") or {}
    if isinstance(suff.get("vs_deflated"), dict):
        return build_some_evidence(n, float(ov["dsr_pct"]), _effective_trials(ov), suff["vs_deflated"])
    if ov.get("some_evidence"):
        return dict(ov["some_evidence"])
    return build_some_evidence(n, float(ov["dsr_pct"]), _effective_trials(ov), None)


def _build_one_line_summary(
    audit: dict,
    overall_state: str,
    checks: List[dict],
    status_info: dict,
    config: VerdictConfig,
) -> dict:
    """Generate the one-line summary directly from the evidence breakdown."""
    ov = audit.get("overfitting") or {}
    n = int(ov.get("n_trades") or 0)
    net_pnl = float(ov.get("net_pnl") or 0.0)
    dsr_pct = ov.get("dsr_pct")
    depleted = bool(ov.get("account_depleted"))
    by_id = {c["id"]: c for c in checks}

    # Priority 1: too few trades (< 10)
    if n < config.min_trades_report:
        need = status_info["trades_needed_for_report"]
        return {
            "key": "too_few_trades_no_report",
            "text": f"Too few trades to judge. Found {n}; need at least {need} more to generate a report.",
            "note": "",
        }
    if n < config.min_trades_stats:
        return {
            "key": "too_few_trades_descriptive",
            "text": "Too few trades to judge. Add more history.",
            "note": status_info["message"],
        }

    # Priority 2 & 3: net loss or breakeven
    if net_pnl < -1e-9:
        note = "The account balance reached zero or below in this log." if depleted else ""
        return {
            "key": "net_loss",
            "text": "These trades lost money overall.",
            "note": note,
        }
    if abs(net_pnl) <= 1e-9:
        return {
            "key": "breakeven",
            "text": "These trades broke even overall.",
            "note": "",
        }

    # Priority 4: DSR unavailable (zero variance)
    if dsr_pct is None:
        return {
            "key": "dsr_unavailable",
            "text": "These returns are too similar to estimate how strong the results are.",
            "note": "",
        }

    provisional_suffix = " This result is provisional." if n < config.min_trades_full else ""

    # Priority 5: LOW OVERFIT RISK
    if overall_state == "LOW OVERFIT RISK":
        stab = audit.get("stability") or {}
        cusum = stab.get("cusum") or {}
        note = ""
        if cusum.get("status") == "OK" and cusum.get("alarm") and cusum.get("direction") == "downward":
            note = f"A possible downward shift was flagged at trade {cusum.get('alarm_trade_index')}."
        return {
            "key": "low_overfit_risk",
            "text": "Holds up so far: results look stronger than luck and the last 40% of trades held up.",
            "note": note,
        }

    if overall_state == SOME_EVIDENCE:
        tier = _some_evidence_for_audit(audit)
        cusum = (audit.get("stability") or {}).get("cusum") or {}
        note = ""
        if cusum.get("status") == "OK" and cusum.get("alarm") and cusum.get("direction") == "downward":
            note = f"A possible downward shift was flagged at trade {cusum.get('alarm_trade_index')}."
        return {
            "key": "some_evidence_more_trades",
            "text": (
                f"{SOME_EVIDENCE}: the last 40% of trades held up "
                f"(DSR {float(dsr_pct):.2f}%, {tier['dsr_trials_note']}). "
                f"{tier['additional_trades_text']}"
            ),
            "note": note,
        }

    # Priority 6-9: MODERATE / UNDER-SAMPLED
    if overall_state == "MODERATE / UNDER-SAMPLED":
        wf_chk = by_id.get("walk_forward") or {}
        suff_chk = by_id.get("sample_sufficiency") or {}
        cv_chk = by_id.get("cross_validation") or {}

        tier_fallback = (
            config.dsr_some_evidence is not None
            and n >= config.min_trades_full
            and float(dsr_pct) >= config.dsr_some_evidence * 100.0
        )
        if tier_fallback and not _later_trades_ok(audit, config):
            return {
                "key": "moderate_later_weaker",
                "text": "Inconclusive: the last 40% of trades fell short of the earlier results." + provisional_suffix,
                "note": "",
            }
        cv = ov.get("cpcv_stability") or {}
        if tier_fallback and cv.get("status") == "OK" and float(cv.get("prob_oos_negative_pct", 0.0)) > config.max_cpcv_prob_neg_pct:
            return {
                "key": "moderate_split_variation",
                "text": "Inconclusive: results varied across different splits of these trades." + provisional_suffix,
                "note": "",
            }
        if wf_chk.get("status") == "weakens":
            return {
                "key": "moderate_later_weaker",
                "text": "Inconclusive: the last 40% of trades fell short of the earlier results." + provisional_suffix,
                "note": "",
            }
        if n < config.min_trades_full or (
            float(dsr_pct) / 100.0 >= config.dsr_low_risk and suff_chk.get("status") == "weakens"
        ):
            return {
                "key": "moderate_short_history",
                "text": "Inconclusive: the trade history is too short to be confident." + provisional_suffix,
                "note": "",
            }
        if cv_chk.get("status") == "weakens":
            return {
                "key": "moderate_split_variation",
                "text": "Inconclusive: results varied across different splits of these trades." + provisional_suffix,
                "note": "",
            }
        return {
            "key": "moderate_luck",
            "text": "Inconclusive: luck could still explain these results." + provisional_suffix,
            "note": "",
        }

    # Priority 10: HIGH OVERFIT RISK with positive net P&L
    return {
        "key": "high_overfit_risk",
        "text": "Weak evidence: these results aren't distinguishable from luck." + provisional_suffix,
        "note": "",
    }


def compute_evidence_breakdown(
    audit: dict,
    config: VerdictConfig = DEFAULT_VERDICT_CONFIG,
) -> dict:
    """Build a transparent, non-double-counted evidence breakdown driving the overall state."""
    ov = audit.get("overfitting") or {}
    n = int(ov.get("n_trades") or 0)
    status_info = classify_report_status(n, config)
    overall_state = _evaluate_overall_state(audit, config)

    checks: List[dict] = []

    # 1. Return significance (grouped: DSR primary + PSR + month-clustered t-stat)
    dsr_pct = ov.get("dsr_pct")
    psr_pct = ov.get("psr_pct")
    trials = int(ov.get("n_trials_assumed") or 20)
    sig = audit.get("significance") or {}
    cl = sig.get("clustered_mean_test") or {}
    cl_t = cl.get("t_stat") if cl.get("status") == "OK" else None
    cl_p = cl.get("p_value_one_sided") if cl.get("status") == "OK" else None
    if dsr_pct is None or n < config.min_trades_stats:
        checks.append({
            "id": "return_significance",
            "group": "Return significance (grouped: DSR, PSR, clustered t-test)",
            "label": f"Deflated Sharpe Ratio (assuming N={trials} trials)",
            "status": "cannot_assess",
            "measured": None,
            "threshold": f">= {config.dsr_low_risk * 100:.0f}% (moderate >= {config.dsr_moderate * 100:.0f}%)",
            "detail": (
                f"Unavailable: needs at least {config.min_trades_stats} trades with non-zero return variance "
                f"(found {n}). PSR and clustered t-test are grouped here so significance is not counted twice."
            ),
            "sub_metrics": {
                "dsr_pct": None,
                "psr_pct": psr_pct,
                "n_trials_assumed": trials,
                "clustered_t_stat": cl_t,
                "clustered_p_one_sided": cl_p,
            },
        })
    else:
        dsr_val = float(dsr_pct)
        if dsr_val >= config.dsr_low_risk * 100.0:
            st = "supports"
            det = (
                f"DSR is {min(dsr_val, 99.99):.2f}% assuming N={trials} strategy versions tried "
                f"(threshold >= {config.dsr_low_risk * 100:.0f}%)."
            )
        else:
            st = "weakens"
            det = (
                f"DSR is {dsr_val:.2f}% assuming N={trials} strategy versions tried, below the "
                f"{config.dsr_low_risk * 100:.0f}% threshold."
            )
        checks.append({
            "id": "return_significance",
            "group": "Return significance (grouped: DSR, PSR, clustered t-test)",
            "label": f"Deflated Sharpe Ratio (assuming N={trials} trials)",
            "status": st,
            "measured": round(dsr_val, 2),
            "threshold": f">= {config.dsr_low_risk * 100:.0f}% (moderate >= {config.dsr_moderate * 100:.0f}%)",
            "detail": det,
            "sub_metrics": {
                "dsr_pct": round(dsr_val, 2),
                "psr_pct": psr_pct,
                "n_trials_assumed": trials,
                "clustered_t_stat": None if cl_t is None else round(float(cl_t), 3),
                "clustered_p_one_sided": None if cl_p is None else round(float(cl_p), 4),
            },
        })

    # 2. Sample sufficiency (n vs min_trades_full and MinTRL vs zero)
    suff = audit.get("sample_sufficiency") or {}
    vs_zero = suff.get("vs_zero") or {}
    mintrl_zero = vs_zero.get("mintrl_trades") if suff else ov.get("min_trl_trades")
    if n < config.min_trades_report:
        checks.append({
            "id": "sample_sufficiency",
            "group": "Sample sufficiency",
            "label": "Trade count vs minimum and MinTRL",
            "status": "weakens",
            "measured": n,
            "threshold": f">= {config.min_trades_full} trades and >= MinTRL",
            "detail": status_info["message"],
            "sub_metrics": {"n_trades": n, "mintrl_vs_zero": mintrl_zero},
        })
    elif n < config.min_trades_full:
        checks.append({
            "id": "sample_sufficiency",
            "group": "Sample sufficiency",
            "label": "Trade count vs minimum and MinTRL",
            "status": "weakens",
            "measured": n,
            "threshold": f">= {config.min_trades_full} trades and >= MinTRL",
            "detail": f"Only {n} trades; at least {config.min_trades_full} are needed for a non-provisional verdict.",
            "sub_metrics": {"n_trades": n, "mintrl_vs_zero": mintrl_zero},
        })
    elif mintrl_zero is None:
        checks.append({
            "id": "sample_sufficiency",
            "group": "Sample sufficiency",
            "label": "Trade count vs minimum and MinTRL",
            "status": "weakens",
            "measured": n,
            "threshold": f">= {config.min_trades_full} trades and >= MinTRL",
            "detail": f"Have {n} trades, but MinTRL against zero is infinite because per-trade Sharpe is not above zero.",
            "sub_metrics": {"n_trades": n, "mintrl_vs_zero": None},
        })
    elif n < int(mintrl_zero):
        need_m = int(mintrl_zero) - n
        checks.append({
            "id": "sample_sufficiency",
            "group": "Sample sufficiency",
            "label": "Trade count vs minimum and MinTRL",
            "status": "weakens",
            "measured": n,
            "threshold": f">= {int(mintrl_zero)} trades (MinTRL at 95%)",
            "detail": f"Have {n} trades; about {need_m} more trades are needed to reach MinTRL ({int(mintrl_zero)}).",
            "sub_metrics": {"n_trades": n, "mintrl_vs_zero": int(mintrl_zero)},
        })
    else:
        checks.append({
            "id": "sample_sufficiency",
            "group": "Sample sufficiency",
            "label": "Trade count vs minimum and MinTRL",
            "status": "supports",
            "measured": n,
            "threshold": f">= {max(config.min_trades_full, int(mintrl_zero))} trades",
            "detail": f"Have {n} trades, meeting both the {config.min_trades_full}-trade minimum and MinTRL ({int(mintrl_zero)}).",
            "sub_metrics": {"n_trades": n, "mintrl_vs_zero": int(mintrl_zero)},
        })

    # 3. Walk-forward chronological split
    wf = ov.get("walk_forward") or {}
    is_n = int(wf.get("is_trades") or 0)
    oos_n = int(wf.get("oos_trades") or 0)
    is_sr = wf.get("is_sharpe_per_trade")
    oos_sr = wf.get("oos_sharpe_per_trade")
    wf_ret = wf.get("oos_to_is_retention")
    if n < config.min_trades_stats or is_n < 2 or oos_n < 2 or is_sr is None or oos_sr is None:
        checks.append({
            "id": "walk_forward",
            "group": "Chronological walk-forward split (60/40)",
            "label": "Later-period Sharpe retention",
            "status": "cannot_assess",
            "measured": None,
            "threshold": f"Retention >= {config.min_wf_retention * 100:.0f}% with positive earlier Sharpe",
            "detail": f"Unavailable: needs at least {config.min_trades_stats} trades with both splits populated.",
            "sub_metrics": {"is_trades": is_n, "oos_trades": oos_n},
        })
    elif float(is_sr) <= 1e-9:
        checks.append({
            "id": "walk_forward",
            "group": "Chronological walk-forward split (60/40)",
            "label": "Later-period Sharpe retention",
            "status": "weakens",
            "measured": round(float(oos_sr), 4),
            "threshold": "Positive earlier and later per-trade Sharpe",
            "detail": (
                f"Earlier 60% per-trade Sharpe was {float(is_sr):.3f} and later 40% was {float(oos_sr):.3f}; "
                "retention percentage is omitted because earlier Sharpe was at or below zero."
            ),
            "sub_metrics": {"is_sharpe_per_trade": is_sr, "oos_sharpe_per_trade": oos_sr, "retention_pct": None},
        })
    else:
        ret_pct = float(wf_ret) * 100.0 if wf_ret is not None else 0.0
        ok = (float(wf_ret) >= config.min_wf_retention) and (float(oos_sr) > 0.0)
        checks.append({
            "id": "walk_forward",
            "group": "Chronological walk-forward split (60/40)",
            "label": "Later-period Sharpe retention",
            "status": "supports" if ok else "weakens",
            "measured": round(ret_pct, 1),
            "threshold": f">= {config.min_wf_retention * 100:.0f}% (and later Sharpe > 0)",
            "detail": (
                f"Per-trade Sharpe moved from {float(is_sr):.3f} (first {is_n} trades) to "
                f"{float(oos_sr):.3f} (last {oos_n} trades), {ret_pct:.1f}% retention. "
                "This 60/40 comparison checks fixed requirements, not statistical significance."
            ),
            "sub_metrics": {
                "is_sharpe_per_trade": is_sr,
                "oos_sharpe_per_trade": oos_sr,
                "retention_pct": round(ret_pct, 1),
            },
        })

    # 4. Purged cross-validation (multi-version PBO if present, else single-strategy CPCV)
    mv = audit.get("multi_version") or {}
    pbo_block = audit.get("pbo") or (mv.get("cscv_pbo") if mv.get("status") == "OK" else None)
    cpcv = ov.get("cpcv_stability") or {}
    if isinstance(pbo_block, dict) and pbo_block.get("pbo_pct") is not None:
        pbo_pct = float(pbo_block["pbo_pct"])
        checks.append({
            "id": "cross_validation",
            "group": "Purged cross-validation (CSCV PBO)",
            "label": "Probability of backtest overfitting (multi-version)",
            "status": "supports" if pbo_pct < config.max_pbo_pct else "weakens",
            "measured": round(pbo_pct, 2),
            "threshold": f"< {config.max_pbo_pct:.0f}%",
            "detail": f"Multi-version CSCV PBO is {pbo_pct:.2f}% (threshold < {config.max_pbo_pct:.0f}%).",
            "sub_metrics": {"pbo_pct": round(pbo_pct, 2), "source": "multi_version_pbo"},
        })
    elif cpcv.get("status") == "OK":
        neg_pct = float(cpcv.get("prob_oos_negative_pct", 0.0))
        checks.append({
            "id": "cross_validation",
            "group": "Purged cross-validation (single-strategy CPCV)",
            "label": "Share of purged OOS splits with negative Sharpe",
            "status": "supports" if neg_pct <= config.max_cpcv_prob_neg_pct else "weakens",
            "measured": round(neg_pct, 2),
            "threshold": f"<= {config.max_cpcv_prob_neg_pct:.0f}%",
            "detail": (
                f"{neg_pct:.2f}% of purged CPCV out-of-sample splits had negative Sharpe "
                f"(threshold <= {config.max_cpcv_prob_neg_pct:.0f}%)."
            ),
            "sub_metrics": {"prob_oos_negative_pct": round(neg_pct, 2), "source": "single_strategy_cpcv"},
        })
    else:
        checks.append({
            "id": "cross_validation",
            "group": "Purged cross-validation",
            "label": "CPCV stability",
            "status": "cannot_assess",
            "measured": None,
            "threshold": f"<= {config.max_cpcv_prob_neg_pct:.0f}% OOS splits negative (needs >= 16 trades)",
            "detail": f"Unavailable: CPCV requires at least 16 trades (found {n}).",
            "sub_metrics": {"source": "unavailable"},
        })

    # 5. Stability across halves & CUSUM drift
    stab = audit.get("stability") or {}
    halves = stab.get("halves") or {}
    cusum = stab.get("cusum") or {}
    if halves.get("status") != "OK":
        checks.append({
            "id": "stability_drift",
            "group": "Stability across halves & drift",
            "label": "Older vs newer half & CUSUM drift",
            "status": "cannot_assess",
            "measured": None,
            "threshold": "Newer half > 0, no downward CUSUM shift, no statistically detectable drop",
            "detail": halves.get("reason") or "Unavailable: needs dated trades with at least 5 in each half.",
            "sub_metrics": {},
        })
    else:
        old_sr = (halves.get("older") or {}).get("sharpe_per_trade")
        new_sr = (halves.get("newer") or {}).get("sharpe_per_trade")
        newer_pos = bool(halves.get("newer_half_above_zero"))
        wp = halves.get("welch_p_value")
        down_alarm = bool(cusum.get("status") == "OK" and cusum.get("alarm") and cusum.get("direction") == "downward")
        det_drop = bool(
            wp is not None and float(wp) < 0.05 and old_sr is not None and new_sr is not None and float(new_sr) < float(old_sr)
        )
        weak = (not newer_pos) or down_alarm or det_drop
        plain = halves.get("plain_summary") or ""
        if down_alarm:
            plain = (plain + f" A separate check flagged a possible decline around trade {cusum.get('alarm_trade_index')}.").strip()
        checks.append({
            "id": "stability_drift",
            "group": "Stability across halves & drift",
            "label": "Older vs newer half & CUSUM drift",
            "status": "weakens" if weak else "supports",
            "measured": None if new_sr is None else round(float(new_sr), 3),
            "threshold": "Newer half > 0 and no downward shift flagged",
            "detail": plain or "Older and newer halves compared without a flagged downward shift.",
            "sub_metrics": {
                "older_sharpe_per_trade": old_sr,
                "newer_sharpe_per_trade": new_sr,
                "sharpe_change_pct": halves.get("sharpe_change_pct"),
                "welch_p_value": wp,
                "change_test": halves.get("change_test"),
                "change_p_value": halves.get("change_p_value"),
                "change_detectable": halves.get("change_detectable", False),
                "cusum_downward_alarm": down_alarm,
            },
        })

    # 6. Profit & time concentration
    rob = audit.get("robustness") or {}
    tc = audit.get("time_concentration") or {}
    net_pnl = float(ov.get("net_pnl") or 0.0)
    if rob.get("status") != "OK" and tc.get("status") != "OK":
        checks.append({
            "id": "concentration",
            "group": "Profit & time concentration",
            "label": "Dependence on best trades and best periods",
            "status": "cannot_assess",
            "measured": None,
            "threshold": "Net P&L survives removing best trades and no unusual time concentration",
            "detail": rob.get("reason") or tc.get("reason") or "Unavailable for this trade log.",
            "sub_metrics": {},
        })
    elif net_pnl <= 0.0:
        checks.append({
            "id": "concentration",
            "group": "Profit & time concentration",
            "label": "Dependence on best trades and best periods",
            "status": "weakens",
            "measured": 0,
            "threshold": "Positive net P&L that survives removing top trades",
            "detail": "No net profit to remove: full-log net P&L is already at or below zero.",
            "sub_metrics": {"k_to_zero": 0, "time_concentration_flagged": False},
        })
    else:
        sk = rob.get("smallest_k_best_removed_net_le_zero") or {}
        k_val = sk.get("k")
        pct_log = sk.get("pct_of_log")
        tc_flagged = bool(tc.get("flagged")) if tc.get("status") == "OK" else False
        trade_fragile = k_val is not None and pct_log is not None and float(pct_log) <= 5.0
        weak = trade_fragile or tc_flagged
        parts = []
        if sk.get("headline"):
            parts.append(sk["headline"] + ".")
        elif k_val is not None:
            parts.append(f"Removing the best {k_val} trade(s) ({float(pct_log):.1f}% of the log) brings net P&L to zero or below.")
        else:
            parts.append("Net P&L stayed above zero after removing up to 20% of the best trades.")
        if tc.get("status") == "OK":
            if tc_flagged:
                parts.append("Time concentration exceeded the 95th percentile permutation baseline.")
            else:
                parts.append("Time concentration was within the permutation baseline for this log.")
        checks.append({
            "id": "concentration",
            "group": "Profit & time concentration",
            "label": "Dependence on best trades and best periods",
            "status": "weakens" if weak else "supports",
            "measured": k_val,
            "threshold": "Survives removing top 5% of trades and within permutation time baseline",
            "detail": " ".join(parts),
            "sub_metrics": {
                "k_to_zero": k_val,
                "pct_of_log": pct_log,
                "time_concentration_flagged": tc_flagged,
            },
        })

    # 7. Cost survival
    slip = audit.get("slippage") or {}
    be = slip.get("breakeven_slippage_bps_per_side")
    if be is None:
        checks.append({
            "id": "cost_survival",
            "group": "Trading cost survival",
            "label": "Break-even slippage (bps per side)",
            "status": "cannot_assess",
            "measured": None,
            "threshold": f">= {config.min_breakeven_bps:.1f} bps per side",
            "detail": "Break-even slippage could not be computed.",
            "sub_metrics": {},
        })
    else:
        be_val = float(be)
        checks.append({
            "id": "cost_survival",
            "group": "Trading cost survival",
            "label": "Break-even slippage (bps per side)",
            "status": "supports" if be_val >= config.min_breakeven_bps else "weakens",
            "measured": round(be_val, 2),
            "threshold": f">= {config.min_breakeven_bps:.1f} bps per side",
            "detail": (
                f"Results remain above zero up to {be_val:.2f} bps per side of extra cost "
                f"(threshold >= {config.min_breakeven_bps:.1f} bps/side)."
            ),
            "sub_metrics": {"breakeven_slippage_bps_per_side": round(be_val, 2)},
        })

    tier = _some_evidence_for_audit(audit) if overall_state == SOME_EVIDENCE else None
    if config.dsr_some_evidence is not None:
        sig_check = next(c for c in checks if c["id"] == "return_significance")
        sig_check["threshold"] = (
            f">= {config.dsr_low_risk * 100:.0f}% "
            f"(some evidence >= {config.dsr_some_evidence * 100:.0f}% and < {config.dsr_low_risk * 100:.0f}%; "
            f"moderate >= {config.dsr_moderate * 100:.0f}%)"
        )
        if tier is not None:
            sig_check["status"] = "weakens"
            sig_check["detail"] = tier["text"]
            trials = tier["n_trials_assumed"]

    assessed = sum(1 for c in checks if c["status"] != "cannot_assess")
    total = len(checks)
    supports_n = sum(1 for c in checks if c["status"] == "supports")
    weakens_n = sum(1 for c in checks if c["status"] == "weakens")

    # Descriptive conditions that would change the state (no advice, no banned words)
    what_changes: List[str] = []
    if overall_state == "NO REPORT":
        what_changes.append(
            f"Supplying at least {status_info['trades_needed_for_report']} more closed trades "
            f"(to reach {config.min_trades_report}) unlocks a descriptive summary, and "
            f"{status_info['trades_needed_for_stats']} more (to reach {config.min_trades_stats}) unlocks statistical checks."
        )
    elif overall_state == "DESCRIPTIVE ONLY":
        what_changes.append(
            f"Adding at least {status_info['trades_needed_for_stats']} more closed trades "
            f"(to reach {config.min_trades_stats}) enables PSR, DSR, and a provisional statistical verdict."
        )
    elif overall_state == "INSUFFICIENT DATA":
        what_changes.append(
            "A log with at least 10 closed trades and non-zero variation in per-trade returns is needed to compute DSR and an overall verdict."
        )
    elif overall_state == SOME_EVIDENCE:
        what_changes.append(
            f"Moving to LOW OVERFIT RISK requires DSR of at least {config.dsr_low_risk * 100:.0f}% "
            f"(currently {float(dsr_pct):.2f}% assuming N={trials} strategy versions tried), "
            f"while still meeting the later-trade and split requirements. {tier['additional_trades_text']}"
        )
        what_changes.append(
            f"State would move to MODERATE / UNDER-SAMPLED if later trades no longer meet the requirements, "
            f"or if DSR fell below {config.dsr_some_evidence * 100:.0f}% and remained at least {config.dsr_moderate * 100:.0f}%; "
            f"below {config.dsr_moderate * 100:.0f}% DSR it would be HIGH OVERFIT RISK."
        )
    elif overall_state == "LOW OVERFIT RISK" and config.dsr_some_evidence is not None:
        what_changes.append(
            f"State would move to {SOME_EVIDENCE} if DSR fell below {config.dsr_low_risk * 100:.0f}% "
            f"and remained at least {config.dsr_some_evidence * 100:.0f}%, while later-trade and split requirements still hold."
        )
        what_changes.append(
            f"State would move to MODERATE / UNDER-SAMPLED if DSR fell below {config.dsr_some_evidence * 100:.0f}% "
            f"and remained at least {config.dsr_moderate * 100:.0f}%, if walk-forward retention fell below "
            f"{config.min_wf_retention * 100:.0f}%, if later-period Sharpe was not positive, or if more than "
            f"{config.max_cpcv_prob_neg_pct:.0f}% of purged CPCV OOS splits turned negative."
        )
        what_changes.append(
            f"State would move to HIGH OVERFIT RISK if DSR fell below {config.dsr_moderate * 100:.0f}%."
        )
    elif overall_state == "LOW OVERFIT RISK":
        what_changes.append(
            f"State would move to MODERATE / UNDER-SAMPLED if DSR fell below {config.dsr_low_risk * 100:.0f}% "
            f"(for example under a higher assumed number of trials), if walk-forward retention fell below "
            f"{config.min_wf_retention * 100:.0f}%, or if more than {config.max_cpcv_prob_neg_pct:.0f}% of purged CPCV OOS splits turned negative."
        )
        what_changes.append(
            f"State would move to HIGH OVERFIT RISK if DSR fell below {config.dsr_moderate * 100:.0f}%."
        )
    elif overall_state == "MODERATE / UNDER-SAMPLED":
        blockers = []
        if dsr_pct is not None and float(dsr_pct) < config.dsr_low_risk * 100.0:
            blockers.append(f"DSR reaching at least {config.dsr_low_risk * 100:.0f}% (currently {float(dsr_pct):.2f}% assuming N={trials})")
        if n < config.min_trades_full:
            blockers.append(f"at least {config.min_trades_full - n} more closed trades to reach {config.min_trades_full}")
        if any(c["id"] == "walk_forward" and c["status"] == "weakens" for c in checks):
            blockers.append(f"walk-forward retention of at least {config.min_wf_retention * 100:.0f}% with positive later-period Sharpe")
        if any(c["id"] == "cross_validation" and c["status"] == "weakens" for c in checks):
            blockers.append(f"purged CPCV negative-split share at or below {config.max_cpcv_prob_neg_pct:.0f}%")
        if blockers:
            what_changes.append("Moving to LOW OVERFIT RISK would require: " + "; ".join(blockers) + ".")
        what_changes.append(
            f"State would move to HIGH OVERFIT RISK if DSR fell below {config.dsr_moderate * 100:.0f}%."
        )
    else:  # HIGH OVERFIT RISK
        what_changes.append(
            f"Moving to MODERATE / UNDER-SAMPLED would require DSR of at least {config.dsr_moderate * 100:.0f}% "
            f"(currently {float(dsr_pct):.2f}% assuming N={trials})."
            if dsr_pct is not None else
            f"Moving to MODERATE / UNDER-SAMPLED would require DSR of at least {config.dsr_moderate * 100:.0f}%."
        )
        what_changes.append(
            f"Moving to LOW OVERFIT RISK would require DSR >= {config.dsr_low_risk * 100:.0f}%, "
            f"at least {config.min_trades_full} trades, walk-forward retention >= {config.min_wf_retention * 100:.0f}%, "
            f"and CPCV negative splits <= {config.max_cpcv_prob_neg_pct:.0f}%."
        )

    one_line = _build_one_line_summary(audit, overall_state, checks, status_info, config)
    confidence = _verdict_confidence(n, overall_state, config)

    return {
        "overall_state": overall_state,
        "some_evidence": tier,
        "config_name": config.name,
        "use_proposed_thresholds": config.use_proposed_thresholds,
        "report_status": status_info["report_status"],
        "provisional": bool(status_info["provisional"] or (mintrl_zero is not None and n < int(mintrl_zero))),
        "trades_needed_for_report": status_info["trades_needed_for_report"],
        "trades_needed_for_stats": status_info["trades_needed_for_stats"],
        "trades_needed_for_full": status_info["trades_needed_for_full"],
        "assessed_count": assessed,
        "total_count": total,
        "supports_count": supports_n,
        "weakens_count": weakens_n,
        "cannot_assess_count": total - assessed,
        "coverage_label": f"based on {assessed} of {total} checks",
        "one_line_summary": one_line,
        "checks": checks,
        "what_would_change_state": what_changes,
        "verdict_confidence": confidence,
    }
