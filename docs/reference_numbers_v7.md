# QuantAudit Reference Numbers — v7 (Batch 2: 8 Prop Firms)

Date: 2027-01-02. Engine settings: `n_paths=10000`, `seed=42`, `starting_cash=100000.0`, `include_payout=True`.
All 8 presets are loaded from `quantaudit/data/prop_presets.json` and simulated on demand via `prop_presets=[...]` (default `run_full_audit` continues to simulate the 8 original presets for speed).

## Pass and First-Payout Odds

| Preset key | Momentum Pass % | Momentum 1st Payout % | Scalper Pass % | Scalper 1st Payout % | Replay Pass % | Replay 1st Payout % |
|---|---:|---:|---:|---:|---:|---:|
| `fxify_2phase_standard_100k` | 66.72% | 66.72% | 1.13% | 1.12% | 100.00% | 100.00% |
| `tradeday_quick_pay_intraday_50k` | 95.37% | 95.35% | 33.55% | 32.89% | 100.00% | 100.00% |
| `fintokei_protrader_100k` | 82.30% | 82.28% | 3.98% | 3.89% | 100.00% | 100.00% |
| `top_one_futures_elite_daily_50k` | 95.35% | 90.75% | 33.55% | 11.40% | 100.00% | 100.00% |
| `hola_prime_2step_prime_100k` | 84.30% | 84.28% | 5.86% | 5.19% | 100.00% | 100.00% |
| `lark_funding_1step_100k` | 68.24% | 68.23% | 2.82% | 2.78% | 100.00% | 100.00% |
| `thinkcapital_dual_step_intraday_100k` | 76.48% | 76.46% | 2.98% | 2.62% | 100.00% | 100.00% |
| `blusky_launch_50k` | 91.05% | 91.04% | 11.10% | 10.81% | 100.00% | 100.00% |

City Traders Imperium and Traders Launch were held and are not in the shared preset file.

## New Generalized Mechanics (v7)

1. **Sequential buffer stage** (`additional_phases`): BluSky Launch has an Evaluation, a Buffer Zone, and a Sim Funded stage. The Buffer Zone is modelled as a second phase with a $3,000 target, the same $2,000 end-of-day trailing drawdown, and a 34% best-day consistency cap. Sim Funded is then simulated from a $3,000 starting balance with a static $2,900 loss allowance (minimum balance $100) and a $250 minimum payout.
2. **Funded payout aliases**: funded minimums stored as `min_winning_days`, `winning_day_min`, and `min_calendar_days`, and withdrawal fields `min_amount`, `keep_buffer`, and `max_share_of_profit`, are read by the payout simulation. Stored presets use the engine names `min_profitable_days`, `profitable_day_min`, `min_calendar_days_after_first_trade`, `minimum`, `retain`, and `max_amount`.

## Preset Rules and Verified Sources (checked 2027-01-02)

### `fxify_2phase_standard_100k` — FXIFY Two Phase Standard 100K (Phases 1 and 2)
- **Market / Size / Fee:** CFD | $100,000 | Fee: 549 USD (one-off)
- **Evaluation:** P1 target $10,000, P2 target $5,000; Daily loss: $4,000 (day_start); Max loss: $10,000 (trailing, eod); Min days: 5; Horizon: 60 trading days per phase
- **Funded:** First withdrawal on demand once the first live trade closes in profit; later every 30 days (14 with the bi-weekly add-on). Minimum $50. No consistency rule. A payout locks the trailing drawdown at the initial balance.
- **Sources:** https://fxify.com/programs/two-phase/, https://fxify.com/faqs/all-faqs/what-are-the-rules-for-the-assessment-account/, https://intercom.help/fxify/en/articles/12130186-2-phase-account-types, https://fxify.com/faqs/all-faqs/how-do-you-calculate-the-max-trailing-drawdown-1-2-standard-phase-and-pass-now-pay-later/, https://fxify.com/faqs/all-faqs/how-do-withdrawals-affect-drawdown-on-1-2-phase-standard-and-pass-now-pay-later-plans/, https://fxify.com/faqs/all-faqs/how-do-i-withdraw-my-profits/, https://fxify.com/

