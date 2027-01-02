# Stability headline specification

## Rule

The headline is `audit.stability.halves.plain_summary`. The halves are the existing chronological split by distinct trade dates: the first `ceil(D/2)` distinct dates are the older half, and the rest are the newer half. Each half needs at least 5 trades.

The engine already computes a two-sided Welch t-test comparing the mean per-trade account returns of the newer and older halves. The site displays this same `welch_p_value`, and `audit-review/euler.md` discusses it. No new statistical test was added.

A change is detectable only when the Welch test is defined and its unrounded p-value is **strictly less than 0.05**. This is the existing threshold used by the plain-English verdicts and evidence breakdown.

Fields under `stability.halves`:

| Field | Type | Meaning |
|---|---|---|
| `change_test` | string | Always `"Welch two-sided t-test"`. |
| `change_p_value` | number or null | Unrounded p-value, equal to `welch_p_value`; null if the halves or the test are unavailable. |
| `change_detectable` | boolean | `true` only when `change_p_value < 0.05`. |
| `plain_summary` | string | Headline displayed to the user. |
| `sharpe_change_pct` | number or null | Unchanged raw descriptive change in per-trade Sharpe; null when older Sharpe is <= 0 or either Sharpe is undefined. Display the engine's `plain_summary` rather than generating a headline from this value alone. |

### Wording

- If `change_detectable` is false (p >= 0.05, or the Welch test is undefined):
  - Older Sharpe > 0 and `abs(sharpe_change_pct) >= 30`: **`Newer half about {X}% weaker, but the difference could be chance.`** when the change is negative, or **`Newer half about {X}% stronger, but the difference could be chance.`** when positive. Use the threshold on the stored `sharpe_change_pct`. `{X}` uses the existing whole-number rounding of the absolute unrounded percentage change, `abs(change):.0f`.
  - Older Sharpe <= 0, both Sharpe values defined, and `abs(new - old) >= 0.1`: **`Per-trade Sharpe was {old} in the older half and {new} in the newer half, but the difference could be chance.`** Sharpe values use three decimals, as before. No percentage is shown.
  - Otherwise: **`No clear change between the older and newer halves.`**
- Detectable wording is unchanged.
- If the halves themselves are unavailable (too few trades or missing dates), `plain_summary` remains absent as before; display `stability.halves.reason`.
- If detectable and the per-trade Sharpe values moved in the same direction as the average returns:
  - Older Sharpe > 0 and absolute Sharpe change >= 5%: retain **`Per-trade Sharpe in the newer half was about {X}% lower ({old} to {new}).`** or **higher**.
  - Older Sharpe > 0 and absolute Sharpe change < 5%: retain **`Per-trade Sharpe in the newer half was similar ({old} to {new}).`**
  - Older Sharpe <= 0: retain **`Per-trade Sharpe was {old} in the older half and {new} in the newer half.`**, without a percentage.
- If detectable but a Sharpe value is undefined, or the Sharpe values moved in the opposite direction to average returns because volatility changed: **`Average return per trade was higher in the newer half, and the difference is statistically detectable.`** or **lower**.

`false` means there is no detected difference; it does not establish that the two halves are stable.

## Evidence breakdown and one-line summary

- `evidence.checks[stability_drift].detail` starts with the same `plain_summary`. Its `sub_metrics` also contain `change_test`, `change_p_value` and `change_detectable`. If CUSUM flags a downward shift, the detail appends **`A separate check flagged a possible decline around trade {index}.`**
- The `edge_decay` item in `audit.verdicts` adds the same three fields to its `value`.
- Summary keys are unchanged. The one-line summary now names the walk-forward check:
  - `moderate_later_weaker`: **`Inconclusive: the last 40% of trades fell short of the earlier results.`** Any existing `This result is provisional.` suffix remains.
  - `low_overfit_risk`: **`Holds up so far: results look stronger than luck and the last 40% of trades held up.`**
  - `some_evidence_more_trades`: starts **`Some evidence, more trades needed: the last 40% of trades held up (...).`** The matching tier detail likewise says **`the last 40% of trades held up.`**
- `evidence.checks[walk_forward].detail`, when retention is defined and earlier Sharpe is positive, appends: **`This 60/40 comparison checks fixed requirements, not statistical significance.`**

