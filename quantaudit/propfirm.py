"""Day-level prop-firm challenge Monte Carlo (statistical simulation of past trades).

The unit of resampling is a trading DAY: whole days (with their closed trades in
order) are drawn with replacement from the supplied log. Each simulated day is
replayed trade by trade against the firm's rules. Presets are user-editable
parameters that describe published rule sets; they are not recommendations.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional

import numpy as np

from .daily import daily_pnl_series
from .practical import _parse_date

Z95 = 1.959963984540054

RULE_LABELS = {
    "max_overall_loss": "maximum overall loss",
    "max_daily_loss": "maximum daily loss",
    "time_limit": "time limit",
}

# ---------------------------------------------------------------------------
# Presets. Sources checked 2026-12-31 (UTC+8). Values marked "unverified" could
# not be confirmed on the official page. All presets are user-editable.
# ---------------------------------------------------------------------------
PROP_FIRM_PRESETS: Dict[str, dict] = {
    # FTMO 2-Step, Challenge and Verification (Phases 1 and 2). Source: https://ftmo.com/en/trading-objectives/
    # The key ftmo_2step_phase1 is kept for compatibility.
    # Verification checked 2027-01-02: profit target 5%, same loss limits and 4 minimum trading days.
    # Checked 2026-12-31. Profit target 10%, max daily loss 5% of initial capital
    # (from the balance at 00:00 CE(S)T), max loss 10% static, minimum 4 trading days.
    # No time limit is stated on that page for the 2-Step (treated as none).
    "ftmo_2step_phase1": {
        "firm": "FTMO",
        "label": "FTMO 2-Step (Phases 1 and 2)",
        "account_size": 100000.0,
        "profit_target": 10000.0,
        "max_daily_loss": 5000.0,
        "daily_loss_fails": True,
        "max_overall_loss": 10000.0,
        "drawdown_mode": "static",
        "trailing_basis": "eod",
        "trailing_lock_level": None,
        "min_trading_days": 4,
        "consistency": None,
        "max_days": 60,
        "source_url": "https://ftmo.com/en/trading-objectives/",
        "checked_date": "2026-12-31",
        "history": [],
        "unverified": ["max_days: no time limit stated for the 2-Step; 60 trading days is a simulation horizon, not a firm rule"],
        "notes": "Swing accounts bought on/after 17/12/26 in selected countries: daily loss 3% and Verification target 6% (not modelled by default).",
        "phase_label": "Phase 1 (Challenge)",
        "additional_phases": [
            {
                "phase_label": "Phase 2 (Verification)",
                "profit_target": 5000.0,
                "min_trading_days": 4,
                "source_url": "https://ftmo.com/en/trading-objectives/",
                "checked_date": "2027-01-02",
            }
        ],
        # First payout on the FTMO Account (2-Step). Source: https://ftmo.com/en/faq/how-do-i-withdraw-my-profits/
        # and https://ftmo.com/en/trading-objectives/ (2-Step FTMO Account: daily loss 5%, max loss 10% static).
        # Checked 2026-12-31. Reward can be claimed on the 14th day or later after the first trade on the account.
        "funded": {
            "label": "FTMO Account (2-Step)",
            "start_balance": "account_size",
            "max_daily_loss": 5000.0,
            "daily_loss_fails": True,
            "max_overall_loss": 10000.0,
            "drawdown_mode": "static",
            "trailing_basis": "eod",
            "trailing_lock_level": None,
            "min_calendar_days_after_first_trade": 14,
            "min_profitable_days": 0,
            "profitable_day_min": 0.0,
            "min_profit": 20.0,
            "consistency": None,
            "max_days": 60,
            "source_urls": ["https://ftmo.com/en/faq/how-do-i-withdraw-my-profits/", "https://ftmo.com/en/trading-objectives/"],
            "checked_date": "2026-12-31",
            "unverified": [
                "min_profit: $20 is the minimum for bank wire / card withdrawals ($50 crypto); no other minimum profit stated",
                "14 days are calendar days; converted with the log's average calendar days per trading day",
            ],
        },
    },
    # Topstep Trading Combine 50K. Source: https://help.topstep.com/en/articles/8284197-trading-combine-parameters
    # Checked 2026-12-31. Target $3,000; Maximum Loss Limit $2,000 trailing on end-of-day
    # balance, locks permanently once it reaches the starting balance; consistency: best
    # day must stay below 55% of the profit target, otherwise the target increases;
    # minimum 2 trading days; no time limit. Daily Loss Limit $1,000 is optional and is
    # not a rule violation (pauses the day), so it is off by default.
    "topstep_combine_50k": {
        "firm": "Topstep",
        "label": "Topstep Trading Combine 50K",
        "account_size": 50000.0,
        "profit_target": 3000.0,
        "max_daily_loss": None,
        "daily_loss_fails": False,
        "optional_daily_loss_limit": 1000.0,
        "max_overall_loss": 2000.0,
        "drawdown_mode": "trailing",
        "trailing_basis": "eod",
        "trailing_lock_level": 50000.0,
        "min_trading_days": 2,
        "consistency": {"type": "best_day_vs_target", "cap": 0.55},
        "max_days": 60,
        "source_url": "https://help.topstep.com/en/articles/8284197-trading-combine-parameters",
        "checked_date": "2026-12-31",
        "history": [],
        "unverified": ["max_days: no time limit; 60 trading days is a simulation horizon, not a firm rule"],
        "notes": "Optional Daily Loss Limit $1,000 can be enabled by setting max_daily_loss=1000 (pauses the day, does not fail).",
        # First payout on the Express Funded Account, Standard path. Sources:
        # https://help.topstep.com/en/articles/8284233-topstep-payout-policy
        # https://help.topstep.com/en/articles/8284204-what-is-the-maximum-loss-limit
        # Checked 2026-12-31. XFA balance starts at $0; MLL starts at -$2,000 (50K), trails the
        # end-of-day balance and locks at $0. Standard path: 5 winning days of $150+ net P&L;
        # minimum payout $125; first payout has no extra profit requirement.
        "funded": {
            "label": "Topstep Express Funded Account 50K (Standard path)",
            "start_balance": 0.0,
            "max_daily_loss": None,
            "daily_loss_fails": False,
            "max_overall_loss": 2000.0,
            "drawdown_mode": "trailing",
            "trailing_basis": "eod",
            "trailing_lock_level": 0.0,
            "min_calendar_days_after_first_trade": 0,
            "min_profitable_days": 5,
            "profitable_day_min": 150.0,
            "min_profit": 125.0,
            "consistency": None,
            "max_days": 60,
            "source_urls": ["https://help.topstep.com/en/articles/8284233-topstep-payout-policy",
                            "https://help.topstep.com/en/articles/8284204-what-is-the-maximum-loss-limit"],
            "checked_date": "2026-12-31",
            "unverified": ["max_days: no time limit stated; 60 trading days is a simulation horizon"],
        },
    },
    # Apex Trader Funding 50K EOD Evaluation. Sources:
    # https://apextraderfunding.com/help-center/eod-trailing-drawdown-accounts/eod-evaluations/
    # https://apextraderfunding.com/help-center/eod-trailing-drawdown-accounts/eod-drawdown-explained/
    # Checked 2026-12-31. Target $3,000; EOD trailing drawdown $2,000; DLL $1,000 pauses
    # the day but does not fail; no minimum trading days; no consistency in evaluation;
    # 30 calendar days access. Lock level depends on platform: Rithmic/Wealthcharts
    # evaluations stop trailing at the profit-target balance ($53,000); Tradovate
    # evaluations trail indefinitely. Default here: no lock (Tradovate).
    "apex_eod_50k": {
        "firm": "Apex",
        "label": "Apex 50K EOD Evaluation",
        "account_size": 50000.0,
        "profit_target": 3000.0,
        "max_daily_loss": 1000.0,
        "daily_loss_fails": False,
        "max_overall_loss": 2000.0,
        "drawdown_mode": "trailing",
        "trailing_basis": "eod",
        "trailing_lock_level": None,
        "min_trading_days": 1,
        "consistency": None,
        "max_days": 21,
        "source_url": "https://apextraderfunding.com/help-center/eod-trailing-drawdown-accounts/eod-evaluations/",
        "checked_date": "2026-12-31",
        "unverified": [
            "max_days: 30 calendar days of access approximated as 21 trading days",
            "trailing_lock_level: platform dependent (Rithmic/Wealthcharts lock at $53,000; Tradovate no lock); default none",
        ],
        "history": [
            {
                "label": "Apex legacy 50K evaluation (Full)",
                "valid_from": None,
                "valid_to": "2026-03-01",
                "may_return_in_promotions": True,
                "changes": {
                    "profit_target": 3000.0,
                    "max_overall_loss": 2500.0,
                    "drawdown_mode": "trailing",
                    "trailing_basis": "intraday",
                    "trailing_lock_level": None,
                    "max_daily_loss": None,
                    "min_trading_days": 7,
                },
                "source_url": "https://apextraderfunding.com/help-center/legacy-evaluation-accounts/legacy-evaluation-rules/",
                "source_urls": [
                    "https://apextraderfunding.com/help-center/legacy-evaluation-accounts/legacy-evaluation-rules/",
                    "https://apextraderfunding.com/legacy-products/",
                    "https://apextraderfunding.com/help-center/legacy-products/legacy-products-overview/",
                ],
                "checked_date": "2026-12-31",
                "notes": (
                    "Official legacy pages: 50K Full legacy evaluation profit goal $3,000, trailing threshold $2,500 "
                    "based on the highest live balance during trades (intraday), no daily max drawdown, minimum seven "
                    "trading days. Legacy products are no longer generally sold since March 1, 2026, but Apex may bring "
                    "legacy accounts back in limited promotions. valid_to marks the end of general sales; legacy "
                    "rules still apply to existing legacy accounts and to accounts bought during promotions. valid_from is "
                    "unknown. The intraday threshold is approximated from closed-trade balances unless open_trade_dip_pct "
                    "is set. Tradovate legacy evaluations trail indefinitely (no lock); Rithmic/Wealthcharts legacy "
                    "evaluations stop trailing when the threshold reaches the profit target."
                ),
                "unverified": ["valid_from: start date of the legacy rules not stated on the pages checked"],
            }
        ],
        "notes": "Intraday variant (real-time trailing, no DLL): https://apextraderfunding.com/help-center/evaluation-accounts-ea/intraday-trailing-drawdown-evaluations/",
        # First payout on the EOD Performance Account 50K. Sources:
        # https://apextraderfunding.com/help-center/additional-helpful-items/eod-payouts/
        # https://apextraderfunding.com/help-center/eod-trailing-drawdown-accounts/eod-performance-accounts-pa/
        # https://apextraderfunding.com/help-center/eod-trailing-drawdown-accounts/eod-drawdown-explained/
        # Checked 2026-12-31. 5 trading days with >= $250 net profit each; 50% consistency
        # (no single day >= 50% of profit since last payout); minimum balance to request $52,600;
        # EOD trailing drawdown $2,000, which on a PA stops at starting balance + $100 ($50,100).
        "funded": {
            "label": "Apex 50K EOD Performance Account",
            "start_balance": "account_size",
            "max_daily_loss": None,
            "daily_loss_fails": False,
            "max_overall_loss": 2000.0,
            "drawdown_mode": "trailing",
            "trailing_basis": "eod",
            "trailing_lock_level": 50100.0,
            "min_calendar_days_after_first_trade": 0,
            "min_profitable_days": 5,
            "profitable_day_min": 250.0,
            "min_profit": 2600.0,
            "consistency": {"type": "best_day_share_of_profit", "cap": 0.5, "strict": True},
            "max_days": 60,
            "source_urls": ["https://apextraderfunding.com/help-center/additional-helpful-items/eod-payouts/",
                            "https://apextraderfunding.com/help-center/eod-trailing-drawdown-accounts/eod-performance-accounts-pa/",
                            "https://apextraderfunding.com/help-center/eod-trailing-drawdown-accounts/eod-drawdown-explained/"],
            "checked_date": "2026-12-31",
            "unverified": [
                "max_daily_loss: PA daily loss limit is tier based; tier amounts not confirmed, so not modelled",
                "max_days: no deadline stated; 60 trading days is a simulation horizon",
            ],
        },
    },
}


# Round 5 presets. Every listed source was checked on the firm's own site on 2026-12-31.
PROP_FIRM_PRESETS.update({'tradeify_select_50k': {'firm': 'Tradeify',
                         'label': 'Tradeify Select 50K',
                         'account_size': 50000.0,
                         'profit_target': 3000.0,
                         'max_daily_loss': None,
                         'daily_loss_fails': False,
                         'max_overall_loss': 2000.0,
                         'drawdown_mode': 'trailing',
                         'trailing_basis': 'eod_realtime',
                         'trailing_lock_level': None,
                         'min_trading_days': 3,
                         'consistency': {'type': 'best_day_share_of_profit', 'cap': 0.4},
                         'max_days': 60,
                         'time_limit_days': None,
                         'source_url': 'https://help.tradeify.co/en/articles/12853921-select-evaluation-accounts',
                         'source_urls': ['https://help.tradeify.co/en/articles/12853921-select-evaluation-accounts',
                                         'https://help.tradeify.co/en/articles/10495897-rules-trailing-max-drawdowns',
                                         'https://help.tradeify.co/en/articles/12268494-common-faqs'],
                         'checked_date': '2026-12-31',
                         'history': [],
                         'unverified': ['max_days: 60 trading days is a simulation horizon, not a firm rule'],
                         'notes': 'Default 40% consistency (exactly 40% is allowed). Alternatives: 30% with '
                                  '4 minimum days, or a 50% add-on with 2 days. Evaluation floor does not '
                                  'lock; funded floor locks at $50,100. Funded phase modelled as Select '
                                  'Flex; Select Daily is not the default. Earlier $2,500 target has no '
                                  'documented change date, so history is empty. Inactivity rules are not '
                                  'modelled.',
                         'funded': {'label': 'Tradeify Select Flex 50K',
                                    'start_balance': 'account_size',
                                    'max_daily_loss': None,
                                    'daily_loss_fails': False,
                                    'max_overall_loss': 2000.0,
                                    'drawdown_mode': 'trailing',
                                    'trailing_basis': 'eod_realtime',
                                    'trailing_lock_level': 50100.0,
                                    'min_calendar_days_after_first_trade': 0,
                                    'min_profitable_days': 5,
                                    'profitable_day_min': 150.0,
                                    'min_profit': 0.0,
                                    'consistency': None,
                                    'max_days': 60,
                                    'source_urls': ['https://help.tradeify.co/en/articles/12853966-select-flex-and-select-daily-payout-policies',
                                                    'https://help.tradeify.co/en/articles/10495897-rules-trailing-max-drawdowns',
                                                    'https://help.tradeify.co/en/articles/12853921-select-evaluation-accounts'],
                                    'checked_date': '2026-12-31',
                                    'unverified': ['max_days: no payout deadline used; 60 trading days is a '
                                                   'simulation horizon',
                                                   'withdrawal: minimum payout $250 and up to 50% of profit '
                                                   'imply $500 profit; the same page also says the first '
                                                   'Flex payout has no minimum balance requirement'],
                                    'withdrawal': {'minimum': 250.0, 'retain': 0.0, 'profit_share': 0.5}}},
 'fundednext_stellar_2step_100k': {'firm': 'FundedNext',
                                   'label': 'FundedNext Stellar 2-Step 100K (Phases 1 and 2)',
                                   'account_size': 100000.0,
                                   'profit_target': 8000.0,
                                   'max_daily_loss': 5000.0,
                                   'daily_loss_fails': True,
                                   'max_overall_loss': 10000.0,
                                   'drawdown_mode': 'static',
                                   'trailing_basis': 'eod',
                                   'trailing_lock_level': None,
                                   'min_trading_days': 5,
                                   'consistency': None,
                                   'max_days': 60,
                                   'time_limit_days': None,
                                   'source_url': 'https://help.fundednext.com/en/articles/17255124-stellar-2-step-challenge',
                                   'source_urls': ['https://help.fundednext.com/en/articles/17255124-stellar-2-step-challenge',
                                                   'https://fundednext.com/general-rules/cfds/trading-objectives',
                                                   'https://help.fundednext.com/en/articles/8019811-how-can-i-calculate-the-daily-loss-limit',
                                                   'https://help.fundednext.com/en/articles/14702484-understanding-the-quick-strike-parameter-on-fundednext'],
                                   'checked_date': '2026-12-31',
                                   'history': [],
                                   'unverified': ['max_days: 60 trading days is a simulation horizon, not a '
                                                  'firm rule',
                                                  'quick_strike: profit share from trades closed within 30 '
                                                  'seconds must stay below 30%; trade durations are not '
                                                  'simulated',
                                                  'min_trading_days: general rules count only days with '
                                                  'non-zero P&L, challenge page counts days with at least '
                                                  'one trade; every simulated day is counted',
                                                  'loss boundary: FundedNext wording mainly refers to '
                                                  'exceeding the limits; as for other presets, touching a '
                                                  'limit is treated as a breach',
                                                  'additional_phases: Phase 2 is reset to the starting '
                                                  'balance at the beginning of the next simulated day'],
                                   'notes': '$100,000 account, standard rules without add-ons. Phase 1 '
                                            'target 8%, Phase 2 target 5%; both phases must pass. Daily loss '
                                            'is a fixed 5% of initial balance measured from the start of '
                                            'each day. 60-day inactivity rule is not a challenge deadline. '
                                            'Set additional_phases=[] to simulate Phase 1 only.',
                                   'phase_label': 'Phase 1',
                                   'additional_phases': [{'phase_label': 'Phase 2',
                                                          'profit_target': 5000.0,
                                                          'min_trading_days': 5}],
                                   'funded': {'label': 'FundedNext Stellar 2-Step 100K Account (21-day '
                                                       'cycle)',
                                              'start_balance': 'account_size',
                                              'max_daily_loss': 5000.0,
                                              'daily_loss_fails': True,
                                              'max_overall_loss': 10000.0,
                                              'drawdown_mode': 'static',
                                              'trailing_basis': 'eod',
                                              'trailing_lock_level': None,
                                              'min_calendar_days_after_first_trade': 21,
                                              'min_profitable_days': 0,
                                              'profitable_day_min': 0.0,
                                              'min_profit': 0.0,
                                              'consistency': None,
                                              'max_days': 60,
                                              'source_urls': ['https://help.fundednext.com/en/articles/17255124-stellar-2-step-challenge',
                                                              'https://fundednext.com/general-rules/cfds/trading-objectives',
                                                              'https://help.fundednext.com/en/articles/8019811-how-can-i-calculate-the-daily-loss-limit'],
                                              'checked_date': '2026-12-31',
                                              'unverified': ['max_days: no payout deadline used; 60 trading '
                                                             'days is a simulation horizon',
                                                             'min_profit: no minimum withdrawal amount '
                                                             'published on the pages checked; any positive '
                                                             'profit is used',
                                                             'min_calendar_days_after_first_trade: 21 '
                                                             "calendar days converted with the log's average "
                                                             'calendar days per trading day; payout is '
                                                             'checked on each simulated day from then on, '
                                                             'not only at cycle boundaries',
                                                             'risk rule: funded 3% per-trade risk limit and '
                                                             'news-profit adjustment are not modelled',
                                                             'quick_strike: requires trade durations; not '
                                                             'modelled']}},
 'myfundedfutures_rapid_50k': {'firm': 'MyFundedFutures',
                               'label': 'MyFundedFutures Rapid 50K',
                               'account_size': 50000.0,
                               'profit_target': 3000.0,
                               'max_daily_loss': None,
                               'daily_loss_fails': False,
                               'max_overall_loss': 2000.0,
                               'drawdown_mode': 'trailing',
                               'trailing_basis': 'eod_realtime',
                               'trailing_lock_level': 50100.0,
                               'min_trading_days': 2,
                               'consistency': {'type': 'best_day_share_of_profit', 'cap': 0.5},
                               'max_days': 60,
                               'time_limit_days': None,
                               'source_url': 'https://help.myfundedfutures.com/en/articles/13134709-rapid-plan-50k-a-comprehensive-look',
                               'source_urls': ['https://help.myfundedfutures.com/en/articles/13134709-rapid-plan-50k-a-comprehensive-look',
                                               'https://help.myfundedfutures.com/en/articles/11994562-consistency-rule-at-my-fundedfutures',
                                               'https://help.myfundedfutures.com/en/articles/8348565-end-of-day-eod-drawdown-explained',
                                               'https://myfundedfutures.com/how-it-works'],
                               'checked_date': '2026-12-31',
                               'history': [],
                               'unverified': ['max_days: 60 trading days is a simulation horizon, not a firm '
                                              'rule'],
                               'notes': 'Default Rapid plan without the optional $1,000 daily loss limit; '
                                        'distinct from the separate Rapid EOD plan. Best day must not exceed '
                                        '50% of total profit. Inactivity and news rules are not modelled.',
                               'optional_daily_loss_limit': 1000.0,
                               'funded': {'label': 'MyFundedFutures Rapid 50K Sim Funded',
                                          'start_balance': 0.0,
                                          'max_daily_loss': None,
                                          'daily_loss_fails': False,
                                          'max_overall_loss': 2000.0,
                                          'drawdown_mode': 'trailing',
                                          'trailing_basis': 'intraday',
                                          'trailing_lock_level': 100.0,
                                          'min_calendar_days_after_first_trade': 0,
                                          'min_profitable_days': 0,
                                          'profitable_day_min': 0.0,
                                          'min_profit': 0.0,
                                          'consistency': None,
                                          'max_days': 60,
                                          'source_urls': ['https://help.myfundedfutures.com/en/articles/13134709-rapid-plan-50k-a-comprehensive-look',
                                                          'https://help.myfundedfutures.com/en/articles/13745661-payout-policy-overview-best-and-fastest-prop-firm-payouts'],
                                          'checked_date': '2026-12-31',
                                          'unverified': ['max_days: no payout deadline used; 60 trading days '
                                                         'is a simulation horizon',
                                                         'min_trading_days: first payout 24 hours after the '
                                                         'first trade, approximated as the second funded '
                                                         'trading day',
                                                         'trailing_basis: intraday high-water mark uses '
                                                         'closed-trade balances; unrealised intraday peaks '
                                                         'are not modelled',
                                                         'withdrawal: payout overview states minimum '
                                                         'withdrawal after the $2,100 buffer is $500, giving '
                                                         '$2,600'],
                                          'withdrawal': {'minimum': 500.0,
                                                         'retain': 2100.0,
                                                         'profit_share': None},
                                          'min_trading_days': 2}},
 'takeprofittrader_classic_50k': {'firm': 'Take Profit Trader',
                                  'label': 'Take Profit Trader Classic 50K',
                                  'account_size': 50000.0,
                                  'profit_target': 3000.0,
                                  'max_daily_loss': None,
                                  'daily_loss_fails': False,
                                  'max_overall_loss': 2000.0,
                                  'drawdown_mode': 'trailing',
                                  'trailing_basis': 'eod_realtime',
                                  'trailing_lock_level': 50000.0,
                                  'min_trading_days': 3,
                                  'consistency': {'type': 'best_day_share_of_profit',
                                                  'cap': 0.5,
                                                  'strict': True},
                                  'max_days': 60,
                                  'time_limit_days': None,
                                  'source_url': 'https://takeprofittraderhelp.zendesk.com/hc/en-us/articles/40866438124957-Classic-Plan-Overview-Specifications',
                                  'source_urls': ['https://takeprofittraderhelp.zendesk.com/hc/en-us/articles/40866438124957-Classic-Plan-Overview-Specifications',
                                                  'https://takeprofittraderhelp.zendesk.com/hc/en-us/articles/15170316538013-Rule-5-Be-Consistent',
                                                  'https://takeprofittraderhelp.zendesk.com/hc/en-us/articles/15170265979165-Rule-3-Stay-Within-Your-Drawdown-and-Daily-Loss-Limit'],
                                  'checked_date': '2026-12-31',
                                  'history': [{'label': 'Take Profit Trader legacy 50K Test',
                                               'valid_from': None,
                                               'valid_to': '2026-11-23',
                                               'changes': {'profit_target': 3000.0,
                                                           'max_overall_loss': 2000.0,
                                                           'max_daily_loss': None,
                                                           'drawdown_mode': 'trailing',
                                                           'trailing_basis': 'eod_realtime',
                                                           'trailing_lock_level': 50000.0},
                                               'source_url': 'https://takeprofittraderhelp.zendesk.com/hc/en-us/articles/40824556669469-What-Happens-to-My-Existing-Account',
                                               'source_urls': ['https://takeprofittraderhelp.zendesk.com/hc/en-us/articles/40824556669469-What-Happens-to-My-Existing-Account',
                                                               'https://takeprofittraderhelp.zendesk.com/hc/en-us/articles/15170265979165-Rule-3-Stay-Within-Your-Drawdown-and-Daily-Loss-Limit',
                                                               'https://takeprofittraderhelp.zendesk.com/hc/en-us/articles/15172219527581-PRO-Account-Profit-Split-Withdrawal-Rules',
                                                               'https://takeprofittraderhelp.zendesk.com/hc/en-us/articles/15171769361053-PRO-Account-Rules'],
                                               'checked_date': '2026-12-31',
                                               'notes': 'Accounts purchased before November 23, 2026 are '
                                                        'legacy accounts and keep their original rules. '
                                                        'Legacy 50K Test: profit target $3,000, max trailing '
                                                        'drawdown $2,000, no daily loss limit; same drawdown '
                                                        'structure as Classic. Legacy 50K PRO buffer was '
                                                        'also $52,000. The documented 50K parameters equal '
                                                        'the current Classic ones.',
                                               'unverified': ['valid_from: start date of the legacy rules '
                                                              'not stated',
                                                              'min_trading_days and consistency: legacy '
                                                              'values not separately stated; current values '
                                                              'inherited']}],
                                  'unverified': ['max_days: 60 trading days is a simulation horizon, not a '
                                                 'firm rule'],
                                  'notes': 'Classic plan. Best day must be strictly below 50% of total net '
                                           'profit. No time limit. Monthly PRO activity and news '
                                           'restrictions are not modelled.',
                                  'funded': {'label': 'Take Profit Trader Classic 50K PRO',
                                             'start_balance': 'account_size',
                                             'max_daily_loss': None,
                                             'daily_loss_fails': False,
                                             'max_overall_loss': 2000.0,
                                             'drawdown_mode': 'trailing',
                                             'trailing_basis': 'intraday',
                                             'trailing_lock_level': 50000.0,
                                             'min_calendar_days_after_first_trade': 0,
                                             'min_profitable_days': 0,
                                             'profitable_day_min': 0.0,
                                             'min_profit': 2000.0,
                                             'consistency': None,
                                             'max_days': 60,
                                             'source_urls': ['https://takeprofittraderhelp.zendesk.com/hc/en-us/articles/40866438124957-Classic-Plan-Overview-Specifications',
                                                             'https://takeprofittraderhelp.zendesk.com/hc/en-us/articles/15171769361053-PRO-Account-Rules',
                                                             'https://takeprofittraderhelp.zendesk.com/hc/en-us/articles/15172219527581-PRO-Account-Profit-Split-Withdrawal-Rules'],
                                             'checked_date': '2026-12-31',
                                             'unverified': ['max_days: no payout deadline used; 60 trading '
                                                            'days is a simulation horizon',
                                                            'min_profit: withdrawal page allows withdrawals '
                                                            'on reaching $52,000; plan overview says profits '
                                                            'above the buffer; $52,000 is used and no '
                                                            'minimum withdrawal amount is applied',
                                                            'trailing_basis: intraday high-water mark uses '
                                                            'closed-trade balances; unrealised intraday '
                                                            'peaks are not modelled',
                                                            'daily profit limit: PRO daily profit limit of '
                                                            '$10,000 is not modelled']}},
 'lucidflex_50k': {'firm': 'Lucid Trading',
                   'label': 'LucidFlex 50K',
                   'account_size': 50000.0,
                   'profit_target': 3000.0,
                   'max_daily_loss': None,
                   'daily_loss_fails': False,
                   'max_overall_loss': 2000.0,
                   'drawdown_mode': 'trailing',
                   'trailing_basis': 'eod_realtime',
                   'trailing_lock_level': 50100.0,
                   'min_trading_days': 3,
                   'consistency': {'type': 'best_day_share_of_profit', 'cap': 0.4},
                   'max_days': 60,
                   'time_limit_days': None,
                   'source_url': 'https://support.lucidtrading.com/en/articles/12945790-lucidflex-evaluation-account',
                   'source_urls': ['https://support.lucidtrading.com/en/articles/12945790-lucidflex-evaluation-account',
                                   'https://support.lucidtrading.com/en/articles/12945815-lucidflex-drawdown',
                                   'https://support.lucidtrading.com/en/articles/12945805-lucidflex-consistency-percentage',
                                   'https://support.lucidtrading.com/en/articles/16226050-lucidflex-customization'],
                   'checked_date': '2026-12-31',
                   'history': [],
                   'unverified': ['max_days: 60 trading days is a simulation horizon, not a firm rule',
                                  'max_daily_loss: no checkout default is stated; the configuration with '
                                  "daily loss limit off is used, and the optional limit's amount was not "
                                  "confirmed on Lucid's pages checked",
                                  'breach_check: Lucid states that reaching the maximum loss limit breaches '
                                  'the account; intraday enforcement is assumed from the general wording'],
                   'notes': 'Standard 40% consistency, daily loss limit off. Checkout offers a 50% '
                            'consistency add-on (2 minimum days) and an optional soft daily loss limit. '
                            'Scaling plan and contract limits are not modelled.',
                   'funded': {'label': 'LucidFlex 50K Funded',
                              'start_balance': 'account_size',
                              'max_daily_loss': None,
                              'daily_loss_fails': False,
                              'max_overall_loss': 2000.0,
                              'drawdown_mode': 'trailing',
                              'trailing_basis': 'eod_realtime',
                              'trailing_lock_level': 50100.0,
                              'min_calendar_days_after_first_trade': 0,
                              'min_profitable_days': 5,
                              'profitable_day_min': 150.0,
                              'min_profit': 0.0,
                              'consistency': None,
                              'max_days': 60,
                              'source_urls': ['https://support.lucidtrading.com/en/articles/12945795-lucidflex-funded-account',
                                              'https://support.lucidtrading.com/en/articles/12945815-lucidflex-drawdown',
                                              'https://support.lucidtrading.com/en/articles/12945796-lucidflex-payouts'],
                              'checked_date': '2026-12-31',
                              'unverified': ['max_days: no payout deadline used; 60 trading days is a '
                                             'simulation horizon'],
                              'withdrawal': {'minimum': 500.0, 'retain': 0.0, 'profit_share': 0.5}}}})


# User-facing limits of each preset, reviewed 2027-01-02.
_PRESET_NOT_MODELLED = {'ftmo_2step_phase1': [{'status': 'not_modelled',
                        'scope': 'all',
                        'text': 'Swing accounts are not modelled. For Swing 2-Step accounts purchased on or '
                                'after 17 December 2026 in selected countries, the daily loss limit is 3% '
                                'and the Verification target is 6%.',
                        'source_url': 'https://ftmo.com/en/trading-objectives/',
                        'source_urls': ['https://ftmo.com/en/trading-objectives/']},
                       {'status': 'approximated',
                        'scope': 'funded',
                        'text': 'The 14-calendar-day wait before the first payout is converted into trading '
                                'days using the spacing of days in the supplied log.',
                        'source_url': 'https://ftmo.com/en/faq/how-do-i-withdraw-my-profits/',
                        'source_urls': ['https://ftmo.com/en/faq/how-do-i-withdraw-my-profits/']},
                       {'status': 'approximated',
                        'scope': 'funded',
                        'text': 'The first payout assumes a minimum of $20, which applies to bank wire and '
                                'card withdrawals. The minimum for crypto withdrawals is $50.',
                        'source_url': 'https://ftmo.com/en/faq/how-do-i-withdraw-my-profits/',
                        'source_urls': ['https://ftmo.com/en/faq/how-do-i-withdraw-my-profits/']},
                       {'status': 'not_modelled',
                        'scope': 'funded',
                        'text': 'Profit splits are not calculated. The simulation only checks whether a '
                                'payout can be requested.',
                        'source_url': 'https://ftmo.com/en/faq/how-do-i-withdraw-my-profits/',
                        'source_urls': ['https://ftmo.com/en/faq/how-do-i-withdraw-my-profits/']},
                       {'status': 'approximated',
                        'scope': 'all',
                        'text': 'The simulation uses closed trades and groups them by the dates recorded in '
                                "the log. Price moves during open trades and the firm's own daily reset time "
                                'are not fully represented.',
                        'source_url': None,
                        'source_urls': []},
                       {'status': 'not_modelled',
                        'scope': 'all',
                        'text': 'Each evaluation phase and the funded phase stop after 60 simulated trading '
                                'days. This is a simulation setting, not a deadline set by the firm.',
                        'source_url': 'https://ftmo.com/en/2-step-challenge/',
                        'source_urls': ['https://ftmo.com/en/2-step-challenge/']}],
 'topstep_combine_50k': [{'status': 'not_modelled',
                          'scope': 'all',
                          'text': 'The optional $1,000 daily loss limit is off by default.',
                          'source_url': 'https://help.topstep.com/en/articles/8284197-trading-combine-parameters',
                          'source_urls': ['https://help.topstep.com/en/articles/8284197-trading-combine-parameters']},
                         {'status': 'not_modelled',
                          'scope': 'funded',
                          'text': 'The maximum payout per request (50% of the account balance, up to $2,000 '
                                  'on the 50K Standard path) and profit splits are not calculated. The '
                                  'simulation only checks payout eligibility.',
                          'source_url': 'https://help.topstep.com/en/articles/8284233-topstep-payout-policy',
                          'source_urls': ['https://help.topstep.com/en/articles/8284233-topstep-payout-policy']},
                         {'status': 'approximated',
                          'scope': 'all',
                          'text': 'The simulation uses closed trades and groups them by the dates recorded '
                                  "in the log. Price moves during open trades and the firm's own daily reset "
                                  'time are not fully represented.',
                          'source_url': None,
                          'source_urls': []},
                         {'status': 'not_modelled',
                          'scope': 'all',
                          'text': 'Each evaluation phase and the funded phase stop after 60 simulated '
                                  'trading days. This is a simulation setting, not a deadline set by the '
                                  'firm.',
                          'source_url': None,
                          'source_urls': []}],
 'apex_eod_50k': [{'status': 'unconfirmed',
                   'scope': 'funded',
                   'text': 'The funded Performance Account has a daily loss limit that depends on the '
                           "account's tier. The tier amounts could not be confirmed, so this daily loss "
                           'limit is not modelled.',
                   'source_url': 'https://apextraderfunding.com/help-center/eod-trailing-drawdown-accounts/eod-performance-accounts-pa/',
                   'source_urls': ['https://apextraderfunding.com/help-center/eod-trailing-drawdown-accounts/eod-performance-accounts-pa/']},
                  {'status': 'approximated',
                   'scope': 'evaluation',
                   'text': 'The loss floor keeps following the highest end-of-day balance, as on Tradovate. '
                           'On Rithmic and Wealthcharts, the evaluation floor stops at $53,000.',
                   'source_url': 'https://apextraderfunding.com/help-center/eod-trailing-drawdown-accounts/eod-drawdown-explained/',
                   'source_urls': ['https://apextraderfunding.com/help-center/eod-trailing-drawdown-accounts/eod-drawdown-explained/']},
                  {'status': 'approximated',
                   'scope': 'evaluation',
                   'text': 'The 30 calendar days of access are approximated as 21 trading days.',
                   'source_url': 'https://apextraderfunding.com/help-center/eod-trailing-drawdown-accounts/eod-evaluations/',
                   'source_urls': ['https://apextraderfunding.com/help-center/eod-trailing-drawdown-accounts/eod-evaluations/']},
                  {'status': 'not_modelled',
                   'scope': 'evaluation',
                   'text': 'The separate intraday-trailing evaluation is not the default modelled here.',
                   'source_url': 'https://apextraderfunding.com/help-center/evaluation-accounts-ea/intraday-trailing-drawdown-evaluations/',
                   'source_urls': ['https://apextraderfunding.com/help-center/evaluation-accounts-ea/intraday-trailing-drawdown-evaluations/']},
                  {'status': 'not_modelled',
                   'scope': 'funded',
                   'text': 'Profit splits are not calculated. The simulation only checks whether a payout '
                           'can be requested.',
                   'source_url': 'https://apextraderfunding.com/help-center/additional-helpful-items/eod-payouts/',
                   'source_urls': ['https://apextraderfunding.com/help-center/additional-helpful-items/eod-payouts/']},
                  {'status': 'unconfirmed',
                   'scope': 'legacy',
                   'text': 'Apex does not state when its legacy evaluation rules began.',
                   'source_url': 'https://apextraderfunding.com/help-center/legacy-evaluation-accounts/legacy-evaluation-rules/',
                   'source_urls': ['https://apextraderfunding.com/help-center/legacy-evaluation-accounts/legacy-evaluation-rules/']},
                  {'status': 'unconfirmed',
                   'scope': 'legacy',
                   'text': 'Apex may offer legacy accounts again during limited promotions; the dates of any '
                           'future promotion are not known.',
                   'source_url': 'https://apextraderfunding.com/legacy-products/',
                   'source_urls': ['https://apextraderfunding.com/legacy-products/',
                                   'https://apextraderfunding.com/help-center/legacy-products/legacy-products-overview/']},
                  {'status': 'approximated',
                   'scope': 'legacy',
                   'text': 'The legacy loss floor follows closed-trade balances in the simulation, whereas '
                           'Apex follows the highest value during open trades. The legacy model uses '
                           "Tradovate's floor with no lock; Rithmic and Wealthcharts stop at the "
                           'profit-target balance.',
                   'source_url': 'https://apextraderfunding.com/help-center/legacy-evaluation-accounts/legacy-evaluation-rules/',
                   'source_urls': ['https://apextraderfunding.com/help-center/legacy-evaluation-accounts/legacy-evaluation-rules/']},
                  {'status': 'approximated',
                   'scope': 'all',
                   'text': 'The simulation uses closed trades and groups them by the dates recorded in the '
                           "log. Price moves during open trades and the firm's own daily reset time are not "
                           'fully represented.',
                   'source_url': None,
                   'source_urls': []},
                  {'status': 'approximated',
                   'scope': 'funded',
                   'text': 'The funded phase stops after 60 simulated trading days. This is a simulation '
                           'setting, not a payout deadline set by the firm.',
                   'source_url': None,
                   'source_urls': []}],
 'tradeify_select_50k': [{'status': 'unconfirmed',
                          'scope': 'funded',
                          'text': 'Select Flex first payout is modelled as requiring $500 of profit, because '
                                  'the minimum payout is $250 and at most 50% of profit can be withdrawn. '
                                  'Tradeify also says the first Flex payout can be requested after five '
                                  'winning days regardless of balance.',
                          'source_url': 'https://help.tradeify.co/en/articles/12853966-select-flex-and-select-daily-payout-policies',
                          'source_urls': ['https://help.tradeify.co/en/articles/12853966-select-flex-and-select-daily-payout-policies']},
                         {'status': 'not_modelled',
                          'scope': 'all',
                          'text': 'Only the default 40% consistency and the Select Flex payout option are '
                                  'modelled. The 30% and 50% consistency options, the Select Daily payout '
                                  'option, and inactivity rules are not modelled.',
                          'source_url': 'https://help.tradeify.co/en/articles/12853921-select-evaluation-accounts',
                          'source_urls': ['https://help.tradeify.co/en/articles/12853921-select-evaluation-accounts',
                                          'https://help.tradeify.co/en/articles/12268494-common-faqs']},
                         {'status': 'unconfirmed',
                          'scope': 'legacy',
                          'text': 'Some earlier Tradeify Select accounts retain a $2,500 profit target. The '
                                  'date this target changed was not confirmed.',
                          'source_url': 'https://help.tradeify.co/en/articles/12853921-select-evaluation-accounts',
                          'source_urls': ['https://help.tradeify.co/en/articles/12853921-select-evaluation-accounts']},
                         {'status': 'not_modelled',
                          'scope': 'funded',
                          'text': 'The maximum amount per payout and profit splits are not calculated. The '
                                  'simulation only checks payout eligibility.',
                          'source_url': 'https://help.tradeify.co/en/articles/12853966-select-flex-and-select-daily-payout-policies',
                          'source_urls': ['https://help.tradeify.co/en/articles/12853966-select-flex-and-select-daily-payout-policies']},
                         {'status': 'approximated',
                          'scope': 'all',
                          'text': 'The simulation uses closed trades and groups them by the dates recorded '
                                  "in the log. Price moves during open trades and the firm's own daily reset "
                                  'time are not fully represented.',
                          'source_url': None,
                          'source_urls': []},
                         {'status': 'not_modelled',
                          'scope': 'all',
                          'text': 'Each evaluation phase and the funded phase stop after 60 simulated '
                                  'trading days. This is a simulation setting, not a deadline set by the '
                                  'firm.',
                          'source_url': None,
                          'source_urls': []}],
 'fundednext_stellar_2step_100k': [{'status': 'not_modelled',
                                    'scope': 'funded',
                                    'text': 'The On-Demand payout option is not modelled. It requires the '
                                            'account to grow by at least 2%, with the best day no more than '
                                            '40% of total profit. The simulation uses the standard 21-day '
                                            'cycle, because the option chosen for a given account is '
                                            'unknown.',
                                    'source_url': 'https://help.fundednext.com/en/articles/17255124-stellar-2-step-challenge',
                                    'source_urls': ['https://help.fundednext.com/en/articles/17255124-stellar-2-step-challenge']},
                                   {'status': 'unconfirmed',
                                    'scope': 'funded',
                                    'text': 'FundedNext does not publish the minimum withdrawal amount on '
                                            'the pages checked. The simulation treats any positive profit as '
                                            'sufficient after the waiting period.',
                                    'source_url': 'https://help.fundednext.com/en/articles/17255124-stellar-2-step-challenge',
                                    'source_urls': ['https://help.fundednext.com/en/articles/17255124-stellar-2-step-challenge']},
                                   {'status': 'not_modelled',
                                    'scope': 'all',
                                    'text': 'Quick Strike is not modelled: profit from trades closed within '
                                            '30 seconds must stay below 30%.',
                                    'source_url': 'https://help.fundednext.com/en/articles/14702484-understanding-the-quick-strike-parameter-on-fundednext',
                                    'source_urls': ['https://help.fundednext.com/en/articles/14702484-understanding-the-quick-strike-parameter-on-fundednext']},
                                   {'status': 'approximated',
                                    'scope': 'evaluation',
                                    'text': 'Touching a daily or maximum loss limit fails the account in the '
                                            'simulation. FundedNext mostly describes a breach as going '
                                            'beyond the limit.',
                                    'source_url': 'https://help.fundednext.com/en/articles/17255124-stellar-2-step-challenge',
                                    'source_urls': ['https://help.fundednext.com/en/articles/17255124-stellar-2-step-challenge']},
                                   {'status': 'approximated',
                                    'scope': 'evaluation',
                                    'text': "Every simulated day counts as a trading day. FundedNext's "
                                            'general rules count days with non-zero profit or loss, while '
                                            'its challenge page counts days with at least one trade.',
                                    'source_url': 'https://help.fundednext.com/en/articles/17255124-stellar-2-step-challenge',
                                    'source_urls': ['https://help.fundednext.com/en/articles/17255124-stellar-2-step-challenge',
                                                    'https://fundednext.com/general-rules/cfds/trading-objectives']},
                                   {'status': 'approximated',
                                    'scope': 'evaluation',
                                    'text': 'Phase 2 starts at the original balance on the next simulated '
                                            'day after Phase 1.',
                                    'source_url': 'https://help.fundednext.com/en/articles/17255124-stellar-2-step-challenge',
                                    'source_urls': ['https://help.fundednext.com/en/articles/17255124-stellar-2-step-challenge']},
                                   {'status': 'approximated',
                                    'scope': 'funded',
                                    'text': 'The 21-calendar-day wait is converted into trading days. After '
                                            'that, payout eligibility is checked every simulated day rather '
                                            'than only at the end of each payout cycle.',
                                    'source_url': 'https://help.fundednext.com/en/articles/17255124-stellar-2-step-challenge',
                                    'source_urls': ['https://help.fundednext.com/en/articles/17255124-stellar-2-step-challenge']},
                                   {'status': 'not_modelled',
                                    'scope': 'funded',
                                    'text': "The funded account's 3% risk limit, reduced profits around "
                                            'major news, and profit splits are not modelled.',
                                    'source_url': 'https://help.fundednext.com/en/articles/17255124-stellar-2-step-challenge',
                                    'source_urls': ['https://help.fundednext.com/en/articles/17255124-stellar-2-step-challenge',
                                                    'https://help.fundednext.com/en/articles/10701447-is-news-trading-allowed-at-fundednext']},
                                   {'status': 'approximated',
                                    'scope': 'all',
                                    'text': 'The simulation uses closed trades and groups them by the dates '
                                            'recorded in the log. Price moves during open trades and the '
                                            "firm's own daily reset time are not fully represented.",
                                    'source_url': None,
                                    'source_urls': []},
                                   {'status': 'not_modelled',
                                    'scope': 'all',
                                    'text': 'Each evaluation phase and the funded phase stop after 60 '
                                            'simulated trading days. This is a simulation setting, not a '
                                            'deadline set by the firm.',
                                    'source_url': None,
                                    'source_urls': []}],
 'myfundedfutures_rapid_50k': [{'status': 'approximated',
                                'scope': 'funded',
                                'text': 'The funded loss floor follows closed-trade balances, whereas '
                                        'MyFundedFutures also follows gains on open trades.',
                                'source_url': 'https://help.myfundedfutures.com/en/articles/13134709-rapid-plan-50k-a-comprehensive-look',
                                'source_urls': ['https://help.myfundedfutures.com/en/articles/13134709-rapid-plan-50k-a-comprehensive-look']},
                               {'status': 'approximated',
                                'scope': 'funded',
                                'text': 'The first payout is available 24 hours after the first funded '
                                        'trade. The simulation allows it from the second funded trading day.',
                                'source_url': 'https://help.myfundedfutures.com/en/articles/13134709-rapid-plan-50k-a-comprehensive-look',
                                'source_urls': ['https://help.myfundedfutures.com/en/articles/13134709-rapid-plan-50k-a-comprehensive-look']},
                               {'status': 'approximated',
                                'scope': 'funded',
                                'text': 'The first payout is modelled as requiring $2,600: the $2,100 buffer '
                                        'plus the $500 minimum withdrawal after the buffer.',
                                'source_url': 'https://help.myfundedfutures.com/en/articles/13134709-rapid-plan-50k-a-comprehensive-look',
                                'source_urls': ['https://help.myfundedfutures.com/en/articles/13134709-rapid-plan-50k-a-comprehensive-look',
                                                'https://help.myfundedfutures.com/en/articles/13745661-payout-policy-overview-best-and-fastest-prop-firm-payouts']},
                               {'status': 'not_modelled',
                                'scope': 'all',
                                'text': 'The optional $1,000 daily loss limit, inactivity rules, news '
                                        'restrictions and profit splits are not modelled.',
                                'source_url': 'https://help.myfundedfutures.com/en/articles/13134709-rapid-plan-50k-a-comprehensive-look',
                                'source_urls': ['https://help.myfundedfutures.com/en/articles/13134709-rapid-plan-50k-a-comprehensive-look',
                                                'https://myfundedfutures.com/how-it-works']},
                               {'status': 'approximated',
                                'scope': 'all',
                                'text': 'The simulation uses closed trades and groups them by the dates '
                                        "recorded in the log. Price moves during open trades and the firm's "
                                        'own daily reset time are not fully represented.',
                                'source_url': None,
                                'source_urls': []},
                               {'status': 'not_modelled',
                                'scope': 'all',
                                'text': 'Each evaluation phase and the funded phase stop after 60 simulated '
                                        'trading days. This is a simulation setting, not a deadline set by '
                                        'the firm.',
                                'source_url': None,
                                'source_urls': []}],
 'takeprofittrader_classic_50k': [{'status': 'approximated',
                                   'scope': 'funded',
                                   'text': 'The funded loss floor follows closed-trade balances, whereas '
                                           'Take Profit Trader also follows gains on open trades.',
                                   'source_url': 'https://takeprofittraderhelp.zendesk.com/hc/en-us/articles/15171769361053-PRO-Account-Rules',
                                   'source_urls': ['https://takeprofittraderhelp.zendesk.com/hc/en-us/articles/15171769361053-PRO-Account-Rules']},
                                  {'status': 'approximated',
                                   'scope': 'funded',
                                   'text': 'The first payout is modelled at a balance of $52,000 or more. '
                                           'One Take Profit Trader page allows withdrawals on reaching '
                                           '$52,000; another says profits above that buffer can be '
                                           'withdrawn.',
                                   'source_url': 'https://takeprofittraderhelp.zendesk.com/hc/en-us/articles/15172219527581-PRO-Account-Profit-Split-Withdrawal-Rules',
                                   'source_urls': ['https://takeprofittraderhelp.zendesk.com/hc/en-us/articles/15172219527581-PRO-Account-Profit-Split-Withdrawal-Rules',
                                                   'https://takeprofittraderhelp.zendesk.com/hc/en-us/articles/40866438124957-Classic-Plan-Overview-Specifications']},
                                  {'status': 'not_modelled',
                                   'scope': 'funded',
                                   'text': 'The PRO daily profit limit of $10,000, news restrictions, '
                                           'monthly activity requirements and profit splits are not '
                                           'modelled.',
                                   'source_url': 'https://takeprofittraderhelp.zendesk.com/hc/en-us/articles/40866438124957-Classic-Plan-Overview-Specifications',
                                   'source_urls': ['https://takeprofittraderhelp.zendesk.com/hc/en-us/articles/40866438124957-Classic-Plan-Overview-Specifications',
                                                   'https://takeprofittraderhelp.zendesk.com/hc/en-us/articles/15171769361053-PRO-Account-Rules']},
                                  {'status': 'unconfirmed',
                                   'scope': 'legacy',
                                   'text': 'The legacy Take Profit Trader evaluation does not separately '
                                           'state its minimum trading days or consistency rule. The '
                                           'simulation uses the current values: 3 days and a best day below '
                                           '50%.',
                                   'source_url': 'https://takeprofittraderhelp.zendesk.com/hc/en-us/articles/40824556669469-What-Happens-to-My-Existing-Account',
                                   'source_urls': ['https://takeprofittraderhelp.zendesk.com/hc/en-us/articles/40824556669469-What-Happens-to-My-Existing-Account']},
                                  {'status': 'unconfirmed',
                                   'scope': 'legacy',
                                   'text': 'Take Profit Trader does not state when its legacy evaluation '
                                           'rules began.',
                                   'source_url': 'https://takeprofittraderhelp.zendesk.com/hc/en-us/articles/40824556669469-What-Happens-to-My-Existing-Account',
                                   'source_urls': ['https://takeprofittraderhelp.zendesk.com/hc/en-us/articles/40824556669469-What-Happens-to-My-Existing-Account']},
                                  {'status': 'approximated',
                                   'scope': 'all',
                                   'text': 'The simulation uses closed trades and groups them by the dates '
                                           'recorded in the log. Price moves during open trades and the '
                                           "firm's own daily reset time are not fully represented.",
                                   'source_url': None,
                                   'source_urls': []},
                                  {'status': 'not_modelled',
                                   'scope': 'all',
                                   'text': 'Each evaluation phase and the funded phase stop after 60 '
                                           'simulated trading days. This is a simulation setting, not a '
                                           'deadline set by the firm.',
                                   'source_url': None,
                                   'source_urls': []}],
 'lucidflex_50k': [{'status': 'unconfirmed',
                    'scope': 'all',
                    'text': "The amount of Lucid's optional daily loss limit could not be confirmed, and "
                            'Lucid does not state a default choice. The simulation uses the configuration '
                            'without a daily loss limit in both the evaluation and funded phases.',
                    'source_url': 'https://support.lucidtrading.com/en/articles/16226050-lucidflex-customization',
                    'source_urls': ['https://support.lucidtrading.com/en/articles/16226050-lucidflex-customization',
                                    'https://support.lucidtrading.com/en/articles/12945795-lucidflex-funded-account']},
                   {'status': 'approximated',
                    'scope': 'all',
                    'text': 'Loss limits are checked after each closed trade during the day. Lucid says '
                            'reaching the maximum loss limit breaches the account but does not explicitly '
                            'state the timing.',
                    'source_url': 'https://support.lucidtrading.com/en/articles/12945815-lucidflex-drawdown',
                    'source_urls': ['https://support.lucidtrading.com/en/articles/12945815-lucidflex-drawdown']},
                   {'status': 'not_modelled',
                    'scope': 'all',
                    'text': 'The optional 50% consistency add-on, contract and scaling limits, maximum '
                            'payout per request and profit splits are not modelled.',
                    'source_url': 'https://support.lucidtrading.com/en/articles/12945790-lucidflex-evaluation-account',
                    'source_urls': ['https://support.lucidtrading.com/en/articles/12945790-lucidflex-evaluation-account',
                                    'https://support.lucidtrading.com/en/articles/12945796-lucidflex-payouts']},
                   {'status': 'approximated',
                    'scope': 'all',
                    'text': 'The simulation uses closed trades and groups them by the dates recorded in the '
                            "log. Price moves during open trades and the firm's own daily reset time are not "
                            'fully represented.',
                    'source_url': None,
                    'source_urls': []},
                   {'status': 'not_modelled',
                    'scope': 'all',
                    'text': 'Each evaluation phase and the funded phase stop after 60 simulated trading '
                            'days. This is a simulation setting, not a deadline set by the firm.',
                    'source_url': None,
                    'source_urls': []}]}
for _key, _entries in _PRESET_NOT_MODELLED.items():
    PROP_FIRM_PRESETS[_key]["not_modelled"] = _entries
del _key, _entries


def _copy_not_modelled(rules: dict) -> List[dict]:
    return [dict(e, source_urls=list(e.get("source_urls", []))) for e in (rules.get("not_modelled") or [])]


def wilson_interval(k: int, n: int, z: float = Z95) -> tuple[float, float]:
    """Wilson score interval for a binomial proportion."""
    if n <= 0:
        return (0.0, 1.0)
    p = k / n
    denom = 1.0 + z * z / n
    centre = (p + z * z / (2.0 * n)) / denom
    half = z * math.sqrt(p * (1.0 - p) / n + z * z / (4.0 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def _days_with_trades(trades) -> tuple[list, int]:
    """Group trades by recorded close date, keeping each day's trades in order."""
    buckets: Dict[object, List[float]] = {}
    undated = 0
    for t in trades:
        d = _parse_date(getattr(t, "timestamp", None))
        if d is None:
            undated += 1
            continue
        try:
            p = float(t.pnl)
        except (TypeError, ValueError):
            p = 0.0
        if not math.isfinite(p):
            p = 0.0
        buckets.setdefault(d, []).append(p)
    return [buckets[d] for d in sorted(buckets)], undated


