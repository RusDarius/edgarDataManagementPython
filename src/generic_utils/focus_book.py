"""Focus book data: one wide table, the day's lanes, the focus set, its levels, tickets and odds, and the levels view a page reads.

Steps (each writes into ``PACK/focus_book``; a later call can rerun only some of them, the rest are read back):

- ``data``: store scans (swing lab, per-name swing record and closes-based levels, progression since the previous file / the
  market's washout day / a month back, today's quality-value lanes, the short lab), the journal's last snapshot and call, and the
  ``wide`` table: every board name on the floor plus the Book with its segment (recipe ``segments``), oil flag, lens letters
  (``Q P V R T M C``) and stretch letters (``S H X A E W``) from recipe SQL, and the progression deltas.
- ``lanes``: segment lanes (AI kept in beside the rest), industry lanes the day prices up (``PRICED_UP``: tape) or where estimates
  lead an unmoved price (``UNPRICED``), the lane book's measured lanes live today (``MEASURED``), and custom lanes (``CUSTOM``: CLI
  or the judgment). Each lane keeps its stats, its ``why`` letters and a generated ``why_text``; ``tab`` marks the page's lane tabs.
- ``set``: the Book, the judgment's plan names, the top names of every tabbed lane (quality filter from the recipe), this
  fortnight's reporters and stretched / structural shorts, each with ``role`` and the ``rule`` that brought it in.
- ``levels``: name-levels (bounce band, kill, first target) on the set.
- ``odds``: house and swing tickets per name (recipe ``tickets``) through ticket-odds.
- ``view``: the set with levels, swing record, the ``play`` label and the tickets' dollars over cash per frame.
- ``plan``: the judgment's plan rows (``pages.focus_book.blocks.plan_rows``) joined to their tickets' odds, scaled to the plan size.

No ranking beyond each lane's own stated column, no 0-100, no composite: a lane's ``why`` letters are counted, never summed with
anything; ``play`` is a label from levels; courses and sizes stay in the judgment.
"""

from __future__ import annotations

import json
import math
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RECIPE = REPO_ROOT / "config" / "generic_utils" / "focus_book.json"
SQL_DIR = REPO_ROOT / "config" / "generic_utils" / "focus_book_sql"
JOURNAL_DB = REPO_ROOT / "logs" / "tradingview_analysis" / "journal" / "journal.duckdb"
STEPS = ("data", "lanes", "set", "levels", "odds", "view", "plan")
TABLES = ("wide", "lanes", "screens", "set", "view", "plan", "tickets", "swing_lab", "swing_names", "short_lab")
TICKET_COLS = ("symbol", "label", "side", "size_usd", "mark", "fill_px", "target", "kill", "p_fill_28", "p_win_28", "p_loss_28",
               "win_usd_28", "loss_usd_28", "missed_usd_28", "days_win_med_28")
_KILL = re.compile(r"[Kk]ill (?:a close under |on a close (?:under )?)?([0-9]+(?:\.[0-9]+)?)")


def load_recipe(path: str | Path | None = None) -> dict[str, Any]:
    return json.loads(Path(path or DEFAULT_RECIPE).read_text(encoding="utf-8"))


def _f(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if out == out and not math.isinf(out) else None


def _txt(value: Any) -> str:
    """Text of a cell; None / NaN (a table read back from DuckDB or CSV) -> ''."""
    if value is None or (isinstance(value, float) and value != value):
        return ""
    return str(value)


def _q(text: Any) -> str:
    return "'" + str(text).replace("'", "''") + "'"


def _abs(path: str | Path) -> Path:
    p = Path(path)
    return p if p.is_absolute() else REPO_ROOT / p


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(text).lower()).strip("_")[:40]


def ticker(symbol: Any) -> str:
    return str(symbol or "").split(":")[-1].upper()


# --- recipe -> SQL pieces --------------------------------------------------------------------------------------


def theme_members(names: Iterable[str], themes: Mapping[str, Any], extra_ids: Iterable[str] = ()) -> tuple[list[str], list[str]]:
    """(industries, bare tickers) of themes plus extra ids."""
    inds: list[str] = []
    ids = [ticker(i) for i in extra_ids]
    for name in names:
        t = themes.get(name) or {}
        inds += [str(i) for i in t.get("industries") or []]
        ids += [ticker(i) for i in t.get("ids") or []]
    return sorted(set(inds)), sorted(set(ids))


def _member_sql(inds: Sequence[str], ids: Sequence[str], alias: str) -> str:
    parts = []
    if inds:
        parts.append(f"{alias}.ind IN ({', '.join(_q(i) for i in inds)})")
    if ids:
        parts.append(f"upper(split_part({alias}.symbol, ':', 2)) IN ({', '.join(_q(i) for i in ids)})")
    return " OR ".join(parts) or "false"


def segment_case(recipe: Mapping[str, Any], themes: Mapping[str, Any], alias: str = "b") -> str:
    """SQL CASE giving each name its segment: the first recipe rule whose themes / ids match, else the default."""
    seg = recipe.get("segments") or {}
    whens = []
    for rule in seg.get("rules") or []:
        inds, ids = theme_members(rule.get("themes") or [], themes, rule.get("ids") or [])
        whens.append(f"WHEN {_member_sql(inds, ids, alias)} THEN {_q(rule['seg'])}")
    return f"CASE {' '.join(whens)} ELSE {_q(seg.get('default') or 'OUTSIDE')} END"


def ai_case(recipe: Mapping[str, Any], themes: Mapping[str, Any], alias: str = "f") -> str:
    spec = recipe.get("ai_cluster") or {}
    inds, ids = theme_members(spec.get("themes") or [], themes, spec.get("ids") or [])
    return _member_sql(inds, ids, alias)


def letters_sql(items: Sequence[Mapping[str, Any]]) -> tuple[str, str]:
    """(letters expression, count expression): letters in recipe order, '-' when none is on."""
    if not items:
        return "'-'", "0"
    parts = [f"CASE WHEN ({i['sql']}) THEN {_q(i['letter'])} ELSE '' END" for i in items]
    count = " + ".join(f"(CASE WHEN ({i['sql']}) THEN 1 ELSE 0 END)" for i in items)
    return f"coalesce(nullif(concat({', '.join(parts)}), ''), '-')", count


def sql_text(name: str, mapping: Mapping[str, Any]) -> str:
    text = (SQL_DIR / f"{name}.sql").read_text(encoding="utf-8")
    for key, value in mapping.items():
        text = text.replace("{" + key + "}", str(value))
    return text


# --- reads -----------------------------------------------------------------------------------------------------


def _query(db: str | Path, sql: str) -> Any:
    import duckdb

    con = duckdb.connect(str(db), read_only=True)
    try:
        return con.execute(sql).fetchdf()
    finally:
        con.close()


def low_day_auto(store: str | Path, *, exchanges: Sequence[str], lookback_days: int) -> str:
    """The newest store file inside the lookback whose median vs50 (US $2B+) was the lowest: the market's washout close."""
    ex = ", ".join(_q(e) for e in exchanges)
    df = _query(store, f"""SELECT as_of, median(vs50) AS m FROM features
        WHERE exchange IN ({ex}) AND mcap >= 2e9 AND as_of >= (SELECT max(as_of) FROM features) - INTERVAL {int(lookback_days)} DAY
        GROUP BY as_of ORDER BY m ASC, as_of DESC LIMIT 1""")
    return str(df["as_of"].iloc[0])[:10] if len(df) else date.today().isoformat()


def store_mapping(recipe: Mapping[str, Any], themes: Mapping[str, Any], store: str | Path, day_iso: str) -> dict[str, Any]:
    st = recipe.get("store") or {}
    exch = (recipe.get("universe") or {}).get("exchanges") or ["NASDAQ", "NYSE", "AMEX"]
    last = str(_query(store, "SELECT max(as_of) AS d FROM features")["d"].iloc[0])[:10]
    last_d = date.fromisoformat(last)
    low = st.get("low_day") or "auto"
    if low == "auto":
        low = low_day_auto(store, exchanges=exch, lookback_days=int(st.get("low_day_lookback_days") or 30))
    prof = recipe.get("profile") or {}
    return {
        "EXCH": ", ".join(_q(e) for e in exch),
        "REGIME_SPLIT": str(st.get("regime_split") or "2026-10-01"),
        "SWING_FROM": (last_d - timedelta(days=int(st.get("swing_window_days") or 155))).isoformat(),
        "OWN_FROM": (last_d - timedelta(days=int(st.get("own_window_days") or 92))).isoformat(),
        "LOW_DAY": str(low),
        "AI_CASE": ai_case(recipe, themes, "f"),
        "MCAP_FLOOR": f"{float(st.get('swing_lab_mcap_floor') or 3e9):.0f}",
        "SOFTWARE_INDS": ", ".join(_q(i) for i in prof.get("software_industries") or ["Packaged Software"]),
        "DAY_ISO": day_iso,
        "STORE_LAST": last,
    }


