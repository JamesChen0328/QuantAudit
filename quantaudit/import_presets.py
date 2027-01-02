"""Validate and merge prop-firm preset intake files into prop_presets.json.

Usage:
    python3 -m quantaudit.import_presets --validate
    python3 -m quantaudit.import_presets path/to/intake.json --dry-run
    python3 -m quantaudit.import_presets path/to/intake.json [--update-existing] [--reviewed]
"""
from __future__ import annotations

import argparse
import copy
import datetime
import json
import math
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

STORE_PATH = Path(__file__).resolve().parent / "data" / "prop_presets.json"
SCREENING_PATH = Path(__file__).resolve().parents[1] / "validation" / "firm_screening.json"
KEY_RE = re.compile(r"^[a-z0-9_]+$")
ISO_DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
URL_RE = re.compile(r"^https?://.+")
CURRENCY_RE = re.compile(r"^[A-Z]{3}$")

BANNED_WORDS = (
    "real edge", "profitable", "proven", "safe", "guaranteed",
    "will pass", "go live", "buy", "sell", "invest", "recommend",
)

REQUIRED_PRESET_FIELDS = (
    "key", "firm", "program", "market", "label", "account_size", "profit_target",
    "max_daily_loss", "daily_loss_fails", "max_overall_loss", "drawdown_mode",
    "trailing_basis", "trailing_lock_level", "min_trading_days", "consistency",
    "max_days", "payout_available", "payout_unavailable_reason", "funded",
    "source_url", "source_urls", "checked_date", "history", "unverified",
    "not_modelled", "notes",
)

CORE_RULE_FIELDS = (
    "account_size", "profit_target", "max_daily_loss", "daily_loss_fails",
    "daily_loss_basis", "max_overall_loss", "drawdown_mode", "trailing_basis",
    "trailing_lock_level", "breach_check", "min_trading_days",
    "min_profitable_days", "profitable_day_min", "consistency", "max_days",
    "time_limit_days", "additional_phases", "funded", "payout_available",
)

ALLOWED_STATUS = ("active", "under_review", "retired")
ALLOWED_LINK_STATUS = ("ok", "unreachable", "redirected", "blocked")
ALLOWED_GATE_VALUES = ("pass", "fail", "unknown")
ALLOWED_OUTCOMES = ("keep", "update", "unverified", "review", "add")
REPUTATION_RE = re.compile(r"trustpilot|screening|reputation|review score|rating", re.I)


def _is_num(val) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def _check_consistency(prefix: str, cons, errs: List[str]) -> None:
    if cons is None:
        return
    if not isinstance(cons, dict):
        errs.append(f"{prefix}: consistency must be an object or null")
        return
    if cons.get("type") not in ("best_day_share_of_profit", "best_day_vs_target"):
        errs.append(f"{prefix}: invalid consistency.type {cons.get('type')!r}")
    cap = cons.get("cap")
    if not _is_num(cap) or cap <= 0 or cap > 1:
        errs.append(f"{prefix}: consistency.cap must be in (0, 1]")
    if "strict" in cons and not isinstance(cons["strict"], bool):
        errs.append(f"{prefix}: consistency.strict must be boolean")


def _check_text_hygiene(prefix: str, text: str, errs: List[str]) -> None:
    low = text.lower()
    if ("gr" + "ok") in low:
        errs.append(f"{prefix}: forbidden token in text")
    for w in BANNED_WORDS:
        if re.search(rf"\b{re.escape(w)}\b", low):
            errs.append(f"{prefix}: banned word '{w}' in user-facing text")


def _check_screening(key: str, scr, errs: List[str]) -> None:
    if scr is None:
        return
    if not isinstance(scr, dict):
        errs.append(f"{key}: screening must be an object or null")
        return
    for rf in ("score", "gates", "review_flags", "outcome", "checked_date", "evidence_links"):
        if rf not in scr:
            errs.append(f"{key}: screening.{rf} missing")
    score = scr.get("score")
    if score is not None and (not isinstance(score, int) or isinstance(score, bool) or not (0 <= score <= 100)):
        errs.append(f"{key}: screening.score must be integer 0..100 or null")
    gates = scr.get("gates")
    if not isinstance(gates, dict):
        errs.append(f"{key}: screening.gates must be an object")
    else:
        for g in ("active_and_documented", "pays_out", "relevant_and_usable"):
            if gates.get(g) not in ALLOWED_GATE_VALUES:
                errs.append(f"{key}: screening.gates.{g} must be in {ALLOWED_GATE_VALUES}")
    if scr.get("outcome") not in ALLOWED_OUTCOMES:
        errs.append(f"{key}: screening.outcome must be in {ALLOWED_OUTCOMES}")
    if not ISO_DATE_RE.match(str(scr.get("checked_date", ""))):
        errs.append(f"{key}: screening.checked_date must be YYYY-MM-DD")
    if not isinstance(scr.get("review_flags"), list):
        errs.append(f"{key}: screening.review_flags must be a list")
    ev = scr.get("evidence_links")
    if not isinstance(ev, list) or not all(isinstance(u, str) and URL_RE.match(u) for u in ev):
        errs.append(f"{key}: screening.evidence_links must be a list of http(s) URLs")


