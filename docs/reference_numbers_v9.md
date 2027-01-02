# QuantAudit Reference Numbers — v9 (8 Additional Prop Firms, RZR Update and Orion Review)

Date: 2027-01-02. Engine settings: `n_paths=10000`, `seed=42`, `starting_cash=100000.0`, `include_payout=True`.
All 10 presets are loaded from `quantaudit/data/prop_presets.json` and simulated on demand via `prop_presets=[...]` (default `run_full_audit` continues to simulate the 8 original presets for speed).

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

## Payout Changes

- **Orion Funded:** Payout simulation remains unavailable because the payout addendum provides no new evidence. Orion Funded doesn't publish a minimum payout. Payout odds are therefore not simulated.
- **RZR Funded:** Payout simulation is restored using the official help centre: a $20 minimum request and three funded days with 0.5% profit each.
- **Audacity Capital:** Official terms confirm a 5% daily loss limit on the funded Ability Challenge account, so the funded daily loss is $5,000 and payout simulation is enabled. Source: https://audacity.capital/terms-and-conditions/
- **Funded Family One:** No separate minimum withdrawal is stated. The simulation requires the published $6,000 of realized profit before a payout.
- RZR was previously unavailable because payout information was missing. The firm did not change its rules, so no historical rule period was added. The change is recorded in the preset change log.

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
