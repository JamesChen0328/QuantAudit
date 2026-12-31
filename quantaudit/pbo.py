"""Probability of Backtest Overfitting (PBO) via Combinatorial Purged Cross-Validation (CPCV / CSCV).

Implements:
- Bailey, Borwein, Lopez de Prado & Zhu (2015, 2017) Combinatorial Symmetric Cross-Validation
  extended with boundary purging and OOS embargoing (CPCV).
- Multi-trial PBO (`compute_pbo_cpcv`): evaluates C(S, S/2) IS/OOS splits across M strategy trials,
  computing relative OOS ranks, rank logits lambda_c = ln(w_c / (1 - w_c)), PBO = Pr(lambda_c < 0),
  OOS probability of loss, performance degradation slope, and Spearman rank correlation.
- Single-strategy CPCV stability (`compute_cpcv_stability`): evaluates combinatorial purged/embargoed
  IS/OOS Sharpe distribution for a single trade-return stream.
"""

from __future__ import annotations

import itertools
import math
from typing import List, Optional, Sequence

import numpy as np


def _sharpe_vec(mat: np.ndarray) -> np.ndarray:
    """Column-wise per-period Sharpe ratio for a 2D array (T, M)."""
    if mat.shape[0] < 2:
        return np.zeros(mat.shape[1], dtype=float)
    mu = np.mean(mat, axis=0)
    sd = np.std(mat, axis=0, ddof=1)
    out = np.zeros_like(mu, dtype=float)
    mask = sd > 1e-12
    out[mask] = mu[mask] / sd[mask]
    return out


def _sortino_vec(mat: np.ndarray) -> np.ndarray:
    """Column-wise per-period Sortino ratio (MAR=0 downside semi-deviation)."""
    if mat.shape[0] < 2:
        return np.zeros(mat.shape[1], dtype=float)
    mu = np.mean(mat, axis=0)
    downside_sq = np.minimum(mat, 0.0) ** 2
    down_dev = np.sqrt(np.mean(downside_sq, axis=0))
    out = np.zeros_like(mu, dtype=float)
    mask = down_dev > 1e-12
    out[mask] = mu[mask] / down_dev[mask]
    return out


def _midranks(values: np.ndarray) -> np.ndarray:
    """1-based average (mid) ranks in ascending order, tie-safe."""
    n = len(values)
    order = np.argsort(values, kind="mergesort")
    sorted_vals = values[order]
    ranks = np.empty(n, dtype=float)
    i = 0
    while i < n:
        j = i
        while j + 1 < n and sorted_vals[j + 1] == sorted_vals[i]:
            j += 1
        avg_rank = 0.5 * (i + j) + 1.0
        ranks[order[i : j + 1]] = avg_rank
        i = j + 1
    return ranks


def _spearman_corr(x: np.ndarray, y: np.ndarray) -> float:
    """Spearman rank correlation between two 1D arrays."""
    if len(x) < 2:
        return 0.0
    rx = _midranks(x)
    ry = _midranks(y)
    rx = rx - np.mean(rx)
    ry = ry - np.mean(ry)
    denom = float(np.sqrt(np.sum(rx * rx) * np.sum(ry * ry)))
    if denom <= 1e-12:
        return 0.0
    return float(np.sum(rx * ry) / denom)


def _sample_combinations(
    n_splits: int, half: int, max_combinations: int, seed: int
) -> List[tuple[int, ...]]:
    """Return all C(S, S/2) combinations, or a deterministic sample when C(S, S/2) > max_combinations."""
    total = math.comb(n_splits, half)
    if total <= max_combinations:
        return list(itertools.combinations(range(n_splits), half))
    rng = np.random.default_rng(seed)
    seen: set[tuple[int, ...]] = set()
    combos: List[tuple[int, ...]] = []
    while len(combos) < max_combinations:
        c = tuple(sorted(int(x) for x in rng.choice(n_splits, size=half, replace=False)))
        if c not in seen:
            seen.add(c)
            combos.append(c)
    return combos


