"""Significance diagnostics: Lo (2002) autocorrelation-adjusted Sharpe and a
month-clustered t-test of mean per-trade return > 0."""

from __future__ import annotations

import math
from typing import Optional

import numpy as np

from .frequency import infer_periods_per_year
from .practical import _parse_date
from .stability import per_trade_returns
from .stats_utils import t_cdf

MIN_LO_TRADES = 20
MIN_CLUSTER_TRADES = 10
MIN_RELIABLE_CLUSTERS = 10


def autocorr(r: np.ndarray, lag: int) -> float:
    """Sample autocorrelation at `lag` (denominator uses all deviations, as in Lo 2002)."""
    n = len(r)
    d = r - r.mean()
    denom = float(np.sum(d * d))
    if denom <= 0 or lag >= n:
        return 0.0
    return float(np.sum(d[lag:] * d[:-lag]) / denom)


def lo_adjusted_sharpe(trades, starting_cash: float = 100000.0,
                       trades_per_year: Optional[float] = None) -> dict:
    trades = list(trades) if trades is not None else []
    n = len(trades)
    if n < MIN_LO_TRADES:
        return {"status": "NA", "reason": f"Lo-adjusted Sharpe needs at least {MIN_LO_TRADES} trades; found {n}."}
    r = per_trade_returns(trades, starting_cash)
    sd = float(np.std(r, ddof=1))
    if sd <= 1e-12:
        return {"status": "NA", "reason": "Lo-adjusted Sharpe undefined: returns have zero variance."}
    sr = float(np.mean(r)) / sd
    q_ann = float(infer_periods_per_year(trades, override=trades_per_year)["periods_per_year"])
    freq = infer_periods_per_year(trades, override=trades_per_year)
    max_lag = int(min(10, n // 4))
    q = int(round(q_ann))
    lags = min(max_lag, max(q - 1, 0))
    rhos = [autocorr(r, k) for k in range(1, lags + 1)]
    adj_sum = sum((q_ann - k) * rho for k, rho in enumerate(rhos, start=1))
    var_factor = q_ann + 2.0 * adj_sum
    naive = sr * math.sqrt(q_ann)
    if var_factor <= 0:
        return {"status": "NA", "reason": "Lo adjustment undefined: estimated long-run variance is not positive.",
                "sharpe_annualized": naive}
    eta = q_ann / math.sqrt(var_factor)
    adjusted = sr * eta
    return {
        "status": "OK",
        "reason": "",
        "n_trades": n,
        "sharpe_per_trade": sr,
        "periods_per_year": q_ann,
        "periods_per_year_source": freq["periods_per_year_source"],
        "max_lag": lags,
        "autocorrelations": [float(x) for x in rhos],
        "sharpe_annualized": naive,
        "sharpe_annualized_lo_adjusted": adjusted,
        "scaling_factor": eta / math.sqrt(q_ann),
        "annualization_factor_lo": eta,
    }


def clustered_mean_test(trades, starting_cash: float = 100000.0) -> dict:
    """One-sided t-test of mean per-trade return > 0 with month-clustered SE (Cameron & Miller, 2015)."""
    trades = list(trades) if trades is not None else []
    n = len(trades)
    if n < MIN_CLUSTER_TRADES:
        return {"status": "NA", "reason": f"Clustered t-test needs at least {MIN_CLUSTER_TRADES} trades; found {n}."}
    months = []
    for t in trades:
        d = _parse_date(getattr(t, "timestamp", None))
        months.append(None if d is None else (d.year, d.month))
    if any(m is None for m in months):
        return {"status": "NA", "reason": "Clustered t-test needs a parseable date on every trade."}
    r = per_trade_returns(trades, starting_cash)
    mean = float(np.mean(r))
    groups = sorted(set(months))
    G = len(groups)
    if G < 2:
        return {"status": "NA", "reason": f"Clustered t-test needs at least 2 calendar months; found {G}.",
                "n_clusters": G}
    e = r - mean
    scores = np.array([float(np.sum(e[[m == g for m in months]])) for g in groups])
    var_mean = (G / (G - 1.0)) * float(np.sum(scores ** 2)) / (n ** 2)
    if var_mean <= 0:
        return {"status": "NA", "reason": "Clustered standard error is zero.", "n_clusters": G}
    se = math.sqrt(var_mean)
    t = mean / se
    p = 1.0 - t_cdf(t, G - 1)
    naive_se = float(np.std(r, ddof=1)) / math.sqrt(n)
    return {
        "status": "OK",
        "reason": "",
        "n_trades": n,
        "mean_return": mean,
        "cluster_se": se,
        "iid_se": naive_se,
        "t_stat": t,
        "df": G - 1,
        "p_value_one_sided": p,
        "n_clusters": G,
        "cluster_unit": "calendar month",
        "unreliable": G < MIN_RELIABLE_CLUSTERS,
        "reliability_note": (f"Only {G} monthly clusters; fewer than {MIN_RELIABLE_CLUSTERS} makes "
                             "cluster-robust inference unreliable." if G < MIN_RELIABLE_CLUSTERS else ""),
    }


def compute_significance(trades, starting_cash: float = 100000.0,
                         trades_per_year: Optional[float] = None) -> dict:
    return {
        "lo_sharpe": lo_adjusted_sharpe(trades, starting_cash, trades_per_year),
        "clustered_mean_test": clustered_mean_test(trades, starting_cash),
    }
