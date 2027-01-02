# QuantAudit Reference Numbers — v8 (9 Additional Prop Firms)

Date: 2027-01-02. Engine settings: `n_paths=10000`, `seed=42`, `starting_cash=100000.0`, `include_payout=True`.
All 9 presets are loaded from `quantaudit/data/prop_presets.json` and simulated on demand via `prop_presets=[...]` (default `run_full_audit` continues to simulate the 8 original presets for speed).

## Pass and First-Payout Odds

| Preset key | Momentum Pass % | Momentum 1st Payout % | Scalper Pass % | Scalper 1st Payout % | Replay Pass % | Replay 1st Payout % |
|---|---:|---:|---:|---:|---:|---:|
| `blueberry_funded_prime_100k` | 82.30% | 82.28% | 3.94% | 3.49% | 100.00% | 100.00% |
| `fundedelite_2step_free_retry_100k` | 84.30% | 84.28% | 5.75% | 5.11% | 100.00% | 100.00% |
| `orion_funded_standard_100k` | 91.17% | n/a | 11.10% | n/a | 100.00% | n/a |
| `moneta_funded_2step_100k` | 68.15% | 68.13% | 1.45% | 1.30% | 100.00% | 100.00% |
| `rzr_funded_enhanced_2step_100k` | 66.72% | n/a | 1.13% | n/a | 100.00% | n/a |
| `bem_funding_one_100k` | 78.18% | n/a | 6.54% | n/a | 100.00% | n/a |
| `iq_capital_core_cfd_50k` | 86.17% | 85.48% | 12.50% | 9.82% | 100.00% | 100.00% |
| `city_traders_imperium_2step_100k` | 66.72% | 66.41% | 1.13% | 0.24% | 100.00% | 100.00% |
| `traders_launch_premium_100k` | 70.93% | n/a | 39.34% | n/a | 100.00% | n/a |

Note: `orion_funded_standard_100k` has `payout_available: false`. Orion Standard payout timing (every 14 days), no payout buffer and no consistency rule are published, but no minimum payout amount is stated on the official payout pages, so the funded payout rules are not modelled.

Note: `rzr_funded_enhanced_2step_100k` has `payout_available: false`. The Enhanced card lists a 14-day reward frequency (7 with add-on) and first payout on demand only with an add-on, but no minimum payout amount or funded qualifying-day rule is stated on the official pages, so the funded payout rules are not modelled.

Note: `bem_funding_one_100k` has `payout_available: false`. Reward on Demand requires leaving a buffer above the trailing drawdown level after the reward is processed, but the buffer amount is not stated, so the funded payout rules are not modelled.

Note: `traders_launch_premium_100k` has `payout_available: false`. Traders Launch does not state whether the SimFunded drawdown locks at the starting balance, so only pass odds are simulated.

## Mechanics and Validation (v8)

1. **Traders Launch buffer stage** (`additional_phases`): after the evaluation, a buffer account must reach $1,000 profit under the same $1,000 trailing drawdown. Its pass odds include both stages.
2. **Strict funded and payout fields**: `python3 -m quantaudit.import_presets --validate` rejects unknown fields in `funded`, `funded.withdrawal` and `funded.consistency`, payout fields placed outside `funded`, and unknown payout fields in archived history.

## Preset Rules and Verified Sources (checked 2027-01-02)

### `blueberry_funded_prime_100k` — Blueberry Funded Prime Evaluation 100K (Phases 1 and 2)
- **Market / Size / Fee:** CFD | $100,000 | Fee: null (unconfirmed)
- **Evaluation:** P1 target $8,000, P2 target $6,000; Daily loss: $4,000 (initial); Max loss: $10,000 (static, eod); Min days: 0; 3 qualifying days of at least $500 per phase; Horizon: 60 trading days per phase
- **Funded:** $10,000 max loss (static). Payout request button appears 14 days after activation, or 7 days with the add-on. Each reward cycle needs 3 active trading days, each with at least 0.5% closed profit, for Prime accounts purchased from 17 August 2026. Minimum payout $100 on non-synthetic, non-Flex accounts. Profit split 80%.
- **Sources:** https://help.blueberryfunded.com/en/articles/12136509-what-is-the-prime-challenge, https://help.blueberryfunded.com/en/articles/12136586-what-are-the-drawdown-limits-on-a-prime-account, https://help.blueberryfunded.com/en/articles/9550580-do-you-have-minimum-trading-days, https://help.blueberryfunded.com/en/articles/10622848-how-to-request-a-payout-from-your-earnings-account, https://blueberryfunded.com/wp-content/uploads/2026/10/bbf-outline-and-fees.pdf

