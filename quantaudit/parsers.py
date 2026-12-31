"""Universal trade-log parsers (TradingView, IBKR Flex, Alpaca, MT5, NinjaTrader 8, Replay JSON, Generic CSV/JSON).

Optional risk at entry:
    Trade.risk is the positive dollar risk for the closed trade quantity.
    Trade.stop_price is the optional stop price. Both default to None.
    A valid explicit dollar risk (risk_usd, initial_risk, risk) is preferred.
    Invalid, zero or negative explicit risk is ignored, and the parser falls back
    to a recognised stop (stop, stop_price, stop_loss, sl, S/L) if one exists.
    From a stop, all formats use |entry - stop| * quantity * contract size.
    Without a contract size (contract_size, multiplier or point_value), it assumes
    1. For MT5 and futures exports, supply the contract size/point value to obtain
    true dollar risk. No FX conversion or fees are included in risk.
"""

from __future__ import annotations

import csv
import json
import math
import re
from collections import defaultdict, deque
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple


@dataclass
class Trade:
    timestamp: str
    symbol: str
    side: str  # "long" or "short"
    qty: float
    entry_price: float
    exit_price: float
    pnl: float
    return_pct: float  # percentage, e.g., 1.24 means +1.24%
    notional: float
    commission: float = 0.0
    exit_reason: str = ""
    regime: str = ""
    risk: Optional[float] = None  # positive dollar risk at entry for this closed quantity
    stop_price: Optional[float] = None

    def to_dict(self) -> dict:
        return asdict(self)


def _to_float(val, default: float = 0.0) -> float:
    if val is None or val == "":
        return default
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip()
    if not s:
        return default
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg = True
        s = s[1:-1].strip()
    s = (
        s.replace(",", "")
        .replace("$", "")
        .replace("€", "")
        .replace("£", "")
        .replace("%", "")
        .replace(" ", "")
    )
    try:
        out = float(s)
        return -abs(out) if neg else out
    except ValueError:
        return default


def _norm_row(row: dict) -> Dict[str, object]:
    return {str(k).strip().lower(): v for k, v in row.items() if k is not None}


# Optional risk-at-entry columns. Names are matched ignoring case, spaces,
# underscores, hyphens and punctuation (e.g. "Stop Loss", "S / L", "Risk (USD)").
_RISK_KEYS = ("riskusd", "initialriskusd", "riskdollars", "initialrisk", "risk", "riskatentry")
_STOP_KEYS = (
    "initialstop", "initialstopprice", "initstop", "initialsl",
    "stopprice", "stop", "stoploss", "stoplossprice", "sl",
)
_CONTRACT_KEYS = ("contractsize", "tradecontractsize", "symboltradecontractsize", "multiplier", "pointvalue")
_ALL_RISK_KEYS = frozenset(_RISK_KEYS + _STOP_KEYS + _CONTRACT_KEYS)


def _positive(val) -> Optional[float]:
    """Return a finite positive float, or None for missing, invalid or nonpositive values."""
    if val is None or isinstance(val, (bool, dict, list, tuple)):
        return None
    if isinstance(val, str) and "%" in val:
        return None
    try:
        out = _to_float(val, float("nan"))
    except (TypeError, ValueError, OverflowError):
        return None
    return float(out) if math.isfinite(out) and out > 0 else None


def _read_risk(row: dict) -> dict:
    """Extract optional dollar risk, stop price and contract size from a source row."""
    values: Dict[str, float] = {}
    for k, v in row.items():
        if k is None or "%" in str(k):
            continue
        key = re.sub(r"[^a-z0-9]", "", str(k).lower())
        if key in _ALL_RISK_KEYS and key not in values:
            val = _positive(v)
            if val is not None:
                values[key] = val

    def pick(keys):
        for key in keys:
            if key in values:
                return values[key]
        return None

    return {
        "risk": pick(_RISK_KEYS),
        "stop": pick(_STOP_KEYS),
        "contract": pick(_CONTRACT_KEYS),
    }


