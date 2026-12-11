"""Swing hedge: a few sessions of short CFD against a long line that is kept for the long term.

The hedge is a short on the same stock (a share CFD), opened for 1-10 sessions and closed again; the line is never sold.
Its P&L over the window is the raw move with the sign flipped, less the CFD costs (round-trip spread, financing and
borrow per day held). So a hedge only pays where the measured raw move after a state is negative by more than the cost.

A hedge state is one SQL condition on the panel store's features (recipe ``states``; ``defs`` are ``{macro}`` snippets as in
the lane book; extra columns: ``ai`` = the cluster flag, ``ind_<f>_med`` / ``ind_<f>_pr`` / ``ind_n`` = the industry's median
of ``ind_fields`` that day, the name's percent rank inside it and the industry's count, ``mkt_<f>`` = the cap-weighted floor
value). Tables (``write_swing_hedge``):

- ``states``: state x horizon (calendar days of the store's forward labels; ``sessions`` maps them to trading sessions): rows,
  days, names, raw mean (clipped) / median, ``p_down`` (share below 0), ``p_win`` (share below minus the cost: the hedge beat
  its cost), ``p_dn_big`` / ``p_up_big`` (odds of a raw move beyond -/+ ``big_move_pct``), q10 / q90, ``t`` on calendar blocks of
  h days (``move_blk_mean`` = the mean of those block means: the number the t is about, which can differ in sign from the
  row-weighted ``move_mean`` when a few busy days dominate; ``move_blk_h1`` / ``_h2`` its halves), halves, ``cost_pct``,
  ``hedge_ev_pct`` = -mean - cost (per 100 dollars hedged) and ``hedge_ev_blk_pct`` = -move_blk_mean - cost (each day weighs
  the same: the basis the hedge engine's triggers use).
- ``lines``: every Book line (and named ids): store features at the last store close, the premarket overlay (``pre_chg``),
  the states live at the close and with the overlay (``states_armed`` = live only with the overlay: the record starts at a
  close, so such a state is armed, not live, until the close confirms it), the hedge levels (``stop_px`` = close + stop_atr x ATR: cover the hedge on a
  close above it; ``cover_px`` = close - cover_atr x ATR, raised to the bounce band top when that is higher).
- ``tickets``: line x live state x horizon x ratio: notional, cost, ``hedge_ev_usd`` split into ``base_hedge_usd`` (the same
  hedge in an average state: the drift it gives up, less the cost) and ``edge_usd`` (what the state adds: base move - state
  move), ``p_win``, ``good_usd`` / ``bad_usd`` (the hedge
  at the state's q10 / q90 move: the bad case is the long's gain the hedge gives up), ``margin_usd`` (cash tied up), the
  line's q10 loss with and without the hedge.
- ``costs``: the cost and margin assumptions used. With ``costs.from_terms`` the cost is the default broker's share CFD from
  the hedge engine (generic_utils.hedge_instruments: spread + commissions - the short's carry, credited when the benchmark
  beats the markup); the full hedge sheet with units, cash and intervals is generic_utils.hedge_book.

No ranking across states, no composite, no course and no size: which line to hedge, when, and how much is judgment. The
record is in-sample on one store and mostly one regime; read n_days, t and both halves before a mean.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Mapping, Sequence

from generic_utils.panel_store import REPO_ROOT, default_store_path, load_store_recipe
from generic_utils.ranking import to_float
from generic_utils.series import qident

_f = to_float
DEFAULT_RECIPE = REPO_ROOT / "config" / "generic_utils" / "swing_hedge.json"


def load_recipe(path: str | Path | None = None) -> dict[str, Any]:
    return json.loads(Path(path or DEFAULT_RECIPE).read_text(encoding="utf-8"))


def _r(value: Any, digits: int = 2) -> float | None:
    v = _f(value)
    return None if v is None or math.isnan(v) else round(v, digits)


def cost_pct(h_days: int, costs: Mapping[str, Any]) -> float:
    """Round-trip spread plus financing and borrow for h calendar days, percent of the notional."""
    spread = float(costs.get("spread_bps_roundtrip") or 0) / 100.0
    carry = (float(costs.get("financing_pct_year") or 0) + float(costs.get("borrow_pct_year") or 0)) * h_days / 365.0
    return spread + carry


ENGINE_RECIPE = REPO_ROOT / "config" / "generic_utils" / "hedge_engine.json"


def state_cost_fn(recipe: Mapping[str, Any]) -> tuple[Any, str]:
    """(h_days -> cost percent of the notional, a note): the default broker's share CFD from the hedge engine terms when
    ``costs.from_terms`` is set and the engine recipe exists, else the recipe's own spread + financing + borrow."""
    costs = recipe.get("costs") or {}
    if costs.get("from_terms") and ENGINE_RECIPE.exists():
        from generic_utils.hedge_instruments import benchmark_pct, carry_pct_year, hold_cost, instruments_from, load_terms

        engine = json.loads(ENGINE_RECIPE.read_text(encoding="utf-8"))
        terms = load_terms(REPO_ROOT / str(engine.get("terms_file") or "config/generic_utils/hedge_terms.json"))
        broker = terms.get("default_broker") or "XTB"
        inst = next((i for i in instruments_from(engine, terms) if i.broker == broker and i.same_name), None)
        if inst is not None:
            bench = benchmark_pct(terms)

            def fn(h_days: int) -> float:
                return hold_cost(inst, 100.0, 0.0, days=h_days, benchmark=bench, dividend_usd=0.0)["cost_pct"]

            return fn, (f"{inst.key}: round-trip spread {inst.spread_pct_roundtrip}% + short carry {carry_pct_year(inst, bench):+.2f}%/yr "
                        f"(+ = credited) at benchmark {bench}%; {inst.spec_check()} (hedge_engine.json / hedge_terms.json).")
    return (lambda h_days: cost_pct(h_days, costs)), str(costs.get("note") or "")


