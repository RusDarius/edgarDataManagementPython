"""Global tape from one all-fields run.

Each region's move at scan time (the US on its premarket change, or its session change; ``us_field`` "auto" picks the premarket
change before the US cash open and the session's change from the open on; every other exchange on today's
change: Europe live in its session, Asia closed), region x industry cells, non-US movers with tape context, and US names
trading premarket with the pack board's bands overlaid.

Rows only. No ranking, no score, no cutoff beyond the recipe floors (market cap, names per cell, premarket turnover).
``pre_vs_band`` is a label from the board's band prices, not a grade. Promoted from the run-local premarket SQL of
3-4 Dec 2026 (logs/canvases/20261203/premarket/sql).
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RECIPE = REPO_ROOT / "config" / "generic_utils" / "global_tape.json"


def load_recipe(path: str | Path | None = None) -> dict[str, Any]:
    return json.loads(Path(path or DEFAULT_RECIPE).read_text(encoding="utf-8"))


def _lit(values: Sequence[Any]) -> str:
    return ", ".join("'" + str(v).replace("'", "''") + "'" for v in values)


def _qi(name: str) -> str:
    return '"' + str(name).replace('"', '""') + '"'


def _num(col: str, present: set[str]) -> str:
    return f"TRY_CAST({_qi(col)} AS DOUBLE)" if col in present else "CAST(NULL AS DOUBLE)"


def _txt(col: str, present: set[str]) -> str:
    return _qi(col) if col in present else "CAST(NULL AS VARCHAR)"


def pick_run(db: str | Path, run_id: str | None = None) -> tuple[str, datetime | None]:
    """(run_id, created_at_utc): the caller's run, else the newest by created_at_utc (not by run_id text)."""
    from generic_utils.scan_sources import rows_from_duckdb

    if run_id:
        rows = rows_from_duckdb(db, "SELECT run_id, created_at_utc FROM run_metadata WHERE run_id = ?", [run_id])
    else:
        rows = rows_from_duckdb(db, "SELECT run_id, created_at_utc FROM run_metadata ORDER BY created_at_utc DESC LIMIT 1")
    if not rows:
        raise ValueError(f"no run {run_id or '(newest)'} in {db}")
    return str(rows[0]["run_id"]), rows[0].get("created_at_utc")


def _columns(con: Any, table: str) -> set[str]:
    return {r[0] for r in con.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name = ?", [table]).fetchall()}


def _rows(con: Any, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
    cur = con.execute(sql, list(params))
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r)) for r in cur.fetchall()]


