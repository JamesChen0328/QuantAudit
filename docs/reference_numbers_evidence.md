# Reference Numbers & Web-Developer Handoff — Evidence & Audit Upgrades

Generated directly from the QuantAudit engine on the committed sample files (`starting_cash=100000.0`, `prop_n_sims=10000`).

## 1. Changed Values from Owner-Approved Default Fixes

The following behaviors are now **enabled by default** across `run_full_audit()`, `compute_overfitting_metrics()`, `compute_stability()`, `compute_robustness()`, and `plain_english_verdicts()`:

| Area | Previous Default | New Default | Affected Sample / Test |
|---|---|---|---|
| Trade minimums (`< 5` trades) | Returned `INSUFFICIENT DATA` with numeric `psr_pct` / `dsr_pct` | `report_status="NO_REPORT"`, `verdict="NO REPORT"`, states how many more trades are needed (`5 - n`); `psr_pct=None`, `dsr_pct=None` | `sample_ibkr_flex.csv` (`n=3`: `dsr_pct: null`, `psr_pct: null`, `"Found 3; need at least 2 more to generate a report."`); `tests/test_published_examples.py::test_exact_zero_equity`, `tests/test_round2_hardening.py::test_insufficient_first` |
| Trade minimums (`5–9` trades) | Returned `INSUFFICIENT DATA` with numeric PSR/DSR | `report_status="DESCRIPTIVE_ONLY"`, `verdict="INSUFFICIENT DATA"`, `psr_pct=None`, `dsr_pct=None` | Any 5–9 trade log |
| Trade minimums (`10–29` trades) | Normal verdict | `report_status="PROVISIONAL"`, normal verdict (PSR/DSR computed if `std > 1e-12`, flagged provisional) | Any 10–29 trade log |
| Zero return variance (`std <= 1e-12`) | Could produce `0.0` or degenerate PSR/DSR | `psr_pct=None`, `dsr_pct=None` | Constant-return / all-zero logs |
| Stability halves (`stability.halves`) | Raw older/newer Sharpe only | Adds `sharpe_change_pct` and `plain_summary` (omits percentage when older Sharpe `<= 0`) | `overfit_scalper_120.csv`: `-69.5%`, `"Newer half about 70% weaker, but the difference could be chance."` |
| Profit concentration on losing logs | `k: null` with generic note | `status="NO_NET_PROFIT"`, `headline="No net profit to remove"` (winning logs get `status="BROKEN"` or `"ABOVE_ZERO"` with plain headline) | Losing trade logs; `overfit_scalper_120.csv` -> `"Gone after removing best 12 trades"` |
| One-line summary | Not generated from evidence breakdown | `audit["one_line_summary"]` and `evidence["one_line_summary"]` generated directly from the 7-check evidence breakdown (uses `"Inconclusive"`, never `"Unproven"`) | All logs |
| Assumed trials beside DSR | Only numeric `n_trials_assumed` | Adds `overfitting["dsr_trials_note"] = "assuming N=<k> strategy versions tried"` and surfaces it in `evidence` and `verdicts` | All logs |
| Prop-firm unresolved share | Only `pass_prob_pct` / `fail_prob_pct` in verdict value | Exposes `unresolved_pct` in every prop-firm verdict's `value` dict | All logs with prop-firm simulation |
| Stricter 95% threshold and new tier | Top verdict at DSR >= 80% | **Default:** top verdict at DSR >= 95%; `Some evidence, more trades needed` at 80% <= DSR < 95% with the same later-trade requirements | Old rules: `verdict_config=LEGACY_VERDICT_CONFIG`; section 1.1 lists changed values |

---

### 1.1 Changed values from adopting the 95% default and intermediate tier (2027-01-02)

No committed sample log changed its overall verdict, one-line summary, DSR, PSR, or evidence-check status. `robust_momentum_180.csv` remains `LOW OVERFIT RISK`; `overfit_scalper_120.csv` remains `MODERATE / UNDER-SAMPLED`. The changed fields are:

