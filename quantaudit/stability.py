"""Edge-decay diagnostics: older/newer halves, Welch test, tabular CUSUM drift detector.

Pure statistical diagnostics of past trades; no signals or advice.
"""

from __future__ import annotations

import math
from typing import List, Optional

import numpy as np

from .practical import _parse_date
from .stats_utils import welch_t_test

CUSUM_K = 0.5
CUSUM_H = 5.0
MIN_HALF_TRADES = 5


def per_trade_returns(trades, starting_cash: float = 100000.0) -> np.ndarray:
    pnls = []
    for t in trades:
        try:
            p = float(t.pnl)
        except (TypeError, ValueError):
            p = 0.0
        pnls.append(p if math.isfinite(p) else 0.0)
    pnls = np.array(pnls, dtype=float)
    equity = starting_cash + np.cumsum(pnls)
    prev = np.concatenate([[starting_cash], equity[:-1]])
    return pnls / np.maximum(prev, 1.0)


def _sharpe(r: np.ndarray) -> Optional[float]:
    if len(r) < 2:
        return None
    sd = float(np.std(r, ddof=1))
    return float(np.mean(r)) / sd if sd > 1e-12 else None


def _na(reason: str, **extra) -> dict:
    return {"status": "NA", "reason": reason, **extra}

CHANGE_TEST = "Welch two-sided t-test"
CHANGE_ALPHA = 0.05
NO_CLEAR_CHANGE = "No clear change between the older and newer halves."


def _na_halves(reason: str) -> dict:
    return _na(reason, change_test=CHANGE_TEST, change_p_value=None, change_detectable=False)


def split_halves_by_date(trades) -> Optional[tuple]:
    """Split chronologically so that whole dates stay together.

    Dates are ordered; the first ceil(D/2) distinct dates form the older half.
    Trades are ordered by date (stable within a date). Returns (order, split_index, dates)
    where order maps positions to original indices, or None if fewer than 2 dates.
    """
    dates = [_parse_date(getattr(t, "timestamp", None)) for t in trades]
    if any(d is None for d in dates) or len(set(dates)) < 2:
        return None
    order = sorted(range(len(trades)), key=lambda i: (dates[i], i))
    distinct = sorted(set(dates))
    cut_dates = set(distinct[: math.ceil(len(distinct) / 2)])
    split = sum(1 for i in order if dates[i] in cut_dates)
    return order, split, dates


def cusum_drift(z: np.ndarray, start: int, k: float = CUSUM_K, h: float = CUSUM_H) -> dict:
    """Two-sided tabular CUSUM (Page, 1954) on standardised values z.

    S+_t = max(0, S+_{t-1} + z_t - k); S-_t = max(0, S-_{t-1} - z_t - k).
    Alarm when S+ > h (upward shift) or S- > h (downward shift).
    Monitoring starts at index `start` (0-based); the reference period is z[:start].
    """
    sp = sm = 0.0
    max_sp = max_sm = 0.0
    for i in range(start, len(z)):
        sp = max(0.0, sp + float(z[i]) - k)
        sm = max(0.0, sm - float(z[i]) - k)
        max_sp, max_sm = max(max_sp, sp), max(max_sm, sm)
        if sp > h or sm > h:
            return {"alarm": True, "index": i, "direction": "downward" if sm > h else "upward",
                    "cusum_high_max": max_sp, "cusum_low_max": max_sm}
    return {"alarm": False, "index": None, "direction": None,
            "cusum_high_max": max_sp, "cusum_low_max": max_sm}