def _resolve_rules(preset: Optional[str], overrides: dict) -> dict:
    if preset is not None:
        if preset not in PROP_FIRM_PRESETS:
            raise ValueError(f"Unknown preset '{preset}'. Choose from {sorted(PROP_FIRM_PRESETS)}.")
        rules = dict(PROP_FIRM_PRESETS[preset])
    else:
        rules = {
            "firm": "Custom",
            "label": "Custom rules",
            "account_size": 100000.0,
            "profit_target": 10000.0,
            "max_daily_loss": 5000.0,
            "daily_loss_fails": True,
            "max_overall_loss": 10000.0,
            "drawdown_mode": "static",
            "trailing_basis": "eod",
            "trailing_lock_level": None,
            "min_trading_days": 0,
            "consistency": None,
            "max_days": 60,
        }
    rules.update({k: v for k, v in overrides.items() if v is not None or k in (
        "max_daily_loss", "trailing_lock_level", "consistency")})
    rules["preset"] = preset
    return rules


def simulate_prop_firm_days(
    trades,
    starting_cash: float = 100000.0,
    preset: Optional[str] = "ftmo_2step_phase1",
    n_sims: int = 10000,
    seed: int = 42,
    scale_to_account: bool = True,
    open_trade_dip_pct: float = 0.0,
    include_payout: bool = True,
    funded_rules: Optional[dict] = None,
    **overrides,
) -> dict:
    """Simulate a prop-firm challenge by bootstrapping trading days.

    Rules (all in the preset account's dollars): profit_target, max_daily_loss
    (daily_loss_fails=False means the limit only pauses the day, as Topstep/Apex),
    max_overall_loss with drawdown_mode 'static' or 'trailing' (trailing_basis 'eod'
    or 'intraday'; trailing_lock_level caps the threshold, e.g. the starting balance),
    min_trading_days, consistency {type: best_day_share_of_profit | best_day_vs_target, cap},
    and max_days (simulation horizon).

    Trade P&L is scaled by account_size / starting_cash when scale_to_account is True,
    so the log's percentage results are replayed on the preset's account size.

    open_trade_dip_pct: extra adverse excursion within a trade, as a percentage of the
    current balance, subtracted only when checking the daily and overall loss limits
    (closed balance is unchanged). Default 0.

    include_payout: after a simulated pass, continue into the funded phase using the
    preset's "funded" rules (or funded_rules) and report P(first payout).
    """
    trades = list(trades) if trades is not None else []
    if not trades:
        return {"error": "No trades supplied"}
    try:
        rules = _resolve_rules(preset, overrides)
    except ValueError as e:
        return {"error": str(e)}
    days, undated = _days_with_trades(trades)
    if len(days) < 2:
        return {"error": f"Day-level simulation needs at least 2 distinct trading days; found {len(days)}.",
                "n_days": len(days), "n_undated_trades": undated}

    acct = float(rules["account_size"])
    scale = (acct / float(starting_cash)) if scale_to_account else 1.0
    days = [[p * scale for p in day] for day in days]
    n_days_src = len(days)

    target = float(rules["profit_target"])
    dll = rules.get("max_daily_loss")
    dll = None if dll is None else float(dll)
    dll_fails = bool(rules.get("daily_loss_fails", True))
    max_loss = float(rules["max_overall_loss"])
    mode = str(rules.get("drawdown_mode", "static")).lower()
    basis = _trailing_basis(rules)
    lock = rules.get("trailing_lock_level")
    lock = None if lock is None else float(lock)
    min_days = int(rules.get("min_trading_days") or 0)
    cons = rules.get("consistency")
    max_days = int(rules.get("max_days") or 60)
    if mode not in ("static", "trailing"):
        return {"error": f"Unsupported drawdown_mode '{mode}'"}
    if rules.get("breach_check", "intraday") not in ("intraday", "eod"):
        return {"error": f"Unsupported breach_check '{rules.get('breach_check')}'"}
    dip = float(open_trade_dip_pct or 0.0)
    if not math.isfinite(dip) or dip < 0:
        return {"error": "open_trade_dip_pct must be a non-negative number"}

    def low(bal: float) -> float:
        return bal - abs(bal) * dip / 100.0

    rng = np.random.default_rng(seed)
    draws = rng.integers(0, n_days_src, size=(int(n_sims), max_days))

    outcomes, event_day = _simulate_evaluation(days, draws, rules, acct, dip)

    phase_results = []
    additional = rules.get("additional_phases") or []
    if additional:
        phase_results.append(_phase_summary(rules.get("phase_label", "Phase 1"), rules, outcomes, seed))
        for i, phase in enumerate(additional, start=2):
            pr = _phase_rules(rules, phase)
            ph_mode = str(pr.get("drawdown_mode", "static")).lower()
            if ph_mode not in ("static", "trailing"):
                return {"error": f"Unsupported drawdown_mode '{ph_mode}'"}
            if str(pr.get("breach_check", "intraday")) not in ("intraday", "eod"):
                return {"error": f"Unsupported breach_check '{pr.get('breach_check')}'"}
            ph_days = int(pr.get("max_days") or 60)
            ph_seed = int(seed) + i
            ph_draws = np.random.default_rng(ph_seed).integers(0, n_days_src, size=(int(n_sims), ph_days))
            ph_out, ph_event = _simulate_evaluation(days, ph_draws, pr, acct, dip, active=outcomes)
            phase_results.append(_phase_summary(pr.get("phase_label", f"Phase {i}"), pr, ph_out, ph_seed))
            for s_i, o in enumerate(outcomes):
                if o == "pass":
                    outcomes[s_i] = ph_out[s_i]
                    event_day[s_i] += ph_event[s_i]

    payout = None
    funded = funded_rules if funded_rules is not None else rules.get("funded")
    if include_payout and funded:
        payout = _simulate_payout(days, draws, outcomes, rules, funded, acct, dip, trades, seed)

    n = int(n_sims)
    passed = sum(1 for o in outcomes if o == "pass")
    lo, hi = wilson_interval(passed, n)
    fail_by_rule = {}
    median_fail_day = {}
    for rule in ("max_overall_loss", "max_daily_loss", "time_limit"):
        ds = [event_day[i] for i, o in enumerate(outcomes) if o == rule]
        fail_by_rule[rule] = round(len(ds) / n * 100.0, 2)
        median_fail_day[rule] = float(np.median(ds)) if ds else None
    pass_days = [event_day[i] for i, o in enumerate(outcomes) if o == "pass"]
    unresolved = sum(1 for o in outcomes if o == "unresolved")
    fail_counts = {r: sum(1 for o in outcomes if o == r) for r in ("max_overall_loss", "max_daily_loss", "time_limit")}
    most_common = max(fail_counts, key=lambda r: (fail_counts[r], r)) if any(fail_counts.values()) else None

    return {
        "preset": preset,
        "firm": rules.get("firm"),
        "label": rules.get("label"),
        "rules": {
            "account_size": acct,
            "profit_target": target,
            "max_daily_loss": dll,
            "daily_loss_fails": dll_fails,
            "max_overall_loss": max_loss,
            "drawdown_mode": mode,
            "trailing_basis": basis if mode == "trailing" else None,
            "trailing_lock_level": lock,
            "min_trading_days": min_days,
            "consistency": cons,
            "max_days": max_days,
            **({"breach_check": "eod"} if rules.get("breach_check") == "eod" else {}),
        },
        "source_url": rules.get("source_url"),
        "checked_date": rules.get("checked_date"),
        "unverified": list(rules.get("unverified", [])),
        "not_modelled": _copy_not_modelled(rules),
        "n_sims": n,
        "seed": int(seed),
        "pnl_scale": round(scale, 6),
        "n_source_days": n_days_src,
        "n_undated_trades": undated,
        "bootstrap": "iid resampling of trading days",
        "pass_count": passed,
        "pass_prob_pct": round(passed / n * 100.0, 2),
        "pass_prob_ci95_pct": [round(lo * 100.0, 2), round(hi * 100.0, 2)],
        "unresolved_pct": round(unresolved / n * 100.0, 2),
        "fail_prob_by_rule_pct": fail_by_rule,
        "median_day_of_failure_by_rule": median_fail_day,
        "median_days_to_pass": float(np.median(pass_days)) if pass_days else None,
        "most_common_failure": most_common,
        "most_common_failure_label": RULE_LABELS.get(most_common) if most_common else None,
        "open_trade_dip_pct": dip,
        "payout": payout,
        **({"phases": phase_results} if phase_results else {}),
        **({"source_urls": list(rules["source_urls"])} if rules.get("source_urls") else {}),
        "note": "Simulation of the supplied past trades under editable rule parameters. Not a forecast or recommendation.",
    }