def _resolve_risk(
    primary: Optional[dict],
    entry_price: float,
    qty: float,
    secondary: Optional[dict] = None,
    primary_scale: float = 1.0,
    secondary_scale: float = 1.0,
) -> dict:
    """Resolve risk at entry, preferring entry data over exit data.

    A valid explicit dollar-risk value takes precedence over a stop. Otherwise:
        risk = |entry price - stop price| * quantity * contract size.
    If no contract size, multiplier or point value is supplied, contract size is
    assumed to be 1, i.e. each unit of quantity gains or loses one account-currency
    unit per one-unit price move. For MT5 forex lots this understates dollar risk
    unless a contract size (commonly 100,000) is included. No currency conversion,
    commission or swap adjustment is applied.
    """
    p = primary or {}
    q = secondary or {}

    def first(key):
        return p.get(key) if p.get(key) is not None else q.get(key)

    stop = first("stop")
    contract = first("contract")
    risk = None
    if p.get("risk") is not None:
        risk = _positive(p["risk"] * primary_scale)
    if risk is None and q.get("risk") is not None:
        risk = _positive(q["risk"] * secondary_scale)
    if risk is None and stop is not None:
        entry = _positive(entry_price)
        size = _positive(qty)
        if entry is not None and size is not None:
            risk = _positive(abs(entry - stop) * size * (contract or 1.0))
    return {"risk": risk, "stop_price": stop}


def _fraction(part: float, whole: float) -> float:
    if whole > 0 and part >= 0:
        return min(1.0, part / whole)
    return 1.0


def _scale_open_risk(info: Optional[dict], scale: float) -> Optional[dict]:
    if info is None:
        return None
    out = dict(info)
    if out.get("risk") is not None:
        out["risk"] = _positive(out["risk"] * scale)
    return out


def _fifo_pair_fills(
    fills: List[dict],
    starting_cash: float,
) -> List[Trade]:
    """Pair chronological buy/sell execution fills into closed round-trip Trades via FIFO."""
    # Each open lot: [side ("long"|"short"), qty, price, commission_per_unit, timestamp, risk info, original qty]
    books: Dict[str, deque] = defaultdict(deque)
    trades: List[Trade] = []

    for f in fills:
        sym = f["symbol"]
        action = f["action"]  # "buy" or "sell"
        qty = abs(f["qty"])
        price = f["price"]
        comm = abs(f.get("commission", 0.0))
        ts = f["timestamp"]
        if qty <= 0 or price <= 0:
            continue

        comm_per_unit = comm / qty if qty > 0 else 0.0
        book = books[sym]
        fill_qty = qty
        fill_risk = f.get("risk_info")

        while qty > 1e-12 and book:
            lot_side, lot_qty, lot_price, lot_cpu, _lot_ts = book[0][:5]
            closes_lot = (lot_side == "long" and action == "sell") or (
                lot_side == "short" and action == "buy"
            )
            if not closes_lot:
                break
            matched = min(qty, lot_qty)
            gross_pnl = (
                (price - lot_price) * matched
                if lot_side == "long"
                else (lot_price - price) * matched
            )
            total_comm = matched * (lot_cpu + comm_per_unit)
            net_pnl = gross_pnl - total_comm
            notional = lot_price * matched if lot_price > 0 else starting_cash * 0.1
            ret_pct = (net_pnl / notional) * 100.0 if notional > 0 else 0.0
            trades.append(
                Trade(
                    timestamp=ts,
                    symbol=sym,
                    side=lot_side,
                    qty=matched,
                    entry_price=lot_price,
                    exit_price=price,
                    pnl=net_pnl,
                    return_pct=ret_pct,
                    notional=notional,
                    commission=total_comm,
                    **_resolve_risk(
                        book[0][5],
                        lot_price,
                        matched,
                        secondary=fill_risk,
                        primary_scale=_fraction(matched, book[0][6]),
                        secondary_scale=_fraction(matched, fill_qty),
                    ),
                )
            )
            qty -= matched
            if lot_qty - matched <= 1e-12:
                book.popleft()
            else:
                book[0][1] = lot_qty - matched

        if qty > 1e-12:
            open_side = "long" if action == "buy" else "short"
            opened = dict(fill_risk) if fill_risk else None
            if opened and opened.get("stop_entry"):
                opened["stop"] = opened.get("opening_stop")
            # An explicit risk on a reversing fill is attributed proportionally to
            # the part that opens the new position.
            book.append([
                open_side, qty, price, comm_per_unit, ts,
                _scale_open_risk(opened, _fraction(qty, fill_qty)),
                qty,
            ])

    return trades


