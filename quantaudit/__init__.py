"""QuantAudit — Institutional Backtest Overfitting & Risk-Diagnostics Engine."""

from .parsers import Trade, load_trades, load_replay_json
from .overfitting import (
    compute_overfitting_metrics,
    probabilistic_sharpe_ratio,
    expected_max_sharpe,
    min_track_record_length,
)
from .pbo import compute_pbo_cpcv, compute_cpcv_stability
from .risk import (
    run_monte_carlo,
    run_slippage_sweep,
    compute_live_drift,
    estimate_optimal_block_size,
)
from .practical import compute_practical_metrics
from .regime import compute_regime_attribution
from .report import run_full_audit, render_html_dashboard
from .propfirm import DEFAULT_PROP_PRESETS, PROP_FIRM_PRESETS, active_prop_presets, simulate_prop_firm_days
from .verdicts import plain_english_verdicts
from .check_numbers import check_our_numbers
from .daily import compute_daily_ratios
from .frequency import infer_periods_per_year
from .moments import sample_moments
from .stability import compute_stability
from .significance import compute_significance, lo_adjusted_sharpe, clustered_mean_test
from .runs import runs_test
from .spa import spa_test
from .live_compare import compare_live_backtest
from .robustness import compute_robustness
from .rule_diff import compare_rule_sets
from .sample_sufficiency import compute_sample_sufficiency
from .time_concentration import compute_time_concentration
from .multi_version import compute_multi_version_analysis
from .cost_scenarios import COST_SCENARIOS, compute_cost_scenarios, compute_all_cost_scenarios
from .evidence import (
    DEFAULT_VERDICT_CONFIG,
    LEGACY_VERDICT_CONFIG,
    PROPOSED_VERDICT_CONFIG,
    SOME_EVIDENCE,
    VerdictConfig,
    classify_report_status,
    compute_evidence_breakdown,
)

__all__ = [
    "Trade",
    "load_trades",
    "load_replay_json",
    "compute_overfitting_metrics",
    "compute_pbo_cpcv",
    "compute_cpcv_stability",
    "probabilistic_sharpe_ratio",
    "expected_max_sharpe",
    "min_track_record_length",
    "run_monte_carlo",
    "run_slippage_sweep",
    "compute_live_drift",
    "estimate_optimal_block_size",
    "compute_regime_attribution",
    "compute_practical_metrics",
    "run_full_audit",
    "render_html_dashboard",
    "DEFAULT_PROP_PRESETS", "active_prop_presets",
    "PROP_FIRM_PRESETS",
    "simulate_prop_firm_days",
    "plain_english_verdicts",
    "check_our_numbers",
    "compute_daily_ratios",
    "infer_periods_per_year",
    "sample_moments",
    "compute_stability",
    "compute_significance",
    "lo_adjusted_sharpe",
    "clustered_mean_test",
    "runs_test",
    "spa_test",
    "compare_live_backtest",
    "compute_robustness",
    "compare_rule_sets",
    "compute_sample_sufficiency",
    "compute_time_concentration",
    "compute_multi_version_analysis",
    "COST_SCENARIOS",
    "compute_cost_scenarios",
    "compute_all_cost_scenarios",
    "DEFAULT_VERDICT_CONFIG",
    "LEGACY_VERDICT_CONFIG",
    "SOME_EVIDENCE",
    "PROPOSED_VERDICT_CONFIG",
    "VerdictConfig",
    "classify_report_status",
    "compute_evidence_breakdown",
]
