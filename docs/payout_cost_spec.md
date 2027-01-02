# Estimated fees before a first payout

Module: `quantaudit/payout_cost.py`. This is a statistical estimate for comparing prop-firm presets. Amounts remain in the currency recorded for each preset. FTMO, for example, remains in EUR. Estimates use regular prices before discounts and exclude temporary discounts and promotional codes. All amounts are reported before refunds.

The repeated-attempts guide models independent attempts with a fixed probability and stops at the first pass. This calculation uses the same geometric model with two differences: it stops at the first simulated payout, and it has no limit on the number of attempts.

## API and inputs

```python
from quantaudit.payout_cost import (
    estimate_payout_cost,
    simulate_payout_cost,
    compare_payout_costs,
)

result = estimate_payout_cost(preset, simulation, durations=durations)
result = simulate_payout_cost(trades, starting_cash=100000, preset="topstep_combine_50k",
                              n_sims=10000, seed=42)
results = compare_payout_costs(trades, starting_cash=100000, presets=None,
                               n_sims=10000, seed=42)
```

- `preset`: a preset key or a preset dictionary. Dictionaries allow the web app or caller to use the current preset data. Keys are read from `quantaudit.propfirm.PROP_FIRM_PRESETS`.
- `simulation`: the unchanged output of `simulate_prop_firm_days(..., include_payout=True)` for that preset.
- `durations`: required for monthly billing; ignored for one-off billing. `simulate_payout_cost` runs the simulator and, for monthly plans, replays its evaluation with the same seed to collect durations. The public simulator output contains only median durations, which are not sufficient to calculate all billing periods.
- Optional keyword overrides for `estimate_payout_cost` and `simulate_payout_cost`: `reset_fee` and `activation_fee`. Each is a non-negative number in the challenge currency, or `{amount, currency}`. An override takes precedence over recorded data.
- `compare_payout_costs` returns a dictionary keyed by preset, in input order. With `presets=None`, it uses all active presets. It skips simulating presets that have no challenge fee or whose payout is unavailable.

### Fee inputs

The web app and the engine read structured fields only. Neither needs to parse preset notes.

| Input | Source |
|---|---|
| `F`, starting fee | `challenge_fee.amount`, with `currency` and `billing` (`one-off` or `monthly`) |
| `R`, reset fee after an unsuccessful evaluation | `reset_fee`; if absent or null, `R = F` and the result states this assumption |
| Retry after an unsuccessful funded phase | Full challenge fee `F` |
| `A`, activation fee | `activation_fee` |
| Activation timing | `activation_timing`: `"all_evaluation_phases"` (default) or `"first_evaluation_phase"` |
| `K`, included free retries | `free_retry.count` when `free_retry.type` is `"included"`; otherwise 0 |

Stored reset and activation fees are `{amount, currency, source_url?, checked_date?, notes?}` or `null`. For direct function calls, numeric values in the challenge currency are also accepted. Zero is a valid recorded activation or reset fee. Different currencies are not converted. Null or absent means unrecorded.

If no activation fee is recorded, none is added and this is disclosed; it does not establish that the firm charges none. Variable, conditional-discount or conflicting reset prices, such as those recorded for FundingPips, Atlas Funded and Blueberry Funded, are left unrecorded and use the disclosed full-fee assumption.

`quantaudit.propfirm.get_prop_preset_fees(key)` returns a copy of these fee fields.

### Probabilities

Use exact counts, with every simulated path in the denominator:

- `n = simulation.n_sims`
- `p = simulation.payout.first_payout_count / n`
- `a = simulation.pass_count / n`

If a count is absent, fall back to `payout.first_payout_prob_pct / 100` or `pass_prob_pct / 100`. Let `g = simulation.pass_count / n` be the probability of passing all evaluation phases. Then `e = 1 - g` is the probability of an unsuccessful evaluation and `h = g - p` is the probability of passing the evaluation but not reaching a payout in the funded phase. `p` is the unconditional probability of a first payout from the start of a challenge. Do not use `first_payout_given_pass_pct`.

BluSky's Launch fee is due when the first evaluation phase is passed, before the Buffer Zone. Its evaluation subscription also covers only that first phase. When `activation_timing` is `"first_evaluation_phase"`, use `simulation.phases[0].pass_count / n` as `a`, and bill only the first phase. Otherwise activation applies after all evaluation phases pass, and monthly billing covers all evaluation phases.