def build_wide(pack: Path, recipe: Mapping[str, Any], themes: Mapping[str, Any], tables: Mapping[str, Any]) -> Any:
    """Board names on the floor (and the Book) joined with progression, the journal, qv lanes and the lane book, plus letters."""
    import duckdb
    import pandas as pd

    uni = recipe.get("universe") or {}
    exch = ", ".join(_q(e) for e in uni.get("exchanges") or ["NASDAQ", "NYSE", "AMEX"])
    prof = recipe.get("profile") or {}
    oil_inds = ", ".join(_q(i) for i in prof.get("oil_industries") or []) or "''"
    oil_ids = ", ".join(_q(ticker(i)) for i in prof.get("oil_ids") or []) or "''"
    lens, n_lens = letters_sql(recipe.get("lens") or [])
    stretch, n_stretch = letters_sql(recipe.get("stretch") or [])
    seg = segment_case(recipe, themes, "b")
    lb_path = pack / "lane_book" / "lane_book.duckdb"
    con = duckdb.connect()
    try:
        con.execute(f"ATTACH {_q((pack / 'board' / 'board.duckdb').as_posix())} AS bd (READ_ONLY)")
        empty = {"pp": ["symbol"], "jp": ["symbol"], "qv": ["symbol", "qv_lane"]}
        for name, cols in empty.items():
            df = tables.get(name)
            con.register(name, df if df is not None and len(df) else pd.DataFrame({c: pd.Series(dtype="object") for c in cols}))
        if lb_path.exists():
            con.execute(f"ATTACH {_q(lb_path.as_posix())} AS lb (READ_ONLY)")
            lb = "SELECT symbol, ai AS lb_ai, best_lane, avoid FROM lb.names"
        else:
            lb = "SELECT NULL::VARCHAR AS symbol, NULL::INT AS lb_ai, NULL::VARCHAR AS best_lane, NULL::VARCHAR AS avoid WHERE false"
        pp_cols = set(con.execute("SELECT * FROM pp LIMIT 0").fetchdf().columns)
        jp_cols = set(con.execute("SELECT * FROM jp LIMIT 0").fetchdf().columns)

        def ref(name: str, table: str) -> str:
            """table.name, or NULL when that optional input (store progression / journal) lacks the column."""
            return f"{table}.{name}" if name in (pp_cols if table == "pp" else jp_cols) else "NULL"

        def pcol(name: str, table: str, _have: Any = None) -> str:
            return f"{ref(name, table)} AS {name}"

        sql = f"""WITH lbn AS ({lb}),
b AS (SELECT * FROM bd.names WHERE (coalesce(mcap_b, 0) >= {float(uni.get('mcap_b_min') or 0)} AND split_part(symbol, ':', 1) IN ({exch}))
                                   OR coalesce(in_book, false))
SELECT b.symbol, b.company, b.ind, {seg} AS seg,
  CASE WHEN b.ind IN ({oil_inds}) OR upper(split_part(b.symbol, ':', 2)) IN ({oil_ids}) THEN 1 ELSE 0 END AS oil,
  coalesce(lbn.lb_ai, 0) AS ai, b.mcap_b, b.book_usd,
  {lens} AS lens, {n_lens} AS n_lens, {stretch} AS stretch, {n_stretch} AS n_stretch,
  qv.qv_lane, lbn.best_lane, lbn.avoid,
  b."close", b.day, b.w, b.m1, b.m3, b.r_12m, b.rsi, {pcol('vs20', 'pp')}, b.vs50, b.vs200, b.to_hi52_pct, b.relvol, b.tape_state,
  round(100 * (b."close" / nullif({ref('close_prev', 'pp')}, 0) - 1), 2) AS since_prev_pct,
  round(100 * (b."close" / nullif({ref('close_low', 'pp')}, 0) - 1), 2) AS since_low_pct,
  round(b.rsi - {ref('rsi_prev', 'pp')}, 1) AS d_rsi,
  round(b.vs50 - {ref('vs50_prev', 'pp')}, 1) AS d_vs50,
  round(b.eps_rev_3m - {ref('eps_rev_3m_1m', 'pp')}, 2) AS d_eps_rev_1m,
  round(100 * ((b."close" * (1 + b.pt_up / 100)) / nullif({ref('close_1m', 'pp')}
        * (1 + {ref('pt_up_1m', 'pp')} / 100), 0) - 1), 1) AS d_street_1m_pct,
  b.dec_28d, {pcol('dec_prev', 'jp')}, b.dec_28d - {ref('dec_prev', 'jp')} AS d_dec,
  b.pred_28d, b.dec_56d, b.pred_56d,
  b.peer_gap_pct, {pcol('gap_prev', 'jp')}, round(b.peer_gap_pct - {ref('gap_prev', 'jp')}, 1) AS d_gap,
  b.peer_prem_pct, b.peer_just_pct, b.pe_nfy, b.pe_nfy_vs_own, b.fv_upside_pct, b.pt_up, b.street_px,
  b.opm, b.fcf_margin, b.nd_ebitda, b.rev_yoy, b.fwd_eps_g, b.eps_rev_3m, b.rev_rev_3m, b.eps_rev_breadth,
  b.pat_up, b.pat_dn, b.det, b.n_det, b.warn_level, b.er_letters, b.mix,
  b.bounce_low, b.bounce_high, b.bounce_kill, b.band_state, b.first_target, {pcol('atrp_now', 'pp')},
  b.earn_date, b.earn_days, b.next_kind, b.next_date, b.setup_cell, b.bar_tape, b.bar_rev,
  {pcol('call_day', 'jp')}, {pcol('call_course', 'jp')}, {pcol('call_px', 'jp')},
  round(100 * (b."close" / nullif({ref('call_px', 'jp')}, 0) - 1), 1) AS since_call_pct,
  {pcol('call_kill', 'jp')}, {pcol('call_target', 'jp')}
FROM b LEFT JOIN pp ON pp.symbol = b.symbol LEFT JOIN jp ON jp.symbol = b.symbol
LEFT JOIN qv ON qv.symbol = b.symbol LEFT JOIN lbn ON lbn.symbol = b.symbol"""
        return con.execute(sql).fetchdf()
    finally:
        con.close()


# --- lanes -----------------------------------------------------------------------------------------------------


def _med(series: Any) -> float | None:
    s = series.dropna()
    return round(float(s.median()), 2) if len(s) else None


def _share(mask: Any, base: Any) -> float | None:
    n = int(base.notna().sum())
    return round(float(mask.sum()) / n, 3) if n else None


