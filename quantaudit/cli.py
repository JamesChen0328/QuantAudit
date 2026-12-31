"""CLI runner for QuantAudit."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .parsers import load_replay_json, load_trades
from .report import render_html_dashboard, run_full_audit


def main() -> None:
    ap = argparse.ArgumentParser(description="QuantAudit — Backtest Overfitting & Risk-Diagnostics Engine")
    ap.add_argument("inputs", nargs="+", help="One or more trade log CSV/JSON files")
    ap.add_argument("--name", default="Strategy Audit", help="Strategy display name")
    ap.add_argument("--cash", type=float, default=100000.0, help="Starting equity")
    ap.add_argument("--trials", type=int, default=20, help="Number of parameter trials tested (N) for DSR")
    ap.add_argument("--out-json", default="", help="Write JSON audit report to path")
    ap.add_argument("--out-html", default="", help="Write interactive HTML tearsheet to path")
    args = ap.parse_args()

    paths = [Path(p) for p in args.inputs]
    if len(paths) > 1 and all(p.suffix.lower() == ".json" for p in paths):
        trades, cash = load_replay_json(paths)
    else:
        trades, cash = load_trades(paths[0], starting_cash=args.cash)

    audit = run_full_audit(
        trades=trades,
        strategy_name=args.name,
        starting_cash=cash,
        n_trials=args.trials,
    )
    if args.out_json:
        Path(args.out_json).write_text(json.dumps(audit, indent=2), encoding="utf-8")
    if args.out_html:
        render_html_dashboard([audit], args.out_html)
    print(json.dumps({
        "strategy_name": audit["strategy_name"],
        "n_trades": audit["overfitting"]["n_trades"],
        "net_pnl": audit["overfitting"]["net_pnl"],
        "psr_pct": audit["overfitting"]["psr_pct"],
        "dsr_pct": audit["overfitting"]["dsr_pct"],
        "verdict": audit["overfitting"]["verdict"],
        "prop_pass_prob_pct": audit["monte_carlo"]["survival"]["pass_prob_pct"],
        "breakeven_slippage_bps": audit["slippage"]["breakeven_slippage_bps_per_side"],
    }, indent=2))


if __name__ == "__main__":
    main()