def build_global_tape(db: str | Path, *, run_id: str | None = None, board_csv: str | Path | None = None,
                      us_field: str | None = None, recipe: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Tables ``regions``, ``industries``, ``movers``, ``us_premarket`` and a ``spec`` from one all-fields run."""
    import duckdb

    from generic_utils.field_substitutes import coalesce_sql

    rec = dict(recipe or load_recipe())
    run, created = pick_run(db, run_id)
    us_field = us_field or str(rec.get("us_field") or "premarket_change")
    phase = None
    if us_field == "auto":  # the daily refresh: the premarket change before the US cash open, the session's change from the open on
        from generic_utils.session_marks import us_phase

        stamp = created if isinstance(created, datetime) else (datetime.fromisoformat(str(created)) if created else None)
        phase = us_phase(stamp)
        us_field = "premarket_change" if phase == "pre" else "change"
    floor = float(rec.get("floor_mcap_usd") or 0)
    mfloor = float(rec.get("movers_mcap_usd") or floor)
    min_n = int(rec.get("cell_min_names") or 1)
    top_n = int(rec.get("largest_n") or 3)
    pre_min = float(rec.get("us_pre_min_turnover_usd") or 0)
    regions = list(rec.get("regions") or [])
    us_ex = [e for r in regions if r.get("us") for e in r["exchanges"]]
    us_label = "US premarket" if us_field == "premarket_change" else f"US {us_field}"
    label = {r["key"]: (us_label if r.get("us") else str(r["label"])) for r in regions}
    region_case = "CASE " + " ".join(
        f"WHEN exchange IN ({_lit(r['exchanges'])}) THEN {_lit([label[r['key']]])}" for r in regions) + " END"
    order_case = "CASE " + " ".join(
        f"WHEN exchange IN ({_lit(r['exchanges'])}) THEN {i}" for i, r in enumerate(regions, 1)) + " END"

    con = duckdb.connect(str(db), read_only=True)
    try:
        have = _columns(con, "all_fields_rows")
        us_chg = _num(us_field, have)
        chg = f"CASE WHEN exchange IN ({_lit(us_ex)}) THEN {us_chg} ELSE {_num('change', have)} END" if us_ex else _num("change", have)
        pe_fwd = coalesce_sql("price_earnings_forward_fy", have)
        base = f"""
            WITH b AS (
              SELECT exchange, exchange || ':' || name AS symbol, {_txt('description', have)} AS company, {_txt('industry', have)} AS ind,
                {_num('market_cap_basic', have)} AS mcap, {chg} AS chg, {_num('change', have)} AS chg_day,
                {_num('close', have)} AS close, {_num('gap', have)} AS gap, {_num('relative_volume_10d_calc', have)} AS relvol,
                {_num('RSI', have)} AS rsi, {_num('SMA50', have)} AS sma50, {_num('Perf.1M', have)} AS m1, {_num('Perf.YTD', have)} AS ytd,
                {pe_fwd} AS pe_fwd, {_num('premarket_change', have)} AS pre_chg, {_num('premarket_volume', have)} AS pre_vol,
                {region_case} AS region, {order_case} AS region_no
              FROM all_fields_rows WHERE run_id = ?
            ), g AS (SELECT * FROM b WHERE region IS NOT NULL AND mcap >= {floor})"""

        agg = ("count(*) AS n_floor, count(chg) AS n, "
               "round(sum(chg * mcap) / nullif(sum(CASE WHEN chg IS NOT NULL THEN mcap END), 0), 2) AS cw_chg, "
               "round(median(chg), 2) AS med_chg, "
               "round(100.0 * avg(CASE WHEN chg IS NULL THEN NULL WHEN chg > 0 THEN 1 ELSE 0 END), 1) AS pct_up, "
               "round(100.0 * count(chg) / count(*), 1) AS fill_pct, round(sum(mcap) / 1e12, 2) AS mcap_t")
        regions_rows = _rows(con, f"""{base}, u AS (
            SELECT region_no, region, exchange, {agg} FROM g GROUP BY region_no, region, exchange
            UNION ALL
            SELECT region_no, region, '(region)' AS exchange, {agg} FROM g GROUP BY region_no, region)
            SELECT * FROM u ORDER BY region_no, exchange = '(region)' DESC, mcap_t DESC""", [run])

        industries = _rows(con, f"""{base},
            k AS (SELECT *, row_number() OVER (PARTITION BY region, ind ORDER BY mcap DESC) AS rk FROM g WHERE chg IS NOT NULL)
            SELECT region_no, region, ind, count(*) AS n, round(sum(chg * mcap) / sum(mcap), 2) AS cw_chg, round(median(chg), 2) AS med_chg,
              round(100.0 * avg(CASE WHEN chg > 0 THEN 1 ELSE 0 END), 1) AS pct_up, round(sum(mcap) / 1e9, 0) AS mcap_b,
              string_agg(CASE WHEN rk <= {top_n} THEN symbol || ' ' || CAST(round(chg, 1) AS VARCHAR) END, ', ' ORDER BY rk) AS largest
            FROM k GROUP BY region_no, region, ind HAVING count(*) >= {min_n}
            ORDER BY region_no, cw_chg DESC""", [run])

        movers = _rows(con, f"""{base}
            SELECT region, symbol, company, ind, round(mcap / 1e9, 1) AS mcap_b, close, round(chg, 2) AS chg, round(abs(chg), 2) AS abs_chg,
              round(gap, 2) AS gap, round(relvol, 2) AS relvol, round(rsi, 1) AS rsi, round(100 * (close / nullif(sma50, 0) - 1), 1) AS vs50,
              round(m1, 1) AS m1, round(ytd, 1) AS ytd, round(pe_fwd, 1) AS pe_fwd
            FROM g WHERE exchange NOT IN ({_lit(us_ex) if us_ex else "''"}) AND mcap >= {mfloor} AND chg IS NOT NULL
            ORDER BY region_no, abs(chg) DESC""", [run])

        board_cols: list[str] = []
        board_sql = ""
        if board_csv and Path(board_csv).exists():
            hdr = [r[0] for r in con.execute(
                "DESCRIBE SELECT * FROM read_csv_auto(?, all_varchar = true)", [str(board_csv)]).fetchall()]
            board_cols = [c for c in rec.get("board_fields") or [] if c in hdr]
            board_sql = (", bd AS (SELECT symbol AS b_symbol, " + ", ".join(f"{_qi(c)} AS {_qi('b_' + c)}" for c in board_cols)
                         + " FROM read_csv_auto(?, all_varchar = true))")
        params: list[Any] = [run] + ([str(board_csv)] if board_sql else [])
        sel_board = "".join(f", {_qi('b_' + c)} AS {_qi(c)}" for c in board_cols if c != "ind")
        ind_sel = "coalesce(bd.b_ind, p.ind)" if "ind" in board_cols else "p.ind"
        join = "LEFT JOIN bd ON bd.b_symbol = p.symbol" if board_sql else ""
        us_rows = _rows(con, f"""{base}{board_sql},
            p AS (SELECT *, close * (1 + pre_chg / 100) AS pre_px, pre_vol * close AS pre_usd FROM g
                  WHERE exchange IN ({_lit(us_ex) if us_ex else "''"}) AND pre_chg IS NOT NULL AND pre_vol * close >= {pre_min})
            SELECT p.symbol, {ind_sel} AS ind, round(p.mcap / 1e9, 1) AS mcap_b, p.close, round(p.pre_chg, 2) AS pre_chg,
              round(p.pre_px, 2) AS pre_px, round(p.pre_usd / 1e6, 1) AS pre_usd_m, round(abs(p.pre_chg), 2) AS abs_pre{sel_board}
            FROM p {join} ORDER BY abs(p.pre_chg) DESC""", params)
    finally:
        con.close()

    for r in us_rows:
        lo, hi, kill, px = (_f(r.get("bounce_low")), _f(r.get("bounce_high")), _f(r.get("bounce_kill")), _f(r.get("pre_px")))
        r["pre_vs_band"] = None if lo is None or hi is None or px is None else (
            "UNDER_KILL" if kill is not None and px < kill else "UNDER_BAND" if px < lo else "IN_BAND" if px <= hi else "ABOVE_BAND")
        r["pre_to_band_high_pct"] = round(100 * (px / hi - 1), 2) if px and hi else None
        r["pre_to_kill_pct"] = round(100 * (px / kill - 1), 2) if px and kill else None

    totals = [r for r in regions_rows if r["exchange"] == "(region)"]
    spec = {
        "db": Path(db).as_posix(), "run_id": run, "scan_utc": str(created) if created else None, "us_field": us_field, "us_phase": phase,
        "floor_mcap_usd": floor, "movers_mcap_usd": mfloor, "cell_min_names": min_n, "us_pre_min_turnover_usd": pre_min,
        "board_csv": Path(board_csv).as_posix() if board_csv and board_sql else None, "board_fields": board_cols,
        "regions": {r["region"]: {k: r[k] for k in ("n", "n_floor", "cw_chg", "med_chg", "pct_up", "fill_pct")} for r in totals},
        "n_movers": len(movers), "n_us_premarket": len(us_rows),
        "notes": [
            "regions / industries: names at or over floor_mcap_usd; cw_chg = market-cap-weighted mean change, med_chg = median, "
            "pct_up = share of names with a change above 0, fill_pct = share of floor names with the change field filled.",
            f"US rows read {us_field}; every other exchange reads today's change at scan time (Europe live in its session, Asia closed).",
            "movers: every non-US name at or over movers_mcap_usd with a change, ordered by region then absolute change (the page sorts).",
            "us_premarket: US names with premarket turnover (premarket_volume x close) at or over us_pre_min_turnover_usd; pre_px = close x "
            "(1 + premarket_change / 100); pre_vs_band from the board's bounce band and kill (a label, not a grade).",
            "pe_fwd reads price_earnings_forward_fy through its substitutes (config/generic_utils/field_substitutes.json).",
        ],
    }
    return {"spec": spec, "regions": regions_rows, "industries": industries, "movers": movers, "us_premarket": us_rows}


def _f(v: Any) -> float | None:
    try:
        return None if v is None or v == "" else float(v)
    except (TypeError, ValueError):
        return None


def summary_line(spec: Mapping[str, Any]) -> str:
    parts = [f"{k}: cw {v.get('cw_chg')} med {v.get('med_chg')} up {v.get('pct_up')}% (n {v.get('n')}/{v.get('n_floor')})"
             for k, v in (spec.get("regions") or {}).items()]
    return (f"global tape {spec.get('run_id')} at {spec.get('scan_utc')}: " + " | ".join(parts)
            + f" | movers {spec.get('n_movers')}, US premarket rows {spec.get('n_us_premarket')}"
            + (f" | US phase {spec['us_phase']}" if spec.get('us_phase') else ""))