| Sample | Field | Previous default | New default |
|---|---|---|---|
| `robust_momentum_180.csv` | `evidence.checks[return_significance].detail` | DSR is 99.98% assuming N=20 strategy versions tried (threshold >= 80%). | DSR is 99.98% assuming N=20 strategy versions tried (threshold >= 95%). |
| `robust_momentum_180.csv` | `evidence.checks[return_significance].threshold` | >= 80% (moderate >= 50%) | >= 95% (some evidence >= 80% and < 95%; moderate >= 50%) |
| `robust_momentum_180.csv` | `evidence.what_would_change_state` | ["State would move to MODERATE / UNDER-SAMPLED if DSR fell below 80% (for example under a higher assumed number of trials), if walk-forward retention fell below 50%, or if more than 25% of purged CPCV OOS splits turned negative.","State would move to HIGH OVERFIT RISK if DSR fell below 50%."] | ["State would move to Some evidence, more trades needed if DSR fell below 95% and remained at least 80%, while later-trade and split requirements still hold.","State would move to MODERATE / UNDER-SAMPLED if DSR fell below 80% and remained at least 50%, if walk-forward retention fell below 50%, if later-period Sharpe was not positive, or if more than 25% of purged CPCV OOS splits turned negative.","State would move to HIGH OVERFIT RISK if DSR fell below 50%."] |
| `robust_momentum_180.csv` | `evidence.verdict_confidence.simulated_noise_fp_rate_pct` | 5.4 | 1 |
| `robust_momentum_180.csv` | `evidence.verdict_confidence.simulated_detection_sr020_pct` | 25 | 8 |
| `robust_momentum_180.csv` | `evidence.verdict_confidence.simulated_noise_some_evidence_rate_pct` | not present | 4.4 |
| `robust_momentum_180.csv` | `evidence.verdict_confidence.simulated_detection_some_evidence_sr020_pct` | not present | 17 |
| `overfit_scalper_120.csv` | `evidence.checks[return_significance].detail` | DSR is 59.25% assuming N=20 strategy versions tried, below the 80% threshold. | DSR is 59.25% assuming N=20 strategy versions tried, below the 95% threshold. |
| `overfit_scalper_120.csv` | `evidence.checks[return_significance].threshold` | >= 80% (moderate >= 50%) | >= 95% (some evidence >= 80% and < 95%; moderate >= 50%) |
| `overfit_scalper_120.csv` | `evidence.what_would_change_state` | ["Moving to LOW OVERFIT RISK would require: DSR reaching at least 80% (currently 59.25% assuming N=20); walk-forward retention of at least 50% with positive later-period Sharpe.","State would move to HIGH OVERFIT RISK if DSR fell below 50%."] | ["Moving to LOW OVERFIT RISK would require: DSR reaching at least 95% (currently 59.25% assuming N=20); walk-forward retention of at least 50% with positive later-period Sharpe.","State would move to HIGH OVERFIT RISK if DSR fell below 50%."] |
| `overfit_scalper_120.csv` | `evidence.verdict_confidence.simulated_noise_fp_rate_pct` | 5.4 | 1 |
| `overfit_scalper_120.csv` | `evidence.verdict_confidence.simulated_detection_sr020_pct` | 25 | 8 |
| `overfit_scalper_120.csv` | `evidence.verdict_confidence.simulated_noise_some_evidence_rate_pct` | not present | 4.4 |
| `overfit_scalper_120.csv` | `evidence.verdict_confidence.simulated_detection_some_evidence_sr020_pct` | not present | 17 |
| `overfit_scalper_120.csv` | `verdicts[luck_test].text` | Some evidence beyond luck, but not conclusive. Luck remains a reasonable explanation after allowing for 20 strategy versions tried (DSR 59.25%). | Inconclusive: luck could still explain these results after allowing for 20 strategy versions tried (DSR 59.25%). |

