# Engine v3 reference numbers (31 Dec 2026, 116 tests pass)

New modules: stability.py (compute_stability), significance.py (lo_adjusted_sharpe, clustered_mean_test, compute_significance), runs.py (runs_test), spa.py (spa_test), live_compare.py (compare_live_backtest), stats_utils.py. propfirm.py adds the funded first-payout phase and open_trade_dip_pct. run_full_audit keys: stability, significance, runs_test, live_comparison (with live_trades), pbo + spa (with strategy_versions), prop_firm_daily[*].payout. Seeds: prop sims seed 42 (funded phase seed 43), 10,000 sims; bootstrap comparisons seed 42, B = 2000.

| | robust_momentum_180 | overfit_scalper_120 | Replay JSON sample |
|---|---|---|---|
| Older half n / mean return / Sharpe | 90 / 0.001824 / 0.4786 | 60 / 0.001060 / 0.3025 | 23 / 0.000543 / 0.3426 |
| Newer half n / mean return / Sharpe | 90 / 0.001453 / 0.3624 | 60 / 0.000331 / 0.0921 | 8 / 0.000536 / 0.4122 |
| Newer half net P&L above zero | yes | yes | yes |
| Welch t / df / p | -0.6358 / 177.54 / 0.5257 | -1.1237 / 117.92 / 0.2634 | -0.0133 / 14.86 / 0.9895 |
| CUSUM alarm | no (max low 3.62) | yes, downward, trade 87, 2026-05-07 | no |
| Sharpe annualised / Lo-adjusted / scaling | 6.6465 / 6.0829 / 0.9152 | 3.1424 / 2.0863 / 0.6639 | 5.7435 / 10.3069 / 1.7945 |
| Lo max lag | 10 | 10 | 7 |
| Clustered t / p (one-sided) / clusters | 4.7035 / 0.0008 / 9 (unreliable) | 1.9574 / 0.0538 / 6 (unreliable) | n/a (1 month) |
| Runs / expected / z / p | 86 / 85.12 / 0.140 / 0.8883 | 55 / 58.18 / -0.613 / 0.5401 | 19 / 16.35 / 0.976 / 0.3291 |
| Longest losing streak / P(streak >= that) | 6 / 0.2565 | 8 / 0.0377 | 3 / 0.8432 |

Prop firm on robust_momentum_180 (seed 42, 10,000 sims, dip 0):

| Preset | P(pass) | P(first payout) | 95% CI | P(payout given pass) | Median funded days to payout |
|---|---|---|---|---|---|
| FTMO 2-Step (Phases 1 and 2; updated 2027-01-02) | 66.72% | 66.71% | 65.78–67.63 | 99.99% | 10 |
| Topstep 50K | 95.37% | 95.30% | 94.87–95.70 | 99.93% | 12 |
| Apex 50K EOD | 18.34% | 17.87% | 17.13–18.63 | 97.44% | 27 |

compare_live_backtest, backtest = robust_momentum_180 trades 1–120, live = trades 121–180 (seed 42, B = 2000):
mean return backtest 0.001603, live 0.002051; Welch t 0.6231, df 97.19, p 0.5346; KS D 0.1583, p 0.2460; win rate 63.33% vs 61.67%, ratio 0.9737; profit factor 2.8751 vs 2.8053, ratio 0.9757; Sharpe per trade backtest 0.4164, live 0.4225, difference 0.0061, bootstrap 95% CI [-0.2799, 0.3391]; P(backtest-like live mean this low or lower) 0.8136.

SPA synthetic matrix: numpy default_rng(2026), T = 250, 4 columns ~ N(0.0020, 0.01), N(0, 0.01), N(-0.0015, 0.01), N(-0.0030, 0.012). SPA seed 42, B = 2000, block size 1. Statistic 4.0255; p lower / consistent / upper = 0 / 0 / 0. Null version (each column centred, then shifted by -0.0005): statistic 0; p = 1 / 1 / 1.

Verdict sentences (momentum):
- Comparing the older and newer halves of the log, the difference in average return per trade is not detectable (Welch p = 0.526). Per-trade Sharpe was 0.479 in the older half and 0.362 in the newer half, and the newer half finished above zero on its own.
- The drift check (CUSUM) did not flag a shift in per-trade results after the first half of the log.
- The order of wins and losses showed no statistically detectable departure from a random sequence (86 runs, 85.1 expected, p = 0.888). The longest losing streak was 6 trades; with this win/loss mix, a streak at least that long appears in 25.65% of random orderings of the same length.

Verdict sentences (scalper):
- Comparing the older and newer halves of the log, the difference in average return per trade is not detectable (Welch p = 0.263). Per-trade Sharpe was 0.303 in the older half and 0.092 in the newer half, and the newer half finished above zero on its own.
- The drift check (CUSUM) flagged a downward shift in per-trade results at trade 87 (2026-05-07).
- The order of wins and losses showed no statistically detectable departure from a random sequence (55 runs, 58.2 expected, p = 0.540). The longest losing streak was 8 trades; with this win/loss mix, a streak at least that long appears in 3.77% of random orderings of the same length.

Live-comparison sentence (momentum 120 / 60):
- Comparing the live log with the backtest log, the difference in average return per trade is not detectable (Welch p = 0.535); the difference between their distributions is not detectable (KS p = 0.246). Per-trade Sharpe was 0.423 live and 0.416 in the backtest (bootstrap 95% range for the difference -0.280 to 0.339). If live trades behaved like the backtest, an average live result this low or lower would occur in about 81.36% of cases. This describes the supplied past trades only.
