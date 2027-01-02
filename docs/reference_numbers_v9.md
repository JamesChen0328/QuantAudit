# QuantAudit Reference Numbers — v9 (14 Additional Prop Firms, RZR Update and Orion Review)

Date: 2027-01-02. Engine settings: `n_paths=10000`, `seed=42`, `starting_cash=100000.0`, `include_payout=True`.
All 16 presets are loaded from `quantaudit/data/prop_presets.json` and simulated on demand via `prop_presets=[...]` (default `run_full_audit` continues to simulate the 8 original presets for speed).

## Pass and First-Payout Odds

| Preset key | Momentum Pass % | Momentum 1st Payout % | Scalper Pass % | Scalper 1st Payout % | Replay Pass % | Replay 1st Payout % |
|---|---:|---:|---:|---:|---:|---:|
| `brightfunded_2step_bright_100k` | 84.30% | 84.28% | 5.75% | 5.67% | 100.00% | 100.00% |
| `aquafunded_2step_standard_100k` | 84.30% | 84.28% | 5.75% | 5.10% | 100.00% | 100.00% |
| `fortraders_classic_100k` | 84.30% | 84.28% | 5.75% | 5.10% | 100.00% | 100.00% |
| `funded_family_one_velocity_100k` | 91.21% | 86.53% | 21.52% | 7.22% | 100.00% | 100.00% |
| `audacity_ability_challenge_100k` | 66.72% | 66.71% | 1.13% | 1.11% | 100.00% | 100.00% |
| `atlas_funded_2step_100k` | 84.30% | 84.22% | 5.75% | 3.48% | 100.00% | 100.00% |
| `funded_trader_markets_2step_plus_100k` | 84.30% | 84.21% | 5.75% | 3.38% | 100.00% | 100.00% |
| `atmos_funded_2step_standard_100k` | 66.72% | 66.71% | 1.13% | 1.10% | 100.00% | 100.00% |
| `orion_funded_standard_100k` | 91.17% | n/a | 11.10% | n/a | 100.00% | n/a |
| `rzr_funded_enhanced_2step_100k` | 66.72% | 66.71% | 1.13% | 1.02% | 100.00% | 100.00% |
| `traderscale_speedy_100k` | 68.24% | 68.05% | 2.82% | 2.44% | 100.00% | 100.00% |
| `hyrotrader_one_step_100k` | 68.24% | 68.24% | 2.82% | 2.81% | 100.00% | 100.00% |
| `breakout_1step_classic_100k` | 68.24% | 68.24% | 2.82% | 2.81% | 100.00% | 100.00% |
| `daytraders_static_50k` | 88.46% | 85.24% | 16.88% | 6.82% | 100.00% | 100.00% |
| `vest_evaluation_100k_10pct_6pct` | 68.24% | 68.24% | 2.82% | 2.81% | 100.00% | 100.00% |
| `propr_classic_1step_100k` | 68.24% | 68.24% | 2.82% | 2.81% | 100.00% | 100.00% |

## Payout Changes

- **Orion Funded:** Payout simulation remains unavailable because the payout addendum provides no new evidence. Orion Funded doesn't publish a minimum payout. Payout odds are therefore not simulated.
- **RZR Funded:** Payout simulation is restored using the official help centre: a $20 minimum request and three funded days with 0.5% profit each.
- **Audacity Capital:** Official terms confirm a 5% daily loss limit on the funded Ability Challenge account, so the funded daily loss is $5,000 and payout simulation is enabled. Source: https://audacity.capital/terms-and-conditions/
- **Funded Family One:** No separate minimum withdrawal is stated. The simulation requires the published $6,000 of realized profit before a payout.
- RZR was previously unavailable because payout information was missing. The firm did not change its rules, so no historical rule period was added. The change is recorded in the preset change log.

## Batch 5: Crypto and Continuous Trading

All five batch 5 firms publish a minimum payout on their own websites, so first-payout simulation is enabled for each. HyroTrader, Breakout, Vest Markets and Propr are crypto firms. DayTraders is a 50K futures account and uses the same starting cash as the other reference runs; trade results are scaled to the preset account size.

The simulation keeps Saturday and Sunday trades and groups closed trades by the calendar date recorded in the log. It does not convert time zones or apply firm-specific reset times. HyroTrader and Propr reset at 00:00 UTC, and Breakout resets at 00:30 UTC. Vest Markets does not state a daily reset time for the selected account. Only days with closed trades are simulated.

