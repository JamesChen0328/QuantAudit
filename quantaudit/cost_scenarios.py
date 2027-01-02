"""Asset-class transaction cost scenarios (editable assumptions, no double counting).

Computes net P&L, return, annualised Sharpe, and profit factor under low, typical,
and high per-side cost assumptions for futures, FX majors, large-cap stocks, and
crypto. Detects commissions already recorded in the trade log and applies only the
incremental cost above what is already present.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional

import numpy as np

from .frequency import infer_periods_per_year
from .parsers import Trade

# All values are editable per-side all-in cost assumptions (spread + fee + typical slippage)
# expressed in basis points per side (1 bps = 0.01% of trade notional per side; 2x per round trip).
COST_SCENARIOS: Dict[str, dict] = {
    "futures": {
        "label": "Futures (liquid index / commodity)",
        "assumptions_editable": True,
        "tiers_bps_per_side": {"low": 0.5, "typical": 1.5, "high": 4.0},
        "note": (
            "Editable per-side all-in assumption (exchange, clearing, broker fee plus half-spread "
            "and slippage on liquid contracts such as CME E-mini index futures). Not a live quote."
        ),
        "source_label": "Interactive Brokers CME (Globex) Exchange and Regulatory Fee Schedule",
        "source_url": "https://www.interactivebrokers.com/en/accounts/fees/CME-Globex-fees.php",
    },
    "fx_majors": {
        "label": "FX majors",
        "assumptions_editable": True,
        "tiers_bps_per_side": {"low": 0.3, "typical": 1.0, "high": 3.0},
        "note": (
            "Editable per-side all-in assumption (institutional ECN half-spread + commission vs "
            "wider retail spread on major currency pairs). Not a live quote."
        ),
        "source_label": "Bank for International Settlements (BIS) FX Market Structure & Spreads",
        "source_url": "https://www.bis.org/publications/anatomy-global-fx-market-through-lens-2013-triennial-survey_0.pdf",
    },
    "large_cap_stocks": {
        "label": "Large-cap US stocks",
        "assumptions_editable": True,
        "tiers_bps_per_side": {"low": 1.0, "typical": 3.0, "high": 8.0},
        "note": (
            "Editable per-side all-in assumption (effective half-spread, regulatory fees, and "
            "market impact on liquid large-cap equities). Not a live quote."
        ),
        "source_label": "NYSE SEC Rule 605 Execution Quality Reports",
        "source_url": "https://www.nyse.com/trade/reports/rule-605",
    },
    "crypto": {
        "label": "Crypto spot (major pairs)",
        "assumptions_editable": True,
        "tiers_bps_per_side": {"low": 2.0, "typical": 10.0, "high": 25.0},
        "note": (
            "Editable per-side all-in assumption (VIP maker tier vs standard 10 bps spot taker "
            "fee plus spread and slippage). Not a live quote."
        ),
        "source_label": "Binance Spot Trading Fee Rate Schedule",
        "source_url": "https://www.binance.com/en/fee/trading",
    },
}


def _evaluate_tier(
    pnls: np.ndarray,
    notionals: np.ndarray,
    starting_cash: float,
    ppy: float,
    scenario_bps: float,
    observed_bps: float,
) -> dict:
    incremental_bps = max(0.0, float(scenario_bps) - observed_bps)
    already_covered = bool(observed_bps >= float(scenario_bps) - 1e-9 and observed_bps > 0.0)
    added_cost = notionals * 2.0 * (incremental_bps / 10000.0)
    adj_pnls = pnls - added_cost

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
    pf = (
        float(np.sum(wins)) / abs(float(np.sum(losses)))
        if len(losses) > 0 and abs(float(np.sum(losses))) > 1e-9
        else (None if len(wins) > 0 else 0.0)
    )
    net_usd = float(np.sum(adj_pnls))
    return {
        "scenario_bps_per_side": round(float(scenario_bps), 3),
        "observed_bps_per_side": round(float(observed_bps), 3),
        "incremental_bps_per_side": round(float(incremental_bps), 3),
        "already_covered_by_log_commissions": already_covered,
        "added_cost_usd": round(float(np.sum(added_cost)), 2),
        "net_pnl_usd": round(net_usd, 2),
        "return_pct": round((net_usd / max(starting_cash, 1.0)) * 100.0, 3),
        "sharpe_annualized": None if sr_ann is None else round(sr_ann, 3),
        "profit_factor": None if pf is None else round(pf, 3),
    }


def compute_cost_scenarios(
    trades: List[Trade],
    starting_cash: float = 100000.0,
    asset_class: str = "futures",
    trades_per_year: Optional[float] = None,
    custom_tiers: Optional[Dict[str, float]] = None,
) -> dict:
    """Evaluate low/typical/high cost scenarios for one asset class without double counting."""
    trades = list(trades) if trades is not None else []
    if asset_class not in COST_SCENARIOS:
        raise ValueError(f"Unknown asset_class '{asset_class}'. Choose from {sorted(COST_SCENARIOS)}.")
    spec = COST_SCENARIOS[asset_class]
    tiers = dict(spec["tiers_bps_per_side"])
    if custom_tiers is not None:
        tiers.update({k: float(v) for k, v in custom_tiers.items()})

    if not trades:
        return {
            "status": "NA",
            "reason": "No trades supplied.",
            "asset_class": asset_class,
            "label": spec["label"],
            "assumptions_editable": True,
        }

    pnls = np.array(
        [float(t.pnl) if t.pnl is not None and math.isfinite(float(t.pnl)) else 0.0 for t in trades],
        dtype=float,
    )
    notionals = np.array(
        [
            float(t.notional) if t.notional is not None and float(t.notional) > 0
            else max(abs(float(t.entry_price) * float(t.qty)), starting_cash * 0.1)
            for t in trades
        ],
        dtype=float,
    )
    commissions = np.array(
        [abs(float(t.commission)) if t.commission is not None and math.isfinite(float(t.commission)) else 0.0 for t in trades],
        dtype=float,
    )
    total_notional = float(np.sum(notionals))
    observed_comm_usd = float(np.sum(commissions))
    observed_bps = (observed_comm_usd / (2.0 * total_notional)) * 10000.0 if total_notional > 1e-9 else 0.0
    ppy = float(infer_periods_per_year(trades, override=trades_per_year)["periods_per_year"])

    evaluated = {}
    for tier_name, bps in tiers.items():
        evaluated[tier_name] = _evaluate_tier(pnls, notionals, starting_cash, ppy, bps, observed_bps)

    return {
        "status": "OK",
        "asset_class": asset_class,
        "label": spec["label"],
        "assumptions_editable": True,
        "note": spec["note"],
        "source_label": spec["source_label"],
        "source_url": spec["source_url"],
        "observed_commission_usd": round(observed_comm_usd, 2),
        "observed_cost_bps_per_side": round(observed_bps, 3),
        "double_counting_note": (
            f"Log already includes ${observed_comm_usd:,.2f} in commissions "
            f"({observed_bps:.2f} bps/side); each scenario applies only the incremental cost above this."
            if observed_comm_usd > 0
            else "No commissions recorded in the log; full scenario cost is applied per side."
        ),
        "scenarios": evaluated,
    }


def compute_all_cost_scenarios(
    trades: List[Trade],
    starting_cash: float = 100000.0,
    trades_per_year: Optional[float] = None,
) -> dict:
    """Compute editable cost scenarios for all four asset classes."""
    return {
        "assumptions_editable": True,
        "note": "Editable per-side all-in cost assumptions by asset class; not live broker quotes.",
        "by_asset_class": {
            key: compute_cost_scenarios(
                trades, starting_cash=starting_cash, asset_class=key, trades_per_year=trades_per_year
            )
            for key in COST_SCENARIOS
        },
    }
