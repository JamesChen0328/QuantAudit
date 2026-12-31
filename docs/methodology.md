# QuantAudit Methodology

QuantAudit is a statistical diagnostics tool. It does not generate trading signals or give investment advice. Every metric below is a published, standard method; this page lists the formula, the source, the assumptions we make, and a worked example you can reproduce.

## Notation

For a trade log of \(n\) closed trades with P&L \(\pi_i\) and starting equity \(E_0\), the per-trade account return is

$$ r_i = \frac{\pi_i}{E_{i-1}}, \qquad E_i = E_0 + \sum_{j \le i} \pi_j $$

\(\hat{\mu}\) and \(\hat{\sigma}\) are the sample mean and standard deviation (ddof = 1) of \(r_i\). \(\hat{\gamma}_3\) is the bias-corrected sample skewness and \(\hat{\gamma}_4\) is Pearson (non-excess) kurtosis (normal = 3).

## 1. Sharpe and Sortino

$$ \widehat{SR} = \frac{\hat{\mu}}{\hat{\sigma}} \quad \text{(per trade)}, \qquad SR_{ann} = \widehat{SR}\sqrt{k} $$

\(k\) = trades per year. It is now inferred from the log: \(k = n / (D / 365.25)\), where \(D\) is the calendar days from the first to the last trade date. If \(D < 7\) or fewer than two dates parse, \(k = 252\) is used as a fallback. A user-supplied value overrides both. The output fields `periods_per_year` and `periods_per_year_source` (`inferred_from_log`, `fallback_252_span_under_7_days`, `fallback_252_missing_dates`, `user_supplied`) say which applied. The per-trade Sharpe is what every test below uses. The slippage sweep's annualised Sharpe uses the same \(k\).

Sortino uses downside semi-deviation against a minimum acceptable return of 0 across all trades: \( DD = \sqrt{\tfrac{1}{n}\sum \min(r_i,0)^2} \) (Sortino & Price, 1994).

## 2. Probabilistic Sharpe Ratio (PSR)

Probability that the true Sharpe exceeds a benchmark \(SR^*\), correcting for sample length, skew and fat tails (Bailey & López de Prado, 2012):

$$ PSR(SR^*) = \Phi\!\left( \frac{(\widehat{SR} - SR^*)\sqrt{n-1}}{\sqrt{1 - \hat{\gamma}_3\widehat{SR} + \frac{\hat{\gamma}_4 - 1}{4}\widehat{SR}^2}} \right) $$

Default \(SR^* = 0\).

## 3. Deflated Sharpe Ratio (DSR)

If you tried \(N\) strategy variants and kept the best, a high Sharpe is expected by luck alone. DSR is PSR evaluated against the expected maximum Sharpe of \(N\) skill-less trials (Bailey & López de Prado, 2014):

$$ SR_0 = \sigma_{SR}\left[(1-\gamma)\,\Phi^{-1}\!\left(1-\tfrac{1}{N}\right) + \gamma\,\Phi^{-1}\!\left(1-\tfrac{1}{Ne}\right)\right], \qquad DSR = PSR(SR_0) $$

\(\gamma \approx 0.5772\) is the Euler–Mascheroni constant. **Assumptions:** \(N\) is user-supplied (default 20). \(\sigma_{SR}\), the spread of Sharpe ratios across trials, is rarely known from a single log, so by default we use the sampling standard error \(\max(1/\sqrt{n},\,0.08)\). If you know the real dispersion across your trials, supply it; DSR is sensitive to it.

## 4. Minimum Track Record Length (MinTRL)

The number of trades needed to be \(1-\alpha\) confident that true Sharpe exceeds \(SR^*\) (Bailey & López de Prado, 2012):

$$ MinTRL = 1 + \left(1 - \hat{\gamma}_3\widehat{SR} + \tfrac{\hat{\gamma}_4-1}{4}\widehat{SR}^2\right)\left(\frac{\Phi^{-1}(1-\alpha)}{\widehat{SR}-SR^*}\right)^2 $$