FUNDED_FIELDS = frozenset({
    "label", "start_balance", "max_daily_loss", "daily_loss_fails", "daily_loss_basis",
    "max_overall_loss", "drawdown_mode", "trailing_basis", "trailing_lock_level",
    "breach_check", "min_profit", "min_trading_days", "min_profitable_days",
    "profitable_day_min", "min_calendar_days_after_first_trade", "consistency",
    "withdrawal", "max_days", "source_urls", "checked_date", "unverified", "notes",
})
WITHDRAWAL_FIELDS = frozenset({"minimum", "retain", "profit_share", "max_amount", "strict"})
CONSISTENCY_FIELDS = frozenset({"type", "cap", "strict"})
KNOWN_PRESET_FIELDS = frozenset(REQUIRED_PRESET_FIELDS) | frozenset({
    "activation_fee", "activation_timing", "additional_phases", "breach_check", "challenge_fee", "change_log", "daily_loss_basis", "free_retry", "reset_fee",
    "last_reviewed", "min_profitable_days", "optional_daily_loss_limit", "phase_label",
    "profitable_day_min", "sources_meta", "status", "status_reason", "time_limit_days",
})
PAYOUT_FIELD_RE = re.compile(
    r"payout|funded|withdraw|reward|winning|min_profit|profitable|calendar|buffer|min_amount|profit_share|profit_split",
    re.I,
)
FUNDED_ALIASES = {
    "min_winning_days": "min_profitable_days",
    "winning_day_min": "profitable_day_min",
    "min_calendar_days": "min_calendar_days_after_first_trade",
}
WITHDRAWAL_ALIASES = {
    "min_amount": "minimum",
    "keep_buffer": "retain",
    "max_share_of_profit": "profit_share",
}


def _unknown_fields(prefix: str, obj: dict, allowed, errs: List[str], aliases=None) -> None:
    for f in obj:
        if f not in allowed:
            hint = ""
            if aliases and f in aliases:
                hint = f" (use '{aliases[f]}' in stored presets)"
            errs.append(f"{prefix}: unknown field '{f}'{hint}")


def _check_funded_fields(prefix: str, funded, errs: List[str]) -> None:
    if funded is None:
        return
    if not isinstance(funded, dict):
        errs.append(f"{prefix}: funded must be an object or null")
        return
    _unknown_fields(prefix, funded, FUNDED_FIELDS, errs, FUNDED_ALIASES)
    for name, allowed, aliases in (
        ("withdrawal", WITHDRAWAL_FIELDS, WITHDRAWAL_ALIASES),
        ("consistency", CONSISTENCY_FIELDS, None),
    ):
        obj = funded.get(name)
        if obj is None:
            continue
        if not isinstance(obj, dict):
            errs.append(f"{prefix}.{name} must be an object or null")
        else:
            _unknown_fields(f"{prefix}.{name}", obj, allowed, errs, aliases)


def _check_payout_locations(prefix: str, obj: dict, errs: List[str]) -> None:
    if "funded" in obj:
        _check_funded_fields(f"{prefix}: funded", obj["funded"], errs)
    phases = obj.get("additional_phases")
    if isinstance(phases, list):
        for i, ph in enumerate(phases):
            if isinstance(ph, dict):
                for f in ph:
                    if PAYOUT_FIELD_RE.search(str(f)) and f not in ("min_profitable_days", "profitable_day_min"):
                        errs.append(f"{prefix}: additional_phases[{i}]: unknown payout/funded field '{f}'")
    for f in obj:
        if f not in KNOWN_PRESET_FIELDS and PAYOUT_FIELD_RE.search(str(f)):
            errs.append(f"{prefix}: unknown payout/funded field '{f}'")


SNAKE_CASE_RE = re.compile(r"(?<!\w)[A-Za-z][A-Za-z0-9]*_+(?:[A-Za-z0-9]+_*[A-Za-z0-9]*|[A-Za-z0-9]+)(?!\w)")
TEXT_URL_RE = re.compile(r"https?://[^\s<>()]+", re.I)
PLAIN_TEXT_KEYS = frozenset({"notes", "unverified", "reason"})


