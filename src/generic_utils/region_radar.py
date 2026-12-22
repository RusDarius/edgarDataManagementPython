"""Region radar: every listed stock in the all-fields day files, read by region, market and region x industry.

One all-fields run (the snapshot) read per region and market, per region x industry and region x sector beside the same
US industry; the cells' path over the stored day files (a checkpoint every few files); the measured record of
region x industry leadership (cells cut into quantiles of one signal at each checkpoint, the next horizon's return over
the region); every name at the floor with the entry book's band and kill and its US listing when one exists; and a
coverage table of which project layer holds which region today.

What it does not do: no score, no 0-100, no order beyond one field per list, no cutoff beyond the recipe floors (market
cap, names per cell). Returns are TradingView's Perf fields and closes in the quote currency: the stored USD market cap
does not track the price outside the US (it is a size floor and a split guard only), so there is no FX in any number.
Not a buy list: a name still needs a course inside the Daily's one budget.
"""

from __future__ import annotations

import json
import math
import re
from datetime import date
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RECIPE = REPO_ROOT / "config" / "generic_utils" / "region_radar.json"
ALL_FIELDS_ROOT = REPO_ROOT / "logs" / "tradingview_analysis" / "trading_view_all_fields_data"
ENTRY_FIELDS = ("sma_role", "entry_low", "entry_high", "kill_px", "trim_px", "exit_target", "mark_vs_band",
                "kill_from_entry_pct", "target_from_entry_pct", "rr_at_band")
LEVELS = ("region", "market", "ind", "sector")
_STOP = {"the", "co", "company", "corp", "corporation", "inc", "incorporated", "ltd", "limited", "plc", "sa", "se", "ag", "nv",
         "as", "asa", "ab", "publ", "spa", "oyj", "holding", "holdings", "group", "class", "adr", "ads", "sponsored", "de",
         "cv", "sab", "kgaa", "tbk", "pt", "bhd", "berhad", "public", "pcl", "llc", "lp", "the", "and", "registered", "shares",
         "ordinary", "common", "stock", "new", "reg", "a", "b", "c", "h", "n", "v", "s"}


def load_recipe(path: str | Path | None = None) -> dict[str, Any]:
    return json.loads(Path(path or DEFAULT_RECIPE).read_text(encoding="utf-8"))


def _sq(value: Any) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _lit(values: Sequence[Any]) -> str:
    return ", ".join(_sq(v) for v in values)


def _qi(name: str) -> str:
    return '"' + str(name).replace('"', '""') + '"'


def _num(col: str, have: set[str]) -> str:
    return f"TRY_CAST({_qi(col)} AS DOUBLE)" if col in have else "CAST(NULL AS DOUBLE)"


def _txt(col: str, have: set[str]) -> str:
    return _qi(col) if col in have else "CAST(NULL AS VARCHAR)"


def _f(value: Any) -> float | None:
    try:
        out = None if value is None or value == "" else float(value)
    except (TypeError, ValueError):
        return None
    return None if out is None or math.isnan(out) else out


# --- maps ----------------------------------------------------------------------------------------------------------


def exchange_maps(rec: Mapping[str, Any]) -> dict[str, Any]:
    """Exchange -> market / region, market and region labels and order, excluded exchanges with their reason."""
    ex_market: dict[str, str] = {}
    market_region: dict[str, str] = {}
    market_label: dict[str, str] = {}
    for m in rec.get("markets") or []:
        market_region[m["key"]] = m["region"]
        market_label[m["key"]] = str(m.get("label") or m["key"])
        for e in m.get("exchanges") or []:
            ex_market[str(e).upper()] = m["key"]
    excluded = {str(e).upper(): str(x.get("reason") or "") for x in rec.get("exclude") or [] for e in x.get("exchanges") or []}
    regions = list(rec.get("regions") or [])
    return {
        "ex_market": ex_market, "ex_region": {e: market_region[m] for e, m in ex_market.items()},
        "market_region": market_region, "market_label": market_label, "excluded": excluded,
        "region_label": {r["key"]: str(r.get("label") or r["key"]) for r in regions},
        "region_order": {r["key"]: i for i, r in enumerate(regions, 1)},
    }


def region_of(exchange: Any, maps: Mapping[str, Any]) -> str:
    ex = str(exchange or "").upper()
    if ex in maps["excluded"]:
        return "(excluded)"
    return maps["ex_region"].get(ex, "other")


def _case(mapping: Mapping[str, str], default: str) -> str:
    if not mapping:
        return _sq(default)
    return "CASE upper(exchange) " + " ".join(f"WHEN {_sq(k)} THEN {_sq(v)}" for k, v in mapping.items()) + f" ELSE {_sq(default)} END"


def norm_company(text: Any) -> str:
    """Company name folded for matching a home listing to its US line: lower case, letters and digits, legal words out."""
    words = re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).split()
    return " ".join(w for w in words if w not in _STOP)


# --- files ---------------------------------------------------------------------------------------------------------


def day_files(root: str | Path) -> list[tuple[date, Path]]:
    """(day, file) for every DD_MM_YYYY folder under the all-fields root, oldest first."""
    base = Path(root)
    out: list[tuple[date, Path]] = []
    if not base.exists():
        return out
    for folder in base.iterdir():
        m = re.fullmatch(r"(\d{2})_(\d{2})_(\d{4})", folder.name)
        if not m or not folder.is_dir():
            continue
        files = sorted(folder.glob("tradingview_all_fields_*.duckdb"))
        if files:
            out.append((date(int(m.group(3)), int(m.group(2)), int(m.group(1))), files[0]))
    return sorted(out)


def _file_day(path: Path) -> date | None:
    m = re.fullmatch(r"(\d{2})_(\d{2})_(\d{4})", path.parent.name)
    return date(int(m.group(3)), int(m.group(2)), int(m.group(1))) if m else None