Default \(\alpha = 0.05\).

## 5. Out-of-sample stability

**Walk-forward split.** Sharpe on the first 60% of trades vs the last 40%, reported as the ratio OOS / IS.

**Combinatorial Purged Cross-Validation (CPCV).** Instead of one arbitrary cut, the trade sequence is split into \(S\) chronological blocks and every \(\binom{S}{S/2}\) half/half combination is evaluated. Observations at train/test boundaries are purged and embargoed to limit leakage from serial correlation (López de Prado, 2018, ch. 7 & 12). We report the distribution of out-of-sample Sharpe and the share of splits where it is negative.

**Probability of Backtest Overfitting (PBO)**, when you supply returns for multiple strategy variants (\(T \times M\) matrix): for each split, take the in-sample winner, find its out-of-sample relative rank \(\omega_c\), and form the logit \(\lambda_c = \ln\frac{\omega_c}{1-\omega_c}\). Then

$$ PBO = \Pr(\lambda_c < 0) $$

i.e. how often the in-sample best performs below the out-of-sample median (Bailey, Borwein, López de Prado & Zhu, 2017). PBO needs at least 2 variants; a single trade log gets the CPCV stability check instead.

## 6. Monte Carlo and prop-firm survival

We resample the trade sequence into thousands of alternate paths (5,000 by default in the web app). Plain IID shuffling destroys losing streaks, which understates drawdowns, so the default is the **stationary block bootstrap** (Politis & Romano, 1994): blocks of consecutive trades with geometrically distributed length. Average block length is chosen from the lag-1 autocorrelation of returns and absolute returns using a Politis–White (2004) style rule.

Each path is checked against prop-firm rules: reach the profit target before breaching the max drawdown (trailing from peak, or static from start) or the daily loss limit. Paths that hit none within the horizon are reported as **unresolved**, not failed.

**Assumptions:** P&L is treated as fixed-notional (additive, no compounding). Trade logs carry no intraday clock, so "days" are approximated by grouping consecutive trades (default 4 per day).

## 7. Slippage sweep

Each trade is charged an extra cost of \(2 \times \text{notional} \times b/10^4\) for \(b\) bps per side (entry and exit), for \(b \in \{0,2,5,10,15,20,30\}\). Break-even slippage is the \(b\) at which net P&L reaches zero:

$$ b^* = \frac{\sum \pi_i}{2\sum \text{notional}_i \times 10^{-4}} $$

## 8. Live vs backtest drift

Compares a live or paper log with the backtest using a Welch mean-shift z-score and a two-sample Kolmogorov–Smirnov test (critical value \(1.36\sqrt{(n_1+n_2)/(n_1 n_2)}\), \(\alpha = 0.05\)). An alert fires when live mean is significantly lower (\(z \le -1.96\)) or the distributions differ and live is worse.

## Worked example: Intraday replay sample (31 trades)

The underlying trades are bundled in `samples/sample_replay_*.json`.

Computed with the open-source Python reference engine (`quantaudit`), \(E_0 = \$100{,}000\), \(N = 20\) trials, seed 42.

| Metric | Value |
|---|---|
| Net P&L | $1,688.79 (+1.69%) |
| Win rate / profit factor | 54.84% / 3.35 |
| Max drawdown | 0.145% |
| Sharpe per trade | 0.3618 |
| Skewness / Pearson kurtosis | 1.472 / 4.511 (unified estimator; previously 1.333 / 4.225) |
| PSR (vs 0) | 99.53% (previously 99.40%) |
| \(SR_0\) for 20 trials | 0.3414 |
| **DSR** | **55.83%** (previously 55.64%) |
| MinTRL (95%) | 14 trades (have 31) |
| Walk-forward OOS / IS Sharpe | 0.4446 / 0.2926 |
| CPCV (6 blocks, 20 splits) | OOS Sharpe median 0.3564, 5th pct 0.2027, 0% of splits negative |
| Block bootstrap | average block 3 trades, lag-1 autocorrelation −0.26 |
| Max drawdown, 95th pct of paths | 0.40% |
| Break-even slippage | 20.14 bps per side |
| Verdict | MODERATE / UNDER-SAMPLED |