### Duration input for monthly plans

`durations` is a list of grouped paths from the same simulation. Preserve the joint relationship between duration, activation and payout:

```json
[
  {"outcome": "failure", "activated": false, "evaluation_passed": false, "subscription_days": 60, "count": 50},
  {"outcome": "failure", "activated": true, "evaluation_passed": true, "subscription_days": 31, "count": 25},
  {"outcome": "success", "activated": true, "evaluation_passed": true, "subscription_days": 30, "count": 25}
]
```

- `outcome`: `"success"` only if the path reached a first payout; otherwise `"failure"`, including unresolved paths.
- `activated`: whether the path passed the phase at which activation is charged. Every successful path must be activated.
- `evaluation_passed`: whether the path passed all evaluation phases. This determines which fee starts the next attempt. If omitted, it defaults to `activated` when activation occurs after all evaluation phases. It is required for first-phase activation when a different reset fee or included free retry applies.
- `subscription_days`: sum of simulated trading days across the evaluation phases covered by the subscription.
- `count`: number of paths in the group. Counts must add up to `n_sims` and match the simulation's payout and activation counts.

The browser simulator can collect these groups directly during its existing run. One-off plans do not need this input.

## Formulas

Let `N` be the number of attempts up to and including the first payout. Attempts are independent and identically distributed, so:

- `P(N = k) = (1 - p)^(k - 1) * p`, for `k = 1, 2, ...`
- `P(N <= k) = 1 - (1 - p)^k`
- `E[N] = 1 / p`

For monthly billing, convert each path's subscription duration separately:

- `c = payout.rules.calendar_days_per_trading_day`, matching the simulator's conversion from the log. If absent, use `7 / 5`.
- `B(D) = 1 + floor((D - 1) * c / 30 + 1e-9)` for monthly plans; `B(D) = 1` for one-off plans.
- `D` is the number of simulated trading days in the subscribed evaluation phases, summed across those phases.

The first billing period is paid at the start. Billing is in advance, in whole 30-day periods, without proration. The first simulated trading day is treated as calendar day 0. Each new paid attempt starts a new billing cycle and pays its starting fee (`F` for the first attempt or after a funded-phase failure, `R` after an evaluation failure); every later renewal costs `F`. The challenge subscription stops when its subscribed evaluation ends. No separate funded-account monthly charge is recorded in the current presets.

Define the additional cost of a simulated path as:

`X = F * (B(D) - 1) + A * 1[path activates]`

Then:

- Initial fee: `F`
- Expected retry fees: `(e * R + h * F) / p`
- Expected activation fees: `A * a / p`
- Expected recurring monthly fees: `F * mean(B(D) - 1) / p`
- **Expected fees = initial fee + expected retry fees + expected activation fees + expected recurring monthly fees**

This follows because each attempt starts only if all earlier attempts ended without a payout.

### Free retries

- `included`: each purchase includes `K` free retries, used one at a time after unsuccessful evaluations. A funded-phase failure ends the remaining free retries. Free retries pay no starting fee or monthly subscription fee, but activation is still charged if the free retry activates. The next paid purchase starts a new set of free retries.
- `conditional`: the conditions are not simulated. Conditional free retries are excluded, and the result states that actual fees may be lower.
- An invalid free-retry rule makes the estimate unavailable.

For included free retries, let the average number of attempts per purchase cycle be:

`C = 1 + e + e^2 + ... + e^K`

The number of expected purchase cycles is `M = (1 / p) / C`. A cycle ends without a payout either because all `K + 1` attempts fail the evaluation, with probability `e^(K + 1)`, or because one attempt fails the funded phase.

- Expected retry fees: `M * e^(K + 1) * R + (1 / p) * h * F`
- Expected activation fees: `A * a / p`
- Expected recurring monthly fees: `M * F * mean(B(D) - 1)`

FundedElite's free retry restarts from Phase 1 with changed conditions. The estimate approximates that retry with the same simulated probabilities and discloses this limitation. Lark Funding's conditional free retries are excluded and disclosed.

## Median and 90th percentile

