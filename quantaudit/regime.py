"""Regime, volatility, directional, instrument, and tail-concentration attribution diagnostics.

Purely statistical post-hoc trade diagnostics (zero trading signals or investment advice).
Works both with explicit regime labels (`Trade.regime`) and unlabeled broker CSV logs via
data-driven rolling volatility tercile classification.
"""

from __future__ import annotations

import math
from datetime import datetime
from typing import Dict, List, Optional

import numpy as np

from .parsers import Trade

_WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _parse_weekday(ts: str) -> Optional[str]:
    """Day-of-week label using the shared timestamp parser (handles IBKR 'YYYY-MM-DD;HH:MM:SS')."""
    from .practical import _parse_date

    d = _parse_date(ts)
    return _WEEKDAYS[d.weekday()] if d is not None else None

def _summarize_bucket(
    bucket_trades: List[Trade],
    starting_cash: float,
    total_trades: int,
    total_net_pnl: float,
) -> dict:
    n = len(bucket_trades)
    if n == 0:
        return {
            "n_trades": 0,
            "trade_share_pct": 0.0,
            "net_pnl": 0.0,
            "pnl_contribution_pct": 0.0,
            "win_rate_pct": 0.0,
            "profit_factor": 0.0,
            "expectancy_usd": 0.0,
            "avg_return_pct": 0.0,
            "sharpe_per_trade": 0.0,
            "max_drawdown_pct": 0.0,
        }

    pnls = np.array([t.pnl for t in bucket_trades], dtype=float)
    pnls = np.nan_to_num(pnls, nan=0.0, posinf=0.0, neginf=0.0)
    rets = pnls / max(starting_cash, 1.0)
    trade_rets_pct = np.array([t.return_pct for t in bucket_trades], dtype=float)
    trade_rets_pct = np.nan_to_num(trade_rets_pct, nan=0.0, posinf=0.0, neginf=0.0)

    net_pnl = float(np.sum(pnls))
    wins = pnls[pnls > 0]
    losses = pnls[pnls < 0]
    gross_profit = float(np.sum(wins))
    gross_loss = abs(float(np.sum(losses)))
    pf = (gross_profit / gross_loss) if gross_loss > 1e-9 else (99.0 if gross_profit > 0 else 0.0)

    sd = float(np.std(rets, ddof=1)) if n > 1 else 0.0
    sr = (float(np.mean(rets)) / sd) if sd > 1e-12 else 0.0

    # Local bucket drawdown on starting_cash baseline
    eq = starting_cash + np.cumsum(pnls)
    full_eq = np.concatenate([[starting_cash], eq])
    peaks = np.maximum.accumulate(full_eq)
    dd_pct = abs(float(np.min((full_eq - peaks) / np.maximum(peaks, 1.0) * 100.0)))

    pnl_share = (net_pnl / abs(total_net_pnl) * 100.0) if abs(total_net_pnl) > 1e-9 else 0.0

    return {
        "n_trades": int(n),
        "trade_share_pct": round((n / max(total_trades, 1)) * 100.0, 2),
        "net_pnl": round(net_pnl, 2),
        "pnl_contribution_pct": round(pnl_share, 2),
        "win_rate_pct": round((len(wins) / n) * 100.0, 2),
        "profit_factor": round(pf, 3),
        "expectancy_usd": round(float(np.mean(pnls)), 2),
        "avg_return_pct": round(float(np.mean(trade_rets_pct)), 3),
        "sharpe_per_trade": round(sr, 4),
        "max_drawdown_pct": round(dd_pct, 3),
    }


