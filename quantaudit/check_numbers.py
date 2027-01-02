"""Intermediate inputs behind the headline metrics, for a "check our numbers" panel."""

from __future__ import annotations

import math
from typing import List, Optional

import numpy as np

from .daily import compute_daily_ratios
from .frequency import infer_periods_per_year
from .moments import sample_moments
from .overfitting import EULER_MASCHERONI, _norm_ppf, expected_max_sharpe


def _f(x) -> Optional[float]:
    if x is None:
        return None
    v = float(x)
    return v if math.isfinite(v) else None


def check_our_numbers(trades, starting_cash: float = 100000.0, n_trials: int = 20,
                     trades_per_year: Optional[float] = None,
                     trial_sharpe_variance: Optional[float] = None,
                     live_trades=None) -> dict:
    """Return plain-JSON intermediate values a user can recompute by hand."""
    trades = list(trades)
    n = len(trades)
    pnls = np.array([float(t.pnl) if t.pnl is not None and math.isfinite(float(t.pnl)) else 0.0 for t in trades])
    equity = starting_cash + np.cumsum(pnls)
    prev = np.concatenate([[starting_cash], equity[:-1]])
    rets = pnls / np.maximum(prev, 1.0)
    mean_r = float(np.mean(rets)) if n else 0.0
    std_r = float(np.std(rets, ddof=1)) if n > 1 else 0.0
    sr = mean_r / std_r if std_r > 1e-12 else 0.0
    skew, kurt = sample_moments(rets)
    freq = infer_periods_per_year(trades, override=trades_per_year)

    if trial_sharpe_variance is not None:
        sd_trials = math.sqrt(float(trial_sharpe_variance))
        src = "user_supplied_variance"
    else:
        sd_trials = max(1.0 / math.sqrt(max(n, 2)), 0.08)
        src = "default"
    nt = max(1, int(n_trials))
    z1 = _norm_ppf(1.0 - 1.0 / nt) if nt > 1 else None
    z2 = _norm_ppf(1.0 - 1.0 / (nt * math.e)) if nt > 1 else None
    sr0 = expected_max_sharpe(nt, sr_std=sd_trials)

    fees = 0.0
    for t in trades:
        try:
            c = abs(float(t.commission or 0.0))
        except (TypeError, ValueError):
            c = 0.0
        fees += c if math.isfinite(c) else 0.0
    net = float(np.sum(pnls))

    daily = compute_daily_ratios(trades, starting_cash)
    extra = _round3_inputs(trades, starting_cash, trades_per_year, live_trades)
    extra.update(_round4_inputs(trades, starting_cash))
    denom_sq = None
    if skew is not None and kurt is not None:
        denom_sq = max(1.0 - skew * sr + ((kurt - 1.0) / 4.0) * sr ** 2, 1e-9)

    return {
        "n_trades": n,
        "starting_cash": _f(starting_cash),
        "per_trade_returns": {
            "definition": "r_i = pnl_i / equity_(i-1)",
            "mean": _f(mean_r),
            "std_sample_ddof1": _f(std_r),
            "sharpe_per_trade": _f(sr),
            "skewness_sample": _f(skew),
            "kurtosis_pearson_non_excess": _f(kurt),
            "excess_kurtosis": _f(kurt - 3.0) if kurt is not None else None,
        },
        "psr_denominator_squared": _f(denom_sq),
        "periods_per_year": _f(freq["periods_per_year"]),
        "periods_per_year_source": freq["periods_per_year_source"],
        "periods_per_year_detail": {
            "span_days": freq["span_days"],
            "first_date": freq["first_date"],
            "last_date": freq["last_date"],
            "n_dated_trades": freq["n_dated_trades"],
        },
        "expected_max_sharpe": {
            "n_trials": nt,
            "trial_sharpe_std": _f(sd_trials),
            "trial_sharpe_variance": _f(sd_trials ** 2),
            "variance_source": src,
            "euler_mascheroni": EULER_MASCHERONI,
            "z_1_minus_1_over_n": _f(z1),
            "z_1_minus_1_over_ne": _f(z2),
            "sr0": _f(sr0),
            "formula": "SR0 = sd_trials * ((1 - gamma) * z(1 - 1/N) + gamma * z(1 - 1/(N*e)))",
        },
        "daily": {
            "n_days": daily["n_days"],
            "mean_daily_return": _f(daily["mean_daily_return"]),
            "std_daily_return": _f(daily["std_daily_return"]),
            "downside_deviation_daily": _f(daily["downside_deviation_daily"]),
            "annualization": "sqrt(252)",
        },
        "account_depleted": bool(n > 0 and (starting_cash <= 0 or np.any(equity <= 0.0))),
        "downside_deviation_per_trade": _f(float(np.sqrt(np.mean(np.minimum(rets, 0.0) ** 2)))) if n else None,
        "totals": {
            "gross_pnl": _f(net + fees),
            "net_pnl": _f(net),
            "fees": _f(fees),
            "note": "Trade P&L is net of commission; gross = net + fees.",
        },
        **extra,
    }