def _check_plain_text(prefix: str, obj, errs: List[str]) -> None:
    """Reject snake_case identifiers in user-facing preset text, including nested history."""
    def check(path: str, value) -> None:
        if isinstance(value, str):
            # Source links may legitimately contain underscores in their addresses.
            visible = TEXT_URL_RE.sub("", value)
            found = list(dict.fromkeys(m.group(0) for m in SNAKE_CASE_RE.finditer(visible)))
            for token in found:
                errs.append(f"{path}: use plain language instead of field name '{token}' in user-facing text")
        elif isinstance(value, list):
            for i, item in enumerate(value):
                check(f"{path}[{i}]", item)

    if isinstance(obj, list):
        for i, item in enumerate(obj):
            _check_plain_text(f"{prefix}[{i}]", item, errs)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            path = f"{prefix}.{k}"
            if k in ("change_log", "screening", "sources_meta"):
                continue
            if k in PLAIN_TEXT_KEYS or k.endswith("_reason"):
                check(path, v)
            elif k == "not_modelled" and isinstance(v, list):
                for i, item in enumerate(v):
                    if isinstance(item, dict):
                        check(f"{path}[{i}].text", item.get("text"))
                    else:
                        _check_plain_text(f"{path}[{i}]", item, errs)
            elif isinstance(v, (dict, list)):
                _check_plain_text(path, v, errs)


PHASE_FIELDS = frozenset({
    "phase_label", "account_size", "profit_target", "max_daily_loss", "daily_loss_fails",
    "daily_loss_basis", "max_overall_loss", "drawdown_mode", "trailing_basis",
    "trailing_lock_level", "breach_check", "min_trading_days", "min_profitable_days",
    "profitable_day_min", "consistency", "max_days", "source_url", "checked_date",
})
HISTORY_FIELDS = frozenset({
    "label", "valid_from", "valid_to", "may_return_in_promotions", "rules", "changes",
    "source_url", "source_urls", "checked_date", "unverified", "not_modelled", "notes",
})
HISTORY_CHANGE_FIELDS = PHASE_FIELDS - {"phase_label", "source_url", "checked_date"}


def _check_metadata(prefix: str, obj: dict, errs: List[str]) -> None:
    if "source_url" in obj and (not isinstance(obj["source_url"], str) or not URL_RE.match(obj["source_url"])):
        errs.append(f"{prefix}.source_url must be an http(s) URL")
    if "checked_date" in obj and (not isinstance(obj["checked_date"], str) or not ISO_DATE_RE.match(obj["checked_date"])):
        errs.append(f"{prefix}.checked_date must be YYYY-MM-DD")


def _check_rule_fields(prefix: str, obj: dict, errs: List[str]) -> None:
    for name in ("account_size", "profit_target", "max_daily_loss", "max_overall_loss"):
        if name not in obj:
            continue
        value = obj[name]
        if name == "max_daily_loss" and value is None:
            continue
        if not _is_num(value) or value <= 0:
            errs.append(f"{prefix}.{name} must be > 0")
    if "daily_loss_fails" in obj and not isinstance(obj["daily_loss_fails"], bool):
        errs.append(f"{prefix}.daily_loss_fails must be boolean")
    for name, allowed in (
        ("daily_loss_basis", ("initial", "day_start")),
        ("drawdown_mode", ("static", "trailing")),
        ("trailing_basis", ("eod", "eod_realtime", "intraday")),
        ("breach_check", ("intraday", "eod")),
    ):
        if name in obj and obj[name] not in allowed:
            errs.append(f"{prefix}.{name} invalid")
    if obj.get("trailing_lock_level") is not None and not _is_num(obj["trailing_lock_level"]):
        errs.append(f"{prefix}.trailing_lock_level must be a number or null")
    for name, minimum in (("min_trading_days", 0), ("min_profitable_days", 0), ("max_days", 1)):
        if name in obj:
            value = obj[name]
            if not _is_num(value) or value < minimum or (isinstance(value, float) and not value.is_integer()):
                errs.append(f"{prefix}.{name} must be an integer >= {minimum}")
    if "profitable_day_min" in obj and (not _is_num(obj["profitable_day_min"]) or obj["profitable_day_min"] < 0):
        errs.append(f"{prefix}.profitable_day_min must be >= 0")
    if "consistency" in obj:
        _check_consistency(prefix, obj["consistency"], errs)


