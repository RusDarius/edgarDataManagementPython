"""Hedge path record: what a hedge *rule* did on the panel store's daily closes, run the way a trader would run it.

A rule is one SQL condition on the swing-hedge frame (panel store features, the industry / market columns and the swing
states; recipe ``config/generic_utils/hedge_engine.json`` -> ``path.rules``; with ``include_states`` every swing state is
read as a rule too). On every name, a row where the rule is true opens a short on the name itself (a same-name hedge) at
that close. The hedge is lifted at the first close

- at or above the stop (entry + ``stop_atr`` x ATR%): the name went the other way;
- at or below the cover (entry - ``cover_atr`` x ATR%): the fall was banked;
- where the rule's ``exit_when`` is true (for example the 20-day average reclaimed);
- or after ``time_stop_sessions``.

One hedge at a time per name: the next start is taken only once the previous hedge is lifted (``cooldown_sessions`` later).

Per rule and scope (``industry`` = a held line's industry, ``cluster`` = the AI cluster, ``floor`` = every name; and each
held line on its own in ``path_line``):

- the hedges: count, names, start days, exits by reason, sessions held, the gross P&L per hedge in percent of the hedged
  notional (the name's fall), its quantiles, a t on calendar blocks of start days and both halves of the store;
- the cost per hedge at each broker's share CFD (spread + commissions + carry over the days held) and the net result;
- the overlay: the name held long all along with ``coverage`` of it shorted while a hedge is open, against holding it
  unhedged: the change in total return, maximum drawdown and worst 5-session window, and the share of sessions hedged.

Why both reads: a rule that cuts exposure after losses adds value only when losses carry on (Kaminski and Lo, 2014,
"When do stop-loss rules stop losses?"). Single names tend to give back falls without news within weeks (short-term reversal:
Lehmann 1990, Jegadeesh 1990), while falls on news carry on (Chan 2003). Volatility is easier to forecast than direction
(Moreira and Muir 2017). The rules on the recipe test those claims on this store; the record says which held here.

Closes only: a stop that filled intraday without a close through it is not seen, and a gap through a level counts in full.
In-sample on one store, mostly one regime. About 20 rules are read at once: one in twenty can look measured by chance,
which is why the evidence label needs both halves and a t of ``t_min``. No ranking across rules, no composite, no course.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Mapping, Sequence

import numpy as np

from generic_utils.hedge_instruments import Instrument, benchmark_pct, hold_cost

EXIT_REASONS = ("", "stop", "cover", "off", "time")  # index = the exit code
_EPOCH = date(1970, 1, 1)


def _r(value: Any, digits: int = 2) -> float | None:
    if value is None:
        return None
    v = float(value)
    return None if math.isnan(v) or math.isinf(v) else round(v, digits)


def _day(d: int) -> str:
    return (_EPOCH + timedelta(days=int(d))).isoformat()


# --- rules and rows ----------------------------------------------------------------------------------------


def path_rules(path_cfg: Mapping[str, Any], swing_recipe: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The rules to read: the recipe's ``path.rules`` and, with ``include_states``, one rule per swing state."""
    rules = [dict(r) for r in path_cfg.get("rules") or [] if r.get("key") and not str(r["key"]).startswith("_")]
    if path_cfg.get("include_states", True):
        for st in swing_recipe.get("states") or []:
            if st["key"] != "base":
                rules.append({"key": "state_" + st["key"], "label": st.get("label") or st["key"], "family": "swing state",
                              "where": "s_" + st["key"], "why": st.get("why")})
    return rules


@dataclass
class Rows:
    """The store's floor rows sorted by name and day, with one start flag and one exit flag per rule."""

    names: list[str]            # symbol per code
    sym: np.ndarray             # name code per row
    day: np.ndarray             # days since 1970-01-01
    close: np.ndarray
    seg: np.ndarray             # split segment: a path never crosses one
    atrp: np.ndarray            # ATR in percent of the close (NaN when missing: the stop and cover never fire)
    starts: dict[str, np.ndarray]
    exits: dict[str, np.ndarray]
    ind_of: dict[str, str]      # symbol -> industry at its last row
    ai_of: dict[str, bool]      # symbol -> in the AI cluster at its last row

    @property
    def n(self) -> int:
        return len(self.close)


