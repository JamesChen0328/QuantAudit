"""Institutional backtest overfitting & statistical validity diagnostics.

Implements:
- Standard performance & distribution moments (Sharpe, Sortino, Calmar, Skewness, Pearson Kurtosis)
- Probabilistic Sharpe Ratio (PSR) — Bailey & Lopez de Prado (2012)
- Deflated Sharpe Ratio (DSR) — Bailey & Lopez de Prado (2014)
- Minimum Track Record Length (MinTRL) — Bailey & Lopez de Prado (2012)
- Walk-Forward In-Sample vs Out-of-Sample Sharpe Decay
- Re-exports PBO / CPCV from `quantaudit.pbo` for backwards compatibility
"""

from __future__ import annotations

import math
from typing import List, Optional

import numpy as np

from .daily import compute_daily_ratios
from .evidence import DEFAULT_VERDICT_CONFIG, SOME_EVIDENCE, VerdictConfig, build_some_evidence, classify_report_status
from dataclasses import asdict
from .frequency import infer_periods_per_year
from .moments import skew_kurtosis as _shared_skew_kurtosis
from .parsers import Trade
from .pbo import (
    _build_purged_embargoed_indices,
    compute_cpcv_stability,
    compute_pbo_cpcv,
)

EULER_MASCHERONI = 0.5772156649015329
DSR_CURVE_TRIALS = (1, 2, 5, 10, 20, 50, 100, 200, 500)


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _norm_ppf(p: float) -> float:
    """Acklam's rational approximation for standard normal inverse CDF."""
    p = min(max(p, 1e-12), 1.0 - 1e-12)
    a = [-3.969683028665376e01, 2.209460984245205e02, -2.759285104469687e02,
         1.383577518672690e02, -3.066479806614716e01, 2.506628277459239e00]
    b = [-5.447609879822406e01, 1.615858368580409e02, -1.556989798598866e02,
         6.680131188771972e01, -1.328068155288572e01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e00,
         -2.549732539343734e00, 4.374664141464968e00, 2.938163982698783e00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e00,
         3.754408661907416e00]
    plow, phigh = 0.02425, 1.0 - 0.02425
    if p < plow:
        q = math.sqrt(-2.0 * math.log(p))
        return (((((c[0]*q + c[1])*q + c[2])*q + c[3])*q + c[4])*q + c[5]) / (
            ((((d[0]*q + d[1])*q + d[2])*q + d[3])*q) + 1.0
        )
    if p <= phigh:
        q = p - 0.5
        r = q * q
        return (((((a[0]*r + a[1])*r + a[2])*r + a[3])*r + a[4])*r + a[5]) * q / (
            (((((b[0]*r + b[1])*r + b[2])*r + b[3])*r + b[4])*r) + 1.0
        )
    q = math.sqrt(-2.0 * math.log(1.0 - p))
    return -(((((c[0]*q + c[1])*q + c[2])*q + c[3])*q + c[4])*q + c[5]) / (
        ((((d[0]*q + d[1])*q + d[2])*q + d[3])*q) + 1.0
    )


def _skew_kurtosis(x: np.ndarray) -> tuple[float, float]:
    """Sample skewness and Pearson kurtosis (normal = 3.0), via the shared helper.

    Undefined moments (constant series or fewer than 2 observations) return the
    normal defaults (0.0, 3.0).
    """
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    return _shared_skew_kurtosis(x)


def probabilistic_sharpe_ratio(
    sr: float, sr_benchmark: float, n_obs: int, skew: float, kurt: float
) -> float:
    """PSR(SR*): Probability true Sharpe exceeds sr_benchmark given non-normal moments."""
    if n_obs <= 2 or not (math.isfinite(sr) and math.isfinite(sr_benchmark)):
        return 0.5
    denom_sq = 1.0 - skew * sr + ((kurt - 1.0) / 4.0) * (sr ** 2)
    denom_sq = max(denom_sq, 1e-9)
    z = ((sr - sr_benchmark) * math.sqrt(n_obs - 1.0)) / math.sqrt(denom_sq)
    return _norm_cdf(z)