TICKET_KEYS = ("ratio", "notional_usd", "cfd_cost_usd", "margin_usd", "hedge_ev_usd", "good_usd", "bad_usd", "line_q10_usd",
               "line_q10_hedged_usd", "base_hedge_usd", "edge_usd")


def hedge_ticket(value_usd: float, ratio: float, state: Mapping[str, Any], cost: float, margin_pct: float,
                 base: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """One hedge ticket: notional = ratio x line value; P&L = -(raw move) - cost, read at the state row's move_mean / move_q10 / move_q90.

    With ``base`` (the base state's row at the same horizon) the expected value splits into base_hedge_usd (the hedge in an
    average state) + edge_usd (base move - state move): hedge_ev_usd = base_hedge_usd + edge_usd."""
    notional = value_usd * ratio
    mean, q10, q90 = (_f(state.get(k)) for k in ("move_mean", "move_q10", "move_q90"))
    out = {"ratio": ratio, "notional_usd": round(notional), "cfd_cost_usd": round(notional * cost / 100.0),
           "margin_usd": round(notional * margin_pct / 100.0),
           "hedge_ev_usd": round(notional * (-mean - cost) / 100.0) if mean is not None else None,
           "good_usd": round(notional * (-q10 - cost) / 100.0) if q10 is not None else None,
           "bad_usd": round(notional * (-q90 - cost) / 100.0) if q90 is not None else None}
    out["line_q10_usd"] = round(value_usd * q10 / 100.0) if q10 is not None else None
    out["line_q10_hedged_usd"] = round(value_usd * q10 / 100.0 * (1 - ratio) - notional * cost / 100.0) if q10 is not None else None
    base_mean = _f((base or {}).get("move_mean"))
    out["base_hedge_usd"] = round(notional * (-base_mean - cost) / 100.0) if base_mean is not None else None
    out["edge_usd"] = round(notional * (base_mean - mean) / 100.0) if base_mean is not None and mean is not None else None
    return out


def hedge_levels(close: float | None, atrp: float | None, levels: Mapping[str, Any], band: Sequence[float | None] = ()) -> dict[str, Any]:
    """Stop: cover the hedge on a close above close + stop_atr x ATR. Cover: the highest bounce-band price at least min_gap_atr x ATR
    under the entry, else close - cover_atr x ATR (a band price already at the mark is no target for a short)."""
    if close is None or atrp is None:
        return {"stop_px": None, "cover_px": None, "cover_from": None}
    atr = close * atrp / 100.0
    stop = close + float(levels.get("stop_atr", 1.5)) * atr
    cover, source = close - float(levels.get("cover_atr", 2.0)) * atr, "atr"
    gap = float(levels.get("min_gap_atr", 1.0)) * atr
    for name, px in zip(("band_top", "band_low"), band):
        if px is not None and px <= close - gap and px > cover:
            cover, source = px, name
            break
    return {"stop_px": _r(stop), "cover_px": _r(cover), "cover_from": source}


def overlay(row: Mapping[str, Any], pre_chg: float | None) -> dict[str, Any]:
    """The last store row with today's premarket change standing in for the gap and compounded into the returns."""
    out = dict(row)
    if pre_chg is None:
        return out
    g = 1 + pre_chg / 100.0
    out["gap"] = pre_chg
    out["r_1d"] = pre_chg
    for k in ("r_1w", "r_1m", "r_3m"):
        v = _f(row.get(k))
        if v is not None:
            out[k] = ((1 + v / 100.0) * g - 1) * 100.0
    c = _f(row.get("close"))
    if c is not None:
        out["close"] = c * g
        for k in ("vs20", "vs50", "vs200"):
            v = _f(row.get(k))
            if v is not None:
                out[k] = ((1 + v / 100.0) * g - 1) * 100.0
    return out


def build_frame(con: Any, recipe: Mapping[str, Any]) -> dict[str, Any]:
    """Temp table ``sh``: floor rows with labels, industry / market columns, the cluster flag and one flag per state."""
    from generic_utils.lane_book import _lit, cluster_lists, expand

    floor = recipe.get("floor") or {}
    hs = [int(h) for h in recipe.get("horizons_days") or [1, 7, 14]]
    inds, ids = cluster_lists(recipe)
    lab = ", ".join(f"l.fwd_{h}d" for h in hs)
    con.execute(f"""CREATE OR REPLACE TEMP TABLE sh0 AS
        SELECT f.*, coalesce(f.ind IN ({_lit(inds)}) OR split_part(f.symbol, ':', 2) IN ({_lit(ids)}), FALSE) AS ai, {lab}
        FROM s.features f LEFT JOIN s.labels l USING (symbol, as_of)
        WHERE f.mcap >= {float(floor.get('mcap_min') or 0)} AND f.exchange IN ({_lit(floor.get('exchanges') or ['NASDAQ', 'NYSE', 'AMEX'])})""")
    extra = ["count(*) OVER (PARTITION BY as_of, ind) AS ind_n"]
    for fld in recipe.get("ind_fields") or []:
        q = qident(fld)
        extra += [f"median({q}) OVER (PARTITION BY as_of, ind) AS {qident('ind_' + fld + '_med')}",
                  f"CASE WHEN {q} IS NOT NULL THEN percent_rank() OVER (PARTITION BY as_of, ind, ({q} IS NULL) ORDER BY {q}) END AS {qident('ind_' + fld + '_pr')}",
                  f"sum(mcap * {q}) OVER (PARTITION BY as_of) / nullif(sum(CASE WHEN {q} IS NOT NULL THEN mcap END) OVER (PARTITION BY as_of), 0) AS {qident('mkt_' + fld)}"]
    con.execute(f"CREATE OR REPLACE TEMP TABLE sh1 AS SELECT *, {', '.join(extra)} FROM sh0")
    defs = dict(recipe.get("defs") or {})
    states = list(recipe.get("states") or [])
    flags = ", ".join(f"coalesce(({expand(st['where'], defs)}), FALSE) AS {qident('s_' + st['key'])}" for st in states)
    con.execute(f"CREATE OR REPLACE TEMP TABLE sh AS SELECT *, {flags} FROM sh1")
    con.execute("DROP TABLE sh0")
    con.execute("DROP TABLE sh1")
    day = con.execute("SELECT max(as_of) FROM sh").fetchone()[0]
    first = con.execute("SELECT min(as_of) FROM sh").fetchone()[0]
    mids = {}
    for h in hs:
        lo, hi = con.execute(f"SELECT min(as_of), max(as_of) FROM sh WHERE fwd_{h}d IS NOT NULL").fetchone()
        mids[h] = lo + (hi - lo) / 2 if lo and hi else None
    return {"day": day, "first_day": first, "horizons": hs, "mids": mids, "states": states, "defs": defs}


def state_table(con: Any, frame: Mapping[str, Any], recipe: Mapping[str, Any]) -> list[dict[str, Any]]:
    cost_for, _ = state_cost_fn(recipe)
    lo, hi = (recipe.get("clip_pct") or [-60, 120])[:2]
    big = float(recipe.get("big_move_pct") or 5)
    sessions = {str(k): v for k, v in (recipe.get("sessions") or {}).items()}
    out: list[dict[str, Any]] = []
    for st in frame["states"]:
        flag = qident("s_" + st["key"])
        base = con.execute(f"SELECT count(*), count(DISTINCT as_of), count(DISTINCT symbol) FROM sh WHERE {flag}").fetchone()
        n_live = con.execute(f"SELECT count(*) FROM sh WHERE {flag} AND as_of = ?", [frame["day"]]).fetchone()[0]
        for h in frame["horizons"]:
            c = cost_for(h)
            fx = f"CASE WHEN fwd_{h}d IS NOT NULL THEN greatest(least(fwd_{h}d, {float(hi)}), {float(lo)}) END"  # least/greatest skip NULLs
            mid = frame["mids"].get(h)
            mid_sql = f"DATE '{mid.isoformat()}'" if mid else "NULL"
            row = con.execute(f"""SELECT count(fwd_{h}d), count(DISTINCT CASE WHEN fwd_{h}d IS NOT NULL THEN as_of END),
                avg({fx}), median(fwd_{h}d), avg(CASE WHEN fwd_{h}d < 0 THEN 1.0 WHEN fwd_{h}d IS NOT NULL THEN 0.0 END),
                avg(CASE WHEN fwd_{h}d < {-c} THEN 1.0 WHEN fwd_{h}d IS NOT NULL THEN 0.0 END),
                avg(CASE WHEN fwd_{h}d <= {-big} THEN 1.0 WHEN fwd_{h}d IS NOT NULL THEN 0.0 END),
                avg(CASE WHEN fwd_{h}d >= {big} THEN 1.0 WHEN fwd_{h}d IS NOT NULL THEN 0.0 END),
                quantile_cont(fwd_{h}d, 0.1), quantile_cont(fwd_{h}d, 0.9),
                avg({fx}) FILTER (WHERE as_of < {mid_sql}), avg({fx}) FILTER (WHERE as_of >= {mid_sql})
                FROM sh WHERE {flag}""").fetchone()
            t = con.execute(f"""WITH d AS (SELECT as_of, avg({fx}) AS m FROM sh WHERE {flag} AND fwd_{h}d IS NOT NULL GROUP BY as_of),
                b AS (SELECT floor(date_diff('day', DATE '{frame['first_day'].isoformat()}', as_of) / {h}) AS blk, min(as_of) AS blk_start,
                             avg(m) AS bm FROM d GROUP BY blk)
                SELECT count(*), CASE WHEN count(*) >= 3 AND stddev_samp(bm) > 0 THEN avg(bm) / (stddev_samp(bm) / sqrt(count(*))) END,
                       avg(bm), avg(bm) FILTER (WHERE blk_start < {mid_sql}), avg(bm) FILTER (WHERE blk_start >= {mid_sql}) FROM b""").fetchone()
            mean = _r(row[2])
            out.append({"hedge_state": st["key"], "state_label": st.get("label"), "h": h, "sessions": sessions.get(str(h)),
                        "n_rows": base[0], "n_days": base[1], "n_names": base[2], "n_live": n_live,
                        "n": row[0], "n_lab_days": row[1], "move_mean": mean, "move_med": _r(row[3]),
                        "p_down": _r(100 * row[4], 1) if row[4] is not None else None,
                        "hedge_win": _r(100 * row[5], 1) if row[5] is not None else None,
                        "p_dn_big": _r(100 * row[6], 1) if row[6] is not None else None,
                        "p_up_big": _r(100 * row[7], 1) if row[7] is not None else None,
                        "move_q10": _r(row[8]), "move_q90": _r(row[9]), "move_h1": _r(row[10]), "move_h2": _r(row[11]),
                        "move_t": _r(t[1]), "move_blk_mean": _r(t[2]), "move_blk_h1": _r(t[3]), "move_blk_h2": _r(t[4]),
                        "n_blk": t[0], "cost_pct": _r(c, 3),
                        "hedge_ev_blk_pct": _r(-t[2] - c, 2) if t[2] is not None else None,
                        "scope": st.get("scope"),
                        "hedge_ev_pct": _r(-mean - c, 2) if mean is not None else None,
                        "where": st.get("where"), "why": st.get("why")})
    return out


def _premarket_map(pack: Path, recipe: Mapping[str, Any], book: Sequence[Mapping[str, Any]]) -> dict[str, float]:
    from generic_utils.scan_sources import rows_from_csv

    spec = recipe.get("premarket") or {}
    field = str(spec.get("field") or "pre_chg")
    out: dict[str, float] = {}
    for src in spec.get("sources") or []:
        path = Path(str(src).replace("{PACK}", pack.as_posix()))
        if not path.is_absolute():
            path = REPO_ROOT / path
        if path.exists():
            for r in rows_from_csv(path):
                v = _f(r.get(field))
                if v is not None and r.get("symbol") and str(r.get("pre_repeat")).lower() not in ("true", "1"):
                    out.setdefault(str(r["symbol"]), v)
    for b in book:
        v = _f(b.get(field))
        if v is not None and b.get("symbol"):
            out[str(b["symbol"])] = v
    return out


def store_scan_open(con: Any, day: Any, recipe: Mapping[str, Any]) -> tuple[bool, str | None]:
    """Was the store's file for ``day`` scanned after the US cash open? Then its row already holds today's gap and move.

    Reads ``s.ingest_log`` (newest scan_at of that day) against ``premarket.session_utc`` (UTC open / close hours for US
    daylight / standard time). No scan time = not open (the overlay stays, as before).
    """
    from generic_utils.market_sentiment import us_dst

    try:
        got = con.execute("SELECT max(scan_at) FROM s.ingest_log WHERE as_of = ?", [day]).fetchone()
    except Exception:  # noqa: BLE001 - an older store without ingest_log: keep the overlay
        return False, None
    scan_at = got[0] if got else None
    if scan_at is None:
        return False, None
    session = (recipe.get("premarket") or {}).get("session_utc") or {"dst": [13.5, 20.0], "std": [14.5, 21.0]}
    lo = float(((session.get("dst") if us_dst(scan_at.date()) else session.get("std")) or [14.5, 21.0])[0])
    return scan_at.hour + scan_at.minute / 60.0 >= lo, scan_at.isoformat(timespec="minutes")


def _live_states(con: Any, frame: Mapping[str, Any], row: Mapping[str, Any], cols: Sequence[str]) -> list[str]:
    """States true for one (possibly overlaid) row: evaluate each condition on a one-row table with the frame's columns."""
    from generic_utils.lane_book import expand

    vals = []
    for c in cols:
        v = row.get(c)
        if isinstance(v, bool) or v is None:
            vals.append("NULL" if v is None else ("TRUE" if v else "FALSE"))
        elif isinstance(v, (int, float)):
            vals.append(repr(float(v)))
        else:
            vals.append("'" + str(v).replace("'", "''") + "'")
    one = "SELECT " + ", ".join(f"{val} AS {qident(c)}" for c, val in zip(cols, vals))
    out = []
    for st in frame["states"]:
        if st["key"] == "base":
            continue
        try:
            got = con.execute(f"SELECT coalesce(({expand(st['where'], frame['defs'])}), FALSE) FROM ({one})").fetchone()[0]
        except Exception:  # noqa: BLE001 - a type mismatch on an overlaid value reads as not live
            got = False
        if got:
            out.append(st["key"])
    return out


def build_swing_hedge(pack_dir: str | Path, *, recipe: Mapping[str, Any] | None = None, ids: Sequence[str] = (),
                      store: str | Path | None = None) -> dict[str, Any]:
    import duckdb

    from generic_utils.lane_book import pack_capital
    from generic_utils.scan_sources import rows_from_csv

    pack = Path(pack_dir) if Path(pack_dir).is_absolute() else REPO_ROOT / pack_dir
    recipe = dict(recipe or load_recipe())
    store_path = Path(store) if store else default_store_path(load_store_recipe())
    capital, book, _ = pack_capital(pack)
    con = duckdb.connect()
    con.execute(f"ATTACH '{store_path.as_posix()}' AS s (READ_ONLY)")
    frame = build_frame(con, recipe)
    states = state_table(con, frame, recipe)
    by_state = {(r["hedge_state"], r["h"]): r for r in states}
    base_by_h = {r["h"]: r for r in states if r["hedge_state"] == "base"}

    lines_src = [dict(b) for b in book]
    have = {b["symbol"] for b in lines_src}
    for i in ids:
        sym = i if ":" in i else None
        if sym is None:
            got = con.execute("SELECT symbol FROM sh WHERE as_of = ? AND split_part(symbol, ':', 2) = ? ORDER BY mcap DESC LIMIT 1",
                              [frame["day"], i.upper()]).fetchone()
            sym = got[0] if got else i
        if sym not in have:
            lines_src.append({"symbol": sym, "value_usd": None, "named": True})
            have.add(sym)
    in_session, scan_at = store_scan_open(con, frame["day"], recipe)
    pre = {} if in_session else _premarket_map(pack, recipe, book)
    bands: dict[str, tuple[float | None, float | None]] = {}
    for path in (pack / "board" / "names.csv",):
        if path.exists():
            for r in rows_from_csv(path):
                bands[str(r.get("symbol"))] = (_f(r.get("bounce_high")), _f(r.get("bounce_low")))
    cols = [d[0] for d in con.execute("SELECT * FROM sh LIMIT 0").description]
    costs = recipe.get("costs") or {}
    margin_pct = float(costs.get("margin_pct") or 0)
    levels = recipe.get("levels") or {}
    lines: list[dict[str, Any]] = []
    tickets: list[dict[str, Any]] = []
    for b in lines_src:
        sym = str(b["symbol"])
        cur = con.execute("SELECT * FROM sh WHERE symbol = ? AND as_of = ?", [sym, frame["day"]])
        names = [d[0] for d in cur.description]
        got = cur.fetchone()
        rec: dict[str, Any] = {"symbol": sym, "value_usd": _r(b.get("value_usd"), 0), "wt_nav": _r(b.get("wt_nav")),
                               "vs_cost": _r(b.get("vs_cost")), "pre_chg": _r(pre.get(sym)), "in_store": got is not None}
        if got is None:
            rec["note"] = "not on the store floor (non-US or under the floor): no state record"
            lines.append(rec)
            continue
        row = dict(zip(names, got))
        rec.update({f: (_r(row.get(f)) if not isinstance(row.get(f), str) else row.get(f)) for f in recipe.get("line_fields") or []})
        rec["ai"] = bool(row.get("ai"))
        live_close = [st["key"] for st in frame["states"] if st["key"] != "base" and row.get("s_" + st["key"])]
        live_pre = _live_states(con, frame, overlay({c: row.get(c) for c in cols}, _f(pre.get(sym))), cols) if pre.get(sym) is not None else live_close
        rec["states_close"] = ", ".join(live_close) or None
        rec["states_pre"] = ", ".join(live_pre) or None
        rec["states_armed"] = ", ".join(s for s in live_pre if s not in live_close) or None
        close = _f(row.get("close"))
        px_now = close * (1 + _f(pre.get(sym)) / 100.0) if close is not None and pre.get(sym) is not None else close
        rec["px_now"] = _r(px_now)
        rec.update(hedge_levels(px_now, _f(row.get("atrp")), levels, bands.get(sym) or ()))
        rec["time_stop_sessions"] = ", ".join(str(v) for v in (recipe.get("sessions") or {}).values())
        value = _f(b.get("value_usd"))
        for key in dict.fromkeys(live_pre + live_close):
            for h in frame["horizons"]:
                st = by_state.get((key, h))
                if not st:
                    continue
                base = base_by_h.get(h) or {}
                for ratio in recipe.get("ratios") or [0.5]:
                    t = {"symbol": sym, "hedge_state": key, "scope": st.get("scope"), "entry_basis": "close", "live_on": "pre" if key in live_pre and key not in live_close else
                         ("both" if key in live_pre else "close"), "h": h, "sessions": st.get("sessions"),
                         "state_move": st.get("move_mean"), "base_move": base.get("move_mean"), "state_hedge_win": st.get("hedge_win"),
                         "state_t": st.get("move_t"), "state_n_days": st.get("n_lab_days"), "state_h1": st.get("move_h1"),
                         "state_h2": st.get("move_h2"), "hedge_ev_pct": st.get("hedge_ev_pct"), "cost_pct": st.get("cost_pct")}
                    t.update(dict.fromkeys(TICKET_KEYS))
                    t["ratio"] = ratio
                    if value:
                        t.update(hedge_ticket(value, float(ratio), st, float(st.get("cost_pct") or 0), margin_pct, base))
                    t.update({"stop_px": rec.get("stop_px"), "cover_px": rec.get("cover_px"), "cover_from": rec.get("cover_from")})
                    tickets.append(t)
        lines.append(rec)

    cost_for, cost_note = state_cost_fn(recipe)
    cost_rows = [{"h": h, "sessions": (recipe.get("sessions") or {}).get(str(h)), "cost_pct": _r(cost_for(h), 3), "cost_source": cost_note,
                  "spread_bps_roundtrip": costs.get("spread_bps_roundtrip"), "financing_pct_year": costs.get("financing_pct_year"),
                  "borrow_pct_year": costs.get("borrow_pct_year"), "margin_pct": costs.get("margin_pct")} for h in frame["horizons"]]
    return {"states": states, "lines": lines, "tickets": tickets, "costs": cost_rows,
            "spec": {"pack": pack.as_posix(), "store": store_path.as_posix(), "store_day": frame["day"].isoformat(),
                     "first_day": frame["first_day"].isoformat(), "horizons": frame["horizons"], "n_states": len(frame["states"]),
                     "n_lines": len(lines), "n_tickets": len(tickets), "n_premarket": len(pre), "store_scan_at": scan_at,
                     "in_session": in_session, "nav_usd": capital.get("nav_usd"),
                     "cash_usd": capital.get("cash_usd"), "costs_note": cost_note}}


def highlight_lines(payload: Mapping[str, Any]) -> list[str]:
    spec = payload["spec"]
    session = (f"store file scanned {spec.get('store_scan_at')} UTC, in session: overlay off, states_pre = states_close"
               if spec.get("in_session") else f"premarket overlay on {spec['n_premarket']} ids")
    out = [f"Swing hedge {spec['store_day']} (store {spec['first_day']}..{spec['store_day']}; {session}). "
           "Hedge P&L = -(raw move) - cost per 100 dollars hedged; read n_lab_days, t and both halves."]
    for r in payload["states"]:
        if r["h"] == 7:
            out.append(f"  {r['hedge_state']:16} 7d n={r['n']} days={r['n_lab_days']} move {r['move_mean']} med {r['move_med']} "
                       f"hedge_win {r['hedge_win']}% q10 {r['move_q10']} q90 {r['move_q90']} t {r['move_t']} halves {r['move_h1']}/{r['move_h2']} "
                       f"hedge_ev {r['hedge_ev_pct']} live {r['n_live']}")
    for ln in payload["lines"]:
        out.append(f"  {ln['symbol']:16} ${ln.get('value_usd')} pre {ln.get('pre_chg')} close-states [{ln.get('states_close') or '-'}] "
                   f"pre-states [{ln.get('states_pre') or '-'}] stop {ln.get('stop_px')} cover {ln.get('cover_px')}")
    return out


def write_swing_hedge(payload: Mapping[str, Any], out_dir: str | Path) -> dict[str, Any]:
    from generic_utils.run_export import write_run_export

    spec = payload["spec"]
    notes = [
        f"Store {spec['first_day']}..{spec['store_day']} (US floor); horizons {spec['horizons']} calendar days = 1 / 5 / 10 sessions; "
        f"{spec['n_states']} states, {spec['n_lines']} lines, {spec['n_tickets']} tickets; premarket overlay on {spec['n_premarket']} ids.",
        "Hedge = short CFD on the same stock for the window; its P&L is the raw move with the sign flipped, less cost_pct (spread + "
        "commissions - the short's carry over the days held; see Costs). hedge_ev_pct = -move_mean - cost_pct per 100 dollars hedged = "
        "the same hedge in an average state (base_hedge_usd) + the state's edge (edge_usd = base move - state move). hedge_win = share of "
        "past rows whose raw move was below -cost_pct. good_usd / bad_usd = the ticket at the state's q10 / q90 move.",
        "states_close = states live at the last store close; states_pre = with today's premarket change as the gap, compounded into the "
        "returns; states_armed = live only with the overlay (the record starts at a close: armed until the close confirms). stop_px = "
        "cover the hedge on a close above (stop_atr x ATR over the mark); cover_px = take it off (cover_atr x ATR under, or the bounce "
        "band top); time stop = the window's sessions. move_t is on calendar-block means (move_blk_mean), not on move_mean.",
        f"Costs: {spec.get('costs_note')}",
        "In-sample, one store, mostly one regime. No ranking, no composite, no course, no size.",
    ]
    out = write_run_export(out_dir, tool="generic_utils.swing_hedge",
                           tables={k: payload.get(k) or [] for k in ("lines", "tickets", "states", "costs")},
                           sources={"pack": spec["pack"], "store": spec["store"]}, notes=notes, extra={"spec": spec},
                           duckdb_name="swing_hedge.duckdb")
    (Path(out_dir) / "highlights.log").write_text("\n".join(highlight_lines(payload)) + "\n", encoding="utf-8")
    return out


def swing_hedge_local_main() -> None:
    from generic_utils.brief_history import latest_pack_dir

    pack = latest_pack_dir(REPO_ROOT / "logs" / "tradingview_analysis" / "operator_briefing" / "runs")
    if pack is None:
        raise SystemExit("No briefing_pack_* folder found")
    print(write_swing_hedge(build_swing_hedge(pack), pack / "swing_hedge"))


if __name__ == "__main__":
    swing_hedge_local_main()
