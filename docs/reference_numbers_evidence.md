# Reference Numbers & Web-Developer Handoff — Evidence & Audit Upgrades

Generated directly from the QuantAudit engine on the committed sample files (`starting_cash=100000.0`, `prop_n_sims=10000`).

## 1. Changed Values from Owner-Approved Default Fixes

The following behaviors are now **enabled by default** across `run_full_audit()`, `compute_overfitting_metrics()`, `compute_stability()`, `compute_robustness()`, and `plain_english_verdicts()`:

| Area | Previous Default | New Default | Affected Sample / Test |
|---|---|---|---|
| Trade minimums (`< 5` trades) | Returned `INSUFFICIENT DATA` with numeric `psr_pct` / `dsr_pct` | `report_status="NO_REPORT"`, `verdict="NO REPORT"`, states how many more trades are needed (`5 - n`); `psr_pct=None`, `dsr_pct=None` | `sample_ibkr_flex.csv` (`n=3`: `dsr_pct: null`, `psr_pct: null`, `"Found 3; need at least 2 more to generate a report."`); `tests/test_published_examples.py::test_exact_zero_equity`, `tests/test_round2_hardening.py::test_insufficient_first` |
| Trade minimums (`5–9` trades) | Returned `INSUFFICIENT DATA` with numeric PSR/DSR | `report_status="DESCRIPTIVE_ONLY"`, `verdict="INSUFFICIENT DATA"`, `psr_pct=None`, `dsr_pct=None` | Any 5–9 trade log |
| Trade minimums (`10–29` trades) | `INSUFFICIENT DATA` | `report_status="PROVISIONAL"`, `verdict="INSUFFICIENT DATA"` (PSR/DSR computed if `std > 1e-12`, flagged provisional) | Any 10–29 trade log |
| Zero return variance (`std <= 1e-12`) | Could produce `0.0` or degenerate PSR/DSR | `psr_pct=None`, `dsr_pct=None` | Constant-return / all-zero logs |
| Stability halves (`stability.halves`) | Raw older/newer Sharpe only | Adds `sharpe_change_pct` and `plain_summary` (omits percentage when older Sharpe `<= 0`) | `overfit_scalper_120.csv`: `-69.5%`, `"Per-trade Sharpe in the newer half was about 70% lower (0.303 to 0.092)."` |
| Profit concentration on losing logs | `k: null` with generic note | `status="NO_NET_PROFIT"`, `headline="No net profit to remove"` (winning logs get `status="BROKEN"` or `"ABOVE_ZERO"` with plain headline) | Losing trade logs; `overfit_scalper_120.csv` -> `"Gone after removing best 12 trades"` |
| One-line summary | Not generated from evidence breakdown | `audit["one_line_summary"]` and `evidence["one_line_summary"]` generated directly from the 7-check evidence breakdown (uses `"Inconclusive"`, never `"Unproven"`) | All logs |
| Assumed trials beside DSR | Only numeric `n_trials_assumed` | Adds `overfitting["dsr_trials_note"] = "assuming N=<k> strategy versions tried"` and surfaces it in `evidence` and `verdicts` | All logs |
| Prop-firm unresolved share | Only `pass_prob_pct` / `fail_prob_pct` in verdict value | Exposes `unresolved_pct` in every prop-firm verdict's `value` dict | All logs with prop-firm simulation |
| Stricter 90/95 thresholds | Not present | Behind `PROPOSED_VERDICT_CONFIG` switch — **OFF by default** (`DEFAULT_VERDICT_CONFIG` keeps 80/50) | Opt-in only via `verdict_config=PROPOSED_VERDICT_CONFIG` |

---

## 2. Exact Reference Numbers on Sample Files

### 2.1 `samples/robust_momentum_180.csv` (`n = 180`)
- **`report_status`:** `"FULL"`
- **`overfitting.verdict` (default / proposed):** `"LOW OVERFIT RISK"` / `"LOW OVERFIT RISK"`
- **`dsr_pct` / `psr_pct`:** `99.98` / `100.0` (`dsr_trials_note`: `"assuming N=20 strategy versions tried"`)
- **`one_line_summary`:** `"Holds up so far: results look stronger than luck and held in later trades."`
- **`evidence`:** `"based on 7 of 7 checks"` (`supports: 7, weakens: 0, cannot_assess: 0`)
- **`verdict_confidence`:** `level="moderate"`, `simulated_noise_fp_rate_pct=5.4`, `simulated_detection_sr020_pct=25.0`
- **`stability.halves`:** `sharpe_change_pct=-24.3`, `plain_summary="Per-trade Sharpe in the newer half was about 24% lower (0.479 to 0.362)."`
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
- **`overfitting.verdict` (default / proposed):** `"MODERATE / UNDER-SAMPLED"` / `"MODERATE / UNDER-SAMPLED"`
- **`dsr_pct` / `psr_pct`:** `59.25` / `98.04`
- **`one_line_summary`:** `"Inconclusive: results weakened in later trades."`
- **`evidence`:** `"based on 7 of 7 checks"` (`supports: 4, weakens: 3, cannot_assess: 0`)
- **`stability.halves`:** `sharpe_change_pct=-69.5`, `plain_summary="Per-trade Sharpe in the newer half was about 70% lower (0.303 to 0.092)."`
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
   - `evidence`: `{ coverage_label, assessed_count, total_count, supports_count, weakens_count, cannot_assess_count, checks[7], what_would_change_state, verdict_confidence, one_line_summary, config }`.
   - `sample_sufficiency`: `{ status, vs_zero, vs_deflated }` — handle `is_infinite=true` (`mintrl_trades=null`) by showing `reason`.
   - `time_concentration`: `{ status, flagged, n_months, n_quarters, best_3_months, best_quarter }` — only show a warning badge when `flagged === true`.
   - `cost_scenarios`: `{ assumptions_editable, note, by_asset_class: { futures, fx_majors, large_cap_stocks, crypto } }` — allow user-edited `bps_per_side` overrides via `compute_cost_scenarios(trades, asset_class, custom_bps=...)`.
2. **Standalone multi-version endpoint:** Call `compute_multi_version_analysis(returns_matrix)` only when the user uploads a `T x k` matrix with `k >= 2`. Never display PBO for a single strategy log (`k < 2` returns `status="NA"`).
3. **Null-aware rendering:** `overfitting.dsr_pct` and `overfitting.psr_pct` are now `null` when `n < 10` or return variance is zero — display `"n/a"` alongside `overfitting.dsr_trials_note`.
4. **Opt-in stricter thresholds:** To preview or enable the 95% DSR rule after owner review, pass `verdict_config=PROPOSED_VERDICT_CONFIG` to `run_full_audit()`.
