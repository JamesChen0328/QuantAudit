"""Trades-per-year inference for annualising per-trade statistics."""

from __future__ import annotations

import math
from typing import Optional

from .practical import _parse_date

FALLBACK_PERIODS_PER_YEAR = 252.0
MIN_SPAN_DAYS_FOR_INFERENCE = 7
DAYS_PER_YEAR = 365.25


def infer_periods_per_year(trades, override: Optional[float] = None) -> dict:
    """Infer trades per year = n_trades / (span in years from first to last trade date).

    Falls back to 252 when the user does not override and the log has fewer than two
    parseable dates or spans fewer than 7 calendar days. ``override`` (user supplied)
    always wins.
    """
    trades = list(trades) if trades is not None else []
    n = len(trades)
    dates = [d for d in (_parse_date(getattr(t, "timestamp", None)) for t in trades) if d is not None]
    span_days = (max(dates) - min(dates)).days if len(dates) >= 2 else None
    base = {
        "n_trades": n,
        "n_dated_trades": len(dates),
        "first_date": min(dates).isoformat() if dates else None,
        "last_date": max(dates).isoformat() if dates else None,
        "span_days": span_days,
    }
    if override is not None:
        v = float(override)
        if not math.isfinite(v) or v <= 0:
            raise ValueError("trades_per_year must be a positive finite number")
        return {**base, "periods_per_year": v, "periods_per_year_source": "user_supplied"}
    if span_days is None:
        return {**base, "periods_per_year": FALLBACK_PERIODS_PER_YEAR,
                "periods_per_year_source": "fallback_252_missing_dates"}
    if span_days < MIN_SPAN_DAYS_FOR_INFERENCE:
        return {**base, "periods_per_year": FALLBACK_PERIODS_PER_YEAR,
                "periods_per_year_source": "fallback_252_span_under_7_days"}
    ppy = n / (span_days / DAYS_PER_YEAR)
    return {**base, "periods_per_year": float(ppy), "periods_per_year_source": "inferred_from_log"}