def load_replay_json(paths: Iterable[str | Path]) -> Tuple[List[Trade], float]:
    """Load and merge one or more Replay JSON files."""
    trades: List[Trade] = []
    starting_cash = 100000.0
    for idx, p in enumerate(sorted(Path(x) for x in paths)):
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
        if idx == 0 and data.get("starting_cash"):
            starting_cash = float(data["starting_cash"])
        day = str(data.get("date", ""))
        regime_map = {
            r.get("sgt", ""): r.get("regime", "")
            for r in data.get("regime_timeline", [])
            if isinstance(r, dict)
        }
        for t in data.get("trades", []):
            entry = _to_float(t.get("entry"))
            exit_p = _to_float(t.get("exit"))
            qty = abs(_to_float(t.get("qty"), 1.0))
            pnl = _to_float(t.get("pl"))
            pct = _to_float(t.get("pct"))
            notional = (
                entry * qty
                if entry > 0 and qty > 0
                else abs(pnl) / (abs(pct) / 100.0)
                if pct
                else 0.0
            )
            entry_sgt = str(t.get("entry_sgt", ""))
            side = (
                "short"
                if (exit_p < entry and pnl > 0) or (exit_p > entry and pnl < 0)
                else "long"
            )
            trades.append(
                Trade(
                    timestamp=f"{day} {entry_sgt}".strip(),
                    symbol=str(t.get("symbol", "UNKNOWN")),
                    side=side,
                    qty=qty,
                    entry_price=entry,
                    exit_price=exit_p,
                    pnl=pnl,
                    return_pct=pct,
                    notional=notional,
                    commission=0.0,
                    exit_reason=str(t.get("exit_reason", "")),
                    regime=regime_map.get(entry_sgt, ""),
                    **_resolve_risk(_read_risk(t), entry, qty),
                )
            )
    return trades, starting_cash


def _parse_tradingview_rows(rows: List[dict]) -> List[Trade]:
    """Parse TradingView Strategy Tester 'List of Trades' CSV export."""
    by_trade_num: dict[str, dict] = {}
    trades: List[Trade] = []
    for row in rows:
        tnum = str(row.get("Trade #", "")).strip()
        ttype = str(row.get("Type", "")).lower()
        if "entry" in ttype:
            by_trade_num[tnum] = row
        elif "exit" in ttype:
            entry_row = by_trade_num.get(tnum, {})
            entry_p = _to_float(entry_row.get("Price USD") or entry_row.get("Price"))
            exit_p = _to_float(row.get("Price USD") or row.get("Price"))
            qty = abs(
                _to_float(
                    row.get("Contracts") or row.get("Shares") or row.get("Quantity"),
                    1.0,
                )
            )
            pnl = _to_float(
                row.get("Profit USD")
                or row.get("Net P&L USD")
                or row.get("P&L USD")
                or row.get("Profit")
            )
            pct = _to_float(
                row.get("Profit %") or row.get("Net P&L %") or row.get("P&L %")
            )
            notional = entry_p * qty if entry_p > 0 else exit_p * qty
            entry_qty = abs(
                _to_float(
                    entry_row.get("Contracts") or entry_row.get("Shares") or entry_row.get("Quantity"),
                    0.0,
                )
            )
            side = (
                "short"
                if "short" in ttype
                or "short" in str(entry_row.get("Type", "")).lower()
                else "long"
            )
            trades.append(
                Trade(
                    timestamp=str(row.get("Date/Time") or entry_row.get("Date/Time") or ""),
                    symbol=str(row.get("Symbol") or row.get("Ticker") or "TV_STRAT"),
                    side=side,
                    qty=qty,
                    entry_price=entry_p,
                    exit_price=exit_p,
                    pnl=pnl,
                    return_pct=pct,
                    notional=notional,
                    exit_reason=str(row.get("Signal", "")),
                    **_resolve_risk(
                        _read_risk(entry_row),
                        entry_p,
                        qty,
                        secondary=_read_risk(row),
                        primary_scale=_fraction(qty, entry_qty),
                    ),
                )
            )
    return trades


