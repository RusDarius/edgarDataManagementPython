"""Hedge book: the short hedge that offsets part of each held line's next 1 / 5 / 10 sessions, per instrument and broker.

For every Book line (and named ids at any dollar size) and every instrument in config/generic_utils/hedge_engine.json
(XTB index / ETF / share CFDs, IBKR index / share CFDs, micro futures, short ETF shares, puts), with the operator's terms
from config/generic_utils/hedge_terms.json on top:

- the hedge ratio to the instrument's proxy: the store's OLS slope on non-overlapping H-session windows, its standard error,
  shrunk toward TradingView's beta (a precision-weighted mix), R^2 and the out-of-sample HE (first half fit, second half
  read); same-name hedges have a ratio of exactly 1;
- the size: notional = coverage x ratio x line value (with a low / high from the ratio's SE), units on the lot step, the
  rounding in dollars, what the hedge makes per 1% move of the instrument beside what the line loses on that move;
- the cost over the hold (spread, commissions, swap / financing / basis carry, dividends; a put's premium) and the cash:
  initial margin plus an adverse move (the smaller of the q99 rise and the stop plus a q99 gap), at the broker's close-out
  level (``cash_min_usd``) and at a 100% margin level (``cash_comfort_usd``), against the cash available (``fit``);
- the record: the line's q05 over the window unhedged and hedged at the size actually placed, the protection with a
  moving-block bootstrap band, the average give-up (the store's drift plus costs), an evidence label;
- levels: stop / cover on the instrument (ATR rules; same-name hedges take swing_hedge's levels), the time stop = H.

Status per held line (recipe ``triggers``): LIVE when a swing state that beat its cost in both halves of the store is live at
the close, the line prints inside the window, or event risk reads WARN_STRONG; ARMED when such a state is live only on the
premarket overlay (its record starts at a close); NONE otherwise. ``call`` = RECOMMENDED only on a held LIVE line; every
other held line gets the same row as COULD (what the hedge would look like); named ids are CALC.

Path rules (generic_utils.hedge_path, recipe ``path``): every hedge rule run on the store with its stop / cover / time stop,
read twice and never blended: as a trade (net of cost, MEASURED in the line's scope: a live one is a trigger) and as
insurance (the drawdown it cut per return point given up). Open hedges (generic_utils.hedge_positions, the operator's
``hedge_positions.json``) are marked and checked against their levels. Each held line gets one ``plan_action`` (HEDGE,
INSURE, ARM, HOLD_HEDGE, TAKE, LIFT, ROLL, NONE) with ``plan_text`` and the size / levels to type in (``plan_*``).

Tables (PACK/hedge/hedge.duckdb): ``sheet`` (one row per line), ``ladder`` (line x instrument x horizon x coverage),
``ratios`` (line x proxy x horizon), ``book`` (the whole Book as one line against the index / ETF hedges), ``proxies``
(members and tracking against the ETF scans), ``instruments`` (terms, sources, what is verified / yours / estimated),
``path_rules`` (rule x scope), ``path_line`` (held line x rule), ``path_episodes`` (the held lines' past hedges),
``open`` / ``closed`` (placed hedges), ``oos`` (the monthly walk-forward of each cross-hedge).

No ranking across lines, no composite, no course: whether to hedge, how much and when is judgment. In-sample on one store
and mostly one regime (a rising market: the give-up is large); read the bands, n_indep and he_oos before a point value.
"""

from __future__ import annotations

import glob
import json
import math
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

from generic_utils.hedge_instruments import (Instrument, benchmark_pct, broker_cash, cash_needed, for_symbol, hold_cost,
                                             instruments_from, load_terms, put_cost, put_quote, symbol_terms, units_for)
from generic_utils.hedge_path import build_path_record, line_decision
from generic_utils.hedge_positions import (load_positions, mark_row, net_breakeven, realized_by_symbol)
from generic_utils.hedge_sizing import WindowSet, adverse_move_pct, ols, out_of_sample_he, paired_windows, shrink, walk_forward
from generic_utils.panel_store import REPO_ROOT, default_store_path, load_store_recipe
from generic_utils.ranking import to_float
from generic_utils.scan_sources import rows_from_csv

_f = to_float
DEFAULT_RECIPE = REPO_ROOT / "config" / "generic_utils" / "hedge_engine.json"
SWING_RECIPE = REPO_ROOT / "config" / "generic_utils" / "swing_hedge.json"
ETF_GLOB = "logs/tradingview_analysis/etf_analysis/duckdb_runs/iso_year=*/week=*/etf_analysis_*.duckdb"
BOOK_ID = "BOOK"
LIVE_ID = "LIVE_SET"


def load_recipe(path: str | Path | None = None) -> dict[str, Any]:
    return json.loads(Path(path or DEFAULT_RECIPE).read_text(encoding="utf-8"))


def _r(value: Any, digits: int = 2) -> float | None:
    v = _f(value)
    return None if v is None or not math.isfinite(v) else round(v, digits)


def _usd(value: Any) -> float | None:
    return _r(value, 0)


# --- inputs ------------------------------------------------------------------------------------------------


@dataclass
class Line:
    """One long line to hedge. ``steps`` / ``gaps`` are aligned to the store calendar (NaN = no step that day)."""

    symbol: str
    value_usd: float
    held: bool
    close_usd: float | None = None
    close_quote: float | None = None
    currency: str = "USD"
    beta_tv: float | None = None
    atrp: float | None = None
    dte: float | None = None
    ind: str | None = None
    wt_nav: float | None = None
    steps: np.ndarray | None = None
    gaps: np.ndarray | None = None
    beta_src: str = "store"
    fixed_ratio: dict[str, Any] | None = None    # recipe beta.line_proxy (a tracker moves one for one with its index)
    cost_usd: float | None = None
    shares: float | None = None


@dataclass
class Context:
    """Everything shared by the lines of one run: recipe, terms, instruments, store series, ETF prices, pack reads."""

    recipe: dict[str, Any]
    terms: dict[str, Any]
    instruments: list[Instrument]
    calendar: list[date]
    proxy_steps: dict[str, np.ndarray]
    proxy_gaps: dict[str, np.ndarray]
    proxy_rows: list[dict[str, Any]]
    etf: dict[str, dict[str, Any]]
    capital: dict[str, Any]
    store_day: date
    swing_states: dict[tuple[str, int], dict[str, Any]] = field(default_factory=dict)
    swing_lines: dict[str, dict[str, Any]] = field(default_factory=dict)
    swing_scope: dict[str, str] = field(default_factory=dict)
    swing_days: dict[int, int] = field(default_factory=dict)
    warn: dict[str, str] = field(default_factory=dict)
    exdiv: dict[str, list[tuple[date, float]]] = field(default_factory=dict)
    print_q10: dict[str, float] = field(default_factory=dict)
    series: dict[str, Any] = field(default_factory=dict)       # _store_series output, for lines added later
    scale: dict[str, float] = field(default_factory=dict)      # instrument move per 1% proxy move (tracking), by proxy
    etf_series: dict[str, dict[date, float]] = field(default_factory=dict)   # ETF closes by day (marks of open hedges)
    decisions: dict[str, dict[str, Any]] = field(default_factory=dict)       # hedge_path.line_decision per held line
    notes: list[str] = field(default_factory=list)

    @property
    def defaults(self) -> dict[str, Any]:
        return self.recipe.get("defaults") or {}

    def days_for(self, h: int) -> float:
        return h * float(self.defaults.get("calendar_days_per_session", 1.4))


def _csv(path: Path) -> list[dict[str, Any]]:
    return rows_from_csv(path) if path.exists() else []


def _book_lines(pack: Path) -> list[Line]:
    lines = []
    for b in _csv(pack / "book_risk" / "book_risk.csv"):
        sym, value = str(b.get("symbol") or ""), _f(b.get("value_usd"))
        if not sym or not value:
            continue
        lines.append(Line(symbol=sym, value_usd=value, held=True, close_usd=_f(b.get("close")),
                          close_quote=_f(b.get("close_quote")) or _f(b.get("close")),
                          currency=str(b.get("quote_currency") or "USD") or "USD", beta_tv=_f(b.get("beta")),
                          atrp=_f(b.get("atrp")), dte=_f(b.get("dte")), ind=b.get("ind") or b.get("industry"),
                          wt_nav=_f(b.get("wt_nav")), cost_usd=_f(b.get("cost_usd")), shares=_f(b.get("shares"))))
    return lines


def _pack_reads(ctx: Context, pack: Path) -> None:
    """Swing states and lines, event-risk levels, ex-dividend dates and print tails from the pack (each optional)."""
    swing = json.loads(SWING_RECIPE.read_text(encoding="utf-8")) if SWING_RECIPE.exists() else {}
    ctx.swing_scope = {st["key"]: str(st.get("scope") or "stock") for st in swing.get("states") or []}
    ctx.swing_days = {int(v): int(k) for k, v in (swing.get("sessions") or {}).items()}
    for r in _csv(pack / "swing_hedge" / "states.csv"):
        ctx.swing_states[(str(r["hedge_state"]), int(_f(r["h"]) or 0))] = r
    ctx.swing_lines = {str(r["symbol"]): r for r in _csv(pack / "swing_hedge" / "lines.csv")}
    if not ctx.swing_lines:
        ctx.notes.append("PACK/swing_hedge missing: no state triggers (run tv_scan_cli.py swing-hedge first).")
    ctx.warn = {str(r["symbol"]): str(r.get("warn_level") or "") for r in _csv(pack / "event_risk" / "book.csv")}
    for r in _csv(pack / "outlook" / "events.csv"):
        if r.get("kind") != "ex_dividend" or not r.get("symbol"):
            continue
        m = re.match(r"\s*([0-9.]+)\s*/sh", str(r.get("detail") or ""))
        try:
            d = date.fromisoformat(str(r.get("date"))[:10])
        except ValueError:
            continue
        if m:
            ctx.exdiv.setdefault(str(r["symbol"]), []).append((d, float(m.group(1))))
    for r in _csv(pack / "week_plays" / "book.csv"):
        q = _f(r.get("setup_rx_q10"))
        if q is not None:
            ctx.print_q10[str(r["symbol"])] = q


# --- store series ------------------------------------------------------------------------------------------


def capped_weights(weights: np.ndarray, cap: float | None) -> np.ndarray:
    """Normalised weights with no single weight above ``cap``; the excess goes to the others pro rata (iterated)."""
    w = np.asarray(weights, dtype=float)
    w = w / w.sum()
    if not cap or cap * len(w) < 1.0:
        return w
    for _ in range(100):
        over = w > cap + 1e-12
        if not over.any():
            break
        excess = float((w[over] - cap).sum())
        w[over] = cap
        free = w < cap - 1e-12
        if not free.any():
            break
        w[free] += excess * w[free] / w[free].sum()
    return w


