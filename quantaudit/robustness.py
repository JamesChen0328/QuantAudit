""""What would break this result?" robustness diagnostics on past trades.

Pure statistical description of the supplied trades; no signals or advice.
"""

from __future__ import annotations

import math
from typing import List, Optional

import numpy as np

from .daily import daily_pnl_series
from .practical import _parse_date

BEST_KS = (1, 3, 5)
TEN_PCT = 0.10
BREAK_SEARCH_FRACTION = 0.20
DROP_FRACTIONS = (0.10, 0.20)
MIN_TRADES = 10


def _pnls(trades) -> np.ndarray:
    out = []
    for t in trades:
        try:
            p = float(t.pnl)
        except (TypeError, ValueError):
            p = 0.0
        out.append(p if math.isfinite(p) else 0.0)
    return np.array(out, dtype=float)


def _returns(pnls: np.ndarray, starting_cash: float) -> np.ndarray:
    equity = starting_cash + np.cumsum(pnls)
    prev = np.concatenate([[starting_cash], equity[:-1]])
    return pnls / np.maximum(prev, 1.0)


def _sharpe(pnls: np.ndarray, starting_cash: float) -> Optional[float]:
    if len(pnls) < 2:
        return None
    r = _returns(pnls, starting_cash)
    sd = float(np.std(r, ddof=1))
    return float(np.mean(r)) / sd if sd > 1e-12 else None


def _pf(pnls: np.ndarray) -> Optional[float]:
    gl = -float(np.sum(pnls[pnls < 0]))
    gp = float(np.sum(pnls[pnls > 0]))
    return gp / gl if gl > 0 else None


def _summary(pnls: np.ndarray, starting_cash: float) -> dict:
    return {
        "n_remaining": int(len(pnls)),
        "net_pnl": float(np.sum(pnls)),
        "sharpe_per_trade": _sharpe(pnls, starting_cash),
        "profit_factor": _pf(pnls),
    }


def _removal_table(pnls: np.ndarray, starting_cash: float, best: bool) -> List[dict]:
    n = len(pnls)
    order = np.argsort(-pnls, kind="stable") if best else np.argsort(pnls, kind="stable")
    ks = list(BEST_KS) + [max(1, int(round(TEN_PCT * n)))]
    labels = ["1", "3", "5", "10%"]
    rows = []
    for k, lab in zip(ks, labels):
        if k >= n:
            rows.append({"k": int(k), "label": lab, "status": "NA",
                         "reason": f"Removing {k} trades leaves fewer than 1 trade."})
            continue
        keep = np.ones(n, dtype=bool)
        keep[order[:k]] = False
        rows.append({"k": int(k), "label": lab, "status": "OK", **_summary(pnls[keep], starting_cash)})
    return rows


def _smallest_k_to_break(pnls: np.ndarray) -> dict:
    n = len(pnls)
    limit = int(math.floor(BREAK_SEARCH_FRACTION * n))
    order = np.argsort(-pnls, kind="stable")
    net = float(np.sum(pnls))
    if net <= 0:
        return {
            "k": 0,
            "pct_of_log": 0.0,
            "status": "NO_NET_PROFIT",
            "headline": "No net profit to remove",
            "note": "Net P&L is already at or below zero.",
        }
    removed = 0.0
    for k in range(1, limit + 1):
        removed += float(pnls[order[k - 1]])
        if net - removed <= 1e-9:
            unit = "trade" if k == 1 else "trades"
            return {
                "k": k,
                "pct_of_log": 100.0 * k / n,
                "status": "BROKEN",
                "headline": f"Gone after removing best {k} {unit}",
                "note": "",
            }
    return {
        "k": None,
        "pct_of_log": None,
        "status": "ABOVE_ZERO",
        "headline": f"Still above zero after removing best {limit} trades (20%)",
        "note": f"none up to 20% ({limit} trades)",
    }