A percentile of cost is the smallest amount `x` for which `P(total cost <= x) >= q`, with `q = 0.5` for the median and `q = 0.9` for the 90th percentile.

The attempt count percentile is the smallest integer `k >= 1` satisfying `1 - (1 - p)^k >= q`:

`k_q = 1` if `p = 1`; otherwise `k_q = max(1, ceil(log(1 - q) / log(1 - p)))`, correcting for floating-point error at integer boundaries.

If there are no included free retries, every unsuccessful path adds the same total amount `Y_fail` (its additional cost plus the starting fee of the next attempt), and every successful path has the same additional cost `X_success`:

`cost_q = F + (k_q - 1) * Y_fail + X_success`

Otherwise, calculate the distribution by dynamic programming. Group paths by outcome (success, evaluation failure or funded failure), recurring cost and activation cost. Track probability mass over cumulative costs and remaining free retries of unfinished sequences, and move mass to the completed distribution whenever a payout occurs. Start with purchase fee `F`; each later attempt adds `R`, `F` or zero according to the preceding outcome and remaining free retries. Stop a percentile once every unfinished sequence must end at or above its current cost candidate, or when the remaining unfinished probability is negligible. If the number of states exceeds the calculation limit, the affected percentile is returned as `null` and disclosed; expected fees remain available.

## Unresolved paths

A path that reaches the simulation horizon without a payout, during either evaluation or the funded phase, is treated as an unsuccessful attempt. It remains in the denominator. It incurs its starting fee, monthly renewals accumulated up to the end of that horizon, and activation if it activated. The model then starts another attempt, using the retry rules for the phase in which that path ended. This is a modelling assumption: in reality an unresolved account might continue and reach a payout. The actual cost can therefore be lower or higher than this estimate.

## Unavailable results

Return `available: false` when:

- the preset is unknown or missing;
- there is no challenge fee, or a fee is invalid or uses a different currency;
- the simulation is missing, contains an error, or belongs to another preset;
- payout odds are missing or unavailable;
- `p < 0.0001` (`0.01%`, including zero);
- monthly billing requires durations and they are missing or inconsistent;
- the activation timing or free-retry rule is invalid, or the pass probability needed to distinguish retry types is missing.

All detected reasons are returned together. Numeric estimates are `null`, never zero, for unavailable results. Display unavailable presets as unavailable and do not sort them as zero-cost.

## Outputs

See `quantaudit/payout_cost.py`. Both available and unavailable results are JSON-serialisable dictionaries. Money is rounded to two decimal places after calculation; the sum of displayed components may differ from the displayed total by a cent.

| Field | Meaning |
|---|---|
| `available`, `preset`, `label`, `currency`, `billing` | Status and identity |
| `unavailable_reasons` | List of `{code, message}`; empty when available |
| `payout_probability`, `pass_probability`, `activation_probability` | Fractions from 0 to 1 |
| `expected_attempts` | `1 / p` |
| `expected_fees` | Total expected fees |
| `breakdown` | `initial_fee`, `retry_fees`, `activation_fees`, `monthly_fees` |
| `median_fees`, `p90_fees` | Cost percentiles |
| `median_attempts`, `p90_attempts` | Attempt-count percentiles |
| `quantile_method` | `geometric`, `dynamic_programming`, or `unavailable` |
| `fees` | Resolved unit fees and where each came from |
| `unresolved` | Evaluation, funded and total unresolved fractions, all over `n` |
| `assumptions` | List of disclosure strings |
| `recorded_fee_notes` | Original fee-related notes for reference, including refunds and conditional retries |
| `summary` | Ready-to-display text |
| `disclaimer` | Statistical-use notice |

## Display wording

- Column or card title: **Estimated fees before first payout**
- Available summary: **Estimated average fees before the first payout: USD 1,234.00. Estimates use regular prices before discounts and refunds.**
- Pricing note, also shown beside the comparison table: **Estimates use regular prices before discounts and refunds.**
- Percentiles: **Median: USD 800.00. 90th percentile: USD 2,000.00.** In the English UI, format amounts with thousands separators and two decimals while retaining the currency code.
- Unavailable: **Unavailable: ** followed by the reason messages.
- Independence: **This estimate assumes that every attempt is independent, starts from the beginning, and has the same fees and the same probability of reaching a first payout.**
- Missing reset: **No reset fee is recorded, so each retry is assumed to cost the full challenge fee.**
- Unresolved: **Paths that end the simulation without a result are treated as unsuccessful attempts, followed by a new attempt.**
- Disclaimer: **Statistical estimate based on past trades. Not a forecast or financial advice.**