def _check_nested_formats(key: str, preset: dict, errs: List[str]) -> None:
    funded = preset.get("funded")
    if isinstance(funded, dict) and "start_balance" in funded:
        start = funded["start_balance"]
        if start != "account_size" and (not _is_num(start) or start < 0):
            errs.append(f"{key}: funded.start_balance must be >= 0 or 'account_size'")

    if "additional_phases" in preset:
        phases = preset["additional_phases"]
        if not isinstance(phases, list):
            errs.append(f"{key}: additional_phases must be a list")
        else:
            for i, phase in enumerate(phases):
                prefix = f"{key}: additional_phases[{i}]"
                if not isinstance(phase, dict):
                    errs.append(f"{prefix} must be an object")
                    continue
                _unknown_fields(prefix, phase, PHASE_FIELDS, errs)
                if "profit_target" not in phase:
                    errs.append(f"{prefix}: profit_target missing")
                if "phase_label" in phase and (not isinstance(phase["phase_label"], str) or not phase["phase_label"]):
                    errs.append(f"{prefix}.phase_label must be a non-empty string")
                _check_metadata(prefix, phase, errs)
                _check_rule_fields(prefix, phase, errs)

    history = preset.get("history")
    if not isinstance(history, list):
        errs.append(f"{key}: history must be a list")
        return
    for i, h in enumerate(history):
        prefix = f"{key}: history[{i}]"
        if not isinstance(h, dict):
            errs.append(f"{prefix} must be an object")
            continue
        _unknown_fields(prefix, h, HISTORY_FIELDS, errs)
        for name in ("label", "source_urls", "checked_date"):
            if name not in h:
                errs.append(f"{prefix}: {name} missing")
        if "label" in h and (not isinstance(h["label"], str) or not h["label"]):
            errs.append(f"{prefix}.label must be a non-empty string")
        forms = [name for name in ("rules", "changes") if name in h]
        if len(forms) != 1:
            errs.append(f"{prefix} must contain exactly one of 'rules' or 'changes'")
        for name in forms:
            if not isinstance(h[name], dict):
                errs.append(f"{prefix}.{name} must be an object")
        if isinstance(h.get("changes"), dict):
            _unknown_fields(f"{prefix}.changes", h["changes"], HISTORY_CHANGE_FIELDS, errs)
            _check_rule_fields(f"{prefix}.changes", h["changes"], errs)
        _check_metadata(prefix, h, errs)
        if "source_urls" in h:
            urls = h["source_urls"]
            if not isinstance(urls, list) or not urls or not all(isinstance(u, str) and URL_RE.match(u) for u in urls):
                errs.append(f"{prefix}.source_urls must be a non-empty list of http(s) URLs")
        for name in ("valid_from", "valid_to"):
            if h.get(name) is not None and (not isinstance(h[name], str) or not ISO_DATE_RE.match(h[name])):
                errs.append(f"{prefix}.{name} must be YYYY-MM-DD or null")


def _check_additional_fees(key: str, preset: dict, errs: List[str]) -> None:
    challenge = preset.get("challenge_fee")
    currency = challenge.get("currency") if isinstance(challenge, dict) else None
    for name in ("reset_fee", "activation_fee"):
        fee = preset.get(name)
        if fee is None:
            continue
        prefix = f"{key}: {name}"
        if not isinstance(fee, dict):
            errs.append(f"{prefix} must be an object or null")
            continue
        _unknown_fields(prefix, fee, {"amount", "currency", "source_url", "checked_date", "notes"}, errs)
        amount = fee.get("amount")
        if not _is_num(amount) or not math.isfinite(amount) or amount < 0:
            errs.append(f"{prefix}.amount must be >= 0")
        cur = fee.get("currency")
        if not isinstance(cur, str) or not CURRENCY_RE.match(cur):
            errs.append(f"{prefix}.currency must be 3-letter ISO code")
        elif currency is not None and cur != currency:
            errs.append(f"{prefix}.currency must match challenge_fee.currency")
        _check_metadata(prefix, fee, errs)
        if "notes" in fee:
            if not isinstance(fee["notes"], str):
                errs.append(f"{prefix}.notes must be a string")
            else:
                _check_text_hygiene(f"{prefix}.notes", fee["notes"], errs)

    if "activation_timing" in preset and preset["activation_timing"] not in (
        "first_evaluation_phase", "all_evaluation_phases"
    ):
        errs.append(f"{key}: activation_timing must be 'first_evaluation_phase' or 'all_evaluation_phases'")

    retry = preset.get("free_retry")
    if retry is not None:
        prefix = f"{key}: free_retry"
        if not isinstance(retry, dict):
            errs.append(f"{prefix} must be an object or null")
            return
        _unknown_fields(prefix, retry, {"count", "type", "source_url", "checked_date", "notes"}, errs)
        kind = retry.get("type")
        count = retry.get("count")
        if kind not in ("included", "conditional"):
            errs.append(f"{prefix}.type must be 'included' or 'conditional'")
        valid_count = isinstance(count, int) and not isinstance(count, bool) and count >= 1
        if "count" not in retry or not (valid_count or (kind == "conditional" and count is None)):
            errs.append(f"{prefix}.count must be a positive integer (or null for conditional retries)")
        _check_metadata(prefix, retry, errs)
        if "notes" in retry:
            if not isinstance(retry["notes"], str):
                errs.append(f"{prefix}.notes must be a string")
            else:
                _check_text_hygiene(f"{prefix}.notes", retry["notes"], errs)