def industry_lanes(wide: Any, recipe: Mapping[str, Any]) -> list[dict[str, Any]]:
    """One row per industry on the floor: tape vs the floor, breadth, estimates, model, quality, value, catalysts, why letters."""
    spec = (recipe.get("lanes") or {}).get("industry") or {}
    why = spec.get("why") or {}
    uni = (recipe.get("universe") or {}).get("mcap_b_min") or 0
    u = wide[(wide["mcap_b"].fillna(0) >= float(uni)) & wide["symbol"].astype(str).str.contains(":")]
    mkt_m1, mkt_w = _med(u["m1"]), _med(u["w"])
    out = []
    for ind, g in u.groupby("ind"):
        if len(g) < int(spec.get("min_names") or 5) or not ind:
            continue
        row = {"lane_key": "ind_" + slug(ind), "lane_label": str(ind), "kind": "", "ind": str(ind), "n_names": int(len(g)),
               "oil": int((g["oil"].fillna(0) > 0).mean() >= 0.5), "ai_share": round(float(g["seg"].isin((recipe.get("segments") or {}).get("ai") or []).mean()), 2),
               "med_m1": _med(g["m1"]), "med_w": _med(g["w"]), "med_m3": _med(g["m3"]),
               "share_over50": _share(g["vs50"] > 0, g["vs50"]), "med_eps_rev_3m": _med(g["eps_rev_3m"]),
               "share_rev_up": _share(g["eps_rev_3m"] >= 3, g["eps_rev_3m"]), "med_rev_yoy": _med(g["rev_yoy"]),
               "med_fcf_margin": _med(g["fcf_margin"]), "med_opm": _med(g["opm"]), "med_peer_gap": _med(g["peer_gap_pct"]),
               "med_dec_28d": _med(g["dec_28d"]), "med_pred_28d": _med(g["pred_28d"]),
               "share_print_21d": _share(g["earn_days"].between(0, 21), g["symbol"]), "med_rsi": _med(g["rsi"]),
               "mkt_m1": mkt_m1, "mkt_w": mkt_w}
        row["xs_m1"] = round(row["med_m1"] - mkt_m1, 2) if row["med_m1"] is not None and mkt_m1 is not None else None
        row["xs_w"] = round(row["med_w"] - mkt_w, 2) if row["med_w"] is not None and mkt_w is not None else None
        letters = ""
        if (row["xs_m1"] or -1) > 0 and (row["share_over50"] or 0) >= float(why.get("T_share_over50", 0.6)):
            letters += "T"
        if (row["med_eps_rev_3m"] if row["med_eps_rev_3m"] is not None else -99) >= float(why.get("R_med_eps_rev_3m", 3)):
            letters += "R"
        if (row["med_dec_28d"] or 0) >= float(why.get("M_med_dec_28d", 7)):
            letters += "M"
        if (row["med_fcf_margin"] or -99) >= float(why.get("Q_med_fcf_margin", 10)) and (row["med_opm"] or -99) >= float(why.get("Q_med_opm", 15)):
            letters += "Q"
        if (row["med_peer_gap"] if row["med_peer_gap"] is not None else -99) > float(why.get("V_med_peer_gap", 0)):
            letters += "V"
        if (row["share_print_21d"] or 0) >= float(why.get("C_share_print_21d", 0.3)):
            letters += "C"
        row["why"] = letters or "-"
        support = set(spec.get("support_letters") or "RMQVC")
        if "T" in letters:
            row["kind"] = "PRICED_UP" if support & set(letters) else "PRICED_UP_PRICE_ONLY"
        elif "R" in letters and (row["xs_m1"] if row["xs_m1"] is not None else 1) <= 0:
            row["kind"] = "UNPRICED"
        top = g.sort_values("pred_28d", ascending=False, na_position="last")["symbol"].head(5).tolist()
        row["top_names"] = ", ".join(top)
        row["why_text"] = why_text(row)
        out.append(row)
    return out


def why_text(row: Mapping[str, Any]) -> str:
    """One sentence from the lane's numbers (no adjectives beyond the letters' rules)."""
    def pct(v: Any, sign: bool = True) -> str:
        v = _f(v)
        return "n/a" if v is None else (f"{v:+.1f}%" if sign else f"{v:.0f}%")

    bits = [f"month {pct(row.get('med_m1'))} vs the floor {pct(row.get('mkt_m1'))}"]
    if row.get("share_over50") is not None:
        bits.append(f"{pct(100 * row['share_over50'], False)} over the 50-day")
    letters = str(row.get("why") or "")
    if "R" in letters or row.get("kind") == "UNPRICED":
        bits.append(f"estimates {pct(row.get('med_eps_rev_3m'))} over 3 months (R)" if "R" in letters else f"estimates {pct(row.get('med_eps_rev_3m'))}")
    if "M" in letters:
        bits.append(f"model decile {row.get('med_dec_28d')} (M)")
    if "Q" in letters:
        bits.append(f"FCF margin {pct(row.get('med_fcf_margin'), False)}, operating margin {pct(row.get('med_opm'), False)} (Q)")
    if "V" in letters:
        bits.append(f"cheaper than its profile by {pct(row.get('med_peer_gap'))} (V)")
    if "C" in letters:
        bits.append(f"{pct(100 * (row.get('share_print_21d') or 0), False)} print within 21 days (C)")
    return f"{row.get('lane_label')}: " + "; ".join(bits) + f"; {row.get('n_names')} names."


def measured_lanes(pack: Path, recipe: Mapping[str, Any]) -> tuple[list[dict[str, Any]], dict[str, set[str]]]:
    spec = (recipe.get("lanes") or {}).get("measured") or {}
    path = pack / "lane_book" / "lane_book.duckdb"
    if not path.exists():
        return [], {}
    lanes = _query(path, f"""SELECT lane, label, xs_28, t_28, hit_28, p_up_28, p_dn_28, n_live, live_top FROM lanes
        WHERE side = 'long' AND split = {_q(spec.get('split') or 'all')} AND xs_28 >= {float(spec.get('min_xs_28', 1.0))}
          AND t_28 >= {float(spec.get('min_t_28', 1.0))} AND n_live >= {int(spec.get('min_live', 3))} ORDER BY xs_28 DESC""")
    names = _query(path, "SELECT * FROM names")
    rows, members = [], {}
    for _, r in lanes.iterrows():
        key = "lb_" + str(r["lane"])
        flag = f"l_{r['lane']}"
        on = names[flag].astype("float64").fillna(0) > 0 if flag in names.columns else None
        syms = set(names.loc[on, "symbol"].astype(str)) if on is not None else set()
        members[key] = syms
        rows.append({"lane_key": key, "lane_label": str(r["label"]), "kind": "MEASURED", "n_names": len(syms),
                     "xs_28": _f(r["xs_28"]), "t_28": _f(r["t_28"]), "hit_28": _f(r["hit_28"]), "p_up_28": _f(r["p_up_28"]),
                     "p_dn_28": _f(r["p_dn_28"]), "top_names": str(r["live_top"] or ""), "why": "L",
                     "why_text": (f"{r['label']}: lane book record {float(r['xs_28']):+.2f} pp over the median name at 28 days "
                                  f"(t {float(r['t_28']):.2f}, hit {float(r['hit_28']):.0f}%), {int(r['n_live'])} names live today.")})
    return rows, members


def _sql_members(wide: Any, where: str) -> set[str]:
    import duckdb

    con = duckdb.connect()
    try:
        con.register("wide", wide)
        return set(con.execute(f"SELECT symbol FROM wide WHERE {where}").fetchdf()["symbol"].astype(str))
    finally:
        con.close()


def parse_lane_arg(text: str) -> dict[str, Any]:
    """'key|label|SQL on the wide table' (CLI --lane) -> a custom lane spec."""
    parts = [p.strip() for p in str(text).split("|", 2)]
    if len(parts) < 3 or not parts[0] or not parts[2]:
        raise ValueError(f"--lane wants 'key|label|where', got {text!r}")
    return {"key": slug(parts[0]), "label": parts[1] or parts[0], "where": parts[2]}