def _attached_columns(con: Any, alias: str) -> set[str]:
    return {r[0] for r in con.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_catalog = ? AND table_name = 'all_fields_rows'", [alias]).fetchall()}


def _newest_run(con: Any, alias: str) -> tuple[str | None, Any]:
    row = con.execute(f"SELECT run_id, created_at_utc FROM {alias}.run_metadata ORDER BY created_at_utc DESC LIMIT 1").fetchone()
    return (str(row[0]), row[1]) if row else (None, None)


def _floor_where(rec: Mapping[str, Any], maps: Mapping[str, Any], have: set[str], floor: float) -> str:
    parts = [f"TRY_CAST(market_cap_basic AS DOUBLE) >= {float(floor)}"]
    types = list(rec.get("types") or [])
    if types and "type" in have:
        parts.append(f"type IN ({_lit(types)})")
    if maps["excluded"]:
        parts.append(f"upper(exchange) NOT IN ({_lit(list(maps['excluded']))})")
    return " AND ".join(parts)


def _rows(con: Any, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
    cur = con.execute(sql, list(params))
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r)) for r in cur.fetchall()]


# --- snapshot ------------------------------------------------------------------------------------------------------


def _load_snapshot(con: Any, rec: Mapping[str, Any], maps: Mapping[str, Any], run: str, floor: float) -> None:
    """Table ``n`` (every stock at the lower floor, numbers rounded) from the attached ``src`` run."""
    from generic_utils.field_substitutes import coalesce_sql

    have = _attached_columns(con, "src")
    fields = {k: v for k, v in (rec.get("names_fields") or {}).items() if not k.startswith("_")}
    extra = ", ".join(f"{_num(v, have)} AS {_qi(k)}" for k, v in fields.items())
    con.execute(f"""
        CREATE OR REPLACE TABLE n AS
        WITH b AS (
          SELECT exchange || ':' || name AS symbol, upper(exchange) AS exchange, {_txt('description', have)} AS company,
            {_txt('country', have)} AS country, {_txt('sector', have)} AS sector, {_txt('industry', have)} AS ind,
            {_case(maps['ex_market'], 'other')} AS market, {_case(maps['ex_region'], 'other')} AS region,
            {_num('market_cap_basic', have)} AS mcap, {_num('close', have)} AS close, {_num('SMA50', have)} AS sma50,
            {_num('SMA200', have)} AS sma200, {_num('price_52_week_high', have)} AS hi52, {_num('price_target_1y', have)} AS street_px,
            {coalesce_sql('price_earnings_forward_fy', have)} AS pe_fwd, {_num('earnings_release_next_date', have)} AS earn_raw,
            {extra}
          FROM src.all_fields_rows WHERE run_id = ? AND {_floor_where(rec, maps, have, floor)})
        SELECT * EXCLUDE (earn_raw, sma50, sma200, hi52),
          round(100 * (close / nullif(sma50, 0) - 1), 2) AS vs50, round(100 * (close / nullif(sma200, 0) - 1), 2) AS vs200,
          round(100 * (close / nullif(hi52, 0) - 1), 2) AS dd_hi, round(100 * (street_px / nullif(close, 0) - 1), 2) AS pt_up,
          CASE WHEN earn_raw > 0 THEN CAST(to_timestamp(earn_raw) AS DATE) END AS earn_next
        FROM b""", [run])


def _agg_sql(near_pct: float) -> str:
    def cw(x: str) -> str:
        return f"round(sum({x} * mcap) / nullif(sum(CASE WHEN {x} IS NOT NULL THEN mcap END), 0), 2)"

    def pct(x: str, cond: str) -> str:
        return f"round(100.0 * avg(CASE WHEN {x} IS NULL THEN NULL WHEN {cond} THEN 1 ELSE 0 END), 1)"

    def med(x: str, pos: bool = False) -> str:
        return f"round(median(CASE WHEN {x} > 0 THEN {x} END), 2)" if pos else f"round(median({x}), 2)"

    return ", ".join([
        "count(*) AS n", "round(sum(mcap) / 1e9, 0) AS mcap_b", "round(100.0 * max(mcap) / nullif(sum(mcap), 0), 1) AS top_w",
        f"{cw('chg')} AS cw_d", f"{cw('w1')} AS cw_w1", f"{cw('m1')} AS cw_m1", f"{cw('m3')} AS cw_m3", f"{cw('m6')} AS cw_m6",
        f"{cw('ytd')} AS cw_ytd", f"{cw('y1')} AS cw_y1", f"{med('m1')} AS med_m1", f"{med('m3')} AS med_m3", f"{med('ytd')} AS med_ytd",
        f"{pct('vs50', 'vs50 > 0')} AS pct50", f"{pct('vs200', 'vs200 > 0')} AS pct200",
        f"{pct('dd_hi', f'dd_hi >= -{float(near_pct)}')} AS pct_hi", f"{med('rsi')} AS med_rsi",
        f"{med('pe_fwd', True)} AS med_pe_fwd", "round(100.0 * count(CASE WHEN pe_fwd > 0 THEN 1 END) / count(*), 0) AS pe_fill",
        f"{med('pt_up')} AS med_pt_up", "round(100.0 * count(pt_up) / count(*), 0) AS pt_fill",
        f"{med('rev_g')} AS med_rev_g", f"{med('eps_g')} AS med_eps_g", f"{med('fcf_m')} AS med_fcf_m", f"{med('div_y')} AS med_div_y",
    ])


