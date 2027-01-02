"""Practical post-trade performance and risk diagnostics.

Purely statistical diagnostics on closed trades; no trading signals or investment advice.
"""

from __future__ import annotations

import math
from datetime import date, datetime
from typing import Dict, List, Optional

import numpy as np

from .moments import sample_moments
from .parsers import Trade

_EPS = 1e-9


MIN_CALMAR_SPAN_DAYS = 30

def _round(value: Optional[float], digits: int = 3) -> Optional[float]:
    """Round to a plain float, normalising negative zero and non-finite values."""
    if value is None:
        return None
    v = float(value)
    if not math.isfinite(v):
        return None
    out = round(v, digits)
    return 0.0 if out == 0.0 else out


def _usd(value: Optional[float]) -> Optional[float]:
    return _round(value, 2)


def _parse_date(ts) -> Optional[date]:
    """Return the recorded calendar date, without converting time zones."""
    if ts is None:
        return None
    if isinstance(ts, datetime):
        return ts.date()
    if isinstance(ts, date):
        return ts
    s = str(ts).strip()
    if not s:
        return None
    iso = s[:-1] + "+00:00" if s.endswith(("Z", "z")) else s
    try:
        return datetime.fromisoformat(iso).date()
    except ValueError:
        pass
    formats = (
        "%Y-%m-%d;%H:%M:%S", "%Y-%m-%d;%H:%M",
        "%Y.%m.%d %H:%M:%S", "%Y.%m.%d %H:%M", "%Y.%m.%d",
        "%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M", "%Y/%m/%d",
        "%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M", "%m/%d/%Y",
        "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y",
    )
    for fmt in formats:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _clean_pnls(trades: List[Trade]) -> tuple[np.ndarray, int]:
    """Replace missing or non-finite P&L with zero, as the other diagnostics do."""
    values: List[float] = []
    invalid = 0
    for t in trades:
        try:
            p = float(t.pnl)
        except (TypeError, ValueError):
            p = float("nan")
        if not math.isfinite(p):
            p = 0.0
            invalid += 1
        elif abs(p) <= _EPS:
            p = 0.0
        values.append(p)
    return np.nan_to_num(np.array(values, dtype=float)), invalid


def _trade_stats(pnls: np.ndarray, invalid: int) -> dict:
    n = len(pnls)
    wins = pnls[pnls > 0]
    losses = pnls[pnls < 0]
    gross_profit = math.fsum(float(x) for x in wins)
    gross_loss = -math.fsum(float(x) for x in losses)
    avg_win = gross_profit / len(wins) if len(wins) else None
    avg_loss = -gross_loss / len(losses) if len(losses) else None
    payoff = avg_win / abs(avg_loss) if avg_win is not None and avg_loss is not None else None

    if gross_loss > 0:
        profit_factor = _round(gross_profit / gross_loss)
        display = f"{profit_factor:.3f}".rstrip("0").rstrip(".")
    elif gross_profit > 0:
        profit_factor = None
        display = "no losses"
    else:
        profit_factor = None
        display = "n/a"

    max_w = max_l = cur_w = cur_l = 0
    cur_loss = worst_loss = 0.0
    for p in pnls:
        if p > 0:
            cur_w += 1
            cur_l = 0
            cur_loss = 0.0
        elif p < 0:
            cur_l += 1
            cur_w = 0
            cur_loss += float(p)
            worst_loss = min(worst_loss, cur_loss)
        else:
            cur_w = cur_l = 0
            cur_loss = 0.0
        max_w = max(max_w, cur_w)
        max_l = max(max_l, cur_l)

    return {
        "n_trades": int(n),
        "n_wins": int(len(wins)),
        "n_losses": int(len(losses)),
        "n_breakeven": int(n - len(wins) - len(losses)),
        "n_invalid_pnl": int(invalid),
        "win_rate_pct": _round(len(wins) / n * 100.0),
        "gross_profit_usd": _usd(gross_profit),
        "gross_loss_usd": _usd(gross_loss),
        "avg_win_usd": _usd(avg_win),
        "avg_loss_usd": _usd(avg_loss),
        "payoff_ratio": _round(payoff),
        "profit_factor": profit_factor,
        "profit_factor_display": display,
        "expectancy_usd": _usd(math.fsum(float(x) for x in pnls) / n),
        "largest_win_usd": _usd(float(np.max(wins))) if len(wins) else 0.0,
        "largest_loss_usd": _usd(float(np.min(losses))) if len(losses) else 0.0,
        "max_win_streak": int(max_w),
        "max_loss_streak": int(max_l),
        "worst_losing_streak_usd": _usd(worst_loss),
    }