def compute_stability(trades, starting_cash: float = 100000.0,
                      cusum_k: float = CUSUM_K, cusum_h: float = CUSUM_H) -> dict:
    trades = list(trades) if trades is not None else []
    n = len(trades)
    sp = split_halves_by_date(trades)
    if sp is None:
        reason = "Edge-decay halves need parseable dates and at least 2 distinct trade dates."
        return {"status": "NA", "reason": reason, "halves": _na_halves(reason), "cusum": _na(reason)}
    order, split, dates = sp
    rets_all = per_trade_returns(trades, starting_cash)
    pnls_all = np.array([float(t.pnl) if t.pnl is not None and math.isfinite(float(t.pnl)) else 0.0 for t in trades])
    r = rets_all[order]
    p = pnls_all[order]
    old, new = r[:split], r[split:]
    if len(old) < MIN_HALF_TRADES or len(new) < MIN_HALF_TRADES:
        reason = (f"Each half needs at least {MIN_HALF_TRADES} trades; halves have "
                  f"{len(old)} and {len(new)}.")
        halves = _na_halves(reason)
    else:
        w = welch_t_test(new, old)
        halves = {
            "status": "OK",
            "reason": "",
            "older": {
                "n_trades": int(len(old)),
                "first_date": dates[order[0]].isoformat(),
                "last_date": dates[order[split - 1]].isoformat(),
                "mean_return": float(np.mean(old)),
                "sharpe_per_trade": _sharpe(old),
                "net_pnl": float(np.sum(p[:split])),
            },
            "newer": {
                "n_trades": int(len(new)),
                "first_date": dates[order[split]].isoformat(),
                "last_date": dates[order[-1]].isoformat(),
                "mean_return": float(np.mean(new)),
                "sharpe_per_trade": _sharpe(new),
                "net_pnl": float(np.sum(p[split:])),
            },
            "newer_half_above_zero": bool(float(np.sum(p[split:])) > 0),
            "welch": w if w["status"] == "OK" else w,
        }
        old_sr = halves["older"]["sharpe_per_trade"]
        new_sr = halves["newer"]["sharpe_per_trade"]
        if old_sr is not None and new_sr is not None and old_sr > 1e-9:
            chg_pct = ((new_sr - old_sr) / old_sr) * 100.0
            halves["sharpe_change_pct"] = round(chg_pct, 1)
            if chg_pct <= -5.0:
                halves["plain_summary"] = (
                    f"Per-trade Sharpe in the newer half was about {abs(chg_pct):.0f}% lower "
                    f"({old_sr:.3f} to {new_sr:.3f})."
                )
            elif chg_pct >= 5.0:
                halves["plain_summary"] = (
                    f"Per-trade Sharpe in the newer half was about {abs(chg_pct):.0f}% higher "
                    f"({old_sr:.3f} to {new_sr:.3f})."
                )
            else:
                halves["plain_summary"] = (
                    f"Per-trade Sharpe in the newer half was similar ({old_sr:.3f} to {new_sr:.3f})."
                )
        else:
            halves["sharpe_change_pct"] = None
            so = "n/a" if old_sr is None else f"{old_sr:.3f}"
            sn = "n/a" if new_sr is None else f"{new_sr:.3f}"
            halves["plain_summary"] = f"Per-trade Sharpe was {so} in the older half and {sn} in the newer half."
        if w["status"] == "OK":
            halves["welch_t"] = w["t"]
            halves["welch_df"] = w["df"]
            halves["welch_p_value"] = w["p_value"]
        p_change = w.get("p_value") if w["status"] == "OK" else None
        if p_change is not None and not math.isfinite(float(p_change)):
            p_change = None
        detectable = bool(p_change is not None and float(p_change) < CHANGE_ALPHA)
        halves["change_test"] = CHANGE_TEST
        halves["change_p_value"] = None if p_change is None else float(p_change)
        halves["change_detectable"] = detectable
        if not detectable:
            halves["plain_summary"] = NO_CLEAR_CHANGE
            if old_sr is not None and new_sr is not None:
                pct = halves["sharpe_change_pct"]
                if old_sr > 1e-9 and pct is not None and abs(pct) >= 30.0:
                    direction = "weaker" if pct < 0.0 else "stronger"
                    halves["plain_summary"] = (
                        f"Newer half about {abs(chg_pct):.0f}% {direction}, "
                        "but the difference could be chance."
                    )
                elif old_sr <= 1e-9 and abs(new_sr - old_sr) >= 0.1 - 1e-12:
                    halves["plain_summary"] = (
                        f"Per-trade Sharpe was {old_sr:.3f} in the older half and {new_sr:.3f} in the newer half, "
                        "but the difference could be chance."
                    )
        else:
            mean_up = float(w["mean_diff"]) > 0.0
            same_direction = (
                old_sr is not None and new_sr is not None
                and ((mean_up and new_sr > old_sr) or (not mean_up and new_sr < old_sr))
            )
            if not same_direction:
                direction = "higher" if mean_up else "lower"
                halves["plain_summary"] = (
                    f"Average return per trade was {direction} in the newer half, "
                    "and the difference is statistically detectable."
                )

    mu = float(np.mean(old))
    sd = float(np.std(old, ddof=1)) if len(old) > 1 else 0.0
    if len(old) < MIN_HALF_TRADES or sd <= 1e-12:
        cusum = _na("CUSUM needs at least 5 trades with non-zero variance in the first half.")
    else:
        z = (r - mu) / sd
        c = cusum_drift(z, split, cusum_k, cusum_h)
        idx = c["index"]
        cusum = {
            "status": "OK",
            "reason": "",
            "k": cusum_k,
            "h": cusum_h,
            "reference_mean": mu,
            "reference_std": sd,
            "reference_trades": int(split),
            "monitored_from_trade": int(split + 1),
            "alarm": c["alarm"],
            "direction": c["direction"],
            "alarm_trade_index": None if idx is None else int(idx + 1),
            "alarm_original_trade_index": None if idx is None else int(order[idx] + 1),
            "alarm_date": None if idx is None else dates[order[idx]].isoformat(),
            "cusum_high_max": c["cusum_high_max"],
            "cusum_low_max": c["cusum_low_max"],
        }
    status = "OK" if halves.get("status") == "OK" or cusum.get("status") == "OK" else "NA"
    return {"status": status, "reason": "" if status == "OK" else halves.get("reason", ""),
            "n_trades": n, "halves": halves, "cusum": cusum}