def _trailing_basis(rules: dict) -> str:
    """'eod' and 'eod_realtime' both update the floor at the close."""
    basis = str(rules.get("trailing_basis", "eod")).lower()
    return "eod" if basis == "eod_realtime" else basis


def _phase_rules(base: dict, phase: dict) -> dict:
    """A later evaluation phase inherits the first phase's rules unless it overrides them."""
    merged = dict(base)
    merged.update(phase)
    merged.pop("additional_phases", None)
    return merged


def _withdrawal_ok(profit: float, w: Optional[dict]) -> bool:
    """Check whether the minimum withdrawal is available above a retained buffer
    and within an optional cap expressed as a share of profit."""
    if not w:
        return True
    available = profit - float(w.get("retain") or 0.0)
    share = w.get("profit_share")
    if share is not None:
        available = min(available, profit * float(share))
    minimum = float(w.get("minimum") or 0.0)
    if w.get("strict"):
        return available > minimum + 1e-9
    return available >= minimum - 1e-9


def _can_pass(balance, acct, target, day_no, min_days, best_day, cons) -> bool:
    """Pass requires profit >= target, minimum trading days, and the consistency rule."""
    if day_no < max(min_days, 1):
        return False
    profit = balance - acct
    if profit < target - 1e-9:
        return False
    if cons:
        cap = float(cons.get("cap", 0.0))
        kind = cons.get("type")
        if kind == "best_day_vs_target":
            # Best day must stay below cap x profit target; otherwise the target
            # rises to best_day / cap, i.e. profit must exceed best_day / cap.
            if cap > 0 and best_day >= cap * target and not (profit > best_day / cap + 1e-9):
                return False
        elif kind == "best_day_share_of_profit":
            if profit <= 0:
                return False
            if cons.get("strict"):
                # TPT: best day must be strictly below cap x total net profit.
                if not (best_day < cap * profit - 1e-12):
                    return False
            elif best_day > cap * profit + 1e-9:
                return False
    return True


