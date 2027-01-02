"""Audit orchestrator and interactive self-contained HTML tearsheet generator."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from .overfitting import compute_overfitting_metrics
from .parsers import Trade
from .practical import compute_practical_metrics
from .regime import compute_regime_attribution
from .risk import compute_live_drift, run_monte_carlo, run_slippage_sweep
from .propfirm import DEFAULT_PROP_PRESETS, PROP_FIRM_PRESETS, simulate_prop_firm_days
from .verdicts import plain_english_verdicts
from .check_numbers import check_our_numbers
from .stability import compute_stability
from .significance import compute_significance
from .runs import runs_test
from .live_compare import compare_live_backtest
from .spa import spa_test
from .pbo import compute_pbo_cpcv
from .robustness import compute_robustness
from .rule_diff import compare_rule_sets
from .sample_sufficiency import compute_sample_sufficiency
from .time_concentration import compute_time_concentration
from .multi_version import compute_multi_version_analysis
from .cost_scenarios import compute_all_cost_scenarios
from .evidence import DEFAULT_VERDICT_CONFIG, VerdictConfig, compute_evidence_breakdown


def run_full_audit(
    trades: List[Trade],
    strategy_name: str = "Strategy Audit",
    starting_cash: float = 100000.0,
    n_trials: int = 20,
    n_paths: int = 10000,
    profit_target_pct: float = 10.0,
    max_drawdown_pct: float = 10.0,
    daily_loss_limit_pct: float = 5.0,
    live_trades: Optional[List[Trade]] = None,
    trades_per_year: Optional[float] = None,
    trial_sharpe_variance: Optional[float] = None,
    prop_n_sims: int = 10000,
    prop_seed: int = 42,
    contract_size_known: Optional[bool] = None,
    strategy_versions=None,
    open_trade_dip_pct: float = 0.0,
    rule_sets=None,
    prop_presets=None,
    verdict_config: Optional[VerdictConfig] = None,
) -> dict:
    """Execute complete overfitting, Monte Carlo, slippage, and optional drift audit."""
    cfg = verdict_config or DEFAULT_VERDICT_CONFIG
    overfit = compute_overfitting_metrics(
        trades=trades,
        starting_cash=starting_cash,
        n_trials=n_trials,
        trades_per_year=trades_per_year,
        trial_sharpe_variance=trial_sharpe_variance,
        verdict_config=cfg,
    )
    mc = run_monte_carlo(
        trades=trades,
        starting_cash=starting_cash,
        n_paths=n_paths,
        profit_target_pct=profit_target_pct,
        max_drawdown_pct=max_drawdown_pct,
        daily_loss_limit_pct=daily_loss_limit_pct,
    )
    slip = run_slippage_sweep(trades=trades, starting_cash=starting_cash, trades_per_year=trades_per_year)
    regime_attr = compute_regime_attribution(trades=trades, starting_cash=starting_cash)

    # Regime / exit-reason breakdown
    by_reason: dict[str, dict] = {}
    for t in trades:
        key = t.exit_reason or "unspecified"
        entry = by_reason.setdefault(key, {"count": 0, "pnl": 0.0, "wins": 0})
        entry["count"] += 1
        entry["pnl"] = round(entry["pnl"] + t.pnl, 2)
        if t.pnl > 0:
            entry["wins"] += 1

    drift = (
        compute_live_drift(trades, live_trades, starting_cash=starting_cash)
        if live_trades
        else None
    )

    audit = {
        "strategy_name": strategy_name,
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "overfitting": overfit,
        "monte_carlo": mc,
        "slippage": slip,
        "exit_attribution": by_reason,
        "regime_attribution": regime_attr,
        "live_drift": drift,
        "practical": compute_practical_metrics(trades, starting_cash, daily_loss_limit_pct=daily_loss_limit_pct),
        "prop_firm_daily": {
            key: simulate_prop_firm_days(
                trades, starting_cash=starting_cash, preset=key,
                n_sims=prop_n_sims, seed=prop_seed,
                open_trade_dip_pct=open_trade_dip_pct,
            )
            for key in _select_prop_presets(prop_presets)
        },
        "check_numbers": check_our_numbers(
            trades, starting_cash=starting_cash, n_trials=n_trials,
            trades_per_year=trades_per_year, trial_sharpe_variance=trial_sharpe_variance,
            live_trades=live_trades,
        ),
        "stability": compute_stability(trades, starting_cash),
        "significance": compute_significance(trades, starting_cash, trades_per_year=trades_per_year),
        "runs_test": runs_test(trades),
        "live_comparison": (
            compare_live_backtest(trades, live_trades, starting_cash=starting_cash)
            if live_trades else None
        ),
        "robustness": compute_robustness(trades, starting_cash),
        "time_concentration": compute_time_concentration(trades, starting_cash),
        "sample_sufficiency": compute_sample_sufficiency(
            trades, starting_cash=starting_cash, n_trials=n_trials,
            trades_per_year=trades_per_year, trial_sharpe_variance=trial_sharpe_variance,
        ),
        "cost_scenarios": compute_all_cost_scenarios(
            trades, starting_cash=starting_cash, trades_per_year=trades_per_year,
        ),
        "rule_comparison": _default_rule_comparison(
            trades, starting_cash, prop_n_sims, prop_seed, open_trade_dip_pct, rule_sets),
        "trades": [t.to_dict() for t in trades],
    }
    if strategy_versions is not None:
        mv = compute_multi_version_analysis(strategy_versions)
        audit["multi_version"] = mv
        audit["pbo"] = mv["cscv_pbo"] if mv.get("status") == "OK" else compute_pbo_cpcv(strategy_versions)
        audit["spa"] = mv["spa"] if mv.get("status") == "OK" else spa_test(strategy_versions)
    if contract_size_known is not None:
        audit["contract_size_known"] = bool(contract_size_known)
    evidence = compute_evidence_breakdown(audit, config=cfg)
    audit["evidence"] = evidence
    overfit["some_evidence"] = evidence["some_evidence"]
    audit["report_status"] = evidence["report_status"]
    audit["one_line_summary"] = evidence["one_line_summary"]
    audit["verdicts"] = plain_english_verdicts(audit)
    return audit


def _select_prop_presets(prop_presets):
    if prop_presets is None:
        return list(DEFAULT_PROP_PRESETS)
    if prop_presets == "all":
        return list(PROP_FIRM_PRESETS.keys())
    selected = list(prop_presets)
    unknown = [k for k in selected if k not in PROP_FIRM_PRESETS]
    if unknown:
        raise ValueError(f"Unknown prop preset(s): {unknown}. Choose from {sorted(PROP_FIRM_PRESETS)}.")
    return selected


def _default_rule_comparison(trades, starting_cash, n_sims, seed, dip, rule_sets):
    """Compare two rule sets. Default: Apex legacy 50K evaluation (history entry) vs current Apex 50K EOD."""
    if rule_sets is not None:
        old, new = rule_sets
        labels = None
    else:
        hist = (PROP_FIRM_PRESETS.get("apex_eod_50k") or {}).get("history") or []
        if not hist:
            return {"status": "NA", "reason": "No confirmed historical rule set is stored for the default comparison."}
        old = {"preset": "apex_eod_50k", **hist[0]["changes"], "label": hist[0]["label"]}
        new = "apex_eod_50k"
    res = compare_rule_sets(trades, old, new, seed=seed, n_sims=n_sims,
                            starting_cash=starting_cash, open_trade_dip_pct=dip)
    if rule_sets is None and res.get("status") == "OK":
        res["comparison"] = "apex_legacy_50k_vs_apex_eod_50k"
        res["old"]["history_source_url"] = hist[0]["source_url"]
        res["old"]["history_notes"] = hist[0].get("notes", "")
        res["old"]["history_valid_from"] = hist[0].get("valid_from")
        res["old"]["history_valid_to"] = hist[0].get("valid_to")
        res["old"]["history_may_return_in_promotions"] = bool(hist[0].get("may_return_in_promotions", False))
    return res


def render_html_dashboard(
    audits: List[dict],
    output_path: str | Path,
) -> Path:
    """Render a self-contained, interactive institutional tearsheet & client-side CSV dropzone."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(audits)

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>QuantAudit — Backtest Overfitting & Prop-Firm Survival Engine (Free Beta)</title>
<style>
  :root {{
    --bg: #0b0f17;
    --panel: #121826;
    --panel-2: #182032;
    --border: #253047;
    --text: #e6edf7;
    --muted: #8b9bb4;
    --accent: #38bdf8;
    --green: #22c55e;
    --amber: #f59e0b;
    --red: #ef4444;
    --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    --sans: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", Roboto, sans-serif;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    background: var(--bg);
    color: var(--text);
    font-family: var(--sans);
    line-height: 1.5;
  }}
  .wrap {{ max-width: 1240px; margin: 0 auto; padding: 24px 20px 64px; }}
  header {{
    display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center;
    gap: 16px; border-bottom: 1px solid var(--border); padding-bottom: 18px; margin-bottom: 22px;
  }}
  .brand h1 {{ margin: 0; font-size: 22px; letter-spacing: -0.02em; }}
  .brand p {{ margin: 4px 0 0; color: var(--muted); font-size: 13px; }}
  .badge {{
    display: inline-block; padding: 3px 9px; border-radius: 999px; font-size: 11px;
    font-weight: 600; letter-spacing: 0.04em; text-transform: uppercase;
    background: rgba(56,189,248,0.14); color: var(--accent); border: 1px solid rgba(56,189,248,0.35);
    vertical-align: middle; margin-left: 8px;
  }}
  .controls {{
    display: flex; flex-wrap: wrap; gap: 10px; align-items: center;
  }}
  select, input[type="number"], button, .upload-btn {{
    background: var(--panel); color: var(--text); border: 1px solid var(--border);
    border-radius: 8px; padding: 8px 12px; font-size: 13px; font-family: inherit;
  }}
  .upload-btn {{
    cursor: pointer; border-color: var(--accent); color: var(--accent); font-weight: 600;
  }}
  .upload-btn:hover {{ background: rgba(56,189,248,0.1); }}
  .tuner {{
    display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
    gap: 12px; background: var(--panel); border: 1px solid var(--border);
    border-radius: 12px; padding: 14px 16px; margin-bottom: 20px;
  }}
  .tuner label {{ display: block; font-size: 11px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.05em; margin-bottom: 4px; }}
  .tuner input {{ width: 100%; font-family: var(--mono); }}
  .kpis {{
    display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
    gap: 12px; margin-bottom: 20px;
  }}
  .kpi {{
    background: var(--panel); border: 1px solid var(--border); border-radius: 12px; padding: 14px 16px;
  }}
  .kpi .lbl {{ font-size: 11px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.05em; }}
  .kpi .val {{ font-size: 24px; font-weight: 700; font-family: var(--mono); margin-top: 4px; }}
  .kpi .sub {{ font-size: 12px; color: var(--muted); margin-top: 3px; }}
  .verdict-low {{ color: var(--green); }}
  .verdict-mid {{ color: var(--amber); }}
  .verdict-high {{ color: var(--red); }}
  .grid-2 {{ display: grid; grid-template-columns: 1.2fr 1fr; gap: 16px; margin-bottom: 16px; }}
  @media (max-width: 900px) {{ .grid-2 {{ grid-template-columns: 1fr; }} }}
  .card {{
    background: var(--panel); border: 1px solid var(--border); border-radius: 12px; padding: 18px;
  }}
  .card h2 {{ margin: 0 0 4px; font-size: 15px; }}
  .card .hint {{ margin: 0 0 14px; font-size: 12px; color: var(--muted); }}
  svg.chart {{ width: 100%; height: 240px; display: block; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ text-align: right; padding: 8px 10px; border-bottom: 1px solid var(--border); font-family: var(--mono); }}
  th {{ color: var(--muted); font-weight: 600; font-size: 11px; text-transform: uppercase; }}
  th:first-child, td:first-child {{ text-align: left; font-family: var(--sans); }}
  .disclaimer {{
    margin-top: 26px; padding: 14px 16px; border-radius: 10px;
    background: rgba(245,158,11,0.08); border: 1px solid rgba(245,158,11,0.3);
    font-size: 12px; color: #cbd5e1;
  }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div class="brand">
      <h1>QuantAudit <span class="badge">Free Public Beta</span></h1>
      <p>Overfitting (PSR / DSR), Monte Carlo Prop-Firm Survival &amp; Slippage Diagnostics — 100% Client-Side</p>
    </div>
    <div class="controls">
      <select id="datasetSelect"></select>
      <label class="upload-btn">
        Upload CSV / JSON Log
        <input id="fileInput" type="file" accept=".csv,.json" hidden />
      </label>
    </div>
  </header>

  <section class="tuner">
    <div>
      <label>Strategy Trials Tested (N)</label>
      <input id="inTrials" type="number" min="1" max="5000" value="20" />
    </div>
    <div>
      <label>Prop Profit Target (%)</label>
      <input id="inTarget" type="number" step="0.5" min="1" max="100" value="10" />
    </div>
    <div>
      <label>Prop Max Drawdown (%)</label>
      <input id="inMaxDD" type="number" step="0.5" min="1" max="50" value="10" />
    </div>
    <div>
      <label>Daily Loss Limit (%)</label>
      <input id="inDaily" type="number" step="0.5" min="0.5" max="25" value="5" />
    </div>
    <div>
      <label>Starting Equity ($)</label>
      <input id="inCash" type="number" step="1000" min="1000" value="100000" />
    </div>
  </section>

  <section class="kpis" id="kpiRow"></section>

  <div class="grid-2">
    <div class="card">
      <h2>Monte Carlo Equity Fan (2,500 Live Paths)</h2>
      <p class="hint">5th, 25th, Median, 75th, and 95th percentile resampled trade trajectories vs. prop targets.</p>
      <svg id="fanChart" class="chart" viewBox="0 0 640 240"></svg>
    </div>
    <div class="card">
      <h2>Overfitting &amp; Walk-Forward Breakdown</h2>
      <p class="hint">Bailey &amp; L&oacute;pez de Prado statistical validity diagnostics.</p>
      <table id="overfitTable"></table>
    </div>
  </div>

  <div class="grid-2">
    <div class="card">
      <h2>Slippage &amp; Execution-Cost Stress Sweep</h2>
      <p class="hint">Added per-side execution slippage (bps) showing exact edge decay &amp; break-even threshold.</p>
      <table id="slipTable"></table>
    </div>
    <div class="card">
      <h2>Prop-Firm Survival &amp; Exit Attribution</h2>
      <p class="hint">Exact pass/fail odds under configured challenge limits plus exit-reason PnL mix.</p>
      <table id="propTable"></table>
    </div>
  </div>

  <div class="disclaimer">
    <strong>Compliance &amp; Research Notice:</strong> QuantAudit performs pure mathematical and statistical diagnostics strictly on historical trade logs supplied by the user. Uploaded files are processed locally in your browser and never stored on a server. Output does not constitute investment advice, trading signals, or regulated financial advice under the Monetary Authority of Singapore (MAS) Financial Advisers Act or any other jurisdiction.
  </div>
</div>

<script>
const PRELOADED = {payload};
let DATASETS = PRELOADED.slice();
let activeIdx = 0;

function erf(x) {{
  const s = x < 0 ? -1 : 1;
  x = Math.abs(x);
  const t = 1 / (1 + 0.3275911 * x);
  const y = 1 - (((((1.061405429*t - 1.453152027)*t) + 1.421413741)*t - 0.284496736)*t + 0.254829592)*t * Math.exp(-x*x);
  return s * y;
}}
function normCdf(x) {{ return 0.5 * (1 + erf(x / Math.SQRT2)); }}
function normPpf(p) {{
  p = Math.min(Math.max(p, 1e-12), 1 - 1e-12);
  const a=[-39.69683028665376,220.9460984245205,-275.9285104469687,138.357751867269,-30.66479806614716,2.506628277459239];
  const b=[-54.47609879822406,161.5858368580409,-155.6989798598866,66.80131188771972,-13.28068155288572];
  const c=[-0.007784894002430293,-0.3223964580411365,-2.400758277161838,-2.549732539343734,4.374664141464968,2.938163982698783];
  const d=[0.007784695709041462,0.3224671290700398,2.445134137142996,3.754408661907416];
  if (p < 0.02425) {{ const q=Math.sqrt(-2*Math.log(p)); return (((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5])/((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1); }}
  if (p <= 0.97575) {{ const q=p-0.5, r=q*q; return (((((a[0]*r+a[1])*r+a[2])*r+a[3])*r+a[4])*r+a[5])*q/(((((b[0]*r+b[1])*r+b[2])*r+b[3])*r+b[4])*r+1); }}
  const q=Math.sqrt(-2*Math.log(1-p)); return -(((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5])/((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1);
}}
function psr(sr, srStar, n, skew, kurt) {{
  if (n <= 2) return 0.5;
  const den = Math.max(1 - skew*sr + ((kurt - 1)/4)*sr*sr, 1e-9);
  return normCdf(((sr - srStar) * Math.sqrt(n - 1)) / Math.sqrt(den));
}}

function computeClientAudit(trades, cash, nTrials, targetPct, maxDDPct, dailyPct) {{
  const n = trades.length;
  const pnls = trades.map(t => Number(t.pnl || 0));
  const notionals = trades.map(t => Number(t.notional || cash * 0.1));
  let eq = cash, peak = cash, maxDD = 0;
  let accountDepleted = n > 0 && cash <= 0;
  if (accountDepleted) maxDD = 100;
  const rets = [];
  for (let i = 0; i < n; i++) {{
    const prev = Math.max(eq, 1);
    rets.push(pnls[i] / prev);
    eq += pnls[i];
    if (eq > peak) peak = eq;
    if (eq <= 0) accountDepleted = true;
    const dd = accountDepleted ? 100 : Math.min(100, ((peak - eq) / peak) * 100);
    if (dd > maxDD) maxDD = dd;
  }}
  const mean = rets.reduce((a,b)=>a+b,0)/Math.max(n,1);
  const variance = n > 1 ? rets.reduce((a,b)=>a+(b-mean)**2,0)/(n-1) : 0;
  const sd = Math.sqrt(variance);
  const sr = sd > 1e-12 ? mean / sd : 0;
  const srAnn = sr * Math.sqrt(252);
  let skew = 0, kurt = 3;
  if (n >= 4 && sd > 1e-12) {{
    skew = rets.reduce((a,b)=>a+((b-mean)/sd)**3,0)/n;
    kurt = rets.reduce((a,b)=>a+((b-mean)/sd)**4,0)/n;
  }}
  const psrVal = psr(sr, 0, n, skew, kurt) * 100;
  const srStdNull = Math.max(1 / Math.sqrt(Math.max(n, 2)), 0.08);
  const em = 0.5772156649;
  const sr0 = nTrials <= 1 ? 0 : srStdNull * ((1 - em) * normPpf(1 - 1/nTrials) + em * normPpf(1 - 1/(nTrials*Math.E)));
  const dsrVal = psr(sr, sr0, n, skew, kurt) * 100;
  const minTrl = sr > 1e-9 ? Math.ceil(1 + Math.max(1 - skew*sr + ((kurt-1)/4)*sr*sr, 1e-9) * ((1.6448536 / sr) ** 2)) : null;

  const wins = pnls.filter(x => x > 0);
  const losses = pnls.filter(x => x < 0);
  const grossW = wins.reduce((a,b)=>a+b,0);
  const grossL = Math.abs(losses.reduce((a,b)=>a+b,0));
  const pf = grossL > 1e-9 ? grossW / grossL : (grossW > 0 ? 99 : 0);
  const netPnl = pnls.reduce((a,b)=>a+b,0);

  // Walk-forward 60/40
  const split = Math.max(2, Math.floor(n * 0.6));
  const srOf = arr => {{
    if (arr.length < 2) return 0;
    const m = arr.reduce((a,b)=>a+b,0)/arr.length;
    const s = Math.sqrt(arr.reduce((a,b)=>a+(b-m)**2,0)/(arr.length-1));
    return s > 1e-12 ? m/s : 0;
  }};
  const isSr = srOf(rets.slice(0, split));
  const oosSr = srOf(rets.slice(split));
  const wfRet = Math.abs(isSr) > 1e-9 ? oosSr / isSr : 0;

  // Deterministic PRNG for 2,500 Monte Carlo paths
  let seed = 1337;
  const rand = () => {{ seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; }};
  const nPaths = 2500, horizon = Math.max(n, 60), tpd = 4;
  const stepRets = pnls.map(p => p / Math.max(cash, 1));
  let passed = 0, failDD = 0, failDaily = 0;
  const dds = [];
  const stride = Math.max(1, Math.floor(horizon / 40));
  const pts = [];
  for (let s = 0; s <= horizon; s += stride) pts.push(s);
  if (pts[pts.length - 1] !== horizon) pts.push(horizon);
  const buckets = pts.map(() => []);

  for (let p = 0; p < nPaths; p++) {{
    let cur = 1.0, pk = 1.0, pathMaxDD = 0, daySum = 0, status = 0; // 1=pass, 2=dd, 3=daily
    buckets[0].push(cash);
    let bIdx = 1;
    for (let h = 1; h <= horizon; h++) {{
      const r = stepRets[Math.floor(rand() * n)];
      cur += r;
      daySum += r;
      if (cur > pk) pk = cur;
      const dd = (pk - cur) / Math.max(pk, 1e-9);
      if (dd > pathMaxDD) pathMaxDD = dd;
      if (status === 0) {{
        if (dd >= maxDDPct / 100) status = 2;
        else if (h % tpd === 0 && daySum <= -(dailyPct / 100)) status = 3;
        else if (cur >= 1 + targetPct / 100) status = 1;
      }}
      if (h % tpd === 0) daySum = 0;
      if (bIdx < pts.length && h === pts[bIdx]) {{ buckets[bIdx].push(cur * cash); bIdx++; }}
    }}
    dds.push(pathMaxDD * 100);
    if (status === 1) passed++; else if (status === 2) failDD++; else if (status === 3) failDaily++;
  }}
  dds.sort((a,b)=>a-b);
  const pct = (arr, q) => arr[Math.min(arr.length - 1, Math.floor(arr.length * q))];
  const fan = {{ p5:[], p25:[], p50:[], p75:[], p95:[] }};
  buckets.forEach(b => {{
    b.sort((a,c)=>a-c);
    fan.p5.push(pct(b, 0.05)); fan.p25.push(pct(b, 0.25)); fan.p50.push(pct(b, 0.50));
    fan.p75.push(pct(b, 0.75)); fan.p95.push(pct(b, 0.95));
  }});

  // Slippage sweep
  const totalNotionalRT = notionals.reduce((a,b)=>a+b,0) * 2;
  const beBps = (totalNotionalRT > 0 && netPnl > 0) ? netPnl / (totalNotionalRT * 1e-4) : 0;
  const slipRows = [0, 2, 5, 10, 15, 20].map(bps => {{
    const adj = pnls.map((p, i) => p - notionals[i] * 2 * (bps / 10000));
    const sum = adj.reduce((a,b)=>a+b,0);
    const ar = adj.map(x => x / Math.max(cash, 1));
    const m = ar.reduce((a,b)=>a+b,0)/Math.max(n,1);
    const s = n > 1 ? Math.sqrt(ar.reduce((a,b)=>a+(b-m)**2,0)/(n-1)) : 0;
    return {{ bps, cost: netPnl - sum, net: sum, retPct: (sum / cash)*100, srAnn: s > 1e-12 ? (m/s)*Math.sqrt(252) : 0 }};
  }});

  let verdict = "HIGH OVERFIT RISK", vCls = "verdict-high", tierText = "";
  const laterOk = isSr > 0 && oosSr > 0 && wfRet >= 0.5;
  if (dsrVal >= 95 && n >= 30 && laterOk && sd > 1e-12) {{ verdict = "LOW OVERFIT RISK"; vCls = "verdict-low"; }}
  else if (dsrVal >= 80 && dsrVal < 95 && n >= 30 && laterOk && sd > 1e-12) {{
    verdict = "Some evidence, more trades needed"; vCls = "verdict-mid";
    let more;
    if (sr <= sr0 + 1e-9) {{
      more = "The current results do not allow a finite estimate of how many more trades are needed.";
    }} else {{
      const need = Math.max(Math.ceil(1 + Math.max(1 - skew*sr + ((kurt-1)/4)*sr*sr, 1e-9) * ((1.6448536 / (sr-sr0)) ** 2)) - n, 0);
      if (need === 0) more = "These results are close to 95% DSR; add more trades and reassess.";
      else if (need > 1000) more = "The current results suggest that a very large number of additional trades (more than 1,000) would be needed.";
      else {{
        const step = need < 10 ? 1 : (need < 100 ? 5 : 10);
        const approx = Math.floor(need / step + 0.5) * step;
        more = (approx === 1 ? "About 1 more trade is needed" : "About " + approx.toLocaleString("en-US") + " more trades are needed") + " to reach 95% DSR, if the observed results persist.";
      }}
    }}
    tierText = "DSR is " + dsrVal.toFixed(2) + "% assuming N=" + Math.max(1, Math.trunc(nTrials)) + " strategy versions tried, and the later trades met the requirements. " + more;
  }}
  else if (dsrVal >= 50) {{ verdict = "MODERATE / UNDER-SAMPLED"; vCls = "verdict-mid"; }}

  return {{
    n, netPnl, retPct: (netPnl/cash)*100, winRate: (wins.length/Math.max(n,1))*100,
    pf, maxDD, accountDepleted, sr, srAnn, skew, kurt, psrVal, dsrVal, sr0, minTrl,
    isSr, oosSr, wfRet, verdict, vCls, tierText,
    passProb: (passed/nPaths)*100, failDDProb: (failDD/nPaths)*100, failDailyProb: (failDaily/nPaths)*100,
    ddMed: pct(dds, 0.5), dd95: pct(dds, 0.95), dd99: pct(dds, 0.99),
    pts, fan, beBps, slipRows
  }};
}}

function drawFan(svg, res, cash, targetPct, maxDDPct) {{
  const W = 640, H = 240, padL = 56, padR = 16, padT = 14, padB = 26;
  const allVals = [...res.fan.p5, ...res.fan.p95, cash * (1 + targetPct/100), cash * (1 - maxDDPct/100)];
  const minV = Math.min(...allVals), maxV = Math.max(...allVals);
  const span = Math.max(maxV - minV, 1);
  const X = i => padL + (i / Math.max(res.pts.length - 1, 1)) * (W - padL - padR);
  const Y = v => padT + (1 - (v - minV) / span) * (H - padT - padB);
  const line = arr => arr.map((v, i) => `${{X(i).toFixed(1)}},${{Y(v).toFixed(1)}}`).join(" ");
  const poly = (hi, lo) => `${{line(hi)}} ${{lo.slice().reverse().map((v, i) => `${{X(lo.length - 1 - i).toFixed(1)}},${{Y(v).toFixed(1)}}`).join(" ")}}`;
  const yTarget = Y(cash * (1 + targetPct/100));
  const yDD = Y(cash * (1 - maxDDPct/100));

  svg.innerHTML = `
    <polygon points="${{poly(res.fan.p95, res.fan.p5)}}" fill="rgba(56,189,248,0.12)" />
    <polygon points="${{poly(res.fan.p75, res.fan.p25)}}" fill="rgba(56,189,248,0.22)" />
    <line x1="${{padL}}" y1="${{yTarget.toFixed(1)}}" x2="${{W-padR}}" y2="${{yTarget.toFixed(1)}}" stroke="#22c55e" stroke-dasharray="4 4" stroke-width="1.2" />
    <line x1="${{padL}}" y1="${{yDD.toFixed(1)}}" x2="${{W-padR}}" y2="${{yDD.toFixed(1)}}" stroke="#ef4444" stroke-dasharray="4 4" stroke-width="1.2" />
    <polyline points="${{line(res.fan.p50)}}" fill="none" stroke="#38bdf8" stroke-width="2.4" />
    <text x="${{padL+4}}" y="${{Math.max(14, yTarget-4).toFixed(1)}}" fill="#22c55e" font-size="10" font-family="monospace">+${{targetPct}}% Target</text>
    <text x="${{padL+4}}" y="${{Math.min(H-padB-4, yDD-4).toFixed(1)}}" fill="#ef4444" font-size="10" font-family="monospace">-${{maxDDPct}}% Max DD</text>
    <text x="6" y="${{padT+8}}" fill="#8b9bb4" font-size="10" font-family="monospace">$${{(maxV/1000).toFixed(1)}}k</text>
    <text x="6" y="${{H-padB}}" fill="#8b9bb4" font-size="10" font-family="monospace">$${{(minV/1000).toFixed(1)}}k</text>
    <text x="${{padL}}" y="${{H-6}}" fill="#8b9bb4" font-size="10" font-family="monospace">Trade 0</text>
    <text x="${{W-padR-58}}" y="${{H-6}}" fill="#8b9bb4" font-size="10" font-family="monospace">Trade ${{res.pts[res.pts.length-1]}}</text>
  `;
}}

function render() {{
  const ds = DATASETS[activeIdx];
  const cash = Number(document.getElementById("inCash").value) || 100000;
  const nTrials = Number(document.getElementById("inTrials").value) || 20;
  const targetPct = Number(document.getElementById("inTarget").value) || 10;
  const maxDDPct = Number(document.getElementById("inMaxDD").value) || 10;
  const dailyPct = Number(document.getElementById("inDaily").value) || 5;

  const r = computeClientAudit(ds.trades, cash, nTrials, targetPct, maxDDPct, dailyPct);

  document.getElementById("kpiRow").innerHTML = `
    <div class="kpi"><div class="lbl">Overfit Verdict</div><div class="val ${{r.vCls}}" style="font-size:16px;padding-top:4px;">${{r.verdict}}</div><div class="sub">${{r.n}} trades &middot; N=${{nTrials}} trials</div>${{r.tierText ? '<div class="sub">' + r.tierText + '</div>' : ''}}</div>
    <div class="kpi"><div class="lbl">Deflated Sharpe (DSR)</div><div class="val">${{r.dsrVal.toFixed(1)}}%</div><div class="sub">PSR: ${{r.psrVal.toFixed(1)}}% &middot; Ann. SR ${{r.srAnn.toFixed(2)}}</div></div>
    <div class="kpi"><div class="lbl">Prop-Firm Pass Odds</div><div class="val" style="color:${{r.passProb>=50?'#22c55e':'#f59e0b'}}">${{r.passProb.toFixed(1)}}%</div><div class="sub">Fail DD: ${{r.failDDProb.toFixed(1)}}% &middot; Daily: ${{r.failDailyProb.toFixed(1)}}%</div></div>
    <div class="kpi"><div class="lbl">95th Pct Max Drawdown</div><div class="val">-${{r.dd95.toFixed(2)}}%</div><div class="sub">Median: -${{r.ddMed.toFixed(2)}}% &middot; 99th: -${{r.dd99.toFixed(2)}}%</div></div>
    <div class="kpi"><div class="lbl">Slippage Break-Even</div><div class="val">${{r.beBps.toFixed(1)}} bps</div><div class="sub">Per side &middot; Net PnL $${{r.netPnl.toFixed(0)}}</div></div>
  `;

  drawFan(document.getElementById("fanChart"), r, cash, targetPct, maxDDPct);

  document.getElementById("overfitTable").innerHTML = `
    <tr><th>Metric</th><th>Value</th></tr>
    <tr><td>Maximum Drawdown</td><td>-${{r.maxDD.toFixed(2)}}%${{r.accountDepleted ? ' (account equity reached zero or below)' : ''}}</td></tr>
    <tr><td>Win Rate / Profit Factor</td><td>${{r.winRate.toFixed(1)}}% / ${{r.pf.toFixed(2)}}</td></tr>
    <tr><td>Return Skewness / Kurtosis</td><td>${{r.skew.toFixed(2)}} / ${{r.kurt.toFixed(2)}}</td></tr>
    <tr><td>Min Track Record Length (95%)</td><td>${{r.minTrl ? r.minTrl + " trades" : "Unachievable (SR <= 0)"}}</td></tr>
    <tr><td>In-Sample vs OOS Sharpe (per trade)</td><td>${{r.isSr.toFixed(3)}} &rarr; ${{r.oosSr.toFixed(3)}}</td></tr>
    <tr><td>Walk-Forward OOS Retention</td><td>${{(r.wfRet*100).toFixed(1)}}%</td></tr>
    <tr><td>Null Expected Max Sharpe (SR0)</td><td>${{r.sr0.toFixed(3)}}</td></tr>
  `;

  document.getElementById("slipTable").innerHTML = `
    <tr><th>Slippage / Side</th><th>Added Cost</th><th>Net PnL</th><th>Ann. Sharpe</th></tr>
    ${{r.slipRows.map(s => `<tr><td>+${{s.bps}} bps</td><td>-$${{s.cost.toFixed(0)}}</td><td style="color:${{s.net>=0?'#22c55e':'#ef4444'}}">$${{s.net.toFixed(0)}}</td><td>${{s.srAnn.toFixed(2)}}</td></tr>`).join("")}}
  `;

  const reasons = {{}};
  ds.trades.forEach(t => {{
    const k = t.exit_reason || "unspecified";
    if (!reasons[k]) reasons[k] = {{ n:0, pnl:0 }};
    reasons[k].n++; reasons[k].pnl += Number(t.pnl || 0);
  }});
  document.getElementById("propTable").innerHTML = `
    <tr><th>Exit Reason</th><th>Trades</th><th>Total PnL</th></tr>
    ${{Object.entries(reasons).sort((a,b)=>b[1].pnl-a[1].pnl).map(([k,v]) => `<tr><td>${{k}}</td><td>${{v.n}}</td><td style="color:${{v.pnl>=0?'#22c55e':'#ef4444'}}">$${{v.pnl.toFixed(2)}}</td></tr>`).join("")}}
  `;
}}

function populateSelect() {{
  const sel = document.getElementById("datasetSelect");
  sel.innerHTML = DATASETS.map((d, i) => `<option value="${{i}}">${{d.strategy_name}} (${{d.trades.length}} trades)</option>`).join("");
  sel.value = String(activeIdx);
}}

document.getElementById("datasetSelect").addEventListener("change", e => {{
  activeIdx = Number(e.target.value);
  const cash = DATASETS[activeIdx].overfitting?.starting_cash || 100000;
  document.getElementById("inCash").value = cash;
  render();
}});
["inTrials","inTarget","inMaxDD","inDaily","inCash"].forEach(id => {{
  document.getElementById(id).addEventListener("input", render);
}});

document.getElementById("fileInput").addEventListener("change", e => {{
  const file = e.target.files[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = ev => {{
    const text = ev.target.result;
    let trades = [];
    if (file.name.toLowerCase().endsWith(".json")) {{
      const parsed = JSON.parse(text);
      const arr = Array.isArray(parsed) ? parsed : (parsed.trades || []);
      trades = arr.map(t => ({{
        pnl: Number(t.pnl ?? t.pl ?? t.net_pnl ?? 0),
        notional: Number(t.notional || (Number(t.entry || t.entry_price || 0) * Math.abs(Number(t.qty || 1))) || 10000),
        exit_reason: t.exit_reason || t.reason || ""
      }}));
    }} else {{
      const lines = text.trim().split(/\\r?\\n/);
      const hdr = lines[0].split(",").map(s => s.trim().replace(/^"|"$/g,"").toLowerCase());
      for (let i = 1; i < lines.length; i++) {{
        const cols = lines[i].split(",").map(s => s.trim().replace(/^"|"$/g,""));
        const row = Object.fromEntries(hdr.map((h, idx) => [h, cols[idx]]));
        const pnl = parseFloat((row.pnl || row.pl || row["profit usd"] || row["net p&l usd"] || row.fifopnlrealized || "0").replace(/[$,]/g,""));
        if (!isNaN(pnl) && (row.type ? row.type.toLowerCase().includes("exit") : true)) {{
          const px = parseFloat((row.entry || row.entry_price || row["price usd"] || row.price || "0").replace(/[$,]/g,"")) || 0;
          const q = Math.abs(parseFloat(row.qty || row.quantity || row.contracts || row.shares || "1")) || 1;
          trades.push({{ pnl, notional: px > 0 ? px * q : 10000, exit_reason: row.exit_reason || row.signal || "" }});
        }}
      }}
    }}
    if (trades.length > 0) {{
      DATASETS.push({{ strategy_name: "Uploaded: " + file.name, trades, overfitting: {{ starting_cash: Number(document.getElementById("inCash").value) || 100000 }} }});
      activeIdx = DATASETS.length - 1;
      populateSelect();
      render();
    }}
  }};
  reader.readAsText(file);
}});

populateSelect();
render();
</script>
</body>
</html>
"""
    out.write_text(html, encoding="utf-8")
    return out