### Currency comparison

Do not rank amounts in different currencies together silently. Group presets by `currency` and rank only within each group, or ask the user to select one currency. Do not choose a single "lowest cost" preset across mixed currencies. If the web app offers currency conversion, require an explicit user choice and show the exchange rate, its date and the original amounts. FTMO 2-Step remains **EUR 540**, with no conversion.

`group_payout_costs_by_currency(results)` returns `{by_currency, unavailable}`, with available preset keys sorted by expected fees separately for each currency.

Render the engine's `assumptions` list rather than maintaining separate copies. Show `fees`, its `source_url` and its `checked_date` alongside the estimate.

Refunds, discounts, conditional free retries, taxes, trading commissions, platform add-ons and payout processing fees are excluded. The estimate is the gross amount paid up to the simulated first-payout eligibility point.

## Reference numbers

Generated on 2 January 2027 from the sample logs with `simulate_payout_cost`, `n_sims=10000`, `seed=42`, and default scaling to each preset's account size. Amounts use regular prices before discounts and refunds.

### samples/robust_momentum_180.csv

Starting cash: 100,000.00.

| Preset | Pass probability | First-payout probability | Unresolved | Initial | Retries | Activation | Monthly renewals | Expected fees | Median | 90th percentile |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `ftmo_2step_phase1` (EUR) | 66.72% | 66.71% | 33.29% | 540.00 | 269.47 | 0.00 | 0.00 | 809.47 | 540.00 | 1,620.00 |
| `lucidflex_50k` (USD) | 95.35% | 95.18% | 4.56% | 128.43 | 4.58 | 0.00 | 0.00 | 133.01 | 128.43 | 128.43 |
| `apex_eod_50k` (USD) | 18.34% | 17.87% | 82.06% | 202.70 | 931.60 | 81.08 | 0.00 | 1,215.38 | 889.80 | 2,511.40 |
| `fundedelite_2step_free_retry_100k` (USD) | 84.30% | 84.28% | 15.72% | 519.00 | 13.24 | 0.00 | 0.00 | 532.24 | 519.00 | 519.00 |
| `earn2trade_tcp_25k` (USD) | 66.71% | 66.71% | 33.29% | 150.00 | 34.93 | 139.00 | 0.00 | 323.93 | 289.00 | 429.00 |
| `topstep_combine_50k` (USD) | 95.37% | 95.30% | 4.48% | 49.00 | 2.42 | 0.00 | 53.44 | 104.86 | 98.00 | 147.00 |
| `blusky_launch_50k` (USD) | 91.05% | 91.04% | 8.60% | 59.00 | 5.81 | 103.68 | 67.33 | 235.82 | 217.00 | 276.00 |
| `daytraders_static_50k` (USD) | 88.46% | 85.24% | 12.36% | 60.00 | 10.39 | 5.19 | 0.00 | 75.58 | 65.00 | 125.00 |
| `brightfunded_2step_bright_100k` (EUR) | 84.30% | 84.28% | 15.72% | 477.00 | 88.97 | 0.00 | 0.00 | 565.97 | 477.00 | 954.00 |

### samples/overfit_scalper_120.csv

Starting cash: 100,000.00.

