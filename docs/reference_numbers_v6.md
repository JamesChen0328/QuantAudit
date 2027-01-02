# QuantAudit Reference Numbers — v6 (Batch 1: 12 Directory Prop Firms)

Date: 2027-01-02. Engine settings: `n_paths=10000`, `seed=42`, `starting_cash=100000.0`, `include_payout=True`.
All 12 presets are loaded from `quantaudit/data/prop_presets.json` and simulated on demand via `prop_presets=[...]` (default `run_full_audit` continues to simulate the 8 original presets for speed).

## Pass and First-Payout Odds

| Preset key | Momentum Pass % | Momentum 1st Payout % | Scalper Pass % | Scalper 1st Payout % | Replay Pass % | Replay 1st Payout % |
|---|---:|---:|---:|---:|---:|---:|
| `earn2trade_tcp_25k` | 66.71% | 66.71% | 5.82% | 5.81% | 100.00% | 100.00% |
| `bulenox_qual_50k` | 18.34% | n/a | 0.37% | n/a | 100.00% | n/a |
| `fundingpips_2step_standard_100k` | 84.30% | 84.30% | 5.86% | 5.84% | 100.00% | 100.00% |
| `the5ers_high_stakes_100k` | 84.30% | 84.30% | 5.75% | 5.75% | 100.00% | 100.00% |
| `alpha_capital_pro8_100k` | 84.30% | 84.30% | 5.86% | 5.86% | 100.00% | 100.00% |
| `e8_markets_one_100k` | 95.37% | 95.29% | 33.55% | 32.40% | 100.00% | 100.00% |
| `blue_guardian_2step_100k` | 85.30% | 85.30% | 7.50% | 7.46% | 100.00% | 100.00% |
| `funderpro_classic_2step_100k` | 66.72% | 66.72% | 1.13% | 1.13% | 100.00% | 100.00% |
| `funded_trading_plus_2step_classic_100k` | 84.07% | 84.06% | 4.54% | 4.50% | 100.00% | 100.00% |
| `maven_standard_2step_100k` | 84.30% | 84.30% | 5.75% | 5.74% | 100.00% | 100.00% |
| `goat_funded_2step_100k` | 82.30% | 82.30% | 3.94% | 3.92% | 100.00% | 100.00% |
| `instant_funding_1phase_pro_100k` | 68.24% | 68.23% | 2.82% | 2.69% | 100.00% | 100.00% |

Funded payout minimums and waiting periods are applied. Some first-payout odds still match pass odds when nearly every simulated path that passes the evaluation also meets the funded minimum and wait. For example, FundingPips requires $1,000 of funded profit and a 14-calendar-day wait; on the momentum log those conditions do not remove surviving funded paths, while on the scalper log first-payout odds are 5.84% against a 5.86% pass rate.

Note: `bulenox_qual_50k` has `payout_available: false` (`first_payout_prob_pct: null`) because Bulenox Master account withdrawal thresholds, minimum trading days, and consistency rules could not be confirmed on readable official pages.

## New Generalized Mechanics (v6)

1. **`daily_loss_basis`** (`initial` default, or `day_start`): scales the daily loss limit by each simulated day's starting balance in both evaluation and funded phases. Used by FundingPips, The5ers, Alpha Capital Group, FunderPro, Funded Trading Plus, Maven Trading, Goat Funded Trader, and Instant Funding.
2. **Evaluation qualifying days** (`min_profitable_days` and `profitable_day_min`): requires at least `min_profitable_days` simulated days closing at or above `profitable_day_min` (and positive) before an evaluation phase can pass. Used by The5ers, Blue Guardian, Maven Trading, and Goat Funded Trader.

## Preset Rules and Verified Sources (checked 2027-01-02)

### `earn2trade_tcp_25k` — Earn2Trade Trader Career Path 25K
- **Market / Size / Fee:** FUTURES | $25,000 | Fee: 150 USD (one-off)
- **Evaluation:** P1 target $1,750; Daily loss: $550 (initial); Max loss: $1,500 (trailing, eod); Min days: 0; Horizon: 42 trading days per phase
- **Funded:** LiveSim 25K: $1,500 end-of-day trailing drawdown locking at $25,000, $550 daily loss limit, 5 qualifying positive days of at least $100 each before withdrawal (for purchases from 2026-11-02), $100 minimum withdrawal, weekly requests.
- **Sources:** https://www.earn2trade.com/trader-career-path, https://www.earn2trade.com/help-center/how-do-withdrawals-work

