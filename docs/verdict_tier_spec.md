# Verdict tier specification (default adopted 2027-01-02)

For parallel web-app development. The full audit is returned by `run_full_audit()`.

## Configuration

| Python option | `evidence.config_name` | Behavior |
|---|---|---|
| `DEFAULT_VERDICT_CONFIG` (no argument needed) | `default_95_80` | Top verdict at DSR >= 95%; new tier at DSR >= 80% and < 95%. |
| `LEGACY_VERDICT_CONFIG` | `current_80_50` | Previous default: top verdict at DSR >= 80%; no new tier. |
| `PROPOSED_VERDICT_CONFIG` | `proposed_90_95` | Unchanged historical 95% study configuration; no new tier. |

All three are exported from `quantaudit`. To use the old rules:
`run_full_audit(trades, verdict_config=LEGACY_VERDICT_CONFIG)`.

## Default classification

Evaluate in this order; the first matching rule wins. DSR is the Deflated Sharpe Ratio.
The engine's overall decision uses the unrounded DSR. Across the JSON outputs, use the returned verdict rather than recalculating it from the rounded `overfitting.dsr_pct`.

The **later-trade and split requirements** are identical for the top verdict and the new tier:
the trade log is split chronologically into the first `floor(60%)` of trades and the remaining trades.
Specifically:
- earlier-part per-trade Sharpe > 0, and later-part per-trade Sharpe > 0;
- later-part Sharpe / earlier-part Sharpe >= 0.50;
- CPCV share of splits with negative out-of-sample Sharpe <= 25%. If CPCV status is not `OK`, this existing check does not block the verdict.

| Order | Condition | Value of `overfitting.verdict` and `evidence.overall_state` | Display label |
|---|---|---|---|
| 1 | n < 5 | `NO REPORT` | `NO REPORT` |
| 2 | 5 <= n <= 9 | `DESCRIPTIVE ONLY` | `DESCRIPTIVE ONLY` |
| 3 | n >= 10 and DSR unavailable (zero return variance) | `INSUFFICIENT DATA` | `INSUFFICIENT DATA` |
| 4 | n >= 30, DSR >= 95%, later-trade and split requirements met | `LOW OVERFIT RISK` | `LOW OVERFIT RISK` |
| 5 | n >= 30, 80% <= DSR < 95%, later-trade and split requirements met | `Some evidence, more trades needed` | exactly `Some evidence, more trades needed` |
| 6 | DSR >= 50% | `MODERATE / UNDER-SAMPLED` | `MODERATE / UNDER-SAMPLED`; summary starts with "Inconclusive" |
| 7 | DSR < 50% | `HIGH OVERFIT RISK` | `HIGH OVERFIT RISK` |

Use a distinct intermediate badge for the new tier, visually between the top verdict and the inconclusive category. Do not use uppercase styling for its label. Trade-count report statuses (`NO_REPORT`, `DESCRIPTIVE_ONLY`, `PROVISIONAL`, `FULL`) are unchanged.

## New tier details

When, and only when, the verdict is the new tier, `evidence.some_evidence` contains this object. Otherwise it is `null`. The identical object is also at `overfitting.some_evidence`.

| Key | Type | Meaning |
|---|---|---|
| `key` | string | `some_evidence_more_trades` |
| `label` | string | `Some evidence, more trades needed` |
| `n_trials_assumed` | integer | Effective number of strategy versions assumed by DSR (default 20). |
| `dsr_trials_note` | string | `assuming N=20 strategy versions tried`, with the actual N. |
| `benchmark_sharpe` | number | Deflated per-trade Sharpe benchmark for that N. |
| `mintrl_trades` | integer or null | Minimum total trades for 95% confidence against the deflated benchmark. |
| `additional_trades_needed` | integer or null | `max(mintrl_trades - n, 0)`. |
| `additional_trades_approx` | integer or null | Approximate count displayed to the user; null when no estimate is displayed. |
| `estimate_status` | string | `available`, `infinite`, `very_large`, `unavailable`, or `already_reached`. |
| `additional_trades_text` | string | Ready-to-display sentence below. |
| `text` | string | Full explanation: DSR, assumed versions, later trades, and `additional_trades_text`. |