## Preset Rules and Verified Sources (checked 2027-01-02)

### `brightfunded_2step_bright_100k` — BrightFunded 2-Step Bright 100K (Phases 1 and 2)
- **Market / Size / Fee:** CFD | $100,000 | Fee: 477 EUR (one-off)
- **Evaluation:** P1 target $8,000, P2 target $5,000; Daily loss: $4,000 (day_start); Max loss: $8,000 (static, eod); Min days: 0; 3 qualifying days of at least $500 per phase; Horizon: 60 trading days per phase
- **Funded:** $8,000 max loss (static). The funded account has the same 4% daily loss limit and fixed 8% maximum loss. The first payout is available 14 calendar days after the first funded trade, then every 14 days. There is no required profit buffer and no minimum payout. The profit split is 80%.
- **Sources:** https://help.brightfunded.com/en/articles/18450320-2-step-bright-evaluation-rules, https://brightfunded.com/cfds/2-step-bright

### `aquafunded_2step_standard_100k` — AquaFunded 2 Step Standard 100K (Steps 1 and 2)
- **Market / Size / Fee:** CFD | $100,000 | Fee: null (unconfirmed)
- **Evaluation:** P1 target $8,000, P2 target $5,000; Daily loss: $5,000 (day_start); Max loss: $8,000 (static, eod); Min days: 0; 3 qualifying days of at least $500 per phase; Horizon: 60 trading days per phase
- **Funded:** $8,000 max loss (static). The first payout is available 14 days after the first funded trade, then every 14 days. The minimum payout is $100. Three days with at least 0.5% profit each are required before every payout. There is no consistency rule on 2 Step Standard. The profit split is 90%.
- **Sources:** https://help.aquafunded.com/en/articles/15281226-2-step-standard, https://www.aquafunded.com/help/rewards/rewards-cfds, https://www.aquafunded.com/

### `fortraders_classic_100k` — For Traders Classic 100K (Phases 1 and 2)
- **Market / Size / Fee:** CFD | $100,000 | Fee: null (unconfirmed)
- **Evaluation:** P1 target $8,000, P2 target $5,000; Daily loss: $4,000 (initial); Max loss: $8,000 (static, eod); Min days: 0; 3 qualifying days of at least $500 per phase; Horizon: 60 trading days per phase
- **Funded:** $8,000 max loss (static). The Master Account follows a 14-day payout cycle. Each cycle allows a payout between $100 and $10,000. Three days with at least 0.5% profit each are required between payouts. There is no consistency rule. The standard profit split is 80%.
- **Sources:** https://help.fortraders.com/en/articles/15378600-classic-account-forex, https://help.fortraders.com/en/articles/9259647-what-does-the-daily-drawdown-mean-and-how-is-it-calculated, https://fortraders.com/challenges

### `funded_family_one_velocity_100k` — Funded Family One Velocity 100K
- **Market / Size / Fee:** FUTURES | $100,000 | Fee: 475 USD (monthly)
- **Evaluation:** P1 target $7,000; Daily loss: None; Max loss: $3,250 (trailing, intraday); Min days: 3; Horizon: 60 trading days per phase
- **Funded:** $3,250 max loss (trailing). Funded Velocity uses the same trailing loss limit, which changes during the day, and has no daily loss limit. A payout requires three trading days with at least $200 of profit each. At least $6,000 of profit must be made from closed trades since the last payout. The best day is limited to 40%. Each payout can be up to $2,250. The profit split is 90%.
- **Sources:** https://intercom.help/funded-futures-family/en/articles/15850710-velocity-evaluation, https://intercom.help/funded-futures-family/en/articles/15878902-velocity-payout-requirements, https://intercom.help/funded-futures-family/en/articles/15879485-velocity-drawdown, https://intercom.help/funded-futures-family/en/articles/15879043-velocity-consistency, https://intercom.help/funded-futures-family/en/articles/15851015-velocity-funded-account, https://fundedfamilyone.com/