def expected_max_sharpe(n_trials: int, sr_std: float = 0.25) -> float:
    """Expected maximum Sharpe under the null across N independent strategy trials."""
    if n_trials <= 1 or sr_std <= 0.0:
        return 0.0
    z1 = _norm_ppf(1.0 - 1.0 / n_trials)
    z2 = _norm_ppf(1.0 - 1.0 / (n_trials * math.e))
    return sr_std * ((1.0 - EULER_MASCHERONI) * z1 + EULER_MASCHERONI * z2)


def min_track_record_length(
    sr: float, sr_benchmark: float, skew: float, kurt: float, alpha: float = 0.05
) -> float:
    """Minimum number of trade observations required for 1-alpha confidence that SR > SR*."""
    if sr <= sr_benchmark + 1e-9:
        return float("inf")
    z_alpha = _norm_ppf(1.0 - alpha)
    moment_factor = max(1.0 - skew * sr + ((kurt - 1.0) / 4.0) * (sr ** 2), 1e-9)
    return 1.0 + moment_factor * ((z_alpha / (sr - sr_benchmark)) ** 2)


def _tier_details(verdict, n, dsr, trials, sr, benchmark, skew, kurt):
    if verdict != SOME_EVIDENCE:
        return None
    raw = min_track_record_length(sr, benchmark, skew, kurt, alpha=0.05)
    finite = math.isfinite(raw)
    return build_some_evidence(
        n, round(dsr * 100.0, 2), trials,
        {
            "benchmark_sharpe": round(float(benchmark), 4),
            "mintrl_trades": int(math.ceil(raw)) if finite else None,
            "is_infinite": not finite,
        },
    )