def _floor_sql(store: Mapping[str, Any]) -> str:
    from generic_utils.downside_risk import _lit

    return (f"mcap >= {float(store.get('floor_mcap') or 0)} AND exchange IN ({_lit(store.get('exchanges') or [])})"
            f" AND type IN ({_lit(store.get('types') or [])})")


def _store_series(con: Any, recipe: Mapping[str, Any], symbols: Sequence[str]) -> dict[str, Any]:
    """Calendar of store steps, the proxies' steps and gaps (SPX = the cap floor, the rest replicas), and each symbol's."""
    from generic_utils.downside_risk import _lit, market_steps, symbol_steps

    store = recipe.get("store") or {}
    ms = [r for r in market_steps(con, store, [], []) if r.get("cap") is not None and r.get("nxt") is not None]
    calendar = [r["as_of"] for r in ms]
    nxt = {r["as_of"]: r["nxt"] for r in ms}
    day = con.execute("SELECT max(as_of) FROM panel").fetchone()[0]
    floor = _floor_sql(store)
    proxies = {k: v for k, v in (recipe.get("proxies") or {}).items() if not k.startswith("_")}

    members: dict[str, list[str]] = {}
    for key, spec in proxies.items():
        if spec.get("source") == "replica":
            got = con.execute(f"SELECT symbol FROM panel WHERE as_of = ? AND {floor} AND ({spec['where']}) "
                              f"ORDER BY mcap DESC LIMIT {int(spec.get('top') or 25)}", [day]).fetchall()
            members[key] = [g[0] for g in got]
    wanted = sorted({s for m in members.values() for s in m} | set(symbols))
    steps = symbol_steps(con, store, wanted)
    meta: dict[tuple[str, date], tuple[float | None, float | None]] = {}
    if wanted:
        for sym, as_of, mcap, gap in con.execute(f"SELECT symbol, as_of, mcap, gap FROM panel WHERE symbol IN ({_lit(wanted)})").fetchall():
            meta[(sym, as_of)] = (_f(mcap), _f(gap))
    floor_gap = dict(con.execute(f"SELECT as_of, sum(mcap * gap) / sum(mcap) FROM panel WHERE {floor} AND gap IS NOT NULL "
                                 "GROUP BY as_of").fetchall())

    def gap_after(sym_gap: Any, d: date) -> float:
        g = sym_gap(nxt[d])
        return float(g) if g is not None else np.nan

    proxy_steps = {"SPX": np.array([float(r["cap"]) for r in ms])}
    proxy_gaps = {"SPX": np.array([gap_after(floor_gap.get, d) for d in calendar])}
    for key, mem in members.items():
        cap = (proxies[key] or {}).get("weight_cap")
        st, gp = [], []
        for d in calendar:
            have = [s for s in mem if d in steps.get(s, {}) and (meta.get((s, d)) or (None,))[0]]
            if len(have) < max(3, len(mem) // 2):
                st.append(np.nan)
                gp.append(np.nan)
                continue
            w = capped_weights(np.array([meta[(s, d)][0] for s in have]), cap)
            st.append(float(np.dot(w, [steps[s][d] for s in have])))
            gaps = [(meta.get((s, nxt[d])) or (None, None))[1] for s in have]
            gp.append(float(np.dot(w, [g if g is not None else 0.0 for g in gaps])))
        proxy_steps[key], proxy_gaps[key] = np.array(st), np.array(gp)

    line_steps = {s: np.array([steps.get(s, {}).get(d, np.nan) for d in calendar]) for s in symbols}
    line_gaps = {s: np.array([(meta.get((s, nxt[d])) or (None, None))[1] if (s, nxt[d]) in meta else np.nan for d in calendar],
                             dtype=float) for s in symbols}
    return {"calendar": calendar, "nxt": nxt, "day": day, "proxy_steps": proxy_steps, "proxy_gaps": proxy_gaps,
            "members": members, "line_steps": line_steps, "line_gaps": line_gaps}


def _latest_row(con: Any, symbol: str) -> dict[str, Any] | None:
    """The newest store features row for a named id (bare tickers resolve to the largest listing)."""
    cond = "symbol = ?" if ":" in symbol else "split_part(symbol, ':', 2) = ?"
    cur = con.execute(f"SELECT symbol, close, atrp, beta, ind FROM features WHERE {cond} ORDER BY as_of DESC, mcap DESC LIMIT 1",
                      [symbol if ":" in symbol else symbol.upper()])
    got = cur.fetchone()
    return dict(zip([d[0] for d in cur.description], got)) if got else None


# --- ETF prices and tracking -------------------------------------------------------------------------------


def _etf_reads(symbols: Sequence[str], pattern: str = ETF_GLOB) -> tuple[dict[str, dict[str, Any]], dict[str, dict[date, float]]]:
    """Newest ETF-scan row per symbol (close, ATRP, beta, daily volatility, scan time) and each day's last close."""
    import duckdb

    files = sorted(glob.glob(str(REPO_ROOT / pattern)))
    if not files or not symbols:
        return {}, {}
    con = duckdb.connect()
    parts = []
    for i, f in enumerate(files):
        con.execute(f"ATTACH '{Path(f).as_posix()}' AS e{i} (READ_ONLY)")
        parts.append(f"SELECT m.run_minute_utc AS scan_at, r.symbol, r.close, r.ATRP AS atrp, r.beta_1_year AS beta, "
                     f"r.\"Volatility.D\" AS vol_d FROM e{i}.raw_scan_rows r JOIN e{i}.run_metadata m USING (run_id)")
    lit = ", ".join("'" + s.replace("'", "''") + "'" for s in symbols)
    rows = con.execute(f"SELECT * FROM ({' UNION ALL '.join(parts)}) WHERE symbol IN ({lit}) AND close > 0 ORDER BY scan_at").fetchall()
    snap: dict[str, dict[str, Any]] = {}
    series: dict[str, dict[date, float]] = {}
    for scan_at, sym, close, atrp, beta, vol_d in rows:
        snap[sym] = {"close": float(close), "atrp": _f(atrp), "beta": _f(beta), "vol_d": _f(vol_d), "at": scan_at}
        series.setdefault(sym, {})[scan_at.date()] = float(close)
    return snap, series


def _split_dates(etf: Mapping[date, float], jump: float = 0.35) -> list[date]:
    """Dates where the ETF close moved more than ``jump`` (log) from the previous scan date: a split, not a market move."""
    days = sorted(etf)
    return [b for a, b in zip(days, days[1:]) if abs(math.log(etf[b] / etf[a])) > math.log(1.0 + jump)]


def _tracking(calendar: Sequence[date], nxt: Mapping[date, date], steps: np.ndarray, etf: Mapping[date, float], *,
              h: int = 5, prior_se: float = 0.1) -> dict[str, Any]:
    """The ETF regressed on its proxy over non-overlapping h-file windows where the ETF has a close on both end dates.

    ``track_scale`` = the slope shrunk toward 1 (prior SE ``prior_se``): the traded instrument moves scale x the proxy, so a
    hedge on the proxy's ratio is divided by it. Windows across an ETF split are dropped. Different scan times on the same
    date add noise (it pulls the slope toward 0, hence the shrinkage), so read the correlation as a floor.
    """
    splits = _split_dates(etf)
    files = list(calendar) + [nxt[calendar[-1]]] if calendar else []
    xs, ys = [], []
    for i in range(0, len(calendar) - h + 1, h):
        a, b = files[i], files[i + h]
        seg = steps[i:i + h]
        if a in etf and b in etf and not np.isnan(seg).any() and not any(a < d <= b for d in splits):
            xs.append((np.prod(1 + seg / 100.0) - 1) * 100.0)
            ys.append((etf[b] / etf[a] - 1) * 100.0)
    fit = ols(ys, xs) if len(xs) >= 4 else None
    scale, scale_se, _ = shrink(fit.beta if fit else None, fit.se if fit else None, 1.0, prior_se)
    return {"track_n": len(xs), "track_corr": _r(fit.rho, 3) if fit else None, "track_beta": _r(fit.beta, 3) if fit else None,
            "track_se": _r(fit.se, 3) if fit else None, "track_scale": _r(scale, 3), "track_scale_se": _r(scale_se, 3),
            "etf_splits": ", ".join(d.isoformat() for d in splits) or None}


# --- context -----------------------------------------------------------------------------------------------


def build_context(pack: Path, recipe: Mapping[str, Any], terms: Mapping[str, Any], con: Any,
                  extra_symbols: Sequence[str] = ()) -> tuple[Context, list[Line]]:
    from generic_utils.lane_book import pack_capital

    capital, _, _ = pack_capital(pack)
    lines = _book_lines(pack)
    store_syms = [ln.symbol for ln in lines] + [s for s in extra_symbols if ":" in s]
    ser = _store_series(con, recipe, store_syms)
    proxies = {k: v for k, v in (recipe.get("proxies") or {}).items() if not k.startswith("_")}
    instruments = instruments_from(recipe, terms)
    etfs = sorted({p.get("etf") for p in proxies.values() if p.get("etf")} | {i.price_etf for i in instruments if i.price_etf})
    snap, etf_series = _etf_reads(etfs)
    proxy_rows = []
    for key, spec in proxies.items():
        row = {"proxy": key, "proxy_label": spec.get("label"), "etf": spec.get("etf"), "proxy_source": spec.get("source"),
               "members": ", ".join(ser["members"].get(key) or []) or None, "n_members": len(ser["members"].get(key) or []) or None,
               "n_steps": int(np.isfinite(ser["proxy_steps"][key]).sum()),
               "daily_sd_pct": _r(np.nanstd(ser["proxy_steps"][key]), 3),
               "gap_q99_pct": _r(np.nanquantile(ser["proxy_gaps"][key], 0.99), 3)}
        e = snap.get(spec.get("etf") or "") or {}
        row.update({"etf_close": e.get("close"), "etf_atrp": _r(e.get("atrp"), 3), "etf_beta": _r(e.get("beta"), 3),
                    "etf_at": e.get("at").isoformat(timespec="minutes") if e.get("at") else None})
        row.update(_tracking(ser["calendar"], ser["nxt"], ser["proxy_steps"][key], etf_series.get(spec.get("etf") or "", {}),
                             prior_se=float((recipe.get("beta") or {}).get("tracking_prior_se", 0.1))))
        proxy_rows.append(row)
    ctx = Context(recipe=dict(recipe), terms=dict(terms), instruments=instruments, calendar=ser["calendar"],
                  proxy_steps=ser["proxy_steps"], proxy_gaps=ser["proxy_gaps"], proxy_rows=proxy_rows, etf=snap,
                  capital=capital, store_day=ser["day"],
                  scale={r["proxy"]: float(r.get("track_scale") or 1.0) for r in proxy_rows})
    ctx.etf_series = etf_series
    _pack_reads(ctx, pack)
    fixed = (recipe.get("beta") or {}).get("line_proxy") or {}
    ctx.series = ser
    for ln in lines:
        _attach_series(ctx, ln, ser, fixed)
    return ctx, lines


def _attach_series(ctx: Context, ln: Line, ser: Mapping[str, Any], fixed: Mapping[str, Any]) -> None:
    """Give a line its store steps, or its tracker's proxy (recipe line_proxy), or nothing (the prior only)."""
    if ln.symbol in fixed:  # a tracker of the proxy's ETF: it moves beta x the ETF = beta x scale x the proxy
        spec = dict(fixed[ln.symbol])
        mult = float(spec.get("beta", 1.0)) * ctx.scale.get(spec["proxy"], 1.0)
        ln.steps = ctx.proxy_steps[spec["proxy"]] * mult
        ln.gaps = ctx.proxy_gaps[spec["proxy"]]
        spec["beta_proxy"] = mult
        ln.beta_src, ln.fixed_ratio = "line_proxy", spec
        return
    steps = (ser.get("line_steps") or {}).get(ln.symbol)
    if steps is not None and np.isfinite(steps).sum() >= 20:
        ln.steps, ln.gaps = steps, ser["line_gaps"][ln.symbol]
    else:
        ln.beta_src = "prior"


# --- ratios ------------------------------------------------------------------------------------------------


def _prior(ctx: Context, ln: Line, proxy: str) -> float:
    """TradingView's 1-year beta (to the S&P) divided by the proxy ETF's own beta: the line's beta to that proxy."""
    beta = ln.beta_tv if ln.beta_tv is not None else 1.0
    if proxy == "SPX":
        return beta
    etf = next((r for r in ctx.proxy_rows if r["proxy"] == proxy), {})
    eb = _f(etf.get("etf_beta"))
    return beta / eb if eb else beta


def ratio_row(ctx: Context, ln: Line, proxy: str, h: int) -> dict[str, Any]:
    """The hedge ratio of a line to a proxy over h sessions: store OLS, prior, shrunk value and its SE, HE in / out of sample."""
    cfg = ctx.recipe.get("beta") or {}
    row: dict[str, Any] = {"symbol": ln.symbol, "proxy": proxy, "h_sessions": h, "ratio_src": ln.beta_src}
    if proxy == "SAME":
        row.update({"beta_s": 1.0, "se_s": 0.0, "w_data": 1.0, "he": 1.0, "he_oos": 1.0, "ratio_src": "same_name"})
        return row
    if ln.fixed_ratio and ln.fixed_ratio.get("proxy") == proxy:
        b = float(ln.fixed_ratio.get("beta_proxy", ln.fixed_ratio.get("beta", 1.0)))
        row.update({"beta_s": b, "se_s": float(ln.fixed_ratio.get("se", 0.05)), "w_data": 0.0, "prior": b,
                    "why": ln.fixed_ratio.get("why")})
    prior = row.get("prior", _prior(ctx, ln, proxy))
    prior_se = float(cfg.get("prior_se", 0.35) if ln.beta_src != "prior" else cfg.get("off_store_prior_se", 0.6))
    row.update({"prior": _r(prior, 3), "prior_se": prior_se})
    fit, oos = None, None
    if ln.steps is not None:
        y, x = paired_windows(ln.steps, ctx.proxy_steps[proxy], h, overlap=False)
        if len(x) >= int(cfg.get("min_windows", 8)):
            fit, oos = ols(y, x), out_of_sample_he(y, x)
    if "beta_s" not in row:
        beta_s, se_s, w = shrink(fit.beta if fit else None, fit.se if fit else None, prior, prior_se)
        row.update({"beta_s": beta_s, "se_s": se_s, "w_data": w})
    row.update({"n_indep": fit.n if fit else 0, "beta_ols": _r(fit.beta, 3) if fit else None, "se_ols": _r(fit.se, 3) if fit else None,
                "rho": _r(fit.rho, 3) if fit else None,
                "he": _r(fit.r2, 3) if fit else None, "he_oos": _r(oos["he_oos"], 3) if oos else None,
                "beta_first": _r(oos["beta_first"], 3) if oos else None, "n_oos": oos["n_oos"] if oos else None})
    row["beta_s"], row["se_s"], row["w_data"] = _r(row["beta_s"], 3), _r(row["se_s"], 3), _r(row["w_data"], 3)
    return row


# --- one instrument row ------------------------------------------------------------------------------------


def instrument_price(ctx: Context, inst: Instrument, ln: Line) -> tuple[float | None, float | None]:
    """(price in the instrument's own quote, price in USD). Same-name: the line's close; else the ETF scan x price_mult."""
    if inst.same_name:
        return ln.close_quote, ln.close_usd
    if inst.price_override is not None:
        return inst.price_override, inst.price_override
    e = ctx.etf.get(inst.price_etf or "")
    if not e:
        return None, None
    px = e["close"] * inst.price_mult
    return px, px


def instrument_scale(ctx: Context, inst: Instrument) -> tuple[float, float]:
    """(scale, its SE): how far the traded instrument moves per 1% of its proxy (1 for a same-name hedge)."""
    if inst.same_name:
        return 1.0, 0.0
    row = next((r for r in ctx.proxy_rows if r["proxy"] == inst.proxy), {})
    return float(row.get("track_scale") or 1.0), float(row.get("track_scale_se") or 0.0)


def _instrument_atrp(ctx: Context, inst: Instrument, ln: Line) -> float | None:
    return ln.atrp if inst.same_name else _f((ctx.etf.get(inst.price_etf or "") or {}).get("atrp"))


def _daily_sd(steps: np.ndarray | None, recent: int = 20) -> float | None:
    if steps is None:
        return None
    s = steps[np.isfinite(steps)]
    if len(s) < 5:
        return None
    return float(max(np.std(s), np.std(s[-recent:])))


def _dividend_usd(ctx: Context, inst: Instrument, ln: Line, units: float, days: float) -> float | None:
    """A known ex-date payment inside the window on a same-name short (amount per share x units, in USD); None = no date."""
    if not inst.same_name:
        return None
    mine = _f(symbol_terms(ctx.terms, ln.symbol).get("dividend_per_share"))
    end = ctx.store_day + timedelta(days=math.ceil(days))
    hits = [amt for d, amt in ctx.exdiv.get(ln.symbol, []) if ctx.store_day < d <= end]
    if mine is None and not hits:
        return 0.0
    fx = (ln.close_usd / ln.close_quote) if ln.close_usd and ln.close_quote else 1.0
    return units * (mine if mine is not None else sum(hits)) * fx


def _window_set(ctx: Context, ln: Line, proxy: str, h: int, cache: dict[tuple[str, int], WindowSet]) -> WindowSet | None:
    if ln.steps is None:
        return None
    key = (proxy, h)
    if key not in cache:
        b = ctx.recipe.get("bootstrap") or {}
        other = ln.steps if proxy == "SAME" else ctx.proxy_steps[proxy]
        cache[key] = WindowSet(ln.steps, other, h, reps=int(b.get("reps", 400)), seed=int(b.get("seed", 7)),
                               ci=float(b.get("ci", 0.9)))
    return cache[key]


def instrument_row(ctx: Context, ln: Line, inst: Instrument, h: int, c: float, ratio: Mapping[str, Any],
                   ws: WindowSet | None, *, print_inside: bool) -> dict[str, Any]:
    """Size, cost, cash, levels and record of one hedge: line x instrument x horizon x coverage."""
    inst = for_symbol(inst, ctx.terms, ln.symbol)
    buf = ctx.recipe.get("buffer") or {}
    ev = ctx.recipe.get("evidence") or {}
    beta_p, se_p = float(ratio.get("beta_s") or 0.0), float(ratio.get("se_s") or 0.0)
    scale, scale_se = instrument_scale(ctx, inst)
    beta_s = beta_p / scale  # the ratio in instrument terms: the instrument moves scale x the proxy
    se_s = abs(beta_s) * math.hypot(se_p / beta_p, scale_se / scale) if beta_p else se_p / scale
    value = ln.value_usd
    target = c * beta_s * value
    px_quote, px_usd = instrument_price(ctx, inst, ln)
    unit_value = px_usd * inst.multiplier if px_usd else None
    size = units_for(target, unit_value, inst.lot_step, inst.min_lot)
    hedged = size["hedged_notional_usd"] or 0.0
    units = size["units"] or 0.0
    days = ctx.days_for(h)
    bench = benchmark_pct(ctx.terms, ln.currency if inst.same_name else "USD")
    proxy_steps = ln.steps if inst.same_name else ctx.proxy_steps.get(inst.proxy)
    row: dict[str, Any] = {
        "symbol": ln.symbol, "instrument": inst.key, "broker": inst.broker, "inst_kind": inst.kind, "proxy": inst.proxy,
        "h_sessions": h, "coverage": c, "hedge_ratio": _r(beta_s, 3), "hedge_ratio_se": _r(se_s, 3), "proxy_ratio": _r(beta_p, 3),
        "track_scale": _r(scale, 3), "value_usd": _usd(value),
        "target_usd": _usd(target), "notional_lo_usd": _usd(max(c * (beta_s - se_s) * value, 0.0)),
        "notional_hi_usd": _usd(c * (beta_s + se_s) * value), "inst_px": _r(px_quote, 2), "units": size["units"],
        "unit_label": inst.unit_label, "hedged_notional_usd": _usd(size["hedged_notional_usd"]),
        "rounding_usd": _usd(size["rounding_usd"]), "min_notional_usd": _usd(size["min_notional_usd"]), "lot_flag": size["lot_flag"],
        "covered_pct": _r(hedged / (beta_s * value) * 100.0, 1) if beta_s and value else None,
    }
    if inst.is_put:
        sd = _daily_sd(proxy_steps)
        quote = put_quote(inst, px_quote, h, sd * scale if sd else None, print_inside=print_inside, benchmark=bench) if px_quote else None
        cost = put_cost(inst, hedged, units, quote["premium_pct"]) if quote else None
        otm = inst.otm_pct
        row.update({"strike_px": _r(quote["strike"]) if quote else None, "iv_pct": _r(quote["iv_pct"], 1) if quote else None,
                    "iv_src": quote["iv_src"] if quote else None, "premium_pct": _r(quote["premium_pct"], 3) if quote else None,
                    "hedge_per_1pct_usd": None})
    else:
        cost = hold_cost(inst, hedged, units, days=days, benchmark=bench, dividend_usd=_dividend_usd(ctx, inst, ln, units, days))
        otm = None
        row["hedge_per_1pct_usd"] = _usd(hedged / 100.0)
    row["line_per_1pct_usd"] = _usd(beta_s * value / 100.0)
    cost = cost or {}
    row.update({"hedge_cost_usd": _usd(cost.get("cost_usd")), "cost_pct": _r(cost.get("cost_pct"), 3),
                "carry_usd": _usd(cost.get("carry_usd")), "spread_usd": _usd(cost.get("spread_usd")),
                "commission_usd": _usd(cost.get("commission_usd")), "dividend_usd": _usd(cost.get("dividend_usd"))})

    # Levels and cash.
    atrp = _instrument_atrp(ctx, inst, ln)
    stop_pct = float(buf.get("stop_atr", 1.5)) * atrp if atrp else None
    sw = ctx.swing_lines.get(ln.symbol) or {}
    if inst.same_name and _f(sw.get("stop_px")) is not None and ln.currency == "USD":
        row["stop_px"], row["cover_px"] = _r(sw.get("stop_px")), _r(sw.get("cover_px"))
    elif px_quote and atrp and not inst.is_put:
        row["stop_px"] = _r(px_quote * (1 + stop_pct / 100.0))
        row["cover_px"] = _r(px_quote * (1 - float(buf.get("cover_atr", 2.0)) * atrp / 100.0))
    row["time_stop_sessions"] = h
    gaps = ln.gaps if inst.same_name else ctx.proxy_gaps.get(inst.proxy)
    gap_q99 = float(np.nanquantile(gaps, float(buf.get("gap_quantile", 0.99)))) if gaps is not None and np.isfinite(gaps).any() else None
    q99_up = ws.unhedged()["q99_up_proxy"] * scale if ws is not None and ws.ok else None
    gap_q99 = gap_q99 * scale if gap_q99 is not None else None
    if inst.is_put:
        row.update({"adverse_pct": None, "margin_usd": 0, "cash_min_usd": row["hedge_cost_usd"], "cash_comfort_usd": row["hedge_cost_usd"]})
    else:
        sd = _daily_sd(proxy_steps)
        sd = sd * scale if sd is not None else None
        if sd is None and atrp:
            sd = atrp / float(buf.get("atr_to_daily_sd", 1.4))
        adverse = adverse_move_pct(q99_up, sd, h, z=float(buf.get("z_tail", 2.326)), tail_mult=float(buf.get("tail_mult", 1.25)),
                                   stop_pct=stop_pct, gap_q99_pct=max(gap_q99 or 0.0, 0.0))
        row.update({"adverse_pct": _r(adverse), "margin_usd": _usd(hedged * inst.margin_pct / 100.0),
                    "cash_min_usd": _usd(cash_needed(hedged, inst.margin_pct, adverse, inst.closeout_level_pct)),
                    "cash_comfort_usd": _usd(cash_needed(hedged, inst.margin_pct, adverse, 100.0))})
    row.update(_fit(ctx, inst.broker, row.get("cash_min_usd"), row.get("cash_comfort_usd")))

    # The record at the size actually placed.
    k = hedged / value if value else 0.0
    tail = ws.hedged(k, cost_pct=cost.get("cost_pct") or 0.0, put_otm_pct=otm, scale=scale) if ws is not None and ws.ok else None
    base = ws.unhedged() if ws is not None and ws.ok else None
    if tail is None and inst.same_name and ln.atrp:
        tail, base = _normal_same_tail(ln, h, k, cost.get("cost_pct") or 0.0, otm, buf)
    to_usd = value / 100.0
    if tail and base:
        row.update({"q05_line_usd": _usd(base["q05"] * to_usd), "q05_hedged_usd": _usd(tail["q05_hedged"] * to_usd),
                    "q05_hedged_lo_usd": _usd(_mul(tail.get("q05_hedged_lo"), to_usd)),
                    "q05_hedged_hi_usd": _usd(_mul(tail.get("q05_hedged_hi"), to_usd)),
                    "protect_usd": _usd(tail["protect"] * to_usd), "protect_lo_usd": _usd(_mul(tail.get("protect_lo"), to_usd)),
                    "protect_hi_usd": _usd(_mul(tail.get("protect_hi"), to_usd)),
                    "worst_line_usd": _usd(_mul(base.get("worst"), to_usd)), "worst_hedged_usd": _usd(_mul(tail.get("worst_hedged"), to_usd)),
                    "giveup_usd": _usd(_mul(-tail["drag"], to_usd) if tail.get("drag") is not None else None)})
        denom = max(_f(row.get("giveup_usd")) or 0.0, _f(row.get("hedge_cost_usd")) or 0.0, 1.0)
        row["protect_per_cost"] = _r((_f(row.get("protect_usd")) or 0.0) / denom, 2)
    row["n_indep"] = ws.n_indep if ws is not None else 0
    row["he"], row["he_oos"] = ratio.get("he"), ratio.get("he_oos")
    row["hedge_evidence"] = _evidence(row, ws, ln, inst, ev)
    row.update({"premarket": inst.premarket, "terms_from": inst.terms_from, "spec_check": inst.spec_check()})
    return row


def _mul(v: Any, k: float) -> float | None:
    return None if v is None else float(v) * k


def _normal_same_tail(ln: Line, h: int, k: float, cost_pct: float, otm: float | None,
                      buf: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Off-store line, same-name hedge: q05 from the ATR (daily sd = ATR% / atr_to_daily_sd, normal), mapped through the
    hedge's payoff (monotone for a short or a put on the same name, so the quantile maps exactly)."""
    sd = (ln.atrp or 0.0) / float(buf.get("atr_to_daily_sd", 1.4))
    q = -1.645 * sd * math.sqrt(h)
    pay = -q if otm is None else max(-otm - q, 0.0)
    hedged = q + k * (pay - cost_pct)
    return {"q05_hedged": hedged, "protect": hedged - q}, {"q05": q}


def _fit(ctx: Context, broker: str, cash_min: float | None, cash_comfort: float | None) -> dict[str, Any]:
    """FITS / TIGHT / NO_FIT against the cash at the broker (terms) or the pack's cash above the floor."""
    mine = broker_cash(ctx.terms, broker)
    if mine is not None:
        avail, basis = mine, f"{broker} cash (yours)"
    else:
        nav, cash = _f(ctx.capital.get("nav_usd")) or 0.0, _f(ctx.capital.get("cash_usd")) or 0.0
        floor = float((ctx.recipe.get("cash") or {}).get("floor_pct", 20)) / 100.0 * nav
        avail, basis = cash - floor, "pack cash above the floor"
    if cash_min is None or cash_comfort is None:
        return {"cash_avail_usd": _usd(avail), "cash_basis": basis, "fit": None, "fit_all_cash": None}

    def label(cash: float) -> str:
        return "FITS" if cash >= cash_comfort else ("TIGHT" if cash >= cash_min else "NO_FIT")

    all_cash = mine if mine is not None else (_f(ctx.capital.get("cash_usd")) or 0.0)
    return {"cash_avail_usd": _usd(avail), "cash_basis": basis, "fit": label(avail), "fit_all_cash": label(all_cash)}


def _evidence(row: Mapping[str, Any], ws: WindowSet | None, ln: Line, inst: Instrument, ev: Mapping[str, Any]) -> str:
    if ws is None or not ws.ok or ln.beta_src == "prior":
        return "UNMEASURED"
    lo = _f(row.get("protect_lo_usd"))
    he_oos = _f(row.get("he_oos"))
    cross_ok = inst.same_name or (he_oos is not None and he_oos >= float(ev.get("he_oos_min", 0.2)))
    if ws.n_indep >= int(ev.get("min_windows", 12)) and lo is not None and lo > 0 and cross_ok:
        return "MEASURED"
    return "DIRECTION"


# --- status and the default row ----------------------------------------------------------------------------


def _split(v: Any) -> list[str]:
    return [s.strip() for s in str(v or "").split(",") if s.strip()]


def line_status(ctx: Context, ln: Line) -> dict[str, Any]:
    """LIVE / ARMED / NONE for a held line (CALC for a named id), the trigger, its scope and the state's record."""
    if not ln.held:
        return {"hedge_status": "CALC", "call": "CALC", "trigger": None, "scope": None, "print_inside": False}
    trig_cfg = ctx.recipe.get("triggers") or {}
    h = int(ctx.defaults.get("horizon_sessions", 5))
    h_days = ctx.swing_days.get(h, round(ctx.days_for(h)))

    block = str(trig_cfg.get("state_stat", "block")) == "block"
    keys = ("hedge_ev_blk_pct", "move_blk_h1", "move_blk_h2") if block else ("hedge_ev_pct", "move_h1", "move_h2")

    def passes(state: str) -> bool:
        rec = ctx.swing_states.get((state, h_days)) or {}
        ev, h1, h2 = (_f(rec.get(k)) for k in keys)
        ev_ok = ev is not None and ev > float(trig_cfg.get("state_hedge_ev_gt", 0.0))
        halves_ok = not trig_cfg.get("state_halves_down", True) or (h1 is not None and h2 is not None and h1 < 0 and h2 < 0)
        return ev_ok and halves_ok

    sw = ctx.swing_lines.get(ln.symbol) or {}
    close_states = [s for s in _split(sw.get("states_close")) if passes(s) and s != "print_window"]
    pre_states = [s for s in _split(sw.get("states_pre")) if passes(s) and s not in close_states and s != "print_window"]
    print_inside = bool(trig_cfg.get("print_inside_window", True)) and ln.dte is not None and 0 <= ln.dte <= ctx.days_for(h)
    warn = ctx.warn.get(ln.symbol) in set(trig_cfg.get("event_warn_levels") or [])
    path_rule = (ctx.decisions.get(ln.symbol) or {}).get("trade_rule") if trig_cfg.get("path_rules", True) else None
    reasons = [f"state {s}" for s in close_states]
    if path_rule:
        reasons.append(f"rule {path_rule}")
    if print_inside:
        reasons.append(f"print in {int(ln.dte)}d")
    if warn:
        reasons.append(f"event {ctx.warn.get(ln.symbol)}")
    scopes = {ctx.swing_scope.get(s, "stock") for s in close_states + pre_states}
    scope = "stock" if ("stock" in scopes or print_inside or path_rule) else ("cluster" if "cluster" in scopes else ("market" if scopes or warn else None))
    status = "LIVE" if reasons else ("ARMED" if pre_states else "NONE")
    lead = (close_states or pre_states or [None])[0]
    rec = (ctx.swing_states.get((lead, h_days)) or {}) if lead else {}
    base = ctx.swing_states.get(("base", h_days)) or {}
    state_move, base_move = _f(rec.get("move_mean")), _f(base.get("move_mean"))
    out = {"hedge_status": status, "call": "RECOMMENDED" if status == "LIVE" else "COULD",
           "trigger": "; ".join(reasons) or (("armed: " + ", ".join(pre_states)) if pre_states else None),
           "scope": scope, "print_inside": print_inside, "warn_level": ctx.warn.get(ln.symbol) or None,
           "trigger_state": lead, "state_move": _r(rec.get("move_mean")), "state_blk_move": _r(rec.get("move_blk_mean")),
           "base_move": _r(base.get("move_mean")),
           "state_edge_pct": _r(base_move - state_move) if state_move is not None and base_move is not None else None,
           "state_hedge_ev_pct": _r(rec.get(keys[0])), "state_t": _r(rec.get("move_t")), "state_n_days": _f(rec.get("n_lab_days")),
           "state_halves": f"{rec.get(keys[1])} / {rec.get(keys[2])}" if rec else None}
    q10 = ctx.print_q10.get(ln.symbol)
    target = float(ctx.defaults.get("line_tail_target_pct", -5.0))
    if print_inside and q10 is not None and q10 < target:
        out["c_event"] = _r(1.0 - target / q10, 2)
        out["print_q10_pct"] = _r(q10)
    return out


def _default_instrument(ctx: Context, ln: Line, status: Mapping[str, Any],
                        ratios: Mapping[tuple[str, int], Mapping[str, Any]]) -> tuple[Instrument, str]:
    """(instrument, why) for the sheet row, at the line's broker (terms ``symbols.<id>.broker``, else ``default_broker``).

    A stock-scope trigger (a stock state or a print) or a line off the store -> the share CFD on the line. Otherwise the
    cross-hedge whose proxy explains most of the line's daily moves (in-sample R^2 on about 165 daily steps: the stable
    estimate; the out-of-sample HE is shown beside it), with a positive ratio. When no proxy reaches ``min_cross_he`` the
    line's moves are its own: the share CFD again.
    """
    broker = symbol_terms(ctx.terms, ln.symbol).get("broker") or ctx.terms.get("default_broker") or "XTB"
    mine = [i for i in ctx.instruments if i.broker == broker and not i.is_put] or [i for i in ctx.instruments if not i.is_put]
    same = next((i for i in mine if i.same_name), None)
    if same is not None and status.get("scope") == "stock":
        return same, "stock trigger: the line itself"
    if same is not None and ln.beta_src == "prior":
        return same, "off the store: no measured cross-hedge"
    best: dict[str, Instrument] = {}
    for i in mine:  # recipe order: the first instrument per proxy at this broker
        if not i.same_name:
            best.setdefault(i.proxy, i)

    def daily(i: Instrument) -> tuple[float, float]:
        r = ratios.get((i.proxy, 1)) or {}
        return _f(r.get("he")) or -1.0, _f(r.get("beta_s")) or 0.0

    usable = [i for i in best.values() if daily(i)[1] > 0]
    if not usable:
        return (same or mine[0]), "no proxy with a positive ratio"
    top = max(usable, key=lambda i: daily(i)[0])
    floor = float(ctx.defaults.get("min_cross_he", 0.15))
    if daily(top)[0] < floor and same is not None:
        return same, f"best proxy {top.proxy} explains {daily(top)[0]:.0%} of daily moves (< {floor:.0%}): the line itself"
    return top, f"{top.proxy} explains {daily(top)[0]:.0%} of daily moves"


def line_tables(ctx: Context, ln: Line, *, instruments: Sequence[Instrument] | None = None) -> dict[str, list[dict[str, Any]]]:
    """Ratios, ladder and the sheet row for one line."""
    d = ctx.defaults
    hs = [int(h) for h in d.get("horizons_sessions") or [1, 5, 10]]
    cs = [float(c) for c in d.get("ladder_coverage") or [0.25, 0.5, 0.75, 1.0]]
    h0, c0 = int(d.get("horizon_sessions", 5)), float(d.get("coverage", 0.5))
    if h0 not in hs:
        hs.append(h0)
    if c0 not in cs:
        cs.append(c0)
    insts = list(instruments if instruments is not None else ctx.instruments)
    status = line_status(ctx, ln)
    proxies = sorted({i.proxy for i in insts})
    ratios = {(p, h): ratio_row(ctx, ln, p, h) for p in proxies for h in hs}
    cache: dict[tuple[str, int], WindowSet] = {}
    target = float(d.get("line_tail_target_pct", -5.0))
    if ln.symbol == BOOK_ID:  # the Book's target is a share of NAV, read in percent of the modelled lines
        nav = _f(ctx.capital.get("nav_usd")) or ln.value_usd
        target = float(d.get("book_tail_target_nav_pct", -4.0)) * nav / ln.value_usd
    ladder: list[dict[str, Any]] = []
    for inst in insts:
        for h in hs:
            ws = _window_set(ctx, ln, inst.proxy, h, cache)
            ratio = ratios[(inst.proxy, h)]
            c_tail = None
            for c in cs:
                row = instrument_row(ctx, ln, inst, h, c, ratio, ws, print_inside=bool(status.get("print_inside")))
                if c_tail is None and ws is not None and ws.ok and c == c0:
                    c_tail = ws.solve_coverage(_f(row.get("hedge_ratio")) or 0.0, target, cost_pct=_f(row.get("cost_pct")) or 0.0,
                                               scale=_f(row.get("track_scale")) or 1.0,
                                               put_otm_pct=inst.otm_pct if inst.is_put else None,
                                               step=float(d.get("solve_grid_step", 0.05)))
                ladder.append(row)
            for row in ladder[-len(cs):]:
                row["c_tail"] = c_tail
    default, why = _default_instrument(ctx, ln, status, ratios)
    pick = next((r for r in ladder if r["instrument"] == default.key and r["h_sessions"] == h0 and r["coverage"] == c0), None)
    same = next((r for r in ladder if r["broker"] == default.broker and r["inst_kind"] == "cfd_share" and r["h_sessions"] == h0
                 and r["coverage"] == c0), None)
    if pick and same and not default.same_name:  # a cross-hedge that cannot be placed or did not cut the tail: the line itself
        if pick.get("lot_flag") == "BELOW_MIN_LOT":
            why = f"{default.key} minimum lot {_money(pick.get('min_notional_usd'))} is above this hedge: the line itself"
            pick = same
        elif (_f(pick.get("protect_usd")) or 0.0) <= 0 and pick.get("hedge_evidence") != "UNMEASURED":
            why = f"{default.key} did not cut the line's q05 on the store ({_money(pick.get('protect_usd'))}): the line itself"
            pick = same
    sheet = {"symbol": ln.symbol, "held": ln.held, "wt_nav": _r(ln.wt_nav), "beta_src": ln.beta_src, "dte": ln.dte, **status,
             "pick_why": why}
    if pick:
        sheet.update({k: v for k, v in pick.items() if k not in sheet})
    ratio_rows = [r for r in ratios.values() if r["proxy"] != "SAME"]
    return {"sheet": [sheet], "ladder": ladder, "ratios": ratio_rows}


# --- the Book as one line ----------------------------------------------------------------------------------


def group_line(ctx: Context, lines: Sequence[Line], group_id: str = BOOK_ID) -> tuple[Line | None, dict[str, Any]]:
    """Lines as one value-weighted step series (a missing step filled with its daily SPX ratio x the SPX step).

    Used for the whole Book and for the set of LIVE lines (one cross-hedge for their common part instead of one share CFD
    each). Lines without a series (off the store, no tracker) are left out and reported.
    """
    held = [ln for ln in lines if ln.held]
    modelled = [ln for ln in held if ln.steps is not None]
    out_usd = sum(ln.value_usd for ln in held if ln.steps is None)
    if not modelled:
        return None, {"modelled_usd": 0, "unmodelled_usd": _usd(out_usd), "members": None, "unmodelled": None}
    total = sum(ln.value_usd for ln in modelled)
    spx = ctx.proxy_steps["SPX"]
    acc = np.zeros(len(spx))
    for ln in modelled:
        beta1 = float(ratio_row(ctx, ln, "SPX", 1).get("beta_s") or 1.0)
        filled = np.where(np.isnan(ln.steps), beta1 * spx, ln.steps)
        acc += ln.value_usd / total * filled
    prior = sum(ln.value_usd / total * (ln.beta_tv if ln.beta_tv is not None else 1.0) for ln in modelled)
    bl = Line(symbol=group_id, value_usd=total, held=False, close_usd=None, beta_tv=prior,
              steps=acc, gaps=ctx.proxy_gaps["SPX"], wt_nav=_r(total / (_f(ctx.capital.get("nav_usd")) or total) * 100.0))
    return bl, {"modelled_usd": _usd(total), "unmodelled_usd": _usd(out_usd), "members": ", ".join(ln.symbol for ln in modelled),
                "unmodelled": ", ".join(ln.symbol for ln in held if ln.steps is None) or None}


# --- build -------------------------------------------------------------------------------------------------


def _named_lines(ctx: Context, con: Any, ids: Sequence[str], usd: float, have: set[str]) -> list[Line]:
    out = []
    for i in ids:
        row = _latest_row(con, i)
        if row is None:
            ctx.notes.append(f"{i}: not in the store (no price, no record).")
            continue
        sym = str(row["symbol"])
        if sym in have:
            continue
        out.append(Line(symbol=sym, value_usd=usd, held=False, close_usd=_f(row.get("close")), close_quote=_f(row.get("close")),
                        beta_tv=_f(row.get("beta")), atrp=_f(row.get("atrp")), ind=row.get("ind")))
    return out


# --- path rules, open hedges and the plan ----------------------------------------------------------------


PLAN_ACTIONS = ("HEDGE", "INSURE", "ARM", "HOLD_HEDGE", "TAKE", "LIFT", "ROLL", "NONE")
# Columns every held sheet row carries (empty when they do not apply), so the page and update.md read one shape.
PLAN_COLUMNS = ("plan_action", "plan_text", "plan_instrument", "plan_units", "plan_unit_label", "plan_inst_px", "plan_notional_usd",
                "plan_stop_px", "plan_cover_px", "plan_sessions", "plan_cost_usd", "plan_alt_instrument", "plan_alt_cost_usd",
                "arm_px", "arm_rule", "trade_rule", "insure_rule", "insure_read", "path_scope", "open_units", "open_pnl_usd",
                "open_status", "be_px", "hedge_realized_usd", "be_net_px", "he_wf", "breach_pct", "n_wf")


def _path_reads(ctx: Context, con: Any, lines: Sequence[Line]) -> dict[str, Any]:
    """Run the path record on the store for the held lines; keep each line's decision on the context (the trade read
    feeds ``line_status``)."""
    from generic_utils.swing_hedge import load_recipe as load_swing_recipe

    held = {ln.symbol: ln.value_usd for ln in lines if ln.held}
    out = build_path_record(con, engine=ctx.recipe, swing_recipe=load_swing_recipe(), instruments=ctx.instruments,
                            terms=ctx.terms, lines=held, coverage=float(ctx.defaults.get("coverage", 0.5)))
    insure = (ctx.recipe.get("path") or {}).get("insure") or {}
    for ln in lines:
        live = out["live"].get(ln.symbol) or {}
        ctx.decisions[ln.symbol] = line_decision(out["path_line"], ln.symbol, _f(live.get("close")), insure)
    return out


def _mark_open(ctx: Context, con: Any, positions: Mapping[str, Any], lines: Sequence[Line]) -> list[dict[str, Any]]:
    """Mark every open hedge on its closes since the entry: a same-name hedge on the line's store closes (in USD through
    the line's FX), an index / ETF hedge on its entry price moved by its ETF since the entry day."""
    by_key = {i.key: i for i in ctx.instruments}
    by_sym = {ln.symbol: ln for ln in lines}
    proxies = ctx.recipe.get("proxies") or {}
    rows = []
    for pos in positions.get("open") or []:
        entry = date.fromisoformat(str(pos["entry_date"]))
        inst = by_key.get(str(pos.get("instrument")))
        ln = by_sym.get(str(pos["symbol"]))
        path: list[tuple[date, float]] = []
        mark_px = mark_day = None
        source, fx = "none", 1.0
        if pos.get("kind") == "put":
            source = "manual (put)"
        elif inst is None or inst.same_name:
            got = con.execute("SELECT as_of, close FROM features WHERE symbol = ? AND as_of >= ? AND close > 0 ORDER BY as_of",
                              [pos["symbol"], entry]).fetchall()
            path = [(d, float(c)) for d, c in got if d > entry]
            if got:
                mark_day, mark_px, source = got[-1][0], float(got[-1][1]), "store close"
            elif entry > ctx.store_day:
                mark_day, mark_px, source = entry, float(pos["entry_px"]), "entry (after the last store day)"
            if ln is not None and ln.close_usd and ln.close_quote:
                fx = ln.close_usd / ln.close_quote
        else:
            etf = inst.price_etf or (proxies.get(inst.proxy) or {}).get("etf")
            ser = ctx.etf_series.get(etf or "") or {}
            before = [d for d in ser if d <= entry]
            if before:
                d0 = max(before)
                path = [(d, float(pos["entry_px"]) * ser[d] / ser[d0]) for d in sorted(ser) if d > entry]
                mark_day, mark_px = (path[-1] if path else (d0, float(pos["entry_px"])))
                source = f"{etf} from {d0.isoformat()}"
        rows.append(mark_row(pos, path=path, line_held=ln is not None, mark_source=source, mark_px=mark_px,
                             mark_date=mark_day, fx=fx))
    return rows


def _walk_forward(ctx: Context, ln: Line, sheet: Mapping[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """The monthly walk-forward of the sheet's cross-hedge (nothing for a same-name hedge: its ratio is 1 by construction)."""
    proxy = sheet.get("proxy")
    if not proxy or proxy == "SAME" or ln.steps is None or ln.fixed_ratio or proxy not in ctx.proxy_steps:
        return {}, []
    months = [d.strftime("%Y-%m") for d in ctx.calendar]
    got = walk_forward(ln.steps, ctx.proxy_steps[proxy], months, int(ctx.defaults.get("horizon_sessions", 5)),
                       min_windows=int((ctx.recipe.get("beta") or {}).get("min_windows", 8)))
    if not got:
        return {}, []
    return ({"he_wf": got["he_wf"], "breach_pct": got["breach_pct"], "n_wf": got["n_wf"]},
            [{"symbol": ln.symbol, "proxy": proxy, **r} for r in got["rows"]])


def _num(v: Any) -> str:
    x = _f(v)
    return "-" if x is None else (f"{x:,.0f}" if float(x).is_integer() else f"{x:,.2f}")


def _px(v: Any) -> str:
    x = _f(v)
    return "-" if x is None else f"{x:,.2f}"


def _size_text(r: Mapping[str, Any]) -> str:
    return (f"short {_num(r.get('units'))} {r.get('unit_label')} {r.get('instrument')} ({_money(r.get('hedged_notional_usd'))}, "
            f"cost {_money(r.get('hedge_cost_usd'))})")


def _levels_text(r: Mapping[str, Any]) -> str:
    return f"stop {_px(r.get('stop_px'))} / cover {_px(r.get('cover_px'))} / {r.get('time_stop_sessions')} sessions"


def _plan_fields(r: Mapping[str, Any] | None, alt: Mapping[str, Any] | None = None) -> dict[str, Any]:
    if not r:
        return {}
    return {"plan_instrument": r.get("instrument"), "plan_units": r.get("units"), "plan_unit_label": r.get("unit_label"),
            "plan_notional_usd": r.get("hedged_notional_usd"), "plan_inst_px": r.get("inst_px"), "plan_stop_px": r.get("stop_px"),
            "plan_cover_px": r.get("cover_px"), "plan_sessions": r.get("time_stop_sessions"), "plan_cost_usd": r.get("hedge_cost_usd"),
            "plan_alt_instrument": (alt or {}).get("instrument"), "plan_alt_cost_usd": (alt or {}).get("hedge_cost_usd")}


def plan_for_line(ctx: Context, ln: Line, sheet: Mapping[str, Any], ladder: Sequence[Mapping[str, Any]],
                  opens: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """One plan per held line: the label the rules give today, one sentence, and the size / levels to type in.

    Precedence: an open hedge's own status (TAKE on a cover, LIFT on a stop / a sold line / a time stop with no rule
    live, ROLL on a time stop with a rule still live, else HOLD_HEDGE); then a trade trigger (HEDGE: the sheet's
    RECOMMENDED row); then insurance live (INSURE: a rule whose overlay cut drawdowns is live); then insurance armed
    (ARM: the close that turns one on); else NONE. Insurance sizes are the same-name share CFD at the line's broker
    (the path record is read on the name itself), with the other broker's cost beside it. Labels, not courses."""
    d = ctx.defaults
    h0, c0 = int(d.get("horizon_sessions", 5)), float(d.get("coverage", 0.5))
    dec = ctx.decisions.get(ln.symbol) or {}
    broker = str(sheet.get("broker") or ctx.terms.get("default_broker") or "XTB")

    def same_at(want_other: bool) -> dict[str, Any] | None:
        return next((r for r in ladder if str(r.get("instrument", "")).endswith(":SAME") and (r.get("broker") != broker) == want_other
                     and r.get("h_sessions") == h0 and r.get("coverage") == c0), None)

    same, alt = same_at(False), same_at(True)
    scope = (dec.get("path_scope") or "").split(": ", 1)[-1] or "its scope"
    alt_txt = f"; {alt['instrument']} costs {_money(alt.get('hedge_cost_usd'))}" if alt else ""
    if opens:
        o = opens[0]
        pnl = sum(_f(x.get("hedge_pnl_usd")) or 0.0 for x in opens)
        units = sum(_f(x.get("units")) or 0.0 for x in opens)
        status = {x.get("open_status") for x in opens}
        base = {"open_units": units, "open_pnl_usd": round(pnl), "open_status": ", ".join(sorted(s for s in status if s)),
                "plan_instrument": o.get("instrument"), "plan_units": units, "plan_unit_label": o.get("unit_label"),
                "plan_stop_px": o.get("stop_px"), "plan_cover_px": o.get("cover_px"), "plan_inst_px": o.get("mark_px")}
        rule_live = bool(dec.get("trade_rule") or dec.get("insure_rule") or sheet.get("hedge_status") == "LIVE")

        at_mark = f" at the mark {_px(o.get('mark_px'))}" if len(opens) == 1 else " across the open hedges"

        def when(event: str) -> str:
            """' on <day> (close <px>, <P&L> then)' for the first open hedge with that event, naming it when there are several."""
            hit = next((x for x in opens if x.get("open_status") == event and x.get("hit_date")), None)
            if hit is None:
                return ""
            name = f" ({hit.get('instrument')})" if len(opens) > 1 else ""
            return f"{name} on {hit['hit_date']} (close {_px(hit.get('hit_px'))}, {_money(hit.get('pnl_at_hit_usd'))} then)"

        if "COVER_HIT" in status:
            be = ""
            if ln.cost_usd and ln.shares:
                banked = (_f(sheet.get("hedge_realized_usd")) or 0.0) + pnl
                be = f"; break-even {_px(ln.cost_usd / ln.shares)} -> {_px((ln.cost_usd - banked) / ln.shares)} after banking"
            return {**base, "plan_action": "TAKE",
                    "plan_text": f"Cover hit{when('COVER_HIT')}: lift {_num(units)} {o.get('unit_label')} {o.get('instrument')} and bank "
                                 f"{_money(pnl)}{at_mark}{be}."}
        if "STOP_HIT" in status:
            return {**base, "plan_action": "LIFT",
                    "plan_text": f"Stop hit{when('STOP_HIT')}: lift the hedge ({_money(pnl)}{at_mark}); "
                                 "the line runs unhedged until a rule turns on again."}
        if "LINE_SOLD" in status:
            return {**base, "plan_action": "LIFT", "plan_text": f"The line left the Book: lift the hedge ({_money(pnl)})."}
        if "TIME_UP" in status:
            if rule_live:
                return {**base, "plan_action": "ROLL",
                        "plan_text": f"Time stop reached{when('TIME_UP')} with a rule still live: lift and reopen at the close ({_money(pnl)} so far; "
                                     f"one more spread, {_money((same or {}).get('hedge_cost_usd'))})."}
            return {**base, "plan_action": "LIFT", "plan_text": f"Time stop reached{when('TIME_UP')} and no rule live: lift the hedge ({_money(pnl)})."}
        return {**base, "plan_action": "HOLD_HEDGE",
                "plan_text": f"Open: short {_num(units)} {o.get('unit_label')} {o.get('instrument')} from {_px(o.get('entry_px'))} "
                             f"({o.get('entry_date')}), P&L {_money(pnl)}; stop {_px(o.get('stop_px'))} ({o.get('to_stop_pct')}%), "
                             f"cover {_px(o.get('cover_px'))} ({o.get('to_cover_pct')}%), {o.get('sessions_left')} sessions left."}
    if sheet.get("call") == "RECOMMENDED":
        rec = ""
        if dec.get("trade_rule"):
            rec = (f" Rule {dec['trade_rule']} in {scope}: {dec.get('trade_net_pct')}% per hedge after cost "
                   f"(t {dec.get('trade_net_t')}, halves {dec.get('trade_halves')}).")
        return {"plan_action": "HEDGE", **_plan_fields(sheet, alt),
                "plan_text": f"{sheet.get('trigger')}: {_size_text(sheet)} at the close, {sheet.get('covered_pct')}% of the line; "
                             f"{_levels_text(sheet)}; cash {_money(sheet.get('cash_min_usd'))} / {_money(sheet.get('cash_comfort_usd'))} "
                             f"({sheet.get('fit_all_cash')} on all cash).{rec}"}
    if dec.get("insure_rule") and same:
        free = dec.get("insure_read") == "FREE"
        cost = "no return given up" if free else f"{abs(_f(dec.get('insure_d_ret_pp')) or 0):.2f} pp of return"
        return {"plan_action": "INSURE", **_plan_fields(same, alt),
                "plan_text": f"Insurance, not a trade: {dec['insure_rule']} is live. In {scope}, half hedged while it lasted cut "
                             f"the median name's max drawdown by {dec.get('insure_d_maxdd_pp')} pp for {cost} (hedged "
                             f"{dec.get('insure_time_pct')}% of sessions); on {ln.symbol}: {dec.get('insure_line_hedges')} hedges, "
                             f"{_money(dec.get('insure_line_usd'))} at today's size. S{_size_text(same)[1:]}{alt_txt}; "
                             f"{_levels_text(same)}."}
    if dec.get("arm_rule") and dec.get("arm_px") and same:
        close = ln.close_quote or ln.close_usd
        gap = f" ({(dec['arm_px'] / close - 1.0) * 100.0:+.1f}% from the close)" if close else ""
        return {"plan_action": "ARM", **_plan_fields(same, alt), "arm_rule": dec["arm_rule"],
                "plan_text": f"No hedge now. A close under {_px(dec['arm_px'])}{gap} turns on {dec['arm_rule']}: then "
                             f"{_size_text(same)}{alt_txt}. In {scope} it cut the median max drawdown by {dec.get('arm_d_maxdd_pp')} pp "
                             f"for {abs(_f(dec.get('arm_d_ret_pp')) or 0):.2f} pp of return (insurance, not a trade)."}
    if not dec:
        return {"plan_action": "NONE", **_plan_fields(sheet, alt),
                "plan_text": "Not on the store's US floor: no path record; a hedge is by hand (the COULD row; "
                             f"{sheet.get('trigger') or 'no trigger'})."}
    best = ""
    if dec.get("trade_best_rule"):
        best = (f" Strongest trade record in {scope}: {dec['trade_best_rule']} {dec.get('trade_best_net_pct')}% per hedge after "
                f"cost (t {dec.get('trade_best_t')}, {dec.get('trade_best_evidence')}).")
    return {"plan_action": "NONE", **_plan_fields(sheet, alt),
            "plan_text": f"No live trigger and no rule that cut drawdowns is live or armable in {scope}; the COULD row is the "
                         f"hand option.{best}"}


def build_hedge_book(pack_dir: str | Path, *, recipe: Mapping[str, Any] | None = None, terms: Mapping[str, Any] | None = None,
                     ids: Sequence[str] = (), usd: float | None = None, store: str | Path | None = None,
                     instrument: str | None = None, book: bool = True, positions: str | Path | None = None) -> dict[str, Any]:
    import duckdb

    pack = Path(pack_dir) if Path(pack_dir).is_absolute() else REPO_ROOT / pack_dir
    recipe = dict(recipe or load_recipe())
    terms = dict(terms if terms is not None else load_terms(recipe.get("terms_file") and REPO_ROOT / recipe["terms_file"]))
    store_path = Path(store) if store else default_store_path(load_store_recipe())
    con = duckdb.connect()
    con.execute(f"ATTACH '{store_path.as_posix()}' AS s (READ_ONLY)")
    con.execute("USE s")
    resolved = []
    for i in ids:
        row = _latest_row(con, i)
        resolved.append(str(row["symbol"]) if row else i)
    ctx, lines = build_context(pack, recipe, terms, con, extra_symbols=resolved)
    path = _path_reads(ctx, con, lines) if book and (recipe.get("path") or {}).get("enabled", True) else {}
    pos_file = positions or (REPO_ROOT / recipe["positions_file"] if recipe.get("positions_file") else None)
    held_positions = load_positions(pos_file)
    open_rows = _mark_open(ctx, con, held_positions, lines)
    realized = realized_by_symbol(held_positions.get("closed") or [])
    have = {ln.symbol for ln in lines}
    named = _named_lines(ctx, con, resolved, float(usd or (recipe.get("defaults") or {}).get("named_usd", 10000)), have)
    for ln in named:
        _attach_series(ctx, ln, ctx.series, (recipe.get("beta") or {}).get("line_proxy") or {})
    wanted = set(resolved)
    if usd and not book:  # a calculator run: a held id is read at the size asked
        for ln in lines:
            if ln.symbol in wanted:
                ln.value_usd = float(usd)
    insts = [i for i in ctx.instruments if instrument is None or i.key == instrument or i.key.split(":")[-1] == instrument]
    todo = (lines if book else [ln for ln in lines if ln.symbol in wanted]) + named
    tables: dict[str, list[dict[str, Any]]] = {"sheet": [], "ladder": [], "ratios": [], "book": [], "oos": []}
    for ln in todo:
        got = line_tables(ctx, ln, instruments=insts)
        if ln.held and book:
            row = got["sheet"][0]
            row.update(ctx.decisions.get(ln.symbol) or {})
            wf, wf_rows = _walk_forward(ctx, ln, row)
            row.update(wf)
            tables["oos"] += wf_rows
            row.update(net_breakeven(ln.cost_usd, ln.shares, realized.get(ln.symbol, 0.0)))
            row.update(plan_for_line(ctx, ln, row, got["ladder"], [o for o in open_rows if o["symbol"] == ln.symbol]))
            for k in PLAN_COLUMNS:
                row.setdefault(k, None)
        for k in ("sheet", "ladder", "ratios"):
            tables[k] += got[k]
    groups: dict[str, Any] = {}
    if book:
        live = {r["symbol"] for r in tables["sheet"] if r.get("hedge_status") == "LIVE"}
        sets = [(BOOK_ID, lines)]
        if len(live) >= 2:
            sets.append((LIVE_ID, [ln for ln in lines if ln.symbol in live]))
        nav = _f(ctx.capital.get("nav_usd"))
        cross = [i for i in insts if not i.same_name]
        for gid, members in sets:
            gl, info = group_line(ctx, members, gid)
            groups[gid] = info
            if gl is None:
                continue
            got = line_tables(ctx, gl, instruments=cross)
            for r in got["ladder"]:
                r["hedge_set"] = gid
                r["members"] = info.get("members")
                for k in ("q05_line_usd", "q05_hedged_usd", "protect_usd", "giveup_usd"):
                    if nav and r.get(k) is not None:
                        r[k.replace("_usd", "_nav_pct")] = _r(r[k] / nav * 100.0)
            tables["book"] += got["ladder"]
            tables["ratios"] += got["ratios"]
    inst_rows = [_instrument_row(ctx, i) for i in ctx.instruments]
    nav, cash = _f(ctx.capital.get("nav_usd")), _f(ctx.capital.get("cash_usd"))
    floor_pct = float((recipe.get("cash") or {}).get("floor_pct", 20))
    spec = {"pack": pack.as_posix(), "store": store_path.as_posix(), "store_day": ctx.store_day.isoformat(),
            "first_step": ctx.calendar[0].isoformat() if ctx.calendar else None, "n_steps": len(ctx.calendar),
            "nav_usd": nav, "cash_usd": cash, "cash_floor_usd": _usd(floor_pct / 100.0 * nav) if nav else None,
            "default_broker": terms.get("default_broker"), "defaults": recipe.get("defaults"),
            "benchmark_usd_pct": benchmark_pct(terms, "USD"), "terms_read_on": terms.get("read_on"),
            "n_lines": len(tables["sheet"]), "n_ladder": len(tables["ladder"]), "n_live": sum(1 for r in tables["sheet"] if r.get("hedge_status") == "LIVE"),
            "notes": ctx.notes, "groups": groups, "path": path.get("spec"),
            "positions_file": Path(pos_file).as_posix() if pos_file else "config/generic_utils/hedge_positions.json",
            "n_open": len(open_rows), "n_closed": len(held_positions.get("closed") or [])}
    return {**tables, "proxies": ctx.proxy_rows, "instruments": inst_rows, "spec": spec,
            "path_rules": path.get("path_rules") or [], "path_line": path.get("path_line") or [],
            "path_episodes": path.get("path_episodes") or [], "open": open_rows,
            "closed": list(held_positions.get("closed") or [])}


def _instrument_row(ctx: Context, inst: Instrument) -> dict[str, Any]:
    px, _ = instrument_price(ctx, inst, Line(symbol="", value_usd=0.0, held=False))
    from generic_utils.hedge_instruments import carry_pct_year

    return {"instrument": inst.key, "broker": inst.broker, "inst_label": inst.label, "inst_kind": inst.kind, "proxy": inst.proxy,
            "inst_px": _r(px), "multiplier": inst.multiplier, "lot_step": inst.lot_step, "min_lot": inst.min_lot,
            "unit_label": inst.unit_label, "margin_pct": _r(inst.margin_pct, 2), "closeout_level_pct": inst.closeout_level_pct,
            "carry": inst.carry, "carry_short_pct_year": None if inst.is_put else _r(carry_pct_year(inst, benchmark_pct(ctx.terms)), 2),
            "div_yield_pct": inst.div_yield_pct, "dividends": inst.dividends, "spread_pct_roundtrip": inst.spread_pct_roundtrip,
            "commission_usd_per_unit_side": inst.commission_usd_per_unit_side, "commission_pct_side": inst.commission_pct_side,
            "premarket": inst.premarket, "hours": inst.hours, "terms_from": inst.terms_from, "spec_check": inst.spec_check(),
            "estimate_note": inst.estimate_note, "source": inst.source}


# --- output ------------------------------------------------------------------------------------------------


def _money(v: Any) -> str:
    x = _f(v)
    return "-" if x is None else f"${x:,.0f}"


def path_summary(payload: Mapping[str, Any]) -> list[str]:
    """The path record in a few lines: rules MEASURED as a trade (any scope), then per scope the held lines are judged
    in, the always-hedged baseline and the best insurance reads."""
    rules = payload.get("path_rules") or []
    spec = (payload.get("spec") or {}).get("path") or {}
    if not rules:
        return []
    costs = ", ".join(f"{b} {c['fixed_pct']}% + {c['per_day_pct']}%/day" for b, c in (spec.get("costs") or {}).items())
    out = [f"PATH RECORD {len(rules)} rule x scope rows on {spec.get('names')} names ({spec.get('first_day')}..{spec.get('last_day')}); "
           f"same-name hedge cost per round trip: {costs}; coverage {spec.get('coverage')} for the overlay."]
    measured = [r for r in rules if r.get("path_evidence") == "MEASURED"]
    out.append("  As a trade (net of the default broker's cost, t and both halves): "
               + ("; ".join(f"{r['rule']} in {r['scope_label']} {r.get('net_blk_pct')}% (t {r.get('net_t')})" for r in measured)
                  if measured else "no rule is MEASURED in any scope: on this store a timed short lost after cost."))
    scopes = sorted({str(r.get("path_scope")).split(": ", 1)[-1] for r in payload.get("sheet") or [] if r.get("path_scope")})
    for label in scopes:
        mine = [r for r in rules if r.get("scope_label") == label]
        base = next((r for r in mine if r.get("rule") == "always"), None)
        if base:
            out.append(f"  {label}: always hedged {base.get('net_blk_pct')}% per hedge after cost; drawdown {base.get('d_maxdd_pp')} pp "
                       f"shallower, worst week {base.get('d_worst5_pp')} pp, return {base.get('d_ret_pp')} pp (median name).")
        ins = sorted((r for r in mine if r.get("insure_read") in ("FREE", "COSTS") and r.get("rule_family") != "baseline"
                      and (r.get("names_hedged") or 0) >= 8),
                     key=lambda r: (r.get("insure_read") == "FREE", (r.get("d_maxdd_pp") or 0) if r.get("insure_read") == "FREE"
                                    else (r.get("dd_per_ret") or 0)), reverse=True)[:4]
        for r in ins:
            out.append(f"    insure {r['rule']:24} {r.get('insure_read'):5} drawdown +{r.get('d_maxdd_pp')} pp, return {r.get('d_ret_pp')} pp, "
                       f"worst week +{r.get('d_worst5_pp')} pp, hedged {r.get('hedged_time_pct')}% ({r.get('names_hedged')} names); "
                       f"per hedge {r.get('net_blk_pct')}% after cost ({r.get('path_evidence')})")
    return out


def highlight_lines(payload: Mapping[str, Any]) -> list[str]:
    spec = payload["spec"]
    d = spec.get("defaults") or {}
    floor = _f(spec.get("cash_floor_usd"))
    cash = _f(spec.get("cash_usd"))
    out = [f"Hedge book {spec['store_day']} (store steps {spec['first_step']}..{spec['store_day']}, n={spec['n_steps']}); "
           f"default {d.get('horizon_sessions')} sessions x coverage {d.get('coverage')} at {spec.get('default_broker')}; "
           f"benchmark USD {spec.get('benchmark_usd_pct')}%; terms read {spec.get('terms_read_on')}.",
           f"NAV {_money(spec.get('nav_usd'))}, cash {_money(cash)}, floor {_money(floor)}"
           + (" -> cash is UNDER the floor: fill brokers.<B>.cash_usd in hedge_terms.json for a real fit." if cash is not None and floor is not None and cash < floor else ".")]
    for n in spec.get("notes") or []:
        out.append("NOTE " + n)
    plans = [r for r in payload["sheet"] if r.get("plan_action")]
    if plans:
        out.append("PLAN (one label per held line: HEDGE / INSURE / ARM / HOLD_HEDGE / TAKE / LIFT / ROLL / NONE; labels, not courses)")
        for r in plans:
            out.append(f"  {r['symbol']:16} {r['plan_action']:10} {r.get('plan_text')}")
    for o in payload.get("open") or []:
        out.append(f"  OPEN {o['symbol']} {o.get('units')} {o.get('unit_label')} {o.get('instrument')} from {o.get('entry_px')} "
                   f"({o.get('entry_date')}): mark {o.get('mark_px')} P&L {_money(o.get('hedge_pnl_usd'))}, {o.get('open_status')}, "
                   f"{o.get('sessions_left')} sessions left [{o.get('mark_source')}]")
    out += path_summary(payload)
    out.append("SHEET (the default instrument per line)")
    for r in payload["sheet"]:
        lot = f" {r['lot_flag']} (min {_money(r.get('min_notional_usd'))})" if r.get("lot_flag") else ""
        out.append(f"  {r['symbol']:16} {r.get('hedge_status'):5} {r.get('call'):11} {r.get('instrument') or '-':14} "
                   f"{r.get('units')} {r.get('unit_label') or ''} = {_money(r.get('hedged_notional_usd'))}{lot} "
                   f"(ratio {r.get('hedge_ratio')}±{r.get('hedge_ratio_se')}) cash {_money(r.get('cash_min_usd'))}/{_money(r.get('cash_comfort_usd'))} "
                   f"{r.get('fit') or '-'}/{r.get('fit_all_cash') or '-'}; q05 {_money(r.get('q05_line_usd'))} -> "
                   f"{_money(r.get('q05_hedged_usd'))} protect {_money(r.get('protect_usd'))} "
                   f"[{_money(r.get('protect_lo_usd'))}..{_money(r.get('protect_hi_usd'))}] cost {_money(r.get('hedge_cost_usd'))} "
                   f"{r.get('hedge_evidence')}; {r.get('trigger') or 'no trigger'} | {r.get('pick_why')}")
    h0, c0 = int(d.get("horizon_sessions", 5)), float(d.get("coverage", 0.5))
    for gid, info in (spec.get("groups") or {}).items():
        out.append(f"  {gid}: {_money(info.get('modelled_usd'))} modelled ({info.get('members')}); left out: {info.get('unmodelled') or '-'}")
        for r in payload.get("book") or []:
            if r.get("hedge_set") == gid and r.get("h_sessions") == h0 and r.get("coverage") == c0 and r.get("broker") == spec.get("default_broker"):
                out.append(f"    vs {r['instrument']:14} ratio {r.get('hedge_ratio')}±{r.get('hedge_ratio_se')} {r.get('units')} {r.get('unit_label')} "
                           f"= {_money(r.get('hedged_notional_usd'))}; q05 {r.get('q05_line_nav_pct')}% NAV -> "
                           f"{r.get('q05_hedged_nav_pct')}% [{_money(r.get('q05_hedged_lo_usd'))}..{_money(r.get('q05_hedged_hi_usd'))}] "
                           f"c_tail {r.get('c_tail')}; cost {_money(r.get('hedge_cost_usd'))} giveup {_money(r.get('giveup_usd'))}; "
                           f"cash {_money(r.get('cash_comfort_usd'))} {r.get('fit')}/{r.get('fit_all_cash')}; he {r.get('he')} he_oos {r.get('he_oos')}")
    for p in payload.get("proxies") or []:
        out.append(f"  proxy {p['proxy']:5} vs {p.get('etf')}: track corr {p.get('track_corr')} slope {p.get('track_beta')}"
                   f"±{p.get('track_se')} -> scale {p.get('track_scale')} (n {p.get('track_n')}; ETF splits {p.get('etf_splits') or '-'}); "
                   f"daily sd {p.get('daily_sd_pct')}%")
    return out


def write_hedge_book(payload: Mapping[str, Any], out_dir: str | Path) -> dict[str, Any]:
    from generic_utils.run_export import write_run_export

    spec = payload["spec"]
    d = spec.get("defaults") or {}
    notes = [
        f"Store steps {spec['first_step']}..{spec['store_day']} (n={spec['n_steps']}); {spec['n_lines']} lines; default "
        f"{d.get('horizon_sessions')} sessions x coverage {d.get('coverage')} at {spec.get('default_broker')}.",
        "A hedge is a short (or a long put): notional = coverage x ratio x line value; units on the lot step; the record is read at "
        "the size actually placed. ratio = store OLS on non-overlapping windows shrunk toward TradingView's beta / the ETF's beta.",
        "cash_min_usd = margin + adverse move at the broker's close-out level; cash_comfort_usd = at a 100% margin level. adverse = "
        "min(q99 rise over the window, stop + q99 gap). fit is against brokers.<B>.cash_usd (terms) or the pack's cash above the floor.",
        "q05 values are the line's 5th-percentile window move in dollars, unhedged and hedged; protect = the difference with a "
        "moving-block bootstrap band; giveup = the average cost of carrying the hedge on the store (its drift plus costs).",
        "Terms are estimates unless spec_check says page / yours. In-sample, one store, mostly a rising market. No ranking, no course.",
        "path_rules / path_line / path_episodes: each rule run as a same-name short on the store's closes with its stop, cover, "
        "exit_when and time stop, one hedge at a time per name; read as a trade (net of cost: path_evidence) and as insurance "
        "(the overlay's drawdown cut per return point: insurance, dd_per_ret). The two reads are never blended.",
        "open / closed: the placed hedges in hedge_positions.json, marked close-based (same-name at the store close, index / ETF on "
        "its ETF's move since the entry). oos: each cross-hedge's monthly walk-forward (ratio fitted on the past only).",
        "plan_action / plan_text: the label the rules give each held line today and the size / levels to type in (plan_*).",
    ]
    out = write_run_export(out_dir, tool="generic_utils.hedge_book",
                           tables={k: payload.get(k) or [] for k in ("sheet", "ladder", "ratios", "book", "proxies", "instruments",
                                                                      "path_rules", "path_line", "path_episodes", "open",
                                                                      "closed", "oos")},
                           sources={"pack": spec["pack"], "store": spec["store"]}, notes=notes, extra={"spec": spec},
                           duckdb_name="hedge.duckdb")
    (Path(out_dir) / "highlights.log").write_text("\n".join(highlight_lines(payload)) + "\n", encoding="utf-8")
    return out


def hedge_book_local_main() -> None:
    from generic_utils.brief_history import latest_pack_dir

    pack = latest_pack_dir(REPO_ROOT / "logs" / "tradingview_analysis" / "operator_briefing" / "runs")
    if pack is None:
        raise SystemExit("No briefing_pack_* folder found")
    print(write_hedge_book(build_hedge_book(pack), pack / "hedge"))


if __name__ == "__main__":
    hedge_book_local_main()