### `bulenox_qual_50k` — Bulenox Qualification 50K (Option 1)
- **Market / Size / Fee:** FUTURES | $50,000 | Fee: 175 USD (one-off)
- **Evaluation:** P1 target $3,000; Daily loss: None; Max loss: $2,500 (trailing, intraday); Min days: 0; Horizon: 21 trading days per phase
- **Funded:** Not simulated (`payout_available: false`: Bulenox Master account withdrawal thresholds, minimum trading days, and consistency percentage could not be confirmed on Bulenox's readable public help pages.)
- **Sources:** https://bulenox.com/accounts-pricing, https://bulenox.com/faq, https://bulenox.com/help-center/master

### `fundingpips_2step_standard_100k` — FundingPips 2-Step Standard 100K (Phases 1 and 2)
- **Market / Size / Fee:** CFD | $100,000 | Fee: null (unconfirmed)
- **Evaluation:** P1 target $8,000, P2 target $5,000; Daily loss: $5,000 (day_start); Max loss: $10,000 (static, eod); Min days: 3; Horizon: 60 trading days per phase
- **Funded:** Master 100K Bi-Weekly default: 10% static max loss, 5% daily loss from day-start balance, 14-day cycle, 1% ($1,000) minimum reward. Weekly (60%), On-Demand (90% with 35% consistency), and Monthly (100%) schedules are also offered.
- **Sources:** https://help.fundingpips.com/hc/en-us/articles/34501809112081-2-Step-Standard

### `the5ers_high_stakes_100k` — The5ers High Stakes 100K (Steps 1 and 2)
- **Market / Size / Fee:** CFD | $100,000 | Fee: 495 USD (one-off)
- **Evaluation:** P1 target $8,000, P2 target $5,000; Daily loss: $4,000 (day_start); Max loss: $8,000 (static, eod); Min days: 3; Horizon: 60 trading days per phase
- **Funded:** High Stakes Pro 100K: 8% static max loss, 4% daily loss from day-start balance, first payout after 14 calendar days, $500 minimum P&L and $4,000 payout cap.
- **Sources:** https://the5ers.com/high-stakes/, https://www.the5ers.com/faqs/what-is-the-maximum-loss-and-the-maximum-daily-loss-in-the-high-stakes-program/, https://www.the5ers.com/faqs/payout-policy-and-hub-credit-in-the-high-stakes-program/

### `alpha_capital_pro8_100k` — Alpha Capital Alpha Pro 8% 100K (Phases 1 and 2)
- **Market / Size / Fee:** CFD | $100,000 | Fee: 577 USD (one-off)
- **Evaluation:** P1 target $8,000, P2 target $5,000; Daily loss: $4,000 (day_start); Max loss: $8,000 (static, eod); Min days: 3; Horizon: 60 trading days per phase
- **Funded:** Qualified Analyst 100K Bi-Weekly: 8% static max loss, 4% daily loss from day-start balance, 14 calendar days, minimum 5 trading days on first request, $100 minimum gross profit.
- **Sources:** https://help.alphacapitalgroup.uk/en/articles/8420429-alpha-pro-8-10, https://help.alphacapitalgroup.uk/en/articles/10570531-bi-weekly-performance-fee

### `e8_markets_one_100k` — E8 Markets E8 One 100K
- **Market / Size / Fee:** CFD | $100,000 | Fee: null (unconfirmed)
- **Evaluation:** P1 target $6,000; Daily loss: $3,000 (initial); Max loss: $4,000 (trailing, intraday); Min days: 1; Horizon: 60 trading days per phase
- **Funded:** E8 One Performance 100K: 4% dynamic trailing drawdown locking at $100,000, 3% daily loss, 40% best-day rule, payout request requires profit strictly above 50% of daily drawdown ($1,500) and at least 3 days.
- **Sources:** https://help.e8markets.com/en/articles/11775980-e8-one, https://help.e8markets.com/en/articles/11782996-dynamic-drawdown, https://help.e8markets.com/en/articles/11769446-daily-drawdown

### `blue_guardian_2step_100k` — Blue Guardian 2-Step Standard 100K (Phases 1 and 2)
- **Market / Size / Fee:** CFD | $100,000 | Fee: 540.17 USD (one-off)
- **Evaluation:** P1 target $8,000, P2 target $4,000; Daily loss: $4,000 (initial); Max loss: $8,000 (static, eod); Min days: 3; Horizon: 60 trading days per phase
- **Funded:** Funded 100K Bi-Weekly: 8% static max loss, 4% daily loss, 14 calendar days, 3 qualifying positive days of at least $500 (0.5%), $100 minimum crypto withdrawal ($500 Rise).
- **Sources:** https://www.blueguardian.com/faq/articles/18426783-2-step-standard-rules

### `funderpro_classic_2step_100k` — FunderPro Classic 2-Phase 100K (Phases 1 and 2)
- **Market / Size / Fee:** CFD | $100,000 | Fee: 539 USD (one-off)
- **Evaluation:** P1 target $10,000, P2 target $5,000; Daily loss: $5,000 (day_start); Max loss: $10,000 (static, eod); Min days: 4; Horizon: 60 trading days per phase
- **Funded:** Classic Funded 100K: 10% static max loss, 5% daily loss from day-start balance, 14-day bi-weekly payout cycle, $100 minimum payout.
- **Sources:** https://funderpro.com/, https://support.funderpro.com/en/articles/377860-what-are-the-rules-and-targets-of-the-challenges, https://support.funderpro.com/en/articles/419844-what-is-the-daily-drawdown-limit-and-how-is-it-calculated

### `funded_trading_plus_2step_classic_100k` — Funded Trading Plus 2-Step Classic 100K (Phases 1 and 2)
- **Market / Size / Fee:** CFD | $100,000 | Fee: 649 USD (one-off)
- **Evaluation:** P1 target $7,000, P2 target $7,000; Daily loss: $4,000 (day_start); Max loss: $8,000 (static, eod); Min days: 0; Horizon: 60 trading days per phase
- **Funded:** FT+ 2-Step Classic Funded 100K: 8% static max loss, 4% daily loss from prior day's closed balance, 10-day payout cycle, 50% consistency cap, 1% ($1,000) minimum profit.
- **Sources:** https://help.fundedtradingplus.com/2-step-classic-program-information/

### `maven_standard_2step_100k` — Maven Trading Standard 2-Step 100K (Steps 1 and 2)
- **Market / Size / Fee:** CFD | $100,000 | Fee: 440 USD (one-off)
- **Evaluation:** P1 target $8,000, P2 target $5,000; Daily loss: $4,000 (day_start); Max loss: $8,000 (static, eod); Min days: 3; Horizon: 60 trading days per phase
- **Funded:** Funded 100K: 8% static max loss, 4% daily loss from day-start balance, every 10 business days, 3 qualifying positive days of at least $500 (0.5%), $20 minimum payout.
- **Sources:** https://maventrading.crisp.help/en/article/maven-account-types-overview-of-rules-drawdown-limits-and-payout-conditions-nhgm06/, https://maventrading.crisp.help/en/article/payout-requirements-minimum-withdrawal-amounts-1puncxk/

### `goat_funded_2step_100k` — Goat Funded Trader 2-Step GOAT 100K (Steps 1 and 2)
- **Market / Size / Fee:** CFD | $100,000 | Fee: 521 USD (one-off)
- **Evaluation:** P1 target $8,000, P2 target $6,000; Daily loss: $4,000 (day_start); Max loss: $10,000 (static, eod); Min days: 3; Horizon: 60 trading days per phase
- **Funded:** 2-Step GOAT Funded 100K: 10% static max loss, 4% daily loss from day-start balance, 14-day bi-weekly cycle, 4 qualifying positive days of at least $500 (0.5%) for accounts purchased on or after 2026-07-25.
- **Sources:** https://help.goatfundedtrader.com/en/articles/13575348-2-step-goat-model

### `instant_funding_1phase_pro_100k` — Instant Funding One-Phase Pro 100K
- **Market / Size / Fee:** CFD | $100,000 | Fee: null (unconfirmed)
- **Evaluation:** P1 target $10,000; Daily loss: $3,000 (day_start); Max loss: $8,000 (static, eod); Min days: 3; Horizon: 60 trading days per phase
- **Funded:** One-Phase Pro Funded 100K: 8% static max loss, 3% daily loss from day-start balance, on-demand first payout once 1.5% ($1,500) profit is reached with a 40% best-day consistency cap.
- **Sources:** https://instantfunding.com/help/one-phase/