def _track_ibkr_risk(book: deque, row: dict, action: str, qty: float, price: float, info: dict) -> dict:
    """Track IBKR entries for risk only, mirroring FIFO fill pairing."""
    fallback_entry = 0.0
    for k, v in row.items():
        if k is not None and re.sub(r"[^a-z0-9]", "", str(k).lower()) in (
            "entryprice", "openprice", "costbasisprice"
        ):
            fallback_entry = _positive(v) or 0.0
            if fallback_entry:
                break
    fallback = _resolve_risk(info, fallback_entry, qty)
    if qty <= 0 or price <= 0:
        return fallback

    remaining = qty
    segments = []
    while remaining > 1e-12 and book:
        lot = book[0]
        closes = (lot["side"] == "long" and action == "sell") or (
            lot["side"] == "short" and action == "buy"
        )
        if not closes:
            break
        matched = min(remaining, lot["qty"])
        segments.append(
            _resolve_risk(
                lot["info"],
                lot["price"],
                matched,
                secondary=info,
                primary_scale=_fraction(matched, lot["original"]),
                secondary_scale=_fraction(matched, qty),
            )
        )
        remaining -= matched
        if lot["qty"] - matched <= 1e-12:
            book.popleft()
        else:
            lot["qty"] -= matched

    if remaining > 1e-12:
        book.append({
            "side": "long" if action == "buy" else "short",
            "qty": remaining,
            "original": remaining,
            "price": price,
            "info": _scale_open_risk(info, _fraction(remaining, qty)),
        })

    if not segments:
        return fallback
    stops = {seg["stop_price"] for seg in segments}
    stop = segments[0]["stop_price"] if len(stops) == 1 else None
    if remaining > 1e-12 or any(seg["risk"] is None for seg in segments):
        total = _positive(info.get("risk"))
    else:
        total = _positive(sum(seg["risk"] for seg in segments))
    return {"risk": total, "stop_price": stop if stop is not None else info.get("stop")}