### Additional-trades wording

The estimate uses `sample_sufficiency.vs_deflated`, holding the observed Sharpe, moments and deflated benchmark fixed.

- 1 to 1,000 additional trades (`available`): **`About {X} more trades are needed to reach 95% DSR, if the observed results persist.`** Use **`About 1 more trade is needed to reach 95% DSR, if the observed results persist.`** for X = 1.
  - Displayed count: exact below 10; nearest 5 from 10 to 99; nearest 10 from 100 to 1,000. Halfway values round upward.
- Infinite (`infinite`): **`The current results do not allow a finite estimate of how many more trades are needed.`**
- More than 1,000 additional trades (`very_large`): **`The current results suggest that a very large number of additional trades (more than 1,000) would be needed.`**
- Missing or invalid estimate (`unavailable`): **`An estimate of the additional trades needed is unavailable; more trades are needed to reassess these results.`**
- Zero remaining trades but DSR still below 95% due to rounding (`already_reached`): **`These results are close to 95% DSR; add more trades and reassess.`**

`text`: **`DSR is {D:.2f}% assuming N={N} strategy versions tried, and the last 40% of trades held up. {additional_trades_text}`**

## One-line summary

`audit.one_line_summary` equals `evidence.one_line_summary`. For the new tier with positive net P&L:

- `key`: `some_evidence_more_trades`
- `text`: **`Some evidence, more trades needed: the last 40% of trades held up (DSR {D:.2f}%, assuming N={N} strategy versions tried). {additional_trades_text}`**
- `note`: empty, or `A possible downward shift was flagged at trade {index}.` if CUSUM flags a downward shift.

Existing loss and break-even summaries retain their priority: `These trades lost money overall.` (`net_loss`) and `These trades broke even overall.` (`breakeven`). Display `evidence.some_evidence.text` as the accompanying detail in those cases.

If DSR is >= 80% but later trades fail the requirements, the verdict is `MODERATE / UNDER-SAMPLED` and the positive-P&L summary remains `Inconclusive: the last 40% of trades fell short of the earlier results.` (`moderate_later_weaker`) when the walk-forward check weakens the evidence. Other moderate summaries also begin with `Inconclusive`.

## Evidence breakdown and plain-English DSR

The same seven checks remain. For the new tier:

- `evidence.checks` item with `id == "return_significance"`:
  - `status`: `weakens` (the top 95% threshold is not met; existing status values remain `supports`, `weakens`, `cannot_assess`).
  - `threshold`: `>= 95% (some evidence >= 80% and < 95%; moderate >= 50%)` (same threshold text for this check across all default verdicts).
  - `detail`: equals `evidence.some_evidence.text`.
  - `sub_metrics.n_trials_assumed`: the assumed N.
- `evidence.what_would_change_state`:
  1. `Moving to LOW OVERFIT RISK requires DSR of at least 95% (currently {D:.2f}% assuming N={N} strategy versions tried), while still meeting the later-trade and split requirements. {additional_trades_text}`
  2. `State would move to MODERATE / UNDER-SAMPLED if later trades no longer meet the requirements, or if DSR fell below 80% and remained at least 50%; below 50% DSR it would be HIGH OVERFIT RISK.`

In `audit.verdicts`, the existing item `section == "luck_test"` for this tier has:
- `level`: `moderate`
- `text`: **`Some evidence, more trades needed. {evidence.some_evidence.text}`**
- `value`: `dsr_pct`, `n_trials`, plus `some_evidence` (the same object).

If DSR is in 80–95% but the tier conditions fail, `luck_test` says:
**`Inconclusive: some evidence beyond luck after allowing for {N} strategy versions tried (DSR {X}%), but the trade-count or later-trade requirements are not met.`**

## Verdict confidence