def _snapshot_tables(con: Any, rec: Mapping[str, Any], floor: float) -> dict[str, list[dict[str, Any]]]:
    agg = _agg_sql(float(rec.get("near_high_pct") or 5))
    min_n = int(rec.get("cell_min_names") or 1)
    top = int(rec.get("largest_n") or 3)
    us = str(rec.get("us_region") or "us")
    con.execute(f"CREATE OR REPLACE VIEW g AS SELECT * FROM n WHERE mcap >= {float(floor)}")
    con.execute(f"CREATE OR REPLACE TABLE s_reg AS SELECT 'region' AS level, region, region AS key, {agg} FROM g GROUP BY region")
    con.execute(f"CREATE OR REPLACE TABLE s_mkt AS SELECT 'market' AS level, region, market AS key, {agg} FROM g GROUP BY region, market")
    out: dict[str, list[dict[str, Any]]] = {}
    out["regions"] = _rows(con, f"""
        WITH u AS (SELECT cw_m1 AS u_m1, cw_m3 AS u_m3, cw_ytd AS u_ytd, pct50 AS u_p50 FROM s_reg WHERE region = {_sq(us)})
        SELECT r.*, round(r.cw_m1 - u.u_m1, 2) AS m1_vs_us, round(r.cw_m3 - u.u_m3, 2) AS m3_vs_us,
          round(r.cw_ytd - u.u_ytd, 2) AS ytd_vs_us, round(r.pct50 - u.u_p50, 1) AS pct50_vs_us
        FROM (SELECT * FROM s_reg UNION ALL SELECT * FROM s_mkt) r LEFT JOIN u ON TRUE""")
    for name, col in (("cells", "ind"), ("sectors", "sector")):
        out[name] = _rows(con, f"""
            WITH k AS (SELECT *, row_number() OVER (PARTITION BY region, {col} ORDER BY mcap DESC) AS rk FROM g WHERE {col} IS NOT NULL),
            c AS (SELECT region, {col} AS key, {agg},
                    string_agg(CASE WHEN rk <= {top} THEN symbol || ' ' || coalesce(CAST(round(m1, 0) AS VARCHAR), '') END, ', ' ORDER BY rk) AS largest
                  FROM k GROUP BY region, {col} HAVING count(*) >= {min_n}),
            u AS (SELECT key, n AS us_n, cw_m1 AS us_cw_m1, med_m1 AS us_med_m1, cw_m3 AS us_cw_m3, pct50 AS us_pct50,
                    med_pe_fwd AS us_med_pe_fwd FROM c WHERE region = {_sq(us)})
            SELECT c.*, round(c.cw_m1 - r.cw_m1, 2) AS xs_m1, round(c.cw_m3 - r.cw_m3, 2) AS xs_m3, round(c.cw_ytd - r.cw_ytd, 2) AS xs_ytd,
              round(c.med_m1 - r.med_m1, 2) AS xs_med_m1, u.us_n, u.us_cw_m1, u.us_med_m1, u.us_cw_m3, u.us_pct50, u.us_med_pe_fwd,
              round(c.cw_m1 - u.us_cw_m1, 2) AS vs_us_m1, round(c.med_m1 - u.us_med_m1, 2) AS vs_us_med_m1,
              round(c.cw_m3 - u.us_cw_m3, 2) AS vs_us_m3,
              round(100 * (c.med_pe_fwd / nullif(u.us_med_pe_fwd, 0) - 1), 1) AS pe_vs_us
            FROM c LEFT JOIN s_reg r ON r.region = c.region LEFT JOIN u ON u.key = c.key""")
    return out


def _us_lines(con: Any, run: str, rec: Mapping[str, Any], maps: Mapping[str, Any]) -> dict[tuple[str, str], str]:
    """(country, folded company) -> US line ids: NYSE / NASDAQ / AMEX receipts and foreign companies' US stock lines."""
    us = str(rec.get("us_region") or "us")
    us_ex = [e for e, r in maps["ex_region"].items() if r == us]
    if not us_ex:
        return {}
    have = _attached_columns(con, "src")
    if "description" not in have or "country" not in have:
        return {}
    type_cond = "(type = 'dr' OR (type = 'stock' AND country <> 'United States'))" if "type" in have else "country <> 'United States'"
    rows = con.execute(f"""SELECT exchange || ':' || name, description, country FROM src.all_fields_rows
        WHERE run_id = ? AND upper(exchange) IN ({_lit(us_ex)}) AND {type_cond}""", [run]).fetchall()
    out: dict[tuple[str, str], list[str]] = {}
    for sym, desc, country in rows:
        key = (str(country or ""), norm_company(desc))
        if key[1]:
            out.setdefault(key, []).append(str(sym))
    return {k: ", ".join(sorted(v)) for k, v in out.items()}


# --- history -------------------------------------------------------------------------------------------------------


def _checkpoints(root: Path, snap_db: Path, step: int, snap_day: date | None) -> list[tuple[int, date, Path]]:
    files = day_files(root)
    if snap_day is not None:
        files = [f for f in files if f[0] <= snap_day]
    snap = snap_db.resolve()
    if not files or files[-1][1].resolve() != snap:
        files.append((snap_day or date.today(), snap_db))
    picked = list(range(len(files) - 1, -1, -max(1, step)))[::-1]
    return [(k, files[i][0], files[i][1]) for k, i in enumerate(picked)]


def _load_history(con: Any, rec: Mapping[str, Any], maps: Mapping[str, Any], points: Sequence[tuple[int, date, Path]],
                  snap_db: Path, snap_run: str, floor: float) -> list[dict[str, Any]]:
    con.execute("""CREATE OR REPLACE TABLE hist (k INTEGER, as_of DATE, symbol VARCHAR, region VARCHAR, market VARCHAR, ind VARCHAR,
                   sector VARCHAR, mcap DOUBLE, close DOUBLE, m1 DOUBLE, m3 DOUBLE, a50 INTEGER)""")
    read: list[dict[str, Any]] = []
    snap = snap_db.resolve()
    for k, day, path in points:
        con.execute(f"ATTACH {_sq(Path(path).as_posix())} AS h (READ_ONLY)")
        try:
            have = _attached_columns(con, "h")
            run = snap_run if Path(path).resolve() == snap else _newest_run(con, "h")[0]
            if not run or "exchange" not in have:
                continue
            con.execute(f"""
                INSERT INTO hist SELECT {int(k)}, DATE {_sq(day.isoformat())}, exchange || ':' || name,
                  {_case(maps['ex_region'], 'other')}, {_case(maps['ex_market'], 'other')}, {_txt('industry', have)}, {_txt('sector', have)},
                  {_num('market_cap_basic', have)}, {_num('close', have)}, {_num('Perf.1M', have)}, {_num('Perf.3M', have)},
                  CASE WHEN {_num('SMA50', have)} > 0 AND {_num('close', have)} > 0
                       THEN CAST({_num('close', have)} > {_num('SMA50', have)} AS INTEGER) END
                FROM h.all_fields_rows WHERE run_id = ? AND {_floor_where(rec, maps, have, floor)}""", [run])
            read.append({"k": k, "as_of": day.isoformat(), "run_id": run,
                         "n": con.execute("SELECT count(*) FROM hist WHERE k = ?", [k]).fetchone()[0]})
        finally:
            con.execute("DETACH h")
    return read