### `audacity_ability_challenge_100k` — Audacity Capital Ability Challenge 100K (Challenge and Verification)
- **Market / Size / Fee:** CFD | $100,000 | Fee: 549 USD (one-off)
- **Evaluation:** P1 target $10,000, P2 target $5,000; Daily loss: $7,500 (day_start); Max loss: $15,000 (static, eod); Min days: 4; Horizon: 60 trading days per phase
- **Funded:** $10,000 max loss (static). The funded account has a 5% daily loss limit and a fixed 10% maximum loss. The first payout is available 14 days after the first funded trade, then every two weeks. There are no minimum trading days on the funded account. The minimum withdrawal is $20. The profit share is 75% below 10% profit and 85% above it.
- **Sources:** https://audacity.capital/knowledge-center/ability-challenge/, https://audacity.capital/knowledge-center/trading-guidelines/, https://audacity.capital/knowledge-center/getting-started/, https://audacity.capital/two-step-prop-firm-ability-challenge/, https://audacity.capital/terms-and-conditions/

### `atlas_funded_2step_100k` — Atlas Funded 2-Step 100K (Phases 1 and 2)
- **Market / Size / Fee:** CFD | $100,000 | Fee: null (unconfirmed)
- **Evaluation:** P1 target $8,000, P2 target $5,000; Daily loss: $5,000 (initial); Max loss: $10,000 (static, eod); Min days: 0; 3 qualifying days of at least $500 per phase; Horizon: 60 trading days per phase
- **Funded:** $10,000 max loss (static). The funded account has a fixed 10% maximum loss and a fixed 5% daily loss limit. The first payout is available after 14 days, then every 14 days. Each cycle requires five days with at least 0.5% profit from closed trades. A payout requires $100 of profit. The profit split is 90%.
- **Sources:** https://help.atlasfunded.com/two-step, https://help.atlasfunded.com/payouts, https://help.atlasfunded.com/platforms

### `funded_trader_markets_2step_plus_100k` — Funded Trader Markets 2-Step Plus 100K (Phases 1 and 2)
- **Market / Size / Fee:** CFD | $100,000 | Fee: 998 USD (one-off)
- **Evaluation:** P1 target $8,000, P2 target $5,000; Daily loss: $4,000 (initial); Max loss: $10,000 (static, eod); Min days: 0; 3 qualifying days of at least $500 per phase; Horizon: 60 trading days per phase
- **Funded:** $10,000 max loss (static). Funded payouts can be requested on demand after five trading days with at least 0.5% profit each. Profit must also be at least 1% of the initial balance. There is no consistency rule. The standard profit split is 70%.
- **Sources:** https://www.fundedtradermarkets.com/programs, https://fundedtradermarkets.com/faq/how-does-the-maximum-daily-drawdown-limit-for-the-2-step-plus-account-work, https://fundedtradermarkets.com/faq/category/payments-and-withdrawals, https://fundedtradermarkets.com/faq/is-there-a-requirement-for-a-minimum-number-of-trading-days, https://fundedtradermarkets.com/faq/category/2-step-plus-evaluation

### `atmos_funded_2step_standard_100k` — Atmos Funded 2-Step Standard 100K (Phases 1 and 2)
- **Market / Size / Fee:** CFD | $100,000 | Fee: 549 USD (one-off)
- **Evaluation:** P1 target $10,000, P2 target $5,000; Daily loss: $5,000 (day_start); Max loss: $10,000 (static, eod); Min days: 0; 3 qualifying days of at least $500 per phase; Horizon: 60 trading days per phase
- **Funded:** $10,000 max loss (static). The funded account has the same 5% daily loss limit and fixed 10% maximum loss. Standard payouts are available every 14 days, with a minimum of $100. The profit split can reach 90% with add-ons.
- **Sources:** https://help.atmosfunded.com/en/articles/12380559-2-step-standard-challenge, https://atmosfunded.com/rules/, https://atmosfunded.com/prop-firm-trading-rules-for-beginners/, https://help.atmosfunded.com/en/articles/12380567-compare-challenges-which-one-is-right-for-me