def _concentration_stats(buckets: Dict[str, dict]) -> dict:
    """Compute HHI concentration across positive-PnL buckets and identify dominant profit driver."""
    pos = {k: v["net_pnl"] for k, v in buckets.items() if v["net_pnl"] > 0}
    total_pos = sum(pos.values())
    if total_pos <= 1e-9:
        return {
            "hhi_positive_pnl": 0.0,
            "dominant_bucket": None,
            "dominant_positive_pnl_share_pct": 0.0,
            "concentrated_flag": False,
        }
    shares = {k: val / total_pos for k, val in pos.items()}
    hhi = sum(s * s for s in shares.values())
    dom_key = max(shares, key=shares.get)
    dom_share_pct = shares[dom_key] * 100.0
    return {
        "hhi_positive_pnl": round(hhi, 4),
        "dominant_bucket": dom_key,
        "dominant_positive_pnl_share_pct": round(dom_share_pct, 2),
        "concentrated_flag": bool(dom_share_pct >= 70.0 and len(buckets) > 1),
    }


def _max_streaks(pnls: np.ndarray) -> tuple[int, int]:
    max_w = max_l = cur_w = cur_l = 0
    for p in pnls:
        if p > 0:
            cur_w += 1
            cur_l = 0
            if cur_w > max_w:
                max_w = cur_w
        elif p < 0:
            cur_l += 1
            cur_w = 0
            if cur_l > max_l:
                max_l = cur_l
        else:
            cur_w = 0
            cur_l = 0
    return max_w, max_l