def _history_tables(con: Any, rec: Mapping[str, Any]) -> dict[str, Any]:
    """Tables ``hc`` (cells per checkpoint with xs over the region) and ``hf`` (cell forward return over the region)."""
    hist = dict(rec.get("history") or {})
    step = max(1, int(hist.get("step_files") or 5))
    guard = float(hist.get("split_guard_pp") or 30)
    clip = float(hist.get("clip_pct") or 60)
    horizons = [int(h) for h in hist.get("horizons_files") or [20]]
    levels_sql = " UNION ALL ".join(
        f"SELECT k, as_of, '{lv}' AS level, region, {lv} AS key, mcap, m1, m3, a50 FROM hist WHERE {lv} IS NOT NULL" for lv in LEVELS)
    con.execute(f"""
        CREATE OR REPLACE TABLE hc AS
        WITH c AS (
          SELECT k, any_value(as_of) AS as_of, level, region, key, count(*) AS n,
            sum(m1 * mcap) / nullif(sum(CASE WHEN m1 IS NOT NULL THEN mcap END), 0) AS cw_m1,
            sum(m3 * mcap) / nullif(sum(CASE WHEN m3 IS NOT NULL THEN mcap END), 0) AS cw_m3,
            100.0 * avg(a50) AS pct50
          FROM ({levels_sql}) GROUP BY k, level, region, key)
        SELECT c.*, c.cw_m1 - r.cw_m1 AS xs_m1, c.cw_m3 - r.cw_m3 AS xs_m3
        FROM c LEFT JOIN c r ON r.k = c.k AND r.level = 'region' AND r.region = c.region""")
    fwd_parts = []
    for h in horizons:
        hs = max(1, round(h / step))
        fwd_parts.append(f"""
          SELECT a.k, {h} AS h, a.region, a.market, a.ind, a.sector, a.mcap,
            CASE WHEN abs(100 * (b.close / a.close - 1) - 100 * (b.mcap / a.mcap - 1)) > {guard} THEN NULL
                 ELSE greatest(-{clip}, least({clip}, 100 * (b.close / a.close - 1))) END AS fwd
          FROM hist a JOIN hist b ON b.symbol = a.symbol AND b.k = a.k + {hs}
          WHERE a.close > 0 AND b.close > 0 AND a.mcap > 0 AND b.mcap > 0""")
    con.execute("CREATE OR REPLACE TABLE hn AS " + " UNION ALL ".join(fwd_parts))
    dropped = con.execute("SELECT h, count(*) - count(fwd), count(*) FROM hn GROUP BY h ORDER BY h").fetchall()
    lv_fwd = " UNION ALL ".join(
        f"SELECT k, h, '{lv}' AS level, region, {lv} AS key, mcap, fwd FROM hn WHERE {lv} IS NOT NULL" for lv in LEVELS)
    con.execute(f"""
        CREATE OR REPLACE TABLE hf AS
        WITH c AS (SELECT k, h, level, region, key, count(fwd) AS n_fwd,
                     sum(fwd * mcap) / nullif(sum(CASE WHEN fwd IS NOT NULL THEN mcap END), 0) AS cw_fwd
                   FROM ({lv_fwd}) GROUP BY k, h, level, region, key)
        SELECT c.*, c.cw_fwd - r.cw_fwd AS fx FROM c LEFT JOIN c r ON r.k = c.k AND r.h = c.h AND r.level = 'region' AND r.region = c.region""")
    return {"step": step, "horizons": horizons, "dropped": [{"h": d[0], "dropped": d[1], "pairs": d[2]} for d in dropped]}


def _t(values: Sequence[float]) -> float | None:
    vals = [v for v in values if v is not None]
    if len(vals) < 3:
        return None
    mean = sum(vals) / len(vals)
    var = sum((v - mean) ** 2 for v in vals) / (len(vals) - 1)
    return round(mean / math.sqrt(var / len(vals)), 2) if var > 0 else None


def _record(con: Any, rec: Mapping[str, Any], step: int, horizons: Sequence[int]) -> list[dict[str, Any]]:
    """Cells cut into quantiles of each signal per checkpoint and group; next-horizon return over the region per quantile."""
    r = dict(rec.get("record") or {})
    us = str(rec.get("us_region") or "us")
    q_n = int(r.get("quantiles") or 5)
    min_cells = int(r.get("min_cells_per_date") or 10)
    min_n = int(rec.get("cell_min_names") or 1)
    out: list[dict[str, Any]] = []
    for sig in r.get("signals") or ["xs_m1"]:
        if sig not in {"xs_m1", "xs_m3", "pct50", "cw_m1", "cw_m3"}:
            continue
        date_rows = _rows(con, f"""
            WITH cells AS (
              SELECT c.k, c.region, c.key, c.{sig} AS sig, f.h, f.fx FROM hc c
              JOIN hf f ON f.k = c.k AND f.level = 'ind' AND f.region = c.region AND f.key = c.key
              WHERE c.level = 'ind' AND c.n >= {min_n} AND c.{sig} IS NOT NULL AND f.fx IS NOT NULL),
            grp AS (SELECT 'non_us' AS grp, * FROM cells WHERE region <> {_sq(us)} UNION ALL SELECT region AS grp, * FROM cells),
            q AS (SELECT *, ntile({q_n}) OVER (PARTITION BY grp, k, h ORDER BY sig) AS q, count(*) OVER (PARTITION BY grp, k, h) AS n_date FROM grp)
            SELECT grp, h, q, k, avg(fx) AS m, count(*) AS n, median(fx) AS med, avg(CASE WHEN fx > 0 THEN 1.0 ELSE 0 END) AS hit
            FROM q WHERE n_date >= {min_cells} GROUP BY grp, h, q, k""")
        by: dict[tuple[str, int, int], list[dict[str, Any]]] = {}
        for row in date_rows:
            by.setdefault((row["grp"], int(row["h"]), int(row["q"])), []).append(row)
        for (grp, h, q), rows in sorted(by.items()):
            hs = max(1, round(h / step))
            indep = [x["m"] for x in rows if x["k"] % hs == 0]
            n_obs = sum(int(x["n"]) for x in rows)
            out.append({"grp": grp, "signal": sig, "h": h, "q": str(q), "n_dates": len(rows), "n_indep": len(indep), "n_obs": n_obs,
                        "mean_fx": round(sum(x["m"] * x["n"] for x in rows) / n_obs, 2) if n_obs else None,
                        "date_mean_fx": round(sum(x["m"] for x in rows) / len(rows), 2),
                        "hit": round(sum(x["hit"] * x["n"] for x in rows) / n_obs, 3) if n_obs else None,
                        "t_indep": _t(indep)})
        for grp, h in sorted({(g, hh) for g, hh, _ in by}):
            hs = max(1, round(h / step))
            top = {x["k"]: x["m"] for x in by.get((grp, h, q_n), [])}
            low = {x["k"]: x["m"] for x in by.get((grp, h, 1), [])}
            spread = {k: top[k] - low[k] for k in top if k in low}
            if not spread:
                continue
            indep = [v for k, v in spread.items() if k % hs == 0]
            out.append({"grp": grp, "signal": sig, "h": h, "q": f"Q{q_n}-Q1", "n_dates": len(spread), "n_indep": len(indep),
                        "n_obs": None, "mean_fx": None, "date_mean_fx": round(sum(spread.values()) / len(spread), 2),
                        "hit": round(sum(1 for v in spread.values() if v > 0) / len(spread), 3), "t_indep": _t(indep)})
    return out