def _round4_inputs(trades, starting_cash) -> dict:
    """Intermediate inputs for the robustness panel and the default rule comparison."""
    from .robustness import compute_robustness
    from .rule_diff import compare_rule_sets
    from .propfirm import PROP_FIRM_PRESETS

    rb = compute_robustness(trades, starting_cash)
    pn = np.array([float(t.pnl) if t.pnl is not None and math.isfinite(float(t.pnl)) else 0.0 for t in trades])
    out = {
        "robustness_inputs": {
            "status": rb.get("status"),
            "reason": rb.get("reason"),
            "n_trades": len(trades),
            "net_pnl": float(np.sum(pn)) if len(pn) else 0.0,
            "top5_trade_pnls": [float(x) for x in np.sort(pn)[::-1][:5]],
            "bottom5_trade_pnls": [float(x) for x in np.sort(pn)[:5]],
            "ten_pct_k": max(1, int(round(0.10 * len(trades)))) if len(trades) else 0,
            "break_search_limit_trades": int(math.floor(0.20 * len(trades))),
            "remove_best": rb.get("remove_best"),
            "remove_worst": rb.get("remove_worst"),
            "smallest_k_best_removed_net_le_zero": rb.get("smallest_k_best_removed_net_le_zero"),
            "random_drop": rb.get("random_drop"),
            "by_period": rb.get("by_period"),
            "concentration": rb.get("concentration"),
        },
    }
    hist = (PROP_FIRM_PRESETS.get("apex_eod_50k") or {}).get("history") or []
    if hist:
        old = {"preset": "apex_eod_50k", **hist[0]["changes"], "label": hist[0]["label"]}
        rc = compare_rule_sets(trades, old, "apex_eod_50k", starting_cash=starting_cash)
        out["rule_comparison_inputs"] = {
            "comparison": "apex_legacy_50k_vs_apex_eod_50k",
            "status": rc.get("status", "NA" if rc.get("error") else None),
            "error": rc.get("error"),
            "seed": rc.get("seed"),
            "n_sims": rc.get("n_sims"),
            "paired_counts": rc.get("paired_counts"),
            "difference_ci95_points": rc.get("difference_ci95_points"),
            "flip_causes": rc.get("flip_causes"),
            "actual_sequence": rc.get("actual_sequence"),
        }
    return out


def _round3_inputs(trades, starting_cash, trades_per_year, live_trades) -> dict:
    """Intermediate inputs for the stability, significance, runs and live-comparison metrics."""
    from .stability import compute_stability
    from .significance import compute_significance
    from .runs import runs_test
    from .live_compare import compare_live_backtest

    st = compute_stability(trades, starting_cash)
    sig = compute_significance(trades, starting_cash, trades_per_year)
    rt = runs_test(trades)
    h = st.get("halves") or {}
    c = st.get("cusum") or {}
    lo = sig["lo_sharpe"]
    cl = sig["clustered_mean_test"]
    out = {
        "stability_inputs": {
            "status": st.get("status"),
            "older_half": h.get("older"),
            "newer_half": h.get("newer"),
            "welch": h.get("welch"),
            "cusum_reference_mean": c.get("reference_mean"),
            "cusum_reference_std": c.get("reference_std"),
            "cusum_k": c.get("k"),
            "cusum_h": c.get("h"),
        },
        "lo_sharpe_inputs": {
            "status": lo.get("status"),
            "max_lag": lo.get("max_lag"),
            "autocorrelations": lo.get("autocorrelations"),
            "periods_per_year": lo.get("periods_per_year"),
            "annualization_factor_lo": lo.get("annualization_factor_lo"),
        },
        "clustered_test_inputs": {
            "status": cl.get("status"),
            "mean_return": cl.get("mean_return"),
            "cluster_se": cl.get("cluster_se"),
            "iid_se": cl.get("iid_se"),
            "n_clusters": cl.get("n_clusters"),
        },
        "runs_inputs": {
            "status": rt.get("status"),
            "n_wins": rt.get("n_wins"),
            "n_losses": rt.get("n_losses"),
            "runs": rt.get("runs"),
            "expected_runs": rt.get("expected_runs"),
            "longest_losing_streak": rt.get("longest_losing_streak"),
        },
    }
    from .robustness import compute_robustness
    rb = compute_robustness(trades, starting_cash)
    pn = np.array([float(t.pnl) if t.pnl is not None and math.isfinite(float(t.pnl)) else 0.0 for t in trades])
    out["robustness_inputs"] = {
        "status": rb.get("status"),
        "reason": rb.get("reason"),
        "n_trades": len(trades),
        "net_pnl": float(np.sum(pn)) if len(pn) else 0.0,
        "top5_trade_pnls": [float(x) for x in np.sort(pn)[::-1][:5]],
        "bottom5_trade_pnls": [float(x) for x in np.sort(pn)[:5]],
        "ten_pct_k": max(1, int(round(0.10 * len(trades)))) if len(trades) else 0,
        "break_search_limit_trades": int(math.floor(0.20 * len(trades))),
        "remove_best": rb.get("remove_best"),
        "remove_worst": rb.get("remove_worst"),
        "smallest_k_best_removed_net_le_zero": rb.get("smallest_k_best_removed_net_le_zero"),
        "random_drop": rb.get("random_drop"),
        "by_period": rb.get("by_period"),
        "concentration": rb.get("concentration"),
    }
    if live_trades:
        lv = compare_live_backtest(trades, live_trades, starting_cash)
        out["live_comparison_inputs"] = {k: lv.get(k) for k in (
            "status", "n_backtest", "n_live", "mean_return_backtest", "mean_return_live",
            "sharpe_per_trade_backtest", "sharpe_per_trade_live", "win_rate_backtest_pct",
            "win_rate_live_pct", "profit_factor_backtest", "profit_factor_live")}
    return out