def load_rows(con: Any, swing_recipe: Mapping[str, Any], path_cfg: Mapping[str, Any],
              rules: Sequence[Mapping[str, Any]]) -> Rows:
    """Build the swing frame (temp table ``sh``), add the derived columns (``rvol_avg``, ``sma20``, ``sma50``) into the
    temp table ``hp`` and fetch the arrays. ``con`` has the panel store attached as ``s``."""
    from generic_utils.lane_book import expand
    from generic_utils.swing_hedge import build_frame

    frame = build_frame(con, swing_recipe)
    defs = {**frame["defs"], **(path_cfg.get("defs") or {})}
    avg_rows = int(path_cfg.get("rvol_avg_rows", 60))
    con.execute(f"""CREATE OR REPLACE TEMP TABLE hp AS SELECT *,
        avg(rvol_20) OVER (PARTITION BY symbol ORDER BY as_of ROWS BETWEEN {avg_rows} PRECEDING AND 1 PRECEDING) AS rvol_avg,
        close / nullif(1 + vs20 / 100.0, 0) AS sma20, close / nullif(1 + vs50 / 100.0, 0) AS sma50
        FROM sh WHERE close > 0""")
    cols = [f"coalesce(({expand(r['where'], defs)}), FALSE) AS p_{i}" for i, r in enumerate(rules)]
    cols += [f"coalesce(({expand(r['exit_when'], defs)}), FALSE) AS x_{i}" for i, r in enumerate(rules) if r.get("exit_when")]
    d = con.execute(f"""SELECT symbol, as_of, ind, ai, close, coalesce(split_seq, 0) AS seg, atrp, {', '.join(cols)}
        FROM hp ORDER BY symbol, as_of""").fetchnumpy()
    names, sym = np.unique(np.asarray(d["symbol"], dtype=object).astype(str), return_inverse=True)
    last = np.r_[sym[1:] != sym[:-1], True]
    ind = np.asarray(d["ind"], dtype=object)
    ai = np.ma.filled(d["ai"], False).astype(bool)
    rows = Rows(names=list(names), sym=sym.astype(np.int64),
                day=(np.asarray(d["as_of"]).astype("datetime64[D]") - np.datetime64("1970-01-01", "D")).astype(np.int64),
                close=np.ma.filled(d["close"], np.nan).astype(float), seg=np.ma.filled(d["seg"], 0).astype(float),
                atrp=np.ma.filled(d["atrp"].astype(float), np.nan),
                starts={}, exits={},
                ind_of={names[s]: str(ind[i] or "") for i, s in zip(np.flatnonzero(last), sym[last])},
                ai_of={names[s]: bool(ai[i]) for i, s in zip(np.flatnonzero(last), sym[last])})
    for i, r in enumerate(rules):
        rows.starts[r["key"]] = np.ma.filled(d[f"p_{i}"], False).astype(bool)
        rows.exits[r["key"]] = np.ma.filled(d[f"x_{i}"], False).astype(bool) if r.get("exit_when") else np.zeros(rows.n, bool)
    return rows


