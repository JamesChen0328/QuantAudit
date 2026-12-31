"""Daily-return Sharpe and Sortino from closed trades aggregated by calendar date."""

from __future__ import annotations

import math
from typing import List, Optional

import numpy as np

from .practical import _parse_date

TRADING_DAYS_PER_YEAR = 252


def daily_pnl_series(trades, starting_cash: float):
    """Group P&L by recorded calendar date (no time-zone conversion).

    Returns (dates, daily_pnls, n_undated). Days are ordered chronologically.
    """
    buckets = {}
    undated = 0
    for t in trades:
        d = _parse_date(getattr(t, "timestamp", None))
        try:
            p = float(t.pnl)
        except (TypeError, ValueError):
            p = 0.0
        if not math.isfinite(p):
            p = 0.0
        if d is None:
            undated += 1
            continue
        buckets.setdefault(d, []).append(p)
    dates = sorted(buckets)
    pnls = np.array([math.fsum(buckets[d]) for d in dates], dtype=float)
    return dates, pnls, undated


def daily_returns(trades, starting_cash: float = 100000.0):
    """Daily returns on running equity: r_d = day P&L / equity at the start of that day."""
    dates, pnls, undated = daily_pnl_series(trades, starting_cash)
    rets: List[float] = []
    eq = float(starting_cash)
    nonpositive = False
    for p in pnls:
        if eq <= 0:
            nonpositive = True
            break
        rets.append(float(p) / eq)
        eq += float(p)
    return dates, np.array(rets, dtype=float), undated, nonpositive


def compute_daily_ratios(trades, starting_cash: float = 100000.0) -> dict:
    """Headline daily Sharpe and Sortino (MAR = 0), annualised by sqrt(252).

    Requires at least 2 distinct trading days; otherwise values are None with a reason.
    Only days with at least one closed trade are counted (no zero-filled non-trading days).
    """
    trades = list(trades) if trades is not None else []
    dates, rets, undated, nonpositive = daily_returns(trades, starting_cash)
    out = {
        "status": "OK",
        "reason": "",
        "n_days": int(len(dates)),
        "n_undated_trades": int(undated),
        "annualization_days": TRADING_DAYS_PER_YEAR,
        "mean_daily_return": None,
        "std_daily_return": None,
        "downside_deviation_daily": None,
        "sharpe_daily": None,
        "sortino_daily": None,
        "daily_returns": [],
    }
    if len(dates) < 2 or len(rets) < 2:
        out["status"] = "NA"
        out["reason"] = (
            f"Daily Sharpe and Sortino need at least 2 distinct trading days; found {len(dates)}."
            if not nonpositive else "Daily returns undefined: equity reached zero or below."
        )
        return out
    if nonpositive:
        out["status"] = "NA"
        out["reason"] = "Daily returns undefined: equity reached zero or below."
        return out
    mean = float(np.mean(rets))
    sd = float(np.std(rets, ddof=1))
    dd = float(np.sqrt(np.mean(np.minimum(rets, 0.0) ** 2)))
    ann = math.sqrt(TRADING_DAYS_PER_YEAR)
    out["mean_daily_return"] = mean
    out["std_daily_return"] = sd
    out["downside_deviation_daily"] = dd
    out["sharpe_daily"] = (mean / sd) * ann if sd > 1e-12 else None
    out["sortino_daily"] = (mean / dd) * ann if dd > 1e-12 else None
    reasons = []
    if sd <= 1e-12:
        reasons.append("Daily Sharpe undefined: daily returns have zero variance.")
    if dd <= 1e-12:
        reasons.append("Daily Sortino undefined: no day closed below zero.")
    out["reason"] = " ".join(reasons)
    out["daily_returns"] = [
        {"date": d.isoformat(), "return": float(r)} for d, r in zip(dates, rets)
    ]
    return out