def _phase_summary(label, rules, outcomes, seed) -> dict:
    n = len(outcomes)
    reached = sum(1 for o in outcomes if o != "not_reached")
    passed = sum(1 for o in outcomes if o == "pass")
    return {
        "label": label,
        "profit_target": float(rules["profit_target"]),
        "min_trading_days": int(rules.get("min_trading_days") or 0),
        "max_days": int(rules.get("max_days") or 60),
        "seed": int(seed),
        "pass_count": passed,
        "pass_prob_pct": round(passed / n * 100.0, 2) if n else None,
        "pass_given_reached_pct": round(passed / reached * 100.0, 2) if reached else None,
    }


def _simulate_evaluation(days, draws, rules: dict, acct: float, dip: float, active=None):
    """Run one evaluation phase from a fresh balance. Inactive paths keep no outcome."""
    max_days = draws.shape[1]
    target = float(rules["profit_target"])
    dll = rules.get("max_daily_loss")
    dll = None if dll is None else float(dll)
    dll_fails = bool(rules.get("daily_loss_fails", True))
    max_loss = float(rules["max_overall_loss"])
    mode = str(rules.get("drawdown_mode", "static")).lower()
    basis = _trailing_basis(rules)
    lock = rules.get("trailing_lock_level")
    lock = None if lock is None else float(lock)
    min_days = int(rules.get("min_trading_days") or 0)
    cons = rules.get("consistency")
    close_only = rules.get("breach_check", "intraday") == "eod"

    def low(bal: float) -> float:
        return bal - abs(bal) * dip / 100.0

    outcomes: List[str] = []
    event_day: List[int] = []
    for s in range(draws.shape[0]):
        if active is not None and active[s] != "pass":
            outcomes.append("not_reached")
            event_day.append(0)
            continue
        balance = acct
        peak_eod = acct          # highest end-of-day balance (or intraday peak)
        threshold = acct - max_loss
        best_day = 0.0
        result = "unresolved"
        day_done = 0
        for d in range(max_days):
            day_start = balance
            day_done = d + 1
            paused = False
            for p in days[draws[s, d]]:
                if paused:
                    break
                balance += p
                if mode == "trailing" and basis == "intraday":
                    peak_eod = max(peak_eod, balance)
                    threshold = peak_eod - max_loss
                    if lock is not None:
                        threshold = min(threshold, lock)
                # Overall loss: touching the threshold fails.
                if not close_only and low(balance) <= threshold + 1e-9:
                    result = "max_overall_loss"
                    break
                if not close_only and dll is not None and low(balance) <= day_start - dll + 1e-9:
                    if dll_fails:
                        result = "max_daily_loss"
                        break
                    balance = day_start - dll  # paused for the rest of the day
                    paused = True
                if not close_only and _can_pass(balance, acct, target, day_done, min_days, max(best_day, balance - day_start), cons):
                    result = "pass"
                    break
            if result != "unresolved":
                break
            if close_only:
                if low(balance) <= threshold + 1e-9:
                    result = "max_overall_loss"
                    break
                if dll is not None and low(balance) <= day_start - dll + 1e-9:
                    if dll_fails:
                        result = "max_daily_loss"
                        break
                    balance = day_start - dll
            day_pnl = balance - day_start
            best_day = max(best_day, day_pnl)
            if mode == "trailing" and basis == "eod":
                peak_eod = max(peak_eod, balance)
                threshold = peak_eod - max_loss
                if lock is not None:
                    threshold = min(threshold, lock)
            if _can_pass(balance, acct, target, day_done, min_days, best_day, cons):
                result = "pass"
                break
        # Horizon reached without passing or breaking a loss rule: unresolved
        # (reported as "time_limit" only when the horizon is a firm time limit).
        outcomes.append(result)
        event_day.append(day_done)

    return outcomes, event_day