**How to read it.** PSR says the edge is very likely real *if this was the only strategy tried*. DSR drops to 55.64% because, once you assume 20 variants were tested, a per-trade Sharpe of 0.36 is barely above the 0.34 you'd expect from the luckiest of 20 random strategies. Out-of-sample checks are encouraging, but 31 trades is a small sample, hence the verdict. Costs matter too: at 20 bps per side the edge is gone.

## Reproduce it yourself

```bash
pip install -e .
python3 -m unittest discover -s tests -v
quantaudit samples/sample_replay_*.json --name "Replay JSON sample" --trials 20
```

The test suite checks each method against known cases: PBO near 0.5 on pure noise and near 0 with a genuine edge, exact tie handling, purge/embargo boundaries, block bootstrap producing deeper tail drawdowns than IID on streaky data, and conservation of P&L across attribution buckets. Browser and Python results may differ slightly in Monte Carlo figures because they use different random number generators.


## Daily-return Sharpe and Sortino

Trades are summed by recorded calendar close date (no time-zone conversion). Only dates with at least one closed trade count. The daily return is $r_d = \pi_d / E_{d-1}$, where $E_{d-1}$ is equity at the start of that day, beginning from starting capital. Daily Sharpe $= \bar r / s_r \times \sqrt{252}$ with $s_r$ the sample standard deviation (ddof = 1). Daily Sortino $= \bar r / DD \times \sqrt{252}$ with $DD = \sqrt{\tfrac{1}{m}\sum_d \min(r_d, 0)^2}$ (MAR = 0). At least 2 distinct trading days are required; otherwise the values are n/a with a reason. If no day is negative, Sortino is n/a. Output: `overfitting.daily`.

## Unified skewness and kurtosis

`quantaudit.moments.sample_moments` is the single estimator used by `overfitting.py` (PSR, DSR, MinTRL) and `practical.py`:

$$ \hat{\gamma}_3 = \frac{\sqrt{n(n-1)}}{n-2}\,\frac{m_3}{m_2^{3/2}}, \qquad \hat{\gamma}_4 = \frac{m_4}{m_2^{2}}, \qquad m_k = \tfrac{1}{n}\sum (r_i - \bar r)^k $$

`kurtosis_pearson` / `kurtosis_non_excess` is non-excess (normal = 3); `excess_kurtosis` = that value − 3. Previously `overfitting.py` used the uncorrected moment skewness $m_3/s^3$ and kurtosis standardised by the sample standard deviation, and substituted normal defaults for n < 4. PSR and DSR therefore shift slightly.

## DSR trials input and curve

The user may set the number of strategy versions tried ($N$) and, optionally, the variance of Sharpe ratios across trials (`trial_sharpe_variance`). If no variance is supplied, $\sigma_{SR} = \max(1/\sqrt{n}, 0.08)$ and `variance_source` = `default`. `overfitting.dsr_trials.curve` lists $SR_0$ and DSR for $N \in \{1, 2, 5, 10, 20, 50, 100, 200, 500\}$ so the decline of DSR as trials rise can be charted. For $N = 1$, $SR_0 = 0$ and DSR equals PSR.

## Day-level prop-firm simulation

`simulate_prop_firm_days` (re-exported from `risk.py`) resamples whole trading days with replacement (iid day bootstrap; trades inside a day keep their order) and replays each simulated day trade by trade. Trade P&L is scaled by preset account size / starting cash, so the log's percentage results are replayed on the preset account. Rules, all editable:

- Profit target, checked after each closed trade.
- Maximum daily loss, measured from the balance at the start of the day. If `daily_loss_fails` is false the limit only pauses the rest of that day (Topstep and Apex state that hitting their daily loss limit is not a violation).
- Maximum overall loss: static (fixed below the starting balance) or trailing. Trailing can follow the end-of-day balance (`trailing_basis = "eod"`) or the balance after each trade (`"intraday"`). `trailing_lock_level` caps the threshold, e.g. at the starting balance. Touching the threshold fails.
- Minimum trading days: the target cannot complete the challenge before this many simulated days.
- Consistency, optional: `best_day_share_of_profit` (best day ≤ cap × total profit) or `best_day_vs_target` (Topstep: best day must stay below cap × profit target, otherwise the required profit rises to best day / cap).
- `max_days`: simulation horizon. Paths that neither pass nor fail are reported as unresolved.

Outputs: pass probability with a 95% Wilson score interval, fail probability by rule, median day of failure per rule, median days to pass, unresolved share. Wilson interval for $k$ passes in $n$ simulations, $z = 1.96$: centre $( \hat p + z^2/2n ) / (1 + z^2/n)$, half-width $z\sqrt{\hat p(1-\hat p)/n + z^2/4n^2} / (1 + z^2/n)$.

**Limitations:** closed trades only, so intraday open-equity breaches and firm-specific day boundaries (e.g. FTMO 00:00 CE(S)T) are not modelled. Presets are user-editable descriptions of published rules, not recommendations.

| Preset | Account | Profit target | Max daily loss | Max overall loss | Min days | Consistency | Horizon | Source (checked 2026-12-31) |
|---|---|---|---|---|---|---|---|---|
| `ftmo_2step_phase1` | $100,000 (rules are % of initial) | 10% | 5% of initial, fails | 10% static | 4 | none | 60 trading days (simulation horizon; no time limit stated) | https://ftmo.com/en/trading-objectives/ |
| `topstep_combine_50k` | $50,000 | $3,000 | optional $1,000, not a violation; off by default | $2,000, EOD trailing, locks at $50,000 | 2 | best day below 55% of profit target | 60 trading days (no time limit) | https://help.topstep.com/en/articles/8284197-trading-combine-parameters |
| `apex_eod_50k` | $50,000 | $3,000 | $1,000, pauses day, not a violation | $2,000, EOD trailing | none | none in evaluation | 30 calendar days, approximated as 21 trading days (unverified) | https://apextraderfunding.com/help-center/eod-trailing-drawdown-accounts/eod-evaluations/ and https://apextraderfunding.com/help-center/eod-trailing-drawdown-accounts/eod-drawdown-explained/ |