### `fundedelite_2step_free_retry_100k` — FundedElite 2-Step + Free Retry 100K (Phases 1 and 2)
- **Market / Size / Fee:** CFD | $100,000 | Fee: null (unconfirmed)
- **Evaluation:** P1 target $8,000, P2 target $5,000; Daily loss: $5,000 (initial); Max loss: $8,000 (static, eod); Min days: 0; 3 qualifying days of at least $500 per phase; Horizon: 60 trading days per phase
- **Funded:** $8,000 max loss (static). Default rules. First payout after 21 days, counted from funded account creation, then every 14 days. 3 qualifying days of at least 0.5% since the last payout. The payout page says there is no minimum payout amount. Default reward share 80%.
- **Sources:** https://fundedelite.com/faq/our-programs, https://fundedelite.com/faq/trading-objectives-and-limits, https://fundedelite.com/faq/funded-stage-rewards-and-payouts

### `orion_funded_standard_100k` — Orion Funded Orion Standard 100K (Phases 1 and 2)
- **Market / Size / Fee:** CFD | $100,000 | Fee: 629 USD (one-off)
- **Evaluation:** P1 target $6,000, P2 target $6,000; Daily loss: $3,000 (day_start); Max loss: $6,000 (static, eod); Min days: 4; Horizon: 60 trading days per phase
- **Funded:** Not simulated (`payout_available: false`: Orion Standard payout timing (every 14 days), no payout buffer and no consistency rule are published, but no minimum payout amount is stated on the official payout pages, so the funded payout rules are not modelled.)
- **Sources:** https://www.orionfunded.com/2-step-orion-challenge, https://www.orionfunded.com/faq/programs/daily-loss, https://www.orionfunded.com/faq/programs/max-drawdown, https://www.orionfunded.com/faq/programs/challenge-phases, https://www.orionfunded.com/faq/payouts/payout-request

### `moneta_funded_2step_100k` — Moneta Funded 2-Step Challenge 100K, Standard (Phases 1 and 2)
- **Market / Size / Fee:** CFD | $100,000 | Fee: null (unconfirmed)
- **Evaluation:** P1 target $5,000, P2 target $10,000; Daily loss: $5,000 (initial); Max loss: $10,000 (static, eod); Min days: 0; 3 qualifying days of at least $500 per phase; Horizon: 60 trading days per phase
- **Funded:** $10,000 max loss (static). Standard configuration: 5% daily loss, 10% static max loss. Payouts of $100 or more every 14 days; at least 14 calendar days must pass since the first trade. Rise minimum is $500. 3 minimum qualifying days of at least 0.5%. Profit split 88%.
- **Sources:** https://help.monetafunded.com/en/articles/13904608-2-step-challenge, https://help.monetafunded.com/en/articles/12178562-how-does-my-daily-permitted-loss-work, https://help.monetafunded.com/en/articles/13803356-payout-methods-and-how-to-request-payouts-at-moneta-funded, https://help.monetafunded.com/en/articles/13345418-how-a-profitable-day-is-calculated, https://monetafunded.com/

### `rzr_funded_enhanced_2step_100k` — RZR Funded 2 Step Enhanced 100K (Steps 1 and 2)
- **Market / Size / Fee:** CFD | $100,000 | Fee: 599 USD (one-off)
- **Evaluation:** P1 target $10,000, P2 target $5,000; Daily loss: $5,000 (day_start); Max loss: $10,000 (static, eod); Min days: 0; 3 qualifying days of at least $500 per phase; Horizon: 60 trading days per phase
- **Funded:** Not simulated (`payout_available: false`: The Enhanced card lists a 14-day reward frequency (7 with add-on) and first payout on demand only with an add-on, but no minimum payout amount or funded qualifying-day rule is stated on the official pages, so the funded payout rules are not modelled.)
- **Sources:** https://rzrfunded.com/, https://rzrfunded.com/platforms/