def discover_lanes(wide: Any, recipe: Mapping[str, Any], *, pack: Path, themes: Mapping[str, Any],
                   custom: Sequence[Mapping[str, Any]] = ()) -> tuple[list[dict[str, Any]], dict[str, set[str]], dict[str, Mapping[str, Any]]]:
    """(lanes, members per lane key, tab spec per key). Tab order: custom, segment, priced up, unpriced, measured."""
    spec = recipe.get("lanes") or {}
    ind_spec = spec.get("industry") or {}
    no_oil = bool((recipe.get("profile") or {}).get("no_oil"))
    lanes: list[dict[str, Any]] = []
    members: dict[str, set[str]] = {}
    tab_spec: dict[str, Mapping[str, Any]] = {}
    tabbed: list[str] = []
    absorb: set[str] = set()

    for c in custom:
        key = slug(c.get("key") or c.get("label") or "custom")
        if c.get("where"):
            syms = _sql_members(wide, str(c["where"]))
        else:
            ids = list(c.get("ids") or [])
            for th in c.get("themes") or ([c["theme"]] if c.get("theme") else []):
                inds, tids = theme_members([th], themes)
                ids += list(wide.loc[wide["ind"].isin(inds) | wide["symbol"].map(ticker).isin(tids), "symbol"])
            want = {ticker(i) for i in ids} | {str(i) for i in ids if ":" in str(i)}
            syms = set(wide.loc[wide["symbol"].isin(want) | wide["symbol"].map(ticker).isin(want), "symbol"].astype(str))
        members[key] = syms
        lanes.append({"lane_key": key, "lane_label": str(c.get("label") or key), "kind": "CUSTOM", "n_names": len(syms),
                      "why": "-", "why_text": str(c.get("why") or c.get("label") or key) + f": {len(syms)} names (custom lane).",
                      "top_names": ", ".join(wide[wide["symbol"].isin(syms)].sort_values("pred_28d", ascending=False)["symbol"].head(5))})
        tab_spec[key] = {"top": int(c.get("top") or ind_spec.get("members_top") or 12), "filter": str(c.get("filter") or "basic")}
        tabbed.append(key)

    for s in spec.get("segment_lanes") or []:
        key = str(s["key"])
        syms = _sql_members(wide, str(s["where"]))
        members[key] = syms
        g = wide[wide["symbol"].isin(syms)]
        lanes.append({"lane_key": key, "lane_label": str(s["label"]), "kind": "SEGMENT", "n_names": len(syms),
                      "med_m1": _med(g["m1"]), "share_over50": _share(g["vs50"] > 0, g["vs50"]),
                      "med_eps_rev_3m": _med(g["eps_rev_3m"]), "med_dec_28d": _med(g["dec_28d"]), "why": "-",
                      "top_names": ", ".join(g.sort_values("pred_28d", ascending=False)["symbol"].head(5)),
                      "why_text": f"{s['label']}: {len(syms)} names; month {(_med(g['m1']) or 0):+.1f}% median, "
                                  f"{100 * (_share(g['vs50'] > 0, g['vs50']) or 0):.0f}% over the 50-day (default segment lane)."})
        tab_spec[key] = s
        tabbed.append(key)
        if s.get("absorbs"):
            absorb.add(key)

    ind_rows = industry_lanes(wide, recipe)
    for r in ind_rows:
        members[r["lane_key"]] = set(wide.loc[wide["ind"] == r["ind"], "symbol"].astype(str))

    seg_keys = {str(s["key"]) for s in spec.get("segment_lanes") or []}

    def overlapped(key: str) -> str | None:
        """A dynamic lane mostly inside an absorbing segment (AI) or an earlier dynamic / custom tab adds no tab of its own."""
        mine = members.get(key) or set()
        for other in tabbed:
            if other in seg_keys and other not in absorb:
                continue
            theirs = members.get(other) or set()
            if mine and len(mine & theirs) / len(mine) >= float(ind_spec.get("overlap_skip", 0.8)):
                return other
        return None

    def take(rows: list[dict[str, Any]], n: int, order: str, kind: str) -> None:
        got = 0
        for r in sorted([x for x in rows if x.get("kind") == kind], key=lambda x: -(_f(x.get(order)) if _f(x.get(order)) is not None else -1e9)):
            if got >= n:
                break
            if no_oil and r.get("oil"):
                r["note"] = "oil-linked: listed, no tab (profile no_oil)"
                continue
            inside = overlapped(r["lane_key"])
            if inside:
                r["note"] = f"inside the {inside} tab"
                continue
            tabbed.append(r["lane_key"])
            tab_spec[r["lane_key"]] = {"top": int(ind_spec.get("members_top") or 12)}
            got += 1

    # Tab order: what the market prices up (tape with support), then the measured lanes live today, then fundamentals ahead of price.
    take(ind_rows, int(ind_spec.get("top_priced_up") or 3), "xs_m1", "PRICED_UP")
    m_rows, m_members = measured_lanes(pack, recipe)
    members.update(m_members)
    floor = float((recipe.get("universe") or {}).get("mcap_b_min") or 0)
    for r in m_rows:
        # The lane's names as this page sees them: on the floor, the profile's oil rule applied, by the 28-day forecast.
        g = wide[wide["symbol"].isin(m_members.get(r["lane_key"]) or set()) & (wide["mcap_b"].fillna(0) >= floor)]
        if no_oil:
            g = g[g["oil"].fillna(0) <= 0]
        r["top_names"] = ", ".join(g.sort_values("pred_28d", ascending=False, na_position="last")["symbol"].head(5))
    ms = spec.get("measured") or {}
    got = 0
    for r in m_rows:
        if got >= int(ms.get("top") or 2):
            break
        tabbed.append(r["lane_key"])
        tab_spec[r["lane_key"]] = {"top": int(ms.get("members_top") or 12)}
        got += 1
    take(ind_rows, int(ind_spec.get("top_unpriced") or 2), "med_eps_rev_3m", "UNPRICED")
    lanes += ind_rows + m_rows

    max_tabs = int(spec.get("max_tabs") or 7)
    tabbed = tabbed[:max_tabs]
    order = {k: i + 1 for i, k in enumerate(tabbed)}
    rest = len(order)
    for r in lanes:
        r["tab"] = r["lane_key"] in order
        if r["tab"]:
            r["lane_no"] = order[r["lane_key"]]
        else:
            rest += 1
            r["lane_no"] = rest
        r.setdefault("note", "")
    lanes.sort(key=lambda r: r["lane_no"])
    return lanes, members, {k: tab_spec[k] for k in tabbed}


def lane_tags(symbols: Iterable[str], members: Mapping[str, set[str]], keys: Sequence[str]) -> dict[str, str]:
    """symbol -> '[key1] [key2]' for the lanes it sits in (lane order). Brackets keep a grid filter '[ai]' from matching 'retail'."""
    out = {}
    for s in symbols:
        out[s] = " ".join(f"[{k}]" for k in keys if s in (members.get(k) or set()))
    return out


def lane_screens(lanes: Sequence[Mapping[str, Any]], *, per_kind: int = 4) -> list[dict[str, Any]]:
    """Screens for the page grids (canvas_page `screens_from`): every tabbed lane, then the next `per_kind` of each dynamic kind."""
    out, seen_kind = [], {}
    kind_word = {"SEGMENT": "segment", "CUSTOM": "custom", "PRICED_UP": "priced up", "UNPRICED": "unpriced", "MEASURED": "measured",
                 "PRICED_UP_PRICE_ONLY": "price only"}
    for r in sorted(lanes, key=lambda x: x.get("lane_no") or 999):
        kind = str(r.get("kind") or "")
        if not r.get("tab"):
            if kind not in ("PRICED_UP", "UNPRICED", "MEASURED") or seen_kind.get(kind, 0) >= per_kind:
                continue
            seen_kind[kind] = seen_kind.get(kind, 0) + 1
        out.append({"label": f"{r['lane_label']} ({kind_word.get(kind, kind.lower())})", "group": "Lane", "filter_col": "lanes",
                    "filter_val": f"[{r['lane_key']}]", "explain": str(r.get("why_text") or "")})
    return out


# --- focus set -------------------------------------------------------------------------------------------------


def _ndet(det: Any) -> int:
    d = str(det or "").replace("?", "")
    return 0 if d in ("", "-", "None", "nan") else len(d)


def judgment_kills(judgment: Mapping[str, Any] | None) -> dict[str, float]:
    """Kill per held / named line from the judgment: a course's `Kill` field, else 'Kill 123.4' in its Reason."""
    out: dict[str, float] = {}
    for sym, c in ((judgment or {}).get("courses") or {}).items():
        k = _f(c.get("Kill"))
        if k is None:
            m = _KILL.search(str(c.get("Reason") or ""))
            k = _f(m.group(1)) if m else None
        if k:
            out[str(sym)] = k
    return out


