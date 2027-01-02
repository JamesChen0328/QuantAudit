"""Sample sufficiency diagnostics: MinTRL at 95% against zero and deflated benchmarks.

Pure statistical description of the supplied trades; no signals or advice.
"""

from __future__ import annotations

import math
from typing import List, Optional

import numpy as np

from .frequency import infer_periods_per_year
from .overfitting import (
    _skew_kurtosis,
    expected_max_sharpe,
    min_track_record_length,
)
from .parsers import Trade


def _benchmark_block(
    sr_per_trade: float,
    sr_benchmark: float,
    skew: float,
    kurt: float,
    n_trades: int,
    trades_per_year: float,
    alpha: float,
    benchmark_label: str,
) -> dict:
    if n_trades < 2 or not math.isfinite(sr_per_trade):
        return {
            "benchmark_sharpe": round(sr_benchmark, 4),
            "mintrl_trades": None,
            "is_infinite": True,
            "sufficient": False,
            "trades_needed": None,
            "calendar_days_needed": None,
            "years_needed": None,
            "reason": "Need at least 2 trades with finite per-trade Sharpe.",
        }
    if sr_per_trade <= sr_benchmark + 1e-9:
        return {
            "benchmark_sharpe": round(sr_benchmark, 4),
            "mintrl_trades": None,
            "is_infinite": True,
            "sufficient": False,
            "trades_needed": None,
            "calendar_days_needed": None,
            "years_needed": None,
            "reason": (
                f"Per-trade Sharpe ({sr_per_trade:.4f}) does not exceed the {benchmark_label} "
                f"benchmark ({sr_benchmark:.4f}); minimum track record length is infinite."
            ),
        }
    raw = min_track_record_length(sr_per_trade, sr_benchmark, skew, kurt, alpha=alpha)
    if not math.isfinite(raw):
        return {
            "benchmark_sharpe": round(sr_benchmark, 4),
            "mintrl_trades": None,
            "is_infinite": True,
            "sufficient": False,
            "trades_needed": None,
            "calendar_days_needed": None,
            "years_needed": None,
            "reason": f"Minimum track record length against the {benchmark_label} benchmark is infinite.",
        }
    req = int(math.ceil(raw))
    needed = max(req - n_trades, 0)
    years = (needed / trades_per_year) if trades_per_year > 1e-9 else None
    cal_days = (years * 365.25) if years is not None else None
    return {
        "benchmark_sharpe": round(sr_benchmark, 4),
        "mintrl_trades": req,
        "is_infinite": False,
        "sufficient": bool(n_trades >= req),
        "trades_needed": int(needed),
        "calendar_days_needed": None if cal_days is None else round(cal_days, 1),
        "years_needed": None if years is None else round(years, 2),
        "reason": "",
    }


def compute_sample_sufficiency(
    trades: List[Trade],
    starting_cash: float = 100000.0,
    n_trials: int = 20,
    trades_per_year: Optional[float] = None,
    sr_benchmark_per_trade: float = 0.0,
    sr_std_trials: Optional[float] = None,
    trial_sharpe_variance: Optional[float] = None,
    alpha: float = 0.05,
) -> dict:
    """Compute MinTRL at (1 - alpha) confidence against zero and deflated benchmarks,
    plus trades and calendar time still needed at the observed trade rate."""
    trades = list(trades) if trades is not None else []
    n = len(trades)
    if n == 0:
        return {
            "status": "NA",
            "reason": "No trades supplied.",
            "n_trades": 0,
            "alpha": float(alpha),
            "confidence_pct": round((1.0 - alpha) * 100.0, 2),
        }

    pnls = np.array([float(t.pnl) if t.pnl is not None and math.isfinite(float(t.pnl)) else 0.0 for t in trades], dtype=float)
    equity = starting_cash + np.cumsum(pnls)
    prev_equity = np.concatenate([[starting_cash], equity[:-1]])
    acct_rets = pnls / np.maximum(prev_equity, 1.0)

    std_r = float(np.std(acct_rets, ddof=1)) if n > 1 else 0.0
    zero_var = bool(n < 2 or std_r <= 1e-12)
    sr_per_trade = float(np.mean(acct_rets)) / std_r if not zero_var else 0.0
    skew, kurt = _skew_kurtosis(acct_rets) if not zero_var else (0.0, 3.0)

    freq = infer_periods_per_year(trades, override=trades_per_year)
    tpy = float(freq["periods_per_year"])
    tpd = tpy / 365.25 if tpy > 0 else 0.0

    if trial_sharpe_variance is not None:
        var_trials = float(trial_sharpe_variance)
        if not math.isfinite(var_trials) or var_trials < 0:
            raise ValueError("trial_sharpe_variance must be a non-negative finite number")
        sr_std_null = math.sqrt(var_trials)
    elif sr_std_trials is not None:
        sr_std_null = float(sr_std_trials)
    else:
        sr_std_null = max(1.0 / math.sqrt(max(n, 2)), 0.08)

    n_trials_eff = max(1, int(n_trials))
    sr0_deflated = expected_max_sharpe(n_trials_eff, sr_std=sr_std_null)

    if zero_var:
        na_reason = "Per-trade returns have zero variance or fewer than 2 trades; MinTRL is unavailable."
        vs_zero = {
            "benchmark_sharpe": round(float(sr_benchmark_per_trade), 4),
            "mintrl_trades": None,
            "is_infinite": True,
            "sufficient": False,
            "trades_needed": None,
            "calendar_days_needed": None,
            "years_needed": None,
            "reason": na_reason,
        }
        vs_deflated = dict(vs_zero, benchmark_sharpe=round(sr0_deflated, 4))
    else:
        vs_zero = _benchmark_block(
            sr_per_trade, float(sr_benchmark_per_trade), skew, kurt, n, tpy, alpha, "zero"
        )
        vs_deflated = _benchmark_block(
            sr_per_trade, sr0_deflated, skew, kurt, n, tpy, alpha, f"deflated (N={n_trials_eff})"
        )

    return {
        "status": "NA" if zero_var else "OK",
        "reason": "" if not zero_var else "Per-trade returns have zero variance or fewer than 2 trades.",
        "n_trades": int(n),
        "alpha": float(alpha),
        "confidence_pct": round((1.0 - alpha) * 100.0, 2),
        "sharpe_per_trade": None if zero_var else round(sr_per_trade, 4),
        "n_trials_assumed": int(n_trials_eff),
        "sr0_deflated_threshold": round(sr0_deflated, 4),
        "observed_trade_rate": {
            "trades_per_year": round(tpy, 4),
            "trades_per_calendar_day": round(tpd, 4),
            "span_days": freq["span_days"],
            "rate_source": freq["periods_per_year_source"],
        },
        "vs_zero": vs_zero,
        "vs_deflated": vs_deflated,
    }