**Remaining distinction:** Walk-forward compares the first 60% and last 40% of trades against fixed requirements: positive Sharpe in both parts and later/earlier Sharpe of at least 50%. The halves headline compares older and newer halves by distinct trading dates and uses a significance test on average returns. Therefore the last 40% can fail the fixed walk-forward requirement while the difference between the older and newer halves is not statistically detectable. CUSUM is a separate check for a drift that may start at any point during the newer half. Verdicts, evidence-check statuses and `sharpe_change_pct` are unchanged.

## Values for all sample logs

Defaults, `starting_cash=100000.0`. The multi-version file `samples/multi_version/sample_strategy_versions.csv` is a return matrix, not a trade log, so it has no stability halves. Displayed p-values below are rounded to six decimals; the engine stores unrounded values. In every row, `change_test` is `"Welch two-sided t-test"`.

| Sample | Trades | Halves status | `change_p_value` | `change_detectable` | `sharpe_change_pct` (unchanged) |
|---|---:|---|---:|---|---:|
| `samples/overfit_scalper_120.csv` | 120 | OK | 0.263441 | false | -69.5 |
| `samples/robust_momentum_180.csv` | 180 | OK | 0.525704 | false | -24.3 |
| `samples/sample_alpaca_orders.csv` | 3 | NA | null | false | null |
| `samples/sample_ibkr_flex.csv` | 3 | NA | null | false | null |
| `samples/sample_mt5_deals.csv` | 3 | NA | null | false | null |
| `samples/sample_mt5_deals_sl.csv` | 3 | NA | null | false | null |
| `samples/sample_ninjatrader_grid.csv` | 3 | NA | null | false | null |
| `samples/sample_tradingview.csv` | 4 | NA | null | false | null |
| `samples/verdict_tier/synthetic_some_evidence_120.csv` | 120 | OK | 0.360802 | false | 83.3 |

| Sample | Previous `plain_summary` | New `plain_summary` | New one-line summary | Verdict (unchanged) |
|---|---|---|---|---|
| `samples/overfit_scalper_120.csv` | Per-trade Sharpe in the newer half was about 70% lower (0.303 to 0.092). | Newer half about 70% weaker, but the difference could be chance. | Inconclusive: the last 40% of trades fell short of the earlier results. | MODERATE / UNDER-SAMPLED |
| `samples/robust_momentum_180.csv` | Per-trade Sharpe in the newer half was about 24% lower (0.479 to 0.362). | No clear change between the older and newer halves. | Holds up so far: results look stronger than luck and the last 40% of trades held up. | LOW OVERFIT RISK |
| `samples/sample_alpaca_orders.csv` | not present | not present (display the existing `reason`) | Too few trades to judge. Found 3; need at least 2 more to generate a report. | NO REPORT |
| `samples/sample_ibkr_flex.csv` | not present | not present (display the existing `reason`) | Too few trades to judge. Found 3; need at least 2 more to generate a report. | NO REPORT |
| `samples/sample_mt5_deals.csv` | not present | not present (display the existing `reason`) | Too few trades to judge. Found 3; need at least 2 more to generate a report. | NO REPORT |
| `samples/sample_mt5_deals_sl.csv` | not present | not present (display the existing `reason`) | Too few trades to judge. Found 3; need at least 2 more to generate a report. | NO REPORT |
| `samples/sample_ninjatrader_grid.csv` | not present | not present (display the existing `reason`) | Too few trades to judge. Found 3; need at least 2 more to generate a report. | NO REPORT |
| `samples/sample_tradingview.csv` | not present | not present (display the existing `reason`) | Too few trades to judge. Found 4; need at least 1 more to generate a report. | NO REPORT |
| `samples/verdict_tier/synthetic_some_evidence_120.csv` | Per-trade Sharpe in the newer half was about 83% higher (0.202 to 0.371). | Newer half about 83% stronger, but the difference could be chance. | Some evidence, more trades needed: the last 40% of trades held up (DSR 88.49%, assuming N=20 strategy versions tried). About 110 more trades are needed to reach 95% DSR, if the observed results persist. | Some evidence, more trades needed |

### Additional detail for the samples

| Sample | New `stability_drift` detail |
|---|---|
| `samples/overfit_scalper_120.csv` | Newer half about 70% weaker, but the difference could be chance. A separate check flagged a possible decline around trade 87. |
| `samples/robust_momentum_180.csv` | No clear change between the older and newer halves. |
| `samples/verdict_tier/synthetic_some_evidence_120.csv` | Newer half about 83% stronger, but the difference could be chance. |
