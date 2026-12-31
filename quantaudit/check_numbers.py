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
                     trial_sharpe_variance: Optional[float] = None) -> dict:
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
        "totals": {
            "gross_pnl": _f(net + fees),
            "net_pnl": _f(net),
            "fees": _f(fees),
            "note": "Trade P&L is net of commission; gross = net + fees.",
        },
    }