### `tradeday_quick_pay_intraday_50k` — TradeDay Quick Pay Intraday 50K
- **Market / Size / Fee:** FUTURES | $50,000 | Fee: 124 USD (one-off)
- **Evaluation:** P1 target $3,000; Daily loss: None; Max loss: $2,000 (trailing, intraday); Min days: 5; Horizon: 60 trading days per phase
- **Funded:** Funded Sim Quick Pay: intraday trailing drawdown, no consistency rule, no payout buffer, first payout after 1 trading day, minimum payout $250.
- **Sources:** https://www.tradeday.com/, https://tradeday.freshdesk.com/support/solutions/articles/103000008847-what-are-the-objectives-and-rules-of-the-quick-pay-and-fast-pass-evaluation-, https://tradeday.freshdesk.com/support/solutions/articles/103000008855-what-is-the-maximum-drawdown-rule-, https://tradeday.freshdesk.com/support/solutions/articles/103000405228-what-is-quick-pay-, https://tradeday.freshdesk.com/support/solutions/articles/103000008850-what-is-the-trade-for-a-minimum-number-of-days-objective-, https://tradeday.freshdesk.com/support/solutions/articles/103000335937-quick-pay-funded-sim-payout-policy, https://tradeday.freshdesk.com/support/solutions/articles/103000008889-what-are-the-rules-for-funded-funded-sim-and-funded-live-traders-, https://tradeday.freshdesk.com/support/solutions/articles/103000008813-which-trading-platforms-does-tradeday-use-

### `fintokei_protrader_100k` — Fintokei ProTrader 100K (Phases 1 and 2)
- **Market / Size / Fee:** CFD | $100,000 | Fee: 549 USD (one-off)
- **Evaluation:** P1 target $8,000, P2 target $6,000; Daily loss: $5,000 (day_start); Max loss: $10,000 (static, eod); Min days: 3; Horizon: 60 trading days per phase
- **Funded:** Funded daily loss 5% from midnight UTC EOD equity, max loss 10% of starting balance. Withdrawal after at least 14 days from the first trade and at least 3 trading days. Minimum 100 USD.
- **Sources:** https://support.fintokei.com/en/articles/6538822-how-does-the-protrader-challenge-work-what-are-the-rules, https://www.fintokei.com/programs/, https://support.fintokei.com/en/articles/6538826-how-are-the-daily-loss-limit-and-maximum-loss-limit-calculated, https://support.fintokei.com/en/articles/6538878-what-rules-do-i-have-to-follow-to-keep-my-protrader-account, https://support.fintokei.com/en/articles/8428030-what-does-the-rule-minimum-trading-days-mean-3-or-5-days, https://support.fintokei.com/en/articles/6538884-how-and-how-often-can-i-withdraw-my-performance-rewards-and-what-is-the-minimum-amount

### `top_one_futures_elite_daily_50k` — Top One Futures Elite Daily 50K
- **Market / Size / Fee:** FUTURES | $50,000 | Fee: 218 USD (one-off)
- **Evaluation:** P1 target $3,000; Daily loss: $1,000 (day_start); Max loss: $2,000 (trailing, eod_realtime); Min days: 0; Horizon: 60 trading days per phase
- **Funded:** Funded: daily payouts, no consistency rule, $500 minimum, $1,000 maximum per request, $2,500 buffer must remain. First payout needs the buffer plus the minimum withdrawal.
- **Sources:** https://www.toponefutures.com/, https://help.toponefutures.com/en/articles/15056075-elite-daily-v2-overview, https://help.toponefutures.com/en/articles/13904722-elite-daily-v2-max-loss-limit-mll, https://help.toponefutures.com/en/articles/15056388-elite-daily-v2-daily-loss-limit-dll-evaluation-phase, https://help.toponefutures.com/en/articles/13904706-elite-daily-v2-daily-loss-limit-dll-funded-phase, https://help.toponefutures.com/en/articles/13904734-elite-daily-v2-profit-target-evaluation, https://help.toponefutures.com/en/articles/15056475-elite-daily-v2-40-consistency-target-evaluation-only, https://help.toponefutures.com/en/articles/15056446-elite-daily-v2-daily-payout-rules, https://help.toponefutures.com/en/collections/16638747-tradovate-ninjatrader