def _parse_ibkr_flex_rows(rows: List[dict], starting_cash: float) -> List[Trade]:
    """Parse Interactive Brokers (IBKR) Flex Query Trades CSV export.

    FifoPnlRealized is already net of both opening and closing commissions.
    Without realised values, FIFO fill pairing deducts both legs' commissions.
    """
    realized_trades: List[Trade] = []
    fills: List[dict] = []
    risk_books: Dict[str, deque] = defaultdict(deque)
    fee_books: Dict[str, deque] = defaultdict(deque)

    for idx, r in enumerate(rows):
        norm = _norm_row(r)
        sym = str(norm.get("symbol") or norm.get("underlyingsymbol") or "").strip()
        if not sym:
            continue
        ts = str(
            norm.get("datetime")
            or norm.get("date/time")
            or norm.get("tradedate")
            or norm.get("reportdate")
            or f"ibkr-{idx+1}"
        ).strip()
        raw_qty = _to_float(norm.get("quantity") or norm.get("qty"))
        qty = abs(raw_qty)
        price = _to_float(norm.get("tradeprice") or norm.get("price"))
        comm = abs(_to_float(norm.get("ibcommission") or norm.get("commission")))
        bs = str(norm.get("buy/sell") or norm.get("side") or "").strip().lower()
        action = "sell" if ("sell" in bs or raw_qty < 0) else "buy"
        ib_risk = _read_risk(r)
        fills.append(
            {
                "timestamp": ts,
                "symbol": sym,
                "action": action,
                "qty": qty,
                "price": price,
                "commission": comm,
                "risk_info": ib_risk,
            }
        )
        # Separately track entries only to recover risk at entry; existing IBKR
        # accounting fields are left unchanged.
        ib_resolved = _track_ibkr_risk(risk_books[sym], r, action, qty, price, ib_risk)

        # Record round-trip commissions for gross-vs-net reporting only.
        # Unmatched closing fills retain their own reported commission.
        round_trip_comm = comm
        if qty > 0:
            fee_book = fee_books[sym]
            remaining = qty
            matched_total = 0.0
            opening_comm = 0.0
            while remaining > 1e-12 and fee_book:
                lot = fee_book[0]
                closes = (lot[0] == "long" and action == "sell") or (
                    lot[0] == "short" and action == "buy"
                )
                if not closes:
                    break
                matched = min(remaining, lot[1])
                opening_comm += matched * lot[2]
                matched_total += matched
                remaining -= matched
                lot[1] -= matched
                if lot[1] <= 1e-12:
                    fee_book.popleft()
            if matched_total > 0:
                round_trip_comm = opening_comm + comm * (matched_total / qty)
            if remaining > 1e-12:
                fee_book.append([
                    "long" if action == "buy" else "short",
                    remaining,
                    comm / qty,
                ])

        fifo_raw = norm.get("fifopnlrealized")
        open_close = str(norm.get("open/closeindicator") or "").strip().upper()
        if fifo_raw is not None and str(fifo_raw).strip() != "":
            fifo_pnl = _to_float(fifo_raw)
            if abs(fifo_pnl) > 0.0 or open_close == "C":
                # IBKR FifoPnlRealized already includes both legs' commissions.
                net_pnl = fifo_pnl
                notional = price * qty if price > 0 and qty > 0 else starting_cash * 0.1
                # A closing sell closes a long; a closing buy closes a short
                side = "long" if action == "sell" else "short"
                ret_pct = (net_pnl / notional) * 100.0 if notional > 0 else 0.0
                realized_trades.append(
                    Trade(
                        timestamp=ts,
                        symbol=sym,
                        side=side,
                        qty=qty if qty > 0 else 1.0,
                        entry_price=price,
                        exit_price=price,
                        pnl=net_pnl,
                        return_pct=ret_pct,
                        notional=notional,
                        commission=round_trip_comm,
                        exit_reason=str(norm.get("notes/codes") or ""),
                        **ib_resolved,
                    )
                )

    if realized_trades:
        return realized_trades
    return _fifo_pair_fills(fills, starting_cash)