def focus_set(wide: Any, lanes: Sequence[Mapping[str, Any]], members: Mapping[str, set[str]], tab_spec: Mapping[str, Mapping[str, Any]],
              recipe: Mapping[str, Any], *, judgment: Mapping[str, Any] | None = None, ids: Sequence[str] = (),
              themes: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    spec = recipe.get("focus_set") or {}
    prof = recipe.get("profile") or {}
    exch = set((recipe.get("universe") or {}).get("exchanges") or ["NASDAQ", "NYSE", "AMEX"])
    rows = {str(r["symbol"]): r for r in wide.to_dict("records")}
    no_oil = bool(prof.get("no_oil"))
    drug = set(prof.get("short_exclude_industries") or [])
    miners = set(prof.get("miner_industries") or [])
    out: dict[str, dict[str, Any]] = {}

    def add(sym: str, role: str, rule: str, lane: str = "") -> None:
        r = rows.get(sym)
        if not r or sym in out:
            return
        out[sym] = {"symbol": sym, "seg": r.get("seg"), "role": role, "lane": lane, "rule": rule}

    def oil_ok(r: Mapping[str, Any]) -> bool:
        return not (no_oil and (_f(r.get("oil")) or 0) > 0)

    lg = spec.get("long") or {}

    def long_ok(r: Mapping[str, Any]) -> bool:
        lens = _txt(r.get("lens"))
        n = _f(r.get("n_lens")) or 0
        return ((_f(r.get("mcap_b")) or 0) >= float(lg.get("mcap_b_min", 5)) and r.get("warn_level") != "WARN_STRONG"
                and _ndet(r.get("det")) <= int(lg.get("max_det", 1)) and not _txt(r.get("avoid")).strip() and oil_ok(r)
                and (_f(r.get("pt_up")) or 0) >= float(lg.get("min_pt_up", 15))
                and (("Q" in lens and n >= float(lg.get("min_lens_with_q", 4))) or r.get("qv_lane") in set(lg.get("qv_lanes") or [])
                     or ((_f(r.get("dec_28d")) or 0) >= float(lg.get("min_dec_alt", 9)) and n >= float(lg.get("min_lens_alt", 4)))))

    for sym, r in rows.items():
        if (_f(r.get("book_usd")) or 0) > 0 and sym.split(":")[0] in exch:
            add(sym, "book", "held line")
    skip = {s.upper() for s in spec.get("plan_courses_skip") or ["PASS"]}
    for sym, c in ((judgment or {}).get("courses") or {}).items():
        course = str(c.get("Course") or "").strip()
        if not course or course.split()[0].upper() in skip or str(sym).split(":")[0] not in exch:
            continue
        add(str(sym), "short" if course.upper().startswith("SHORT") else "plan", f"judgment course: {course}")
    for want in list(((judgment or {}).get("pages") or {}).get("focus_book", {}).get("ids") or []) + list(ids):
        sym = want if want in rows else next((s for s in rows if ticker(s) == ticker(want)), None)
        if sym:
            add(sym, "plan", "named for the focus book")

    cat = spec.get("catalyst") or {}
    cands = [r for r in rows.values() if _f(r.get("earn_days")) is not None and 0 <= _f(r.get("earn_days")) <= float(cat.get("days", 14))
             and (_f(r.get("mcap_b")) or 0) >= float(cat.get("mcap_b_min", 5)) and oil_ok(r) and r.get("warn_level") != "WARN_STRONG"
             and _ndet(r.get("det")) <= int(cat.get("max_det", 1))]
    cands.sort(key=lambda r: -(_f(r.get("pred_28d")) if _f(r.get("pred_28d")) is not None else -99))
    for r in cands[: int(cat.get("top", 30))]:
        add(str(r["symbol"]), "catalyst", f"prints in {int(_f(r.get('earn_days')))} days ({r.get('earn_date') or ''}): top {cat.get('top', 30)} reporters by the 28-day forecast")

    bs = spec.get("basic") or {}

    def basic_ok(r: Mapping[str, Any]) -> bool:
        return ((_f(r.get("mcap_b")) or 0) >= float(bs.get("mcap_b_min", 5)) and r.get("warn_level") != "WARN_STRONG"
                and _ndet(r.get("det")) <= int(bs.get("max_det", 1)) and not _txt(r.get("avoid")).strip() and oil_ok(r))

    label = {str(l["lane_key"]): str(l["lane_label"]) for l in lanes}
    kind = {str(l["lane_key"]): str(l.get("kind") or "") for l in lanes}
    by_tick = {ticker(s): s for s in rows}
    # Narrow lanes first (custom, the day's industries, the measured lanes), the broad segments after: each lane keeps its own names.
    order = sorted(tab_spec, key=lambda k: kind.get(k) == "SEGMENT")
    for key in order:
        ts = tab_spec[key]
        for core in list(ts.get("core_ids") or []) + [i for th in ts.get("core_themes") or [] for i in (themes or {}).get(th, {}).get("ids") or []]:
            sym = core if core in rows else by_tick.get(ticker(core))
            if sym and sym.split(":")[0] in exch:
                add(sym, "long", f"lane {label.get(key, key)}: core name kept in", key)
        n = int(ts.get("top") or 12)
        flt = str(ts.get("filter") or ("quality" if kind.get(key) == "SEGMENT" else "basic"))
        ok = long_ok if flt == "quality" else basic_ok
        cap, mcap = ts.get("industry_cap"), ts.get("miner_cap")
        cand = sorted((rows[s] for s in members.get(key) or () if s in rows and ok(rows[s])),
                      key=lambda r: -(_f(r.get("pred_28d")) if _f(r.get("pred_28d")) is not None else -99))
        taken, per_ind, n_min = 0, {}, 0
        for r in cand:
            if taken >= n:
                break
            if cap and per_ind.get(r.get("ind"), 0) >= int(cap):
                continue
            if mcap and r.get("ind") in miners and n_min >= int(mcap):
                continue
            per_ind[r.get("ind")] = per_ind.get(r.get("ind"), 0) + 1
            n_min += r.get("ind") in miners
            add(str(r["symbol"]), "long", f"lane {label.get(key, key)}: top {n} {flt} names by the 28-day forecast", key)
            taken += 1

    sh = spec.get("shorts") or {}
    held = lambda r: (_f(r.get("book_usd")) or 0) > 0  # noqa: E731
    a = sh.get("stretch_cut") or {}
    c1 = [r for r in rows.values() if "S" in _txt(r.get("stretch")) and "E" in _txt(r.get("stretch"))
          and (_f(r.get("mcap_b")) or 0) >= float(a.get("mcap_b_min", 3)) and not held(r) and r.get("ind") not in drug]
    c1.sort(key=lambda r: (-(1 if "A" in _txt(r.get("stretch")) else 0), -(_f(r.get("vs50")) or -99)))
    for r in c1[: int(a.get("top", 30))]:
        add(str(r["symbol"]), "short", "stretched + estimates cut (S+E)" + (" + above the street (A)" if "A" in _txt(r.get("stretch")) else ""))
    b = sh.get("rich_above_street") or {}
    c2 = [r for r in rows.values() if any(ch in _txt(r.get("stretch")) for ch in "SH") and "X" in _txt(r.get("stretch"))
          and "A" in _txt(r.get("stretch")) and (_f(r.get("mcap_b")) or 0) >= float(b.get("mcap_b_min", 3)) and not held(r)
          and r.get("ind") not in drug and oil_ok(r)]
    c2.sort(key=lambda r: (-(_f(r.get("n_stretch")) or 0), _f(r.get("pred_28d")) or 0))
    for r in c2[: int(b.get("top", 25))]:
        add(str(r["symbol"]), "short", "stretched or at the high, rich to peers, above the street ((S or H) + X + A)")
    c = sh.get("structural") or {}
    c3 = [r for r in rows.values() if r.get("qv_lane") == "SHORT_BOTTOM_3" and (_f(r.get("mcap_b")) or 0) >= float(c.get("mcap_b_min", 5))
          and (_f(r.get("dec_28d")) or 10) <= float(c.get("max_dec", 3)) and not held(r) and r.get("ind") not in drug]
    c3.sort(key=lambda r: _f(r.get("pred_28d")) or 0)
    for r in c3[: int(c.get("top", 10))]:
        add(str(r["symbol"]), "short", "structural: bottom quintile on all three quality-value reads, model decile 3 or lower")
    return list(out.values())


# --- tickets ---------------------------------------------------------------------------------------------------


def make_tickets(fset: Sequence[Mapping[str, Any]], wide: Any, levels: Mapping[str, Mapping[str, Any]],
                 swing: Mapping[str, Mapping[str, Any]], recipe: Mapping[str, Any], *, kills: Mapping[str, float],
                 tape: Mapping[str, Mapping[str, Any]] | None = None) -> list[dict[str, Any]]:
    """House legs (mark / band to T1 and street, held lines to T1 / street at their kill) and swing legs per focus name."""
    t = recipe.get("tickets") or {}
    size = float(t.get("size_usd") or 2500)
    up, dn = float(t.get("swing_target_pct", 10)) / 100, float(t.get("swing_stop_pct", 7)) / 100
    s_lo, s_hi = [float(x) / 100 for x in (t.get("support_window_pct") or [2, 15])]
    h_lo, h_hi = [float(x) / 100 for x in (t.get("short_high_window_pct") or [2, 12])]
    gap50 = float(t.get("short_50d_min_gap_pct", 3)) / 100
    stop10 = float(t.get("short_stop_pct", 10)) / 100
    ai = set((recipe.get("segments") or {}).get("ai") or [])
    wd = {str(r["symbol"]): r for r in wide.to_dict("records")}
    tape = tape or {}
    out: list[dict[str, Any]] = []

    def mark_of(s: str) -> float | None:
        tp = tape.get(s) or {}
        pre = _f(tp.get("pre_px"))
        if str(tp.get("us_phase") or "").lower().startswith("pre") and pre and pre > 0:
            return pre
        return _f(tp.get("close")) or _f((levels.get(s) or {}).get("close")) or _f((wd.get(s) or {}).get("close"))

    def leg(s: str, label: str, kind: str, side: str, sz: float, m: float, target: float, kill: float, seg: Any, limit: Any = "") -> None:
        out.append({"symbol": s, "label": label, "kind": kind, "side": side, "size_usd": round(sz), "mark": round(m, 4),
                    "limit": limit, "target": round(target, 4), "kill": round(kill, 4), "cluster": "ai" if seg in ai else ""})

    for r in fset:
        s, seg, role = r["symbol"], r.get("seg"), r.get("role")
        m = mark_of(s)
        if not m:
            continue
        L, W = levels.get(s) or {}, swing.get(s) or {}
        t1, st, bk, bh = _f(L.get("first_target")), _f(L.get("street_px")), _f(L.get("bounce_kill")), _f(L.get("bounce_high"))
        sma20, sma50, hi4 = _f(W.get("sma20")), _f(W.get("sma50")), _f(W.get("high_4w"))
        if role == "short":
            leg(s, "short swing at the mark", "swing", "short", size, m, m * (1 - up), m * (1 + dn), seg)
            if hi4 and m * (1 + h_lo) <= hi4 <= m * (1 + h_hi):
                leg(s, "short at the 4-week high", "swing", "short", size, m, hi4 * (1 - up), hi4 * (1 + dn), seg, round(hi4, 4))
            if sma50 and sma50 < m * (1 - gap50):
                leg(s, "short to the 50-day (+10% stop)", "short", "short", size, m, sma50, m * (1 + stop10), seg)
            continue
        book = _f((wd.get(s) or {}).get("book_usd")) or 0
        kill = kills.get(s) or bk
        if book > 0 and kill and kill < m:
            if t1 and t1 > m * 1.01:
                leg(s, "hold to T1", "held", "long", book, m, t1, kill, seg)
            if st and st > m * 1.01:
                leg(s, "hold to street", "held", "long", book, m, st, kill, seg)
        if bk and bk < m:
            if t1 and t1 > m * 1.01:
                leg(s, "mark to T1", "long", "long", size, m, t1, bk, seg)
                if bh and bk < bh < m * 0.995:
                    leg(s, "band to T1", "long", "long", size, m, t1, bk, seg, round(bh, 4))
            if st and st > m * 1.01:
                leg(s, "mark to street", "long", "long", size, m, st, bk, seg)
        leg(s, "swing +10% at the mark", "swing", "long", size, m, m * (1 + up), m * (1 - dn), seg)
        sup = [x for x in (sma20, bh, sma50) if x and m * (1 - s_hi) <= x <= m * (1 - s_lo)]
        if sup:
            lvl = max(sup)
            leg(s, "swing +10% at support", "swing", "long", size, m, lvl * (1 + up), lvl * (1 - dn), seg, round(lvl, 4))
        # Right-tail legs (recipe tickets.tail_legs): the odds of a large move before a wider stop, at the mark or resting at support.
        for tl in t.get("tail_legs") or []:
            tgt, stp = float(tl.get("target_pct", 20)) / 100, float(tl.get("stop_pct", 12)) / 100
            if str(tl.get("at") or "mark") == "support":
                if sup:
                    lvl = max(sup)
                    leg(s, str(tl["label"]), "tail", "long", size, m, lvl * (1 + tgt), lvl * (1 - stp), seg, round(lvl, 4))
            else:
                leg(s, str(tl["label"]), "tail", "long", size, m, m * (1 + tgt), m * (1 - stp), seg)
    return out


# --- view and plan (SQL over registered frames) ----------------------------------------------------------------


def _odds_pivot(frames: Mapping[str, Any]) -> str:
    cols = []
    for name, spec in frames.items():
        if name.startswith("_"):
            continue
        cell, h = spec
        cols.append(f"max(ev_cash_usd) FILTER (WHERE h = {int(h)} AND cell = {_q(cell)}) AS {name}")
    return "SELECT symbol, label, " + ", ".join(cols) + " FROM odds GROUP BY symbol, label"


VIEW_SQL = """WITH op AS ({PIVOT}),
tk AS (SELECT t.*, op.* EXCLUDE (symbol, label) FROM tickets t LEFT JOIN op USING (symbol, label)),
x AS (
  SELECT fs.symbol, fs.seg, fs.role, fs.lane, fs.rule, w.lanes, w.ind, w.mcap_b, w.book_usd, w.lens, w.n_lens, w.stretch, w.qv_lane, w.dec_28d,
    w.pred_28d, w.peer_gap_pct, w.pt_up, w.eps_rev_3m, w.fcf_margin, w.warn_level, w.det, w.earn_date, w.earn_days,
    w."close", w.day, w.since_prev_pct, w.since_low_pct, w.m1, w.rsi, w.vs50, w.vs200, w.band_state, round(w.atrp_now, 2) AS atrp,
    lv.bounce_low, lv.bounce_high, lv.bounce_kill, sw.sma20, sw.sma50, sw.sma200, sw.low_4w, sw.close_low_day,
    sw.high_4w, lv.first_target AS t1, round(w."close" * (1 + w.to_hi52_pct / 100), 2) AS hi52, round(w.street_px, 2) AS street_px,
    sw.own_p_up10_14d, sw.own_p_dn10_14d, sw.swings_up10_since, sw.swings_dn10_since, sw.max_rally10_since, sw.last_up10_day,
    (fs.role = 'short') AS is_short
  FROM fs LEFT JOIN wide w USING (symbol) LEFT JOIN sw USING (symbol) LEFT JOIN lv USING (symbol)
)
SELECT x.* EXCLUDE (is_short),
  CASE
    WHEN x.is_short AND x.stretch LIKE '%S%' THEN 'SHORT_ZONE'
    WHEN x.is_short THEN 'SHORT_RALLY'
    WHEN x.rsi >= 70 OR x.vs50 >= 20 THEN 'WAIT_PULLBACK'
    WHEN x.vs50 > 0 AND (x."close" BETWEEN x.bounce_low AND x.bounce_high * 1.01 OR x."close" <= x.sma20 * 1.02) THEN 'BUY_ZONE'
    WHEN x.vs50 > 0 THEN 'BUY_AT_SUPPORT'
    WHEN x.vs200 > 0 THEN 'BASE_200'
    ELSE 'RECLAIM_50'
  END AS play,
  round(ss.fill_px, 2) AS entry_lvl, round(100 * (ss.fill_px / x."close" - 1), 1) AS lvl_from_mark_pct,
  round(sm.target, 2) AS swing_tgt, round(sm.kill, 2) AS swing_stop,
  sm.p_win_28 AS sm_p_win_28, sm.p_loss_28 AS sm_p_loss_28, round(sm.ev28) AS sm_ev28, round(sm.ev28_recent) AS sm_ev28_recent,
  round(sm.ev28_pre) AS sm_ev28_pre, round(sm.ev28_post) AS sm_ev28_post,
  CASE WHEN sm.ev28_pre > 0 AND sm.ev28_post < 0 THEN round(100.0 * -sm.ev28_post / (sm.ev28_pre - sm.ev28_post)) END AS sm_p_need,
  sm.days_win_med_28 AS sm_days_win,
  ss.p_fill_28 AS ss_p_fill_28, ss.p_win_28 AS ss_p_win_28, ss.p_loss_28 AS ss_p_loss_28, round(ss.ev28) AS ss_ev28,
  round(ss.ev28_post) AS ss_ev28_post, round(ss.missed_usd_28) AS ss_missed_28,
  round(t1.ev28) AS t1_ev28, round(t1.ev28_pre) AS t1_ev28_pre, round(t1.ev28_post) AS t1_ev28_post,
  CASE WHEN t1.ev28_pre > 0 AND t1.ev28_post < 0 THEN round(100.0 * -t1.ev28_post / (t1.ev28_pre - t1.ev28_post)) END AS t1_p_need,
  round(st.ev56) AS st_ev56, round(st.ev56_post) AS st_ev56_post,
  round(tl.target, 2) AS tail_tgt, round(tl.kill, 2) AS tail_stop, tl.p_win_28 AS tail_p_win_28, tl.p_loss_28 AS tail_p_loss_28,
  round(tl.ev28) AS tail_ev28, round(tl.ev56) AS tail_ev56
FROM x
LEFT JOIN tk sm ON sm.symbol = x.symbol AND sm.label = CASE WHEN x.is_short THEN 'short swing at the mark' ELSE 'swing +10% at the mark' END
LEFT JOIN tk ss ON ss.symbol = x.symbol AND ss.label = CASE WHEN x.is_short THEN 'short at the 4-week high' ELSE 'swing +10% at support' END
LEFT JOIN tk t1 ON t1.symbol = x.symbol AND t1.label = CASE WHEN x.is_short THEN 'short to the 50-day (+10% stop)' ELSE 'mark to T1' END
LEFT JOIN tk st ON st.symbol = x.symbol AND st.label = 'mark to street'
LEFT JOIN tk tl ON tl.symbol = x.symbol AND tl.label = {TAIL} AND NOT x.is_short"""

PLAN_SQL = """WITH op AS ({PIVOT})
SELECT p.ord AS "#", p.symbol, p.course AS "Course", p.entry AS "Entry", round(t.mark, 2) AS mark, round(t.fill_px, 2) AS fill_px,
  round(t.kill, 2) AS kill, round(t.target, 2) AS target, round(s.target, 2) AS street_tgt, p.plan_usd AS size_usd,
  t.p_fill_28, t.p_win_28, t.p_loss_28, round(t.win_usd_28 * p.plan_usd / t.size_usd) AS win_usd_28,
  round(t.loss_usd_28 * p.plan_usd / t.size_usd) AS loss_usd_28,
  round(n.ev28 * p.plan_usd / t.size_usd) AS ev28, round(n.ev28_recent * p.plan_usd / t.size_usd) AS ev28_recent,
  round(n.ev28_pre * p.plan_usd / t.size_usd) AS ev28_pre, round(n.ev28_post * p.plan_usd / t.size_usd) AS ev28_post,
  round(f.ev56 * p.plan_usd / s.size_usd) AS st_ev56, round(f.ev56_post * p.plan_usd / s.size_usd) AS st_ev56_post,
  p.reason AS "Reason", p.grp AS grp
FROM plan_in p
LEFT JOIN tickets t ON t.symbol = p.symbol AND t.label = p.near
LEFT JOIN op n ON n.symbol = p.symbol AND n.label = p.near
LEFT JOIN tickets s ON s.symbol = p.symbol AND s.label = p.far
LEFT JOIN op f ON f.symbol = p.symbol AND f.label = p.far
ORDER BY p.ord"""


def _frame(rows: Sequence[Mapping[str, Any]], cols: Sequence[str] = ()) -> Any:
    import pandas as pd

    df = pd.DataFrame(list(rows))
    for c in cols:
        if c not in df.columns:
            df[c] = None
    return df


def build_view(fset: Any, wide: Any, swing: Any, levels: Any, tickets: Any, odds: Any, recipe: Mapping[str, Any]) -> Any:
    import duckdb

    con = duckdb.connect()
    try:
        for name, df in (("fs", fset), ("wide", wide), ("sw", swing), ("lv", levels), ("tickets", tickets), ("odds", odds)):
            con.register(name, df)
        tails = [str(t.get("label")) for t in (recipe.get("tickets") or {}).get("tail_legs") or [] if t.get("label")]
        sql = VIEW_SQL.replace("{PIVOT}", _odds_pivot(recipe.get("odds_frames") or {})).replace("{TAIL}", _q(tails[0]) if tails else "NULL")
        return con.execute(sql).fetchdf()
    finally:
        con.close()


def plan_input(judgment: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """pages.focus_book.blocks.plan_rows.rows: [ord, symbol, near label, far label, course, size, entry, group, reason]."""
    rows = ((((judgment or {}).get("pages") or {}).get("focus_book") or {}).get("blocks") or {}).get("plan_rows") or {}
    out = []
    for r in rows.get("rows") or []:
        if len(r) < 9:
            continue
        o, s, a, b, c, u, e, g, why = r[:9]
        out.append({"ord": _f(o), "symbol": str(s), "near": str(a or ""), "far": str(b or ""), "course": str(c or ""),
                    "plan_usd": _f(u), "entry": str(e or ""), "grp": str(g or ""), "reason": str(why or "")})
    return out


def build_plan(plan_rows: Sequence[Mapping[str, Any]], tickets: Any, odds: Any, recipe: Mapping[str, Any]) -> Any:
    import duckdb

    if not plan_rows:
        return _frame([], ["#", "symbol", "Course", "Entry", "grp"])
    con = duckdb.connect()
    try:
        con.register("plan_in", _frame(plan_rows))
        con.register("tickets", tickets)
        con.register("odds", odds)
        return con.execute(PLAN_SQL.replace("{PIVOT}", _odds_pivot(recipe.get("odds_frames") or {}))).fetchdf()
    finally:
        con.close()


# --- pipeline --------------------------------------------------------------------------------------------------


def _read_tables(out_dir: Path, names: Iterable[str]) -> dict[str, Any]:
    import duckdb

    db = out_dir / "focus_book.duckdb"
    if not db.exists():
        return {}
    con = duckdb.connect(str(db), read_only=True)
    try:
        have = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
        return {n: con.execute(f'SELECT * FROM "{n}"').fetchdf() for n in names if n in have}
    finally:
        con.close()


def _rows_by_symbol(df: Any) -> dict[str, dict[str, Any]]:
    if df is None or not len(df) or "symbol" not in df.columns:
        return {}
    return {str(r["symbol"]): r for r in df.to_dict("records")}


def day_of_pack(pack: Path) -> str:
    m = re.search(r"briefing_pack_(\d{8})", pack.name)
    return m.group(1) if m else date.today().strftime("%Y%m%d")


def build_focus_book(pack_dir: str | Path, *, recipe: Mapping[str, Any] | None = None, judgment_path: str | Path | None = None,
                     ids: Sequence[str] = (), custom_lanes: Sequence[Mapping[str, Any]] = (), store: str | Path | None = None,
                     steps: Sequence[str] = STEPS, out_dir: str | Path | None = None, log: Any = None) -> dict[str, Any]:
    """Run the steps; tables not rebuilt are read back from ``out_dir`` (default PACK/focus_book)."""
    import pandas as pd

    from generic_utils.name_levels import load_themes, run_name_levels
    from generic_utils.panel_store import load_store_recipe
    from generic_utils.ticket_odds import build_ticket_odds, load_recipe as load_odds_recipe

    say = log or (lambda *_: None)
    pack = _abs(pack_dir)
    recipe = dict(recipe or load_recipe())
    out = _abs(out_dir) if out_dir else pack / "focus_book"
    out.mkdir(parents=True, exist_ok=True)
    themes = load_themes()
    day = day_of_pack(pack)
    day_iso = f"{day[:4]}-{day[4:6]}-{day[6:]}"
    jpath = _abs(judgment_path) if judgment_path else REPO_ROOT / "logs" / "canvases" / day / "judgment.json"
    judgment = json.loads(jpath.read_text(encoding="utf-8")) if jpath.exists() else None
    custom = list(custom_lanes) + list((((judgment or {}).get("pages") or {}).get("focus_book") or {}).get("lanes") or [])
    store_path = _abs(store or load_store_recipe().get("path") or "")
    steps = [s for s in STEPS if s in set(steps)]
    t: dict[str, Any] = {k: v for k, v in _read_tables(out, TABLES + ("odds",)).items()}
    spec: dict[str, Any] = {"pack": pack.as_posix(), "day": day, "judgment": jpath.as_posix() if judgment else None, "steps": steps}
    mapping = store_mapping(recipe, themes, store_path, day_iso) if "data" in steps else dict(json.loads((out / "spec.json").read_text(encoding="utf-8")).get("mapping") or {}) if (out / "spec.json").exists() else {}
    spec["mapping"] = {k: v for k, v in mapping.items() if k in ("REGIME_SPLIT", "SWING_FROM", "OWN_FROM", "LOW_DAY", "DAY_ISO", "STORE_LAST")}

    if "data" in steps:
        for name in ("swing_lab", "swing_names", "progression_panel", "qv_live", "short_lab"):
            say(f"store scan {name}")
            t[name] = _query(store_path, sql_text(name, mapping))
        jp = pd.DataFrame()
        if JOURNAL_DB.exists():
            say("journal_prev")
            jp = _query(JOURNAL_DB, sql_text("journal_prev", mapping))
        say("wide")
        t["wide"] = build_wide(pack, recipe, themes, {"pp": t.get("progression_panel"), "jp": jp, "qv": t.get("qv_live")})
    if t.get("wide") is None:
        raise SystemExit(f"{out}/focus_book.duckdb has no wide table: run with the data step first")
    wide = t["wide"]

    if "lanes" in steps or "set" in steps or "data" in steps:
        say("lanes")
        lanes, members, tab_spec = discover_lanes(wide, recipe, pack=pack, themes=themes, custom=custom)
        keys = [l["lane_key"] for l in lanes]
        tags = lane_tags(wide["symbol"].astype(str), members, keys)
        wide = wide.copy()
        wide["lanes"] = wide["symbol"].astype(str).map(tags).fillna("")
        t["wide"] = wide
        t["lanes"] = _frame(lanes)
        t["screens"] = _frame(lane_screens(lanes, per_kind=int((recipe.get("lanes") or {}).get("screens_per_kind") or 4)),
                              ["label", "group", "filter_col", "filter_val", "explain"])
        say("set")
        t["set"] = _frame(focus_set(wide, lanes, members, tab_spec, recipe, judgment=judgment, ids=ids, themes=themes),
                          ["symbol", "seg", "role", "lane", "rule"])
    fset = t.get("set")
    if fset is None or not len(fset):
        raise SystemExit("focus set is empty: run the data / set steps")

    lv_dir = out / "levels"
    if "levels" in steps:
        say(f"name-levels on {len(fset)} names")
        run_name_levels(pack, list(fset["symbol"].astype(str)), lv_dir, source_note=f"focus-book levels on {pack.name}")
    sb = lv_dir / "safety_band" / "safety_band.csv"
    levels = pd.read_csv(sb) if sb.exists() else _frame([], ["symbol", "bounce_low", "bounce_high", "bounce_kill", "first_target", "street_px", "close"])

    if "odds" in steps:
        tape_csv = pack / "movers" / "us2b_tape.csv"
        tape = _rows_by_symbol(pd.read_csv(tape_csv, low_memory=False)) if tape_csv.exists() else {}
        tix = make_tickets(fset.to_dict("records"), wide, _rows_by_symbol(levels), _rows_by_symbol(t.get("swing_names")), recipe,
                           kills=judgment_kills(judgment), tape=tape)
        say(f"ticket-odds on {len(tix)} tickets")
        payload = build_ticket_odds(tix, recipe=load_odds_recipe(), store=store_path, source=f"focus_book {pack.name}")
        t["tickets"] = _frame(payload["tickets"])
        t["odds"] = _frame(payload["odds"])
        spec["odds"] = {k: payload["spec"].get(k) for k in ("first_day", "last_day", "starts", "primary_cell", "check_cell", "missing")}
    tickets = t.get("tickets") if t.get("tickets") is not None else _frame([], TICKET_COLS)
    odds = t.get("odds") if t.get("odds") is not None else _frame([], ["symbol", "label", "h", "cell", "ev_cash_usd"])

    if {"view", "odds", "levels", "set", "data"} & set(steps):
        say("view")
        t["view"] = build_view(fset, wide, t.get("swing_names") if t.get("swing_names") is not None else _frame([], ["symbol"]),
                               levels, tickets, odds, recipe)
    say("plan")
    t["plan"] = build_plan(plan_input(judgment), tickets, odds, recipe)
    spec.update({"n_wide": int(len(wide)), "n_set": int(len(fset)), "n_tickets": int(len(tickets)),
                 "n_lanes": int(len(t["lanes"])) if t.get("lanes") is not None else 0,
                 "lane_tabs": [str(r["lane_label"]) for r in t["lanes"].to_dict("records") if r.get("tab")] if t.get("lanes") is not None else [],
                 "n_plan": int(len(t["plan"]))})
    return {"tables": t, "spec": spec, "out_dir": out}


def highlights(payload: Mapping[str, Any]) -> list[str]:
    t, spec = payload["tables"], payload["spec"]
    lines = [f"Focus book {spec['day']} (store to {spec['mapping'].get('STORE_LAST')}, washout day {spec['mapping'].get('LOW_DAY')}, "
             f"regime split {spec['mapping'].get('REGIME_SPLIT')}): {spec['n_wide']} names wide, {spec['n_set']} in the set, "
             f"{spec['n_tickets']} tickets, plan rows {spec['n_plan']}."]
    lanes = t.get("lanes")
    if lanes is not None and len(lanes):
        lines.append("Lane tabs (in order):")
        for r in lanes[lanes["tab"].fillna(False).astype(bool)].to_dict("records"):
            lines.append(f"  {int(r['lane_no'])}. [{r['kind']}] {r.get('why_text')} top: {_txt(r.get('top_names'))}")
        for kind in ("PRICED_UP", "UNPRICED", "PRICED_UP_PRICE_ONLY"):
            rest = lanes[(lanes["kind"] == kind) & ~lanes["tab"].fillna(False).astype(bool)].head(4)
            if len(rest):
                lines.append(f"Other {kind}: " + "; ".join(f"{r['lane_label']} ({r.get('why')}, xs_m1 {r.get('xs_m1')}{', ' + _txt(r.get('note')) if _txt(r.get('note')) else ''})"
                                                         for r in rest.to_dict("records")))
    view = t.get("view")
    if view is not None and len(view):
        lines.append("Plays: " + ", ".join(f"{k} {v}" for k, v in view["play"].value_counts().items()))
        lines.append("Roles: " + ", ".join(f"{k} {v}" for k, v in view["role"].value_counts().items()))
        best = view[view["role"] != "short"].sort_values("sm_ev28", ascending=False).head(8)
        lines.append("Swing at the mark, best same-vol $ over cash per $2.5k (28d): "
                     + ", ".join(f"{r['symbol']} {r['play']} {r['sm_ev28']}" for r in best.to_dict("records")))
    return lines


def clean_records(df: Any) -> list[dict[str, Any]]:
    """DataFrame -> records with NaN / NaT / pandas NA as None and 'nan' strings (an earlier read-back) as None."""
    import pandas as pd

    out = []
    for rec in df.to_dict("records"):
        row = {}
        for k, v in rec.items():
            if v is None or (isinstance(v, float) and v != v) or (v is pd.NaT) or (v is pd.NA) or (isinstance(v, str) and v == "nan"):
                row[k] = None
            elif hasattr(v, "item") and not isinstance(v, (str, bytes)):
                row[k] = v.item()  # numpy scalar -> Python
            else:
                row[k] = v
        out.append(row)
    return out


def write_focus_book(payload: Mapping[str, Any]) -> dict[str, Any]:
    from generic_utils.run_export import write_run_export

    out = Path(payload["out_dir"])
    spec = payload["spec"]
    tables = {k: clean_records(v) for k, v in payload["tables"].items() if k in TABLES + ("odds",) and v is not None}
    notes = [
        "wide: board names on the floor plus the Book; seg from recipe segments (first match); lens Q P V R T M C and stretch S H X A E W from "
        "recipe SQL; lanes = '|key|' tags of every lane the name sits in; progression deltas vs the previous store file, the washout day and a month back.",
        "lanes: SEGMENT (recipe), CUSTOM (CLI / judgment), PRICED_UP (industry month over the floor's with most names over the 50-day, plus a support "
        "letter R M Q V C), PRICED_UP_PRICE_ONLY (tape without support), UNPRICED (estimates up, month lagging), MEASURED (lane book record). "
        "tab = a lane tab on the page, lane_no its order. why letters are counted, never summed.",
        "set: role book / plan / catalyst / long (a tabbed lane's top quality names) / short, with the rule that brought each name in.",
        "view: levels, swing record and tickets' dollars over cash (ticket-odds frames) per focus name; play is a label from the levels.",
        "plan: the judgment's plan rows joined to their tickets, dollars scaled to the plan size. No ranking, no 0-100, no course.",
    ]
    exported = write_run_export(out, tool="generic_utils.focus_book", tables=tables, sources={"pack": spec["pack"], "judgment": spec["judgment"]},
                                notes=notes, extra={"spec": spec}, duckdb_name="focus_book.duckdb")
    (out / "spec.json").write_text(json.dumps(spec, indent=1, default=str), encoding="utf-8")
    (out / "highlights.log").write_text("\n".join(highlights(payload)) + "\n", encoding="utf-8")
    return exported


def focus_book_local_main() -> None:
    from generic_utils.brief_history import latest_pack_dir

    pack = latest_pack_dir(REPO_ROOT / "logs" / "tradingview_analysis" / "operator_briefing" / "runs")
    if pack is None:
        raise SystemExit("No briefing_pack_* folder found")
    payload = build_focus_book(pack, log=print)
    write_focus_book(payload)
    print("\n".join(highlights(payload)))


if __name__ == "__main__":
    focus_book_local_main()