# --- coverage ------------------------------------------------------------------------------------------------------


def _by_region(pairs: Sequence[tuple[Any, Any]], maps: Mapping[str, Any]) -> dict[str, int]:
    out: dict[str, int] = {}
    for ex, n in pairs:
        reg = region_of(ex, maps)
        out[reg] = out.get(reg, 0) + int(n or 0)
    return out


def coverage(con: Any, rec: Mapping[str, Any], maps: Mapping[str, Any], run: str, floor: float,
             pack: str | Path | None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Names at the floor per region in each project layer (None = the layer was not found), plus unmapped / excluded counts."""
    import duckdb

    have = _attached_columns(con, "src")
    types = list(rec.get("types") or [])
    tcond = f" AND type IN ({_lit(types)})" if types and "type" in have else ""
    raw = con.execute(f"""SELECT upper(exchange), count(*) FROM src.all_fields_rows
        WHERE run_id = ? AND TRY_CAST(market_cap_basic AS DOUBLE) >= {float(floor)}{tcond} GROUP BY 1""", [run]).fetchall()
    layers: dict[str, dict[str, int] | None] = {"all_fields": _by_region(raw, maps)}
    notes: list[str] = []
    unmapped = sorted(((ex, n) for ex, n in raw if region_of(ex, maps) == "other"), key=lambda x: -x[1])
    excluded = sorted(((ex, n) for ex, n in raw if region_of(ex, maps) == "(excluded)"), key=lambda x: -x[1])

    def read(key: str, fn: Any) -> None:
        try:
            layers[key] = fn()
        except (duckdb.Error, OSError, ValueError, KeyError, TypeError) as exc:
            layers[key] = None
            notes.append(f"{key}: not read ({type(exc).__name__}: {str(exc)[:120]})")

    def one(db: Path | str, sql: str, params: Sequence[Any] = ()) -> dict[str, int]:
        c = duckdb.connect(str(db), read_only=str(db) != ":memory:")
        try:
            return _by_region(c.execute(sql, list(params)).fetchall(), maps)
        finally:
            c.close()

    sources: dict[str, Any] = {}
    pdir = Path(pack) if pack else None
    if pdir and (pdir / "briefing_pack.json").exists():
        sources = dict(json.loads((pdir / "briefing_pack.json").read_text(encoding="utf-8")).get("sources") or {})
    if sources.get("prediction_db") and sources.get("prediction_run_id"):
        read("prediction", lambda: one(sources["prediction_db"], f"""SELECT upper(exchange), count(DISTINCT symbol) FROM raw_scan_rows
            WHERE run_id = ? AND TRY_CAST(market_cap_basic AS DOUBLE) >= {float(floor)}{tcond} GROUP BY 1""",
                                         [sources["prediction_run_id"]]))
    else:
        layers["prediction"] = None
    edge_csv = sources.get("edge_opportunity_csv")
    if edge_csv and Path(edge_csv).exists():
        def edge() -> dict[str, int]:
            c = duckdb.connect()
            try:
                cols = [r[0] for r in c.execute("DESCRIBE SELECT * FROM read_csv_auto(?, all_varchar = true)", [str(edge_csv)]).fetchall()]
                cap = "safety_detail_market_cap_basic" if "safety_detail_market_cap_basic" in cols else None
                where = f"WHERE TRY_CAST({cap} AS DOUBLE) >= {float(floor)}" if cap else ""
                return _by_region(c.execute(f"SELECT upper(exchange), count(*) FROM read_csv_auto(?, all_varchar = true) {where} GROUP BY 1",
                                            [str(edge_csv)]).fetchall(), maps)
            finally:
                c.close()
        read("edge", edge)
    else:
        layers["edge"] = None

    def store() -> dict[str, int]:
        from generic_utils.panel_store import default_store_path

        path = default_store_path()
        if not Path(path).exists():
            raise OSError(f"no panel store at {path}")
        return one(path, f"SELECT upper(exchange), count(*) FROM panel WHERE as_of = (SELECT max(as_of) FROM panel) AND mcap >= {float(floor)} GROUP BY 1")
    read("store", store)
    for key, rel, sql in (
            ("pack_tape", "movers/us2b_tape.csv", "SELECT upper(split_part(symbol, ':', 1)), count(*) FROM read_csv_auto(?, all_varchar = true) GROUP BY 1"),
            ("focus_book", "focus_book/focus_book.duckdb", f"SELECT upper(split_part(symbol, ':', 1)), count(*) FROM wide WHERE mcap_b >= {float(floor) / 1e9} GROUP BY 1"),
            ("earnings_week", "earnings_week/earnings_week.duckdb", "SELECT upper(split_part(symbol, ':', 1)), count(*) FROM calendar GROUP BY 1")):
        path = pdir / rel if pdir else None
        if path is None or not path.exists():
            layers[key] = None
            continue
        if rel.endswith(".csv"):
            read(key, lambda p=path, s=sql: one(":memory:", s, [str(p)]))
        else:
            read(key, lambda p=path, s=sql: one(p, s))

    def global_tape() -> dict[str, int]:
        from generic_utils.global_tape import load_recipe as gt_recipe

        exs = {str(e).upper() for r in gt_recipe().get("regions") or [] for e in r.get("exchanges") or []}
        return _by_region([(ex, n) for ex, n in raw if str(ex).upper() in exs], maps)
    read("global_tape", global_tape)

    keys = [x["key"] for x in (rec.get("coverage") or {}).get("layers") or []] or list(layers)
    regions = list(maps["region_order"]) + ["(excluded)"]
    rows = []
    for reg in regions:
        row: dict[str, Any] = {"region": reg, "label": maps["region_label"].get(reg, reg)}
        for key in keys:
            got = layers.get(key)
            row[key] = None if got is None else int(got.get(reg, 0))
        seen = [k for k in keys if row.get(k)]
        row["seen_by"] = ", ".join(seen)
        row["not_seen_by"] = ", ".join(k for k in keys if layers.get(k) is not None and not row.get(k))
        if any(row.get(k) for k in keys):
            rows.append(row)
    info = {"unmapped": [{"exchange": ex, "n": int(n)} for ex, n in unmapped], "excluded": [{"exchange": ex, "n": int(n),
            "reason": maps["excluded"].get(str(ex).upper(), "")} for ex, n in excluded], "notes": notes,
            "layer_labels": {x["key"]: x.get("label") for x in (rec.get("coverage") or {}).get("layers") or []}}
    return rows, info


# --- build ---------------------------------------------------------------------------------------------------------


def _book_ids(pack: str | Path | None) -> set[str]:
    if not pack or not (Path(pack) / "briefing_pack.json").exists():
        return set()
    data = json.loads((Path(pack) / "briefing_pack.json").read_text(encoding="utf-8"))
    return {str(r.get("symbol")) for r in data.get("book") or [] if isinstance(r, Mapping) and r.get("symbol")}


def build_region_radar(db: str | Path, *, run_id: str | None = None, recipe: Mapping[str, Any] | None = None,
                       root: str | Path | None = None, pack: str | Path | None = None, history: bool = True,
                       floor: float | None = None) -> dict[str, Any]:
    """Tables regions, cells, sectors, names, region_trend, cell_trend, record, coverage and a spec from one all-fields run."""
    import duckdb

    from generic_utils.entry_book import attach_entry_row, load_entry_recipe

    rec = dict(recipe or load_recipe())
    maps = exchange_maps(rec)
    floor = float(floor if floor is not None else rec.get("floor_mcap_usd") or 0)
    names_floor = float(rec.get("names_mcap_usd") or floor)
    snap_db = Path(db)
    con = duckdb.connect()
    try:
        con.execute(f"ATTACH {_sq(snap_db.as_posix())} AS src (READ_ONLY)")
        if run_id:
            row = con.execute("SELECT run_id, created_at_utc FROM src.run_metadata WHERE run_id = ?", [run_id]).fetchone()
            if not row:
                raise ValueError(f"no run {run_id} in {snap_db}")
            run, created = str(row[0]), row[1]
        else:
            run, created = _newest_run(con, "src")
            if not run:
                raise ValueError(f"no run in {snap_db}")
        _load_snapshot(con, rec, maps, run, min(floor, names_floor))
        tables = _snapshot_tables(con, rec, floor)

        hist_spec: dict[str, Any] = {"points": [], "dropped": []}
        tables.update({"region_trend": [], "cell_trend": [], "record": []})
        prev: dict[tuple[str, str, str], dict[str, Any]] = {}
        paths: dict[tuple[str, str, str], list[float | None]] = {}
        if history:
            h = dict(rec.get("history") or {})
            step = max(1, int(h.get("step_files") or 5))
            points = _checkpoints(Path(root or ALL_FIELDS_ROOT), snap_db, step, _file_day(snap_db))
            hist_spec["points"] = _load_history(con, rec, maps, points, snap_db, run, floor)
            built = _history_tables(con, rec)
            hist_spec["dropped"] = built["dropped"]
            k_last = con.execute("SELECT max(k) FROM hist").fetchone()[0]
            if k_last is not None:
                k_prev = k_last - max(1, round(int(h.get("prev_files") or 20) / step))
                n_path = int(h.get("path_points") or 6)
                for r in _rows(con, f"SELECT level, region, key, k, xs_m1, cw_m1, pct50 FROM hc WHERE k >= {k_last - n_path + 1} OR k = {k_prev} ORDER BY k"):
                    key = (r["level"], r["region"], r["key"])
                    if r["k"] == k_prev:
                        prev[key] = r
                    if r["k"] >= k_last - n_path + 1:
                        paths.setdefault(key, []).append(r["xs_m1"] if r["level"] in ("ind", "sector", "market") else r["cw_m1"])
                trend = _rows(con, "SELECT k, as_of, region, cw_m1, pct50 FROM hc WHERE level = 'region' ORDER BY k")
                wide: dict[int, dict[str, Any]] = {}
                for r in trend:
                    w = wide.setdefault(r["k"], {"k": r["k"], "as_of": r["as_of"]})
                    w[f"{r['region']}_m1"] = None if r["cw_m1"] is None else round(r["cw_m1"], 2)
                    w[f"{r['region']}_p50"] = None if r["pct50"] is None else round(r["pct50"], 1)
                cols = sorted({c for w in wide.values() for c in w if c not in ("k", "as_of")},
                              key=lambda c: (maps["region_order"].get(c.rsplit("_", 1)[0], 99), c))
                tables["region_trend"] = [{"k": w["k"], "as_of": w["as_of"], **{c: w.get(c) for c in cols}} for _, w in sorted(wide.items())]
                tables["cell_trend"] = _rows(con, f"""SELECT k, as_of, level, region, key, n, round(cw_m1, 2) AS cw_m1, round(xs_m1, 2) AS xs_m1,
                    round(pct50, 1) AS pct50 FROM hc WHERE level IN ('ind', 'sector', 'market') AND n >= {int(rec.get('cell_min_names') or 1)}
                    ORDER BY level, region, key, k""")
                tables["record"] = _record(con, rec, step, built["horizons"])

        if not tables["region_trend"]:  # no history: one point from the snapshot so the trend table (and the page chart) exists
            one: dict[str, Any] = {"k": 0, "as_of": (_file_day(snap_db) or date.today()).isoformat()}
            for r in tables["regions"]:
                if r["level"] == "region":
                    one[f"{r['region']}_m1"], one[f"{r['region']}_p50"] = r.get("cw_m1"), r.get("pct50")
            tables["region_trend"] = [one]

        def with_path(row: dict[str, Any], level: str, key: str) -> dict[str, Any]:
            p = prev.get((level, row["region"], key)) or {}
            row["xs_m1_prev"] = None if p.get("xs_m1") is None else round(p["xs_m1"], 2)
            row["cw_m1_prev"] = None if p.get("cw_m1") is None else round(p["cw_m1"], 2)
            row["pct50_prev"] = None if p.get("pct50") is None else round(p["pct50"], 1)
            row["d_xs_m1"] = None if row.get("xs_m1") is None or row["xs_m1_prev"] is None else round(row["xs_m1"] - row["xs_m1_prev"], 2)
            row["d_pct50"] = None if row.get("pct50") is None or row["pct50_prev"] is None else round(row["pct50"] - row["pct50_prev"], 1)
            pts = paths.get((level, row["region"], key)) or []
            row["path"] = " > ".join("" if v is None else f"{v:+.1f}" for v in pts) or None
            return row

        for row in tables["regions"]:
            with_path(row, row["level"], row["key"])
            row["label"] = maps["region_label"].get(row["key"]) if row["level"] == "region" else maps["market_label"].get(row["key"], row["key"])
            row["region_label"] = maps["region_label"].get(row["region"], row["region"])
        tables["regions"].sort(key=lambda r: (maps["region_order"].get(r["region"], 99), r["level"] != "region", -(r.get("mcap_b") or 0)))
        for name, level in (("cells", "ind"), ("sectors", "sector")):
            for row in tables[name]:
                with_path(row, level, row["key"])
                row["region_label"] = maps["region_label"].get(row["region"], row["region"])
            tables[name].sort(key=lambda r: (maps["region_order"].get(r["region"], 99), -(r.get("xs_m1") or -1e9)))

        # names: the cell read and the entry book on every non-US name (and the US when the recipe asks)
        cell_by = {(r["region"], r["key"]): r for r in tables["cells"]}
        us = str(rec.get("us_region") or "us")
        us_ind = {r["key"]: r for r in tables["cells"] if r["region"] == us}
        lines = _us_lines(con, run, rec, maps)
        book = _book_ids(pack)
        eb = load_entry_recipe()
        where = f"mcap >= {names_floor}" + ("" if rec.get("names_include_us") else f" AND region <> {_sq(us)}")
        names = _rows(con, f"SELECT * FROM n WHERE {where} ORDER BY region, mcap DESC")
        out_names = []
        for r in names:
            c = cell_by.get((r["region"], r["ind"])) or {}
            u = us_ind.get(r["ind"]) or {}
            pe = _f(r.get("pe_fwd"))
            row = {k: (round(v, 2) if isinstance(v, float) else v) for k, v in r.items()}
            row["mcap_b"] = None if r.get("mcap") is None else round(r["mcap"] / 1e9, 1)
            row.pop("mcap", None)
            row["region_label"] = maps["region_label"].get(r["region"], r["region"])
            row.update({"cell_n": c.get("n"), "cell_m1": c.get("cw_m1"), "cell_xs_m1": c.get("xs_m1"), "cell_pct50": c.get("pct50"),
                        "cell_d_xs_m1": c.get("d_xs_m1"), "us_ind_m1": u.get("cw_m1"),
                        "pe_vs_cell": round(100 * (pe / c["med_pe_fwd"] - 1), 1) if pe and pe > 0 and _f(c.get("med_pe_fwd")) else None,
                        "pe_vs_us_ind": round(100 * (pe / u["med_pe_fwd"] - 1), 1) if pe and pe > 0 and _f(u.get("med_pe_fwd")) else None,
                        "us_line": lines.get((str(r.get("country") or ""), norm_company(r.get("company")))),
                        "in_book": r["symbol"] in book})
            entry = attach_entry_row(row, eb)
            row.update({k: entry.get(k) for k in ENTRY_FIELDS})
            out_names.append(row)
        tables["names"] = out_names
        cov_rows, cov_info = coverage(con, rec, maps, run, floor, pack)
        tables["coverage"] = cov_rows
    finally:
        con.close()

    n_us = next((r["n"] for r in tables["regions"] if r["level"] == "region" and r["region"] == us), 0)
    n_non = sum(r["n"] for r in tables["regions"] if r["level"] == "region" and r["region"] != us)
    spec = {
        "db": snap_db.as_posix(), "run_id": run, "scan_utc": str(created) if created else None, "floor_mcap_usd": floor,
        "names_mcap_usd": names_floor, "n_us": n_us, "n_non_us": n_non, "n_names": len(tables["names"]),
        "history": {"n_points": len(hist_spec["points"]), "first": hist_spec["points"][0]["as_of"] if hist_spec["points"] else None,
                    "last": hist_spec["points"][-1]["as_of"] if hist_spec["points"] else None, "dropped": hist_spec["dropped"],
                    "points": hist_spec["points"]},
        "coverage": cov_info,
        "notes": [
            "Returns (cw_* cap-weighted, med_* median, w1 / m1 / m3 / m6 / ytd / y1) are TradingView's Perf fields in each name's quote "
            "currency: no FX. The stored USD market cap sets the floor and the weights only.",
            "regions: one row per region and per market at floor_mcap_usd; *_vs_us = the row minus the US region.",
            "cells / sectors: region x industry / sector with at least cell_min_names names; xs_* = the cell minus its region; us_* = the "
            "same industry in the US; vs_us_* = the cell minus the US industry; pe_vs_us = the cell's median forward P/E over the US "
            "industry's, %. _prev = the checkpoint prev_files back; d_* = now minus _prev; path = xs_m1 (cw_m1 for a region) at the last "
            "path_points checkpoints, oldest first.",
            "names: every name at names_mcap_usd outside the US with its cell, its US listing (us_line: NYSE / NASDAQ / AMEX receipt or "
            "stock line of the same company, matched on the folded company name and country) and the entry book's band / kill / trim "
            "(generic_utils/entry_book.py; prices in the quote currency; exit_target = street price_target_1y).",
            "record: at each checkpoint the region x industry cells of a group (non_us pooled, each region, the US as the check) cut into "
            "quantiles of the signal; fx = the cell's cap-weighted return over the next h files minus its region's (local currency, split "
            "guard and clip per the recipe). t_indep from the date means of checkpoints spaced h apart. Direction, not proof.",
            "coverage: names at the floor per region in each project layer today; None = the layer was not found for this pack.",
        ],
    }
    return {"spec": spec, **tables}


# --- read ----------------------------------------------------------------------------------------------------------


def highlight_lines(built: Mapping[str, Any], recipe: Mapping[str, Any] | None = None, *, top_n: int = 3) -> list[str]:
    rec = dict(recipe or load_recipe())
    us = str(rec.get("us_region") or "us")
    spec = built["spec"]
    h = spec.get("history") or {}
    lines = [f"region radar {spec['run_id']} at {spec.get('scan_utc')} | floor ${spec['floor_mcap_usd'] / 1e9:.0f}B | "
             f"{spec['n_non_us']} non-US + {spec['n_us']} US names | history {h.get('n_points')} checkpoints {h.get('first')}..{h.get('last')} | "
             "local-currency returns, no FX"]
    lines.append("Regions (cap-weighted 1M / 3M / YTD %, over the 50-day % (a month ago), 1M minus the US):")
    for r in built["regions"]:
        if r["level"] != "region":
            continue
        lines.append(f"  {r['label']}: n {r['n']} | 1M {r['cw_m1']} / 3M {r['cw_m3']} / YTD {r['cw_ytd']} | 50d {r['pct50']}% "
                     f"({r.get('pct50_prev')}) | 1M vs US {r.get('m1_vs_us')} | P/E fwd med {r.get('med_pe_fwd')} (fill {r.get('pe_fill')}%)")
    min_n = int(rec.get("highlight_min_names") or rec.get("cell_min_names") or 1)
    cells = [c for c in built["cells"] if c["region"] not in (us, "other") and (c.get("n") or 0) >= min_n]

    def cell(c: Mapping[str, Any]) -> str:
        return (f"{c['key']} xs {c['xs_m1']:+.1f} (1M cw {c['cw_m1']} / med {c['med_m1']}, n{c['n']}, top name {c.get('top_w')}% of cap, "
                f"50d {c['pct50']}%, med vs US ind {c.get('vs_us_med_m1')})")
    lines.append(f"Leading cells per region, {min_n}+ names, top {top_n} by xs_m1 (1M cap-weighted over own region, pp):")
    for reg in dict.fromkeys(c["region"] for c in cells):
        top = sorted([c for c in cells if c["region"] == reg and c.get("xs_m1") is not None], key=lambda c: -c["xs_m1"])[:top_n]
        if top:
            lines.append(f"  {top[0]['region_label']}: " + "; ".join(cell(c) for c in top))
    building = sorted([c for c in cells if c.get("d_xs_m1") is not None], key=lambda c: -c["d_xs_m1"])[:8]
    if building:
        lines.append(f"Building, {min_n}+ names (largest rise in xs_m1 vs prev_files back; path oldest > newest):")
        lines += [f"  {c['region_label']} / {c['key']}: d {c['d_xs_m1']:+.1f} to {c['xs_m1']:+.1f} (med 1M {c['med_m1']}, n{c['n']}, "
                  f"top name {c.get('top_w')}%, 50d {c['pct50_prev']}>{c['pct50']}) path {c.get('path')}" for c in building]
    ahead = sorted([c for c in cells if c.get("vs_us_med_m1") is not None], key=lambda c: -c["vs_us_med_m1"])[:8]
    if ahead:
        lines.append(f"Ahead of the same US industry, {min_n}+ names (median 1M minus the US industry's median, pp; P/E fwd vs US %):")
        lines += [f"  {c['region_label']} / {c['key']}: {c['vs_us_med_m1']:+.1f} (med {c['med_m1']} vs US {c.get('us_med_m1')}; "
                  f"50d {c['pct50']}% vs US {c.get('us_pct50')}%; P/E vs US {c.get('pe_vs_us')})" for c in ahead]
    rec_rows = [r for r in built.get("record") or [] if r["grp"] in ("non_us", us, "europe") and r["signal"] == "xs_m1"]
    if rec_rows:
        lines.append("Record, cells cut by 1M over region (next h files over region, pp): grp h: Q1 .. top, spread (t, n_indep):")
        for grp, hh in dict.fromkeys((r["grp"], r["h"]) for r in rec_rows):
            qs = [r for r in rec_rows if r["grp"] == grp and r["h"] == hh]
            sp = next((r for r in qs if "-" in r["q"]), None)
            body = " ".join(f"Q{r['q']} {r['mean_fx']:+.2f}" for r in qs if "-" not in r["q"] and r["mean_fx"] is not None)
            tail = f" | spread {sp['date_mean_fx']:+.2f} (t {sp['t_indep']}, n_indep {sp['n_indep']}, hit {sp['hit']})" if sp else ""
            lines.append(f"  {grp} h{hh}: {body}{tail}")
    cov = built.get("coverage") or []
    if cov:
        keys = [k for k in cov[0] if k not in ("region", "label", "seen_by", "not_seen_by")]
        lines.append("Coverage, names at the floor per layer (" + " | ".join(keys) + "; '-' = layer not found):")
        lines += [f"  {r['label']}: " + " | ".join("-" if r.get(k) is None else str(r[k]) for k in keys) for r in cov]
    un = (spec.get("coverage") or {}).get("unmapped") or []
    if un:
        lines.append("Unmapped exchanges (read as region other): " + ", ".join(f"{u['exchange']} {u['n']}" for u in un))
    return lines
