"""Time concentration diagnostics: best 3 months and best quarter vs permutation baseline.

Pure statistical description of the supplied trades; no signals or advice.
"""

from __future__ import annotations

import math
from typing import List, Optional

import numpy as np

from .practical import _parse_date

MIN_MONTHS_FOR_BEST_3 = 4
MIN_QUARTERS_FOR_BEST_Q = 2
DEFAULT_N_PERMS = 1000
DEFAULT_SEED = 42
DEFAULT_ALPHA = 0.05
DEFAULT_FLAG_SHARE_PCT = 50.0


def _top_k_share(group_sums: np.ndarray, k: int, net_pnl: float) -> float:
    if len(group_sums) <= k:
        return float(np.sum(group_sums)) / net_pnl * 100.0
    top_vals = np.partition(group_sums, -k)[-k:]
    return float(np.sum(top_vals)) / net_pnl * 100.0


def compute_time_concentration(
    trades: List,
    starting_cash: float = 100000.0,
    n_perms: int = DEFAULT_N_PERMS,
    seed: int = DEFAULT_SEED,
    alpha: float = DEFAULT_ALPHA,
    flag_share_threshold_pct: float = DEFAULT_FLAG_SHARE_PCT,
) -> dict:
    """Measure share of net profit from the best 3 months and best quarter,
    compared against a seeded permutation baseline preserving trades-per-period counts."""
    trades = list(trades) if trades is not None else []
    n = len(trades)
    if n == 0:
        return {
            "status": "NA",
            "reason": "No trades supplied.",
            "flagged": False,
            "best_3_months": {"status": "NA", "reason": "No trades supplied."},
            "best_quarter": {"status": "NA", "reason": "No trades supplied."},
        }

    pnls = np.array(
        [float(t.pnl) if t.pnl is not None and math.isfinite(float(t.pnl)) else 0.0 for t in trades],
        dtype=float,
    )
    net_pnl = float(np.sum(pnls))
    if net_pnl <= 1e-9:
        reason = "Net P&L is at or below zero; profit concentration shares are undefined."
        return {
            "status": "NA",
            "reason": reason,
            "n_trades": int(n),
            "net_pnl_usd": round(net_pnl, 2),
            "flagged": False,
            "best_3_months": {"status": "NA", "reason": reason},
            "best_quarter": {"status": "NA", "reason": reason},
        }

    dates = [_parse_date(getattr(t, "timestamp", None)) for t in trades]
    valid_idx = [i for i, d in enumerate(dates) if d is not None]
    if len(valid_idx) < 2:
        reason = "Time concentration needs parseable dates on trades."
        return {
            "status": "NA",
            "reason": reason,
            "n_trades": int(n),
            "net_pnl_usd": round(net_pnl, 2),
            "flagged": False,
            "best_3_months": {"status": "NA", "reason": reason},
            "best_quarter": {"status": "NA", "reason": reason},
        }

    dated_pnls = pnls[valid_idx]
    dated_net = float(np.sum(dated_pnls))
    if dated_net <= 1e-9:
        reason = "Dated-trade net P&L is at or below zero; profit concentration shares are undefined."
        return {
            "status": "NA",
            "reason": reason,
            "n_trades": int(len(valid_idx)),
            "net_pnl_usd": round(dated_net, 2),
            "flagged": False,
            "best_3_months": {"status": "NA", "reason": reason},
            "best_quarter": {"status": "NA", "reason": reason},
        }

    month_keys = [f"{dates[i].year:04d}-{dates[i].month:02d}" for i in valid_idx]
    quarter_keys = [f"{dates[i].year:04d}-Q{(dates[i].month - 1) // 3 + 1}" for i in valid_idx]

    uniq_months = sorted(set(month_keys))
    uniq_quarters = sorted(set(quarter_keys))
    month_to_idx = {m: idx for idx, m in enumerate(uniq_months)}
    quarter_to_idx = {q: idx for idx, q in enumerate(uniq_quarters)}
    m_codes = np.array([month_to_idx[m] for m in month_keys], dtype=np.int64)
    q_codes = np.array([quarter_to_idx[q] for q in quarter_keys], dtype=np.int64)

    n_months = len(uniq_months)
    n_quarters = len(uniq_quarters)
    n_perms_eff = max(100, int(n_perms))

    do_months = n_months >= MIN_MONTHS_FOR_BEST_3
    do_quarters = n_quarters >= MIN_QUARTERS_FOR_BEST_Q

    if not do_months and not do_quarters:
        reason = (
            f"Log spans {n_months} month(s) and {n_quarters} quarter(s); need at least "
            f"{MIN_MONTHS_FOR_BEST_3} months for best-3-month share or {MIN_QUARTERS_FOR_BEST_Q} "
            f"quarters for best-quarter share."
        )
        return {
            "status": "NA",
            "reason": reason,
            "n_trades": int(len(valid_idx)),
            "n_months": int(n_months),
            "n_quarters": int(n_quarters),
            "net_pnl_usd": round(dated_net, 2),
            "flagged": False,
            "best_3_months": {
                "status": "NA",
                "reason": f"Need at least {MIN_MONTHS_FOR_BEST_3} distinct months; found {n_months}.",
            },
            "best_quarter": {
                "status": "NA",
                "reason": f"Need at least {MIN_QUARTERS_FOR_BEST_Q} distinct quarters; found {n_quarters}.",
            },
        }

    rng = np.random.default_rng(seed)
    perm_m3 = np.empty(n_perms_eff, dtype=float) if do_months else None
    perm_q1 = np.empty(n_perms_eff, dtype=float) if do_quarters else None

    for b in range(n_perms_eff):
        shuf = rng.permutation(dated_pnls)
        if do_months:
            msums = np.bincount(m_codes, weights=shuf, minlength=n_months)
            perm_m3[b] = _top_k_share(msums, 3, dated_net)
        if do_quarters:
            qsums = np.bincount(q_codes, weights=shuf, minlength=n_quarters)
            perm_q1[b] = _top_k_share(qsums, 1, dated_net)

    if do_months:
        obs_msums = np.bincount(m_codes, weights=dated_pnls, minlength=n_months)
        obs_mcounts = np.bincount(m_codes, minlength=n_months)
        top3_idx = np.argsort(-obs_msums, kind="stable")[:3]
        top3_pnl = float(np.sum(obs_msums[top3_idx]))
        obs_m3_share = top3_pnl / dated_net * 100.0
        p_m3 = float((np.sum(perm_m3 >= obs_m3_share - 1e-12) + 1) / (n_perms_eff + 1))
        med_m3 = float(np.median(perm_m3))
        p95_m3 = float(np.percentile(perm_m3, 95))
        unusual_m3 = bool(p_m3 <= alpha and obs_m3_share >= flag_share_threshold_pct)
        best_3_months = {
            "status": "OK",
            "reason": "",
            "months": [
                {
                    "month": uniq_months[int(idx)],
                    "pnl_usd": round(float(obs_msums[idx]), 2),
                    "n_trades": int(obs_mcounts[idx]),
                }
                for idx in top3_idx
            ],
            "combined_pnl_usd": round(top3_pnl, 2),
            "share_of_net_pnl_pct": round(obs_m3_share, 2),
            "baseline_median_pct": round(med_m3, 2),
            "baseline_p95_pct": round(p95_m3, 2),
            "p_value": round(p_m3, 4),
            "unusual": unusual_m3,
        }
    else:
        best_3_months = {
            "status": "NA",
            "reason": f"Need at least {MIN_MONTHS_FOR_BEST_3} distinct months; found {n_months}.",
            "unusual": False,
        }

    if do_quarters:
        obs_qsums = np.bincount(q_codes, weights=dated_pnls, minlength=n_quarters)
        obs_qcounts = np.bincount(q_codes, minlength=n_quarters)
        best_q_idx = int(np.argmax(obs_qsums))
        best_q_pnl = float(obs_qsums[best_q_idx])
        obs_q1_share = best_q_pnl / dated_net * 100.0
        p_q1 = float((np.sum(perm_q1 >= obs_q1_share - 1e-12) + 1) / (n_perms_eff + 1))
        med_q1 = float(np.median(perm_q1))
        p95_q1 = float(np.percentile(perm_q1, 95))
        unusual_q1 = bool(p_q1 <= alpha and obs_q1_share >= flag_share_threshold_pct)
        best_quarter = {
            "status": "OK",
            "reason": "",
            "quarter": uniq_quarters[best_q_idx],
            "pnl_usd": round(best_q_pnl, 2),
            "n_trades": int(obs_qcounts[best_q_idx]),
            "share_of_net_pnl_pct": round(obs_q1_share, 2),
            "baseline_median_pct": round(med_q1, 2),
            "baseline_p95_pct": round(p95_q1, 2),
            "p_value": round(p_q1, 4),
            "unusual": unusual_q1,
        }
    else:
        best_quarter = {
            "status": "NA",
            "reason": f"Need at least {MIN_QUARTERS_FOR_BEST_Q} distinct quarters; found {n_quarters}.",
            "unusual": False,
        }

    flagged = bool(best_3_months.get("unusual") or best_quarter.get("unusual"))
    return {
        "status": "OK",
        "reason": "",
        "n_trades": int(len(valid_idx)),
        "n_months": int(n_months),
        "n_quarters": int(n_quarters),
        "net_pnl_usd": round(dated_net, 2),
        "n_perms": int(n_perms_eff),
        "seed": int(seed),
        "alpha": float(alpha),
        "flag_share_threshold_pct": float(flag_share_threshold_pct),
        "flagged": flagged,
        "best_3_months": best_3_months,
        "best_quarter": best_quarter,
    }
