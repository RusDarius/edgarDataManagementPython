"""Open hedges: the short hedges actually placed at a broker, kept in config/generic_utils/hedge_positions.json, marked on
the store and checked against their own stop, cover and time stop.

The file is the operator's (or the agent's, through ``tv_scan_cli.py hedge-open`` / ``hedge-close``): ``open`` holds what
is on, ``closed`` what was lifted, with its result. One row per placed hedge::

    {"id": "NASDAQ:MU-20261207-1", "symbol": "NASDAQ:MU", "instrument": "XTB:SAME", "broker": "XTB", "units": 17,
     "unit_label": "shares", "multiplier": 1, "entry_px": 739.58, "entry_date": "2026-12-07", "stop_px": 834.4,
     "cover_px": 653.2, "time_stop_sessions": 5, "rule": "state_high_beta_run", "note": ""}

Marks are close-based. A same-name hedge is marked at the line's last store close. An index / ETF hedge is marked at its
entry price moved by its ETF's change since the entry day, so a CFD quoted in its own units (US500 at 6,850) follows SPY's
move. P&L is the short's price result before spread and swap (the sheet's cost columns hold those); a put is not marked.

Status: STOP_HIT (the mark at or over the stop), COVER_HIT (at or under the cover), TIME_UP (sessions held at or past the
time stop), LINE_SOLD (the line left the Book), NO_MARK (no price for the instrument since the entry), else OPEN. Lifting,
banking or rolling is judgment; the hedge sheet's plan says which rule applies.

The realized hedge P&L per line lowers the line's break-even only as an economic read (``be_net_px``): CFD and futures
results are taxed and reported apart from the shares in most places.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from generic_utils.panel_store import REPO_ROOT

DEFAULT_FILE = REPO_ROOT / "config" / "generic_utils" / "hedge_positions.json"
HOW = [
    "Hedges you placed. hedge-open / hedge-close keep this file; you can also edit it by hand.",
    "open: one row per hedge on. units in the instrument's unit (shares, lots, contracts); entry_px in the instrument's own quote.",
    "closed: lifted hedges with exit_px, exit_date, exit_reason (stop / cover / time / hand) and pnl_usd.",
    "The hedge suite marks open rows on the store each refresh: mark_px, pnl_usd, sessions_held, status.",
]


def _r(v: float | None, digits: int = 2) -> float | None:
    return None if v is None else round(float(v), digits)


def load_positions(path: str | Path | None = None) -> dict[str, Any]:
    p = Path(path) if path else DEFAULT_FILE
    data = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    data.setdefault("_how", HOW)
    data.setdefault("open", [])
    data.setdefault("closed", [])
    return data


def save_positions(data: Mapping[str, Any], path: str | Path | None = None) -> Path:
    p = Path(path) if path else DEFAULT_FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return p


def _new_id(data: Mapping[str, Any], symbol: str, day: str) -> str:
    taken = {str(r.get("id")) for r in list(data.get("open") or []) + list(data.get("closed") or [])}
    stem = f"{symbol}-{day.replace('-', '')}"
    k = 1
    while f"{stem}-{k}" in taken:
        k += 1
    return f"{stem}-{k}"


def open_position(data: dict[str, Any], *, symbol: str, instrument: str, broker: str, units: float, entry_px: float,
                  entry_date: str, multiplier: float = 1.0, unit_label: str = "units", stop_px: float | None = None,
                  cover_px: float | None = None, time_stop_sessions: int | None = None, rule: str | None = None,
                  kind: str = "short", note: str = "") -> dict[str, Any]:
    """Append an open hedge and return its row (``kind`` short, or put for a long put: not marked)."""
    if units <= 0 or entry_px <= 0:
        raise ValueError("units and entry_px must be positive")
    row = {"id": _new_id(data, symbol, entry_date), "symbol": symbol, "instrument": instrument, "broker": broker,
           "kind": kind, "units": units, "unit_label": unit_label, "multiplier": multiplier, "entry_px": entry_px,
           "entry_date": entry_date, "stop_px": stop_px, "cover_px": cover_px, "time_stop_sessions": time_stop_sessions,
           "rule": rule, "note": note}
    data.setdefault("open", []).append(row)
    return row


def pnl_usd(pos: Mapping[str, Any], px: float | None) -> float | None:
    """A short's price result at ``px`` in USD: (entry - px) x units x multiplier. None for a put or without a price."""
    if px is None or pos.get("kind") == "put":
        return None
    return (float(pos["entry_px"]) - float(px)) * float(pos["units"]) * float(pos.get("multiplier") or 1.0)