def validate_preset(key: str, preset: dict) -> List[str]:
    errs: List[str] = []
    if not isinstance(preset, dict):
        return [f"{key}: preset must be a JSON object"]
    if not KEY_RE.match(key):
        errs.append(f"{key}: key must match ^[a-z0-9_]+$")
    if preset.get("key") != key:
        errs.append(f"{key}: preset['key'] ({preset.get('key')!r}) must match map key")

    for field in REQUIRED_PRESET_FIELDS:
        if field not in preset:
            errs.append(f"{key}: missing required field '{field}'")
    if errs:
        return errs

    for sf in ("firm", "program", "label"):
        if not isinstance(preset[sf], str) or not preset[sf].strip():
            errs.append(f"{key}: '{sf}' must be a non-empty string")
    if preset["market"] not in ("futures", "cfd", "crypto"):
        errs.append(f"{key}: market must be 'futures', 'cfd' or 'crypto'")

    status = preset.get("status", "active")
    if status not in ALLOWED_STATUS:
        errs.append(f"{key}: status must be in {ALLOWED_STATUS}")
    if preset.get("last_reviewed") is not None and not ISO_DATE_RE.match(str(preset["last_reviewed"])):
        errs.append(f"{key}: last_reviewed must be YYYY-MM-DD or null")
    if preset.get("status_reason") is not None and (not isinstance(preset["status_reason"], str) or not preset["status_reason"].strip()):
        errs.append(f"{key}: status_reason must be a non-empty string or null")

    for nf in ("account_size", "profit_target", "max_overall_loss"):
        if not _is_num(preset[nf]) or preset[nf] <= 0:
            errs.append(f"{key}: '{nf}' must be > 0")
    if preset["max_daily_loss"] is not None and (not _is_num(preset["max_daily_loss"]) or preset["max_daily_loss"] <= 0):
        errs.append(f"{key}: max_daily_loss must be > 0 or null")
    if not isinstance(preset["daily_loss_fails"], bool):
        errs.append(f"{key}: daily_loss_fails must be boolean")
    if preset.get("daily_loss_basis", "initial") not in ("initial", "day_start"):
        errs.append(f"{key}: daily_loss_basis must be 'initial' or 'day_start'")
    if preset["drawdown_mode"] not in ("static", "trailing"):
        errs.append(f"{key}: drawdown_mode must be 'static' or 'trailing'")
    if preset["trailing_basis"] not in ("eod", "eod_realtime", "intraday"):
        errs.append(f"{key}: trailing_basis must be 'eod', 'eod_realtime', or 'intraday'")
    if preset.get("breach_check", "intraday") not in ("intraday", "eod"):
        errs.append(f"{key}: breach_check must be 'intraday' or 'eod'")
    if not isinstance(preset["min_trading_days"], int) or isinstance(preset["min_trading_days"], bool) or preset["min_trading_days"] < 0:
        errs.append(f"{key}: min_trading_days must be an integer >= 0")
    if "min_profitable_days" in preset and (not isinstance(preset["min_profitable_days"], int) or preset["min_profitable_days"] < 0):
        errs.append(f"{key}: min_profitable_days must be an integer >= 0")
    if "profitable_day_min" in preset and (not _is_num(preset["profitable_day_min"]) or preset["profitable_day_min"] < 0):
        errs.append(f"{key}: profitable_day_min must be >= 0")
    if not isinstance(preset["max_days"], int) or isinstance(preset["max_days"], bool) or preset["max_days"] < 1:
        errs.append(f"{key}: max_days must be an integer >= 1")
    _check_consistency(key, preset["consistency"], errs)

    _check_payout_locations(key, preset, errs)
    _check_nested_formats(key, preset, errs)
    history = preset.get("history")
    if isinstance(history, list):
        for i, h in enumerate(history):
            if not isinstance(h, dict):
                continue
            for part in ("rules", "changes"):
                if isinstance(h.get(part), dict):
                    _check_payout_locations(f"{key}: history[{i}].{part}", h[part], errs)
            if "funded" in h:
                _check_funded_fields(f"{key}: history[{i}].funded", h["funded"], errs)

    # Payout availability consistency
    pa = preset["payout_available"]
    reason = preset["payout_unavailable_reason"]
    funded = preset["funded"]
    if not isinstance(pa, bool):
        errs.append(f"{key}: payout_available must be boolean")
    elif pa:
        if reason is not None:
            errs.append(f"{key}: payout_unavailable_reason must be null when payout_available is true")
        if not isinstance(funded, dict):
            errs.append(f"{key}: funded rules must be present when payout_available is true")
        else:
            for rf in ("label", "start_balance", "max_overall_loss", "drawdown_mode", "trailing_basis", "max_days", "source_urls", "checked_date"):
                if rf not in funded:
                    errs.append(f"{key}: funded.{rf} missing")
            if funded.get("checked_date") and not ISO_DATE_RE.match(str(funded["checked_date"])):
                errs.append(f"{key}: funded.checked_date must be YYYY-MM-DD")
            if funded.get("daily_loss_basis", "initial") not in ("initial", "day_start"):
                errs.append(f"{key}: funded.daily_loss_basis must be 'initial' or 'day_start'")
    else:
        if not isinstance(reason, str) or not reason.strip():
            errs.append(f"{key}: payout_unavailable_reason required when payout_available is false")

    # Optional challenge_fee
    fee = preset.get("challenge_fee")
    if fee is not None:
        if not isinstance(fee, dict):
            errs.append(f"{key}: challenge_fee must be an object or null")
        else:
            if not _is_num(fee.get("amount")) or fee["amount"] <= 0:
                errs.append(f"{key}: challenge_fee.amount must be > 0")
            if not isinstance(fee.get("currency"), str) or not CURRENCY_RE.match(fee["currency"]):
                errs.append(f"{key}: challenge_fee.currency must be 3-letter ISO code")
            if fee.get("billing") not in ("one-off", "monthly"):
                errs.append(f"{key}: challenge_fee.billing must be 'one-off' or 'monthly'")
            if not isinstance(fee.get("source_url"), str) or not URL_RE.match(fee["source_url"]):
                errs.append(f"{key}: challenge_fee.source_url must be an http(s) URL")
            if not isinstance(fee.get("checked_date"), str) or not ISO_DATE_RE.match(fee["checked_date"]):
                errs.append(f"{key}: challenge_fee.checked_date must be YYYY-MM-DD")

    _check_additional_fees(key, preset, errs)

    # Sources & dates
    if not isinstance(preset["source_url"], str) or not URL_RE.match(preset["source_url"]):
        errs.append(f"{key}: source_url must be an http(s) URL")
    if not isinstance(preset["source_urls"], list) or not preset["source_urls"] or not all(isinstance(u, str) and URL_RE.match(u) for u in preset["source_urls"]):
        errs.append(f"{key}: source_urls must be a non-empty list of http(s) URLs")
    if not isinstance(preset["checked_date"], str) or not ISO_DATE_RE.match(preset["checked_date"]):
        errs.append(f"{key}: checked_date must be YYYY-MM-DD")

    # Optional sources_meta
    if "sources_meta" in preset:
        sm = preset["sources_meta"]
        if not isinstance(sm, list):
            errs.append(f"{key}: sources_meta must be a list")
        else:
            for idx, entry in enumerate(sm):
                if not isinstance(entry, dict):
                    errs.append(f"{key}: sources_meta[{idx}] must be an object")
                    continue
                if not isinstance(entry.get("url"), str) or not URL_RE.match(entry["url"]):
                    errs.append(f"{key}: sources_meta[{idx}].url must be an http(s) URL")
                if not ISO_DATE_RE.match(str(entry.get("last_checked", ""))):
                    errs.append(f"{key}: sources_meta[{idx}].last_checked must be YYYY-MM-DD")
                if entry.get("link_status") not in ALLOWED_LINK_STATUS:
                    errs.append(f"{key}: sources_meta[{idx}].link_status must be in {ALLOWED_LINK_STATUS}")

    # Optional change_log
    if "change_log" in preset:
        cl = preset["change_log"]
        if not isinstance(cl, list):
            errs.append(f"{key}: change_log must be a list")
        else:
            for idx, entry in enumerate(cl):
                if not isinstance(entry, dict):
                    errs.append(f"{key}: change_log[{idx}] must be an object")
                    continue
                for rf in ("date", "field", "old", "new", "source"):
                    if rf not in entry:
                        errs.append(f"{key}: change_log[{idx}].{rf} missing")
                if not ISO_DATE_RE.match(str(entry.get("date", ""))):
                    errs.append(f"{key}: change_log[{idx}].date must be YYYY-MM-DD")
                if not isinstance(entry.get("source"), str) or not URL_RE.match(entry["source"]):
                    errs.append(f"{key}: change_log[{idx}].source must be an http(s) URL")

    # Screening is internal: it lives in validation/firm_screening.json, never in the public store.
    if "screening" in preset:
        errs.append(f"{key}: screening must not be stored in the public preset file (the importer moves it to validation/firm_screening.json)")

    # Public status_reason must be neutral.
    sr = preset.get("status_reason")
    if isinstance(sr, str) and REPUTATION_RE.search(sr):
        errs.append(f"{key}: status_reason must be neutral; keep reputational notes in validation/firm_screening.json")

    # not_modelled
    nm = preset["not_modelled"]
    if not isinstance(nm, list) or not nm:
        errs.append(f"{key}: not_modelled must be a non-empty list")
    else:
        for idx, item in enumerate(nm):
            if not isinstance(item, dict):
                errs.append(f"{key}: not_modelled[{idx}] must be an object")
                continue
            if item.get("status") not in ("not_modelled", "unconfirmed", "approximated"):
                errs.append(f"{key}: not_modelled[{idx}].status invalid")
            if item.get("scope") not in ("all", "evaluation", "funded", "payout", "legacy"):
                errs.append(f"{key}: not_modelled[{idx}].scope invalid")
            txt = item.get("text", "")
            if not isinstance(txt, str) or not txt.strip():
                errs.append(f"{key}: not_modelled[{idx}].text required")
            else:
                _check_text_hygiene(f"{key}.not_modelled[{idx}]", txt, errs)

    if isinstance(preset["notes"], str):
        _check_text_hygiene(f"{key}.notes", preset["notes"], errs)
    _check_plain_text(key, preset, errs)
    return errs