def _episode_days(start: int, end: int, dates: List[Optional[date]]) -> Optional[int]:
    """Calendar days between episode endpoints; dates[0] is the initial equity point."""
    all_dates = [d for d in dates[1:] if d is not None]
    if not all_dates:
        return None
    if start == 0:
        first = min(all_dates)
    elif dates[start] is not None:
        first = dates[start]
    else:
        candidates = [dates[i] for i in range(start - 1, 0, -1) if dates[i] is not None]
        if not candidates:
            candidates = [dates[i] for i in range(start + 1, end + 1) if dates[i] is not None]
        first = candidates[0] if candidates else min(all_dates)

    last = dates[end]
    if last is None:
        candidates = [dates[i] for i in range(end - 1, 0, -1) if dates[i] is not None]
        if not candidates:
            candidates = [dates[i] for i in range(end + 1, len(dates)) if dates[i] is not None]
        last = candidates[0] if candidates else max(all_dates)
    return max(0, (last - first).days)


def _drawdown(
    equity: np.ndarray, starting_cash: float, dates: List[Optional[date]]
) -> dict:
    n = len(equity) - 1
    account_depleted = bool(n > 0 and np.any(equity <= 0.0))
    peak = float(starting_cash)
    peak_idx = 0
    max_dd_usd = 0.0
    max_dd_pct = 0.0
    max_episode_idx: Optional[int] = None
    episodes: List[dict] = []
    active: Optional[dict] = None

    for i in range(1, n + 1):
        eq = float(equity[i])
        if eq >= peak or abs(peak - eq) <= _EPS:
            if active is not None:
                active["end"] = i
                active["recovered"] = True
                episodes.append(active)
                active = None
            peak = max(peak, eq)
            peak_idx = i
            continue

        if active is None:
            active = {"start": peak_idx, "end": n, "recovered": False}
        dd_usd = peak - eq
        dd_pct = dd_usd / peak * 100.0 if peak > 0 else 0.0
        max_dd_usd = max(max_dd_usd, dd_usd)
        if max_episode_idx is None or dd_pct > max_dd_pct:
            max_dd_pct = dd_pct
            max_episode_idx = len(episodes)

    if active is not None:
        episodes.append(active)

    padded: List[Optional[date]] = [None] + list(dates)
    longest_trades = max((e["end"] - e["start"] for e in episodes), default=0)
    day_lengths = [_episode_days(e["start"], e["end"], padded) for e in episodes]
    finite_days = [d for d in day_lengths if d is not None]
    if not any(d is not None for d in dates):
        longest_days = None
    else:
        longest_days = max(finite_days, default=0)

    ending = float(equity[-1])
    net = ending - starting_cash
    recovery = net / max_dd_usd if max_dd_usd > 0 else None

    parsed = [d for d in dates if d is not None]
    span_days = (max(parsed) - min(parsed)).days if parsed else 0
    cagr_pct: Optional[float] = None
    calmar: Optional[float] = None
    note = ""

    if len(set(parsed)) < 2:
        note = "Calmar unavailable: fewer than 2 distinct parseable trade dates."
    elif span_days < MIN_CALMAR_SPAN_DAYS:
        note = (
            f"Calmar unavailable: track record spans {span_days} calendar days; "
            f"at least {MIN_CALMAR_SPAN_DAYS} are needed for a meaningful annualised return."
        )
    else:
        years = span_days / 365.25
        try:
            if ending <= 0:
                cagr_pct = -100.0
            else:
                cagr_pct = ((ending / starting_cash) ** (1.0 / years) - 1.0) * 100.0
        except OverflowError:
            cagr_pct = None
        if cagr_pct is not None and not math.isfinite(cagr_pct):
            cagr_pct = None
        if cagr_pct is None:
            note = "Calmar unavailable: annualised return is not finite."
        elif max_dd_pct <= 0:
            note = "Calmar unavailable: no drawdown."
        else:
            calmar = cagr_pct / max_dd_pct
            if not math.isfinite(calmar):
                calmar = None
                note = "Calmar unavailable: ratio is not finite."

    if account_depleted:
        max_dd_pct = 100.0
        calmar = None
        note = "Calmar unavailable: account equity reached zero or below."

    if max_episode_idx is None:
        recovered = True
        dd_note = "no drawdown"
    else:
        recovered = bool(episodes[max_episode_idx]["recovered"])
        dd_note = "recovered" if recovered else "not yet recovered"

    return {
        "starting_equity_usd": _usd(starting_cash),
        "ending_equity_usd": _usd(ending),
        "net_profit_usd": _usd(net),
        "max_drawdown_usd": _usd(max_dd_usd),
        "max_drawdown_pct": _round(max_dd_pct),
        "account_depleted": account_depleted,
        "recovery_factor": _round(recovery),
        "span_days": int(span_days),
        "cagr_pct": _round(cagr_pct),
        "calmar_ratio": _round(calmar),
        "calmar_note": note,
        "longest_drawdown_trades": int(longest_trades),
        "longest_drawdown_days": None if longest_days is None else int(longest_days),
        "drawdown_recovered": recovered,
        "drawdown_note": dd_note,
    }