### `orion_funded_standard_100k` — Orion Funded Orion Standard 100K (Phases 1 and 2)
- **Market / Size / Fee:** CFD | $100,000 | Fee: 629 USD (one-off)
- **Evaluation:** P1 target $6,000, P2 target $6,000; Daily loss: $3,000 (day_start); Max loss: $6,000 (static, eod); Min days: 4; Horizon: 60 trading days per phase
- **Funded:** Not simulated (`payout_available: false`: Orion Funded doesn't publish a minimum payout. Payout odds are therefore not simulated.)
- **Sources:** https://www.orionfunded.com/2-step-orion-challenge, https://www.orionfunded.com/faq/programs/daily-loss, https://www.orionfunded.com/faq/programs/max-drawdown, https://www.orionfunded.com/faq/programs/challenge-phases, https://www.orionfunded.com/faq/payouts/payout-request

### `rzr_funded_enhanced_2step_100k` — RZR Funded 2 Step Enhanced 100K (Steps 1 and 2)
- **Market / Size / Fee:** CFD | $100,000 | Fee: 599 USD (one-off)
- **Evaluation:** P1 target $10,000, P2 target $5,000; Daily loss: $5,000 (day_start); Max loss: $10,000 (static, eod); Min days: 0; 3 qualifying days of at least $500 per phase; Horizon: 60 trading days per phase
- **Funded:** $10,000 max loss (static). The first payout can be requested 14 days after the first trade. The minimum request is $20. Each withdrawal cycle requires three days with 0.5% profit each. The standard profit split is 80%.
- **Sources:** https://rzrfunded.com/, https://rzrfunded.com/platforms/, https://help.rzrfunded.com/en/support/solutions/articles/158000470342-enhanced-2-step-

### `traderscale_speedy_100k` — Traderscale Speedy 1-Step 100K
- **Market / Size / Fee:** CFD | $100,000 | Fee: 716 USD (one-off)
- **Evaluation:** P1 target $10,000; Daily loss: $4,000 (initial); Max loss: $8,000 (trailing, intraday; stops rising at $100,000); Min days: 1; Horizon: 60 trading days
- **Funded:** $8,000 max loss (trailing). The funded account has the same daily loss limit of $4,000. Its $8,000 trailing loss floor follows the highest account value and stops rising at $100,000. Before each payout, at least ten trading days are required, and the best day must be less than 40% of profit. The first payout is available 30 days after receiving the funded account. Later payouts are available every 14 days after approval of the previous payout. A withdrawal requires at least $250 of account profit. There is no maximum payout. The standard profit split is 80%.
- **Correction:** The batch file set the daily loss limit to scale with the day's starting balance. The official rule sets a fixed 4% of the account's initial balance, so both the evaluation and funded stages use a fixed $4,000.
- **Sources:** https://help.traderscale.com/en/articles/16827454-speedy-rules-at-a-glance/, https://help.traderscale.com/en/articles/16827472-speedy-drawdown/, https://help.traderscale.com/en/articles/16827493-speedy-profit-target-trading-days/, https://www.traderscale.com/challenges/

### `hyrotrader_one_step_100k` — HyroTrader One-Step 100K
- **Market / Size / Fee:** Crypto | $100,000 | Fee: 749 USD (one-off)
- **Evaluation:** P1 target $10,000; Daily loss: $4,000 (initial); Max loss: $8,000 (static); Min days: 3; Horizon: 60 trading days
- **Funded:** $8,000 max loss (static). The funded account keeps the fixed daily loss limit of $4,000 and the fixed maximum loss of $8,000. There is no consistency rule on the funded account. The first payout is available once the trader's share of profit reaches $25. The trader's share starts at 80% and can rise to 90%. Payouts are made in USDT or USDC.
- **Correction:** Daily loss corrected to a fixed $4,000 in both phases, because the official limit is 4% of the initial balance. The first payout requires $31.25 of account profit, which gives the trader $25 after the 80% split.
- **Sources:** https://www.hyrotrader.com/trading-rules/, https://www.hyrotrader.com/faq/rules/, https://www.hyrotrader.com/, https://www.hyrotrader.com/faq/hyrotrader-account/, https://www.hyrotrader.com/faq/orders-billing-taxes/

### `breakout_1step_classic_100k` — Breakout 1-Step Classic 100K
- **Market / Size / Fee:** Crypto | $100,000 | Fee: 800 USD (one-off)
- **Evaluation:** P1 target $10,000; Daily loss: $3,000 (day_start); Max loss: $6,000 (static); Min days: 0; Horizon: 60 trading days
- **Funded:** $6,000 max loss (static). The funded account keeps the 3% daily loss limit and the fixed 6% maximum loss. Payouts can be requested on demand on any day, including weekends, when no positions are open. The trader must receive at least $50 after the profit split. The standard split is 80%, or 90% with an upgrade at checkout.
- **Correction:** The first payout requires $62.50 of account profit, which gives the trader $50 after the 80% split.
- **Sources:** https://intercom.help/breakoutprop/en/articles/11643732-what-types-of-breakout-evaluations-can-i-purchase, https://intercom.help/breakoutprop/en/articles/11644066-what-is-the-maximum-daily-loss-limit-in-the-breakout-evaluation, https://intercom.help/breakoutprop/en/articles/11644076-what-is-the-maximum-drawdown-limit-in-a-1-step-classic-breakout-evaluation, https://intercom.help/breakoutprop/en/articles/11643842-how-much-time-do-i-have-to-pass-the-breakout-evaluation, https://www.breakoutprop.com/pricing/, https://intercom.help/breakoutprop/en/articles/11647189-what-is-the-maximum-daily-loss-in-a-funded-account, https://intercom.help/breakoutprop/en/articles/11647194-how-is-the-maximum-drawdown-limit-calculated-for-1-step-classic-funded-accounts, https://intercom.help/breakoutprop/en/articles/11647230-what-is-the-minimum-payout-amount, https://intercom.help/breakoutprop/en/articles/11647224-when-can-i-request-a-payout-from-my-funded-account

### `daytraders_static_50k` — DayTraders Static 50K
- **Market / Size / Fee:** Futures | $50,000 | Fee: 60 USD (one-off)
- **Evaluation:** P1 target $3,750; Daily loss: none; Max loss: $1,000 (static); Min days: 2; Horizon: 60 trading days
- **Funded:** $1,000 max loss (static). Static Pro keeps the fixed loss floor at $49,000 and has no daily loss limit. A payout requires eight qualifying days since activation or the previous payout. Each day needs at least $200 of profit, and the best day can be at most 30% of the cycle's profit. A payout request must be between $500 and $2,000, in steps of $50. The balance must be at least $52,600 before requesting a payout and at least $52,000 afterwards. The trader receives 100% of the paid profit.
- **Correction:** The first payout requires $2,600 of account profit, because the balance must be at least $52,600 before requesting a payout.
- **Sources:** https://daytraders.com/help/articles/17684709-static-evaluation, https://daytraders.com/help/articles/17684724-static-drawdown, https://daytraders.com/, https://daytraders.com/help/articles/17684716-static-pro-account, https://daytraders.com/help/articles/17684719-static-payouts, https://daytraders.com/help/articles/17684722-static-consistency, https://daytraders.com/help/articles/17704097-qualifying-days-qdays

### `vest_evaluation_100k_10pct_6pct` — Vest Capital Evaluation 100K, 10% target, 6% drawdown, 80% split
- **Market / Size / Fee:** Crypto | $100,000 | Fee: 1790 USD (one-off)
- **Evaluation:** P1 target $10,000; Daily loss: none; Max loss: $6,000 (static); Min days: 0; Horizon: 60 trading days
- **Funded:** $6,000 max loss (static). The funded account keeps the same loss limits. The maximum loss is a fixed 6%, and Customizer accounts have no mandatory daily loss limit. Payouts can be requested on demand and usually arrive within 24 hours. The trader must receive at least $1. The profit split for this account is 80%.
- **Correction:** The first payout requires $1.25 of account profit, which gives the trader $1 after the 80% split. The fee is from the official documentation's example table; the live pricing page shows the current price.
- **Sources:** https://docs.vestmarkets.com/vest-capital/account-tiers, https://docs.vestmarkets.com/vest-capital/overview, https://docs.vestmarkets.com/vest-capital/loss-limits, https://docs.vestmarkets.com/vest-capital/claiming-profit

### `propr_classic_1step_100k` — Propr Classic 1-Step 100K
- **Market / Size / Fee:** Crypto | $100,000 | Fee: 800 USD (one-off)
- **Evaluation:** P1 target $10,000; Daily loss: $3,000 (day_start); Max loss: $6,000 (static); Min days: 0; Horizon: 60 trading days
- **Funded:** $6,000 max loss (static). The funded account keeps the 3% daily loss limit and the fixed 6% maximum loss. Payouts can be requested on demand without a waiting period. The minimum payout is $20. Each payout withdraws all profit above the starting balance, and the trader receives 80%.
- **Sources:** https://www.propr.xyz/rules
