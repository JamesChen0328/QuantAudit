# Engine v5 reference numbers (31 Dec 2026, 174 tests pass)

Five prop-firm presets were added to PROP_FIRM_PRESETS. All official sources were checked on 2026-12-31 (UTC+8).

Settings: seed 42, 10,000 simulations, scale_to_account=True, open_trade_dip_pct=0, include_payout=True. Funded phase seed 43; FundedNext Phase 2 seed 44. Each phase has a simulation horizon of 60 trading days.

Each CSV is loaded with load_trades. Both CSVs have starting cash of $100,000. The Replay JSON sample combines the three replay files (31 trades, $100,000 starting cash) with the Replay JSON loader (load_replay_json in the public package).

P(first payout) is the share of all simulations. FundedNext passes only when both Phase 1 and Phase 2 pass. FundedNext median days to pass includes both phases. These are statistical simulations of past trades.

| Preset | Log | P(pass) | P(first payout) | Pass 95% CI | Payout 95% CI | Unresolved evaluation | Median days to pass |
|---|---|---:|---:|---|---|---:|---:|
| tradeify_select_50k | robust_momentum_180 | 95.34% | 95.25% | 94.91–95.74 | 94.82–95.65 | 4.48% | 30 |
| tradeify_select_50k | overfit_scalper_120 | 33.55% | 31.66% | 32.63–34.48 | 30.76–32.58 | 63.28% | 46 |
| tradeify_select_50k | Replay JSON sample | 100.00% | 100.00% | 99.96–100.00 | 99.96–100.00 | 0.00% | 11 |
| fundednext_stellar_2step_100k | robust_momentum_180 | 84.30% | 84.28% | 83.57–85.00 | 83.55–84.98 | 15.70% | 65 |
| fundednext_stellar_2step_100k | overfit_scalper_120 | 5.86% | 5.76% | 5.42–6.34 | 5.32–6.23 | 94.14% | 90 |
| fundednext_stellar_2step_100k | Replay JSON sample | 100.00% | 100.00% | 99.96–100.00 | 99.96–100.00 | 0.00% | 24 |
| myfundedfutures_rapid_50k | robust_momentum_180 | 95.35% | 92.78% | 94.92–95.75 | 92.26–93.27 | 4.48% | 30 |
| myfundedfutures_rapid_50k | overfit_scalper_120 | 33.55% | 15.22% | 32.63–34.48 | 14.53–15.94 | 63.37% | 46 |
| myfundedfutures_rapid_50k | Replay JSON sample | 100.00% | 100.00% | 99.96–100.00 | 99.96–100.00 | 0.00% | 11 |
| takeprofittrader_classic_50k | robust_momentum_180 | 95.37% | 94.51% | 94.94–95.76 | 94.05–94.94 | 4.48% | 30 |
| takeprofittrader_classic_50k | overfit_scalper_120 | 33.55% | 21.07% | 32.63–34.48 | 20.28–21.88 | 63.41% | 46 |
| takeprofittrader_classic_50k | Replay JSON sample | 100.00% | 100.00% | 99.96–100.00 | 99.96–100.00 | 0.00% | 11 |
| lucidflex_50k | robust_momentum_180 | 95.35% | 95.18% | 94.92–95.75 | 94.74–95.58 | 4.48% | 30 |
| lucidflex_50k | overfit_scalper_120 | 33.55% | 29.50% | 32.63–34.48 | 28.61–30.40 | 63.37% | 46 |
| lucidflex_50k | Replay JSON sample | 100.00% | 100.00% | 99.96–100.00 | 99.96–100.00 | 0.00% | 11 |

## FundedNext by phase

| Log | P(pass Phase 1) | P(pass both phases) | P(pass Phase 2 given Phase 1) |
|---|---:|---:|---:|
| robust_momentum_180 | 86.17% | 84.30% | 97.83% |
| overfit_scalper_120 | 12.50% | 5.86% | 46.88% |
| Replay JSON sample | 100.00% | 100.00% | 100.00% |

The Replay JSON sample covers only 3 trading days, so its 100% results come from resampling a very short log.

## Choice of fifth preset

LucidFlex 50K was chosen over Bulenox 50K. Lucid publishes separate help-centre pages for evaluation, drawdown locking, consistency, checkout options and payouts. The Bulenox pricing page lists qualification parameters for two drawdown options, but the readable official pages did not give equally complete details on locking and Master-account payouts.