def _simulate_payout(days, draws, outcomes, rules, funded, acct, dip, trades, seed) -> dict:
    """Continue each passing path into the funded phase and test first-payout eligibility."""
    n_sims, max_eval_days = draws.shape
    f_days = int(funded.get("max_days") or 60)
    rng = np.random.default_rng(int(seed) + 1)
    n_src = len(days)
    fdraws = rng.integers(0, n_src, size=(n_sims, f_days))

    start = funded.get("start_balance", "account_size")
    start_bal = acct if start == "account_size" else float(start)
    dll = funded.get("max_daily_loss")
    dll = None if dll is None else float(dll)
    dll_fails = bool(funded.get("daily_loss_fails", True))
    max_loss = float(funded["max_overall_loss"])
    mode = str(funded.get("drawdown_mode", "static")).lower()
    basis = _trailing_basis(funded)
    close_only = funded.get("breach_check", "intraday") == "eod"
    withdrawal = funded.get("withdrawal")
    f_min_days = int(funded.get("min_trading_days") or 0)
    lock = funded.get("trailing_lock_level")
    lock = None if lock is None else float(lock)
    need_days = int(funded.get("min_profitable_days") or 0)
    day_min = float(funded.get("profitable_day_min") or 0.0)
    min_profit = float(funded.get("min_profit") or 0.0)
    cal_needed = int(funded.get("min_calendar_days_after_first_trade") or 0)
    cons = funded.get("consistency")

    # Calendar days per trading day from the log, for calendar-day payout waits.
    cal_per_trading = 7.0 / 5.0
    ds = sorted({d for d in (_parse_date(getattr(t, "timestamp", None)) for t in trades) if d is not None})
    if len(ds) >= 2:
        cal_per_trading = max(1.0, (ds[-1] - ds[0]).days / (len(ds) - 1))
    trading_wait = math.ceil(cal_needed / cal_per_trading) if cal_needed else 0

    def low(bal: float) -> float:
        return bal - abs(bal) * dip / 100.0

    reached = 0
    failed = {"max_overall_loss": 0, "max_daily_loss": 0}
    unresolved = 0
    payout_days = []
    for s in range(n_sims):
        if outcomes[s] != "pass":
            continue
        bal = start_bal
        peak = start_bal
        threshold = start_bal - max_loss
        qual = 0
        best_day = 0.0
        state = "unresolved"
        for d in range(f_days):
            day_no = d + 1
            day_start = bal
            paused = False
            for p in days[fdraws[s, d]]:
                if paused:
                    break
                bal += p
                if mode == "trailing" and basis == "intraday":
                    peak = max(peak, bal)
                    threshold = peak - max_loss
                    if lock is not None:
                        threshold = min(threshold, lock)
                if not close_only and low(bal) <= threshold + 1e-9:
                    state = "max_overall_loss"
                    break
                if not close_only and dll is not None and low(bal) <= day_start - dll + 1e-9:
                    if dll_fails:
                        state = "max_daily_loss"
                        break
                    bal = day_start - dll
                    paused = True
            if state != "unresolved":
                break
            if close_only:
                if low(bal) <= threshold + 1e-9:
                    state = "max_overall_loss"
                elif dll is not None and low(bal) <= day_start - dll + 1e-9:
                    if dll_fails:
                        state = "max_daily_loss"
                    else:
                        bal = day_start - dll
            if state != "unresolved":
                break
            day_pnl = bal - day_start
            if day_pnl >= day_min and day_pnl > 0:
                qual += 1
            best_day = max(best_day, day_pnl)
            if mode == "trailing" and basis == "eod":
                peak = max(peak, bal)
                threshold = peak - max_loss
                if lock is not None:
                    threshold = min(threshold, lock)
            profit = bal - start_bal
            ok = (qual >= need_days and day_no >= trading_wait and profit >= min_profit - 1e-9
                  and profit > 0)
            if ok and f_min_days and day_no < f_min_days:
                ok = False
            if ok and withdrawal:
                ok = _withdrawal_ok(profit, withdrawal)
            if ok and cons:
                cap = float(cons.get("cap", 0.5))
                if cons.get("strict"):
                    ok = best_day < cap * profit - 1e-12
                else:
                    ok = best_day <= cap * profit + 1e-9
            if ok:
                state = "payout"
                payout_days.append(day_no)
                break
        if state == "payout":
            reached += 1
        elif state in failed:
            failed[state] += 1
        else:
            unresolved += 1

    passed = sum(1 for o in outcomes if o == "pass")
    lo, hi = wilson_interval(reached, n_sims)
    return {
        "label": funded.get("label"),
        "rules": {
            "start_balance": start_bal,
            "max_daily_loss": dll,
            "daily_loss_fails": dll_fails,
            "max_overall_loss": max_loss,
            "drawdown_mode": mode,
            "trailing_basis": basis if mode == "trailing" else None,
            "trailing_lock_level": lock,
            "min_profitable_days": need_days,
            "profitable_day_min": day_min,
            "min_profit": min_profit,
            "min_calendar_days_after_first_trade": cal_needed,
            "calendar_wait_trading_days": trading_wait,
            "calendar_days_per_trading_day": round(cal_per_trading, 4),
            "consistency": cons,
            "max_days": f_days,
            **({"withdrawal": dict(withdrawal)} if withdrawal else {}),
            **({"min_trading_days": f_min_days} if f_min_days else {}),
            **({"breach_check": "eod"} if close_only else {}),
        },
        "source_urls": list(funded.get("source_urls", [])),
        "checked_date": funded.get("checked_date"),
        "unverified": list(funded.get("unverified", [])),
        "passed_count": passed,
        "first_payout_count": reached,
        "first_payout_prob_pct": round(reached / n_sims * 100.0, 2),
        "first_payout_ci95_pct": [round(lo * 100.0, 2), round(hi * 100.0, 2)],
        "first_payout_given_pass_pct": round(reached / passed * 100.0, 2) if passed else None,
        "funded_fail_pct": {k: round(v / n_sims * 100.0, 2) for k, v in failed.items()},
        "funded_unresolved_pct": round(unresolved / n_sims * 100.0, 2),
        "median_funded_days_to_first_payout": float(np.median(payout_days)) if payout_days else None,
        "seed_funded": int(seed) + 1,
    }
