# Engine v2 reference numbers (31 Dec 2026, 97 tests pass)

New modules: frequency.py (infer_periods_per_year), daily.py (compute_daily_ratios), moments.py (sample_moments, bias-corrected skew, Pearson kurtosis), propfirm.py (simulate_prop_firm_days, PROP_FIRM_PRESETS), verdicts.py (plain_english_verdicts), check_numbers.py (check_our_numbers). run_full_audit keys: overfitting.periods_per_year(_source), overfitting.daily, overfitting.dsr_trials, prop_firm_daily, verdicts, check_numbers.

| | robust_momentum_180 | overfit_scalper_120 | sample_ibkr_flex | Replay JSON sample |
|---|---|---|---|---|
| periods_per_year (source) | 250.9351 (inferred) | 257.8235 (inferred) | 252 (fallback, span under 7 days) | 252 (fallback) |
| Sharpe per trade | 0.4196 | 0.1957 | 0.5218 | 0.3618 |
| Sharpe annualised | 6.647 | 3.142 | 8.283 | 5.743 |
| Daily Sharpe | 6.661 | 3.107 | 8.283 | 50.898 (3 days, not meaningful) |
| Daily Sortino | 14.534 | 4.99 | 29.404 | n/a (no losing day) |
| Skew | 0.205 | -0.221 | -0.088 | 1.472 |
| Kurtosis (excess) | 2.785 (-0.215) | 3.929 (0.929) | 1.5 (-1.5) | 4.511 (1.511) |
| PSR | 100.0 | 98.04 | 76.11 | 99.53 |
| DSR (N=20) | 99.98 | 59.25 | 21.68 | 55.83 |
| DSR curve N=1,2,5,10,20,50,100,200,500 | 100,100,100,100,99.98,99.93,99.82,99.61,99.07 | 98.04,94.09,82.0,70.8,59.25,44.93,35.49,27.49,19.1 | 76.11,61.85,41.02,29.91,21.68,14.05,10.06,7.18,4.57 | 99.53,97.3,85.53,71.47,55.83,36.78,25.29,16.64,9.04 |
| Mean / std per-trade return | 0.00163883 / 0.00390588 | 0.00069564 / 0.00355456 | 0.00161526 / 0.00309564 | 0.00054145 / 0.00149652 |
| SR0 | 0.1521 | 0.1735 | 1.0974 | 0.3414 |

Prop-firm, robust_momentum_180 (seed 42, 10,000 sims; day-level iid bootstrap):
| Preset | Pass | 95% CI | Unresolved | Median days to pass |
|---|---|---|---|---|
| FTMO 2-Step Phases 1 and 2 (60-day sim horizon per phase; updated 2027-01-02) | 66.72% | 65.79–67.64 | 33.28% | 71 |
| Topstep 50K (60-day horizon) | 95.37% | 94.94–95.76 | 4.48% | 30 |
| Apex 50K EOD (21 trading days) | 18.34% | 17.59–19.11 | 81.6% | 18 |

Notes for the browser port:
- The JS in report.py render_html_dashboard still annualises with sqrt(252) and uses the old skew/kurtosis formulas, so it needs aligning.
- The verdict text must be copied verbatim from verdicts.py. The prop-firm sentence now also states the unresolved share.
- The cost sentence's dollars-per-side variant needs contract_size_known=False from the importer (MT5 without contract size).
- Apex preset: no trailing lock by default (Tradovate trails indefinitely; Rithmic/Wealthcharts stop at $53k). 30 days of access is approximated as 21 trading days (unverified).