def close_position(data: dict[str, Any], *, symbol: str, exit_px: float, exit_date: str, instrument: str | None = None,
                   units: float | None = None, reason: str = "hand", pnl: float | None = None) -> list[dict[str, Any]]:
    """Lift the open hedges on ``symbol`` (and ``instrument`` when given), oldest first, up to ``units`` (all when None).
    A partial lift splits the row: the rest stays open. ``pnl`` overrides the price result (a put's sale). Returns the
    closed rows."""
    left = None if units is None else float(units)
    keep, done = [], []
    for pos in data.get("open") or []:
        match = pos.get("symbol") == symbol and (instrument is None or pos.get("instrument") == instrument)
        if not match or (left is not None and left <= 0):
            keep.append(pos)
            continue
        take = float(pos["units"]) if left is None else min(float(pos["units"]), left)
        if left is not None:
            left -= take
        if take < float(pos["units"]):
            keep.append({**pos, "units": round(float(pos["units"]) - take, 6)})
        row = {**pos, "units": take, "exit_px": exit_px, "exit_date": exit_date, "exit_reason": reason}
        row["pnl_usd"] = _r(pnl_usd(row, exit_px))
        done.append(row)
    if not done:
        raise ValueError(f"no open hedge on {symbol}" + (f" in {instrument}" if instrument else ""))
    if pnl is not None:  # one stated result for the whole lift: split by units, never copied onto every row
        total = sum(float(r["units"]) for r in done)
        for r in done:
            r["pnl_usd"] = _r(pnl * float(r["units"]) / total) if total else _r(pnl / len(done))
    data["open"] = keep
    data.setdefault("closed", []).extend(done)
    return done


def first_event(pos: Mapping[str, Any], path: Sequence[tuple[date, float]]) -> tuple[str, date | None, float | None]:
    """Walk the closes after the entry (oldest first): the first close at or over the stop (STOP_HIT), at or under the
    cover (COVER_HIT), or the close at which the time stop runs out (TIME_UP); OPEN when none has happened yet."""
    stop, cover, ts = pos.get("stop_px"), pos.get("cover_px"), pos.get("time_stop_sessions")
    for k, (day, px) in enumerate(path, start=1):
        if stop is not None and px >= float(stop):
            return "STOP_HIT", day, px
        if cover is not None and px <= float(cover):
            return "COVER_HIT", day, px
        if ts is not None and k >= int(ts):
            return "TIME_UP", day, px
    return "OPEN", None, None


def mark_row(pos: Mapping[str, Any], *, path: Sequence[tuple[date, float]], line_held: bool, mark_source: str,
             mark_px: float | None = None, mark_date: date | None = None, fx: float = 1.0) -> dict[str, Any]:
    """One open hedge with its mark, P&L, distances to its levels (percent of the mark), the first level event since the
    entry and the status. ``path`` = the instrument's closes after the entry day, oldest first; the mark is its last
    close unless ``mark_px`` is given (the entry day's close, or the entry price before any close). ``fx`` turns a
    same-name hedge's quote currency into USD (1 for USD lines and for index / ETF instruments).

    Status precedence: LINE_SOLD (the line left the Book), MANUAL (a put: not marked), NO_MARK (no price), then the first
    event on the path (STOP_HIT / COVER_HIT / TIME_UP), else OPEN."""
    if path:
        mark_date, mark_px = path[-1]
    event, ev_day, ev_px = first_event(pos, path)
    if not line_held:
        status = "LINE_SOLD"
    elif pos.get("kind") == "put":
        status = "MANUAL"
    elif mark_px is None:
        status = "NO_MARK"
    else:
        status = event
    pnl = pnl_usd(pos, mark_px)
    at_event = pnl_usd(pos, ev_px)
    stop, cover = pos.get("stop_px"), pos.get("cover_px")
    ts = pos.get("time_stop_sessions")
    held = len(path)
    return {"hedge_id": pos.get("id"), "hedge_kind": pos.get("kind"),
            **{k: pos.get(k) for k in ("symbol", "instrument", "broker", "units", "unit_label", "entry_px", "entry_date",
                                         "stop_px", "cover_px", "time_stop_sessions", "rule", "note")},
            "notional_usd": _r(float(pos["units"]) * float(pos.get("multiplier") or 1.0) * float(mark_px or pos["entry_px"]) * fx, 0),
            "mark_px": _r(mark_px), "mark_date": mark_date.isoformat() if mark_date else None, "mark_source": mark_source,
            "hedge_pnl_usd": _r(pnl * fx, 0) if pnl is not None else None,
            "inst_move_pct": _r((mark_px / float(pos["entry_px"]) - 1.0) * 100.0) if mark_px else None,
            "to_stop_pct": _r((float(stop) / mark_px - 1.0) * 100.0) if stop and mark_px else None,
            "to_cover_pct": _r((float(cover) / mark_px - 1.0) * 100.0) if cover and mark_px else None,
            "sessions_held": held, "sessions_left": max(int(ts) - held, 0) if ts is not None else None,
            "hit_date": ev_day.isoformat() if ev_day else None, "hit_px": _r(ev_px),
            "pnl_at_hit_usd": _r(at_event * fx, 0) if at_event is not None else None,
            "open_status": status}


def realized_by_symbol(closed: Iterable[Mapping[str, Any]]) -> dict[str, float]:
    out: dict[str, float] = {}
    for r in closed:
        if r.get("pnl_usd") is not None:
            out[str(r["symbol"])] = out.get(str(r["symbol"]), 0.0) + float(r["pnl_usd"])
    return out


def net_breakeven(cost_usd: float | None, shares: float | None, realized_usd: float) -> dict[str, Any]:
    """The line's break-even per share before and after the banked hedge P&L (an economic read, not a tax basis)."""
    if not cost_usd or not shares:
        return {}
    be = cost_usd / shares
    return {"be_px": _r(be), "hedge_realized_usd": _r(realized_usd, 0), "be_net_px": _r((cost_usd - realized_usd) / shares)}


def open_symbols(data: Mapping[str, Any]) -> Sequence[str]:
    return sorted({str(r["symbol"]) for r in data.get("open") or []})
