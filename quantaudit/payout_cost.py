"""Estimated gross preset fees over repeated independent attempts until a first payout."""

from __future__ import annotations

import ast
import functools
import inspect
import math
import textwrap
import re
from collections import Counter, defaultdict
from decimal import Decimal
from typing import Optional

import numpy as np

from . import propfirm as pf

MIN_PAYOUT_PROBABILITY = 0.0001
BILLING_PERIOD_DAYS = 30

INDEPENDENCE = (
    "This estimate assumes that every attempt is independent, starts from the beginning, "
    "and has the same fees and the same probability of reaching a first payout."
)
UNRESOLVED = (
    "Paths that end the simulation without a result are treated as unsuccessful attempts, "
    "followed by a new attempt."
)
DISCLAIMER = "Statistical estimate based on past trades. Not a forecast or financial advice."

def _number(value) -> Optional[float]:
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, (int, float, np.integer, np.floating)):
        return None
    try:
        v = float(value)
    except (OverflowError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _money(value):
    return None if value is None else round(float(value) + 0.0, 2)


def _dec(value) -> Decimal:
    d = Decimal(str(float(value)))
    return d


def _resolve(preset):
    if isinstance(preset, str):
        rules = pf.PROP_FIRM_PRESETS.get(preset)
        return preset, rules
    if isinstance(preset, dict):
        return preset.get("key") or preset.get("preset"), preset
    return None, None


def _texts(rules: dict) -> list[tuple[str, str]]:
    fee = rules.get("challenge_fee")
    funded = rules.get("funded") if isinstance(rules.get("funded"), dict) else {}
    out = []
    if isinstance(fee, dict) and isinstance(fee.get("notes"), str):
        out.append(("challenge_fee.notes", fee["notes"]))
    if isinstance(rules.get("notes"), str):
        out.append(("notes", rules["notes"]))
    if isinstance(funded.get("notes"), str):
        out.append(("funded.notes", funded["notes"]))
    for i, entry in enumerate(rules.get("not_modelled") or []):
        if not isinstance(entry, dict):
            continue
        if entry.get("scope") == "legacy" or entry.get("status") == "unconfirmed":
            continue
        if isinstance(entry.get("text"), str):
            out.append((f"not_modelled[{i}].text", entry["text"]))
    return out


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]


def _recorded_notes(rules: dict) -> list[str]:
    out = []
    for source, text in _texts(rules):
        for sentence in _sentences(text):
            if source == "challenge_fee.notes" or re.search(
                r"\bfees?\b|refund|retr(?:y|ies)|subscription", sentence, re.I
            ):
                if sentence not in out:
                    out.append(sentence)
    return out


def _parse_extra(value, currency: str):
    """Return (amount, error code). Additional fees use the challenge currency."""
    cur = currency
    amount = value
    if isinstance(value, dict):
        amount = value.get("amount")
        cur = value.get("currency", currency)
    v = _number(amount)
    if v is None or v < 0:
        return None, "invalid_fee"
    if cur != currency:
        return None, "currency_mismatch"
    return v, None


