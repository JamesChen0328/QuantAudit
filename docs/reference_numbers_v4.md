# Engine v4 reference numbers (31 Dec 2026, 160 tests pass)

New modules: robustness.py (compute_robustness), rule_diff.py (compare_rule_sets). PROP_FIRM_PRESETS gains a `history` list. run_full_audit keys: robustness, rule_comparison (default: Apex legacy 50K evaluation vs current Apex 50K EOD evaluation; override with rule_sets). check_our_numbers keys: robustness_inputs, rule_comparison_inputs. Verdict sections: robustness, rule_comparison. Random-drop bootstrap: seed 42, B = 2000. Rule comparison: seed 42, 10,000 sims, dip 0.

## Robustness panel

| | robust_momentum_180 | overfit_scalper_120 | Replay JSON sample |
|---|---|---|---|
| Trades | 180 | 120 | 31 |
| Net P&L / Sharpe per trade / profit factor | 34,096.25 / 0.4196 / 2.8479 | 8,621.27 / 0.1957 / 1.6485 | 1,688.79 / 0.3618 / 3.3502 |
| Best 1 removed: net / Sharpe / PF | 32,617.87 / 0.4118 / 2.7678 | 7,590.35 / 0.1788 / 1.5710 | 1,189.59 / 0.3096 / 2.6555 |
| Best 3 removed | 29,963.58 / 0.3960 / 2.6239 | 5,721.11 / 0.1433 / 1.4304 | 443.75 / 0.1699 / 1.6175 |
| Best 5 removed | 27,631.70 / 0.3787 / 2.4975 | 4,062.79 / 0.1082 / 1.3056 | -13.34 / -0.0065 / 0.9814 |
| Best 10% removed (k) | 15,992.95 / 0.2643 / 1.8668 (18) | -158.70 / -0.0033 / 0.9881 (12) | 443.75 / 0.1699 / 1.6175 (3) |
| Worst 1 removed | 34,974.44 / 0.4367 / 2.9902 | 9,875.34 / 0.2397 / 1.8203 | 1,833.75 / 0.4116 / 4.1969 |
| Worst 3 removed | 36,571.63 / 0.4697 / 3.2891 | 11,355.34 / 0.2900 / 2.0754 | 2,041.36 / 0.4963 / 6.5775 |
| Worst 5 removed | 37,939.25 / 0.5003 / 3.5971 | 12,582.32 / 0.3356 / 2.3482 | 2,230.14 / 0.5936 / 13.5840 |
| Worst 10% removed (k) | 44,340.18 / 0.6894 / 6.4023 (18) | 15,862.47 / 0.4892 / 3.6209 (12) | 2,041.36 / 0.4963 / 6.5775 (3) |
| Smallest k of best trades to reach net <= 0 | none up to 20% (36 trades) | 12 (10.0%) | 5 (16.13%) |
| Drop 10% at random: P(net <= 0) / Sharpe 5th pct / median net | 0.000 / 0.3786 / 30,650.74 | 0.000 / 0.1462 / 7,757.98 | 0.000 / 0.2794 / 1,575.61 |
| Drop 20% at random: P(net <= 0) / Sharpe 5th pct / median net | 0.000 / 0.3596 / 27,416.03 | 0.000 / 0.1197 / 6,876.94 | 0.000 / 0.2372 / 1,392.88 |
| Periods (span days) | quarters (262) | quarters (170) | quarters (6) |
| Share of periods above zero | 3 of 3 | 2 of 2 | 1 of 1 |
| Top 5 trades: P&L / share of net | 6,464.55 / 18.96% | 4,558.48 / 52.87% | 1,702.13 / 100.79% |
| Top day: P&L / date / share of net | 1,478.38 / 2026-03-10 / 4.34% | 1,030.92 / 2026-06-18 / 11.96% | 758.14 / 2026-12-15 / 44.89% |

By period (n / net P&L / Sharpe per trade):

| | robust_momentum_180 | overfit_scalper_120 | Replay JSON sample |
|---|---|---|---|
| 2026-Q1 | 60 / 15,134.48 / 0.6129 | 60 / 6,523.51 / 0.3025 | - |
| 2026-Q2 | 60 / 5,957.51 / 0.2272 | 60 / 2,097.76 / 0.0921 | - |
| 2026-Q3 | 60 / 13,004.26 / 0.4225 | - | - |
| 2026-Q4 | - | - | 31 / 1,688.79 / 0.3618 |

## Prop-rule time machine

Default comparison, Apex legacy 50K evaluation (history entry) vs Apex 50K EOD evaluation:

| | robust_momentum_180 | overfit_scalper_120 | Replay JSON sample |
|---|---|---|---|
| Pass, legacy / current | 18.34% / 18.34% | 0.37% / 0.37% | 100.00% / 100.00% |
| Difference (points), 95% range | 0.00, [-0.03, 0.03] | 0.00, [-0.04, 0.04] | 0.00, [-0.04, 0.04] |
| Paired: both / legacy only / current only / neither | 1834 / 0 / 0 / 8166 | 37 / 0 / 0 / 9963 | 10000 / 0 / 0 / 0 |
| Actual sequence, legacy / current | pass day 34 (2026-02-14) / pass day 34 | pass day 60 (2026-03-20) / pass day 60 | unresolved after 3 days / unresolved |
| Divergence | none | none | none |

On these three logs no simulated path changed outcome between the legacy and current Apex rules: the paths that failed broke the loss limit by enough to fail under both thresholds, and the rest reached the target.

Requested example on robust_momentum_180: Topstep 50K current rules (trailing max loss $2,000) vs a variant with a $1,500 trailing max loss (a variant, not a historical rule set):

| Item | Value |
|---|---|
| Pass, current / variant | 95.37% / 95.11% |
| Difference (points), 95% range (Newcombe paired) | -0.26, [-0.37, -0.16] |
| Paired: both / current only / variant only / neither | 9511 / 26 / 0 / 463 |
| Flip current pass to variant fail / reverse | 0.26% / 0.00% |
| Most common flip cause | variant rules: maximum overall loss (26 paths) |
| McNemar p (continuity corrected) | 9.4e-07 |
| Actual sequence, current / variant | pass day 34 (2026-02-14) / pass day 34 (2026-02-14) |
| Divergence | none |

## Verdict sentences

robust_momentum_180 robustness: "Removing the best 3 trades leaves net P&L at $29,963.58; net P&L stayed above zero after removing the best trades, up to 20% of the log. Dropping 10% of trades at random, net P&L was at or below zero in 0% of resamples. 3 of 3 calendar quarters in the log finished above zero. The top 5 trades accounted for 18.96% of net P&L, and the best day for 4.34%. This describes the supplied past trades only."

overfit_scalper_120 robustness: "Removing the best 3 trades leaves net P&L at $5,721.11; net P&L reached zero or below after removing the best 12 trades (10% of the 120-trade log). ..."

Replay JSON sample robustness: "Removing the best 3 trades leaves net P&L at $443.75; net P&L reached zero or below after removing the best 5 trades (16.13% of the 31-trade log). ..."
