# QuantAudit

**QuantAudit** is an open-source quantitative finance diagnostics engine. It audits algorithmic trading strategies for statistical overfitting, execution-cost fragility, prop-firm drawdown risk, and live-versus-backtest drift, using trade logs supplied by the user.

## Installation

Requires Python 3.10 or later. From the root of this repository:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
```

## Command-line usage

```bash
# Print an audit summary
quantaudit samples/sample_tradingview.csv --name "TradingView Demo" --trials 20

# Write HTML and JSON reports
quantaudit samples/robust_momentum_180.csv --cash 100000 --trials 20 \
  --out-html reports/audit.html --out-json reports/audit.json

# Merge several Replay JSON files into one audit
quantaudit samples/sample_replay_2026-12-15.json \
  samples/sample_replay_2026-12-18.json \
  samples/sample_replay_2026-12-21.json --name "Replay JSON sample"

quantaudit --help
```

| Option | Description |
|---|---|
| `--name` | Strategy display name (default: `Strategy Audit`) |
| `--cash` | Starting equity (default: `100000`); Replay JSON files can specify their own |
| `--trials` | Number of parameter trials tested, used for the Deflated Sharpe Ratio (default: `20`) |
| `--out-html` | Write an interactive HTML report |
| `--out-json` | Write a JSON audit report |

The same interface is available through `python -m quantaudit.cli`.

## Python usage

```python
from pathlib import Path
from quantaudit import load_replay_json, load_trades, run_full_audit

trades, cash = load_trades("samples/sample_tradingview.csv")
audit = run_full_audit(trades, starting_cash=cash, n_trials=20)

trades, cash = load_replay_json(sorted(Path("samples").glob("sample_replay_*.json")))
audit = run_full_audit(trades, strategy_name="Replay JSON sample", starting_cash=cash)
```

## Supported formats

Input formats are detected automatically.

| Platform / Format | Input | Notes |
|---|---|---|
| **TradingView** | Strategy Tester "List of Trades" CSV | Pairs Entry/Exit rows by `Trade #`; supports long and short trades |
| **Interactive Brokers (IBKR)** | Flex Query Trades CSV | Reads `FifoPnlRealized`; falls back to FIFO fill pairing |
| **Alpaca** | Orders / Activities CSV or JSON | Chronological FIFO pairing of fills, or direct realized P&L |
| **MetaTrader 5 (MT5)** | Deals / History CSV or TSV | Pairs `in`/`out` deals by `Position` ID; includes `Commission` and `Swap` |
| **NinjaTrader 8** | Trade Performance Grid CSV | Supports dollar amounts and accounting-format negatives, such as `($360.00)` |
| **Replay JSON** | JSON with `date`, `starting_cash`, `trades` and an optional `regime_timeline` | Preserves regime and exit-reason attribution; multiple files can be merged |
| **Generic** | Standard CSV / JSON | Flexible header normalisation fallback |

## Diagnostics

- **Probabilistic Sharpe Ratio (PSR)** and **Deflated Sharpe Ratio (DSR)**, accounting for skewness, kurtosis, and multiple-testing bias.
- **Probability of Backtest Overfitting (PBO)**, Combinatorial Purged Cross-Validation (CPCV / CSCV), **Minimum Track Record Length (MinTRL)**, and walk-forward stability.
- **Block-bootstrap Monte Carlo** simulation of prop-firm survival under drawdown and daily loss limits.
- **Slippage and execution-cost stress tests**, including break-even slippage.
- **Live-versus-backtest drift detection**, using a two-sample Kolmogorov–Smirnov test and a mean-shift test.
- Trade statistics, drawdowns, time-based breakdowns, and R-multiples.

## Methodology

See the [Methodology](docs/methodology.md) document for formulas, assumptions, sources, and a worked example. Reference values are listed in [reference numbers](docs/reference_numbers_v2.md).

## Samples and tests

Example trade logs are in `samples/`. The `samples/sample_replay_*.json` files together contain the 31-trade intraday replay used in the methodology worked example.

To run the test suite:

```bash
pip install -e . pytest numpy
python -m pytest -q
```

## Web app

Web app link coming soon.

## Disclaimer

Statistical diagnostics only. Not investment advice or a recommendation. Past results do not predict future results.

QuantAudit generates no trading signals and does not constitute financial advice under the Monetary Authority of Singapore (MAS) Financial Advisers Act or Securities and Futures Act.

## License

[MIT License](LICENSE).

---

Built by James Chen