### `hola_prime_2step_prime_100k` — Hola Prime 2-Step Prime 100K (Phases 1 and 2)
- **Market / Size / Fee:** CFD | $100,000 | Fee: 519 USD (one-off)
- **Evaluation:** P1 target $8,000, P2 target $5,000; Daily loss: $5,000 (day_start); Max loss: $10,000 (static, eod); Min days: 3; Horizon: 60 trading days per phase
- **Funded:** Bi-weekly cycle: request anytime from the 14th day after the first funded trade, once 3 qualifying days (each at least 0.5% of initial balance) are reached. Minimum payout $50 by bank or crypto.
- **Sources:** https://holaprime.com/forex/2-step-prime-challenge/, https://holaprime.com/forex/faq/hola-prime-challenges/hola-prime-2-step-prime/, https://holaprime.com/forex/compare-all-plans/, https://holaprime.com/forex/trading-platforms/

### `lark_funding_1step_100k` — Lark Funding 1-Step 100K
- **Market / Size / Fee:** CFD | $100,000 | Fee: 800 USD (one-off)
- **Evaluation:** P1 target $10,000; Daily loss: $5,000 (day_start); Max loss: $7,000 (static, eod); Min days: 0; Horizon: 60 trading days per phase
- **Funded:** First payout after 14 days, then every 14 days. Minimum withdrawal $100. Funded rules match the evaluation, without a target.
- **Sources:** https://larkfunding.com/, https://larkfunding.com/how-it-works, https://helpdesk.larkfunding.com/en/articles/12853883-1-step-career-evaluation-details, https://helpdesk.larkfunding.com/en/articles/7173889-how-do-you-calculate-the-7-max-drawdown, https://helpdesk.larkfunding.com/en/articles/8117403-how-do-payouts-work, https://helpdesk.larkfunding.com/en/articles/8377870-what-are-the-rules-for-the-simulated-funded-account, https://helpdesk.larkfunding.com/en/articles/11738989-what-trading-platform-does-lark-funding-offer, https://larkfunding.com/assets/evaluationPlans-BmSraEnb.js

### `thinkcapital_dual_step_intraday_100k` — ThinkCapital Dual Step Intraday 100K (Phases 1 and 2)
- **Market / Size / Fee:** CFD | $100,000 | Fee: 499 USD (one-off)
- **Evaluation:** P1 target $9,000, P2 target $5,000; Daily loss: $4,000 (day_start); Max loss: $7,000 (static, eod); Min days: 3; Horizon: 60 trading days per phase
- **Funded:** Funded max loss is 8% static. First payout 14 days after the first funded trade, with at least 3 qualifying days of 0.5% and a payout of at least $100.
- **Sources:** https://www.thinkcapital.com/dual-step/, https://www.thinkcapital.com/tc-faqs/dual-step-program/how-is-the-daily-simulated-drawdown-calculated-in-the-dual-step-intraday-challenge-funded/, https://www.thinkcapital.com/tc-faqs/dual-step-program/how-is-the-maximum-simulated-drawdown-calculated-in-the-dual-step-intraday-challenge-funded/, https://www.thinkcapital.com/tc-faqs/introduction-to-thinkcapital-programs/dual-step-challenge/, https://www.thinkcapital.com/tc-faqs/funded-accounts/when-can-i-request-my-first-payout/, https://www.thinkcapital.com/tc-faqs/funded-accounts/what-is-the-minimum-payout-at-thinkcapital/, https://www.thinkcapital.com/tc-faqs/general-faqs/how-does-the-minimum-profitable-trading-days-rule-work/, https://www.thinkcapital.com/tc-faqs/general-faqs/what-trading-platforms-does-thinkcapital-offer-and-what-instruments-can-i-trade-there/

### `blusky_launch_50k` — BluSky Launch 50K (Evaluation and Buffer Zone)
- **Market / Size / Fee:** FUTURES | $50,000 | Fee: 59 USD (monthly)
- **Evaluation:** P1 target $3,000, P2 target $3,000; Daily loss: None; Max loss: $2,000 (trailing, eod_realtime); Min days: 0; Horizon: 60 trading days per phase
- **Funded:** Sim Funded starting balance $3,000 and minimum balance $100, so the static loss allowance is modelled as $2,900. Payouts are available on any balance above the $3,000 starting balance, minimum $250.
- **Sources:** https://blusky.pro/, https://help.blusky.pro/en/articles/16300846-launch-plans-phases-rules-and-costs, https://help.blusky.pro/en/articles/12434059-evaluation-rules, https://help.blusky.pro/en/articles/17297032-sim-funded-accounts-rules, https://help.blusky.pro/en/articles/12434458-buffer-stage, https://help.blusky.pro/en/articles/16300862-propel-plans-phases-rules-and-costs, https://blusky.pro/find-your-plan/, https://blusky.pro/faq/