def compute_overfitting_metrics(
    trades: List[Trade],
    starting_cash: float = 100000.0,
    n_trials: int = 20,
    trades_per_year: Optional[float] = None,
    sr_benchmark_per_trade: float = 0.0,
    sr_std_trials: Optional[float] = None,
    trial_sharpe_variance: Optional[float] = None,
    verdict_config: Optional[VerdictConfig] = None,
) -> dict:
    """Compute core performance, PSR, DSR, MinTRL, walk-forward, and CPCV stability diagnostics."""
    n = len(trades)
    if n == 0:
        return {"error": "No trades supplied", "n_trades": 0}

    pnls = np.array([t.pnl for t in trades], dtype=float)
    pnls = np.nan_to_num(pnls, nan=0.0, posinf=0.0, neginf=0.0)
    equity = starting_cash + np.cumsum(pnls)
    prev_equity = np.concatenate([[starting_cash], equity[:-1]])
    acct_rets = pnls / np.maximum(prev_equity, 1.0)

    mean_r = float(np.mean(acct_rets))
    std_r = float(np.std(acct_rets, ddof=1)) if n > 1 else 0.0
    sr_per_trade = mean_r / std_r if std_r > 1e-12 else 0.0
    freq = infer_periods_per_year(trades, override=trades_per_year)
    periods_per_year = float(freq["periods_per_year"])
    sr_annual = sr_per_trade * math.sqrt(periods_per_year)

    # True downside semi-deviation relative to MAR = 0 across all n observations
    downside_sq = np.minimum(acct_rets, 0.0) ** 2
    down_dev = float(np.sqrt(np.mean(downside_sq)))
    sortino_annual = (mean_r / down_dev) * math.sqrt(periods_per_year) if down_dev > 1e-12 else None
    daily = compute_daily_ratios(trades, starting_cash)

    full_eq = np.concatenate([[starting_cash], equity])
    peaks = np.maximum.accumulate(full_eq)
    dd_pcts = (full_eq - peaks) / np.maximum(peaks, 1.0) * 100.0
    max_dd_pct = min(100.0, abs(float(np.min(dd_pcts))))
    account_depleted = bool(np.any(full_eq <= 0.0))
    if account_depleted:
        max_dd_pct = 100.0
    total_return_pct = ((float(full_eq[-1]) - starting_cash) / max(starting_cash, 1.0)) * 100.0
    calmar = (total_return_pct / max_dd_pct) if max_dd_pct > 1e-9 else 0.0
    if account_depleted:
        # Ratios based on returns after depletion are not meaningful, even if later trades recover the balance.
        calmar = None

    wins = pnls[pnls > 0]
    losses = pnls[pnls < 0]
    win_rate = (len(wins) / n) * 100.0
    gross_profit = float(np.sum(wins))
    gross_loss = abs(float(np.sum(losses)))
    profit_factor = (gross_profit / gross_loss) if gross_loss > 1e-9 else (99.0 if gross_profit > 0 else 0.0)
    expectancy = float(np.mean(pnls))

    cfg = verdict_config or DEFAULT_VERDICT_CONFIG
    status_info = classify_report_status(n, cfg)
    zero_var = bool(n < 2 or std_r <= 1e-12)
    stats_na = bool(n < cfg.min_trades_stats or zero_var)

    skew, kurt = _skew_kurtosis(acct_rets)
    psr = None if stats_na else probabilistic_sharpe_ratio(sr_per_trade, sr_benchmark_per_trade, n, skew, kurt)

    if trial_sharpe_variance is not None:
        var_trials = float(trial_sharpe_variance)
        if not math.isfinite(var_trials) or var_trials < 0:
            raise ValueError("trial_sharpe_variance must be a non-negative finite number")
        sr_std_null = math.sqrt(var_trials)
        var_source = "user_supplied_variance"
    elif sr_std_trials is not None:
        sr_std_null = float(sr_std_trials)
        var_source = "user_supplied_std"
    else:
        sr_std_null = max(1.0 / math.sqrt(max(n, 2)), 0.08)
        var_source = "default"
    n_trials_eff = max(1, int(n_trials))
    sr0_deflated = expected_max_sharpe(n_trials_eff, sr_std=sr_std_null)
    dsr = None if stats_na else probabilistic_sharpe_ratio(sr_per_trade, sr0_deflated, n, skew, kurt)
    dsr_curve = []
    for n_k in DSR_CURVE_TRIALS:
        sr0_k = expected_max_sharpe(n_k, sr_std=sr_std_null)
        dsr_k = None if stats_na else round(probabilistic_sharpe_ratio(sr_per_trade, sr0_k, n, skew, kurt) * 100.0, 2)
        dsr_curve.append({
            "n_trials": int(n_k),
            "sr0": round(sr0_k, 4),
            "dsr_pct": dsr_k,
        })
    mintrl = float("inf") if zero_var else min_track_record_length(sr_per_trade, sr_benchmark_per_trade, skew, kurt, alpha=0.05)

    split = max(2, int(n * 0.6))
    is_rets = acct_rets[:split]
    oos_rets = acct_rets[split:]
    is_sr = (float(np.mean(is_rets)) / float(np.std(is_rets, ddof=1))) if len(is_rets) > 1 and np.std(is_rets, ddof=1) > 1e-12 else 0.0
    oos_sr = (float(np.mean(oos_rets)) / float(np.std(oos_rets, ddof=1))) if len(oos_rets) > 1 and np.std(oos_rets, ddof=1) > 1e-12 else 0.0
    wf_retention = (oos_sr / is_sr) if abs(is_sr) > 1e-9 else 0.0

    cpcv = compute_cpcv_stability(acct_rets)

    cpcv_ok = (cpcv.get("status") != "OK") or (cpcv.get("prob_oos_negative_pct", 0.0) <= cfg.max_cpcv_prob_neg_pct)
    oos_ok = (oos_sr > 0.0) if cfg.require_oos_sharpe_positive else True
    wf_ok = (wf_retention >= cfg.min_wf_retention) or (not cfg.use_proposed_thresholds and n < 15)
    if cfg.require_oos_sharpe_positive and is_sr <= 0.0:
        wf_ok = False
    if n < cfg.min_trades_report:
        verdict = "NO REPORT"
    elif n < cfg.min_trades_stats:
        verdict = "DESCRIPTIVE ONLY"
    elif dsr is None:
        verdict = "INSUFFICIENT DATA"
    elif dsr >= cfg.dsr_low_risk and n >= cfg.min_trades_full and wf_ok and oos_ok and cpcv_ok:
        verdict = "LOW OVERFIT RISK"
    elif (cfg.dsr_some_evidence is not None and dsr >= cfg.dsr_some_evidence
          and n >= cfg.min_trades_full and wf_ok and oos_ok and cpcv_ok):
        verdict = SOME_EVIDENCE
    elif dsr >= cfg.dsr_moderate:
        verdict = "MODERATE / UNDER-SAMPLED"
    else:
        verdict = "HIGH OVERFIT RISK"

    return {
        "n_trades": n,
        "starting_cash": round(starting_cash, 2),
        "ending_equity": round(float(full_eq[-1]), 2),
        "net_pnl": round(float(np.sum(pnls)), 2),
        "total_return_pct": round(total_return_pct, 3),
        "win_rate_pct": round(win_rate, 2),
        "profit_factor": round(profit_factor, 3),
        "expectancy_usd": round(expectancy, 2),
        "max_drawdown_pct": round(max_dd_pct, 3),
        "account_depleted": account_depleted,
        # Total return / max drawdown (not annualised). Annualised Calmar lives in practical.drawdown.
        "return_to_drawdown": None if calmar is None else round(calmar, 3),
        "sharpe_per_trade": round(sr_per_trade, 4),
        "sharpe_annualized": round(sr_annual, 3),
        "sortino_annualized": None if sortino_annual is None else round(sortino_annual, 3),
        "periods_per_year": round(periods_per_year, 4),
        "periods_per_year_source": freq["periods_per_year_source"],
        "periods_per_year_detail": {
            "span_days": freq["span_days"],
            "first_date": freq["first_date"],
            "last_date": freq["last_date"],
            "n_dated_trades": freq["n_dated_trades"],
        },
        "daily": {
            "status": daily["status"],
            "reason": daily["reason"],
            "n_days": daily["n_days"],
            "n_undated_trades": daily["n_undated_trades"],
            "annualization_days": daily["annualization_days"],
            "sharpe_daily": None if daily["sharpe_daily"] is None else round(daily["sharpe_daily"], 3),
            "sortino_daily": None if daily["sortino_daily"] is None else round(daily["sortino_daily"], 3),
        },
        "skewness": round(skew, 3),
        "kurtosis_pearson": round(kurt, 3),
        "kurtosis_non_excess": round(kurt, 3),
        "excess_kurtosis": round(kurt - 3.0, 3),
        "report_status": status_info["report_status"],
        "provisional": status_info["provisional"],
        "trades_needed_for_report": status_info["trades_needed_for_report"],
        "trades_needed_for_stats": status_info["trades_needed_for_stats"],
        "report_status_message": status_info["message"],
        "psr_pct": None if psr is None else round(psr * 100.0, 2),
        "n_trials_assumed": int(n_trials),
        "sr0_deflated_threshold": round(sr0_deflated, 4),
        "dsr_pct": None if dsr is None else round(dsr * 100.0, 2),
        "dsr_trials_note": f"assuming N={n_trials_eff} strategy versions tried",
        "dsr_trials": {
            "n_trials": int(n_trials_eff),
            "trial_sharpe_std": round(sr_std_null, 6),
            "trial_sharpe_variance": round(sr_std_null ** 2, 8),
            "variance_source": var_source,
            "variance_label": (
                "default: variance of the sampling error, max(1/sqrt(n), 0.08)^2"
                if var_source == "default" else "user supplied"
            ),
            "curve": dsr_curve,
        },
        "min_trl_trades": None if math.isinf(mintrl) else int(math.ceil(mintrl)),
        "track_record_sufficient": (not math.isinf(mintrl)) and (n >= mintrl),
        "walk_forward": {
            "is_trades": int(len(is_rets)),
            "oos_trades": int(len(oos_rets)),
            "is_sharpe_per_trade": round(is_sr, 4),
            "oos_sharpe_per_trade": round(oos_sr, 4),
            "oos_to_is_retention": round(wf_retention, 3),
        },
        "cpcv_stability": cpcv,
        "verdict": verdict,
        "some_evidence": _tier_details(
            verdict, n, dsr, n_trials_eff, sr_per_trade, sr0_deflated, skew, kurt
        ),
        "equity_curve": [round(float(x), 2) for x in full_eq.tolist()],
        **(
            {
                "verdict_rules": asdict(cfg),
                "later_trades_meet_requirements": bool(wf_ok and oos_ok),
            }
            if cfg.dsr_some_evidence is not None else {}
        ),
    }