### `bem_funding_one_100k` — BEM Funding BEM One 100K
- **Market / Size / Fee:** CFD | $100,000 | Fee: 520 USD (one-off)
- **Evaluation:** P1 target $9,000; Daily loss: $3,000 (initial); Max loss: $6,000 (trailing, eod); Min days: 0; Horizon: 60 trading days per phase
- **Funded:** Not simulated (`payout_available: false`: Reward on Demand requires leaving a buffer above the trailing drawdown level after the reward is processed, but the buffer amount is not stated, so the funded payout rules are not modelled.)
- **Sources:** https://bemfunding.com/faq/bem-one/what-are-the-rules-for-the-bem-one, https://bemfunding.com/faq/bem-one/what-is-the-maximum-daily-drawdown, https://bemfunding.com/faq/bem-one/what-is-the-maximum-drawdown, https://bemfunding.com/faq/bem-one/what-is-reward-on-demand, https://bemfunding.com/challenges

### `iq_capital_core_cfd_50k` — IQ Capital Core CFD + Crypto 50K
- **Market / Size / Fee:** CFD | $50,000 | Fee: 195 USD (one-off)
- **Evaluation:** P1 target $4,000; Daily loss: None; Max loss: $3,000 (trailing, eod); Min days: 0; Horizon: 60 trading days per phase
- **Funded:** $3,000 max loss (trailing). Funded Core: payout every 10 days, 30% consistency rule, EOD trailing drawdown that locks at the starting balance. No minimum payout requirement and no buffer requirement. Profit split up to 90%. Activation fee $129 after passing is separate.
- **Sources:** https://www.iqcapital.io/cfd, https://www.iqcapital.io/general-rules, https://www.iqcapital.io/payout

### `city_traders_imperium_2step_100k` — City Traders Imperium 2-Step Challenge 100K (Phases 1 and 2)
- **Market / Size / Fee:** CFD | $100,000 | Fee: 549 USD (one-off)
- **Evaluation:** P1 target $10,000, P2 target $5,000; Daily loss: $5,000 (initial); Max loss: $10,000 (static, eod); Min days: 0; 3 qualifying days of at least $500 per phase; Horizon: 60 trading days per phase
- **Funded:** $10,000 max loss (static). First payout after 7 qualifying trading days (each at least 0.5% of initial balance) and at least 2% net profit or $100, whichever is higher. Wallet withdrawal minimum $100.
- **Sources:** https://citytradersimperium.com/2-step-challenge/, https://citytradersimperium.com/helpcenter/articles/12878066-2-step-challenge/, https://citytradersimperium.com/helpcenter/articles/12878029-max-daily-drawdown-mdd/, https://citytradersimperium.com/helpcenter/articles/12878081-max-absolute-drawdown-mad/, https://citytradersimperium.com/helpcenter/articles/12878030-profitable-trading-days-ptd/, https://citytradersimperium.com/helpcenter/articles/12879000-how-do-i-request-a-payout/, https://citytradersimperium.com/cti-payout-proof/

### `traders_launch_premium_100k` — Traders Launch Premium 100K
- **Market / Size / Fee:** FUTURES | $100,000 | Fee: 159 USD (one-off)
- **Evaluation:** P1 target $2,000, P2 target $1,000; Daily loss: None; Max loss: $1,000 (trailing, eod_realtime); Min days: 0; Horizon: P1 42 trading days, Buffer account 60 trading days
- **Funded:** Not simulated (`payout_available: false`: Traders Launch does not state whether the SimFunded drawdown locks at the starting balance, so only pass odds are simulated.)
- **Sources:** https://traderslaunch.com/, https://traderslaunch.com/llms.txt, https://traderslaunch.com/futures/rules, https://traderslaunch.com/payout-rules