def _parse_alpaca_rows(rows: List[dict], starting_cash: float) -> List[Trade]:
    """Parse Alpaca fills/activities CSV or JSON (FIFO pairing for raw fills, or direct realized PnL)."""
    has_pnl = any(
        _norm_row(r).get("pnl") not in (None, "")
        or _norm_row(r).get("realized_pl") not in (None, "")
        for r in rows
    )
    if has_pnl:
        return _parse_generic_rows(rows, starting_cash)

    fills: List[dict] = []
    for idx, r in enumerate(rows):
        norm = _norm_row(r)
        sym = str(norm.get("symbol") or "").strip()
        if not sym:
            continue
        status = str(norm.get("status") or "filled").strip().lower()
        if status and status not in ("filled", "partially_filled", "fill", ""):
            continue
        ts = str(
            norm.get("filled_at")
            or norm.get("transaction_time")
            or norm.get("timestamp")
            or f"alpaca-{idx+1}"
        ).strip()
        side_raw = str(norm.get("side") or "buy").strip().lower()
        action = "sell" if "sell" in side_raw else "buy"
        qty = abs(_to_float(norm.get("filled_qty") or norm.get("qty") or norm.get("quantity")))
        price = _to_float(norm.get("filled_avg_price") or norm.get("price"))
        comm = abs(_to_float(norm.get("commission") or norm.get("fee")))
        al_risk = _read_risk(r)
        order_type = str(norm.get("type") or norm.get("order_type") or "").strip().lower()
        if order_type in ("stop", "stop_limit", "trailing_stop"):
            # On an Alpaca stop order, stop_price is the order's trigger. If that
            # order opens a position, the trigger is not its protective stop-loss.
            protective = {
                k: v for k, v in r.items()
                if k is not None and re.sub(r"[^a-z0-9]", "", str(k).lower()) != "stopprice"
            }
            al_risk["opening_stop"] = _read_risk(protective).get("stop")
            al_risk["stop_entry"] = True
        fills.append(
            {
                "timestamp": ts,
                "symbol": sym,
                "action": action,
                "qty": qty,
                "price": price,
                "commission": comm,
                "risk_info": al_risk,
            }
        )
    fills.sort(key=lambda x: x["timestamp"])
    return _fifo_pair_fills(fills, starting_cash)


def _mt5_risk_entry(norm: dict, entry_info: dict, entry_p: float) -> float:
    # An unmatched closing deal without an open price has no known entry price.
    direction = str(norm.get("direction") or "").strip().lower()
    if not entry_info and direction in ("out", "in/out") and not norm.get("open price"):
        return 0.0
    return entry_p


def _parse_mt5_rows(rows: List[dict], starting_cash: float) -> List[Trade]:
    """Parse MetaTrader 5 (MT5) Deals or Closed Positions CSV/TSV export.

    Risk uses the entry deal's data first, falling back to the closing deal.
    S/L of 0 means no stop. Without contract size, risk is price distance times
    volume, i.e. contract size is assumed to be 1; see _resolve_risk.
    """
    open_by_pos: Dict[str, dict] = {}
    trades: List[Trade] = []

    for idx, r in enumerate(rows):
        norm = _norm_row(r)
        sym = str(norm.get("symbol") or "").strip()
        if not sym:
            continue
        ttype = str(norm.get("type") or "").strip().lower()
        if ttype in ("balance", "credit", "deposit", "withdrawal", "charge"):
            continue
        direction = str(norm.get("direction") or "").strip().lower()
        pos_id = str(norm.get("position") or norm.get("ticket") or norm.get("order") or idx).strip()
        ts = str(norm.get("time") or norm.get("close time") or f"mt5-{idx+1}").strip()
        vol = abs(_to_float(norm.get("volume") or norm.get("lots"), 1.0))
        price = _to_float(norm.get("price"))
        comm = abs(_to_float(norm.get("commission")))
        swap = _to_float(norm.get("swap"))
        profit = _to_float(norm.get("profit"))

        if direction == "in":
            open_by_pos[pos_id] = {
                "price": price,
                "side": "short" if "sell" in ttype else "long",
                "commission": comm,
                "risk_info": _read_risk(r),
                "volume": vol,
            }
            continue

        if direction in ("out", "in/out") or direction == "":
            entry_info = open_by_pos.get(pos_id, {})
            entry_p = entry_info.get("price", _to_float(norm.get("open price") or price))
            exit_p = _to_float(norm.get("close price") or price)
            total_comm = comm + entry_info.get("commission", 0.0)
            net_pnl = profit + swap - total_comm
            if "side" in entry_info:
                side = entry_info["side"]
            elif direction == "out":
                side = "long" if "sell" in ttype else "short"
            else:
                side = "short" if "sell" in ttype else "long"
            notional = entry_p * vol if entry_p > 0 and vol > 0 else starting_cash * 0.1
            ret_pct = (net_pnl / notional) * 100.0 if notional > 0 else 0.0
            trades.append(
                Trade(
                    timestamp=ts,
                    symbol=sym,
                    side=side,
                    qty=vol,
                    entry_price=entry_p,
                    exit_price=exit_p,
                    pnl=net_pnl,
                    return_pct=ret_pct,
                    notional=notional,
                    commission=total_comm,
                    exit_reason=str(norm.get("comment") or ""),
                    **_resolve_risk(
                        entry_info.get("risk_info", _read_risk(r)),
                        _mt5_risk_entry(norm, entry_info, entry_p),
                        vol,
                        secondary=_read_risk(r) if entry_info else None,
                        primary_scale=(
                            _fraction(vol, entry_info.get("volume", 0.0))
                            if entry_info else 1.0
                        ),
                    ),
                )
            )
    return trades