`evidence.verdict_confidence` retains `level`, `basis`, `simulated_noise_fp_rate_pct`, `simulated_detection_sr020_pct`, and `note`. The existing two numeric fields refer only to the top 95% verdict.

Under the new default, for n >= 30 with available DSR, two fields are added:
- `simulated_noise_some_evidence_rate_pct`
- `simulated_detection_some_evidence_sr020_pct`

| Trades | Top verdict: noise | Top verdict: detection | New tier: noise | New tier: detection |
|---|---:|---:|---:|---:|
| 30–59 | 1.0% | 0.9% | 6.0% | 3.5% |
| 60–119 | 0.8% | 1.5% | 3.8% | 8.8% |
| 120–249 | 1.0% | 8.0% | 4.4% | 17.0% |
| 250–499 | 0.2% | 17.9% | 1.0% | 23.0% |

For 500 or more trades, the new tier uses the study's 500-trade values: noise 0.0%, detection 29.2%. The existing top-verdict confidence fields continue to use the 250-trade bucket for n >= 250, for consistency with prior behavior.

The new tier's confidence `level` is always `low`. Other verdicts retain `low` below 120 trades, `moderate` for 120–249, and `higher` for 250 or more, subject to existing small-sample and unavailable-DSR rules.

Appended to the existing top-verdict confidence note:
**`The "Some evidence, more trades needed" tier, added after the study, accounted for {A}% of the corresponding noise cases and {B}% of detection cases. This tier is intermediate evidence, not the top verdict.`**
The A and B values use the table above for 30–499 trades and the 500-trade values at n >= 500.

## Static HTML dashboard

The generated HTML dashboard also uses the new default labels. As before, its client-side calculation checks the chronological earlier/later split but does not calculate CPCV. The prebuilt `dashboard/index.html` is a separate generated artifact and still contains the previous rules.


## Reference sample: `samples/verdict_tier/synthetic_some_evidence_120.csv`

Synthetic data only. Load with `starting_cash=100000.0` and use the default verdict settings (N=20). The file is in a subdirectory, so load it directly from this path. Test: `tests/test_verdict_tiers.py`, `TestCommittedMiddleTierSample`.

| Field | Value |
|---|---|
| `overfitting.n_trades` | 120 |
| `overfitting.net_pnl` | 29300.53 |
| `overfitting.sharpe_per_trade` | 0.2866 |
| `overfitting.dsr_pct` | 88.49 |
| `overfitting.psr_pct` | 99.88 |
| `overfitting.n_trials_assumed` | 20 |
| `overfitting.verdict`, `evidence.overall_state` | `Some evidence, more trades needed` |
| Verdict with `LEGACY_VERDICT_CONFIG` | `LOW OVERFIT RISK` |
| `report_status` / `evidence.config_name` | `FULL` / `default_95_80` |
| Walk-forward earlier / later Sharpe / retention | 0.2482 / 0.3372 / 1.359 |
| `overfitting.cpcv_stability.prob_oos_negative_pct` | 0 |
| Evidence supports / weakens / cannot assess | 6 / 1 / 0 |
| `evidence.verdict_confidence.level` | `low` |
| `one_line_summary.text` | Some evidence, more trades needed: the last 40% of trades held up (DSR 88.49%, assuming N=20 strategy versions tried). About 110 more trades are needed to reach 95% DSR, if the observed results persist. |

`evidence.some_evidence` (identical to `overfitting.some_evidence`):

```json
{
  "key": "some_evidence_more_trades",
  "label": "Some evidence, more trades needed",
  "n_trials_assumed": 20,
  "dsr_trials_note": "assuming N=20 strategy versions tried",
  "benchmark_sharpe": 0.1735,
  "mintrl_trades": 225,
  "additional_trades_needed": 105,
  "additional_trades_approx": 110,
  "estimate_status": "available",
  "additional_trades_text": "About 110 more trades are needed to reach 95% DSR, if the observed results persist.",
  "text": "DSR is 88.49% assuming N=20 strategy versions tried, and the last 40% of trades held up. About 110 more trades are needed to reach 95% DSR, if the observed results persist."
}
```
