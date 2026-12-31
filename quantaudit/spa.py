"""Hansen (2005) test for Superior Predictive Ability, benchmark = zero.

Null hypothesis: the best of k strategy versions has no edge over zero,
i.e. max_k E[r_k] <= 0.
"""

from __future__ import annotations

import math
from typing import Optional

import numpy as np

from .risk import _sample_bootstrap_indices, estimate_optimal_block_size

MIN_PERIODS = 10


def spa_test(returns_matrix, n_boot: int = 2000, seed: int = 42,
             block_size: Optional[int] = None) -> dict:
    """Hansen SPA test of max_k E[r_k] <= 0 for a T x k matrix of per-period returns.

    Stationary bootstrap (Politis & Romano, 1994) with the Politis-White style
    block length from risk.estimate_optimal_block_size applied to the
    cross-sectional mean return series, unless block_size is given.
    """
    mat = np.asarray(returns_matrix, dtype=float)
    if mat.ndim != 2:
        return {"status": "NA", "reason": "SPA needs a 2-D matrix (T periods x k versions)."}
    T, k = mat.shape
    if k < 1:
        return {"status": "NA", "reason": "SPA needs at least 1 strategy version."}
    if T < MIN_PERIODS:
        return {"status": "NA", "reason": f"SPA needs at least {MIN_PERIODS} periods; found {T}."}
    if not np.all(np.isfinite(mat)):
        return {"status": "NA", "reason": "SPA needs finite returns."}

    means = mat.mean(axis=0)
    if block_size is None:
        b, _, _ = estimate_optimal_block_size(mat.mean(axis=1))
    else:
        b = max(1, int(block_size))
    rng = np.random.default_rng(seed)
    idx = _sample_bootstrap_indices(rng, T, int(n_boot), T, method="stationary", block_size=b)
    boot_means = np.empty((int(n_boot), k))
    for i in range(int(n_boot)):
        boot_means[i] = mat[idx[i]].mean(axis=0)
    omega = math.sqrt(T) * boot_means.std(axis=0, ddof=1)  # std of sqrt(T) * mean
    omega = np.where(omega > 1e-15, omega, np.inf)

    stat_k = math.sqrt(T) * means / omega
    t_spa = max(float(np.max(stat_k)), 0.0)

    thresh = -math.sqrt(2.0 * math.log(math.log(T))) if T > math.e else -math.inf
    g = {
        "lower": np.maximum(means, 0.0),
        "consistent": np.where(stat_k >= thresh, means, 0.0),
        "upper": means,
    }
    pvals = {}
    for name, gk in g.items():
        z = math.sqrt(T) * (boot_means - gk[None, :]) / omega[None, :]
        tb = np.maximum(z.max(axis=1), 0.0)
        pvals[name] = float(np.mean(tb >= t_spa))
    best = int(np.argmax(means))
    return {
        "status": "OK",
        "reason": "",
        "n_periods": int(T),
        "n_versions": int(k),
        "n_boot": int(n_boot),
        "seed": int(seed),
        "block_size": int(b),
        "bootstrap": "stationary",
        "test_statistic": t_spa,
        "best_version_index": best,
        "best_version_mean": float(means[best]),
        "p_value_consistent": pvals["consistent"],
        "p_value_lower": pvals["lower"],
        "p_value_upper": pvals["upper"],
        "null": "the best version has no edge over zero: max_k E[r_k] <= 0",
    }