Apex lock level is platform dependent: Rithmic/Wealthcharts EOD evaluations stop trailing at the profit-target balance ($53,000 for 50K); Tradovate EOD evaluations trail indefinitely. The preset defaults to no lock. Apex intraday evaluations use real-time trailing and no daily loss limit (https://apextraderfunding.com/help-center/evaluation-accounts-ea/intraday-trailing-drawdown-evaluations/).

## Plain-English verdicts

`quantaudit.verdicts.plain_english_verdicts(audit)` returns `{section, level, text, value}` items, wired into `run_full_audit` under `verdicts`. Data sufficiency comes first: if n < 30 or n < MinTRL (or MinTRL is undefined), "Not enough trades to judge yet. About {MinTRL − n} more trades would be needed for this test to be meaningful. Treat everything below as provisional." Then the DSR sentence (cut-offs 80% and 50%), the PBO sentence (25% and 50%) only when a multi-variant PBO is supplied, the break-even slippage sentence (≥ 10, 3–10, < 3 bps per side; dollars-per-side wording when `contract_size_known=False`, with dollars per side = net P&L / (2 × n)), one sentence per prop-firm preset, and the fixed footer "Statistical diagnostics of the trades you supplied. Not investment advice or a recommendation. Past results do not predict future results."

## Check-our-numbers data

`quantaudit.check_numbers.check_our_numbers(...)`, wired under `check_numbers`, returns plain JSON: n, mean and sample std of per-trade returns, sample skewness, Pearson and excess kurtosis, the PSR denominator term, periods per year and its source, the expected-maximum-Sharpe terms (N, trial Sharpe std and variance, variance source, Euler–Mascheroni constant, both normal quantiles, SR0), daily mean/std/downside deviation, and gross, net and fee totals.


## Round 3 additions

All outputs below are wired into `run_full_audit`: `stability`, `significance`, `runs_test`, `live_comparison` (when `live_trades` is supplied), `pbo` and `spa` (when `strategy_versions`, a T x k matrix, is supplied), and `prop_firm_daily[*].payout`. Intermediate inputs are added to `check_numbers` (`stability_inputs`, `lo_sharpe_inputs`, `clustered_test_inputs`, `runs_inputs`, and `live_comparison_inputs` when live trades are supplied). Each returns `status: "NA"` with a `reason` when the sample is too small.

### Older / newer halves and CUSUM (`stability.py`, `compute_stability`)

Trades are ordered by recorded close date and split by date: the first ceil(D/2) distinct dates form the older half, so a date is never split. For each half we report n, mean per-trade return and per-trade Sharpe, plus whether the newer half's net P&L is above zero. The difference in means is tested with Welch's t-test (Welch, 1947), two-sided:

$$ t = \frac{\bar r_{new} - \bar r_{old}}{\sqrt{s_{new}^2/n_{new} + s_{old}^2/n_{old}}}, \qquad \nu = \frac{(s_1^2/n_1 + s_2^2/n_2)^2}{(s_1^2/n_1)^2/(n_1-1) + (s_2^2/n_2)^2/(n_2-1)} $$

Each half needs at least 5 trades.

**CUSUM drift detector** (Page, 1954), two-sided tabular form with k = 0.5 and h = 5. Per-trade returns are standardised with the mean and sample standard deviation of the older half, z_i = (r_i − μ₀)/σ₀, and monitored from the first trade of the newer half:

$$ S^+_t = \max(0, S^+_{t-1} + z_t - k), \qquad S^-_t = \max(0, S^-_{t-1} - z_t - k) $$

An alarm is raised at the first t where S⁺ > h (upward shift) or S⁻ > h (downward shift). The trade index (1-based, in date order) and date are reported.

### Lo (2002) autocorrelation-adjusted Sharpe (`significance.py`, `lo_adjusted_sharpe`)

With q = periods per year and ρ_k the lag-k autocorrelation of per-trade returns,

$$ SR(q) = \widehat{SR}\,\frac{q}{\sqrt{q + 2\sum_{k=1}^{K}(q-k)\rho_k}}, \qquad K = \min\big(\min(10, \lfloor n/4 \rfloor),\, q-1\big) $$

The scaling factor is SR(q) / (SR·√q). ρ_k = Σ_{t>k}(r_t − r̄)(r_{t−k} − r̄) / Σ(r_t − r̄)². Needs at least 20 trades. (Lo, A. W., 2002, The Statistics of Sharpe Ratios, Financial Analysts Journal 58(4).)

### Month-clustered t-test (`significance.py`, `clustered_mean_test`)

One-sided test of mean per-trade return > 0. With e_i = r_i − r̄ and clusters g = calendar months, the cluster-robust variance of the mean is

$$ \widehat{V} = \frac{G}{G-1}\frac{\sum_g \left(\sum_{i \in g} e_i\right)^2}{n^2} $$

t = r̄ / √V̂, p = 1 − F_{t, G−1}(t) (Cameron & Miller, 2015). Flagged unreliable when G < 10. Needs at least 10 trades, dates on every trade and at least 2 months.

### Runs test (`runs.py`, `runs_test`)

Wald–Wolfowitz runs test on wins and losses, breakevens excluded. With n₁ wins, n₂ losses, N = n₁ + n₂ and R runs:

$$ E[R] = 1 + \frac{2 n_1 n_2}{N}, \qquad Var(R) = \frac{2 n_1 n_2 (2 n_1 n_2 - N)}{N^2 (N-1)}, \qquad z = \frac{R - E[R]}{\sqrt{Var(R)}} $$

Two-sided p = 2(1 − Φ(|z|)) (Wald & Wolfowitz, 1940). Needs at least 5 wins and 5 losses. The probability that n i.i.d. trades with the observed loss rate contain a losing streak at least as long as the observed longest losing streak L is computed by an exact recursion over the current losing-run length (no Monte Carlo).

### Hansen SPA test (`spa.py`, `spa_test`)

For a T × k matrix of per-period returns, benchmark = 0. d̄_k is the mean of version k, ω_k the bootstrap standard deviation of √T·d̄_k, and the statistic is T_SPA = max(max_k √T·d̄_k/ω_k, 0). Bootstrap samples use the stationary bootstrap (Politis & Romano, 1994) with the Politis–White style block length from `risk.estimate_optimal_block_size` on the cross-sectional mean series; B = 2000, seed 42. Recentring g_k: lower = max(d̄_k, 0); consistent = d̄_k if √T·d̄_k/ω_k ≥ −√(2 log log T), else 0; upper = d̄_k. Bootstrap statistic uses √T(d̄*_k − g_k)/ω_k, and p = share of bootstrap statistics ≥ T_SPA (Hansen, 2005). Needs T ≥ 10. Reported beside `compute_pbo_cpcv` as `spa` when `strategy_versions` is supplied.

### Live vs backtest (`live_compare.py`, `compare_live_backtest`)

Per-trade returns of both logs: Welch t-test (live − backtest), two-sample Kolmogorov–Smirnov test with the asymptotic p-value (Kolmogorov distribution, Stephens correction), win-rate ratio and profit-factor ratio (live / backtest), per-trade Sharpe of each with an iid bootstrap 95% percentile interval for live − backtest (B = 2000, seed 42), and the bootstrap probability that a backtest-like sample of n_live trades has mean return at or below the live mean: (1 + #{boot means ≤ live mean}) / (B + 1). Needs at least 5 trades in each log.

### Prop-firm first payout and open-trade dip (`propfirm.py`)

After a simulated pass, the path continues into the funded phase with its own drawdown rules, resampled with seed + 1. P(first payout) is the share of all simulations that pass and then reach first-payout eligibility within the funded horizon; a 95% Wilson interval is reported. `open_trade_dip_pct` (default 0) subtracts that percentage of the current balance from the balance only when the daily-loss and overall-loss limits are checked, approximating an adverse move while a trade is open. It does not change the closed balance and is not a position-size setting.

| Preset funded phase | Start | Drawdown | Eligibility for first payout | Sources (checked 2026-12-31) |
|---|---|---|---|---|
| FTMO Account (2-Step) | account size | daily loss 5%, max loss 10% static | claim on the 14th day or later after the first trade (calendar days, converted to trading days with the log's average calendar days per trading day); profit at least $20 | https://ftmo.com/en/faq/how-do-i-withdraw-my-profits/ , https://ftmo.com/en/trading-objectives/ |
| Topstep Express Funded Account 50K, Standard path | $0 | MLL $2,000, EOD trailing, locks at $0 | 5 winning days of $150+ net P&L; minimum payout $125; first payout has no extra profit requirement | https://help.topstep.com/en/articles/8284233-topstep-payout-policy , https://help.topstep.com/en/articles/8284204-what-is-the-maximum-loss-limit |
| Apex 50K EOD Performance Account | $50,000 | EOD trailing $2,000, stops at $50,100 | 5 trading days with ≥ $250 net profit each; no single day ≥ 50% of profit; balance ≥ $52,600 (profit ≥ $2,600) | https://apextraderfunding.com/help-center/additional-helpful-items/eod-payouts/ , https://apextraderfunding.com/help-center/eod-trailing-drawdown-accounts/eod-performance-accounts-pa/ , https://apextraderfunding.com/help-center/eod-trailing-drawdown-accounts/eod-drawdown-explained/ |

Unverified: FTMO $20 is the minimum withdrawal for bank wire/card ($50 crypto), not a stated profit minimum; the FTMO 14 days are calendar days and the conversion to trading days is an approximation; Apex PA daily loss limit is tier based and the tier amounts were not confirmed, so it is not modelled; funded horizons of 60 trading days are simulation settings, not firm rules.

### Verdict sentences for round 3 (`verdicts.py`)

p < 0.05 is described as "statistically detectable" and p ≥ 0.05 as "not detectable". Sentences cover the halves comparison, the CUSUM alarm, the runs test with the losing-streak probability, and the live comparison when present. All describe past trades only.

## References

- Bailey, D. H., & López de Prado, M. (2012). The Sharpe Ratio Efficient Frontier. *Journal of Risk*, 15(2).
- Bailey, D. H., & López de Prado, M. (2014). The Deflated Sharpe Ratio: Correcting for Selection Bias, Backtest Overfitting and Non-Normality. *Journal of Portfolio Management*, 40(5).
- Bailey, D. H., Borwein, J., López de Prado, M., & Zhu, Q. J. (2017). The Probability of Backtest Overfitting. *Journal of Computational Finance*, 20(4).
- López de Prado, M. (2018). *Advances in Financial Machine Learning*. Wiley.
- Politis, D. N., & Romano, J. P. (1994). The Stationary Bootstrap. *Journal of the American Statistical Association*, 89(428).
- Politis, D. N., & White, H. (2004). Automatic Block-Length Selection for the Dependent Bootstrap. *Econometric Reviews*, 23(1).
- Sortino, F. A., & Price, L. N. (1994). Performance Measurement in a Downside Risk Framework. *Journal of Investing*, 3(3).

*QuantAudit is a statistical diagnostics tool only and does not provide trading signals or investment advice.*

## Practical metrics

`compute_practical_metrics` in `quantaudit/practical.py` evaluates closed trades in the supplied order. Timestamps are treated as close times. Missing or non-finite P&L is replaced with 0 and counted in `n_invalid_pnl`. A trade with `abs(pnl) <= 1e-9` is a breakeven and its P&L is set to 0. Values are rounded only for output: dollars to 2 decimals and ratios and percentages to 3. The older `overfitting` section retains its own Calmar and capped profit-factor definitions.

**Trade statistics**

- Win rate = number of winning trades / n × 100. Average win and average loss use only their respective winning and losing trades, excluding breakevens. If there are none, that average is null; the corresponding largest win or largest loss is 0.
- Payoff ratio = average win / |average loss|, or null if there are no wins or no losses.
- Profit factor = gross profit / gross loss. If gross loss is 0 and gross profit is positive, the value is null and the display is "no losses". If both are 0, the value is null and the display is "n/a".
- Expectancy = sum of P&L / n.
- Breakeven trades end both winning and losing streaks. Worst losing streak = the minimum cumulative P&L over all consecutive losing streaks, or 0 if there are no losses.

**Drawdown and annualised return**

- Equity starts at `E[0]`, and `E[i] = E[i-1] + pnl[i]`. `P[i]` is the highest equity so far, including `E[0]`. Maximum dollar drawdown and maximum percentage drawdown are separate positive maxima: `max(P[i] - E[i])` and `max((P[i] - E[i]) / P[i] * 100)`.
- Recovery factor = net profit / maximum dollar drawdown, or null if that drawdown is 0.
- `D` = number of calendar days between the earliest and latest parseable close dates; `years = D / 365.25`.
- `CAGR % = ((ending equity / starting equity) ** (1 / years) - 1) * 100`. If ending equity ≤ 0, CAGR % = −100.
- **Calmar (shown only when the trades span at least 30 calendar days) = CAGR % / maximum drawdown %.** Calmar is null if there are fewer than 2 distinct parseable dates, the span is under 30 days, there is no drawdown, or the annualised value is not finite.
- A drawdown episode starts at the most recent occurrence of a peak, when equity next falls below it, and ends when equity is again greater than or equal to that peak (within 1e-9). Its trade length is the ending equity index minus the peak equity index, including the recovery trade; an unrecovered episode ends at the last trade. Day length is the nonnegative difference between the endpoints' calendar dates. If the peak is initial capital, its start is the earliest parseable date. If an endpoint date is missing, the nearest earlier parseable date is used, otherwise the nearest later one. Longest trade duration and longest day duration are each taken as separate maxima across episodes.
- `drawdown_recovered` refers to the episode containing the maximum percentage drawdown (the first such episode in a tie). With no drawdown it is true.

**Daily and monthly results**

- Calendar dates are the dates recorded in the timestamps, without time-zone conversion. ISO dates and the broker formats used by the supported samples are accepted; slash dates are read as month/day/year first. Trades with unparseable timestamps are excluded from daily and monthly groups and counted. If no timestamps parse, both sections return `NO_DATES`.
- Daily P&L sums all trades closed on the same date. `worst_day.pct_of_start` = worst daily P&L / starting equity × 100. A day breaches the daily loss limit when its P&L is negative and its loss is at least `daily_loss_limit_pct` / 100 × starting equity (tolerance 1e-9).
- Consistency share = best day's P&L / total net profit × 100. It is null when total net profit is ≤ 0. Total net profit includes all cleaned trades, including undated ones.
- Monthly return % = monthly P&L / equity at the start of that month × 100, or null if that equity is ≤ 0. Monthly starting equity = starting equity + dated P&L of earlier calendar months. Only months containing trades are listed. Percentage positive months = months with positive P&L / listed months × 100.
- Best and worst days and months are ranked by P&L; ties go to the earliest period.

**Per-trade tail risk**

- `r[i] = pnl[i] / E[i-1]`, using equity immediately before the trade. Trades taken when `E[i-1] <= 0` are excluded from tail statistics and counted.
- `q` = the linearly interpolated empirical percentile of `r` at `(1 - alpha) * 100`, with default `alpha = 0.95`. For sorted returns, the zero-based position is `(N - 1) * (1 - alpha)`.
- **VaR per trade % = `-q * 100`. CVaR per trade % = `-mean(r[i] for r[i] <= q) * 100`.** Positive values represent losses; values are not clipped if the tail is positive. Changing `var_alpha` changes both the generic `var_per_trade_pct` / `cvar_per_trade_pct` fields and the `var_95_per_trade_pct` / `cvar_95_per_trade_pct` fields; the level used is reported in `var_alpha`.
- A small-sample warning is set when there are fewer than 100 trades or fewer than 100 valid returns.
- With central moments `m_k = mean((r[i] - mean(r)) ** k)`, skewness is the bias-corrected sample skew `sqrt(N * (N - 1)) / (N - 2) * m_3 / m_2 ** 1.5` (requires N ≥ 3). Pearson kurtosis = `m_4 / m_2 ** 2` (normal = 3; requires N ≥ 2), and excess kurtosis = Pearson kurtosis − 3. These moments are null for constant returns or insufficient data.

### Fees and time breakdowns

- **Gross vs net P&L.** Trade P&L from the parsers is net of commission, so gross P&L = net P&L + total |commission|. Fees as % of gross profit = total fees / gross P&L × 100 (shown only when gross P&L > 0).
- **By hour.** Trades are grouped by the hour of their close time exactly as recorded in the export, with no time-zone conversion. Date-only exports show "no times".
- **By weekday.** Trades are grouped by the calendar weekday of their close date.
- Each bucket reports trade count, net P&L, win rate (P&L > 0) and expectancy (mean P&L).
- **R-multiples** need each trade's initial risk (stop distance × size), which most broker exports don't include. R_i = net P&L_i / risk_i, computed only for trades with a positive recorded risk (explicit risk column, or |entry − stop| × qty × contract size). Reported: expectancy in R (mean), total R, average win and loss in R (breakevens excluded), largest win and loss in R, % of trades worse than −1R, and coverage (% of trades with risk). Trades without risk show n/a. If any trade is beyond ±20R, a warning says the export probably lacks a contract size, so risk is understated.