## Rules and sources

For every preset below, there is no firm deadline to complete the evaluation. The 60 trading days used for each evaluation and funded phase is a simulation horizon (**unverified** as a firm rule). None of the funded presets modelled here applies a consistency rule.

### Tradeify Select 50K — tradeify_select_50k

| Rule | Value |
|---|---|
| Account / profit target | $50,000 / $3,000 |
| Daily loss | None in evaluation |
| Maximum loss | $2,000, EOD trailing, enforced during the day; no lock in evaluation |
| Minimum days | 3 |
| Consistency | Best day ≤ 40% of total profit (exactly 40% allowed). Alternatives: 30%, or 50% add-on |
| Time limit | None |
| Funded / first payout | Select Flex, starts at $50,000; $2,000 EOD trailing, enforced during the day, locks at $50,100; no daily loss. 5 days of at least $150 each. Minimum payout $250, up to 50% of profit, so effective profit $500 |

Sources (checked 2026-12-31):
- https://help.tradeify.co/en/articles/12853921-select-evaluation-accounts
- https://help.tradeify.co/en/articles/10495897-rules-trailing-max-drawdowns
- https://help.tradeify.co/en/articles/12853966-select-flex-and-select-daily-payout-policies
- https://help.tradeify.co/en/articles/12268494-common-faqs

**Unverified:** The Flex payout page lists a $250 minimum payout but also says the first Flex payout can be requested after 5 winning days regardless of balance. The simulation requires $500 of profit. The earlier $2,500 evaluation target has no documented change date. Payout caps changed on 2026-09-01, which does not affect first-payout eligibility. History: empty.

### FundedNext Stellar 2-Step 100K — fundednext_stellar_2step_100k

The $100,000 account is used, without add-ons.

| Rule | Value |
|---|---|
| Account / profit target | $100,000 / Phase 1 $8,000 (8%), Phase 2 $5,000 (5%) |
| Daily loss | $5,000, fixed at 5% of initial balance, measured from the start of the day; breach fails the account |
| Maximum loss | $10,000 (10%), static; no trailing lock |
| Minimum days | 5 per phase |
| Consistency | No best-day rule. Quick Strike applies (see below) |
| Time limit | None; 60-day inactivity rule is separate |
| Funded / first payout | Starts at $100,000, same daily and maximum loss limits; standard 21-calendar-day cycle; account must be in profit |

Sources (checked 2026-12-31):
- https://help.fundednext.com/en/articles/17255124-stellar-2-step-challenge
- https://fundednext.com/general-rules/cfds/trading-objectives
- https://help.fundednext.com/en/articles/8019811-how-can-i-calculate-the-daily-loss-limit
- https://help.fundednext.com/en/articles/14702484-understanding-the-quick-strike-parameter-on-fundednext

The help centre confirms that the daily loss amount is 5% of the initial balance and that intraday gains increase the amount that can fall back; this matches measuring losses from the day's starting balance.

**Unverified / not modelled:** Quick Strike (profit from trades closed within 30 seconds must stay below 30%), the funded 3% risk rule, and news adjustments are not modelled. Official pages differ slightly on counting trading days (any trade, or a trade with non-zero P&L); every simulated day counts. FundedNext mostly describes a breach as exceeding the limits; the simulation treats touching a limit as a breach. Phase 2 is assumed to start from the original balance. No minimum payout amount was confirmed, so any positive profit qualifies. The 21 calendar days are converted to trading days using the log, and payout is checked on each later simulated day. History: empty; the 2026-01-12 change concerned reward sharing only.

### MyFundedFutures Rapid 50K — myfundedfutures_rapid_50k

| Rule | Value |
|---|---|
| Account / profit target | $50,000 / $3,000 |
| Daily loss | None by default; optional $1,000 |
| Maximum loss | $2,000, EOD trailing, enforced with open losses; locks at $50,100 |
| Minimum days | 2 |
| Consistency | Best day ≤ 50% of total profit |
| Time limit | None |
| Funded / first payout | Sim Funded, starts at $0; $2,000 intraday trailing, locks at $100; no daily loss. First payout 24 hours after first trade; $2,100 buffer and minimum withdrawal of $500 after the buffer, so effective profit $2,600 |

