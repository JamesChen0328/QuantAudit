"""Live-vs-backtest comparison of per-trade returns (statistical description only)."""

from __future__ import annotations

import math
from typing import Optional

import numpy as np

from .stability import per_trade_returns
from .stats_utils import welch_t_test

MIN_TRADES = 5


def _pnls(trades) -> np.ndarray:
    out = []
    for t in trades:
        try:
            p = float(t.pnl)
        except (TypeError, ValueError):
            p = 0.0
        out.append(p if math.isfinite(p) else 0.0)
    return np.array(out, dtype=float)


def _pf(p: np.ndarray) -> Optional[float]:
    gl = -float(np.sum(p[p < 0]))
    gp = float(np.sum(p[p > 0]))
    return gp / gl if gl > 0 else None


def _sharpe(r: np.ndarray) -> Optional[float]:
    if len(r) < 2:
        return None
    sd = float(np.std(r, ddof=1))
    return float(np.mean(r)) / sd if sd > 1e-12 else None


def ks_two_sample(a: np.ndarray, b: np.ndarray) -> tuple[float, float]:
    """Two-sample KS statistic and asymptotic p-value (Kolmogorov distribution with Stephens correction)."""
    a = np.sort(a)
    b = np.sort(b)
    grid = np.concatenate([a, b])
    d = float(np.max(np.abs(np.searchsorted(a, grid, side="right") / len(a)
                           - np.searchsorted(b, grid, side="right") / len(b))))
    if d <= 0.0:
        return 0.0, 1.0
    n1, n2 = len(a), len(b)
    ne = n1 * n2 / (n1 + n2)
    lam = (math.sqrt(ne) + 0.12 + 0.11 / math.sqrt(ne)) * d
    p = 2.0 * sum((-1) ** (j - 1) * math.exp(-2.0 * j * j * lam * lam) for j in range(1, 101))
    return d, float(min(1.0, max(0.0, p)))


def compare_live_backtest(backtest_trades, live_trades, starting_cash: float = 100000.0,
                         n_boot: int = 2000, seed: int = 42) -> dict:
    bt = list(backtest_trades or [])
    lv = list(live_trades or [])
    if len(bt) < MIN_TRADES or len(lv) < MIN_TRADES:
        return {"status": "NA", "reason": (f"Comparison needs at least {MIN_TRADES} backtest and {MIN_TRADES} live trades; "
                                         f"found {len(bt)} and {len(lv)}.")}
    rb = per_trade_returns(bt, starting_cash)
    rl = per_trade_returns(lv, starting_cash)
    pb, pl = _pnls(bt), _pnls(lv)
    w = welch_t_test(rl, rb)
    ks_d, ks_p = ks_two_sample(rb, rl)
    wr_b = float(np.mean(pb > 0))
    wr_l = float(np.mean(pl > 0))
    pf_b, pf_l = _pf(pb), _pf(pl)
    sr_b, sr_l = _sharpe(rb), _sharpe(rl)

    rng = np.random.default_rng(seed)
    diffs = []
    for _ in range(int(n_boot)):
        sb = rb[rng.integers(0, len(rb), len(rb))]
        sl = rl[rng.integers(0, len(rl), len(rl))]
        a, b = _sharpe(sl), _sharpe(sb)
        if a is not None and b is not None:
            diffs.append(a - b)
    ci = [float(np.percentile(diffs, 2.5)), float(np.percentile(diffs, 97.5))] if diffs else None

    live_mean = float(np.mean(rl))
    boot_means = rb[rng.integers(0, len(rb), size=(int(n_boot), len(rl)))].mean(axis=1)
    p_worse = float((1 + np.sum(boot_means <= live_mean)) / (int(n_boot) + 1))

    return {
        "status": "OK",
        "reason": "",
        "n_backtest": len(bt),
        "n_live": len(lv),
        "mean_return_backtest": float(np.mean(rb)),
        "mean_return_live": live_mean,
        "welch_t": w.get("t"),
        "welch_df": w.get("df"),
        "welch_p_value": w.get("p_value"),
        "welch_note": "difference = live mean - backtest mean",
        "ks_statistic": ks_d,
        "ks_p_value": ks_p,
        "win_rate_backtest_pct": wr_b * 100.0,
        "win_rate_live_pct": wr_l * 100.0,
        "win_rate_ratio": (wr_l / wr_b) if wr_b > 0 else None,
        "profit_factor_backtest": pf_b,
        "profit_factor_live": pf_l,
        "profit_factor_ratio": (pf_l / pf_b) if pf_b and pf_l is not None else None,
        "sharpe_per_trade_backtest": sr_b,
        "sharpe_per_trade_live": sr_l,
        "sharpe_difference_live_minus_backtest": (sr_l - sr_b) if sr_l is not None and sr_b is not None else None,
        "sharpe_difference_ci95": ci,
        "prob_live_mean_or_worse": p_worse,
        "n_boot": int(n_boot),
        "seed": int(seed),
    }