def _random_drop(pnls: np.ndarray, starting_cash: float, n_boot: int, seed: int) -> List[dict]:
    n = len(pnls)
    rng = np.random.default_rng(seed)
    out = []
    for frac in DROP_FRACTIONS:
        m = int(round(frac * n))
        if n - m < 2:
            out.append({"drop_fraction": frac, "status": "NA", "reason": "Too few trades remain after the drop."})
            continue
        nets, sharpes = [], []
        for _ in range(int(n_boot)):
            idx = np.sort(rng.choice(n, size=n - m, replace=False))
            sub = pnls[idx]
            nets.append(float(np.sum(sub)))
            s = _sharpe(sub, starting_cash)
            if s is not None:
                sharpes.append(s)
        out.append({
            "drop_fraction": frac,
            "status": "OK",
            "n_dropped": m,
            "prob_net_pnl_le_zero": float(np.mean(np.array(nets) <= 0.0)),
            "sharpe_p5": float(np.percentile(sharpes, 5)) if sharpes else None,
            "net_pnl_median": float(np.median(nets)),
        })
    return out


def _periods(trades, pnls: np.ndarray, starting_cash: float) -> dict:
    dates = [_parse_date(getattr(t, "timestamp", None)) for t in trades]
    rets = _returns(pnls, starting_cash)
    if any(d is None for d in dates):
        return {"status": "NA", "reason": "Period breakdown needs a parseable date on every trade."}
    span = (max(dates) - min(dates)).days
    by_quarter = span < 2 * 365
    groups = {}
    for d, p, rr in zip(dates, pnls, rets):
        key = f"{d.year}-Q{(d.month - 1) // 3 + 1}" if by_quarter else str(d.year)
        groups.setdefault(key, []).append((float(p), float(rr)))
    rows = []
    for key in sorted(groups):
        arr = np.array([g[0] for g in groups[key]])
        rr = np.array([g[1] for g in groups[key]])
        sr = None
        if len(rr) >= 2 and float(np.std(rr, ddof=1)) > 1e-12:
            sr = float(np.mean(rr)) / float(np.std(rr, ddof=1))
        rows.append({"period": key, "n_trades": int(len(arr)), "net_pnl": float(np.sum(arr)),
                     "sharpe_per_trade": sr})
    pos = sum(1 for r in rows if r["net_pnl"] > 0)
    return {
        "status": "OK",
        "period_type": "quarter" if by_quarter else "year",
        "span_days": int(span),
        "periods": rows,
        "n_periods": len(rows),
        "share_above_zero": pos / len(rows) if rows else None,
    }


def _concentration(trades, pnls: np.ndarray, starting_cash: float) -> dict:
    net = float(np.sum(pnls))
    if net <= 0:
        return {"status": "NA", "reason": "Concentration shares are reported only when net P&L is above zero."}
    top5 = float(np.sum(np.sort(pnls)[::-1][:5]))
    dates, day_pnls, _ = daily_pnl_series(trades, starting_cash)
    top_day = float(np.max(day_pnls)) if len(day_pnls) else None
    top_day_date = dates[int(np.argmax(day_pnls))].isoformat() if len(day_pnls) else None
    return {
        "status": "OK",
        "net_pnl": net,
        "top5_trades_pnl": top5,
        "top5_trades_share": top5 / net,
        "top_day_pnl": top_day,
        "top_day_date": top_day_date,
        "top_day_share": (top_day / net) if top_day is not None else None,
    }


def compute_robustness(trades, starting_cash: float = 100000.0, n_boot: int = 2000, seed: int = 42) -> dict:
    trades = list(trades) if trades is not None else []
    n = len(trades)
    if n < MIN_TRADES:
        return {"status": "NA", "reason": f"Robustness panel needs at least {MIN_TRADES} trades; found {n}."}
    pnls = _pnls(trades)
    return {
        "status": "OK",
        "reason": "",
        "n_trades": n,
        "baseline": _summary(pnls, starting_cash),
        "remove_best": _removal_table(pnls, starting_cash, best=True),
        "remove_worst": _removal_table(pnls, starting_cash, best=False),
        "smallest_k_best_removed_net_le_zero": _smallest_k_to_break(pnls),
        "random_drop": {"n_boot": int(n_boot), "seed": int(seed),
                         "results": _random_drop(pnls, starting_cash, n_boot, seed)},
        "by_period": _periods(trades, pnls, starting_cash),
        "concentration": _concentration(trades, pnls, starting_cash),
    }