def live_reads(con: Any, symbols: Sequence[str], rules: Sequence[Mapping[str, Any]], path_cfg: Mapping[str, Any],
               swing_recipe: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Per symbol, at its last store row: the day, the close, the rules true there and each rule's arm price
    (the recipe ``arm.px`` expression: the close that would turn the rule on, ``arm.side`` below / above)."""
    from generic_utils.lane_book import expand

    if not symbols:
        return {}
    defs = {**(swing_recipe.get("defs") or {}), **(path_cfg.get("defs") or {})}
    cols = [f"coalesce(({expand(r['where'], defs)}), FALSE) AS p_{i}" for i, r in enumerate(rules)]
    cols += [f"({expand(r['arm']['px'], defs)}) AS a_{i}" for i, r in enumerate(rules) if (r.get("arm") or {}).get("px")]
    ids = ", ".join("'" + s.replace("'", "''") + "'" for s in symbols)
    cur = con.execute(f"""SELECT symbol, as_of, close, {', '.join(cols)} FROM hp WHERE symbol IN ({ids})
        QUALIFY row_number() OVER (PARTITION BY symbol ORDER BY as_of DESC) = 1""")
    heads = [c[0] for c in cur.description]
    out: dict[str, dict[str, Any]] = {}
    for vals in cur.fetchall():
        row = dict(zip(heads, vals))
        live, arm = [], {}
        for i, r in enumerate(rules):
            if row.get(f"p_{i}"):
                live.append(r["key"])
            px = row.get(f"a_{i}")
            if px is not None and not (isinstance(px, float) and math.isnan(px)):
                arm[r["key"]] = float(px)
        out[str(row["symbol"])] = {"as_of": row["as_of"], "close": row["close"], "live": live, "arm": arm}
    return out


# --- the episode engine ------------------------------------------------------------------------------------


def forward_paths(close: np.ndarray, sym: np.ndarray, seg: np.ndarray, k_max: int) -> tuple[np.ndarray, np.ndarray]:
    """``ahead[i, k-1]`` = the row index k sessions after row i, ``valid`` where that row is the same name and split
    segment. Rows are sorted by name and day."""
    n = len(close)
    ahead = np.arange(n)[:, None] + np.arange(1, k_max + 1)[None, :]
    clipped = np.minimum(ahead, n - 1)
    valid = (ahead < n) & (sym[clipped] == sym[:, None]) & (seg[clipped] == seg[:, None])
    return clipped, valid


def exit_points(close: np.ndarray, atrp: np.ndarray, ahead: np.ndarray, valid: np.ndarray, off: np.ndarray, *,
                h: int, stop_atr: float, cover_atr: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """For every row as a start: sessions to the exit (1..h; 0 = the path leaves the store first), the exit code
    (1 stop, 2 cover, 3 off, 4 time) and the name's move from the start close to the exit close, in percent.

    On one close the price levels come first: a close through the stop is a stop even when the rule also turned off."""
    a, v = ahead[:, :h], valid[:, :h]
    with np.errstate(invalid="ignore", divide="ignore"):
        move = (close[a] / close[:, None] - 1.0) * 100.0
        stop = move >= (stop_atr * atrp)[:, None]
        cover = move <= -(cover_atr * atrp)[:, None]
    code = np.where(stop, 1, np.where(cover, 2, np.where(off[a], 3, 0)))
    code[:, h - 1] = np.where(code[:, h - 1] == 0, 4, code[:, h - 1])
    code = np.where(v, code, 0)
    hit = code > 0
    first = np.where(hit.any(1), hit.argmax(1), -1)
    rows = np.arange(len(close))
    pick = np.maximum(first, 0)
    k = np.where(first >= 0, first + 1, 0)
    return k, np.where(first >= 0, code[rows, pick], 0), np.where(first >= 0, move[rows, pick], np.nan)


def take_sequential(start: np.ndarray, k: np.ndarray, sym: np.ndarray, cooldown: int = 0) -> np.ndarray:
    """Start rows taken one hedge at a time per name: a start is skipped while the previous hedge is open."""
    out: list[int] = []
    cur, free_at = -1, -1
    k_list, sym_list = k.tolist(), sym.tolist()
    for i in np.flatnonzero(start & (k > 0)).tolist():
        if sym_list[i] != cur:
            cur, free_at = sym_list[i], -1
        if i < free_at:
            continue
        out.append(i)
        free_at = i + k_list[i] + cooldown
    return np.asarray(out, dtype=np.int64)


def cost_line(inst: Instrument, terms: Mapping[str, Any], *, notional: float = 10_000.0, px: float = 100.0) -> tuple[float, float]:
    """(fixed %, % per calendar day) of a same-name short: spread + commissions on opening and closing, then the carry
    (negative when the short is credited). Read off ``hold_cost`` at 0 and 365 days."""
    bench = benchmark_pct(terms, "USD")
    units = notional / px
    c0 = hold_cost(inst, notional, units, days=0.0, benchmark=bench)["cost_pct"]
    c1 = hold_cost(inst, notional, units, days=365.0, benchmark=bench)["cost_pct"]
    return float(c0), float(c1 - c0) / 365.0


@dataclass
class NameCurves:
    """Per name code: hedges, share of sessions hedged, and the overlay against holding unhedged (pp)."""

    n_hedges: np.ndarray
    hedged_time_pct: np.ndarray
    d_ret_pp: np.ndarray
    d_maxdd_pp: np.ndarray
    d_worst5_pp: np.ndarray
    ret_pct: np.ndarray
    maxdd_pct: np.ndarray


def _group_curves(lr: np.ndarray, gstart: np.ndarray, counts: np.ndarray, gid: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Per group of rows: total return, maximum drawdown and worst 5-row window (percent) of a log-return series whose
    first row per group is 0 (the curve starts flat)."""
    cs = np.cumsum(lr)
    level = cs - np.repeat(cs[gstart] - lr[gstart], counts)          # log level per group, 0 before its first step
    total = np.expm1(level[gstart + counts - 1]) * 100.0
    lift = gid * 1_000.0                                              # keeps one group's running max out of the next
    peak = np.maximum.accumulate(level + lift) - lift
    peak = np.maximum(peak, 0.0)
    maxdd = np.expm1(np.minimum.reduceat(level - peak, gstart)) * 100.0
    w = np.full(len(lr), np.inf)
    i = np.arange(len(lr) - 5)
    same = gid[i + 5] == gid[i]
    w[i[same]] = level[i[same] + 5] - level[i[same]]
    worst = np.minimum.reduceat(w, gstart)
    worst5 = np.where(np.isfinite(worst), np.expm1(worst) * 100.0, np.nan)
    return total, maxdd, worst5


def name_curves(rows: Rows, starts: np.ndarray, k: np.ndarray, cost_pct: np.ndarray, coverage: float) -> NameCurves:
    """Each name held long all along, with ``coverage`` of it shorted from a start close to its exit close, the cost
    taken on the exit row; against the same name unhedged. ``k`` (sessions to the exit) and ``cost_pct`` (percent of the
    hedged notional) are per row, read at the start rows."""
    n = rows.n
    same = np.r_[False, (rows.sym[1:] == rows.sym[:-1]) & (rows.seg[1:] == rows.seg[:-1])]
    step = np.zeros(n)
    step[1:] = np.where(same[1:], rows.close[1:] / rows.close[:-1] - 1.0, 0.0)
    on = np.zeros(n + 1)
    np.add.at(on, starts + 1, 1)
    np.add.at(on, starts + k[starts] + 1, -1)
    hedged = np.cumsum(on)[:n] > 0
    charge = np.zeros(n)
    np.add.at(charge, starts + k[starts], coverage * cost_pct[starts] / 100.0)
    step_h = step * (1.0 - coverage * hedged) - charge
    gid = rows.sym
    gstart = np.flatnonzero(np.r_[True, gid[1:] != gid[:-1]])
    counts = np.diff(np.r_[gstart, n])
    u = _group_curves(np.log1p(np.maximum(step, -0.99)), gstart, counts, gid)
    hh = _group_curves(np.log1p(np.maximum(step_h, -0.99)), gstart, counts, gid)
    n_names = len(rows.names)
    n_hedges = np.bincount(rows.sym[starts], minlength=n_names)
    out = NameCurves(n_hedges=n_hedges, hedged_time_pct=np.zeros(n_names), d_ret_pp=np.full(n_names, np.nan),
                     d_maxdd_pp=np.full(n_names, np.nan), d_worst5_pp=np.full(n_names, np.nan),
                     ret_pct=np.full(n_names, np.nan), maxdd_pct=np.full(n_names, np.nan))
    codes = gid[gstart]
    out.hedged_time_pct[codes] = np.add.reduceat(hedged.astype(float), gstart) / counts * 100.0
    out.d_ret_pp[codes] = hh[0] - u[0]
    out.d_maxdd_pp[codes] = hh[1] - u[1]          # positive = a shallower drawdown with the hedge
    out.d_worst5_pp[codes] = hh[2] - u[2]         # positive = a smaller worst week
    out.ret_pct[codes] = u[0]
    out.maxdd_pct[codes] = u[1]
    return out


@dataclass
class RuleRun:
    """One rule run on every name: the hedges taken (row index of each start) and their outcomes."""

    rule: Mapping[str, Any]
    start: np.ndarray           # start row per hedge
    sessions: np.ndarray
    code: np.ndarray
    gross_pct: np.ndarray       # the short's result before costs, percent of the hedged notional (= minus the move)
    days: np.ndarray            # calendar days held
    cost: dict[str, np.ndarray]  # broker -> cost per hedge, percent of the hedged notional
    curves: NameCurves


def run_rule(rows: Rows, rule: Mapping[str, Any], ahead: np.ndarray, valid: np.ndarray, path_cfg: Mapping[str, Any],
             costs: Mapping[str, tuple[float, float]], default_broker: str, coverage: float) -> RuleRun:
    h = int(rule.get("time_stop_sessions") or path_cfg.get("time_stop_sessions", 5))
    k, code, move = exit_points(rows.close, rows.atrp, ahead, valid, rows.exits[rule["key"]], h=h,
                                stop_atr=float(rule.get("stop_atr") or path_cfg.get("stop_atr", 1.5)),
                                cover_atr=float(rule.get("cover_atr") or path_cfg.get("cover_atr", 2.0)))
    starts = take_sequential(rows.starts[rule["key"]], k, rows.sym, int(path_cfg.get("cooldown_sessions", 0)))
    ends = starts + k[starts]
    days = (rows.day[ends] - rows.day[starts]).astype(float)
    cost = {b: fixed + per_day * days for b, (fixed, per_day) in costs.items()}
    full = np.zeros(rows.n)
    full[starts] = cost.get(default_broker, np.zeros(len(starts)))
    curves = name_curves(rows, starts, k, full, coverage)
    return RuleRun(rule=rule, start=starts, sessions=k[starts].astype(float), code=code[starts], gross_pct=-move[starts],
                   days=days, cost=cost, curves=curves)


# --- records -----------------------------------------------------------------------------------------------


def _blocks(day: np.ndarray, values: np.ndarray, first_day: int, block_days: int) -> np.ndarray:
    """Mean per calendar block of start days (each block weighs the same: busy days do not carry the record)."""
    if not len(values):
        return np.empty(0)
    blk = (day - first_day) // max(block_days, 1)
    _, inv = np.unique(blk, return_inverse=True)
    return np.bincount(inv, weights=values) / np.bincount(inv)


def record(run: RuleRun, rows: Rows, hedge_mask: np.ndarray, name_mask: np.ndarray, *, default_broker: str,
           first_day: int, mid_day: int, block_days: int, evidence: Mapping[str, Any]) -> dict[str, Any]:
    """One rule over one scope: the hedges in ``hedge_mask`` and the overlay medians over the names in ``name_mask``
    that took at least one hedge."""
    g = run.gross_pct[hedge_mask]
    day = rows.day[run.start[hedge_mask]]
    n = int(len(g))
    rec: dict[str, Any] = {"n_hedges": n, "start_days": int(len(np.unique(day))) if n else 0}
    if not n:
        rec["path_evidence"] = "FEW_HEDGES"
        return rec
    cost_def = run.cost[default_broker][hedge_mask] if default_broker in run.cost else np.zeros(n)
    codes = run.code[hedge_mask]
    blk = _blocks(day, g, first_day, block_days)
    blk_mean = float(blk.mean())
    se = float(blk.std(ddof=1) / math.sqrt(len(blk))) if len(blk) >= 3 and blk.std(ddof=1) > 0 else None
    early, late = day < mid_day, day >= mid_day
    h1 = float(_blocks(day[early], g[early], first_day, block_days).mean()) if early.any() else None
    h2 = float(_blocks(day[late], g[late], first_day, block_days).mean()) if late.any() else None
    c_mean = float(cost_def.mean())
    rec.update({
        "first_hedge": _day(day.min()), "last_hedge": _day(day.max()),
        "sessions_mean": _r(run.sessions[hedge_mask].mean(), 1),
        **{f"exit_{EXIT_REASONS[c]}_pct": _r((codes == c).mean() * 100.0, 1) for c in (1, 2, 3, 4)},
        "hit_pct": _r(((g - cost_def) > 0).mean() * 100.0, 1),
        "gross_mean_pct": _r(g.mean()), "gross_med_pct": _r(np.median(g)),
        "gross_q10_pct": _r(np.quantile(g, 0.10)), "gross_q90_pct": _r(np.quantile(g, 0.90)),
        "gross_blk_pct": _r(blk_mean), "n_blocks": int(len(blk)),
        "gross_t": _r(blk_mean / se) if se else None, "gross_h1_pct": _r(h1), "gross_h2_pct": _r(h2),
    })
    for b, c in run.cost.items():
        rec[f"cost_{b.lower()}_pct"] = _r(c[hedge_mask].mean(), 3)
        rec[f"net_{b.lower()}_pct"] = _r(g.mean() - c[hedge_mask].mean())
    rec.update({"net_blk_pct": _r(blk_mean - c_mean), "net_t": _r((blk_mean - c_mean) / se) if se else None,
                "net_h1_pct": _r(h1 - c_mean) if h1 is not None else None,
                "net_h2_pct": _r(h2 - c_mean) if h2 is not None else None})
    rec["path_evidence"] = evidence_label(rec, evidence)
    took = name_mask & (run.curves.n_hedges > 0)
    cv = run.curves
    rec.update({"names_hedged": int(took.sum()),
                "hedged_time_pct": _r(np.nanmedian(cv.hedged_time_pct[took]), 1) if took.any() else None,
                "d_ret_pp": _r(np.nanmedian(cv.d_ret_pp[took])) if took.any() else None,
                "d_maxdd_pp": _r(np.nanmedian(cv.d_maxdd_pp[took])) if took.any() else None,
                "d_worst5_pp": _r(np.nanmedian(cv.d_worst5_pp[took])) if took.any() else None})
    rec["insure_read"] = insurance_label(rec["d_ret_pp"], rec["d_maxdd_pp"], rec.get("net_blk_pct"))
    d_ret = rec["d_ret_pp"]
    rec["dd_per_ret"] = _r(rec["d_maxdd_pp"] / -d_ret) if rec["insure_read"] == "COSTS" and d_ret is not None and d_ret < 0 else None
    return rec


def insurance_label(d_ret_pp: float | None, d_maxdd_pp: float | None, net_pct: float | None = None) -> str | None:
    """The overlay read as insurance: FREE (a shallower drawdown, the median name gave up no return and the average
    hedge did not lose after cost), COSTS (a shallower drawdown for some return: ``dd_per_ret`` = drawdown points cut per
    return point the median name gave up; empty when only the average hedge lost: a few rallies carried the cost),
    NO_CUT (the drawdown was not cut)."""
    if d_ret_pp is None or d_maxdd_pp is None:
        return None
    if d_maxdd_pp <= 0:
        return "NO_CUT"
    return "FREE" if d_ret_pp >= 0 and (net_pct is None or net_pct >= 0) else "COSTS"


def evidence_label(rec: Mapping[str, Any], evidence: Mapping[str, Any]) -> str:
    """FEW_HEDGES (too few start days or hedges), MEASURED (net of the default broker's cost: t at or over ``t_min`` and both
    halves above 0), DIRECTION (the net block mean above 0 only), NO_EDGE (the hedges lost after cost)."""
    if (rec.get("start_days") or 0) < int(evidence.get("min_days", 15)) or (rec.get("n_hedges") or 0) < int(evidence.get("min_hedges", 30)):
        return "FEW_HEDGES"
    net, t, h1, h2 = rec.get("net_blk_pct"), rec.get("net_t"), rec.get("net_h1_pct"), rec.get("net_h2_pct")
    if net is not None and t is not None and t >= float(evidence.get("t_min", 2.0)) and (h1 or 0) > 0 and (h2 or 0) > 0:
        return "MEASURED"
    return "DIRECTION" if net is not None and net > 0 else "NO_EDGE"


def episode_rows(run: RuleRun, rows: Rows, code: int, *, size_usd: float, default_broker: str, coverage: float) -> list[dict[str, Any]]:
    """The hedges one rule took on one name, with dollars at today's size (coverage x the line's value)."""
    pick = rows.sym[run.start] == code
    out = []
    for j in np.flatnonzero(pick):
        i = int(run.start[j])
        end = i + int(run.sessions[j])
        gross = float(run.gross_pct[j])
        net = gross - float(run.cost[default_broker][j]) if default_broker in run.cost else gross
        move = -gross
        out.append({"symbol": rows.names[code], "rule": run.rule["key"], "hedge_start": _day(rows.day[i]),
                    "hedge_exit": _day(rows.day[end]), "sessions_held": int(run.sessions[j]), "days_held": int(run.days[j]), "exit_reason": EXIT_REASONS[int(run.code[j])],
                    "entry_px": _r(rows.close[i]), "exit_px": _r(rows.close[end]), "line_move_pct": _r(move),
                    "hedge_gross_pct": _r(gross), "hedge_net_pct": _r(net),
                    "net_usd": round(net / 100.0 * coverage * size_usd) if size_usd else None,
                    "line_hedged_pct": _r(move * (1.0 - coverage) + coverage * (net - gross))})
    return out


# --- orchestration -----------------------------------------------------------------------------------------


def build_path_record(con: Any, *, engine: Mapping[str, Any], swing_recipe: Mapping[str, Any], instruments: Sequence[Instrument],
                      terms: Mapping[str, Any], lines: Mapping[str, float], coverage: float) -> dict[str, Any]:
    """Run every rule on every floor name; read the scopes of the held lines.

    ``lines`` = held symbol -> value in USD (the size the line's own dollars are read at). Returns the tables
    ``path_rules`` (rule x scope), ``path_line`` (held line x rule, with the scope that qualifies it) and
    ``path_episodes`` (the held lines' hedges), plus ``live`` (per held line: the rules true at its last close and the arm
    prices) and ``spec``."""
    path_cfg = engine.get("path") or {}
    rules = path_rules(path_cfg, swing_recipe)
    rows = load_rows(con, swing_recipe, path_cfg, rules)
    h_max = max([int(r.get("time_stop_sessions") or path_cfg.get("time_stop_sessions", 5)) for r in rules] + [1])
    ahead, valid = forward_paths(rows.close, rows.sym, rows.seg, h_max)
    by_key = {i.key: i for i in instruments}
    costs = {}
    for key in path_cfg.get("cost_instruments") or ["XTB:SAME", "IBKR:SAME"]:
        if key in by_key:
            costs[by_key[key].broker] = cost_line(by_key[key], terms, notional=float(path_cfg.get("cost_notional_usd", 10_000)))
    default_broker = str(terms.get("default_broker") or next(iter(costs), "XTB"))
    first_day, last_day = int(rows.day.min()), int(rows.day.max())
    mid_day = first_day + (last_day - first_day) // 2
    block_days = int(path_cfg.get("block_days", 7))
    ev = path_cfg.get("evidence") or {}
    code_of = {s: i for i, s in enumerate(rows.names)}
    held = [s for s in lines if s in code_of]

    # scope instances: (scope, label) -> name mask
    min_names = int(path_cfg.get("min_scope_names", 8))
    ind_arr = np.asarray([rows.ind_of.get(s, "") for s in rows.names], dtype=object)
    ai_arr = np.asarray([rows.ai_of.get(s, False) for s in rows.names], dtype=bool)
    scopes: dict[tuple[str, str], np.ndarray] = {}
    wanted = [str(s) for s in path_cfg.get("scopes") or ["industry", "cluster", "floor"]]
    if "industry" in wanted:
        for s in held:
            label = rows.ind_of.get(s) or ""
            mask = ind_arr == label
            if label and mask.sum() >= min_names:
                scopes[("industry", label)] = mask
    if "cluster" in wanted and ai_arr.sum() >= min_names:
        scopes[("cluster", "AI cluster")] = ai_arr
    if "floor" in wanted:
        scopes[("floor", "floor")] = np.ones(len(rows.names), bool)

    rule_rows: list[dict[str, Any]] = []
    line_rows: list[dict[str, Any]] = []
    episodes: list[dict[str, Any]] = []
    for rule in rules:
        run = run_rule(rows, rule, ahead, valid, path_cfg, costs, default_broker, coverage)
        sym_of_hedge = rows.sym[run.start]
        base = {"rule": rule["key"], "rule_label": rule.get("label"), "rule_family": rule.get("family"),
                "rule_where": rule.get("where"), "exit_when": rule.get("exit_when")}
        for (scope, label), mask in scopes.items():
            rec = record(run, rows, mask[sym_of_hedge], mask, default_broker=default_broker, first_day=first_day,
                         mid_day=mid_day, block_days=block_days, evidence=ev)
            rule_rows.append({**base, "rec_scope": scope, "scope_label": label, "scope_names": int(mask.sum()), **rec})
        for s in held:
            c = code_of[s]
            one = np.zeros(len(rows.names), bool)
            one[c] = True
            rec = record(run, rows, sym_of_hedge == c, one, default_broker=default_broker, first_day=first_day,
                         mid_day=mid_day, block_days=block_days, evidence={**ev, "min_days": 1, "min_hedges": 1})
            eps = episode_rows(run, rows, c, size_usd=float(lines[s]), default_broker=default_broker, coverage=coverage)
            line_rows.append({"symbol": s, **base, "n_hedges": rec.get("n_hedges"), "hit_pct": rec.get("hit_pct"),
                              "gross_mean_pct": rec.get("gross_mean_pct"),
                              **{f"net_{b.lower()}_pct": rec.get(f"net_{b.lower()}_pct") for b in costs},
                              "net_usd_total": sum(e["net_usd"] or 0 for e in eps) if eps else 0,
                              "hedged_time_pct": _r(run.curves.hedged_time_pct[c], 1), "d_ret_pp": _r(run.curves.d_ret_pp[c]),
                              "d_maxdd_pp": _r(run.curves.d_maxdd_pp[c]), "d_worst5_pp": _r(run.curves.d_worst5_pp[c]),
                              "line_ret_pct": _r(run.curves.ret_pct[c]), "line_maxdd_pct": _r(run.curves.maxdd_pct[c]),
                              "last_hedge": eps[-1]["hedge_start"] if eps else None})
            episodes += eps

    live = live_reads(con, held, rules, path_cfg, swing_recipe)
    qualify = [str(s) for s in path_cfg.get("qualify_scopes") or ["industry", "cluster", "floor"]]
    by_rule_scope = {(r["rule"], r["rec_scope"], r["scope_label"]): r for r in rule_rows}
    for row in line_rows:
        s = row["symbol"]
        q = _qualify_scope(qualify, rows.ind_of.get(s), rows.ai_of.get(s, False), scopes)
        rec = by_rule_scope.get((row["rule"], *q)) if q else None
        lv = live.get(s) or {}
        row.update({"live_now": row["rule"] in (lv.get("live") or []), "arm_px": _r((lv.get("arm") or {}).get(row["rule"])),
                    "q_scope": f"{q[0]}: {q[1]}" if q else None, "q_hedges": (rec or {}).get("n_hedges"),
                    "q_net_pct": (rec or {}).get("net_blk_pct"), "q_net_t": (rec or {}).get("net_t"),
                    "q_net_h1_pct": (rec or {}).get("net_h1_pct"), "q_net_h2_pct": (rec or {}).get("net_h2_pct"),
                    "q_d_maxdd_pp": (rec or {}).get("d_maxdd_pp"), "q_d_ret_pp": (rec or {}).get("d_ret_pp"),
                    "q_d_worst5_pp": (rec or {}).get("d_worst5_pp"), "q_hedged_time_pct": (rec or {}).get("hedged_time_pct"),
                    "q_names_hedged": (rec or {}).get("names_hedged"), "q_insure_read": (rec or {}).get("insure_read"),
                    "q_dd_per_ret": (rec or {}).get("dd_per_ret"), "q_evidence": (rec or {}).get("path_evidence")})
    spec = {"rules": len(rules), "names": len(rows.names), "rows": rows.n, "first_day": _day(first_day), "last_day": _day(last_day),
            "coverage": coverage, "default_broker": default_broker,
            "costs": {b: {"fixed_pct": _r(f, 3), "per_day_pct": _r(d, 5)} for b, (f, d) in costs.items()},
            "scopes": [f"{a}: {b}" for a, b in scopes]}
    return {"path_rules": rule_rows, "path_line": line_rows, "path_episodes": episodes, "live": live, "spec": spec}


def _qualify_scope(order: Sequence[str], ind: str | None, ai: bool, scopes: Mapping[tuple[str, str], Any]) -> tuple[str, str] | None:
    """The scope a held line's rules are judged in: the first of ``order`` the line belongs to and that was read."""
    for scope in order:
        key = {"industry": ("industry", ind or ""), "cluster": ("cluster", "AI cluster") if ai else None,
               "floor": ("floor", "floor")}.get(scope)
        if key and key in scopes:
            return key
    return None


def _insure_order(r: Mapping[str, Any]) -> tuple:
    """FREE before COSTS; inside FREE the deeper drawdown cut, inside COSTS more drawdown cut per return point."""
    free = r.get("q_insure_read") == "FREE"
    return (free, (r.get("q_d_maxdd_pp") or 0.0) if free else (r.get("q_dd_per_ret") or 0.0))


def line_decision(path_line: Sequence[Mapping[str, Any]], symbol: str, close: float | None,
                  insure_cfg: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Two separate reads of a held line's rules, in the line's qualify scope (never blended):

    - trade: a rule live at the close and MEASURED net of the default broker's cost (``trade_rule``); else the strongest
      record by net t for reference (``trade_best_*``);
    - insurance: the rules whose overlay cut the scope's drawdown (``q_insure_read`` FREE, or COSTS with at least
      ``min_dd_per_ret`` drawdown points per return point; at least ``min_names_hedged`` names and ``min_d_maxdd_pp``;
      families not in ``exclude_families``), FREE first, then the most drawdown cut per return point; the best live one is
      ``insure_rule``, the best armable one (an ``arm_px``) is ``arm_rule``."""
    cfg = insure_cfg or {}
    mine = [r for r in path_line if r["symbol"] == symbol]
    out: dict[str, Any] = {}
    if not mine:
        return out
    out["path_scope"] = mine[0].get("q_scope")
    trade = [r for r in mine if r.get("q_evidence") == "MEASURED" and r.get("live_now")]
    if trade:
        t = max(trade, key=lambda r: r.get("q_net_pct") or -1e9)
        out.update({"trade_rule": t["rule"], "trade_net_pct": t.get("q_net_pct"), "trade_net_t": t.get("q_net_t"),
                    "trade_halves": f"{t.get('q_net_h1_pct')} / {t.get('q_net_h2_pct')}"})
    read = [r for r in mine if r.get("q_evidence") not in (None, "THIN") and r.get("q_net_t") is not None]
    if read:
        b = max(read, key=lambda r: r["q_net_t"])
        out.update({"trade_best_rule": b["rule"], "trade_best_net_pct": b.get("q_net_pct"), "trade_best_t": b.get("q_net_t"),
                    "trade_best_evidence": b.get("q_evidence")})
    skip = set(cfg.get("exclude_families") or ["baseline"])
    floor = float(cfg.get("min_dd_per_ret", 1.0))
    ins = [r for r in mine if r.get("rule_family") not in skip
           and (r.get("q_names_hedged") or 0) >= int(cfg.get("min_names_hedged", 8))
           and (r.get("q_d_maxdd_pp") or 0.0) >= float(cfg.get("min_d_maxdd_pp", 1.0))
           and (r.get("q_insure_read") == "FREE" or (r.get("q_insure_read") == "COSTS" and (r.get("q_dd_per_ret") or 0.0) >= floor))]
    ins.sort(key=_insure_order, reverse=True)
    live = next((r for r in ins if r.get("live_now")), None)
    # An arm price is a level the close can fall to; one above the close (the average is already lost but the rule
    # wants a cross today) is not a price alert.
    arm = next((r for r in ins if not r.get("live_now") and r.get("arm_px") and close and r["arm_px"] < close), None)
    for prefix, r in (("insure", live), ("arm", arm)):
        if r is None:
            continue
        out.update({f"{prefix}_rule": r["rule"], f"{prefix}_read": r.get("q_insure_read"),
                    f"{prefix}_d_maxdd_pp": r.get("q_d_maxdd_pp"), f"{prefix}_d_ret_pp": r.get("q_d_ret_pp"),
                    f"{prefix}_d_worst5_pp": r.get("q_d_worst5_pp"), f"{prefix}_time_pct": r.get("q_hedged_time_pct"),
                    f"{prefix}_net_pct": r.get("q_net_pct"), f"{prefix}_line_hedges": r.get("n_hedges"),
                    f"{prefix}_line_usd": r.get("net_usd_total")})
    if arm is not None:
        out["arm_px"] = arm.get("arm_px")
        out["arm_side"] = "below"
    return out