def _parse_ninjatrader_rows(rows: List[dict], starting_cash: float) -> List[Trade]:
    """Parse NinjaTrader 8 Trade Performance CSV export."""
    trades: List[Trade] = []
    for idx, r in enumerate(rows):
        norm = _norm_row(r)
        sym = str(norm.get("instrument") or norm.get("symbol") or "").strip()
        if not sym:
            continue
        pos = str(norm.get("market pos.") or norm.get("market pos") or "long").strip().lower()
        side = "short" if "short" in pos else "long"
        qty = abs(_to_float(norm.get("qty") or norm.get("quantity"), 1.0))
        entry_p = _to_float(norm.get("entry price"))
        exit_p = _to_float(norm.get("exit price"))
        comm = abs(_to_float(norm.get("commission")))
        pnl = _to_float(norm.get("profit") or norm.get("net profit"))
        ts = str(norm.get("exit time") or norm.get("entry time") or f"nt-{idx+1}").strip()
        notional = entry_p * qty if entry_p > 0 and qty > 0 else starting_cash * 0.1
        ret_pct = (pnl / notional) * 100.0 if notional > 0 else 0.0
        trades.append(
            Trade(
                timestamp=ts,
                symbol=sym,
                side=side,
                qty=qty,
                entry_price=entry_p,
                exit_price=exit_p,
                pnl=pnl,
                return_pct=ret_pct,
                notional=notional,
                commission=comm,
                exit_reason=str(norm.get("exit name") or norm.get("entry name") or ""),
                **_resolve_risk(_read_risk(r), entry_p, qty),
            )
        )
    return trades


