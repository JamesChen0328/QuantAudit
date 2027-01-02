"""Multi-version strategy analysis on a T x k return matrix.

Combines full CSCV PBO (reusing quantaudit.pbo), degradation slope, probability
of OOS loss, and dispersion/rank-stability metrics that remain well-defined
near zero mean (avoiding coefficient of variation). Never computes pseudo-PBO
for a single strategy.
"""

from __future__ import annotations

import math
from typing import Optional

import numpy as np

from .pbo import (
    _build_purged_embargoed_indices,
    _sample_combinations,
    _spearman_corr,
    compute_pbo_cpcv,
)
from .spa import spa_test


def _sharpe_ratio_1d(x: np.ndarray) -> float:
    if len(x) < 2:
        return 0.0
    sd = float(np.std(x, ddof=1))
    return float(np.mean(x)) / sd if sd > 1e-12 else 0.0


def _col_sharpes(mat: np.ndarray) -> np.ndarray:
    k = mat.shape[1]
    out = np.zeros(k, dtype=float)
    for j in range(k):
        out[j] = _sharpe_ratio_1d(mat[:, j])
    return out


def compute_multi_version_analysis(
    returns_matrix: np.ndarray,
    n_splits: int = 10,
    purge_bars: int = 1,
    embargo_bars: int = 1,
    max_combinations: int = 500,
    seed: int = 42,
) -> dict:
    """Run full multi-version overfitting and sensitivity analysis on a T x k matrix.

    Strictly requires k >= 2 versions; never fabricates a single-strategy PBO.
    """
    mat = np.asarray(returns_matrix, dtype=float)
    if mat.ndim != 2:
        return {
            "status": "NA",
            "reason": "Multi-version analysis requires a 2D (T x k) matrix of period returns.",
        }
    t_len, k = mat.shape
    if k < 2:
        return {
            "status": "NA",
            "reason": (
                f"Multi-version analysis requires at least 2 strategy versions (columns); "
                f"found {k}. PBO is never computed for a single strategy."
            ),
            "n_periods": int(t_len),
            "n_versions": int(k),
        }
    if t_len < 16:
        return {
            "status": "NA",
            "reason": f"Multi-version CSCV analysis requires at least 16 periods; found {t_len}.",
            "n_periods": int(t_len),
            "n_versions": int(k),
        }
    if not np.all(np.isfinite(mat)):
        mat = np.nan_to_num(mat, nan=0.0, posinf=0.0, neginf=0.0)

    # 1. Full CSCV PBO (reusing pbo.py)
    pbo_res = compute_pbo_cpcv(
        mat,
        n_splits=n_splits,
        purge_bars=purge_bars,
        embargo_bars=embargo_bars,
        max_combinations=max_combinations,
        seed=seed,
    )
    if "error" in pbo_res:
        return {
            "status": "NA",
            "reason": pbo_res["error"],
            "n_periods": int(t_len),
            "n_versions": int(k),
        }

    # 2. Probability of OOS loss across the exact same CSCV combinations
    eff_splits = int(pbo_res["n_splits"])
    half = eff_splits // 2
    eff_purge = int(pbo_res["purge_bars"])
    eff_embargo = int(pbo_res["embargo_bars"])

    block_size = t_len // eff_splits
    block_slices = [
        (i * block_size, (i + 1) * block_size if i < eff_splits - 1 else t_len)
        for i in range(eff_splits)
    ]
    combos = _sample_combinations(eff_splits, half, max_combinations, seed)
    oos_selected_sharpes = []
    oos_selected_means = []
    for is_tuple in combos:
        is_idx, oos_idx = _build_purged_embargoed_indices(
            block_slices, set(is_tuple), eff_purge, eff_embargo
        )
        if len(is_idx) < 4 or len(oos_idx) < 4:
            continue
        is_sub = mat[is_idx, :]
        oos_sub = mat[oos_idx, :]
        is_sr = _col_sharpes(is_sub)
        n_star = int(np.argmax(is_sr))
        oos_selected_sharpes.append(_sharpe_ratio_1d(oos_sub[:, n_star]))
        oos_selected_means.append(float(np.mean(oos_sub[:, n_star])))

    oos_sr_arr = np.asarray(oos_selected_sharpes, dtype=float)
    oos_mean_arr = np.asarray(oos_selected_means, dtype=float)
    prob_oos_loss_sharpe = float(np.mean(oos_sr_arr < 0.0) * 100.0) if len(oos_sr_arr) else None
    prob_oos_loss_mean = float(np.mean(oos_mean_arr < 0.0) * 100.0) if len(oos_mean_arr) else None

    # 3. Robust sensitivity measures across versions (well-defined near zero mean; no CV)
    full_sharpes = _col_sharpes(mat)
    full_means = np.mean(mat, axis=0)
    share_pos_sharpe = float(np.mean(full_sharpes > 0.0) * 100.0)
    share_pos_mean = float(np.mean(full_means > 0.0) * 100.0)
    q25, med, q75 = [float(x) for x in np.percentile(full_sharpes, [25, 50, 75])]
    iqr = q75 - q25

    # Chronological half-split rank stability
    mid = t_len // 2
    first_sr = _col_sharpes(mat[:mid, :])
    second_sr = _col_sharpes(mat[mid:, :])
    half_spearman = _spearman_corr(first_sr, second_sr)
    top_first_idx = int(np.argmax(first_sr))
    # 1 = best in second half, k = worst
    order_second = np.argsort(-second_sr, kind="stable")
    top_second_rank = int(np.where(order_second == top_first_idx)[0][0]) + 1
    top_second_pct = float((k - top_second_rank) / max(k - 1, 1) * 100.0)

    # 4. SPA test (reusing spa.py)
    spa_res = spa_test(mat, seed=seed)

    return {
        "status": "OK",
        "reason": "",
        "n_periods": int(t_len),
        "n_versions": int(k),
        "cscv_pbo": pbo_res,
        "pbo_pct": pbo_res["pbo_pct"],
        "degradation_slope": pbo_res["degradation_slope"],
        "degradation_intercept": pbo_res["degradation_intercept"],
        "mean_rank_correlation": pbo_res["mean_rank_correlation"],
        "prob_oos_loss_pct": None if prob_oos_loss_sharpe is None else round(prob_oos_loss_sharpe, 2),
        "prob_oos_loss_mean_pct": None if prob_oos_loss_mean is None else round(prob_oos_loss_mean, 2),
        "sensitivity": {
            "method_note": (
                "Uses share of positive versions, Sharpe IQR, and half-split rank correlation "
                "rather than coefficient of variation, which is unstable near zero mean."
            ),
            "share_positive_sharpe_pct": round(share_pos_sharpe, 2),
            "share_positive_mean_pct": round(share_pos_mean, 2),
            "sharpe_distribution": {
                "min": round(float(np.min(full_sharpes)), 4),
                "q25": round(q25, 4),
                "median": round(med, 4),
                "q75": round(q75, 4),
                "max": round(float(np.max(full_sharpes)), 4),
                "iqr": round(iqr, 4),
            },
            "rank_stability": {
                "half_split_spearman": round(float(half_spearman), 4),
                "top_first_half_version_index": top_first_idx,
                "top_first_half_second_half_rank": top_second_rank,
                "top_first_half_second_half_percentile": round(top_second_pct, 2),
                "top_first_half_second_half_sharpe": round(float(second_sr[top_first_idx]), 4),
            },
        },
        "spa": spa_res,
    }