def _fees(rules: dict, reset_override=None, activation_override=None):
    reasons = []
    assumptions = []

    def fail(code, message, field):
        reasons.append({"code": code, "message": message, "field": field})

    fee = rules.get("challenge_fee")
    if fee is None:
        fail("missing_fee", "No challenge fee is recorded for this preset.", "challenge_fee")
        return None, reasons, assumptions
    if not isinstance(fee, dict):
        fail("invalid_fee", "The recorded challenge fee is invalid.", "challenge_fee")
        return None, reasons, assumptions
    f = _number(fee.get("amount"))
    currency = fee.get("currency")
    billing = fee.get("billing")
    if (
        f is None or f < 0
        or not isinstance(currency, str) or not re.fullmatch(r"[A-Z]{3}", currency)
        or billing not in ("one-off", "monthly")
    ):
        fail("invalid_fee", "The recorded challenge fee is invalid.", "challenge_fee")
        return None, reasons, assumptions

    funded = rules.get("funded") if isinstance(rules.get("funded"), dict) else {}

    def extras(candidates, override, override_name):
        if override is not None:
            candidates = [(override_name, override)]
        values = []
        sources = []
        for source, value in candidates:
            if value is None:
                continue
            amount, error = _parse_extra(value, currency)
            if error == "currency_mismatch":
                fail(error, f"The fee in {source} uses a different currency; no conversion is applied.", source)
            elif error:
                fail(error, f"The recorded fee in {source} is invalid.", source)
            else:
                values.append(amount)
                sources.append(source)
        if values and any(v != values[0] for v in values[1:]):
            fail("conflicting_fees", f"Conflicting fees are recorded in {', '.join(sources)}.", sources[0])
        return (values[0], sources[0]) if values else (None, None)

    retry, retry_source = extras(
        [("reset_fee", rules.get("reset_fee")), ("retry_fee", rules.get("retry_fee"))],
        reset_override, "override.reset_fee",
    )
    if retry is None and not any(
        x["field"] in ("reset_fee", "retry_fee", "override.reset_fee") for x in reasons
    ):
        retry = f
        retry_source = "assumed_full_fee"
        assumptions.append("No reset fee is recorded, so each retry is assumed to cost the full challenge fee.")

    activation, activation_source = extras(
        [("activation_fee", rules.get("activation_fee"))],
        activation_override, "override.activation_fee",
    )
    if activation_override is None and rules.get("activation_fee") is None:
        activation = 0.0
        activation_source = "not_recorded"
        assumptions.append(
            "No activation fee amount is recorded, so no activation fee was added; "
            "the firm may still charge one."
        )

    timing = rules.get("activation_timing", "all_evaluation_phases")
    if timing not in ("first_evaluation_phase", "all_evaluation_phases"):
        fail("invalid_fee", "The recorded activation timing is invalid.", "activation_timing")

    free = rules.get("free_retry")
    free_count = 0
    free_type = None
    if free is not None:
        if not isinstance(free, dict):
            fail("invalid_free_retry", "The recorded free-retry rule is invalid.", "free_retry")
        else:
            free_type = free.get("type")
            count = free.get("count")
            valid = isinstance(count, int) and not isinstance(count, bool) and count >= 1
            if free_type == "included" and valid:
                free_count = count
                assumptions.append(
                    f"Each purchase includes {count} free "
                    + ("retry" if count == 1 else "retries")
                    + " after an unsuccessful evaluation. Free retries pay no starting or monthly subscription fee, "
                    "but activation is charged if the free retry passes. A funded-phase failure ends any remaining free retries."
                )
                assumptions.append(
                    "Free retries are estimated with the same simulated probabilities as other attempts; "
                    "the actual probability may differ if the firm changes the rules for a free retry."
                )
            elif free_type == "conditional" and (count is None or valid):
                assumptions.append(
                    "Conditional free retries are not included in this estimate, so the actual fees may be lower."
                )
            else:
                fail("invalid_free_retry", "The recorded free-retry rule is invalid.", "free_retry")

    first_phase = timing == "first_evaluation_phase"
    resolved = {
        "challenge_fee": f,
        "retry_fee": retry,
        "retry_fee_source": retry_source,
        "activation_fee": activation,
        "activation_fee_source": activation_source,
        "activation_timing": "first_evaluation_phase" if first_phase else "all_evaluation_phases",
        "funded_retry_fee": f,
        "free_retry_count": free_count,
        "free_retry_type": free_type,
        "billing_period_days": BILLING_PERIOD_DAYS if billing == "monthly" else None,
        "source_url": fee.get("source_url"),
        "checked_date": fee.get("checked_date"),
        "currency": currency,
        "billing": billing,
    }
    return resolved, reasons, assumptions


def billing_periods(days: int, calendar_days_per_trading_day: float) -> int:
    """Whole 30-day periods paid in advance; the first trading day is calendar day 0."""
    return 1 + int(math.floor((int(days) - 1) * float(calendar_days_per_trading_day)
                               / BILLING_PERIOD_DAYS + 1e-9))


def _cdf(k: int, p: float) -> float:
    if p >= 1:
        return 1.0
    return -math.expm1(k * math.log1p(-p))


def _attempt_quantile(p: float, q: float) -> int:
    if p >= 1:
        return 1
    k = max(1, math.ceil(math.log1p(-q) / math.log1p(-p)))
    while k > 1 and _cdf(k - 1, p) + 1e-12 >= q:
        k -= 1
    while _cdf(k, p) + 1e-12 < q:
        k += 1
    return k


def _integer_units(values):
    """Convert decimal currency amounts to integers sharing one unit."""
    ds = [Decimal(v) for v in values]
    exponents = [d.normalize().as_tuple().exponent if d != 0 else 0 for d in ds]
    exponent = min([0] + [int(e) for e in exponents])
    scale = Decimal(10) ** (-exponent)
    return [int(d * scale) for d in ds], scale