Sources (checked 2026-12-31):
- https://help.myfundedfutures.com/en/articles/13134709-rapid-plan-50k-a-comprehensive-look
- https://help.myfundedfutures.com/en/articles/11994562-consistency-rule-at-my-fundedfutures
- https://help.myfundedfutures.com/en/articles/8348565-end-of-day-eod-drawdown-explained
- https://help.myfundedfutures.com/en/articles/13745661-payout-policy-overview-best-and-fastest-prop-firm-payouts
- https://myfundedfutures.com/how-it-works

**Unverified / approximations:** The 24-hour wait is modelled as eligibility from the second funded trading day. Intraday trailing uses closed-trade balances, not unrealised peaks. The $2,600 requirement follows the payout overview's statement "minimum withdrawal after buffer: $500". This is the Rapid plan, not the separate Rapid EOD plan. History: empty; the 2026-12-08 change concerned contract and account limits only.

### Take Profit Trader Classic 50K — takeprofittrader_classic_50k

| Rule | Value |
|---|---|
| Account / profit target | $50,000 / $3,000 |
| Daily loss | None |
| Maximum loss | $2,000, EOD trailing, enforced during the day; locks at $50,000 |
| Minimum days | 3 |
| Consistency | Best day strictly below 50% of total net profit |
| Time limit | None |
| Funded / first payout | PRO, starts at $50,000; $2,000 intraday trailing, locks at $50,000; no daily loss. Payout from day 1 once balance reaches $52,000 ($2,000 profit) |

Sources (checked 2026-12-31):
- https://takeprofittraderhelp.zendesk.com/hc/en-us/articles/40866438124957-Classic-Plan-Overview-Specifications
- https://takeprofittraderhelp.zendesk.com/hc/en-us/articles/15170316538013-Rule-5-Be-Consistent
- https://takeprofittraderhelp.zendesk.com/hc/en-us/articles/15170265979165-Rule-3-Stay-Within-Your-Drawdown-and-Daily-Loss-Limit
- https://takeprofittraderhelp.zendesk.com/hc/en-us/articles/15172219527581-PRO-Account-Profit-Split-Withdrawal-Rules
- https://takeprofittraderhelp.zendesk.com/hc/en-us/articles/15171769361053-PRO-Account-Rules
- https://takeprofittraderhelp.zendesk.com/hc/en-us/articles/40824556669469-What-Happens-to-My-Existing-Account

**Unverified / approximations:** The withdrawal page allows withdrawals on reaching $52,000; the plan overview says profits above the buffer can be withdrawn. The simulation uses $52,000. Intraday trailing ignores unrealised peaks. The PRO daily profit limit of $10,000 is not modelled.

History: legacy 50K accounts purchased before 2026-11-23. Target $3,000, maximum loss $2,000, no daily loss, same drawdown structure as Classic. These match the current Classic 50K parameters. **Unverified:** legacy start date, and legacy minimum days and consistency, which inherit current values.

### LucidFlex 50K — lucidflex_50k

| Rule | Value |
|---|---|
| Account / profit target | $50,000 / $3,000 |
| Daily loss | Optional soft limit; off in this preset |
| Maximum loss | $2,000, EOD trailing; locks at $50,100 |
| Minimum days | 3 with standard 40% consistency (2 with the 50% add-on) |
| Consistency | Best day ≤ 40% of total profit |
| Time limit | None |
| Funded / first payout | Starts at $50,000; same drawdown; no daily loss. 5 days of at least $150 each. Minimum payout $500, up to 50% of profit, so effective profit $1,000 |

Sources (checked 2026-12-31):
- https://support.lucidtrading.com/en/articles/12945790-lucidflex-evaluation-account
- https://support.lucidtrading.com/en/articles/12945815-lucidflex-drawdown
- https://support.lucidtrading.com/en/articles/12945805-lucidflex-consistency-percentage
- https://support.lucidtrading.com/en/articles/16226050-lucidflex-customization
- https://support.lucidtrading.com/en/articles/12945795-lucidflex-funded-account
- https://support.lucidtrading.com/en/articles/12945796-lucidflex-payouts

**Unverified:** Lucid does not state a default for the optional daily loss limit, and its amount was not confirmed on the official pages checked; the preset uses the daily-limit-off configuration. Lucid says reaching the maximum loss limit breaches the account; intraday enforcement is assumed. History: empty; no dated past rule set was documented on Lucid's own pages checked.