def validate_store(store: dict) -> List[str]:
    errs: List[str] = []
    for rf in ("schema_version", "updated_date", "default_presets", "presets"):
        if rf not in store:
            errs.append(f"store missing required top-level field '{rf}'")
    if errs:
        return errs
    if not ISO_DATE_RE.match(str(store["updated_date"])):
        errs.append("store.updated_date must be YYYY-MM-DD")
    presets = store["presets"]
    if not isinstance(presets, dict) or not presets:
        errs.append("store.presets must be a non-empty object")
        return errs
    for dk in store["default_presets"]:
        if dk not in presets:
            errs.append(f"default_presets references unknown key '{dk}'")
    for k, v in presets.items():
        errs.extend(validate_preset(k, v))
    return errs


def _archive_changes(old_preset: dict, new_preset: dict) -> Tuple[dict, List[dict]]:
    """Archive old core rule set into history and build change_log entries when core rules changed."""
    changed_fields = [
        f for f in CORE_RULE_FIELDS
        if old_preset.get(f) != new_preset.get(f)
    ]
    if not changed_fields:
        return new_preset, []

    merged = copy.deepcopy(new_preset)
    date_str = str(new_preset.get("checked_date") or datetime.date.today().isoformat())
    source = str(new_preset.get("source_url"))

    # Archive previous rule set into history with valid_from/valid_to
    history = list(old_preset.get("history", []))
    archived_rules = {f: copy.deepcopy(old_preset[f]) for f in CORE_RULE_FIELDS if f in old_preset}
    history.append({
        "label": f"{old_preset.get('label', old_preset['key'])} (prior to {date_str})",
        "valid_from": old_preset.get("checked_date"),
        "valid_to": date_str,
        "rules": archived_rules,
        "source_urls": list(old_preset.get("source_urls", [old_preset["source_url"]])),
        "checked_date": str(old_preset.get("checked_date", date_str)),
        "notes": f"Archived automatically when rules were updated on {date_str}.",
    })
    merged["history"] = history

    # Append to change_log
    change_log = list(old_preset.get("change_log", []))
    new_entries = []
    for f in changed_fields:
        entry = {
            "date": date_str,
            "field": f,
            "old": copy.deepcopy(old_preset.get(f)),
            "new": copy.deepcopy(new_preset.get(f)),
            "source": source,
        }
        change_log.append(entry)
        new_entries.append(entry)
    merged["change_log"] = change_log
    return merged, new_entries