def _no_dates() -> dict:
    return {"status": "NO_DATES", "message": "No parseable trade timestamps."}


def _group(pnls: np.ndarray, dates: List[Optional[date]], monthly: bool) -> Dict[str, float]:
    buckets: Dict[str, List[float]] = {}
    for p, d in zip(pnls, dates):
        if d is None:
            continue
        key = d.isoformat()[:7] if monthly else d.isoformat()
        buckets.setdefault(key, []).append(float(p))
    return {k: math.fsum(buckets[k]) for k in sorted(buckets)}


def _daily(
    pnls: np.ndarray,
    dates: List[Optional[date]],
    starting_cash: float,
    daily_loss_limit_pct: float,
    net_profit: float,
) -> dict:
    groups = _group(pnls, dates, monthly=False)
    if not groups:
        return _no_dates()

    keys = list(groups)
    # sorted keys: the earliest date wins any tie
    worst_key = min(keys, key=lambda k: groups[k])
    best_key = max(keys, key=lambda k: groups[k])
    limit_usd = starting_cash * daily_loss_limit_pct / 100.0

    def breached(p: float) -> bool:
        return p < 0 and -p + _EPS >= limit_usd

    best = {"date": best_key, "pnl_usd": _usd(groups[best_key])}
    if net_profit > 0:
        share = _round(groups[best_key] / net_profit * 100.0)
        consistency_note = ""
    else:
        share = None
        consistency_note = "Consistency unavailable: total net profit is not positive."
    consistency = {
        "best_day": dict(best),
        "best_day_share_of_total_profit_pct": share,
        "note": consistency_note,
    }
    return {
        "status": "OK",
        "daily_pnl": [{"date": k, "pnl_usd": _usd(groups[k])} for k in keys],
        "n_days": len(keys),
        "n_undated_trades": sum(d is None for d in dates),
        "worst_day": {
            "date": worst_key,
            "pnl_usd": _usd(groups[worst_key]),
            "pct_of_start": _round(groups[worst_key] / starting_cash * 100.0),
        },
        "daily_loss_limit_pct": _round(daily_loss_limit_pct),
        "worst_day_breaches_limit": bool(breached(groups[worst_key])),
        "days_breaching_limit": int(sum(breached(groups[k]) for k in keys)),
        "best_day": best,
        "best_day_share_of_total_profit_pct": share,
        "consistency_note": consistency_note,
        "consistency": consistency,
    }


def _monthly(
    pnls: np.ndarray, dates: List[Optional[date]], starting_cash: float
) -> dict:
    groups = _group(pnls, dates, monthly=True)
    if not groups:
        return _no_dates()

    rows = []
    equity = float(starting_cash)
    for k, p in groups.items():
        ret = p / equity * 100.0 if equity > 0 else None
        rows.append({
            "key": k,
            "pnl": p,
            "row": {
                "month": k,
                "pnl_usd": _usd(p),
                "return_pct": _round(ret),
                "starting_equity_usd": _usd(equity),
            },
        })
        equity += p

    best = max(rows, key=lambda r: r["pnl"])
    worst = min(rows, key=lambda r: r["pnl"])
    positive = sum(1 for r in rows if r["pnl"] > _EPS)
    return {
        "status": "OK",
        "monthly": [dict(r["row"]) for r in rows],
        "n_months": len(rows),
        "n_undated_trades": sum(d is None for d in dates),
        "best_month": dict(best["row"]),
        "worst_month": dict(worst["row"]),
        "pct_positive_months": _round(positive / len(rows) * 100.0),
    }