def _build_purged_embargoed_indices(
    block_slices: Sequence[tuple[int, int]],
    is_blocks: set[int],
    purge_bars: int,
    embargo_bars: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Build IS and OOS observation indices with purging and embargoing at IS/OOS boundaries.

    Purging: trims `purge_bars` observations from any edge of an IS block directly adjacent
    to an OOS block (prevents holding-period / label overlap leakage).
    Embargoing: trims `embargo_bars` observations from the start of any OOS block immediately
    following an IS block (prevents serial-correlation leakage into OOS).
    """
    n_splits = len(block_slices)
    is_parts: List[np.ndarray] = []
    oos_parts: List[np.ndarray] = []

    for b_idx, (start, end) in enumerate(block_slices):
        if b_idx in is_blocks:
            s, e = start, end
            if purge_bars > 0:
                if b_idx > 0 and (b_idx - 1) not in is_blocks:
                    s = min(e, s + purge_bars)
                if b_idx + 1 < n_splits and (b_idx + 1) not in is_blocks:
                    e = max(s, e - purge_bars)
            if e > s:
                is_parts.append(np.arange(s, e, dtype=int))
        else:
            s, e = start, end
            if embargo_bars > 0 and b_idx > 0 and (b_idx - 1) in is_blocks:
                s = min(e, s + embargo_bars)
            if e > s:
                oos_parts.append(np.arange(s, e, dtype=int))

    is_idx = np.concatenate(is_parts) if is_parts else np.empty(0, dtype=int)
    oos_idx = np.concatenate(oos_parts) if oos_parts else np.empty(0, dtype=int)
    return is_idx, oos_idx


def compute_pbo_cpcv(
    returns_matrix: np.ndarray | Sequence[Sequence[float]],
    n_splits: Optional[int] = None,
    purge_bars: int = 0,
    embargo_bars: int = 0,
    max_combinations: int = 1000,
    metric: str = "sharpe",
    seed: int = 42,
) -> dict:
    """Compute Probability of Backtest Overfitting (PBO) via Combinatorial Purged Cross-Validation.

    Args:
        returns_matrix: 2D array of shape (T, M) with T periods and M >= 2 strategy trials.
        n_splits: Even number of chronological partitions S >= 4. Auto-chosen if None.
        purge_bars: Observations purged from IS edges adjacent to OOS blocks (>= 0).
        embargo_bars: Observations embargoed from start of OOS blocks after IS blocks (>= 0).
        max_combinations: Cap on evaluated C(S, S/2) splits for runtime bounding.
        metric: Performance criterion: "sharpe" (default), "sortino", or "mean".
        seed: RNG seed when subsampling combinations.
    """
    mat = np.asarray(returns_matrix, dtype=float)
    if mat.ndim != 2:
        return {"error": "returns_matrix must be 2D with shape (T, M)"}
    n_obs, n_trials = mat.shape
    if n_trials < 2:
        return {"error": "PBO requires at least 2 strategy trials (M >= 2)", "n_trials": int(n_trials)}
    if n_obs < 16:
        return {"error": "PBO requires at least 16 observations (T >= 16)", "n_obs": int(n_obs)}
    if not np.all(np.isfinite(mat)):
        mat = np.nan_to_num(mat, nan=0.0, posinf=0.0, neginf=0.0)

    if n_splits is None:
        n_splits = min(16, max(4, 2 * (n_obs // 8)))
    if n_splits % 2 != 0:
        n_splits -= 1
    n_splits = max(4, min(n_splits, 2 * (n_obs // 4)))
    half = n_splits // 2

    purge_bars = max(0, int(purge_bars))
    embargo_bars = max(0, int(embargo_bars))

    edges = np.linspace(0, n_obs, n_splits + 1, dtype=int)
    block_slices = [(int(edges[i]), int(edges[i + 1])) for i in range(n_splits)]

    combos = _sample_combinations(n_splits, half, max_combinations=max_combinations, seed=seed)

    metric_key = metric.lower()
    if metric_key == "sharpe":
        scorer = _sharpe_vec
    elif metric_key == "sortino":
        scorer = _sortino_vec
    elif metric_key == "mean":
        scorer = lambda a: np.mean(a, axis=0) if a.shape[0] > 0 else np.zeros(a.shape[1])
    else:
        return {"error": f"Unsupported metric '{metric}'. Use 'sharpe', 'sortino', or 'mean'."}

    logits: List[float] = []
    is_best_scores: List[float] = []
    oos_selected_scores: List[float] = []
    spearman_corrs: List[float] = []

    for combo in combos:
        is_idx, oos_idx = _build_purged_embargoed_indices(
            block_slices, set(combo), purge_bars=purge_bars, embargo_bars=embargo_bars
        )
        if len(is_idx) < 2 or len(oos_idx) < 2:
            continue

        r_is = scorer(mat[is_idx])
        r_oos = scorer(mat[oos_idx])

        best_m = int(np.argmax(r_is))
        oos_ranks = _midranks(r_oos)
        w_c = float(oos_ranks[best_m]) / float(n_trials + 1)
        w_c = min(max(w_c, 1e-9), 1.0 - 1e-9)
        lam = math.log(w_c / (1.0 - w_c))

        logits.append(lam)
        is_best_scores.append(float(r_is[best_m]))
        oos_selected_scores.append(float(r_oos[best_m]))
        spearman_corrs.append(_spearman_corr(r_is, r_oos))

    n_eval = len(logits)
    if n_eval == 0:
        return {"error": "Purge/embargo settings left no valid IS/OOS splits"}

    logits_arr = np.array(logits, dtype=float)
    is_arr = np.array(is_best_scores, dtype=float)
    oos_arr = np.array(oos_selected_scores, dtype=float)

    pbo = float(np.mean(logits_arr < 0.0) + 0.5 * np.mean(logits_arr == 0.0))
    prob_loss_oos = float(np.mean(oos_arr < 0.0))

    is_var = float(np.var(is_arr))
    if is_var > 1e-12:
        deg_slope = float(np.cov(is_arr, oos_arr, ddof=0)[0, 1] / is_var)
        deg_intercept = float(np.mean(oos_arr) - deg_slope * np.mean(is_arr))
    else:
        deg_slope = 0.0
        deg_intercept = float(np.mean(oos_arr))

    if pbo < 0.25:
        verdict = "LOW OVERFIT RISK"
    elif pbo < 0.50:
        verdict = "MODERATE OVERFIT RISK"
    else:
        verdict = "HIGH OVERFIT RISK"

    hist_counts, hist_edges = np.histogram(logits_arr, bins=min(15, max(5, n_eval // 5)))

    return {
        "pbo": round(pbo, 4),
        "pbo_pct": round(pbo * 100.0, 2),
        "prob_loss_oos_pct": round(prob_loss_oos * 100.0, 2),
        "n_obs": int(n_obs),
        "n_trials": int(n_trials),
        "n_splits": int(n_splits),
        "n_combinations_evaluated": int(n_eval),
        "purge_bars": int(purge_bars),
        "embargo_bars": int(embargo_bars),
        "metric": metric_key,
        "mean_is_best_score": round(float(np.mean(is_arr)), 4),
        "mean_oos_selected_score": round(float(np.mean(oos_arr)), 4),
        "degradation_slope": round(deg_slope, 4),
        "degradation_intercept": round(deg_intercept, 4),
        "mean_rank_correlation": round(float(np.mean(spearman_corrs)), 4),
        "logit_summary": {
            "mean": round(float(np.mean(logits_arr)), 4),
            "median": round(float(np.median(logits_arr)), 4),
            "p5": round(float(np.percentile(logits_arr, 5)), 4),
            "p95": round(float(np.percentile(logits_arr, 95)), 4),
        },
        "logit_histogram": {
            "counts": [int(c) for c in hist_counts.tolist()],
            "bin_edges": [round(float(e), 3) for e in hist_edges.tolist()],
        },
        "verdict": verdict,
    }


def compute_cpcv_stability(
    returns: np.ndarray | Sequence[float],
    n_splits: Optional[int] = None,
    purge_bars: int = 1,
    embargo_bars: int = 1,
    max_combinations: int = 500,
    seed: int = 42,
) -> dict:
    """Single-strategy Combinatorial Purged Cross-Validation (CPCV) stability diagnostic."""
    r = np.asarray(returns, dtype=float)
    r = r[np.isfinite(r)]
    n_obs = len(r)
    if n_obs < 16:
        return {
            "status": "INSUFFICIENT_DATA",
            "n_obs": int(n_obs),
            "min_obs_required": 16,
        }

    if n_splits is None:
        n_splits = min(10, max(4, 2 * (n_obs // 10)))
    if n_splits % 2 != 0:
        n_splits -= 1
    n_splits = max(4, min(n_splits, 2 * (n_obs // 4)))
    half = n_splits // 2

    min_block = n_obs // n_splits
    eff_purge = min(max(0, int(purge_bars)), max(0, (min_block - 2) // 2))
    eff_embargo = min(max(0, int(embargo_bars)), max(0, min_block - 2))

    edges = np.linspace(0, n_obs, n_splits + 1, dtype=int)
    block_slices = [(int(edges[i]), int(edges[i + 1])) for i in range(n_splits)]
    combos = _sample_combinations(n_splits, half, max_combinations=max_combinations, seed=seed)

    is_srs: List[float] = []
    oos_srs: List[float] = []
    retentions: List[float] = []

    for combo in combos:
        is_idx, oos_idx = _build_purged_embargoed_indices(
            block_slices, set(combo), purge_bars=eff_purge, embargo_bars=eff_embargo
        )
        if len(is_idx) < 2 or len(oos_idx) < 2:
            continue
        ri = r[is_idx]
        ro = r[oos_idx]
        sd_i = float(np.std(ri, ddof=1))
        sd_o = float(np.std(ro, ddof=1))
        sr_i = float(np.mean(ri)) / sd_i if sd_i > 1e-12 else 0.0
        sr_o = float(np.mean(ro)) / sd_o if sd_o > 1e-12 else 0.0
        is_srs.append(sr_i)
        oos_srs.append(sr_o)
        if abs(sr_i) > 1e-6:
            retentions.append(sr_o / sr_i)

    if not oos_srs:
        return {"status": "INSUFFICIENT_DATA", "n_obs": int(n_obs)}

    is_arr = np.array(is_srs, dtype=float)
    oos_arr = np.array(oos_srs, dtype=float)
    prob_oos_neg = float(np.mean(oos_arr < 0.0)) * 100.0
    med_retention = float(np.median(retentions)) if retentions else 0.0

    return {
        "status": "OK",
        "n_splits": int(n_splits),
        "n_combinations": int(len(oos_arr)),
        "purge_bars": int(eff_purge),
        "embargo_bars": int(eff_embargo),
        "is_sharpe_median": round(float(np.median(is_arr)), 4),
        "oos_sharpe_p5": round(float(np.percentile(oos_arr, 5)), 4),
        "oos_sharpe_median": round(float(np.median(oos_arr)), 4),
        "oos_sharpe_p95": round(float(np.percentile(oos_arr, 95)), 4),
        "prob_oos_negative_pct": round(prob_oos_neg, 2),
        "median_oos_to_is_retention": round(med_retention, 3),
    }


__all__ = [
    "compute_pbo_cpcv",
    "compute_cpcv_stability",
    "_build_purged_embargoed_indices",
]