def import_intake_file(
    intake_path: Path,
    *,
    store_path: Path = STORE_PATH,
    update_existing: bool = False,
    reviewed: bool = False,
    dry_run: bool = False,
    screening_path: Optional[Path] = None,
) -> Tuple[List[str], List[str]]:
    """Validate an intake JSON file and merge presets into the shared store.

    Refuses to retire or mark down ('under_review') an existing preset unless
    reviewed=True is explicitly passed.
    """
    intake = json.loads(intake_path.read_text(encoding="utf-8"))
    incoming: Dict[str, dict] = intake["presets"] if isinstance(intake, dict) and "presets" in intake else intake
    if not isinstance(incoming, dict) or not incoming:
        return [], ["Intake file must be a JSON object with a non-empty 'presets' map."]

    store = json.loads(store_path.read_text(encoding="utf-8"))
    errors: List[str] = []
    added: List[str] = []

    screening_in: Dict[str, dict] = {}
    if isinstance(intake, dict) and isinstance(intake.get("screening"), dict):
        screening_in.update(intake["screening"])
    cleaned: Dict[str, dict] = {}
    for k, v in incoming.items():
        if isinstance(v, dict) and "screening" in v:
            v = dict(v)
            scr = v.pop("screening")
            if scr is not None:
                screening_in[k] = scr
        cleaned[k] = v
    incoming = cleaned
    for k, scr in screening_in.items():
        _check_screening(k, scr, errors)

    for k, v in incoming.items():
        errors.extend(validate_preset(k, v))
        if k in store["presets"]:
            if not update_existing:
                errors.append(f"{k}: already exists in store (pass --update-existing to overwrite)")
                continue
            old_status = store["presets"][k].get("status", "active")
            new_status = v.get("status", "active")
            if new_status in ("retired", "under_review") and new_status != old_status and not reviewed:
                errors.append(
                    f"{k}: refusing to change status from '{old_status}' to '{new_status}' "
                    "without explicit --reviewed approval flag"
                )

    if errors:
        return [], errors

    for k, v in incoming.items():
        if k in store["presets"] and update_existing:
            merged, _ = _archive_changes(store["presets"][k], v)
            store["presets"][k] = merged
        else:
            store["presets"][k] = v
        added.append(k)

    store["updated_date"] = datetime.date.today().isoformat()
    store_errors = validate_store(store)
    if store_errors:
        return [], store_errors

    if not dry_run:
        store_path.write_text(json.dumps(store, indent=2) + "\n", encoding="utf-8")
        if screening_in and screening_path is not None:
            screening_path = Path(screening_path)
            data = {"firms": {}}
            if screening_path.exists():
                data = json.loads(screening_path.read_text(encoding="utf-8"))
            data.setdefault("firms", {}).update(screening_in)
            screening_path.parent.mkdir(parents=True, exist_ok=True)
            screening_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return added, []


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Validate and import prop-firm presets into prop_presets.json.")
    ap.add_argument("intake", nargs="?", type=Path, help="Path to intake JSON file")
    ap.add_argument("--store", type=Path, default=STORE_PATH, help="Path to prop_presets.json")
    ap.add_argument("--validate", action="store_true", help="Validate the store and exit non-zero on any error (CI gate)")
    ap.add_argument("--update-existing", action="store_true", help="Allow updating existing preset keys (archives old rules to history)")
    ap.add_argument("--reviewed", action="store_true", help="Explicit approval flag required to retire or mark down an existing preset")
    ap.add_argument("--dry-run", action="store_true", help="Validate without writing to the store")
    ap.add_argument("--screening", type=Path, default=None, help="Internal screening file (default: validation/firm_screening.json beside the package)")
    args = ap.parse_args(argv)

    if args.validate:
        store = json.loads(args.store.read_text(encoding="utf-8"))
        errs = validate_store(store)
        sp = args.screening or (SCREENING_PATH if Path(args.store).resolve() == STORE_PATH.resolve() else None)
        if sp is not None and Path(sp).exists():
            sdata = json.loads(Path(sp).read_text(encoding="utf-8"))
            for k, scr in (sdata.get("firms") or {}).items():
                _check_screening(k, scr, errs)
        if errs:
            for e in errs:
                print(f"ERROR: {e}", file=sys.stderr)
            return 1
        print(f"OK: {len(store['presets'])} presets valid in {args.store}")
        return 0

    if args.intake is None:
        ap.error("provide an intake JSON path or pass --validate")

    added, errors = import_intake_file(
        args.intake,
        store_path=args.store,
        update_existing=args.update_existing,
        reviewed=args.reviewed,
        dry_run=args.dry_run,
        screening_path=args.screening or (SCREENING_PATH if Path(args.store).resolve() == STORE_PATH.resolve() else None),
    )
    if errors:
        for e in errors:
            print(f"ERROR: {e}", file=sys.stderr)
        return 1
    action = "Validated (dry-run)" if args.dry_run else "Imported"
    print(f"{action} {len(added)} preset(s): {', '.join(added)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