Both full samples also have updated `verdict_confidence.note` text:

> Strict noise control, modest power at n=120-249. In the seeded validation study (best of 20 pure-noise strategies, assuming N=20), LOW OVERFIT RISK false positives were 1.0% and detection at true per-trade Sharpe 0.20 was 8.0%. Simulation context only, not a forecast. The "Some evidence, more trades needed" tier, added after the study, accounted for 4.4% of the corresponding noise cases and 17.0% of detection cases. This tier is intermediate evidence, not the top verdict.

All six short committed samples (3–4 trades) retain `NO REPORT` and unavailable confidence. Their only changed field among those compared is `evidence.checks[return_significance].threshold`, which changes from `>= 80% (moderate >= 50%)` to `>= 95% (some evidence >= 80% and < 95%; moderate >= 50%)`. The new fields `evidence.some_evidence` and `overfitting.some_evidence` are `null` for all committed samples.

### 1.2 Intermediate-tier reference example

None of the committed sample logs falls into the intermediate tier. This synthetic 120-trade log does: P&L values generated by `numpy.random.default_rng(11).normal(240.0, 900.0, size=120)`, with trades every two days from 2025-01-02, starting cash $100,000 and N=20 (see `tests/test_verdict_tiers.py`).

| Field | Previous default / `LEGACY_VERDICT_CONFIG` | New default |
|---|---|---|
| `overfitting.verdict`, `evidence.overall_state` | `LOW OVERFIT RISK` | `Some evidence, more trades needed` |
| `overfitting.dsr_pct` | 94.00 | 94.00 (unchanged) |
| Evidence supports / weakens / cannot assess | 7 / 0 / 0 | 6 / 1 / 0 |
| `one_line_summary.key` | `low_overfit_risk` | `some_evidence_more_trades` |
| `one_line_summary.text` | Holds up so far: results look stronger than luck and held in later trades. | Some evidence, more trades needed: results held in later trades (DSR 94.00%, assuming N=20 strategy versions tried). About 15 more trades are needed to reach 95% DSR, if the observed results persist. |
| `verdict_confidence.level` | `moderate` | `low` |

For this example, `evidence.some_evidence` has `n_trials_assumed=20`, `benchmark_sharpe=0.1735`, `mintrl_trades=135`, `additional_trades_needed=15`, `additional_trades_approx=15`, and `estimate_status="available"`. Under `PROPOSED_VERDICT_CONFIG`, the same log is `MODERATE / UNDER-SAMPLED`.

In the 70 real-data strategies from the validation study, five changed from legacy `LOW OVERFIT RISK` to the new tier: `SPY_donchian_20_10`, `QQQ_rsi_mr_5_30_65`, `QQQ_bb_mr_20_2`, `TLT_rsi_mr_5_30_65`, and `XLF_rsi_mr_5_30_65`.

---

## 2. Exact Reference Numbers on Sample Files