| Preset | Pass probability | First-payout probability | Unresolved | Initial | Retries | Activation | Monthly renewals | Expected fees | Median | 90th percentile |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `ftmo_2step_phase1` (EUR) | 1.13% | 1.11% | 98.89% | 540.00 | 48,108.65 | 0.00 | 0.00 | 48,648.65 | 34,020.00 | 111,780.00 |
| `lucidflex_50k` (USD) | 33.55% | 29.50% | 66.80% | 128.43 | 218.11 | 0.00 | 0.00 | 346.54 | 256.86 | 662.43 |
| `apex_eod_50k` (USD) | 0.37% | 0.14% | 99.46% | 202.70 | 144,583.01 | 208.79 | 0.00 | 144,994.50 | 100,573.50 | 333,633.80 |
| `fundedelite_2step_free_retry_100k` (USD) | 5.75% | 5.11% | 94.89% | 519.00 | 4,709.60 | 0.00 | 0.00 | 5,228.60 | 3,633.00 | 11,937.00 |
| `earn2trade_tcp_25k` (USD) | 5.82% | 5.81% | 94.17% | 150.00 | 1,134.96 | 139.24 | 0.00 | 1,424.20 | 1,059.00 | 2,949.00 |
| `topstep_combine_50k` (USD) | 33.55% | 32.52% | 64.01% | 49.00 | 101.68 | 0.00 | 277.67 | 428.34 | 294.00 | 882.00 |
| `blusky_launch_50k` (USD) | 11.10% | 10.81% | 84.99% | 59.00 | 486.79 | 307.26 | 1,005.62 | 1,858.67 | 1,338.00 | 4,075.00 |
| `daytraders_static_50k` (USD) | 16.88% | 6.82% | 82.22% | 60.00 | 819.77 | 12.38 | 0.00 | 892.14 | 615.00 | 2,005.00 |
| `brightfunded_2step_bright_100k` (EUR) | 5.75% | 5.67% | 94.33% | 477.00 | 7,935.70 | 0.00 | 0.00 | 8,412.70 | 5,724.00 | 19,080.00 |

The repeated-attempts guide uses a new full-price Earn2Trade challenge for every attempt. These reference numbers use Earn2Trade's recorded USD 70 reset after an unsuccessful evaluation, so the totals differ from that guide.

Reproduction:

```python
from quantaudit.parsers import load_trades
from quantaudit.payout_cost import simulate_payout_cost

trades, cash = load_trades("samples/robust_momentum_180.csv")
print(simulate_payout_cost(trades, starting_cash=cash, preset="earn2trade_tcp_25k",
                           n_sims=10000, seed=42))
```

Tests: `python3 -m unittest tests.test_payout_cost`. The test file uses plain `unittest`.

## Remaining data gaps at the time of writing

- Challenge fee: recorded for 51 of 51 presets.
- Payout odds: unavailable for `bulenox_qual_50k`, `orion_funded_standard_100k`, `bem_funding_one_100k`, `traders_launch_premium_100k`.
- Reset fee: no fixed reset amount is stored for 49 presets. These use the full challenge fee after an unsuccessful evaluation, which is also the actual procedure for firms that do not offer resets.
- Activation fee: unrecorded for 41 presets: `topstep_combine_50k`, `tradeify_select_50k`, `fundednext_stellar_2step_100k`, `myfundedfutures_rapid_50k`, `takeprofittrader_classic_50k`, `bulenox_qual_50k`, `fundingpips_2step_standard_100k`, `the5ers_high_stakes_100k`, `alpha_capital_pro8_100k`, `blue_guardian_2step_100k`, `funderpro_classic_2step_100k`, `funded_trading_plus_2step_classic_100k`, `maven_standard_2step_100k`, `goat_funded_2step_100k`, `instant_funding_1phase_pro_100k`, `fxify_2phase_standard_100k`, `tradeday_quick_pay_intraday_50k`, `fintokei_protrader_100k`, `hola_prime_2step_prime_100k`, `lark_funding_1step_100k`, `thinkcapital_dual_step_intraday_100k`, `blueberry_funded_prime_100k`, `fundedelite_2step_free_retry_100k`, `orion_funded_standard_100k`, `moneta_funded_2step_100k`, `rzr_funded_enhanced_2step_100k`, `bem_funding_one_100k`, `city_traders_imperium_2step_100k`, `traders_launch_premium_100k`, `brightfunded_2step_bright_100k`, `aquafunded_2step_standard_100k`, `funded_family_one_velocity_100k`, `audacity_ability_challenge_100k`, `atlas_funded_2step_100k`, `funded_trader_markets_2step_plus_100k`, `atmos_funded_2step_standard_100k`, `traderscale_speedy_100k`, `hyrotrader_one_step_100k`, `breakout_1step_classic_100k`, `vest_evaluation_100k_10pct_6pct`, `propr_classic_1step_100k`. No activation fee is added for these presets, and the estimate discloses this.
