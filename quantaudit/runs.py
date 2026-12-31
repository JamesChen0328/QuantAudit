"""Wald-Wolfowitz runs test on the win/loss sequence and losing-streak probability."""

from __future__ import annotations

import math
from typing import Optional

import numpy as np

from .stats_utils import norm_cdf

MIN_EACH_SIDE = 5


def losing_streak_probability(n: int, streak: int, p_loss: float) -> float:
    """Exact P(longest losing streak >= `streak`) in n i.i.d. trades with loss probability p_loss.

    Recursion over states j = current losing run length (0..streak-1):
    f_{t+1}(0) = (1 - p) * sum_j f_t(j); f_{t+1}(j+1) = p * f_t(j).
    """
    if streak <= 0:
        return 1.0
    if streak > n:
        return 0.0
    f = np.zeros(streak)
    f[0] = 1.0
    for _ in range(n):
        g = np.zeros(streak)
        g[0] = (1.0 - p_loss) * f.sum()
        g[1:] = p_loss * f[:-1]
        f = g
    return float(max(0.0, min(1.0, 1.0 - f.sum())))


def runs_test(trades) -> dict:
    trades = list(trades) if trades is not None else []
    signs = []
    for t in trades:
        try:
            p = float(t.pnl)
        except (TypeError, ValueError):
            p = 0.0
        if not math.isfinite(p) or abs(p) <= 1e-9:
            continue
        signs.append(1 if p > 0 else -1)
    n1 = sum(1 for s in signs if s > 0)
    n2 = len(signs) - n1
    longest = cur = 0
    for s in signs:
        cur = cur + 1 if s < 0 else 0
        longest = max(longest, cur)
    base = {"n_wins": n1, "n_losses": n2, "n_excluded_breakeven": len(trades) - len(signs),
            "longest_losing_streak": int(longest)}
    if n1 < MIN_EACH_SIDE or n2 < MIN_EACH_SIDE:
        return {"status": "NA", "reason": (f"Runs test needs at least {MIN_EACH_SIDE} wins and {MIN_EACH_SIDE} losses "
                                         f"(breakevens excluded); found {n1} wins and {n2} losses."), **base}
    runs = 1 + sum(1 for a, b in zip(signs, signs[1:]) if a != b)
    N = n1 + n2
    exp_runs = 1.0 + 2.0 * n1 * n2 / N
    var = 2.0 * n1 * n2 * (2.0 * n1 * n2 - N) / (N * N * (N - 1.0))
    z = (runs - exp_runs) / math.sqrt(var)
    p = 2.0 * (1.0 - norm_cdf(abs(z)))
    p_loss = n2 / N
    streak_prob = losing_streak_probability(N, longest, p_loss) if longest > 0 else 1.0
    return {
        "status": "OK", "reason": "", **base,
        "runs": int(runs),
        "expected_runs": exp_runs,
        "z": z,
        "p_value_two_sided": p,
        "loss_rate": p_loss,
        "losing_streak_probability": streak_prob,
        "streak_probability_method": "exact recursion",
    }