def _cost_quantiles(f, r, p, groups, free_count=0):
    """Groups are {(kind, recurring cost, activation cost): probability}."""
    groups = {k: v for k, v in groups.items() if v > 0}
    levels = (0.5, 0.9)
    if not groups:
        return [None, None], "unavailable"

    def next_fee(kind):
        return r if kind == "evaluation_failure" else f

    successes = [(rec + act) for (kind, rec, act) in groups if kind == "success"]
    failures = [(rec + act + _dec(next_fee(kind))) for (kind, rec, act) in groups if kind != "success"]
    if free_count == 0 and len(set(successes)) == 1 and len(set(failures)) <= 1:
        success = float(successes[0])
        failure = float(failures[0]) if failures else 0.0
        return [
            f + (_attempt_quantile(p, q) - 1) * failure + success for q in levels
        ], "geometric"

    keys = list(groups)
    raw = [_dec(f), _dec(r)]
    for kind, rec, act in keys:
        raw.extend([rec, act])
    if max(abs(v) for v in raw) > Decimal("1e12"):
        return [None, None], "unavailable"
    exponents = [int(d.normalize().as_tuple().exponent) for d in raw if d != 0]
    if exponents and min(exponents) < -4:
        return [None, None], "unavailable"
    units, scale = _integer_units(raw)
    divisor = functools.reduce(math.gcd, units) or 1
    units = [u // divisor for u in units]
    fd, rd = units[:2]
    transitions = []
    for i, (kind, _, _) in enumerate(keys):
        rec, act = units[2 + 2 * i:4 + 2 * i]
        transitions.append((kind, rec, act, groups[keys[i]]))

    def merge(xs, states, ps):
        x = np.concatenate(xs).astype(np.int64)
        st = np.concatenate(states).astype(np.int64)
        pr = np.concatenate(ps).astype(float)
        if len(x) == 0:
            return x, st, pr
        order = np.lexsort((st, x))
        x, st, pr = x[order], st[order], pr[order]
        changed = np.ones(len(x), dtype=bool)
        changed[1:] = (x[1:] != x[:-1]) | (st[1:] != st[:-1])
        idx = np.flatnonzero(changed)
        return x[idx], st[idx], np.add.reduceat(pr, idx)

    # State encodes remaining free retries and whether the current attempt is free.
    # Even state: paid current attempt; odd state: free current attempt.
    paid_state = free_count * 2
    active_x = np.array([fd], dtype=np.int64)
    active_s = np.array([paid_state], dtype=np.int64)
    active_p = np.array([1.0])
    done_x = np.empty(0, dtype=np.int64)
    done_s = np.empty(0, dtype=np.int64)
    done_p = np.empty(0, dtype=float)
    result = [None, None]
    minimum = min(act for _, _, act, _ in transitions)
    work = 0
    iteration = 0

    while len(active_x):
        iteration += 1
        work += len(active_x) * len(transitions)
        if work > 20_000_000 or len(active_x) > 100_000 or len(done_x) > 100_000:
            break
        nx, ns, npb = [], [], []
        dx, dp = [done_x], [done_p]
        is_free = (active_s % 2) == 1
        remaining_free = active_s // 2
        for kind, rec, act, prob in transitions:
            cost = active_x + act + np.where(is_free, 0, rec)
            mass = active_p * prob
            if kind == "success":
                dx.append(cost)
                dp.append(mass)
                continue
            if kind == "evaluation_failure" and free_count:
                use_free = remaining_free > 0
                nx.append(cost + np.where(use_free, 0, rd))
                ns.append(np.where(use_free, (remaining_free - 1) * 2 + 1, paid_state))
            else:
                nx.append(cost + (rd if kind == "evaluation_failure" else fd))
                ns.append(np.full(len(cost), paid_state, dtype=np.int64))
            npb.append(mass)

        done_s = np.zeros(sum(len(x) for x in dx), dtype=np.int64)
        done_x, done_s, done_p = merge(dx, [done_s], dp)
        if nx:
            active_x, active_s, active_p = merge(nx, ns, npb)
            keep = active_p > 1e-15
            active_x, active_s, active_p = active_x[keep], active_s[keep], active_p[keep]
        else:
            active_x = np.empty(0, dtype=np.int64)
            active_s = np.empty(0, dtype=np.int64)
            active_p = np.empty(0, dtype=float)

        # Check all completed distributions less frequently only after later attempts;
        # merging each iteration is bounded by the pruning below.
        remaining = float(active_p.sum())
        finished = remaining <= 1e-10 or len(active_x) == 0
        if finished or iteration <= 30 or iteration % 10 == 0:
            cumulative = np.cumsum(done_p)
            lower = int(active_x[0]) + minimum if len(active_x) else None
            for i, q in enumerate(levels):
                if result[i] is None:
                    idx = int(np.searchsorted(cumulative, q - 1e-12, side="left"))
                    if idx < len(done_x):
                        x = int(done_x[idx])
                        if finished or lower is None or x <= lower:
                            result[i] = float(Decimal(x * divisor) / scale)
            if all(v is not None for v in result):
                break
            idx = int(np.searchsorted(cumulative, 0.9 - 1e-12, side="left"))
            if idx < len(done_x):
                cutoff = int(done_x[idx])
                keep = active_x + minimum <= cutoff
                active_x, active_s, active_p = active_x[keep], active_s[keep], active_p[keep]
                keep = done_x <= cutoff
                done_x, done_s, done_p = done_x[keep], done_s[keep], done_p[keep]
        if finished:
            break

    method = "dynamic_programming" if any(v is not None for v in result) else "unavailable"
    return result, method


def estimate_payout_cost(
    preset,
    simulation: Optional[dict],
    *,
    durations: Optional[list] = None,
    reset_fee=None,
    activation_fee=None,
) -> dict:
    """Calculate fees until the first payout from an existing simulator result."""
    key, rules = _resolve(preset)
    result = {
        "available": False,
        "preset": key,
        "label": rules.get("label") if rules is not None else None,
        "currency": None,
        "billing": None,
        "unavailable_reasons": [],
        "payout_probability": None,
        "pass_probability": None,
        "activation_probability": None,
        "expected_attempts": None,
        "expected_fees": None,
        "breakdown": None,
        "median_fees": None,
        "p90_fees": None,
        "median_attempts": None,
        "p90_attempts": None,
        "quantile_method": None,
        "fees": None,
        "unresolved": None,
        "assumptions": [INDEPENDENCE],
        "recorded_fee_notes": [],
        "summary": "",
        "disclaimer": DISCLAIMER,
    }
    reasons = result["unavailable_reasons"]

    def add(code, message):
        if not any(x["code"] == code and x["message"] == message for x in reasons):
            reasons.append({"code": code, "message": message})

    def unavailable():
        result["summary"] = "Unavailable: " + " ".join(x["message"] for x in reasons)
        return result

    if not isinstance(rules, dict):
        add("unknown_preset", "The preset is not available.")
        return unavailable()

    result["recorded_fee_notes"] = _recorded_notes(rules)
    fees, fee_reasons, fee_assumptions = _fees(rules, reset_fee, activation_fee)
    for reason in fee_reasons:
        add(reason["code"], reason["message"])
    result["assumptions"].extend(fee_assumptions)
    if fees is not None:
        result["currency"] = fees["currency"]
        result["billing"] = fees["billing"]
        result["fees"] = dict(fees)

    if not isinstance(simulation, dict):
        if rules.get("payout_available") is False:
            reason = rules.get("payout_unavailable_reason")
            add("missing_payout", "Payout odds are unavailable for this preset." + (f" {reason}" if reason else ""))
        else:
            add("missing_payout", "No simulation with payout odds was supplied.")
        return unavailable()
    if simulation.get("error"):
        add("simulation_error", f"The simulation did not produce payout odds: {simulation['error']}.")
        return unavailable()

    sim_key = simulation.get("preset")
    if key is not None and sim_key is not None and key != sim_key:
        add("preset_mismatch", "The simulation belongs to a different preset.")
        return unavailable()

    n_raw = _number(simulation.get("n_sims"))
    n = int(n_raw) if n_raw is not None and n_raw > 0 and n_raw.is_integer() else None

    payout = simulation.get("payout")

    def probability(obj, count_name, pct_name):
        if not isinstance(obj, dict):
            return None
        count = obj.get(count_name)
        if count is not None:
            c = _number(count)
            if n is None or c is None or c < 0 or c > n or not c.is_integer():
                add("invalid_simulation", "The simulation contains invalid outcome counts.")
                return None
            return c / n
        pct = obj.get(pct_name)
        if pct is None:
            return None
        v = _number(pct)
        if v is None or not 0 <= v <= 100:
            add("invalid_simulation", "The simulation contains invalid probabilities.")
            return None
        return v / 100.0

    p = None
    if not isinstance(payout, dict) or payout.get("available") is False or simulation.get("payout_available") is False:
        reason = None
        if isinstance(payout, dict):
            reason = payout.get("reason")
        reason = reason or simulation.get("payout_unavailable_reason") or rules.get("payout_unavailable_reason")
        add("missing_payout", "Payout odds are unavailable for this preset." + (f" {reason}" if reason else ""))
    else:
        p = probability(payout, "first_payout_count", "first_payout_prob_pct")
        if p is None:
            add("missing_payout", "Payout odds are unavailable for this preset.")
        elif p < MIN_PAYOUT_PROBABILITY:
            add("payout_probability_zero", "The simulated probability of a first payout is below 0.01%, so no finite estimate is shown.")

    passed = probability(simulation, "pass_count", "pass_prob_pct")
    activated = passed
    first_phase = bool(fees and fees["activation_timing"] == "first_evaluation_phase")
    if first_phase:
        phases = simulation.get("phases") or []
        phase = phases[0] if isinstance(phases, list) and phases else None
        activated = probability(phase, "pass_count", "pass_prob_pct")

    result["payout_probability"] = p
    result["pass_probability"] = passed

    def fraction(value):
        v = _number(value)
        return v / 100.0 if v is not None and 0 <= v <= 100 else None

    eu = fraction(simulation.get("unresolved_pct"))
    fu = fraction(payout.get("funded_unresolved_pct")) if isinstance(payout, dict) else None
    result["unresolved"] = {
        "evaluation": eu,
        "funded": fu,
        "total": round(eu + fu, 6) if eu is not None and fu is not None else None,
    }

    if fees is None:
        return unavailable()

    f = fees["challenge_fee"]
    r = fees["retry_fee"]
    a_fee = fees["activation_fee"]
    monthly = fees["billing"] == "monthly"
    free_count = fees["free_retry_count"]
    distinguish = r != f or free_count > 0
    if activated is None and (a_fee or monthly or first_phase):
        add("missing_pass_probability", "The simulation does not contain the pass probability needed to calculate activation fees.")
    if passed is None and distinguish:
        add("missing_pass_probability", "The simulation does not contain the pass probability needed to distinguish evaluation and funded retries.")
    if p is not None and passed is not None and p > passed + 0.00011:
        add("invalid_simulation", "The payout probability exceeds the pass probability.")
    if p is not None and activated is not None and p > activated + 0.00011:
        add("invalid_simulation", "The payout probability exceeds the activation probability.")

    groups = defaultdict(float)
    ratio = None
    evaluation_passed = passed if passed is not None else (activated if activated is not None else 0.0)
    if monthly:
        prules = payout.get("rules") if isinstance(payout, dict) else None
        ratio = _number(prules.get("calendar_days_per_trading_day")) if isinstance(prules, dict) else None
        if ratio is None or ratio < 1:
            ratio = 7.0 / 5.0
            result["assumptions"].append(
                "The simulation did not provide a calendar-day conversion, so each trading day is treated as 1.4 calendar days."
            )
        if not durations:
            add("missing_duration", "Monthly billing requires the durations of the simulated evaluation paths.")
        elif not reasons:
            try:
                totals = Counter()
                for row in durations:
                    outcome = row["outcome"]
                    act = row["activated"]
                    days = _number(row["subscription_days"])
                    count = _number(row["count"])
                    if "evaluation_passed" in row:
                        ep = row["evaluation_passed"]
                    elif first_phase and distinguish:
                        raise ValueError("evaluation_passed required")
                    else:
                        ep = act if not first_phase else outcome == "success"
                    if (
                        outcome not in ("success", "failure") or not isinstance(act, (bool, np.bool_))
                        or not isinstance(ep, (bool, np.bool_))
                        or days is None or days < 1 or not days.is_integer()
                        or count is None or count < 0 or not count.is_integer()
                    ):
                        raise ValueError("invalid duration")
                    if outcome == "success" and (not act or not ep):
                        raise ValueError("success without passing")
                    if ep and not act:
                        raise ValueError("passing without activation")
                    totals["all"] += count
                    totals[outcome] += count
                    totals["activated"] += count if act else 0
                    totals["passed"] += count if ep else 0
                    if count:
                        rec = _dec(f) * (billing_periods(int(days), ratio) - 1)
                        kind = "success" if outcome == "success" else (
                            "funded_failure" if ep else "evaluation_failure"
                        )
                        groups[(kind, rec, _dec(a_fee) if act else Decimal(0))] += count
                total = totals["all"]
                if total <= 0 or (n is not None and total != n):
                    raise ValueError("count mismatch")
                tolerance = 0.00011
                if abs(totals["success"] / total - p) > tolerance:
                    raise ValueError("payout mismatch")
                if activated is None or abs(totals["activated"] / total - activated) > tolerance:
                    raise ValueError("activation mismatch")
                if passed is not None and distinguish and abs(totals["passed"] / total - passed) > tolerance:
                    raise ValueError("pass mismatch")
                for k in list(groups):
                    groups[k] /= total
                evaluation_passed = totals["passed"] / total
            except (KeyError, TypeError, ValueError):
                add("invalid_duration", "The supplied durations are invalid or do not match the simulation.")
    elif not reasons and p is not None:
        act_prob = activated if activated is not None else evaluation_passed
        act_cost = _dec(a_fee)
        # Bound small inconsistencies that can arise from rounded percentage inputs.
        evaluation_passed = max(evaluation_passed, p)
        act_prob = max(act_prob, evaluation_passed)
        evaluation_passed = min(evaluation_passed, 1.0)
        act_prob = min(act_prob, 1.0)
        groups[("success", Decimal(0), act_cost)] += p
        groups[("funded_failure", Decimal(0), act_cost)] += evaluation_passed - p
        groups[("evaluation_failure", Decimal(0), act_cost)] += act_prob - evaluation_passed
        groups[("evaluation_failure", Decimal(0), Decimal(0))] += 1.0 - act_prob

    if reasons:
        return unavailable()

    result["activation_probability"] = activated
    attempts = 1.0 / p
    e = max(0.0, 1.0 - evaluation_passed)
    if free_count == 0:
        cycle_attempts = 1.0
        exhausted = e
    elif e >= 1.0:
        cycle_attempts = float(free_count + 1)
        exhausted = 1.0
    else:
        # exp/log avoid underflow for a geometric series.
        cycle_attempts = 1.0 if e == 0 else (1.0 - e ** (free_count + 1)) / (1.0 - e) if free_count < 100000 else 1.0 / (1.0 - e)
        exhausted = e ** (free_count + 1)
    cycles = attempts / cycle_attempts
    evaluation_retries = cycles * exhausted
    funded_failure = max(0.0, evaluation_passed - p)
    funded_retries = cycles * cycle_attempts * funded_failure

    initial = f
    retries = evaluation_retries * r + funded_retries * f
    activation = attempts * (activated or 0.0) * a_fee
    monthly_mean = sum(float(rec) * prob for (kind, rec, act), prob in groups.items()) if monthly else 0.0
    recurring = cycles * monthly_mean
    total_fees = initial + retries + activation + recurring
    if not all(math.isfinite(x) for x in (attempts, initial, retries, activation, recurring, total_fees)):
        add("invalid_fee", "The fee values are too large to calculate an estimate.")
        return unavailable()

    quantiles, method = _cost_quantiles(f, r, p, dict(groups), free_count)

    assumptions = result["assumptions"]
    assumptions.append(UNRESOLVED)
    total_unresolved = result["unresolved"]["total"]
    if total_unresolved is not None:
        assumptions.append(
            f"{total_unresolved * 100:.2f}% of simulated paths were unresolved at the end of the simulation horizon "
            f"({eu * 100:.2f}% during evaluation and {fu * 100:.2f}% during the funded phase)."
        )
    assumptions.append("After an unsuccessful evaluation, the next paid attempt costs the reset fee or, if none is recorded, the full challenge fee. After an unsuccessful funded phase, the next attempt costs the full challenge fee.")
    timing = (
        "after passing the first evaluation phase"
        if first_phase else "after passing all evaluation phases"
    )
    assumptions.append(
        f"Activation is charged once per attempt {timing}, including attempts that later end without a payout."
    )
    if monthly:
        scope = "the first evaluation phase" if first_phase else "all evaluation phases"
        assumptions.append(
            f"Monthly fees are paid in advance for each 30-day period during {scope}, without proration. "
            f"Each simulated trading day represents {ratio:g} calendar days. "
            "Each retry starts a new billing cycle; renewals cost the full monthly challenge fee."
        )
    assumptions.append(
        "This estimate uses regular prices before discounts and refunds. It is the gross amount paid up to simulated eligibility for a first payout. "
        "Refunds, discounts, conditional free retries, taxes, trading commissions, platform add-ons "
        "and payout processing fees are excluded."
    )
    if any(x is None for x in quantiles):
        assumptions.append(
            "One or more cost percentiles could not be calculated within the calculation limit; the expected fees are unaffected."
        )

    currency = fees["currency"]
    result.update({
        "available": True,
        "expected_attempts": round(attempts, 4),
        "expected_fees": _money(total_fees),
        "breakdown": {
            "initial_fee": _money(initial),
            "retry_fees": _money(retries),
            "activation_fees": _money(activation),
            "monthly_fees": _money(recurring),
        },
        "median_fees": _money(quantiles[0]),
        "p90_fees": _money(quantiles[1]),
        "median_attempts": _attempt_quantile(p, 0.5),
        "p90_attempts": _attempt_quantile(p, 0.9),
        "quantile_method": method,
        "summary": f"Estimated average fees before the first payout: {currency} {total_fees:,.2f}. Estimates use regular prices before discounts and refunds.",
    })
    return result


def _funded_states(days, outcomes, rules, acct, dip, trades, seed):
    """Run the existing funded simulator and record each passing path's final state.

    A private copy of the function is used, so the shared simulator is not modified.
    """
    source = textwrap.dedent(inspect.getsource(pf._simulate_payout))
    tree = ast.parse(source)
    fn = tree.body[0]
    loops = [
        node for node in fn.body
        if isinstance(node, ast.For) and isinstance(node.target, ast.Name) and node.target.id == "s"
    ]
    if len(loops) != 1:
        raise ValueError("Unable to identify funded simulation paths.")
    loops[0].body.append(ast.parse("_record_payout_state(s, state)").body[0])
    ast.fix_missing_locations(tree)
    states = {}
    env = dict(pf._simulate_payout.__globals__)
    env["_record_payout_state"] = states.__setitem__
    exec(compile(tree, inspect.getsourcefile(pf._simulate_payout) or "<payout>", "exec"), env)
    draws = np.empty((len(outcomes), 0), dtype=np.int64)
    result = env["_simulate_payout"](
        days, draws, outcomes, rules, rules["funded"], acct, dip, trades, seed
    )
    return states, result


def _collect_durations(trades, starting_cash, key, sim, first_phase, scale_to_account, open_trade_dip_pct):
    """Replay the existing simulation with identical draws to recover per-path durations."""
    rules = pf._resolve_rules(key, {})
    days, _ = pf._days_with_trades(trades)
    acct = float(rules["account_size"])
    scale = acct / float(starting_cash) if scale_to_account else 1.0
    days = [[pnl * scale for pnl in day] for day in days]
    n = int(sim["n_sims"])
    seed = int(sim["seed"])
    dip = float(open_trade_dip_pct or 0.0)
    max_days = int(rules.get("max_days") or 60)
    draws = np.random.default_rng(seed).integers(0, len(days), size=(n, max_days))
    outcomes, event_day = pf._simulate_evaluation(days, draws, rules, acct, dip)
    first_outcomes = list(outcomes)
    first_days = list(event_day)
    for i, phase in enumerate(rules.get("additional_phases") or [], start=2):
        pr = pf._phase_rules(rules, phase)
        ph_days = int(pr.get("max_days") or 60)
        ph_draws = np.random.default_rng(seed + i).integers(0, len(days), size=(n, ph_days))
        ph_out, ph_event = pf._simulate_evaluation(days, ph_draws, pr, acct, dip, active=outcomes)
        for j, outcome in enumerate(outcomes):
            if outcome == "pass":
                outcomes[j] = ph_out[j]
                event_day[j] += ph_event[j]

    passed = sum(o == "pass" for o in outcomes)
    payout = sim["payout"]
    if passed != sim.get("pass_count"):
        raise ValueError("Duration replay does not match the simulation.")
    if payout.get("first_payout_count") == passed:
        states = {j: "payout" for j, o in enumerate(outcomes) if o == "pass"}
    else:
        states, replay = _funded_states(days, outcomes, rules, acct, dip, trades, seed)
        if replay.get("first_payout_count") != payout.get("first_payout_count"):
            raise ValueError("Payout replay does not match the simulation.")

    grouped = Counter()
    for j, outcome in enumerate(outcomes):
        activated = (first_outcomes[j] if first_phase else outcome) == "pass"
        subscription_days = first_days[j] if first_phase else event_day[j]
        success = states.get(j) == "payout"
        grouped[("success" if success else "failure", activated, outcome == "pass", int(subscription_days))] += 1
    return [
        {"outcome": outcome, "activated": activated, "evaluation_passed": ep,
         "subscription_days": d, "count": count}
        for (outcome, activated, ep, d), count in sorted(grouped.items())
    ]


def simulate_payout_cost(
    trades,
    starting_cash: float = 100000.0,
    preset="ftmo_2step_phase1",
    n_sims: int = 10000,
    seed: int = 42,
    scale_to_account: bool = True,
    open_trade_dip_pct: float = 0.0,
    *,
    reset_fee=None,
    activation_fee=None,
) -> dict:
    """Simulate a preset and estimate its fees until the first payout."""
    key, rules = _resolve(preset)
    options = {"reset_fee": reset_fee, "activation_fee": activation_fee}
    if not isinstance(rules, dict):
        return estimate_payout_cost(preset, None, **options)
    fees, reasons, _ = _fees(rules, reset_fee, activation_fee)
    if fees is None or reasons or rules.get("payout_available") is False:
        result = estimate_payout_cost(preset, None, **options)
        # A known missing fee is sufficient to make the estimate unavailable.
        if (fees is None or reasons) and rules.get("payout_available") is not False:
            result["unavailable_reasons"] = [
                x for x in result["unavailable_reasons"] if x["code"] != "missing_payout"
            ]
            result["summary"] = "Unavailable: " + " ".join(
                x["message"] for x in result["unavailable_reasons"]
            )
        return result
    if not isinstance(key, str) or key not in pf.PROP_FIRM_PRESETS:
        result = estimate_payout_cost(preset, None, **options)
        result["unavailable_reasons"].append({
            "code": "unknown_preset",
            "message": "The preset cannot be simulated. Supply an existing simulation to estimate_payout_cost.",
        })
        result["summary"] = "Unavailable: " + " ".join(
            x["message"] for x in result["unavailable_reasons"]
        )
        return result

    trades = list(trades) if trades is not None else []
    sim = pf.simulate_prop_firm_days(
        trades,
        starting_cash=starting_cash,
        preset=key,
        n_sims=n_sims,
        seed=seed,
        scale_to_account=scale_to_account,
        open_trade_dip_pct=open_trade_dip_pct,
        include_payout=True,
    )
    if fees["billing"] != "monthly" or sim.get("error"):
        return estimate_payout_cost(preset, sim, **options)
    initial = estimate_payout_cost(preset, sim, **options)
    codes = {x["code"] for x in initial["unavailable_reasons"]}
    if codes != {"missing_duration"}:
        return initial
    try:
        durations = _collect_durations(
            trades, starting_cash, key, sim,
            fees["activation_timing"] == "first_evaluation_phase",
            scale_to_account, open_trade_dip_pct,
        )
    except (OSError, TypeError, SyntaxError, ValueError, KeyError, AttributeError):
        initial["unavailable_reasons"] = [{
            "code": "missing_duration",
            "message": "The durations of the simulated evaluation paths could not be recovered.",
        }]
        initial["summary"] = "Unavailable: " + initial["unavailable_reasons"][0]["message"]
        return initial
    return estimate_payout_cost(preset, sim, durations=durations, **options)


def compare_payout_costs(
    trades,
    starting_cash: float = 100000.0,
    presets=None,
    n_sims: int = 10000,
    seed: int = 42,
    scale_to_account: bool = True,
    open_trade_dip_pct: float = 0.0,
) -> dict:
    """Return fee estimates keyed by preset, for active presets by default."""
    if presets is None:
        presets = pf.active_prop_presets()
    elif isinstance(presets, str):
        presets = [presets]
    trades = list(trades) if trades is not None else []
    return {
        key: simulate_payout_cost(
            trades, starting_cash=starting_cash, preset=key, n_sims=n_sims, seed=seed,
            scale_to_account=scale_to_account, open_trade_dip_pct=open_trade_dip_pct,
        )
        for key in presets
    }


def group_payout_costs_by_currency(results: dict) -> dict:
    """Group and rank available estimates separately within each currency."""
    grouped = {}
    unavailable = []
    for key, result in results.items():
        if not result.get("available"):
            unavailable.append(key)
            continue
        grouped.setdefault(result["currency"], []).append(key)
    for currency, keys in grouped.items():
        keys.sort(key=lambda key: (results[key]["expected_fees"], key))
    return {"by_currency": grouped, "unavailable": unavailable}