def _classify_volatility_regimes(pnls: np.ndarray, starting_cash: float, vol_window: int) -> List[str]:
    """Assign each trade to LOW_VOL, MID_VOL, or HIGH_VOL via rolling realized return volatility."""
    n = len(pnls)
    rets = pnls / max(starting_cash, 1.0)
    w = max(3, min(int(vol_window), max(3, n // 3)))
    vols = np.empty(n, dtype=float)
    for i in range(n):
        start = max(0, i - w + 1)
        window = rets[start : i + 1]
        if len(window) >= 2:
            vols[i] = float(np.std(window, ddof=1))
        else:
            vols[i] = abs(float(window[0]))

    q33, q67 = np.percentile(vols, [33.333, 66.667])
    labels: List[str] = []
    for v in vols:
        if v <= q33:
            labels.append("LOW_VOL")
        elif v <= q67:
            labels.append("MID_VOL")
        else:
            labels.append("HIGH_VOL")
    return labels


def compute_regime_attribution(
    trades: List[Trade],
    starting_cash: float = 100000.0,
    vol_window: int = 10,
) -> dict:
    """Compute multi-dimensional regime, volatility, side, symbol, calendar, and tail attribution."""
    n = len(trades)
    if n == 0:
        return {"error": "No trades supplied", "n_trades": 0}

    pnls = np.array([t.pnl for t in trades], dtype=float)
    pnls = np.nan_to_num(pnls, nan=0.0, posinf=0.0, neginf=0.0)
    total_net_pnl = float(np.sum(pnls))

    # 1. Explicit regime attribution (from Trade.regime)
    explicit_groups: Dict[str, List[Trade]] = {}
    has_explicit = False
    for t in trades:
        raw = (t.regime or "").strip()
        if raw:
            has_explicit = True
        key = raw if raw else "UNSPECIFIED"
        explicit_groups.setdefault(key, []).append(t)
    by_regime = {
        k: _summarize_bucket(v, starting_cash, n, total_net_pnl)
        for k, v in sorted(explicit_groups.items(), key=lambda kv: -len(kv[1]))
    }

    # 1b. Exit-reason attribution (grouping PnL, Sharpe, win rate by exit_reason)
    exit_groups: Dict[str, List[Trade]] = {}
    for t in trades:
        key = (t.exit_reason or "").strip() or "UNSPECIFIED"
        exit_groups.setdefault(key, []).append(t)
    by_exit_reason = {
        k: _summarize_bucket(v, starting_cash, n, total_net_pnl)
        for k, v in sorted(exit_groups.items(), key=lambda kv: -len(kv[1]))
    }

    # 2. Data-driven rolling volatility regime attribution (works on any unlabeled CSV)
    by_vol: Dict[str, dict] = {}
    if n >= 9:
        vol_labels = _classify_volatility_regimes(pnls, starting_cash, vol_window=vol_window)
        vol_groups: Dict[str, List[Trade]] = {"LOW_VOL": [], "MID_VOL": [], "HIGH_VOL": []}
        for t, lbl in zip(trades, vol_labels):
            vol_groups[lbl].append(t)
        by_vol = {
            k: _summarize_bucket(vol_groups[k], starting_cash, n, total_net_pnl)
            for k in ("LOW_VOL", "MID_VOL", "HIGH_VOL")
        }

    # 3. Directional side attribution
    side_groups: Dict[str, List[Trade]] = {}
    for t in trades:
        key = (t.side or "unknown").strip().lower()
        side_groups.setdefault(key, []).append(t)
    by_side = {
        k: _summarize_bucket(v, starting_cash, n, total_net_pnl)
        for k, v in sorted(side_groups.items())
    }

    # 4. Symbol / instrument attribution
    sym_groups: Dict[str, List[Trade]] = {}
    for t in trades:
        key = (t.symbol or "UNKNOWN").strip().upper()
        sym_groups.setdefault(key, []).append(t)
    by_symbol = {
        k: _summarize_bucket(v, starting_cash, n, total_net_pnl)
        for k, v in sorted(sym_groups.items(), key=lambda kv: -abs(sum(x.pnl for x in kv[1])))
    }

    # 5. Day-of-week attribution (where parseable timestamps exist)
    dow_groups: Dict[str, List[Trade]] = {}
    for t in trades:
        wd = _parse_weekday(t.timestamp)
        if wd is not None:
            dow_groups.setdefault(wd, []).append(t)
    by_dow = {
        d: _summarize_bucket(dow_groups[d], starting_cash, n, total_net_pnl)
        for d in _WEEKDAYS
        if d in dow_groups
    }

    # 6. Tail dependency, Omega ratio, Gain-to-Pain, and streak diagnostics
    pos_sum = float(np.sum(pnls[pnls > 0]))
    neg_sum = abs(float(np.sum(pnls[pnls < 0])))
    omega_zero = (pos_sum / neg_sum) if neg_sum > 1e-9 else (99.0 if pos_sum > 0 else 0.0)
    gain_to_pain = (total_net_pnl / neg_sum) if neg_sum > 1e-9 else (99.0 if total_net_pnl > 0 else 0.0)

    k_top = max(1, int(math.ceil(0.05 * n)))
    sorted_desc = np.sort(pnls)[::-1]
    top_k_pnl = float(np.sum(sorted_desc[:k_top]))
    net_ex_top = total_net_pnl - top_k_pnl
    max_win_streak, max_loss_streak = _max_streaks(pnls)

    return {
        "n_trades": int(n),
        "has_explicit_regimes": bool(has_explicit),
        "by_regime": by_regime,
        "by_exit_reason": by_exit_reason,
        "regime_concentration": _concentration_stats(by_regime),
        "by_volatility_regime": by_vol,
        "volatility_concentration": _concentration_stats(by_vol) if by_vol else None,
        "by_side": by_side,
        "by_symbol": by_symbol,
        "symbol_concentration": _concentration_stats(by_symbol),
        "by_day_of_week": by_dow,
        "tail_and_concentration": {
            "omega_ratio_zero": round(omega_zero, 3),
            "gain_to_pain_ratio": round(gain_to_pain, 3),
            "top_5pct_count": int(k_top),
            "top_5pct_pnl_usd": round(top_k_pnl, 2),
            "net_pnl_ex_top_5pct_usd": round(net_ex_top, 2),
            "profitable_ex_top_5pct": bool(net_ex_top > 0.0),
            "max_win_streak": int(max_win_streak),
            "max_loss_streak": int(max_loss_streak),
        },
    }