### 2.1 `samples/robust_momentum_180.csv` (`n = 180`)
- **`report_status`:** `"FULL"`
- **`overfitting.verdict` (default / historical 95% study config):** `"LOW OVERFIT RISK"` / `"LOW OVERFIT RISK"`
- **`dsr_pct` / `psr_pct`:** `99.98` / `100.0` (`dsr_trials_note`: `"assuming N=20 strategy versions tried"`)
- **`one_line_summary`:** `"Holds up so far: results look stronger than luck and the last 40% of trades held up."`
- **`evidence`:** `"based on 7 of 7 checks"` (`supports: 7, weakens: 0, cannot_assess: 0`)
- **`verdict_confidence`:** `level="moderate"`, `simulated_noise_fp_rate_pct=1.0`, `simulated_detection_sr020_pct=8.0`, `simulated_noise_some_evidence_rate_pct=4.4`, `simulated_detection_some_evidence_sr020_pct=17.0`
- **`stability.halves`:** `sharpe_change_pct=-24.3`, `plain_summary="No clear change between the older and newer halves."`
- **`robustness.smallest_k_best_removed_net_le_zero`:** `status="ABOVE_ZERO"`, `headline="Still above zero after removing best 36 trades (20%)"`
- **`time_concentration`:** `flagged=false`; `best_3_months`: `58.11%` (baseline median `51.21%`, p95 `59.50%`, `p=0.0909`, `unusual=false`); `best_quarter` (`2026-Q1`): `44.39%` (baseline median `41.34%`, p95 `51.06%`, `p=0.2717`, `unusual=false`)
- **`sample_sufficiency`:** `vs_zero`: `mintrl_trades=17` (`sufficient=true`); `vs_deflated` (`benchmark_sharpe=0.1521`): `mintrl_trades=39` (`sufficient=true`)
- **`cost_scenarios`** (`observed_bps=0.0`):
  - Futures: low (`0.5 bps`) `+$33,736.25`, typical (`1.5 bps`) `+$33,016.25`, high (`4.0 bps`) `+$31,216.25`
  - FX Majors: low (`0.3 bps`) `+$33,880.25`, typical (`1.0 bps`) `+$33,376.25`, high (`3.0 bps`) `+$31,936.25`
  - Large-Cap Stocks: low (`1.0 bps`) `+$33,376.25`, typical (`3.0 bps`) `+$31,936.25`, high (`8.0 bps`) `+$28,336.25`
  - Crypto: low (`2.0 bps`) `+$32,656.25`, typical (`10.0 bps`) `+$26,896.25`, high (`25.0 bps`) `+$16,096.25`

### 2.2 `samples/overfit_scalper_120.csv` (`n = 120`)
- **`report_status`:** `"FULL"`
- **`overfitting.verdict` (default / historical 95% study config):** `"MODERATE / UNDER-SAMPLED"` / `"MODERATE / UNDER-SAMPLED"`
- **`dsr_pct` / `psr_pct`:** `59.25` / `98.04`
- **`one_line_summary`:** `"Inconclusive: the last 40% of trades fell short of the earlier results."`
- **`evidence`:** `"based on 7 of 7 checks"` (`supports: 4, weakens: 3, cannot_assess: 0`)
- **`verdict_confidence`:** `level="moderate"`, `simulated_noise_fp_rate_pct=1.0`, `simulated_detection_sr020_pct=8.0`, `simulated_noise_some_evidence_rate_pct=4.4`, `simulated_detection_some_evidence_sr020_pct=17.0`
- **`stability.halves`:** `sharpe_change_pct=-69.5`, `plain_summary="Newer half about 70% weaker, but the difference could be chance."`
- **`robustness.smallest_k_best_removed_net_le_zero`:** `status="BROKEN"`, `k=12` (`10.0%`), `headline="Gone after removing best 12 trades"`
- **`time_concentration`:** `flagged=false`; `best_3_months`: `86.00%` (baseline median `90.61%`, `p=0.6344`, `unusual=false`); `best_quarter` (`2026-Q1`): `75.67%` (baseline median `66.74%`, `p=0.2907`, `unusual=false`)
- **`sample_sufficiency`:** `vs_zero`: `mintrl_trades=77` (`sufficient=true`); `vs_deflated` (`benchmark_sharpe=0.1735`): `mintrl_trades=5885` (`sufficient=false`, `trades_needed=5765`, `years_needed=22.36`)
- **`cost_scenarios`** (`observed_bps=0.0`):
  - Futures: low `+$8,201.27`, typical `+$7,361.28`, high `+$5,261.29`
  - Large-Cap Stocks: low `+$7,781.27`, typical `+$6,101.28`, high `+$1,901.31`
  - Crypto: low `+$6,941.28`, typical `+$221.32`, high `-$12,378.61` (turns negative)