def _tail_risk(pnls: np.ndarray, equity: np.ndarray, var_alpha: float) -> dict:
    prev = equity[:-1]
    valid = prev > 0
    r = np.nan_to_num(pnls[valid] / prev[valid], nan=0.0, posinf=0.0, neginf=0.0)
    n = len(r)
    var = cvar = skew = kurt = excess = None

    if n:
        q = float(np.percentile(r, (1.0 - var_alpha) * 100.0, method="linear"))
        var = -q * 100.0
        cvar = -float(np.mean(r[r <= q])) * 100.0

    # Shared engine-wide moments (same helper as PSR/DSR in overfitting.py).
    skew, kurt = sample_moments(r)
    if kurt is not None:
        excess = kurt - 3.0

    total = len(pnls)
    small = total < 100 or n < 100
    if small:
        message = (
            f"Small sample: {n} per-trade returns (fewer than 100); "
            "tail risk estimates are based on very few observations."
        )
    else:
        message = ""

    return {
        "per_trade": True,
        "var_alpha": float(var_alpha),
        "n_returns": int(n),
        "n_excluded_nonpositive_equity": int(total - n),
        "var_95_per_trade_pct": _round(var),
        "cvar_95_per_trade_pct": _round(cvar),
        "var_per_trade_pct": _round(var),
        "cvar_per_trade_pct": _round(cvar),
        "small_sample_warning": bool(small),
        "small_sample_message": message,
        "skewness": _round(skew),
        "kurtosis_pearson": _round(kurt),
        "excess_kurtosis": _round(excess),
    }


def _parse_hour(ts) -> Optional[int]:
    """Return the recorded hour of day (0-23) when the timestamp carries a time, else None."""
    if ts is None or isinstance(ts, date) and not isinstance(ts, datetime):
        return None
    if isinstance(ts, datetime):
        return ts.hour
    s = str(ts).strip()
    if not s or not any(sep in s for sep in (":",)):
        return None
    iso = s[:-1] + "+00:00" if s.endswith(("Z", "z")) else s
    try:
        return datetime.fromisoformat(iso).hour
    except ValueError:
        pass
    for fmt in (
        "%Y-%m-%d;%H:%M:%S", "%Y-%m-%d;%H:%M",
        "%Y.%m.%d %H:%M:%S", "%Y.%m.%d %H:%M",
        "%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M",
        "%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M",
        "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M",
    ):
        try:
            return datetime.strptime(s, fmt).hour
        except ValueError:
            continue
    return None


def _fees(trades: List[Trade], pnls: np.ndarray) -> dict:
    """Gross vs net P&L. Trade.pnl is net of commission; gross = net + |commission|."""
    comms = []
    for t in trades:
        try:
            c = abs(float(t.commission or 0.0))
        except (TypeError, ValueError):
            c = 0.0
        comms.append(c if math.isfinite(c) else 0.0)
    total_fees = math.fsum(comms)
    net = math.fsum(float(x) for x in pnls)
    gross = net + total_fees
    return {
        "fees_reported": bool(total_fees > 0),
        "total_fees_usd": _usd(total_fees),
        "gross_pnl_usd": _usd(gross),
        "net_pnl_usd": _usd(net),
        "fees_pct_of_gross_profit": _round(total_fees / gross * 100.0) if gross > 0 else None,
        "avg_fee_per_trade_usd": _usd(total_fees / len(trades)) if trades else None,
    }


def _time_bucket_stats(pnls: np.ndarray, keys: List[Optional[object]], order: List[object]) -> Dict[str, dict]:
    buckets: Dict[object, List[float]] = {}
    for p, k in zip(pnls, keys):
        if k is not None:
            buckets.setdefault(k, []).append(float(p))
    out: Dict[str, dict] = {}
    for k in order:
        if k not in buckets:
            continue
        vals = buckets[k]
        wins = sum(1 for v in vals if v > 1e-9)
        out[str(k)] = {
            "n_trades": len(vals),
            "net_pnl_usd": _usd(math.fsum(vals)),
            "win_rate_pct": _round(wins / len(vals) * 100.0),
            "expectancy_usd": _usd(math.fsum(vals) / len(vals)),
        }
    return out


_WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _time_breakdowns(trades: List[Trade], pnls: np.ndarray, dates: List[Optional[date]]) -> dict:
    """P&L by hour of close (as recorded, no time-zone conversion) and by weekday."""
    hours = [_parse_hour(t.timestamp) for t in trades]
    weekdays = [_WEEKDAY_NAMES[d.weekday()] if d is not None else None for d in dates]
    by_hour = _time_bucket_stats(pnls, hours, list(range(24)))
    return {
        "by_hour": {f"{int(h):02d}:00": v for h, v in by_hour.items()},
        "hour_status": "OK" if by_hour else "NO_TIMES",
        "by_weekday": _time_bucket_stats(pnls, weekdays, _WEEKDAY_NAMES),
        "note": "Hours are as recorded in the export (close time); no time-zone conversion.",
    }


