"""Monte Carlo block-bootstrap prop-firm survival, slippage sensitivity sweep, and live-vs-backtest drift monitor.

Implements:
- Stationary Block Bootstrap (Politis & Romano, 1994) & Circular Block Bootstrap preserving
  serial correlation and volatility/loss clustering, with automatic optimal block-length selection
- Prop-firm evaluation survival modeling (trailing or static max drawdown + daily loss limit)
- Per-side execution slippage sensitivity sweep and breakeven slippage calculation
- Live-vs-backtest statistical drift detection (Welch z-score + two-sample KS test)
"""

from __future__ import annotations

import math
from typing import List, Optional

import numpy as np

from .parsers import Trade


def _lag1_autocorr(x: np.ndarray) -> float:
    """Sample lag-1 autocorrelation with safe constant/short-series handling."""
    if len(x) < 4:
        return 0.0
    x0 = x[:-1] - np.mean(x[:-1])
    x1 = x[1:] - np.mean(x[1:])
    denom = float(np.sqrt(np.sum(x0 * x0) * np.sum(x1 * x1)))
    if denom <= 1e-12:
        return 0.0
    return float(np.clip(np.sum(x0 * x1) / denom, -0.999, 0.999))


def estimate_optimal_block_size(returns: np.ndarray) -> tuple[int, float, float]:
    """Estimate average block length preserving return autocorrelation & volatility clustering.

    Uses a Politis-White (2004) style AR(1) plug-in rule on the stronger of lag-1 return
    autocorrelation |rho_1(r)| and lag-1 volatility clustering rho_1(|r|), capped at
    min(floor(sqrt(n)), max(1, n // 4)).

    Returns:
        (block_size, lag1_ret_autocorr, lag1_abs_autocorr)
    """
    n = len(returns)
    if n < 6:
        return 1, 0.0, 0.0

    rho_r = _lag1_autocorr(returns)
    rho_abs = _lag1_autocorr(np.abs(returns))
    eff_rho = max(abs(rho_r), max(0.0, rho_abs))

    # Below noise threshold (approx 1 / sqrt(n)), keep minimal block length
    noise_floor = 0.75 / math.sqrt(n)
    if eff_rho <= noise_floor:
        return 1, rho_r, rho_abs

    # AR(1) optimal stationary-bootstrap block length scaling: O(n^(1/3))
    rho_c = min(eff_rho, 0.95)
    raw = ((1.5 * (2.0 * rho_c) / max(1.0 - rho_c * rho_c, 1e-6)) ** (2.0 / 3.0)) * (n ** (1.0 / 3.0))
    max_b = max(2, min(int(math.sqrt(n)), n // 4))
    block_size = int(min(max(2, round(raw)), max_b))
    return block_size, rho_r, rho_abs


def _sample_bootstrap_indices(
    rng: np.random.Generator,
    n: int,
    n_paths: int,
    horizon: int,
    method: str,
    block_size: int,
) -> np.ndarray:
    """Generate (n_paths, horizon) resampling index matrix for stationary, circular, or IID bootstrap."""
    if method == "iid" or block_size <= 1 or n <= 1:
        return rng.integers(0, n, size=(n_paths, horizon))

    if method == "stationary":
        # Politis & Romano (1994): at each step, restart uniformly with prob p = 1/b,
        # otherwise advance sequentially (mod n). Vectorized over all n_paths.
        p_restart = 1.0 / float(block_size)
        idx = np.empty((n_paths, horizon), dtype=np.int64)
        idx[:, 0] = rng.integers(0, n, size=n_paths)
        if horizon > 1:
            restarts = rng.random(size=(n_paths, horizon - 1)) < p_restart
            fresh = rng.integers(0, n, size=(n_paths, horizon - 1))
            for t in range(1, horizon):
                r_mask = restarts[:, t - 1]
                idx[:, t] = np.where(r_mask, fresh[:, t - 1], (idx[:, t - 1] + 1) % n)
        return idx

    if method == "circular":
        # Circular Moving Block Bootstrap: fixed block length `block_size`, wrapped mod n
        n_blocks = math.ceil(horizon / block_size)
        starts = rng.integers(0, n, size=(n_paths, n_blocks))
        offsets = np.arange(block_size, dtype=np.int64)
        # shape: (n_paths, n_blocks, block_size) -> (n_paths, n_blocks * block_size)
        idx = (starts[:, :, None] + offsets[None, None, :]) % n
        return idx.reshape(n_paths, n_blocks * block_size)[:, :horizon]

    raise ValueError(f"Unsupported bootstrap_method '{method}'. Use 'stationary', 'circular', or 'iid'.")


def run_monte_carlo(
    trades: List[Trade],
    starting_cash: float = 100000.0,
    n_paths: int = 10000,
    horizon_trades: Optional[int] = None,
    profit_target_pct: float = 10.0,
    max_drawdown_pct: float = 10.0,
    daily_loss_limit_pct: float = 5.0,
    trades_per_day: int = 4,
    seed: int = 42,
    bootstrap_method: str = "stationary",
    block_size: Optional[int] = None,
    drawdown_mode: str = "trailing",
) -> dict:
    """Bootstrap trade-return paths to measure tail drawdown and prop-firm challenge survival.

    Defaults to Politis-Romano Stationary Block Bootstrap (`bootstrap_method="stationary"`)
    with automatic autocorrelation-based block length selection so winning/losing streaks
    and volatility clustering are preserved rather than destroyed by IID shuffling.
    """
    n = len(trades)
    if n == 0:
        return {"error": "No trades supplied"}

    method = bootstrap_method.lower()
    if method not in ("stationary", "circular", "iid"):
        return {"error": f"Unsupported bootstrap_method '{bootstrap_method}'"}
    dd_mode = drawdown_mode.lower()
    if dd_mode not in ("trailing", "static"):
        return {"error": f"Unsupported drawdown_mode '{drawdown_mode}'"}

    rng = np.random.default_rng(seed)
    horizon = horizon_trades if horizon_trades is not None else max(n, 60)

    # Account-level PnL normalized by starting_cash (standard for fixed-notional / prop-firm eval)
    pnls = np.array([t.pnl for t in trades], dtype=float)
    pnls = np.nan_to_num(pnls, nan=0.0, posinf=0.0, neginf=0.0)
    step_rets = pnls / max(starting_cash, 1.0)

    auto_block, rho_r, rho_abs = estimate_optimal_block_size(step_rets)
    if method == "iid":
        eff_block = 1
    elif block_size is not None:
        eff_block = max(1, min(int(block_size), n))
    else:
        eff_block = auto_block

    idx = _sample_bootstrap_indices(rng, n, n_paths, horizon, method=method, block_size=eff_block)
    sampled = step_rets[idx]  # shape (n_paths, horizon)

    # Additive equity ratio paths
    cum = np.cumsum(sampled, axis=1)
    equity_ratio = 1.0 + cum
    equity_with_start = np.concatenate([np.ones((n_paths, 1)), equity_ratio], axis=1)

    running_max = np.maximum.accumulate(equity_with_start, axis=1)
    trailing_dd = (running_max - equity_with_start) / np.maximum(running_max, 1e-9)
    max_dd_per_path = np.max(trailing_dd, axis=1) * 100.0

    final_ret_pct = (equity_ratio[:, -1] - 1.0) * 100.0

    # Prop-firm survival check: hit +profit_target before breaching max_drawdown or daily_loss_limit
    target_level = 1.0 + (profit_target_pct / 100.0)
    dd_limit = max_drawdown_pct / 100.0
    daily_limit = daily_loss_limit_pct / 100.0

    hit_target = equity_ratio >= target_level
    if dd_mode == "trailing":
        breach_dd = trailing_dd[:, 1:] >= dd_limit
    else:
        # Static max loss measured from initial starting balance (e.g. FTMO rules)
        breach_dd = (1.0 - equity_ratio) >= dd_limit

    # Approximate daily loss breach by grouping consecutive `trades_per_day` trades
    tpd = max(1, int(trades_per_day))
    n_days = max(1, math.ceil(horizon / tpd))
    pad = n_days * tpd - horizon
    if pad > 0:
        padded = np.pad(sampled, ((0, 0), (0, pad)), mode="constant", constant_values=0.0)
    else:
        padded = sampled
    daily_pnl = padded.reshape(n_paths, n_days, tpd).sum(axis=2)
    breach_daily_day = daily_pnl <= -daily_limit

    first_target = np.where(hit_target.any(axis=1), np.argmax(hit_target, axis=1), horizon + 1)
    first_dd = np.where(breach_dd.any(axis=1), np.argmax(breach_dd, axis=1), horizon + 1)
    first_daily_step = np.where(
        breach_daily_day.any(axis=1),
        (np.argmax(breach_daily_day, axis=1) + 1) * tpd - 1,
        horizon + 1,
    )

    first_fail = np.minimum(first_dd, first_daily_step)
    passed = int(np.sum((first_target < first_fail) & (first_target <= horizon)))
    failed_dd = int(np.sum((first_dd <= first_daily_step) & (first_dd <= first_target) & (first_dd <= horizon)))
    failed_daily = int(np.sum((first_daily_step < first_dd) & (first_daily_step <= first_target) & (first_daily_step <= horizon)))
    still_open = int(n_paths - passed - failed_dd - failed_daily)

    # Percentile fan curves (downsampled to <= 61 points for crisp chart rendering)
    step_stride = max(1, horizon // 60)
    pts = list(range(0, horizon + 1, step_stride))
    if pts[-1] != horizon:
        pts.append(horizon)
    fan_eq = equity_with_start[:, pts] * starting_cash
    p5, p25, p50, p75, p95 = np.percentile(fan_eq, [5, 25, 50, 75, 95], axis=0)

    # 95% and 99% CVaR on max drawdown
    var95_dd = float(np.percentile(max_dd_per_path, 95))
    var99_dd = float(np.percentile(max_dd_per_path, 99))
    tail_dd = max_dd_per_path[max_dd_per_path >= var95_dd]
    cvar95_dd = float(np.mean(tail_dd)) if len(tail_dd) > 0 else var95_dd

    return {
        "n_paths": int(n_paths),
        "horizon_trades": int(horizon),
        "bootstrap": {
            "method": method,
            "avg_block_size": int(eff_block),
            "auto_block_size": int(auto_block),
            "lag1_return_autocorr": round(rho_r, 4),
            "lag1_abs_return_autocorr": round(rho_abs, 4),
            "drawdown_mode": dd_mode,
        },
        "prop_rules": {
            "profit_target_pct": profit_target_pct,
            "max_drawdown_pct": max_drawdown_pct,
            "daily_loss_limit_pct": daily_loss_limit_pct,
            "drawdown_mode": dd_mode,
        },
        "survival": {
            "pass_prob_pct": round((passed / n_paths) * 100.0, 2),
            "fail_max_dd_pct": round((failed_dd / n_paths) * 100.0, 2),
            "fail_daily_loss_pct": round((failed_daily / n_paths) * 100.0, 2),
            "unresolved_pct": round((still_open / n_paths) * 100.0, 2),
        },
        "drawdown_dist_pct": {
            "median": round(float(np.median(max_dd_per_path)), 2),
            "p95": round(var95_dd, 2),
            "p99": round(var99_dd, 2),
            "cvar95": round(cvar95_dd, 2),
        },
        "terminal_return_pct": {
            "p5": round(float(np.percentile(final_ret_pct, 5)), 2),
            "median": round(float(np.median(final_ret_pct)), 2),
            "p95": round(float(np.percentile(final_ret_pct, 95)), 2),
        },
        "fan_steps": pts,
        "fan_curves": {
            "p5": [round(float(x), 2) for x in p5.tolist()],
            "p25": [round(float(x), 2) for x in p25.tolist()],
            "p50": [round(float(x), 2) for x in p50.tolist()],
            "p75": [round(float(x), 2) for x in p75.tolist()],
            "p95": [round(float(x), 2) for x in p95.tolist()],
        },
    }


def run_slippage_sweep(
    trades: List[Trade],
    starting_cash: float = 100000.0,
    bps_grid: Optional[List[float]] = None,
    trades_per_year: Optional[float] = None,
) -> dict:
    """Stress-test PnL and Sharpe across added per-side execution slippage (in bps)."""
    if len(trades) == 0:
        return {"error": "No trades supplied", "breakeven_slippage_bps_per_side": 0.0, "sweep": []}

    if bps_grid is None:
        bps_grid = [0.0, 2.0, 5.0, 10.0, 15.0, 20.0, 30.0]

    pnls = np.array([t.pnl for t in trades], dtype=float)
    pnls = np.nan_to_num(pnls, nan=0.0, posinf=0.0, neginf=0.0)
    notionals = np.array([t.notional if t.notional > 0 else starting_cash * 0.1 for t in trades], dtype=float)
    total_notional_rt = float(np.sum(notionals) * 2.0)  # round-trip (entry + exit)
    base_net_pnl = float(np.sum(pnls))
    breakeven_bps = (base_net_pnl / (total_notional_rt * 1e-4)) if total_notional_rt > 0 and base_net_pnl > 0 else 0.0

    from .frequency import infer_periods_per_year
    ppy = float(infer_periods_per_year(trades, override=trades_per_year)["periods_per_year"])
    rows = []
    for bps in bps_grid:
        cost = notionals * 2.0 * (bps / 10000.0)
        adj_pnls = pnls - cost
        equity = starting_cash + np.cumsum(adj_pnls)
        prev_equity = np.concatenate([[starting_cash], equity[:-1]])
        valid = prev_equity > 0.0
        depleted_here = not bool(np.all(valid))
        adj_rets = adj_pnls[valid] / prev_equity[valid]
        sd = float(np.std(adj_rets, ddof=1)) if len(adj_rets) > 1 else 0.0
        if len(adj_rets) < 2 or sd <= 1e-12:
            sr_ann = None if depleted_here else 0.0
        else:
            sr_ann = (float(np.mean(adj_rets)) / sd) * math.sqrt(ppy)
        wins = adj_pnls[adj_pnls > 0]
        losses = adj_pnls[adj_pnls < 0]
        pf = (float(np.sum(wins)) / abs(float(np.sum(losses)))) if len(losses) > 0 and abs(float(np.sum(losses))) > 1e-9 else (99.0 if len(wins) > 0 else 0.0)
        rows.append({
            "slippage_bps_per_side": bps,
            "added_cost_usd": round(float(np.sum(cost)), 2),
            "net_pnl_usd": round(float(np.sum(adj_pnls)), 2),
            "return_pct": round((float(np.sum(adj_pnls)) / max(starting_cash, 1.0)) * 100.0, 3),
            "sharpe_annualized": None if sr_ann is None else round(sr_ann, 3),
            "profit_factor": round(pf, 3),
        })

    return {
        "breakeven_slippage_bps_per_side": round(breakeven_bps, 2),
        "periods_per_year": round(ppy, 4),
        "sweep": rows,
    }


def compute_live_drift(
    backtest_trades: List[Trade],
    live_trades: List[Trade],
    starting_cash: float = 100000.0,
) -> dict:
    """Compare live trade stream against backtest baseline for statistical regime/execution drift."""
    if len(backtest_trades) < 3 or len(live_trades) < 3:
        return {"status": "INSUFFICIENT_DATA", "alert": False}

    bt = np.array([t.pnl / max(starting_cash, 1.0) for t in backtest_trades], dtype=float)
    lv = np.array([t.pnl / max(starting_cash, 1.0) for t in live_trades], dtype=float)
    bt = np.nan_to_num(bt, nan=0.0, posinf=0.0, neginf=0.0)
    lv = np.nan_to_num(lv, nan=0.0, posinf=0.0, neginf=0.0)

    bt_mean, bt_std = float(np.mean(bt)), max(float(np.std(bt, ddof=1)), 1e-9)
    lv_mean, lv_std = float(np.mean(lv)), max(float(np.std(lv, ddof=1)), 1e-9)

    se = math.sqrt((bt_std ** 2) / len(bt) + (lv_std ** 2) / len(lv))
    z_mean = (lv_mean - bt_mean) / max(se, 1e-9)

    # Two-sample empirical KS statistic
    grid = np.sort(np.concatenate([bt, lv]))
    cdf_bt = np.searchsorted(np.sort(bt), grid, side="right") / len(bt)
    cdf_lv = np.searchsorted(np.sort(lv), grid, side="right") / len(lv)
    ks_stat = float(np.max(np.abs(cdf_bt - cdf_lv)))
    # Approximate KS critical value at alpha = 0.05
    ks_crit = 1.36 * math.sqrt((len(bt) + len(lv)) / (len(bt) * len(lv)))

    bt_wr = float(np.mean(bt > 0)) * 100.0
    lv_wr = float(np.mean(lv > 0)) * 100.0

    alert = (z_mean <= -1.96) or (ks_stat > ks_crit and lv_mean < bt_mean)
    status = "DRIFT ALERT — LIVE DEGRADATION" if alert else "WITHIN BACKTEST ENVELOPE"

    return {
        "status": status,
        "alert": bool(alert),
        "backtest_n": len(bt),
        "live_n": len(lv),
        "backtest_mean_bps": round(bt_mean * 10000.0, 2),
        "live_mean_bps": round(lv_mean * 10000.0, 2),
        "mean_shift_z": round(z_mean, 3),
        "ks_statistic": round(ks_stat, 3),
        "ks_critical_95": round(ks_crit, 3),
        "backtest_win_rate_pct": round(bt_wr, 2),
        "live_win_rate_pct": round(lv_wr, 2),
    }


from .regime import compute_regime_attribution  # noqa: E402,F401
from .propfirm import PROP_FIRM_PRESETS, simulate_prop_firm_days, wilson_interval  # noqa: E402,F401