### 2.3 `samples/sample_ibkr_flex.csv` (`n = 3`)
- **`report_status`:** `"NO_REPORT"`
- **`overfitting.verdict`:** `"NO REPORT"`
- **`dsr_pct` / `psr_pct`:** `null` / `null`
- **`one_line_summary`:** `"Too few trades to judge. Found 3; need at least 2 more to generate a report."`
- **`evidence`:** `"based on 2 of 7 checks"` (`supports: 1, weakens: 1, cannot_assess: 5`)
- **`verdict_confidence.level`:** `"unavailable"`
- **`sample_sufficiency`:** `vs_zero`: `mintrl_trades=12` (`trades_needed=9`); `vs_deflated`: `is_infinite=true`, `mintrl_trades=null`

### 2.4 `samples/multi_version/sample_strategy_versions.csv` (`60 periods x 5 versions`)
- **`status`:** `"OK"`, `n_periods=60`, `n_versions=5`
- **`pbo_pct`:** `0.0`, `prob_oos_loss_pct`: `0.0`, `prob_oos_loss_mean_pct`: `0.0`
- **`degradation_slope` / `degradation_intercept`:** `-0.389` / `1.0664`
- **`sensitivity`:**
  - `share_positive_sharpe_pct`: `40.0`, `share_positive_mean_pct`: `40.0`
  - `sharpe_distribution`: `min=-0.1583, q25=-0.1261, median=-0.0935, q75=0.0482, max=0.681, iqr=0.1743`
  - `rank_stability`: `half_split_spearman=0.3`, `top_first_half_version_index=2`, `top_first_half_second_half_rank=1` (`100.0%` percentile, second-half Sharpe `0.6441`)

---

## 3. Web-Developer Handoff Notes

1. **New top-level keys returned by `run_full_audit()`:**
   - `report_status`: `"NO_REPORT" | "DESCRIPTIVE_ONLY" | "PROVISIONAL" | "FULL"`
   - `one_line_summary`: `{ key, text, note }` — render directly under the top verdict badge.
   - `evidence`: `{ coverage_label, assessed_count, total_count, supports_count, weakens_count, cannot_assess_count, checks[7], what_would_change_state, verdict_confidence, one_line_summary, config_name, some_evidence }`.
   - `sample_sufficiency`: `{ status, vs_zero, vs_deflated }` — handle `is_infinite=true` (`mintrl_trades=null`) by showing `reason`.
   - `time_concentration`: `{ status, flagged, n_months, n_quarters, best_3_months, best_quarter }` — only show a warning badge when `flagged === true`.
   - `cost_scenarios`: `{ assumptions_editable, note, by_asset_class: { futures, fx_majors, large_cap_stocks, crypto } }` — allow user-edited `bps_per_side` overrides via `compute_cost_scenarios(trades, asset_class, custom_bps=...)`.
2. **Standalone multi-version endpoint:** Call `compute_multi_version_analysis(returns_matrix)` only when the user uploads a `T x k` matrix with `k >= 2`. Never display PBO for a single strategy log (`k < 2` returns `status="NA"`).
3. **Null-aware rendering:** `overfitting.dsr_pct` and `overfitting.psr_pct` are now `null` when `n < 10` or return variance is zero — display `"n/a"` alongside `overfitting.dsr_trials_note`.
4. **Legacy and study configurations:** The 95% rule and intermediate tier are the default. To restore the previous 80% rules, pass `verdict_config=LEGACY_VERDICT_CONFIG` to `run_full_audit()`. `PROPOSED_VERDICT_CONFIG` reproduces the study's 95% rules without the intermediate tier. See `docs/verdict_tier_spec.md`.

## 4. Stability headline update

The stability headline uses the existing two-sided Welch test on per-trade returns. When p >= 0.05 or the test is undefined, larger observed differences are described with the caveat "but the difference could be chance."; smaller differences use "No clear change between the older and newer halves." This supersedes the earlier stability wording in section 1 and the summaries in section 1.2. Current values for every sample are in `docs/stability_headline_spec.md`. Detectable wording, verdicts and `sharpe_change_pct` are unchanged.
