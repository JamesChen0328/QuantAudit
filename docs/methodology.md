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
| `ftmo_2step_phase1` | $100,000 (rules are % of initial) | 10% in Phase 1, then 5% in Verification (checked 2027-01-02) | 5% of initial, fails | 10% static | 4 per phase | none | 60 trading days per phase (simulation horizon; no time limit) | https://ftmo.com/en/trading-objectives/ |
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

## Round 4 additions

### Robustness panel (`robustness.py`, `compute_robustness`)

"What would break this result?" describes how much the recorded net P&L depended on a few trades, on random subsets, and on calendar periods. It needs at least 10 trades; otherwise it returns n/a with a reason.

- **Best-k removal.** Trades are sorted by P&L, largest first. For k = 1, 3, 5 and k = round(0.10 n) the k largest trades are removed and the remaining trades, kept in their original order, give net P&L, per-trade Sharpe and profit factor. Per-trade Sharpe is mean / sample sd (ddof = 1) of r_i = pnl_i / equity_(i-1), with equity rebuilt from the starting cash over the remaining trades. Profit factor is gross profit / gross loss.
- **Smallest k that breaks the result.** The smallest k such that net P&L minus the sum of the k largest trades is <= 0, searched up to k = floor(0.20 n). If none is found the result is "none up to 20%". If net P&L is already <= 0, k = 0.
- **Worst-k removal.** The same table with the k smallest trades removed, for symmetry.
- **Random-drop bootstrap.** For drop fractions 10% and 20%, m = round(fraction x n) trades are removed uniformly at random without replacement, B = 2000 times, numpy `default_rng(42)`. Reported: the share of resamples with net P&L <= 0, the 5th percentile of the per-trade Sharpe, and the median net P&L. This is a subsampling check of sensitivity to which trades are included, not a confidence interval for a future result.
- **Calendar periods.** Trades are grouped by calendar year, or by calendar quarter when the span from the first to the last trade is under 2 years (730 days). Each period reports n, net P&L and per-trade Sharpe (using each trade's return on the full equity path). The share of periods with net P&L above zero is reported. n/a if any trade lacks a parseable date.
- **Concentration.** Top-5-trade share = sum of the 5 largest trade P&Ls / net P&L; top-day share = largest calendar-day P&L / net P&L. Reported only when net P&L > 0; shares can exceed 100% when losing trades offset the top winners.
- These are descriptive decompositions of the supplied trades. No citation is attached beyond the definitions above.

### Prop-rule time machine (`rule_diff.py`, `compare_rule_sets`)

`compare_rule_sets(trades, rules_old, rules_new, seed=42, n_sims=10000, ...)` compares two rule sets on the same simulated paths (common random numbers; Glasserman 2004, ch. 4). Each rule set is a preset name or a dict with an optional `preset` key plus overrides, or a preset's history entry.

- One draw matrix is generated with `default_rng(seed)` of shape (n_sims, max horizon of the two rule sets). Each rule set uses the first `max_days` columns of that matrix, so path s is the same sequence of source days under both rule sets. The day replay follows the same rules as `simulate_prop_firm_days` (day-level resampling, trades in order within a day, EOD or intraday trailing, optional lock, daily loss that fails or pauses, minimum days, consistency).
- Pass probability under each rule set, and the difference (new minus old) in percentage points.
- 95% interval for the difference from the paired 2x2 table (pass both, old pass/new fail, old fail/new pass, fail both): Newcombe (1998) method 10 for paired proportions, which combines the Wilson intervals of the two marginal proportions with an estimate of their correlation. A McNemar chi-square p-value with continuity correction is also reported.
- Flip shares: old pass and new fail, and old fail and new pass. Each flip is attributed to the rule that ended the path under the rule set where it did not pass (maximum overall loss, maximum daily loss, or the end of the horizon without reaching the target); the most common cause is reported.
- Deterministic replay: the supplied trading days are replayed once in recorded chronological order under each rule set, with no horizon cap. Reported: outcome under each, and, when the outcomes differ, the first trade at which the two replays' states differ, with its date, 1-based trade index, and the rule that ended one of them.
- Preset history: each preset in `PROP_FIRM_PRESETS` has a `history` list of `{valid_from, valid_to, changes, source_url, checked_date}`. Only changes confirmed on official pages are stored. `apex_eod_50k` carries the legacy 50K evaluation (profit goal $3,000, trailing threshold $2,500 on the highest live balance, no daily max drawdown, minimum seven trading days; no longer generally sold since March 1, 2026, but Apex may bring legacy accounts back in limited promotions, see https://apextraderfunding.com/legacy-products/). valid_to = 2026-03-01 marks the end of general sales, not the end of the legacy rules: existing legacy accounts keep them, and promotional accounts may still use them (may_return_in_promotions = true). Sources: https://apextraderfunding.com/help-center/legacy-evaluation-accounts/legacy-evaluation-rules/ , https://apextraderfunding.com/legacy-products/ , https://apextraderfunding.com/help-center/legacy-products/legacy-products-overview/ (checked 2026-12-31). The legacy start date is not stated, so `valid_from` is null. FTMO and Topstep histories are empty: Topstep's consistency page says the earlier consistency target was 50% with a buffer, versus 55% now, but no effective date was confirmed, and no FTMO change was confirmed. By default `run_full_audit` compares the Apex legacy 50K evaluation with the current Apex 50K EOD evaluation; pass `rule_sets=(old, new)` to compare others.

### Wiring and verdicts

`run_full_audit` adds `robustness` and `rule_comparison`. `check_our_numbers` adds `robustness_inputs` (net P&L, the five largest and five smallest trade P&Ls, the 10% k, the 20% search limit, and the panel tables) and `rule_comparison_inputs` (seed, n_sims, paired counts, interval, flip causes, actual-sequence replay). Verdict sections `robustness` and `rule_comparison` describe past trades and simulated replays only, and avoid the banned words.

## References (round 4)

- Newcombe, R. G. (1998). Improved confidence intervals for the difference between binomial proportions based on paired data. Statistics in Medicine 17, 2635-2650.
- McNemar, Q. (1947). Note on the sampling error of the difference between correlated proportions or percentages. Psychometrika 12, 153-157.
- Glasserman, P. (2004). Monte Carlo Methods in Financial Engineering. Springer, ch. 4 (variance reduction, common random numbers).
- Wilson, E. B. (1927). Probable inference, the law of succession, and statistical inference. JASA 22, 209-212.

## Round 5 additions

### Additional prop-firm presets (propfirm.py, rule_diff.py)

Five presets are added: tradeify_select_50k, fundednext_stellar_2step_100k, myfundedfutures_rapid_50k, takeprofittrader_classic_50k and lucidflex_50k. Their rules, sources checked on 2026-12-31, and unverified items are listed in docs/reference_numbers_v5.md.

- End-of-day trailing enforced during the day: trailing_basis = "eod_realtime" is an explicit name for the existing "eod" behaviour. The loss floor is updated only from the closing balance, and every closed trade is checked against the floor in force that day. breach_check separates enforcement timing from floor updates. Its default, "intraday", preserves existing behaviour; "eod" checks loss limits and passing only at the end of each day. This applies to evaluation and funded phases and to rule comparisons.
- Consistency: best_day_share_of_profit accepts any cap (40% or 50% in the new presets). strict: true now also applies during evaluation: the best day must be strictly below cap × total profit, as Take Profit Trader states. Without strict, equality is allowed.
- Sequential evaluation phases: additional_phases lists later phases. Each inherits the first phase's rules, applies its own overrides, and starts from the original account balance with a fresh horizon. The challenge passes only if every phase passes; phases reports each phase. Later phase k (k = 2, 3, …) uses seed + k. The rule comparison uses the same phase seeds for its bootstrap. Its deterministic replay of the actual log continues into the next phase on the following recorded day. Both FTMO and FundedNext simulate two phases. Since 2027-01-02, ftmo_2step_phase1 (key kept for compatibility) is labelled "FTMO 2-Step (Phases 1 and 2)": the Challenge has a 10% target and Verification a 5% target. Verification inherits the 5% daily loss limit, the 10% static maximum loss limit and 4 minimum trading days (https://ftmo.com/en/trading-objectives/, checked 2027-01-02). For both firms, each evaluation phase starts at the original account balance and has its own horizon of 60 trading days, up to 120 trading days in total, followed by up to 60 funded trading days. Median days to pass adds the days of both phases. Overriding the preset's max_days changes the inherited horizon of both evaluation phases.
- Rules not modelled or unconfirmed: every preset and every simulation result has not_modelled, a list of {status, scope, text, source_url, source_urls}. status is not_modelled, unconfirmed or approximated; scope is evaluation, funded, legacy or all. The older unverified lists remain for compatibility.
- Withdrawal limits: a funded phase may define withdrawal = {minimum, retain, profit_share}. The amount available is profit − retain, capped at profit_share × profit when a share is given. The first payout requires that amount to be at least minimum. Funded min_trading_days adds a minimum number of funded trading days.

run_full_audit simulates these presets along with the original three.

## Conventions

Numbers can differ between QuantAudit and other tools even when both are implemented correctly, because the tools use different statistical conventions. The seven differences below are conventions, not errors.

| Metric | QuantAudit convention | Common alternative | Why the numbers differ |
|---|---|---|---|
| Kurtosis and skewness (`moments.py`) | Pearson (non-excess) kurtosis \(m_4/m_2^2\), where a normal distribution has kurtosis 3. Skewness is the bias-corrected sample skew \(G_1\). Excess kurtosis is also reported separately as Pearson kurtosis minus 3. | Fisher excess kurtosis, where a normal distribution has kurtosis 0 (`scipy.stats.kurtosis` default), and the bias-corrected sample kurtosis used by pandas `Series.kurt()`. Some tools also use uncorrected skewness. | Subtracting 3 shifts the value; using \(n-1\)-based or bias-corrected estimators changes it further on small samples. PSR, DSR and MinTRL require Pearson kurtosis, so that is the value passed to them. |
| VaR and CVaR (`practical.py`) | Historical: VaR is the negative of the linearly interpolated empirical quantile (default 5%). CVaR is the negative mean of returns at or below that quantile. | Parametric Gaussian VaR, \(-\left(\mu + z_{1-\alpha}\sigma\right)\), and a CVaR computed from the Gaussian cutoff or from the normal distribution, as in QuantStats defaults. | Historical values reflect the actual observed tail, including skew and fat tails. Parametric values depend only on the mean and standard deviation and assume a normal shape. Reported values are positive for losses and can be negative if even the lower tail is positive. |
| Lo (2002) adjusted Sharpe (`significance.py`) | Uses autocorrelations up to \(K=\min(\min(10,\lfloor n/4\rfloor), q-1)\), treating later autocorrelations as zero. | Lo's full formula sums all lags from 1 to \(q-1\) (for example, 251 lags for daily returns). | Short logs give very noisy high-lag autocorrelation estimates. Truncation reduces that noise but drops any genuine dependence beyond lag 10. The result matches Lo's formula when the same truncated lags are used. |
| Two-sample KS p-value (`live_compare.py`) | Asymptotic Kolmogorov distribution with Stephens' correction: \(\lambda=(\sqrt{n_e}+0.12+0.11/\sqrt{n_e})D\), \(n_e=n_1n_2/(n_1+n_2)\). | Exact permutation p-value (`scipy.stats.ks_2samp(method="exact")`), or the uncorrected asymptotic p-value using \(\sqrt{n_e}D\). | The exact test enumerates discrete arrangements of the combined sample. The approximation is close for moderate and large continuous samples; it can differ noticeably for small samples or samples with many tied values. The statistic \(D\) itself is the same. |
| Profit factor with no losing trades | `overfitting.profit_factor` returns the numeric sentinel 99.0 when gross profit is positive and gross loss is zero, and 0.0 when both are zero. `practical.trade_stats.profit_factor` returns null, with display "no losses" or "n/a". | Infinity, or a missing value (null). | Dividing by zero gross loss is undefined. The two QuantAudit fields retain their existing output formats; consumers should show the undetermined profit factor consistently and not interpret 99 as a measured ratio. |
| Live comparison return basis | Two comparisons exist side by side. `risk.compute_live_drift` uses \(\pi_i/E_0\) (fixed starting cash) and a two-sample z-score. `live_compare.compare_live_backtest` uses \(\pi_i/E_{i-1}\) (equity before each trade) and Welch's t-test. | Always using one basis, either fixed starting capital or compounding current equity. Both tests can use normal or Student t reference distributions. | After gains or losses, current equity differs from starting equity, so each percentage return differs. The z-score and Welch statistic are usually close; their p-values differ mainly for small samples because Welch's test uses Student t degrees of freedom. |
| Sortino downside deviation (`overfitting.py`, `daily.py`) | \(DD=\sqrt{\frac1n\sum_{i=1}^n\min(r_i,0)^2}\): minimum acceptable return 0, averaged over all observations. This agrees with QuantStats Sortino. | Compute the deviation using only losing observations, \(\sqrt{\frac1{n_-}\sum_{r_i<0}r_i^2}\), or divide by \(n-1\) or \(n_- - 1\). | Dividing by fewer observations generally increases downside deviation and lowers Sortino. Using only losing trades also ignores how often the strategy lost relative to the whole log. |

Sharpe ratios use the sample standard deviation (ddof = 1). Per-trade ratios are annualised with the inferred, overridden or fallback trades per year \(k\); daily ratios use 252 days; CAGR uses 365.25 calendar days per year. Tools that use population standard deviation (ddof = 0), 252 for every trade-level series, 365 calendar days, or zero-filled non-trading days will report different annualised values.

## Corrections of 2 January 2027

### Newcombe paired interval

`rule_diff.newcombe_paired_ci(a, b, c, d)` gives the 95% interval for \(p_{new}-p_{old}\), where \(a\) = pass both, \(b\) = old pass and new fail, \(c\) = old fail and new pass, and \(d\) = fail both. With Wilson intervals \([l_{old},u_{old}]\) and \([l_{new},u_{new}]\):

$$ L = (p_{new}-p_{old}) - \sqrt{(p_{new}-l_{new})^2 - 2\phi(p_{new}-l_{new})(u_{old}-p_{old}) + (u_{old}-p_{old})^2} $$

$$ U = (p_{new}-p_{old}) + \sqrt{(u_{new}-p_{new})^2 - 2\phi(u_{new}-p_{new})(p_{old}-l_{old}) + (p_{old}-l_{old})^2} $$

For \(\phi\), the numerator is \(A=ad-bc\); when \(A>0\), Newcombe's method 10 replaces it by \(\max(A-n/2,0)\). The denominator is \(\sqrt{(a+c)(b+d)(a+b)(c+d)}\), and \(\phi=0\) if that denominator is zero. Previously the half-widths were paired for the opposite difference, and a small positive \(A\) (up to \(n/2\)) was left uncorrected.

### Undefined Sortino

If the per-trade downside deviation is zero (\(\le 10^{-12}\)), `overfitting.sortino_annualized` is null instead of 0.0. This covers logs with only winning trades, a single winning trade, and logs with only zero P&L. It matches `daily.sortino_daily`. A `sortino` verdict explains that the value is undefined. Other metrics and the overfit verdict are unaffected.

### Depleted account equity

If starting equity or the equity after any closed trade is at or below zero, `overfitting.account_depleted` and `practical.drawdown.account_depleted` are true. The flag stays true even if later recorded trades bring equity back above zero. When depleted, `max_drawdown_pct` in both places is 100.0, so it remains numeric. Otherwise the drawdown calculation is unchanged and the flag is false.

For a depleted account, `overfitting.return_to_drawdown` and `practical.drawdown.calmar_ratio` are null, because returns after equity reaches zero are not meaningful; `calmar_note` gives the reason. Depletion does not change `overfitting.verdict`, which still uses the same DSR, trade-count, walk-forward and CPCV criteria, because a balance of zero or below is not by itself evidence of overfitting and may result from entering a starting balance that is too small. A separate `account_depletion` verdict reports that the balance reached zero or below and suggests checking the starting balance entered. Dollar equity, net P&L and total return still show the full recorded amounts. Daily Sharpe and Sortino remain unavailable when equity reaches zero or below. An empty log still returns the existing empty-input result without these fields.


---

## Evidence Breakdown, Trade Minimums & Extended Diagnostics

### Trade minimums and report status (`overfitting.py`, `evidence.py`)

`classify_report_status(n_trades)` assigns every audit one of four explicit states before statistical verdicts are shown:

- **`NO_REPORT` (`n < 5`):** No statistical report is generated; the summary states how many additional trades (`5 - n`) are needed. `psr_pct` and `dsr_pct` are `null` (`n/a`).
- **`DESCRIPTIVE_ONLY` (`5 <= n < 10`):** Descriptive P&L and trade statistics are shown, but `psr_pct` and `dsr_pct` remain `null` (`n/a`) because higher-moment Sharpe tests are unreliable below 10 trades.
- **`PROVISIONAL` (`10 <= n < 30`):** PSR and DSR are computed when return variance is non-zero (`std > 1e-12`), while the verdict remains `INSUFFICIENT DATA` until at least 30 trades are available.
- **`FULL` (`n >= 30`):** Full statistical audit and overfit-risk verdict.

Whenever return variance is zero (`std <= 1e-12`), `psr_pct` and `dsr_pct` are `null` regardless of trade count. Every DSR output carries `dsr_trials_note` (`"assuming N=<k> strategy versions tried"`) so the multiple-testing assumption is always visible beside the number.

### Evidence breakdown & verdict config switch (`evidence.py`)

`compute_evidence_breakdown()` aggregates the audit into **7 non-overlapping check groups** so correlated tests are never double-counted:
1. `return_significance` (groups DSR, PSR, and month-clustered t-test under one significance check)
2. `sample_sufficiency` (trade count vs minimum and deflated MinTRL)
3. `walk_forward` (chronological OOS Sharpe retention)
4. `cross_validation` (purged CPCV negative-OOS split share)
5. `stability_drift` (older-vs-newer half Sharpe change and CUSUM drift)
6. `concentration` (top-trade removal and time-concentration permutation check)
7. `cost_survival` (break-even slippage in bps per side)

The walk-forward check uses the first 60% and last 40% of trades; the stability check compares older and newer halves by distinct dates. Their summary wording names the relevant split.

The breakdown reports open coverage (`"based on X of 7 checks"`), counts of `supports` / `weakens` / `cannot_assess`, `what_would_change_state`, a `one_line_summary` generated directly from the evidence state (using `"Inconclusive"` for mixed evidence), and `verdict_confidence` grounded in `validation/verdict_validation_results.json`.

### Default verdict rules (adopted 2027-01-02)

`DEFAULT_VERDICT_CONFIG` (`default_95_80`) is active by default. After applying the trade-count and unavailable-DSR rules:
- `LOW OVERFIT RISK`: at least 30 trades, DSR >= 95%, and the later-trade and split requirements below.
- `Some evidence, more trades needed`: at least 30 trades, 80% <= DSR < 95%, and the same later-trade and split requirements.
- Otherwise `MODERATE / UNDER-SAMPLED` if DSR >= 50%, and `HIGH OVERFIT RISK` if DSR < 50%.

Later-trade and split requirements: the first 60% and last 40% of trades both have positive per-trade Sharpe, later/earlier Sharpe >= 50%, and CPCV negative-split share <= 25% (or CPCV is unavailable). Failing these requirements places a log with DSR >= 50% in `MODERATE / UNDER-SAMPLED`.

The intermediate tier reports the approximate additional trades to reach MinTRL at 95% against the deflated benchmark, `sample_sufficiency.vs_deflated`, alongside the assumed number of strategy versions. Infinite estimates and estimates above 1,000 additional trades use fallback wording. Its return-significance check is `weakens` relative to the top 95% threshold, and its verdict confidence level is `low`. The overall verdict, evidence breakdown and one-line summary use the same classification.

`LEGACY_VERDICT_CONFIG` (`current_80_50`) retains the previous default: top verdict at DSR >= 80%, without the additional positive-OOS requirement and without the intermediate tier. `PROPOSED_VERDICT_CONFIG` (`proposed_90_95`) retains the 95% three-category rules evaluated in the study. Pass either option as `verdict_config`. Exact keys and wording are in `docs/verdict_tier_spec.md`; study results are in `docs/validation_study.md`.

### Sample sufficiency — MinTRL (`sample_sufficiency.py`)

`compute_sample_sufficiency()` computes Bailey & Lopez de Prado's Minimum Track Record Length at 95% confidence (`alpha = 0.05`) against two benchmarks:
- **`vs_zero`:** benchmark per-trade Sharpe `0.0`.
- **`vs_deflated`:** benchmark equal to the expected maximum Sharpe under `N` trials (`expected_max_sharpe`).

For each benchmark, it reports `mintrl_trades`, `trades_needed`, and estimated `calendar_days_needed` / `years_needed` at the log's observed trade cadence. When observed per-trade Sharpe does not exceed the benchmark, `is_infinite = True` and `mintrl_trades = null`.

### Time concentration (`time_concentration.py`)

`compute_time_concentration()` measures the share of net P&L coming from the best 3 calendar months (when `>= 4` months exist) and best calendar quarter (when `>= 2` quarters exist). Because even i.i.d. trades naturally cluster in top periods, each share is compared against a seeded permutation baseline (`n_perms = 1000`, `seed = 42`) that randomly permutes trade P&Ls across periods while preserving the exact trade count per period. A period is flagged as `unusual` only when `p_value <= 0.05` and the observed share is `>= 50%`. Logs with `net_pnl <= 0` or insufficient calendar span return `status = "NA"`.

### Multi-version analysis (`multi_version.py`)

`compute_multi_version_analysis(returns_matrix)` operates on a `T x k` matrix of period returns across `k >= 2` strategy versions (returning `status = "NA"` for `k < 2` so pseudo-PBO is never fabricated for a single trade log). It reuses `compute_pbo_cpcv()` and `spa_test()`, exposing CSCV PBO, in-sample to out-of-sample degradation slope/intercept, probability of OOS loss (`Sharpe < 0` and `mean < 0`), and robust sensitivity statistics that avoid coefficient of variation (which blows up near zero mean): share of versions with positive Sharpe/mean, Sharpe quartiles and IQR, and chronological half-split Spearman rank correlation plus the second-half rank of the first-half leader.

### Editable cost scenarios by asset class (`cost_scenarios.py`)

`compute_all_cost_scenarios()` and `compute_cost_scenarios()` evaluate `low`, `typical`, and `high` all-in per-side basis-point assumptions across four asset classes (`futures`, `fx_majors`, `large_cap_stocks`, `crypto`) with public reference sources and editable overrides. To avoid double-counting fees already recorded in `Trade.commission`, the engine computes `observed_bps_per_side` from the log's recorded commissions and applies only the incremental `max(0, scenario_bps - observed_bps)` per side.

### Additional plain-English diagnostics

- **Stability (`stability.py`):** `halves` retains `sharpe_change_pct` as data and adds `change_test`, `change_p_value` and `change_detectable`, using the existing two-sided Welch test comparing mean per-trade returns in the older and newer halves. When p < 0.05, `plain_summary` states the detected change, omitting the percentage whenever the older half's Sharpe is <= 0. When p >= 0.05 or the test is undefined, a Sharpe change of at least 30% in absolute value from a positive older Sharpe is described with the caveat `but the difference could be chance.` (for example `Newer half about 70% weaker, but the difference could be chance.`). If the older Sharpe is <= 0 and both Sharpe values are defined and differ by at least 0.1, the headline lists both values with the same caveat and no percentage. Otherwise it is exactly `No clear change between the older and newer halves.` A non-detectable difference does not show that the halves are stable. The one-line summary separately names the 60/40 walk-forward check, which applies fixed requirements rather than a significance test. See `docs/stability_headline_spec.md`.
- **Profit concentration on losing logs (`robustness.py`):** When `net_pnl <= 0`, `smallest_k_best_removed_net_le_zero` returns `status = "NO_NET_PROFIT"` and `headline = "No net profit to remove"`.
- **Prop-firm unresolved share (`verdicts.py`):** Prop-firm verdict `value` objects expose `unresolved_pct` alongside pass and fail probabilities.