R_SANITY_LIMIT = 20.0


def _r_multiples(trades: List[Trade], pnls: np.ndarray) -> dict:
    """R-multiples: R_i = net P&L_i / initial dollar risk_i, for trades with a positive finite risk."""
    rs: List[float] = []
    for t, p in zip(trades, pnls):
        risk = getattr(t, "risk", None)
        try:
            risk = float(risk) if risk is not None else None
        except (TypeError, ValueError):
            risk = None
        if risk is None or not math.isfinite(risk) or risk <= 0:
            continue
        rs.append(float(p) / risk)
    n_total = len(trades)
    if not rs:
        return {"status": "NO_RISK_DATA", "n_with_risk": 0, "coverage_pct": 0.0,
                "message": "No per-trade risk (stop or risk column) in this export."}
    arr = np.array(rs, dtype=float)
    wins = arr[arr > 1e-9]
    losses = arr[arr < -1e-9]
    return {
        "status": "OK" if len(rs) == n_total else "PARTIAL",
        "n_with_risk": len(rs),
        "coverage_pct": _round(len(rs) / n_total * 100.0),
        "expectancy_r": _round(float(np.mean(arr)), 4),
        "total_r": _round(math.fsum(rs), 4),
        "avg_win_r": _round(float(np.mean(wins)), 4) if len(wins) else None,
        "avg_loss_r": _round(float(np.mean(losses)), 4) if len(losses) else None,
        "largest_win_r": _round(float(np.max(arr)), 4),
        "largest_loss_r": _round(float(np.min(arr)), 4),
        "pct_trades_below_minus_1r": _round(float(np.mean(arr < -1.0 - 1e-9)) * 100.0),
        "implausible_r_flag": bool(np.any(np.abs(arr) > R_SANITY_LIMIT)),
        "implausible_r_message": (
            f"At least one trade is beyond ±{R_SANITY_LIMIT:g}R, which usually means the export lacks a "
            "contract size or lot multiplier, so risk is understated."
        ) if np.any(np.abs(arr) > R_SANITY_LIMIT) else None,
        "note": "R uses net P&L after fees. Stats cover only trades with a recorded risk.",
    }


def compute_practical_metrics(
    trades: List[Trade],
    starting_cash: float = 100000.0,
    daily_loss_limit_pct: float = 5.0,
    var_alpha: float = 0.95,
) -> dict:
    """Compute trade, drawdown, daily, monthly and per-trade tail-risk diagnostics.

    Trades are evaluated in the supplied order; each timestamp is the trade's close time.
    """
    trades = list(trades) if trades is not None else []
    if not trades:
        return {"error": "No trades supplied", "n_trades": 0}
    try:
        starting_cash = float(starting_cash)
        daily_loss_limit_pct = float(daily_loss_limit_pct)
        var_alpha = float(var_alpha)
    except (TypeError, ValueError):
        return {"error": "Invalid parameters: starting cash, daily loss limit and VaR level must be numeric."}
    if not math.isfinite(starting_cash) or starting_cash <= 0:
        return {"error": "starting_cash must be a positive finite number."}
    if not math.isfinite(daily_loss_limit_pct) or daily_loss_limit_pct < 0:
        return {"error": "daily_loss_limit_pct must be a non-negative finite number."}
    if not math.isfinite(var_alpha) or not 0.0 < var_alpha < 1.0:
        return {"error": "var_alpha must be between 0 and 1 (exclusive)."}

    pnls, invalid = _clean_pnls(trades)
    equity = np.concatenate([[starting_cash], starting_cash + np.cumsum(pnls)])
    dates = [_parse_date(t.timestamp) for t in trades]
    net = math.fsum(float(x) for x in pnls)

    return {
        "trade_stats": _trade_stats(pnls, invalid),
        "drawdown": _drawdown(equity, starting_cash, dates),
        "daily": _daily(pnls, dates, starting_cash, daily_loss_limit_pct, net),
        "monthly": _monthly(pnls, dates, starting_cash),
        "tail_risk": _tail_risk(pnls, equity, var_alpha),
        "fees": _fees(trades, pnls),
        "time_breakdowns": _time_breakdowns(trades, pnls, dates),
        "r_multiples": _r_multiples(trades, pnls),
    }
