"""Shared distribution-moment estimators.

One definition of skewness and kurtosis for the whole engine, matching the
practical-metrics convention and the moment inputs of the Probabilistic Sharpe
Ratio (Bailey & Lopez de Prado, 2012):

- skewness: bias-corrected sample skewness
  G1 = sqrt(n * (n - 1)) / (n - 2) * m3 / m2 ** 1.5
- kurtosis: Pearson (non-excess) kurtosis m4 / m2 ** 2, normal = 3
- excess kurtosis: Pearson kurtosis - 3

where m_k = mean((x - mean(x)) ** k) are the central moments.
"""

from __future__ import annotations

import math
from typing import Optional, Tuple

import numpy as np


def sample_moments(x) -> Tuple[Optional[float], Optional[float]]:
    """Return (sample skewness, Pearson kurtosis) or (None, None) if undefined.

    Undefined when the series is constant. Skewness also needs n >= 3; with exactly
    2 observations skewness is None while kurtosis is still returned.
    """
    arr = np.asarray(x, dtype=float)
    arr = arr[np.isfinite(arr)]
    n = len(arr)
    if n < 2:
        return None, None
    centered = arr - float(np.mean(arr))
    m2 = float(np.mean(centered ** 2))
    if not (m2 > 0.0) or float(np.max(arr) - np.min(arr)) <= 0.0:
        return None, None
    kurt = float(np.mean(centered ** 4)) / (m2 ** 2)
    if n < 3:
        return None, float(kurt)
    g1 = float(np.mean(centered ** 3)) / m2 ** 1.5
    skew = math.sqrt(n * (n - 1)) / (n - 2) * g1
    return float(skew), float(kurt)


def skew_kurtosis(x, default_skew: float = 0.0, default_kurt: float = 3.0) -> Tuple[float, float]:
    """sample_moments with normal-distribution defaults (skew 0, kurtosis 3) when undefined."""
    skew, kurt = sample_moments(x)
    if kurt is None:
        return default_skew, default_kurt
    return (default_skew if skew is None else skew), max(kurt, 1.0)