def _parse_generic_rows(rows: List[dict], starting_cash: float) -> List[Trade]:
    """Parse Generic CSV/JSON trade rows."""
    trades: List[Trade] = []
    for idx, r in enumerate(rows):
        norm = _norm_row(r)
        ts = str(
            norm.get("timestamp")
            or norm.get("datetime")
            or norm.get("date/time")
            or norm.get("date")
            or norm.get("filled_at")
            or norm.get("exit_time")
            or f"trade-{idx+1}"
        )
        sym = str(norm.get("symbol") or norm.get("ticker") or norm.get("asset") or "UNKNOWN")
        side_raw = str(norm.get("side") or norm.get("direction") or "long").lower()
        side = "short" if "short" in side_raw or side_raw == "sell" else "long"
        qty = abs(
            _to_float(
                norm.get("qty")
                or norm.get("quantity")
                or norm.get("shares")
                or norm.get("contracts"),
                1.0,
            )
        )
        entry_p = _to_float(
            norm.get("entry_price")
            or norm.get("entry")
            or norm.get("open_price")
            or norm.get("price")
        )
        exit_p = _to_float(
            norm.get("exit_price")
            or norm.get("exit")
            or norm.get("close_price")
            or entry_p
        )
        commission = abs(
            _to_float(
                norm.get("commission") or norm.get("fee") or norm.get("ibcommission"),
                0.0,
            )
        )
        pnl = _to_float(
            norm.get("pnl")
            or norm.get("pl")
            or norm.get("realized_pl")
            or norm.get("fifopnlrealized")
            or norm.get("net_pnl")
            or norm.get("profit")
        )
        if pnl == 0.0 and entry_p > 0 and exit_p > 0 and qty > 0:
            pnl = (exit_p - entry_p) * qty * (-1.0 if side == "short" else 1.0) - commission
        notional = entry_p * qty if entry_p > 0 and qty > 0 else starting_cash * 0.1
        pct_raw = norm.get("return_pct") or norm.get("pct") or norm.get("ret_pct")
        if pct_raw is not None and pct_raw != "":
            pct = _to_float(pct_raw)
        elif notional > 0:
            pct = (pnl / notional) * 100.0
        else:
            pct = 0.0
        trades.append(
            Trade(
                timestamp=ts,
                symbol=sym,
                side=side,
                qty=qty,
                entry_price=entry_p,
                exit_price=exit_p,
                pnl=pnl,
                return_pct=pct,
                notional=notional,
                commission=commission,
                exit_reason=str(norm.get("exit_reason") or norm.get("reason") or ""),
                regime=str(norm.get("regime") or ""),
                **_resolve_risk(_read_risk(r), entry_p, qty),
            )
        )
    return trades


def detect_csv_format(headers: Iterable[str]) -> str:
    """Identify the broker export format from CSV/TSV column headers."""
    lower = {str(h).strip().lower() for h in headers if h}
    if "trade #" in lower and "type" in lower:
        return "tradingview"
    if "instrument" in lower and ("market pos." in lower or "market pos" in lower) and "entry price" in lower:
        return "ninjatrader"
    if "fifopnlrealized" in lower or "ibcommission" in lower or ("tradeprice" in lower and "buy/sell" in lower):
        return "ibkr_flex"
    if ("volume" in lower and "profit" in lower) and (
        "position" in lower or "swap" in lower or "direction" in lower
    ):
        return "mt5"
    if "filled_at" in lower or "filled_avg_price" in lower or "transaction_time" in lower:
        return "alpaca"
    return "generic"


def load_trades(path: str | Path, starting_cash: float = 100000.0) -> Tuple[List[Trade], float]:
    """Auto-detect and load trades from CSV, TSV, or JSON."""
    p = Path(path)
    if p.suffix.lower() == ".json":
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and "trades" in data and "starting_cash" in data:
            return load_replay_json([p])
        rows = data if isinstance(data, list) else data.get("trades", [])
        if rows and isinstance(rows[0], dict):
            fmt = detect_csv_format(rows[0].keys())
            if fmt == "alpaca":
                return _parse_alpaca_rows(rows, starting_cash), starting_cash
        return _parse_generic_rows(rows, starting_cash), starting_cash

    with open(p, "r", encoding="utf-8-sig", newline="") as f:
        sample = f.read(4096)
        f.seek(0)
        delimiter = "\t" if sample.count("\t") > sample.count(",") else ","
        reader = csv.DictReader(f, delimiter=delimiter)
        headers = list(reader.fieldnames or [])
        rows = list(reader)

    fmt = detect_csv_format(headers)
    if fmt == "tradingview":
        return _parse_tradingview_rows(rows), starting_cash
    if fmt == "ninjatrader":
        return _parse_ninjatrader_rows(rows, starting_cash), starting_cash
    if fmt == "ibkr_flex":
        return _parse_ibkr_flex_rows(rows, starting_cash), starting_cash
    if fmt == "mt5":
        return _parse_mt5_rows(rows, starting_cash), starting_cash
    if fmt == "alpaca":
        return _parse_alpaca_rows(rows, starting_cash), starting_cash
    return _parse_generic_rows(rows, starting_cash), starting_cash
