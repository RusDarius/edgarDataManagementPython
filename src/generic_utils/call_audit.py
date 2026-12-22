"""Call audit: every recommendation the decision journal recorded, audited against what followed.

Reads (read-only) the journal (``calls``, ``texts``, ``snaps``), the panel store (``panel`` closes and market caps,
``series`` split / spike flags, ``labels``, ``features``), the briefing packs' discovery tables and, when present, the
outside-flow features. Writes one run folder (DuckDB + CSV + overview.log + queries.txt + highlights.log):

- ``episodes``: one row per recommendation episode (a run of calls on one name in the same family, recipe
  ``families``), with the level it was published at (capital-plan limit, the Reason's band / kill / target, else the pack
  snapshot), entry fill, target or kill first, kill whipsaw, ran away over the entry, excess over the median US store
  name for the same (start, end) pair, signed by the call, at fixed horizons, to the episode end and to today, and a
  verdict label (recipe thresholds).
- ``scorecard`` / ``by_course`` / ``by_grade``: the episodes by era (Cursor agent vs Claude Code agent), family, course.
- ``discovery`` / ``discovery_conv``: what bubbled up (pack lists, lane-book and focus-book lanes): every first day of a
  run on a tag, its excess at 7 / 14 / 28 days and to today, and what the judgment did with it.
- ``missed`` / ``missed_profile`` / ``missed_cats``: the store's largest movers each way and whether we held, bought,
  watched, stood aside, only listed or never saw them, with the pre-move profile (features ranked in the start day).
- ``lift`` / ``lift_q`` / ``call_lift``: which pack reads separated later winners from losers among covered names
  (quintiles within the day) and among our own long / watch episodes (terciles).
- ``calib_decile`` / ``calib_target`` / ``calib_kill``: the model decile and the levels against what happened.
- ``pending``: open episodes not yet resolved, with today's reads, distances and short-volume / insider reads.
- ``adjust``: the measured levers (fill share, run-away, kill whipsaw, target reach, list records, the strongest reads,
  the discovery gap) with their numbers.

Two reads: ``daily.log`` (about 1-3 KB, the Daily's continuity check: target / kill closes and limit fills in the last
sessions, open calls near their kill or target, entries that ran away, limits still waiting with their gap bucket's record)
and ``highlights.log`` (about 10 KB, the deep read with the page).

It does not choose courses, rank names into a composite or change any model or list: verdicts are labels from stated
thresholds, quantile tables are readings, and the levers are numbers whose reading is judgment.
"""

from __future__ import annotations

import json
import math
import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RECIPE = REPO_ROOT / "config" / "generic_utils" / "call_audit.json"
RUNS_ROOT = REPO_ROOT / "logs" / "tradingview_analysis" / "operator_briefing" / "runs"
PACK_RE = re.compile(r"briefing_pack_(\d{8})_(\d{4})_utc")


def load_recipe(path: str | Path | None = None) -> dict[str, Any]:
    return json.loads(Path(path or DEFAULT_RECIPE).read_text(encoding="utf-8"))


def _q(name: str) -> str:
    return '"' + str(name).replace('"', '""') + '"'


def _lit(v: Any) -> str:
    return "'" + str(v).replace("'", "''") + "'"


def _f(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _rows(con: Any, sql: str, params: Sequence[Any] = (), digits: int = 3) -> list[dict[str, Any]]:
    cur = con.execute(sql, list(params))
    names = [d[0] for d in cur.description]
    out = []
    for r in cur.fetchall():
        row = {}
        for k, v in zip(names, r):
            if isinstance(v, float):
                v = round(v, digits) if math.isfinite(v) else None
            row[k] = v
        out.append(row)
    return out


def _bulk_insert(con: Any, table: str, cols: Sequence[str], rows: Sequence[Sequence[Any]]) -> None:
    """One INSERT for many Python rows (DuckDB's executemany goes row by row: 71k discovery tags took 6.6 s, this takes 0.05 s).
    Object columns keep None as NULL (a float column would turn it into NaN)."""
    if not rows:
        return
    import pandas as pd

    con.register("_bulk_rows", pd.DataFrame(list(rows), columns=list(cols), dtype=object))
    try:
        con.execute(f"INSERT INTO {table} SELECT * FROM _bulk_rows")
    finally:
        con.unregister("_bulk_rows")


def _cols(con: Any, catalog: str, table: str) -> set[str]:
    return {r[0] for r in con.execute("SELECT column_name FROM information_schema.columns WHERE table_catalog = ? AND table_name = ?",
                                      [catalog, table]).fetchall()}


# ---------------------------------------------------------------- levels from the call


def _ratio_ok(x: float | None, px: float | None, lo_hi: Sequence[float]) -> bool:
    return x is not None and px is not None and px > 0 and float(lo_hi[0]) <= x / px <= float(lo_hi[1])


def _first(pattern: re.Pattern[str], text: str, px: float | None, lo_hi: Sequence[float]) -> float | None:
    for m in pattern.finditer(text or ""):
        x = _f(m.group(1))
        if _ratio_ok(x, px, lo_hi):
            return x
    return None


def resolve_levels(row: Mapping[str, Any], recipe: Mapping[str, Any]) -> dict[str, Any]:
    """Entry / kill / target for one episode's first call (see recipe ``levels``). Long side for dir +1, short side for -1."""
    lv = recipe.get("levels") or {}
    pats = {k: re.compile(v) for k, v in (lv.get("patterns") or {}).items()}
    text = " ".join(str(row.get(k) or "") for k in ("course", "reason"))
    px = _f(row.get("px0"))
    fam, cls = str(row.get("family") or ""), str(row.get("cls") or "")
    dirn = int((recipe.get("families") or {}).get("dir", {}).get(fam, 1))
    out: dict[str, Any] = {"entry_lo": None, "entry_hi": None, "kill": None, "target": None, "entry_src": "mark", "kill_src": None, "target_src": None}
    entry_fams = set((recipe.get("families") or {}).get("entry_families") or [])
    if fam not in entry_fams or px is None:
        out["entry_src"] = None
        return out
    if dirn > 0:
        if cls != "hold":
            plan = _f(row.get("plan_px"))
            band = None
            for m in pats["band"].finditer(text) if "band" in pats else []:
                a, b = sorted([_f(m.group(1)) or 0.0, _f(m.group(2)) or 0.0])
                if _ratio_ok(b, px, lv.get("entry_hi_ratio") or [0.6, 1.02]):
                    band = (a, b)
                    break
            if _ratio_ok(plan, px, lv.get("entry_hi_ratio") or [0.6, 1.02]):
                out.update(entry_hi=plan, entry_lo=band[0] if band and band[0] <= plan else None, entry_src="plan")
            elif band:
                out.update(entry_lo=band[0], entry_hi=band[1], entry_src="text")
            elif _ratio_ok(_f(row.get("s_band_hi")), px, lv.get("entry_hi_ratio") or [0.6, 1.02]):
                out.update(entry_lo=_f(row.get("s_band_lo")), entry_hi=_f(row.get("s_band_hi")), entry_src="snap")
        k = _first(pats["kill"], text, px, lv.get("kill_ratio") or [0.5, 0.995]) if "kill" in pats else None
        if k is not None:
            out.update(kill=k, kill_src="text")
        elif _ratio_ok(_f(row.get("s_kill")), px, lv.get("kill_ratio") or [0.5, 0.995]):
            out.update(kill=_f(row.get("s_kill")), kill_src="snap")
        t = _first(pats["target"], text, px, lv.get("target_ratio") or [1.005, 3.0]) if "target" in pats else None
        if t is not None:
            out.update(target=t, target_src="text")
        elif _ratio_ok(_f(row.get("s_target")), px, lv.get("target_ratio") or [1.005, 3.0]):
            out.update(target=_f(row.get("s_target")), target_src="snap")
    else:
        for m in pats["band"].finditer(text) if "band" in pats else []:
            a, b = sorted([_f(m.group(1)) or 0.0, _f(m.group(2)) or 0.0])
            if _ratio_ok(a, px, [0.98, 1.6]):
                out.update(entry_lo=a, entry_hi=b, entry_src="text")
                break
        s = _first(pats["stop"], text, px, lv.get("short_stop_ratio") or [1.005, 1.8]) if "stop" in pats else None
        if s is not None:
            out.update(kill=s, kill_src="text")
        c = _first(pats["cover"], text, px, lv.get("short_cover_ratio") or [0.3, 0.995]) if "cover" in pats else None
        if c is not None:
            out.update(target=c, target_src="text")
    return out


# ---------------------------------------------------------------- pieces


def _era_case(recipe: Mapping[str, Any], col: str) -> str:
    parts = []
    for e in recipe.get("eras") or []:
        conds = []
        if e.get("from"):
            conds.append(f"{col} >= DATE {_lit(e['from'])}")
        if e.get("until"):
            conds.append(f"{col} <= DATE {_lit(e['until'])}")
        parts.append(f"WHEN {' AND '.join(conds) or 'TRUE'} THEN {_lit(e['name'])}")
    return f"CASE {' '.join(parts)} ELSE 'other' END" if parts else "'all'"


def _map_case(mapping: Mapping[str, Any], col: str, default: Any, quote: bool = True) -> str:
    parts = [f"WHEN {col} = {_lit(k)} THEN {_lit(v) if quote else v}" for k, v in mapping.items() if not str(k).startswith("_")]
    d = _lit(default) if quote else default
    return f"CASE {' '.join(parts)} ELSE {d} END" if parts else d


def _pack_days(runs_root: Path, since: date) -> list[tuple[date, Path]]:
    """Newest pack per scan day on or after ``since``."""
    best: dict[date, tuple[str, Path]] = {}
    if not runs_root.exists():
        return []
    for p in runs_root.iterdir():
        m = PACK_RE.match(p.name)
        if not m or not p.is_dir():
            continue
        d = datetime.strptime(m.group(1), "%Y%m%d").date()
        if d < since:
            continue
        stamp = m.group(1) + m.group(2)
        if d not in best or stamp > best[d][0]:
            best[d] = (stamp, p)
    return sorted((d, v[1]) for d, v in best.items())


def _pack_tags(runs_root: Path, since: date, sources: Sequence[Mapping[str, Any]]) -> tuple[list[tuple], list[tuple]]:
    import duckdb

    tags: list[tuple] = []
    days: list[tuple] = []
    by_db: dict[str, list[Mapping[str, Any]]] = {}
    for src in sources:  # one connection per database file (lane_book and lane_avoid share one)
        by_db.setdefault(str(src["path"]), []).append(src)
    for d, pack in _pack_days(runs_root, since):
        for rel, srcs in by_db.items():
            db = pack / rel
            if not db.exists():
                continue
            try:
                con = duckdb.connect(str(db), read_only=True)
            except Exception:
                continue
            try:
                for src in srcs:
                    try:
                        rows = con.execute(str(src["sql"])).fetchall()
                    except Exception:  # a pack whose table predates the recipe's SQL: skipped, counted by its absence
                        continue
                    days.append((str(src["name"]), d))
                    split, strip = str(src.get("split") or ","), str(src.get("strip") or "")
                    for sym, raw in rows:
                        for t in str(raw or "").split(split):
                            t = t.strip().strip(strip).strip()
                            if t:
                                tags.append((d, str(sym), str(src["name"]), t))
            finally:
                con.close()
    return tags, days


def _coverage(con: Any, since: date) -> list[tuple[date, str]]:
    """(day, symbol) for every name with a course at the end of each recorded session day: the judgment (or, before day judgments,
    the priors file) each journal session recorded. Bare keys (old priors files) map to the journal's own ids when the ticker is
    unique there. A journal without sessions gives no coverage (episodes then end only on the next call)."""
    from generic_utils.journal import PRIORS_ROOT

    try:
        rows = con.execute(f"SELECT DISTINCT day, judgment FROM j.sessions WHERE judgment IS NOT NULL AND day >= DATE '{since}'").fetchall()
    except Exception:
        return []
    owners: dict[str, set[str]] = {}
    for (sym,) in con.execute("SELECT DISTINCT symbol FROM j.calls").fetchall():
        owners.setdefault(str(sym).split(":")[-1], set()).add(str(sym))
    keys: dict[str, set[str] | None] = {}
    out: set[tuple[date, str]] = set()
    for d, jp in rows:
        if jp not in keys:
            keys[jp] = None
            p = Path(str(jp))
            for cand in ([p] if p.is_absolute() else [REPO_ROOT / p, PRIORS_ROOT / p]):
                if cand.is_file():
                    try:
                        data = json.loads(cand.read_text(encoding="utf-8"))
                        keys[jp] = {str(k) for k in (data.get("courses") or data.get("actions") or {})}
                    except Exception:  # an unreadable file is not a coverage source; that day judges no drop
                        pass
                    break
        for k in keys[jp] or ():
            if ":" in k:
                out.add((d, k))
            elif len(owners.get(k, ())) == 1:
                out.add((d, next(iter(owners[k]))))
    return sorted(out)


# ---------------------------------------------------------------- build


def build_call_audit(recipe: Mapping[str, Any] | None = None, *, journal: str | Path | None = None, store: str | Path | None = None,
                     runs_root: str | Path | None = None, since: str | date | None = None, outside_flow: bool = True) -> dict[str, Any]:
    import duckdb

    from generic_utils.journal import journal_path, load_recipe as journal_recipe
    from generic_utils.panel_store import default_store_path

    t_start = time.perf_counter()
    recipe = dict(recipe or load_recipe())
    jpath = Path(journal) if journal else journal_path(journal_recipe())
    spath = Path(store) if store else default_store_path()
    for p, what in ((jpath, "journal"), (spath, "panel store")):
        if not p.exists():
            raise FileNotFoundError(f"{what} {p} not found")
    since_d = date.fromisoformat(str(since or recipe.get("since") or "2026-09-01"))
    floor = float(2e9 if recipe.get("bench_floor_mcap") is None else recipe["bench_floor_mcap"])  # 0 = no floor
    fam = recipe.get("families") or {}
    ver = recipe.get("verdict") or {}
    tol = int(recipe.get("horizon_tolerance_days") or 4)
    hz = [int(h) for h in recipe.get("horizons") or [7, 14, 28, 56]]
    lo = since_d - timedelta(days=10)

    con = duckdb.connect()
    con.execute(f"ATTACH {_lit(jpath.as_posix())} AS j (READ_ONLY)")
    con.execute(f"ATTACH {_lit(spath.as_posix())} AS st (READ_ONLY)")
    pcols = _cols(con, "st", "panel")
    tables = {r[0] for r in con.execute("SELECT table_name FROM information_schema.tables WHERE table_catalog = 'st'").fetchall()}
    has_series = "series" in tables
    mcap = "p.mcap" if "mcap" in pcols else "NULL"
    ind = "p.ind" if "ind" in pcols else "NULL"
    con.execute(f"""CREATE TEMP TABLE pxs AS
        SELECT p.symbol, p.as_of AS d, p.close::DOUBLE AS close, {mcap}::DOUBLE AS mcap, {ind}::VARCHAR AS ind,
               {'COALESCE(s.split_seq, 0)' if has_series else '0'}::BIGINT AS seq
        FROM st.panel p {'LEFT JOIN st.series s ON s.symbol = p.symbol AND s.as_of = p.as_of' if has_series else ''}
        WHERE p.as_of >= DATE '{lo}' AND p.close > 0 {'AND COALESCE(s.spike_flag, 0) = 0' if has_series else ''}
        QUALIFY row_number() OVER (PARTITION BY p.symbol, p.as_of) = 1""")
    now = con.execute("SELECT max(d) FROM pxs").fetchone()[0]
    if now is None:
        raise ValueError("panel store has no closes in the window")
    con.execute("CREATE TEMP TABLE sdays AS SELECT DISTINCT d FROM pxs ORDER BY d")
    # names the store does not carry (non-US lines): the journal snapshot's close per day
    con.execute(f"""CREATE TEMP TABLE px AS SELECT * FROM pxs UNION ALL
        SELECT s.symbol, s.day, s.close::DOUBLE, s.mcap_b * 1e9, s.ind, 0 FROM j.snaps s
        WHERE s.close > 0 AND s.day >= DATE '{lo}' AND s.symbol NOT IN (SELECT DISTINCT symbol FROM pxs)""")

    # ---- calls -> episodes
    fam_case = _map_case(fam.get("map") or {}, "c.cls", "other")
    era0 = _era_case(recipe, "d_call")
    con.execute(f"""CREATE TEMP TABLE c0 AS
        SELECT c.session_id, c.day, c.ts, c.symbol, c.course, c.cls, c.grade, c.horizon, c.px::DOUBLE AS px, c.plan_px::DOUBLE AS plan_px,
               c.plan_usd::DOUBLE AS plan_usd, c.band_lo::DOUBLE AS band_lo, c.band_hi::DOUBLE AS band_hi, c.kill::DOUBLE AS kill,
               c.target::DOUBLE AS target, t.text AS reason, {fam_case} AS family
        FROM j.calls c LEFT JOIN j.texts t USING (text_id) WHERE c.day >= DATE '{since_d}'""")
    # The journal writes a call only when a course changes, so a name the judgment stops carrying keeps its last call open and a
    # name re-published with the same course writes nothing. Coverage (the courses of each session day) closes the first and
    # re-opens the second: drop_day = the first coverage day after the call (before the next call) absent for `absent_days`
    # coverage days in a row (or absent on the newest); a later coverage day with the name back adds a re-add call (same course).
    cvr = recipe.get("coverage") or {}
    con.execute("ALTER TABLE c0 ADD COLUMN readd BOOLEAN DEFAULT FALSE")
    con.execute("ALTER TABLE c0 ADD COLUMN drop_day DATE")
    con.execute("CREATE TEMP TABLE cover (day DATE, symbol VARCHAR)")
    if cvr.get("enabled", True):
        _bulk_insert(con, "cover", ["day", "symbol"], _coverage(con, since_d))
    n_cover_days = con.execute("SELECT count(DISTINCT day) FROM cover").fetchone()[0]
    if n_cover_days:
        need = max(int(cvr.get("absent_days") or 2), 1)
        con.execute("""CREATE TEMP TABLE cflag AS SELECT s.symbol, d.day, cv.symbol IS NOT NULL AS inn
            FROM (SELECT DISTINCT symbol FROM c0) s CROSS JOIN (SELECT DISTINCT day FROM cover) d
            LEFT JOIN cover cv ON cv.symbol = s.symbol AND cv.day = d.day""")
        rest = " AND ".join(f"COALESCE(NOT lead(inn, {i}) OVER w, TRUE)" for i in range(1, need)) or "TRUE"
        con.execute(f"""CREATE TEMP TABLE zout AS SELECT symbol, day FROM (SELECT symbol, day, inn, {rest} AS rest FROM cflag
            WINDOW w AS (PARTITION BY symbol ORDER BY day)) WHERE NOT inn AND rest""")

        def drops() -> None:
            con.execute("""CREATE OR REPLACE TEMP TABLE _cd AS SELECT c.session_id, c.symbol, c.next_day, min(z.day) AS drop_day
                FROM (SELECT session_id, symbol, day, lead(day) OVER (PARTITION BY symbol ORDER BY ts, session_id) AS next_day FROM c0) c
                JOIN zout z ON z.symbol = c.symbol AND z.day > c.day AND (c.next_day IS NULL OR z.day < c.next_day) GROUP BY ALL""")

        for _ in range(int(cvr.get("max_readds") or 20)):
            drops()
            con.execute("""CREATE OR REPLACE TEMP TABLE _cr AS SELECT d.session_id, d.symbol, min(f.day) AS readd_day FROM _cd d
                JOIN cflag f ON f.symbol = d.symbol AND f.inn AND f.day > d.drop_day AND (d.next_day IS NULL OR f.day < d.next_day) GROUP BY ALL""")
            if not con.execute("SELECT count(*) FROM _cr").fetchone()[0]:
                break
            con.execute("""INSERT INTO c0 SELECT c.* REPLACE ('readd_' || strftime(r.readd_day, '%Y%m%d') || '_' || c.session_id AS session_id,
                    r.readd_day AS day, r.readd_day::TIMESTAMP + INTERVAL 21 HOUR AS ts, NULL::DOUBLE AS px, TRUE AS readd, NULL::DATE AS drop_day)
                FROM c0 c JOIN _cr r ON r.session_id = c.session_id AND r.symbol = c.symbol""")
        drops()
        con.execute("UPDATE c0 SET drop_day = d.drop_day FROM _cd d WHERE d.session_id = c0.session_id AND d.symbol = c0.symbol")
    con.execute("""CREATE TEMP TABLE c2 AS SELECT *, sum(brk) OVER (PARTITION BY symbol ORDER BY ts, session_id ROWS UNBOUNDED PRECEDING) AS ep
        FROM (SELECT *, CASE WHEN family IS DISTINCT FROM lag(family) OVER w OR lag(drop_day) OVER w IS NOT NULL THEN 1 ELSE 0 END AS brk
              FROM c0 WINDOW w AS (PARTITION BY symbol ORDER BY ts, session_id))""")
    con.execute("""CREATE TEMP TABLE ep0 AS
        SELECT symbol || '#' || ep AS eid, symbol, ep, family, min(day) AS d_call, min(ts) AS ts0, count(*) FILTER (WHERE NOT readd) AS n_calls,
               arg_max_null(drop_day, ts) AS drop_day, arg_min(readd, ts) AS from_readd,
               arg_min_null(course, ts) AS course, arg_min_null(cls, ts) AS cls, arg_min_null(grade, ts) AS grade,
               arg_min_null(horizon, ts) AS horizon, arg_min_null(px, ts) AS px_call, arg_min_null(plan_px, ts) AS plan_px,
               arg_min_null(plan_usd, ts) AS plan_usd, arg_min_null(band_lo, ts) AS s_band_lo, arg_min_null(band_hi, ts) AS s_band_hi,
               arg_min_null(kill, ts) AS s_kill, arg_min_null(target, ts) AS s_target, arg_min_null(reason, ts) AS reason,
               arg_max_null(course, ts) AS last_course, max(day) AS last_call_day, arg_max_null(reason, ts) AS last_reason
        FROM c2 GROUP BY symbol, ep, family""")
    con.execute("""CREATE TEMP TABLE ep0f AS SELECT e.eid, y.d AS d_first, y.close AS c_first, y.seq AS seq_first, y.ind AS ind_first, y.mcap AS mcap_first
        FROM ep0 e ASOF LEFT JOIN px y ON y.symbol = e.symbol AND e.d_call <= y.d""")
    con.execute(f"""CREATE TEMP TABLE ep1 AS
        SELECT e.*, COALESCE(e.drop_day, lead(e.d_call) OVER (PARTITION BY e.symbol ORDER BY e.ep)) AS end_day,
               CASE WHEN e.drop_day IS NOT NULL THEN 'dropped' WHEN lead(e.d_call) OVER (PARTITION BY e.symbol ORDER BY e.ep) IS NOT NULL
                    THEN 'next_call' END AS end_kind, {era0} AS era,
               COALESCE(x.d, CASE WHEN f.d_first <= e.d_call + {tol} THEN f.d_first END) AS sd0,
               x.close AS px_store0, COALESCE(x.seq, f.seq_first, 0) AS seq0, COALESCE(x.ind, f.ind_first) AS ind0,
               COALESCE(x.mcap, f.mcap_first) AS mcap0,
               COALESCE(e.px_call, x.close, CASE WHEN f.d_first <= e.d_call + {tol} THEN f.c_first END) AS px0,
               CASE WHEN e.px_call IS NOT NULL THEN 'call' WHEN x.close IS NOT NULL THEN 'close'
                    WHEN f.d_first <= e.d_call + {tol} THEN 'first_close' END AS px0_src,
               {_map_case(fam.get('dir') or {}, 'e.family', 1, quote=False)} AS dir,
               {_map_case(fam.get('sign') or {}, 'e.family', 0, quote=False)} AS sign
        FROM ep0 e ASOF LEFT JOIN px x ON x.symbol = e.symbol AND e.d_call >= x.d LEFT JOIN ep0f f USING (eid)""")
    lv_rows = []
    for r in _rows(con, "SELECT eid, family, cls, course, px0, plan_px, s_band_lo, s_band_hi, s_kill, s_target, reason FROM ep1", digits=6):
        lv = resolve_levels(r, recipe)
        lv_rows.append([r["eid"], lv["entry_lo"], lv["entry_hi"], lv["kill"], lv["target"], lv["entry_src"], lv["kill_src"], lv["target_src"]])
    con.execute("CREATE TEMP TABLE lv (eid VARCHAR, entry_lo DOUBLE, entry_hi DOUBLE, kill DOUBLE, target DOUBLE, entry_src VARCHAR, "
                "kill_src VARCHAR, target_src VARCHAR)")
    _bulk_insert(con, "lv", ["eid", "entry_lo", "entry_hi", "kill", "target", "entry_src", "kill_src", "target_src"], lv_rows)
    con.execute(f"""CREATE TEMP TABLE ep2 AS
        SELECT e.*, l.entry_lo, l.entry_hi, l.kill, l.target, l.entry_src, l.kill_src, l.target_src,
               CASE WHEN e.dir > 0 THEN l.entry_hi ELSE l.entry_lo END AS entry_edge,
               e.end_day IS NULL AS open, COALESCE(e.end_day, DATE '{now}') AS d_stop
        FROM ep1 e LEFT JOIN lv l USING (eid)""")
    con.execute("""CREATE TEMP TABLE path AS
        SELECT e.eid, p.d, p.close FROM ep2 e JOIN px p ON p.symbol = e.symbol AND p.d > e.d_call AND p.d <= e.d_stop AND p.seq = e.seq0""")
    con.execute("""CREATE TEMP TABLE fl AS
        SELECT e.eid,
               CASE WHEN e.entry_src IS NULL OR e.entry_edge IS NULL OR e.dir * e.px0 <= e.dir * e.entry_edge THEN e.d_call
                    ELSE min(p.d) FILTER (WHERE e.dir * p.close <= e.dir * e.entry_edge) END AS fill_day,
               (e.entry_src IS NULL OR e.entry_edge IS NULL OR e.dir * e.px0 <= e.dir * e.entry_edge) AS at_mark
        FROM ep2 e LEFT JOIN path p ON p.eid = e.eid GROUP BY e.eid, e.entry_src, e.entry_edge, e.dir, e.px0, e.d_call""")
    con.execute("""CREATE TEMP TABLE pm AS
        SELECT e.eid, f.fill_day, f.at_mark,
               CASE WHEN f.fill_day IS NULL THEN NULL WHEN f.at_mark THEN e.px0 ELSE e.entry_edge END AS fill_px,
               max(p.close) FILTER (WHERE f.fill_day IS NULL OR p.d < f.fill_day) AS pre_max,
               min(p.close) FILTER (WHERE f.fill_day IS NULL OR p.d < f.fill_day) AS pre_min,
               min(p.d) FILTER (WHERE p.d >= f.fill_day AND e.kill IS NOT NULL AND e.dir * p.close < e.dir * e.kill) AS kill_day,
               min(p.d) FILTER (WHERE p.d >= f.fill_day AND e.target IS NOT NULL AND e.dir * p.close >= e.dir * e.target) AS tgt_day,
               max(p.close) FILTER (WHERE p.d >= f.fill_day) AS post_max, min(p.close) FILTER (WHERE p.d >= f.fill_day) AS post_min,
               max(p.close) AS path_max, min(p.close) AS path_min, arg_max(p.close, p.d) AS close_end, max(p.d) AS d_end_px, count(p.d) AS n_path
        FROM ep2 e JOIN fl f USING (eid) LEFT JOIN path p ON p.eid = e.eid GROUP BY e.eid, f.fill_day, f.at_mark, e.px0, e.entry_edge""")
    # fixed horizons from the call (independent of the episode end), first close at or after call + h within the tolerance
    hsel = []
    for h in hz:
        con.execute(f"""CREATE TEMP TABLE h{h} AS SELECT e.eid, x.d AS d_h, x.close AS c_h
            FROM (SELECT eid, symbol, seq0, d_call + {h} AS dh FROM ep2) e
            ASOF LEFT JOIN px x ON x.symbol = e.symbol AND x.seq = e.seq0 AND e.dh <= x.d""")
        hsel.append(f"CASE WHEN h{h}.d_h <= e.d_call + {h + tol} AND h{h}.d_h <= DATE '{now}' THEN h{h}.d_h END AS d_{h}")
        hsel.append(f"CASE WHEN h{h}.d_h <= e.d_call + {h + tol} AND h{h}.d_h <= DATE '{now}' THEN h{h}.c_h END AS c_{h}")
    hjoin = " ".join(f"LEFT JOIN h{h} USING (eid)" for h in hz)
    con.execute("CREATE TEMP TABLE lastpx AS SELECT symbol, seq, arg_max(close, d) AS close_now, max(d) AS d_now_px FROM px GROUP BY symbol, seq")
    # after a kill close: the close whipsaw_days later (or the newest) and the best close in between, whatever the episode did next
    wd = int(ver.get("whipsaw_days") or 28)
    con.execute(f"""CREATE TEMP TABLE pk AS SELECT k.eid, x.d AS d_pk, x.close AS c_pk,
            (SELECT max(p.close) FROM px p WHERE p.symbol = k.symbol AND p.seq = k.seq0 AND p.d > k.kill_day AND p.d <= k.kill_day + {wd}) AS pk_max,
            (SELECT min(p.close) FROM px p WHERE p.symbol = k.symbol AND p.seq = k.seq0 AND p.d > k.kill_day AND p.d <= k.kill_day + {wd}) AS pk_min
        FROM (SELECT e.eid, e.symbol, e.seq0, m.kill_day, m.kill_day + {wd} AS dk FROM ep2 e JOIN pm m USING (eid) WHERE m.kill_day IS NOT NULL) k
        ASOF LEFT JOIN px x ON x.symbol = k.symbol AND x.seq = k.seq0 AND k.dk <= x.d""")
    con.execute(f"""CREATE TEMP TABLE ep3a AS SELECT e.*, m.* EXCLUDE (eid), {', '.join(hsel)}, l.close_now, l.d_now_px,
            CASE WHEN m.kill_day IS NOT NULL THEN COALESCE(pk.c_pk, l.close_now) END AS c_post_kill,
            CASE WHEN m.kill_day IS NOT NULL THEN COALESCE(pk.d_pk, l.d_now_px) END AS d_post_kill,
            CASE WHEN e.dir > 0 THEN pk.pk_max ELSE pk.pk_min END AS c_post_kill_best
        FROM ep2 e JOIN pm m USING (eid) {hjoin}
        LEFT JOIN lastpx l ON l.symbol = e.symbol AND l.seq = e.seq0 LEFT JOIN pk USING (eid)""")
    # store days for every end point, so the benchmark joins on equality
    smap = " ".join(f"ASOF LEFT JOIN sdays z{h} ON e.d_{h} >= z{h}.d" for h in hz)
    con.execute(f"""CREATE TEMP TABLE ep3 AS SELECT e.*, ze.d AS sd_end, zf.d AS sd_fill, {', '.join(f'z{h}.d AS sd_{h}' for h in hz)}
        FROM ep3a e ASOF LEFT JOIN sdays ze ON e.d_end_px >= ze.d ASOF LEFT JOIN sdays zf ON e.fill_day >= zf.d {smap}""")

    # ---- what bubbled up (tags) and the movers: collect their (start, end) pairs before the one benchmark pass
    disc = recipe.get("discovery") or {}
    con.execute("CREATE TEMP TABLE tags (day DATE, symbol VARCHAR, source VARCHAR, tag VARCHAR)")
    con.execute("CREATE TEMP TABLE srcdays (source VARCHAR, day DATE)")
    if disc.get("journal_lists", True):
        con.execute(f"""INSERT INTO tags SELECT s.day, s.symbol, 'pack_list', trim(t.tag) FROM j.snaps s,
            unnest(string_split(COALESCE(s.lists, ''), ';')) AS t(tag) WHERE trim(t.tag) <> '' AND s.day >= DATE '{since_d}'""")
        con.execute(f"INSERT INTO srcdays SELECT DISTINCT 'pack_list', day FROM j.snaps WHERE day >= DATE '{since_d}'")
    ptags, pdays = _pack_tags(Path(runs_root) if runs_root else RUNS_ROOT, since_d, disc.get("pack_sources") or [])
    _bulk_insert(con, "tags", ["day", "symbol", "source", "tag"], ptags)
    _bulk_insert(con, "srcdays", ["source", "day"], pdays)
    con.execute("""CREATE TEMP TABLE ent AS SELECT * FROM (
            SELECT t.*, x.k, lag(x.k) OVER (PARTITION BY t.source, t.tag, t.symbol ORDER BY t.day) AS kprev
            FROM (SELECT DISTINCT * FROM tags) t
            JOIN (SELECT source, day, dense_rank() OVER (PARTITION BY source ORDER BY day) AS k FROM (SELECT DISTINCT * FROM srcdays)) x
              USING (source, day))
        WHERE kprev IS NULL OR k - kprev > 1""")
    con.execute("""CREATE TEMP TABLE ent1 AS SELECT e.*, x.d AS sd0, x.close AS c0, x.seq AS seq0 FROM ent e
        ASOF LEFT JOIN pxs x ON x.symbol = e.symbol AND e.day >= x.d""")

    mis = recipe.get("missed") or {}
    mfloor = float(5e8 if mis.get("floor_mcap") is None else mis["floor_mcap"])
    ntop = int(mis.get("top") or 60)
    lcols = _cols(con, "st", "labels")
    con.execute("CREATE TEMP TABLE movers (win VARCHAR, days INTEGER, side VARCHAR, symbol VARCHAR, s DATE, e DATE, r DOUBLE, rk INTEGER)")
    for w in mis.get("windows") or []:
        name = str(w["name"])
        if w.get("kind") == "label" and str(w.get("label")) in lcols:
            lab, days = str(w["label"]), int(w.get("days") or 28)
            con.execute(f"""CREATE OR REPLACE TEMP TABLE _bw AS SELECT l.symbol, arg_max(l.as_of, l.{lab}) AS s_up, max(l.{lab}) AS r_up,
                    arg_min(l.as_of, l.{lab}) AS s_dn, min(l.{lab}) AS r_dn
                FROM st.labels l JOIN pxs p ON p.symbol = l.symbol AND p.d = l.as_of AND p.mcap >= {mfloor}
                WHERE l.as_of >= DATE '{since_d}' AND l.{lab} IS NOT NULL GROUP BY l.symbol""")
            for side, s, r, order in (("up", "s_up", "r_up", "DESC"), ("down", "s_dn", "r_dn", "ASC")):
                con.execute(f"""INSERT INTO movers SELECT {_lit(name)}, {days}, '{side}', symbol, {s}, NULL, {r},
                        row_number() OVER (ORDER BY {r} {order}) FROM _bw QUALIFY row_number() OVER (ORDER BY {r} {order}) <= {ntop}""")
            con.execute(f"""UPDATE movers SET e = (SELECT min(x.d) FROM pxs x WHERE x.symbol = movers.symbol AND x.d >= movers.s + {days})
                WHERE win = {_lit(name)}""")
        elif w.get("kind") == "period":
            start = con.execute(f"SELECT min(d) FROM sdays WHERE d >= DATE {_lit(w.get('start') or str(since_d))}").fetchone()[0]
            if start is None:
                continue
            days = (now - start).days
            con.execute(f"""CREATE OR REPLACE TEMP TABLE _bw AS SELECT a.symbol, (b.close / a.close - 1) * 100 AS r FROM pxs a
                JOIN pxs b ON b.symbol = a.symbol AND b.d = DATE '{now}' AND b.seq = a.seq
                WHERE a.d = DATE '{start}' AND a.mcap >= {mfloor}""")
            for side, order in (("up", "DESC"), ("down", "ASC")):
                con.execute(f"""INSERT INTO movers SELECT {_lit(name)}, {days}, '{side}', symbol, DATE '{start}', DATE '{now}', r,
                        row_number() OVER (ORDER BY r {order}) FROM _bw QUALIFY row_number() OVER (ORDER BY r {order}) <= {ntop}""")

    # ---- the benchmark: median US store name ($ floor at the start) between every (start, end) pair the tables need
    con.execute(f"""CREATE TEMP TABLE pairs AS SELECT DISTINCT a, b FROM (
            SELECT sd0 AS a, sd_end AS b FROM ep3 UNION ALL SELECT sd_fill, sd_end FROM ep3 UNION ALL SELECT sd0, DATE '{now}' FROM ep3
            UNION ALL SELECT sd_fill, DATE '{now}' FROM ep3 UNION ALL SELECT sd0, DATE '{now}' FROM ent1 UNION ALL SELECT s, e FROM movers
            {' '.join(f'UNION ALL SELECT sd0, sd_{h} FROM ep3' for h in hz)})
        WHERE a IS NOT NULL AND b IS NOT NULL AND b >= a""")
    con.execute(f"""CREATE TEMP TABLE bench AS SELECT pr.a, pr.b, median((y.close / x.close - 1) * 100) AS m, count(*) AS n_bench
        FROM pairs pr JOIN pxs x ON x.d = pr.a AND x.mcap >= {floor} JOIN pxs y ON y.symbol = x.symbol AND y.d = pr.b AND y.seq = x.seq
        GROUP BY pr.a, pr.b""")

    def bm(a: str, b: str, alias: str) -> str:
        return f"LEFT JOIN bench {alias} ON {alias}.a = {a} AND {alias}.b = {b}"

    win, loss = float(ver.get("win_pp", 5)), float(ver.get("loss_pp", -5))
    ran, mind, whip = float(ver.get("ran_away_pct", 5)), int(ver.get("min_days", 7)), float(ver.get("whipsaw_pct", 3))
    entry_fams = ", ".join(_lit(x) for x in fam.get("entry_families") or ["long", "watch", "short", "short_watch"])
    hcols, hjoins = [], []
    for h in hz:
        hcols += [f"round((e.c_{h} / e.px0 - 1) * 100, 3) AS ret_{h}", f"round((e.c_{h} / e.px0 - 1) * 100 - b{h}.m, 3) AS fx_{h}",
                  f"round(CASE WHEN e.sign <> 0 THEN e.sign ELSE e.dir END * ((e.c_{h} / e.px0 - 1) * 100 - b{h}.m), 3) AS sfx_{h}"]
        hjoins.append(bm("e.sd0", f"e.sd_{h}", f"b{h}"))
    con.execute(f"""CREATE TEMP TABLE episodes_raw AS SELECT e.*,
            round((e.close_end / e.px0 - 1) * 100, 3) AS ret_end, round((e.close_end / e.px0 - 1) * 100 - be.m, 3) AS fx_end,
            round(CASE WHEN e.sign <> 0 THEN e.sign ELSE e.dir END * ((e.close_end / e.px0 - 1) * 100 - be.m), 3) AS sfx_end,
            round((e.close_end / e.fill_px - 1) * 100, 3) AS ret_fill_end,
            round(CASE WHEN e.family IN ({entry_fams}) THEN e.dir * ((e.close_end / e.fill_px - 1) * 100 - bf.m) END, 3) AS dfx_fill_end,
            round((e.close_now / e.px0 - 1) * 100, 3) AS ret_now, round((e.close_now / e.px0 - 1) * 100 - bn.m, 3) AS fx_now,
            round(CASE WHEN e.family NOT IN ({entry_fams}) THEN NULL WHEN e.fill_day IS NULL THEN 0
                       ELSE e.dir * ((e.close_now / e.fill_px - 1) * 100 - bfn.m) END, 3) AS lim_dfx_now,
            round((e.px0 / e.entry_edge - 1) * 100 * e.dir, 3) AS entry_gap_pct,
            round(CASE WHEN e.sign <> 0 THEN e.sign ELSE e.dir END * ((e.close_now / e.px0 - 1) * 100 - bn.m), 3) AS sfx_now,
            {', '.join(hcols)},
            e.d_end_px - e.d_call AS days_end, DATE '{now}' - e.d_call AS days_now,
            CASE WHEN e.fill_day IS NOT NULL THEN e.fill_day - e.d_call END AS days_to_fill,
            CASE WHEN e.tgt_day IS NOT NULL THEN e.tgt_day - e.d_call END AS days_to_target,
            CASE WHEN e.kill_day IS NOT NULL THEN e.kill_day - e.d_call END AS days_to_kill,
            round(CASE WHEN e.dir > 0 THEN (e.post_max / e.fill_px - 1) * 100 ELSE (1 - e.post_min / e.fill_px) * 100 END, 3) AS mfe,
            round(CASE WHEN e.dir > 0 THEN (e.post_min / e.fill_px - 1) * 100 ELSE (1 - e.post_max / e.fill_px) * 100 END, 3) AS mae,
            round(CASE WHEN e.entry_edge IS NULL OR e.at_mark THEN NULL WHEN e.dir > 0 THEN (e.pre_max / e.px0 - 1) * 100
                       ELSE (1 - e.pre_min / e.px0) * 100 END, 3) AS ran_pct,
            round(e.dir * (e.target / COALESCE(e.fill_px, e.px0) - 1) * 100, 3) AS target_dist_pct,
            round(e.dir * (1 - e.kill / COALESCE(e.fill_px, e.px0)) * 100, 3) AS kill_dist_pct,
            (e.kill_day IS NOT NULL AND e.c_post_kill IS NOT NULL AND e.dir * (e.c_post_kill / e.kill - 1) * 100 >= {whip}) AS whipsaw,
            round(e.dir * (e.c_post_kill / e.kill - 1) * 100, 3) AS post_kill_ret, e.d_post_kill - e.kill_day AS post_kill_days,
            round(e.dir * (e.c_post_kill_best / e.kill - 1) * 100, 3) AS post_kill_best,
            round(be.m, 3) AS bench_end
        FROM ep3 e {bm('e.sd0', 'e.sd_end', 'be')} {bm('e.sd_fill', 'e.sd_end', 'bf')}
        {bm('e.sd0', f"DATE '{now}'", 'bn')} {bm('e.sd_fill', f"DATE '{now}'", 'bfn')} {' '.join(hjoins)}""")
    con.execute(f"""CREATE TEMP TABLE episodes AS SELECT *,
            CASE
              WHEN NOT open AND end_day <= d_call THEN 'SUPERSEDED'
              WHEN px0 IS NULL THEN 'NO_PRICE'
              WHEN NOT open AND close_end IS NULL THEN 'NO_PATH'
              WHEN family IN ({entry_fams}) THEN CASE
                  WHEN fill_day IS NULL THEN CASE WHEN ran_pct >= {ran} THEN 'RAN_AWAY' WHEN open THEN 'WAITING' ELSE 'NO_FILL' END
                  WHEN tgt_day IS NOT NULL AND (kill_day IS NULL OR tgt_day <= kill_day) THEN 'TARGET'
                  WHEN kill_day IS NOT NULL THEN 'KILLED'
                  WHEN open AND days_end < {mind} THEN 'PENDING'
                  WHEN dfx_fill_end >= {win} THEN 'WORKED'
                  WHEN dfx_fill_end <= {loss} THEN 'FAILED'
                  WHEN open OR dfx_fill_end IS NULL THEN 'PENDING' ELSE 'FLAT' END
              WHEN family IN ('avoid', 'reduce') THEN CASE
                  WHEN open AND COALESCE(days_end, 0) < {mind} THEN 'PENDING'
                  WHEN sfx_end >= {win} THEN 'AVOIDED_LOSS'
                  WHEN sfx_end <= {loss} THEN 'MISSED_GAIN'
                  WHEN open OR sfx_end IS NULL THEN 'PENDING' ELSE 'FLAT' END
              ELSE CASE WHEN fx_end >= {win} THEN 'WORKED' WHEN fx_end <= {loss} THEN 'FAILED' WHEN open THEN 'PENDING' ELSE 'FLAT' END
            END AS verdict
        FROM episodes_raw""")
    oc = {k: v for k, v in (ver.get("outcome") or {}).items() if not k.startswith("_")}
    con.execute("ALTER TABLE episodes ADD COLUMN outcome VARCHAR")
    con.execute(f"UPDATE episodes SET outcome = {_map_case(oc, 'verdict', 'FLAT')}")
    con.execute("ALTER TABLE episodes ADD COLUMN course_key VARCHAR")
    con.execute(r"UPDATE episodes SET course_key = trim(regexp_replace(upper(course), '\s*[\(\[].*$', ''))")

    out: dict[str, Any] = {}
    hcols_out = []
    for h in hz:
        hcols_out += [f"ret_{h}", f"fx_{h}", f"sfx_{h}"]
    out["episodes"] = _rows(con, f"""SELECT eid, symbol, era, family, cls, course, course_key, grade, horizon, d_call, end_day, end_kind, from_readd, open,
            n_calls, last_course,
            round(px0, 4) AS px0, round(entry_lo, 4) AS entry_lo, round(entry_hi, 4) AS entry_hi, entry_src, round(kill, 4) AS kill, kill_src,
            round(target, 4) AS target, target_src, plan_usd, verdict, outcome, fill_day, days_to_fill, at_mark, round(fill_px, 4) AS fill_px,
            tgt_day, days_to_target, kill_day, days_to_kill, whipsaw, post_kill_ret, post_kill_days, post_kill_best, ran_pct, target_dist_pct, kill_dist_pct, mfe, mae,
            round(close_end, 4) AS close_end, days_end, ret_end, fx_end, sfx_end, ret_fill_end, dfx_fill_end, bench_end, entry_gap_pct, lim_dfx_now,
            {', '.join(hcols_out)}, round(close_now, 4) AS close_now, days_now, ret_now, fx_now, sfx_now, ind0 AS ind,
            round(mcap0 / 1e9, 2) AS mcap_b, left(reason, 260) AS reason
        FROM episodes ORDER BY d_call, symbol""")

    # ---- scorecards
    def score_cols() -> str:
        live = "verdict <> 'SUPERSEDED'"
        cols = [f"count(*) FILTER (WHERE {live}) AS n", f"count(DISTINCT symbol) FILTER (WHERE {live}) AS n_names",
                "count(*) FILTER (WHERE outcome = 'HELD') AS held", "count(*) FILTER (WHERE outcome = 'FAILED') AS failed",
                "count(*) FILTER (WHERE outcome = 'MISSED') AS missed", "count(*) FILTER (WHERE outcome = 'OPEN') AS open_n",
                "count(*) FILTER (WHERE outcome = 'FLAT') AS flat",
                "round(count(*) FILTER (WHERE outcome = 'HELD') / nullif(count(*) FILTER (WHERE outcome IN ('HELD', 'FAILED', 'MISSED')), 0), 3) AS held_share_closed",
                f"round(avg(sfx_end) FILTER (WHERE {live}), 2) AS sfx_end_mean", f"round(median(sfx_end) FILTER (WHERE {live}), 2) AS sfx_end_med",
                f"round(avg(CASE WHEN sfx_end > 0 THEN 1.0 WHEN sfx_end IS NOT NULL THEN 0.0 END) FILTER (WHERE {live}), 3) AS sfx_end_hit",
                f"round(avg(sfx_now) FILTER (WHERE {live}), 2) AS sfx_now_mean", f"round(median(days_end) FILTER (WHERE {live}), 1) AS days_end_med"]
        for h in hz:
            cols += [f"count(sfx_{h}) FILTER (WHERE {live}) AS n_{h}", f"round(avg(sfx_{h}) FILTER (WHERE {live}), 2) AS sfx_{h}_mean",
                     f"round(avg(CASE WHEN sfx_{h} > 0 THEN 1.0 WHEN sfx_{h} IS NOT NULL THEN 0.0 END) FILTER (WHERE {live}), 3) AS sfx_{h}_hit"]
        cols += ["count(entry_edge) FILTER (WHERE NOT at_mark OR at_mark IS NULL) AS n_limit",
                 "round(avg(CASE WHEN fill_day IS NOT NULL THEN 1.0 ELSE 0.0 END) FILTER (WHERE entry_edge IS NOT NULL AND NOT COALESCE(at_mark, FALSE) AND verdict <> 'SUPERSEDED'), 3) AS fill_share",
                 "round(avg(CASE WHEN verdict = 'RAN_AWAY' THEN 1.0 ELSE 0.0 END) FILTER (WHERE entry_edge IS NOT NULL AND NOT COALESCE(at_mark, FALSE) AND verdict <> 'SUPERSEDED'), 3) AS ran_away_share",
                 "round(median(ran_pct) FILTER (WHERE verdict = 'RAN_AWAY'), 2) AS ran_away_med_pct",
                 "count(target) FILTER (WHERE fill_day IS NOT NULL) AS n_target",
                 "round(avg(CASE WHEN tgt_day IS NOT NULL THEN 1.0 ELSE 0.0 END) FILTER (WHERE target IS NOT NULL AND fill_day IS NOT NULL), 3) AS target_share",
                 "count(kill) FILTER (WHERE fill_day IS NOT NULL) AS n_kill",
                 "round(avg(CASE WHEN kill_day IS NOT NULL THEN 1.0 ELSE 0.0 END) FILTER (WHERE kill IS NOT NULL AND fill_day IS NOT NULL), 3) AS kill_share",
                 "round(avg(CASE WHEN whipsaw THEN 1.0 ELSE 0.0 END) FILTER (WHERE kill_day IS NOT NULL), 3) AS whipsaw_share",
                 "round(median(post_kill_ret) FILTER (WHERE kill_day IS NOT NULL), 2) AS post_kill_ret_med",
                 "round(median(mfe), 2) AS mfe_med", "round(median(mae), 2) AS mae_med"]
        return ", ".join(cols)

    out["scorecard"] = _rows(con, f"""SELECT COALESCE(era, 'all') AS era, COALESCE(family, 'all') AS family, {score_cols()}
        FROM episodes GROUP BY GROUPING SETS ((era, family), (era), (family), ()) ORDER BY era NULLS FIRST, family NULLS FIRST""")
    out["by_course"] = _rows(con, f"""SELECT era, family, course_key, {score_cols()} FROM episodes GROUP BY era, family, course_key
        HAVING count(*) >= 2 ORDER BY era, family, n DESC""")
    out["by_grade"] = _rows(con, f"""SELECT era, family, COALESCE(grade, '-') AS grade, {score_cols()} FROM episodes GROUP BY era, family, grade
        ORDER BY era, family, grade""")
    out["verdicts"] = _rows(con, """SELECT era, family, verdict, outcome, count(*) AS n, count(DISTINCT symbol) AS n_names,
            round(avg(sfx_end), 2) AS sfx_end_mean, round(avg(dfx_fill_end), 2) AS dfx_fill_end_mean, round(median(days_end), 1) AS days_end_med
        FROM episodes GROUP BY ALL ORDER BY era, family, n DESC""")

    # ---- discovery
    lab_h = [h for h in recipe.get("lift", {}).get("horizons", [7, 14, 28]) if f"fwd_{h}d" in lcols]
    con.execute(f"""CREATE TEMP TABLE lbench AS SELECT l.as_of, {', '.join(f'median(l.fwd_{h}d) AS m{h}' for h in lab_h) or 'NULL AS m_none'}
        FROM st.labels l JOIN pxs p ON p.symbol = l.symbol AND p.d = l.as_of AND p.mcap >= {floor}
        WHERE l.as_of >= DATE '{lo}' GROUP BY l.as_of""")
    lsel = ", ".join(f"CASE WHEN e.day - l.as_of <= {tol} THEN l.fwd_{h}d - lb.m{h} END AS fx{h}" for h in lab_h) or "NULL AS fx_none"
    conv_days = int(disc.get("conv_days") or 7)
    era_e = _era_case(recipe, "e.day")
    con.execute(f"""CREATE TEMP TABLE ent2 AS SELECT e.*, {era_e} AS era, {lsel},
            (y.close / e.c0 - 1) * 100 - bn.m AS fx_now, DATE '{now}' - e.day AS days_now,
            COALESCE((SELECT arg_min(c.family, c.ts) FROM c0 c WHERE c.symbol = e.symbol AND c.day >= e.day AND c.day <= e.day + {conv_days}),
                     (SELECT CASE WHEN arg_max_null(c.drop_day, c.ts) IS NULL OR arg_max_null(c.drop_day, c.ts) > e.day THEN arg_max(c.family, c.ts) END
                      FROM c0 c WHERE c.symbol = e.symbol AND c.day < e.day), 'none') AS conv
        FROM ent1 e
        ASOF LEFT JOIN st.labels l ON l.symbol = e.symbol AND e.day >= l.as_of
        LEFT JOIN lbench lb ON lb.as_of = l.as_of
        LEFT JOIN pxs y ON y.symbol = e.symbol AND y.d = DATE '{now}' AND y.seq = e.seq0
        LEFT JOIN bench bn ON bn.a = e.sd0 AND bn.b = DATE '{now}'""")

    def disc_cols() -> str:
        cols = ["count(*) AS n_entries", "count(DISTINCT symbol) AS n_names", "count(DISTINCT day) AS n_days", "min(day) AS first_day", "max(day) AS last_day"]
        for h in lab_h:
            cols += [f"count(fx{h}) AS n_{h}", f"round(avg(fx{h}), 2) AS fx_{h}_mean", f"round(median(fx{h}), 2) AS fx_{h}_med",
                     f"round(avg(CASE WHEN fx{h} > 0 THEN 1.0 WHEN fx{h} IS NOT NULL THEN 0.0 END), 3) AS fx_{h}_hit"]
        cols += ["count(fx_now) AS n_now", "round(avg(fx_now), 2) AS fx_now_mean", "round(median(fx_now), 2) AS fx_now_med",
                 "round(median(days_now), 0) AS days_now_med",
                 "round(avg(CASE WHEN conv = 'long' THEN 1.0 ELSE 0.0 END), 3) AS conv_long_share",
                 "round(avg(CASE WHEN conv = 'watch' THEN 1.0 ELSE 0.0 END), 3) AS conv_watch_share",
                 "round(avg(CASE WHEN conv IN ('avoid', 'reduce', 'short') THEN 1.0 ELSE 0.0 END), 3) AS conv_aside_share"]
        return ", ".join(cols)

    edge = []
    for h in lab_h:
        edge += [f"round(avg(fx{h}) FILTER (WHERE conv = 'long') - avg(fx{h}) FILTER (WHERE conv = 'none'), 2) AS conv_edge_{h}"]
    edge += ["round(avg(fx_now) FILTER (WHERE conv = 'long') - avg(fx_now) FILTER (WHERE conv = 'none'), 2) AS conv_edge_now"]
    tsel = []
    for h in lab_h:  # entries on one day share the market's week: t on day means, n_indep = span / horizon
        con.execute(f"""CREATE OR REPLACE TEMP TABLE _dt{h} AS SELECT source, tag, count(m) AS nd, avg(m) AS mm, stddev_samp(m) AS sd,
                greatest(max(day) - min(day), 1) AS span FROM (SELECT source, tag, day, avg(fx{h}) AS m FROM ent2 WHERE fx{h} IS NOT NULL
                GROUP BY ALL) GROUP BY source, tag""")
        tsel.append(f"(SELECT round(mm / nullif(sd, 0) * sqrt(least(nd, greatest(1, span / {h}))), 2) FROM _dt{h} z "
                    f"WHERE z.source = g.source AND z.tag = g.tag) AS t_{h}")
    out["discovery"] = _rows(con, f"""SELECT g.*, {', '.join(tsel) or 'NULL AS t_none'} FROM (SELECT source, tag, {disc_cols()}, {', '.join(edge)}
        FROM ent2 GROUP BY source, tag) g ORDER BY source, n_entries DESC""")
    out["discovery_era"] = _rows(con, f"SELECT source, tag, era, {disc_cols()} FROM ent2 GROUP BY source, tag, era ORDER BY source, tag, era")
    out["discovery_conv"] = _rows(con, f"SELECT source, tag, conv, {disc_cols()} FROM ent2 GROUP BY source, tag, conv ORDER BY source, tag, conv")

    # ---- missed movers
    fcols = _cols(con, "st", "features") if "features" in tables else set()
    feats = [f for f in mis.get("features") or [] if f in fcols]
    con.execute(f"""CREATE TEMP TABLE mv AS SELECT m.*, x.mcap AS mcap_s, x.ind AS ind_s,
            (SELECT count(*) FROM j.snaps s WHERE s.symbol = m.symbol AND s.day BETWEEN m.s - {int(mis.get('lookback_days') or 14)} AND m.s) AS seen_before,
            (SELECT count(*) FROM j.snaps s WHERE s.symbol = m.symbol AND s.day > m.s AND s.day <= COALESCE(m.e, DATE '{now}')) AS seen_during,
            (SELECT string_agg(DISTINCT t.tag, '; ') FROM tags t WHERE t.symbol = m.symbol AND t.day BETWEEN m.s - {int(mis.get('lookback_days') or 14)} AND m.s) AS tags_before,
            (SELECT CASE WHEN arg_max_null(c.drop_day, c.ts) IS NULL OR arg_max_null(c.drop_day, c.ts) > m.s THEN arg_max(c.family, c.ts) END
             FROM c0 c WHERE c.symbol = m.symbol AND c.day <= m.s) AS fam_start,
            (SELECT CASE WHEN arg_max_null(c.drop_day, c.ts) IS NULL OR arg_max_null(c.drop_day, c.ts) > m.s THEN arg_max(c.course, c.ts) END
             FROM c0 c WHERE c.symbol = m.symbol AND c.day <= m.s) AS course_start,
            (SELECT bool_or(c.family = 'long') FROM c0 c WHERE c.symbol = m.symbol AND c.day > m.s AND c.day <= COALESCE(m.e, DATE '{now}')) AS long_in,
            (SELECT bool_or(c.family IN ('avoid', 'reduce')) FROM c0 c WHERE c.symbol = m.symbol AND c.day > m.s AND c.day <= COALESCE(m.e, DATE '{now}')) AS aside_in,
            (SELECT bool_or(c.family = 'short') FROM c0 c WHERE c.symbol = m.symbol AND c.day > m.s AND c.day <= COALESCE(m.e, DATE '{now}')) AS short_in,
            (SELECT bool_or(c.family IN ('watch', 'short_watch')) FROM c0 c WHERE c.symbol = m.symbol AND c.day > m.s AND c.day <= COALESCE(m.e, DATE '{now}')) AS watch_in,
            (SELECT arg_min(c.day, c.ts) FROM c0 c WHERE c.symbol = m.symbol AND c.family = 'long' AND c.day > m.s AND c.day <= COALESCE(m.e, DATE '{now}')) AS long_day,
            (SELECT arg_min(c.px, c.ts) FROM c0 c WHERE c.symbol = m.symbol AND c.family = 'long' AND c.day > m.s AND c.day <= COALESCE(m.e, DATE '{now}')) AS long_px,
            (SELECT min(p.d) FROM pxs p WHERE p.symbol = m.symbol) AS first_store_day,
            (SELECT p.close FROM pxs p WHERE p.symbol = m.symbol AND p.d = m.e) AS close_e
        FROM movers m LEFT JOIN pxs x ON x.symbol = m.symbol AND x.d = m.s""")
    con.execute("""CREATE TEMP TABLE batch_days AS SELECT first_day FROM (SELECT symbol, min(d) AS first_day FROM pxs GROUP BY symbol)
        GROUP BY first_day HAVING count(*) > 30""")
    nl_days = int(mis.get("new_listing_days") or 120)
    store_first = con.execute("SELECT min(as_of) FROM st.panel").fetchone()[0]
    edges = [float(x) for x in mis.get("size_edges_b") or [2, 10, 50]]
    labels = list(mis.get("size_labels") or ["$0.5-2B", "$2-10B", "$10-50B", "$50B+"])
    size_case = "CASE WHEN mcap_s IS NULL THEN NULL " + " ".join(f"WHEN mcap_s < {e * 1e9} THEN {_lit(labels[i])}" for i, e in enumerate(edges)) + f" ELSE {_lit(labels[-1])} END"
    con.execute(f"""CREATE TEMP TABLE mv1 AS SELECT m.*, {size_case} AS size_tier,
            (m.first_store_day > DATE '{store_first}' + 7 AND m.first_store_day >= m.s - {nl_days}
             AND m.first_store_day NOT IN (SELECT first_day FROM batch_days)) AS new_listing,
            CASE WHEN m.side = 'up' THEN CASE
                WHEN m.fam_start = 'long' THEN 'HAD_LONG' WHEN m.long_in THEN 'BOUGHT_LATE'
                WHEN m.fam_start IN ('avoid', 'reduce', 'short') OR m.aside_in OR m.short_in THEN 'STOOD_ASIDE'
                WHEN m.fam_start IN ('watch', 'short_watch') OR m.watch_in THEN 'WATCHED'
                WHEN m.seen_before > 0 THEN 'LISTED_BEFORE' WHEN m.seen_during > 0 THEN 'SEEN_LATE' ELSE 'UNSEEN' END
            ELSE CASE
                WHEN m.fam_start = 'short' OR m.short_in THEN 'SHORTED' WHEN m.fam_start = 'long' THEN 'HELD_LONG'
                WHEN m.long_in THEN 'BOUGHT_INTO' WHEN m.fam_start IN ('avoid', 'reduce') OR m.aside_in THEN 'STOOD_ASIDE'
                WHEN m.fam_start IN ('watch', 'short_watch') OR m.watch_in THEN 'WATCHED'
                WHEN m.seen_before > 0 THEN 'LISTED_BEFORE' WHEN m.seen_during > 0 THEN 'SEEN_LATE' ELSE 'UNSEEN' END
            END AS status,
            round((m.close_e / m.long_px - 1) * 100, 2) AS capture_pct,
            round(m.r - b.m, 2) AS fx, round(b.m, 2) AS bench
        FROM mv m LEFT JOIN bench b ON b.a = m.s AND b.b = m.e""")
    # industry wave at the start: the name's industry median move over the same pair ranked among industries that day
    con.execute(f"""CREATE TEMP TABLE waves AS SELECT pr.a, pr.b, x.ind, median((y.close / x.close - 1) * 100) AS ind_r, count(*) AS n
        FROM (SELECT DISTINCT s AS a, e AS b FROM movers WHERE e IS NOT NULL) pr JOIN pxs x ON x.d = pr.a AND x.mcap >= {mfloor}
        JOIN pxs y ON y.symbol = x.symbol AND y.d = pr.b AND y.seq = x.seq GROUP BY ALL HAVING count(*) >= 5""")
    con.execute("CREATE TEMP TABLE waves1 AS SELECT *, percent_rank() OVER (PARTITION BY a, b ORDER BY ind_r) AS ind_pr FROM waves")
    wq = float(mis.get("wave_quantile") or 0.8)
    fsel = ", ".join(f"round(CASE WHEN f.{_q(c)} IS NULL THEN NULL ELSE 100 * percent_rank() OVER (PARTITION BY f.as_of, f.{_q(c)} IS NULL ORDER BY f.{_q(c)}) END, 1) AS {_q('pr_' + c)}"
                     for c in feats)
    dte = "f.dte" if "dte" in fcols else "NULL"
    if feats:
        con.execute(f"""CREATE TEMP TABLE fr AS SELECT f.as_of, f.symbol, {dte}::DOUBLE AS dte_raw, {fsel}
            FROM st.features f JOIN pxs p ON p.symbol = f.symbol AND p.d = f.as_of AND p.mcap >= {mfloor}
            WHERE f.as_of IN (SELECT DISTINCT s FROM movers)""")
    else:
        con.execute("CREATE TEMP TABLE fr (as_of DATE, symbol VARCHAR, dte_raw DOUBLE)")
    of = mis.get("outside_flow") or {}
    of_path = Path(of.get("path") or "")
    of_path = of_path if of_path.is_absolute() else REPO_ROOT / of_path
    of_sel, of_join, off = "", "", []
    if outside_flow and of.get("fields") and of_path.exists():
        try:
            con.execute(f"ATTACH {_lit(of_path.as_posix())} AS ofl (READ_ONLY)")
            ofc = _cols(con, "ofl", "features")
            off = [c for c in of.get("fields") or [] if c in ofc]
            if off:
                of_sel = ", " + ", ".join(f"o.{_q(c)} AS {_q('of_' + c)}" for c in off)
                of_join = "ASOF LEFT JOIN ofl.features o ON o.symbol = m.symbol AND m.s >= o.as_of"
        except Exception:
            of_sel, of_join = "", ""
    con.execute(f"""CREATE TEMP TABLE missed AS SELECT m.win, m.days, m.side, m.rk, m.symbol, m.s AS start_day, m.e AS end_day, round(m.r, 2) AS ret, m.fx, m.bench,
            m.status, m.fam_start, m.course_start, m.long_day, round(m.long_px, 4) AS long_px, m.capture_pct, m.seen_before, m.seen_during, m.tags_before,
            m.size_tier, round(m.mcap_s / 1e9, 2) AS mcap_b, m.ind_s AS ind, m.new_listing,
            (f.dte_raw IS NOT NULL AND f.dte_raw >= 0 AND f.dte_raw <= m.days) AS print_in_window,
            round(w.ind_r, 2) AS ind_move, round(w.ind_pr, 3) AS ind_pr, (w.ind_pr >= {wq}) AS wave,
            f.* EXCLUDE (as_of, symbol, dte_raw) {of_sel}
        FROM mv1 m LEFT JOIN fr f ON f.symbol = m.symbol AND f.as_of = m.s
        LEFT JOIN waves1 w ON w.a = m.s AND w.b = m.e AND w.ind = m.ind_s {of_join}""")
    out["missed"] = _rows(con, "SELECT * FROM missed ORDER BY win, side, rk")
    groups = {"all": "TRUE", "unseen": "status = 'UNSEEN'", "seen_late": "status = 'SEEN_LATE'", "listed_before": "status = 'LISTED_BEFORE'",
              "watched": "status = 'WATCHED'",
              "stood_aside": "status = 'STOOD_ASIDE'", "called": "status IN ('HAD_LONG', 'BOUGHT_LATE', 'HELD_LONG', 'BOUGHT_INTO', 'SHORTED')"}
    prof = []
    for c in feats:
        pc = _q("pr_" + c)
        cols = [f"{_lit(c)} AS feature"]
        for g, cond in groups.items():
            cols += [f"round(median({pc}) FILTER (WHERE {cond}), 1) AS {_q('med_' + g)}"]
        cols += [f"round(avg(CASE WHEN {pc} >= 80 THEN 1.0 WHEN {pc} IS NOT NULL THEN 0.0 END), 3) AS top_q_share",
                 f"round(avg(CASE WHEN {pc} <= 20 THEN 1.0 WHEN {pc} IS NOT NULL THEN 0.0 END), 3) AS bottom_q_share",
                 f"count({pc}) AS n"]
        prof.append(f"SELECT win, side, {', '.join(cols)} FROM missed GROUP BY win, side")
    out["missed_profile"] = _rows(con, " UNION ALL ".join(prof) + " ORDER BY win, side, feature") if prof else []
    out["missed_cats"] = _rows(con, f"""SELECT win, side, status, count(*) AS n, round(median(ret), 1) AS ret_med, round(median(fx), 1) AS fx_med,
            round(avg(CASE WHEN print_in_window THEN 1.0 ELSE 0.0 END), 3) AS print_share,
            round(avg(CASE WHEN wave THEN 1.0 ELSE 0.0 END), 3) AS wave_share,
            round(avg(CASE WHEN new_listing THEN 1.0 ELSE 0.0 END), 3) AS new_listing_share,
            {', '.join(f"count(*) FILTER (WHERE size_tier = {_lit(l)}) AS {_q('n_' + l)}" for l in labels)},
            round(median(capture_pct), 1) AS capture_med
        FROM missed GROUP BY GROUPING SETS ((win, side, status), (win, side)) ORDER BY win, side, status NULLS FIRST""")
    for r in out["missed_cats"]:
        r["status"] = r["status"] or "all"
    out["missed_inds"] = _rows(con, """SELECT win, side, ind, count(*) AS n, string_agg(symbol, ', ' ORDER BY rk) AS names,
            count(*) FILTER (WHERE status = 'UNSEEN') AS n_unseen FROM missed GROUP BY ALL HAVING count(*) >= 2 ORDER BY win, side, n DESC""")

    # ---- reads that separated winners from losers (covered names, then our own episodes)
    lf = recipe.get("lift") or {}
    scols = _cols(con, "j", "snaps")
    lfields = [f for f in lf.get("fields") or [] if f in scols]
    nq = int(lf.get("quantiles") or 5)
    era_s = _era_case(recipe, "s.day")
    if lfields and lab_h:
        cast = ", ".join(f"TRY_CAST(s.{_q(f)} AS DOUBLE) AS {_q(f)}" for f in lfields)
        con.execute(f"""CREATE TEMP TABLE sl AS SELECT s.day, s.symbol, {era_s} AS era, {cast}, {', '.join(f'l.fwd_{h}d - lb.m{h} AS fx{h}' for h in lab_h)}
            FROM j.snaps s ASOF LEFT JOIN st.labels l ON l.symbol = s.symbol AND s.day >= l.as_of LEFT JOIN lbench lb ON lb.as_of = l.as_of
            WHERE s.day >= DATE '{since_d}' AND s.day - l.as_of <= {tol}""")
        con.execute(f"""CREATE TEMP TABLE sll AS SELECT * FROM (UNPIVOT sl ON {', '.join(_q(f) for f in lfields)} INTO NAME field VALUE v)
            WHERE v IS NOT NULL""")
        con.execute(f"CREATE TEMP TABLE slq AS SELECT *, ntile({nq}) OVER (PARTITION BY field, day ORDER BY v) AS q FROM sll")
        qcols = ", ".join(f"round(avg(fx{h}), 2) AS fx_{h}_mean, round(avg(CASE WHEN fx{h} > 0 THEN 1.0 WHEN fx{h} IS NOT NULL THEN 0.0 END), 3) AS fx_{h}_hit, count(fx{h}) AS n_{h}"
                          for h in lab_h)
        out["lift_q"] = _rows(con, f"""SELECT field, q, count(*) AS n, count(DISTINCT symbol) AS n_names, count(DISTINCT day) AS n_days,
                round(median(v), 3) AS v_med, {qcols} FROM slq GROUP BY field, q ORDER BY field, q""")
        lifts = []
        for era_name in [None] + [e["name"] for e in recipe.get("eras") or []]:
            cond = "TRUE" if era_name is None else f"era = {_lit(era_name)}"
            espan = con.execute(f"SELECT max(day) - min(day) FROM sl WHERE {cond}").fetchone()[0] or 1
            for h in lab_h:
                lifts += _rows(con, f"""WITH d AS (SELECT field, day, avg(fx{h}) FILTER (WHERE q = {nq}) - avg(fx{h}) FILTER (WHERE q = 1) AS spr
                        FROM slq WHERE {cond} GROUP BY field, day)
                    SELECT field, {_lit(era_name or 'all')} AS era, {h} AS h, count(spr) AS n_days, round(avg(spr), 3) AS spread_mean,
                        round(stddev_samp(spr), 3) AS spread_sd, least(count(spr), greatest(1, {espan} / {h})) AS n_indep,
                        round(avg(spr) / nullif(stddev_samp(spr), 0) * sqrt(least(count(spr), greatest(1, {espan} / {h}))), 2) AS t,
                        round(avg(CASE WHEN spr > 0 THEN 1.0 WHEN spr IS NOT NULL THEN 0.0 END), 3) AS days_up_share
                    FROM d GROUP BY field""")
        out["lift"] = sorted(lifts, key=lambda r: (r["era"], r["h"], -abs(r["t"] or 0)))
    else:
        out["lift_q"], out["lift"] = [], []
    nt = int(lf.get("call_terciles") or 3)
    if lfields:
        cast = ", ".join(f"TRY_CAST(s.{_q(f)} AS DOUBLE) AS {_q(f)}" for f in lfields)
        con.execute(f"""CREATE TEMP TABLE el AS SELECT e.eid, e.family, e.era, e.outcome, e.sfx_end, e.dfx_fill_end, e.sfx_now,
                {', '.join(f'e.sfx_{h}' for h in hz)}, {cast}
            FROM episodes e ASOF LEFT JOIN j.snaps s ON s.symbol = e.symbol AND e.d_call >= s.day
            WHERE e.family IN ('long', 'watch') AND e.verdict <> 'SUPERSEDED'""")
        con.execute(f"""CREATE TEMP TABLE ell AS SELECT *, ntile({nt}) OVER (PARTITION BY field ORDER BY v) AS t FROM
            (UNPIVOT el ON {', '.join(_q(f) for f in lfields)} INTO NAME field VALUE v) WHERE v IS NOT NULL""")
        out["call_lift"] = _rows(con, f"""SELECT field, t, count(*) AS n, round(median(v), 3) AS v_med,
                round(avg(sfx_end), 2) AS sfx_end_mean, round(avg(sfx_now), 2) AS sfx_now_mean,
                {', '.join(f'count(sfx_{h}) AS n_{h}, round(avg(sfx_{h}), 2) AS sfx_{h}_mean' for h in hz if h <= 28)},
                round(avg(CASE WHEN outcome = 'HELD' THEN 1.0 ELSE 0.0 END), 3) AS held_share,
                round(avg(CASE WHEN outcome = 'FAILED' THEN 1.0 ELSE 0.0 END), 3) AS failed_share,
                round(avg(CASE WHEN outcome = 'MISSED' THEN 1.0 ELSE 0.0 END), 3) AS missed_share
            FROM ell GROUP BY field, t ORDER BY field, t""")
    else:
        out["call_lift"] = []

    # ---- calibration
    if "dec_28d" in lfields and lab_h:
        pred = "round(avg(sl.pred_28d), 2)" if "pred_28d" in lfields else "NULL"
        out["calib_decile"] = _rows(con, f"""SELECT COALESCE(sl.era, 'all') AS era, round(sl.dec_28d) AS decile, count(*) AS n, count(DISTINCT sl.day) AS n_days,
                {pred} AS pred_28d_mean, {', '.join(f'round(avg(sl.fx{h}), 2) AS fx_{h}_mean, round(avg(CASE WHEN sl.fx{h} > 0 THEN 1.0 WHEN sl.fx{h} IS NOT NULL THEN 0.0 END), 3) AS fx_{h}_hit' for h in lab_h)}
            FROM sl WHERE sl.dec_28d IS NOT NULL
            GROUP BY GROUPING SETS ((sl.era, round(sl.dec_28d)), (round(sl.dec_28d))) ORDER BY era NULLS FIRST, decile""")
        for r in out["calib_decile"]:
            r["era"] = r["era"] or "all"
    else:
        out["calib_decile"] = []
    cal = recipe.get("calibration") or {}
    tcase = _bucket(cal.get("target_edges_pct") or [10, 20, 35], cal.get("target_labels") or [], "target_dist_pct")
    kcase = _bucket(cal.get("kill_edges_pct") or [5, 10, 15], cal.get("kill_labels") or [], "kill_dist_pct")
    out["calib_target"] = _rows(con, f"""SELECT era, family, {tcase} AS bucket, count(*) AS n,
            round(avg(CASE WHEN tgt_day IS NOT NULL THEN 1.0 ELSE 0.0 END), 3) AS target_share,
            round(avg(CASE WHEN tgt_day IS NOT NULL AND (kill_day IS NULL OR tgt_day <= kill_day) THEN 1.0 ELSE 0.0 END), 3) AS target_first_share,
            round(median(days_to_target), 1) AS days_to_target_med, round(median(days_end), 1) AS days_end_med, round(median(mfe), 2) AS mfe_med,
            round(median(target_dist_pct), 2) AS dist_med
        FROM episodes WHERE target IS NOT NULL AND fill_day IS NOT NULL AND verdict <> 'SUPERSEDED' AND family IN ({entry_fams})
        GROUP BY GROUPING SETS ((era, family, bucket), (family, bucket)) ORDER BY era NULLS FIRST, family, bucket""")
    out["calib_kill"] = _rows(con, f"""SELECT era, family, {kcase} AS bucket, count(*) AS n,
            round(avg(CASE WHEN kill_day IS NOT NULL THEN 1.0 ELSE 0.0 END), 3) AS kill_share,
            round(avg(CASE WHEN whipsaw THEN 1.0 ELSE 0.0 END) FILTER (WHERE kill_day IS NOT NULL), 3) AS whipsaw_share,
            round(median(days_to_kill), 1) AS days_to_kill_med, round(median(mae), 2) AS mae_med,
            round(median(post_kill_ret) FILTER (WHERE kill_day IS NOT NULL), 2) AS post_kill_ret_med,
            round(median(post_kill_best) FILTER (WHERE kill_day IS NOT NULL), 2) AS post_kill_best_med, round(median(kill_dist_pct), 2) AS dist_med
        FROM episodes WHERE kill IS NOT NULL AND fill_day IS NOT NULL AND verdict <> 'SUPERSEDED' AND family IN ({entry_fams})
        GROUP BY GROUPING SETS ((era, family, bucket), (family, bucket)) ORDER BY era NULLS FIRST, family, bucket""")
    # waiting for the limit vs taking the mark: the limit ticket (filled: from the fill; unfilled: cash, 0) against the mark, both to today
    gcase = _bucket(cal.get("entry_gap_edges_pct") or [2, 5, 10], cal.get("entry_gap_labels") or [], "entry_gap_pct")
    out["calib_entry"] = _rows(con, f"""SELECT era, family, {gcase} AS bucket, count(*) AS n, count(DISTINCT symbol) AS n_names,
            round(avg(CASE WHEN fill_day IS NOT NULL THEN 1.0 ELSE 0.0 END), 3) AS fill_share,
            round(avg(dir * fx_now), 2) AS mark_dfx_now_mean, round(avg(lim_dfx_now), 2) AS limit_dfx_now_mean,
            round(avg(lim_dfx_now) - avg(dir * fx_now), 2) AS limit_minus_mark,
            round(avg(dir * fx_now) FILTER (WHERE fill_day IS NULL), 2) AS unfilled_mark_dfx_now,
            round(avg(dir * fx_now) FILTER (WHERE fill_day IS NOT NULL), 2) AS filled_mark_dfx_now,
            round(median(days_now), 0) AS days_now_med, round(median(entry_gap_pct), 2) AS gap_med
        FROM episodes WHERE entry_gap_pct > 0 AND NOT COALESCE(at_mark, FALSE) AND fx_now IS NOT NULL AND verdict NOT IN ('SUPERSEDED', 'NO_PRICE', 'NO_PATH')
          AND family IN ({entry_fams})
        GROUP BY GROUPING SETS ((era, family, bucket), (family, bucket), (family)) ORDER BY era NULLS FIRST, family, bucket NULLS FIRST""")
    for r in out["calib_entry"]:
        r["bucket"] = r["bucket"] or "all"
    for t in ("calib_target", "calib_kill", "calib_entry"):
        for r in out[t]:
            r["era"] = r["era"] or "all"

    # ---- pending: open episodes not resolved, with today's reads
    pf = ", ".join(_lit(x) for x in (recipe.get("pending") or {}).get("families") or ["long", "watch", "short", "short_watch"])
    snap_now = [c for c in ["lists", "dec_28d", "pred_28d", "band_state", "det", "warn_level", "peer_gap_pct", "earn_days", "rsi", "vs50",
                            "to_hi52_pct", "pt_up", "fv_upside_pct", "in_book"] if c in scols]
    pof_sel, pof_join = "", ""
    if of_sel:
        pof_sel = ", " + ", ".join(f"o.{_q(c)} AS {_q('of_' + c)}" for c in off)
        pof_join = ("LEFT JOIN (SELECT * FROM ofl.features WHERE symbol IN (SELECT symbol FROM episodes WHERE open) "
                    "QUALIFY row_number() OVER (PARTITION BY symbol ORDER BY as_of DESC) = 1) o ON o.symbol = e.symbol")
    out["pending"] = _rows(con, f"""SELECT e.symbol, e.era, e.family, e.course, e.last_course, e.grade, e.d_call, e.days_now, e.verdict,
            round(e.px0, 4) AS px0, round(e.close_now, 4) AS close_now, e.ret_now, e.fx_now, e.sfx_now, e.mfe, e.mae,
            round(e.entry_hi, 4) AS entry_hi, round(e.kill, 4) AS kill, round(e.target, 4) AS target, e.fill_day,
            round((e.entry_edge / e.close_now - 1) * 100, 2) AS to_entry_pct, round((e.kill / e.close_now - 1) * 100, 2) AS to_kill_pct,
            round((e.target / e.close_now - 1) * 100, 2) AS to_target_pct,
            {', '.join('s.' + _q(c) for c in snap_now)}, s.day AS snap_day {pof_sel}, left(e.last_reason, 220) AS last_reason
        FROM episodes e LEFT JOIN (SELECT * FROM j.snaps QUALIFY row_number() OVER (PARTITION BY symbol ORDER BY day DESC) = 1) s
          ON s.symbol = e.symbol {pof_join}
        WHERE e.open AND e.family IN ({pf}) AND e.verdict NOT IN ('TARGET', 'KILLED', 'SUPERSEDED')
        ORDER BY e.family, e.sfx_now DESC NULLS LAST""")

    payload = {"spec": {"journal": jpath.as_posix(), "store": spath.as_posix(), "since": since_d.isoformat(), "now": now.isoformat(),
                        "eras": recipe.get("eras"), "bench_floor_mcap": floor, "horizons": hz, "label_horizons": lab_h,
                        "n_calls": con.execute("SELECT count(*) FROM c0 WHERE NOT readd").fetchone()[0],
                        "n_readd": con.execute("SELECT count(*) FROM c0 WHERE readd").fetchone()[0],
                        "n_cover_days": n_cover_days,
                        "n_dropped": sum(1 for e in out["episodes"] if e.get("end_kind") == "dropped"),
                        "n_episodes": len(out["episodes"]), "n_entries": con.execute("SELECT count(*) FROM ent2").fetchone()[0],
                        "n_movers": len(out["missed"]), "pack_days": len({d for _, d in pdays}), "features": feats,
                        "lift_fields": lfields, "verdict": {k: v for k, v in ver.items() if not k.startswith("_") and k != "outcome"},
                        "store_days_tail": [str(r[0]) for r in con.execute("SELECT d FROM sdays ORDER BY d DESC LIMIT 10").fetchall()][::-1]}}
    payload.update(out)
    payload["adjust"] = adjust_levers(payload, recipe)
    con.close()
    payload["spec"]["seconds"] = round(time.perf_counter() - t_start, 1)
    return payload


def _bucket(edges: Sequence[float], labels: Sequence[str], col: str) -> str:
    labels = list(labels) or [f"<{edges[0]}"] + [f"{a}-{b}" for a, b in zip(edges, edges[1:])] + [f"{edges[-1]}+"]
    parts = [f"WHEN {col} < {float(e)!r} THEN {_lit(labels[i])}" for i, e in enumerate(edges)]
    return f"CASE WHEN {col} IS NULL THEN NULL {' '.join(parts)} ELSE {_lit(labels[len(edges)])} END"


# ---------------------------------------------------------------- levers


def adjust_levers(payload: Mapping[str, Any], recipe: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The measured levers in one table: (area, lever, scope, value, n, detail). Numbers only; the reading is judgment."""
    rows: list[dict[str, Any]] = []

    def add(area: str, lever: str, scope: str, value: Any, n: Any, detail: str = "") -> None:
        rows.append({"area": area, "lever": lever, "scope": scope, "value": value, "n": n, "detail": detail})

    for r in payload.get("scorecard") or []:
        if r["family"] not in ("long", "watch", "short", "avoid", "reduce", "all"):
            continue
        sc = f"{r['era']} / {r['family']}"
        add("outcome", "held share of closed episodes", sc, r.get("held_share_closed"), r.get("n"),
            f"held {r.get('held')} failed {r.get('failed')} missed {r.get('missed')} open {r.get('open_n')} flat {r.get('flat')}")
        add("outcome", "signed excess to episode end (mean / median / hit)", sc, r.get("sfx_end_mean"), r.get("n"),
            f"median {r.get('sfx_end_med')}, hit {r.get('sfx_end_hit')}, median days {r.get('days_end_med')}")
        if r["family"] in ("long", "watch", "short"):
            add("levels", "limit entries filled", sc, r.get("fill_share"), r.get("n_limit"),
                f"ran away {r.get('ran_away_share')} (median {r.get('ran_away_med_pct')}% over the entry)")
            add("levels", "target reached after fill", sc, r.get("target_share"), r.get("n_target"), f"median MFE {r.get('mfe_med')}%")
            add("levels", "kill closed after fill", sc, r.get("kill_share"), r.get("n_kill"),
                f"whipsaw {r.get('whipsaw_share')} of kills; median MAE {r.get('mae_med')}%")
    disc = [r for r in payload.get("discovery") or [] if (r.get("n_entries") or 0) >= int((recipe.get("discovery") or {}).get("min_entries") or 5)]
    for key in ("fx_7_mean", "fx_now_mean"):
        best = sorted([r for r in disc if r.get(key) is not None], key=lambda r: -r[key])
        for r in best[:4]:
            add("discovery", f"best tag by {key}", f"{r['source']}: {r['tag']}", r[key], r["n_entries"],
                f"hit7 {r.get('fx_7_hit')}, conv long {r.get('conv_long_share')}, conv edge 7d {r.get('conv_edge_7')}, now {r.get('conv_edge_now')}")
        for r in best[-4:][::-1]:
            add("discovery", f"worst tag by {key}", f"{r['source']}: {r['tag']}", r[key], r["n_entries"],
                f"hit7 {r.get('fx_7_hit')}, conv long {r.get('conv_long_share')}, conv edge 7d {r.get('conv_edge_7')}, now {r.get('conv_edge_now')}")
    ce = [r for r in disc if r.get("conv_edge_7") is not None]
    if ce:
        pos = sum(1 for r in ce if r["conv_edge_7"] > 0)
        add("discovery", "tags where our long conversions beat the unconverted at 7d", "all tags", round(pos / len(ce), 3), len(ce),
            "share of tags (min entries) where conv long - none > 0")
    lifts = [x for x in payload.get("lift") or [] if x.get("t") is not None]
    for era in sorted({x["era"] for x in lifts}):
        for h in sorted({x["h"] for x in lifts}):
            top = sorted([x for x in lifts if x["era"] == era and x["h"] == h], key=lambda x: -abs(x["t"]))[:5]
            for x in top:
                add("reads", f"Q5-Q1 spread {h}d", f"{era}: {x['field']}", x["spread_mean"], x["n_days"],
                    f"t {x['t']} (n_indep {x['n_indep']}), days up {x['days_up_share']}")
    for r in payload.get("missed_cats") or []:
        if r["status"] == "all":
            add("missed", "movers by status", f"{r['win']} {r['side']}", None, r["n"],
                f"print {r.get('print_share')}, wave {r.get('wave_share')}, new listing {r.get('new_listing_share')}")
        else:
            add("missed", f"status {r['status']}", f"{r['win']} {r['side']}", r["n"], r["n"],
                f"median move {r.get('ret_med')}%, print {r.get('print_share')}, wave {r.get('wave_share')}, new listing {r.get('new_listing_share')}, capture {r.get('capture_med')}")
    for r in payload.get("calib_kill") or []:
        if r["era"] == "all":
            add("levels", "kill distance bucket", f"{r['family']} / {r['bucket']}", r.get("kill_share"), r.get("n"),
                f"whipsaw {r.get('whipsaw_share')}, median MAE {r.get('mae_med')}")
    for r in payload.get("calib_entry") or []:
        if r["era"] == "all":
            add("levels", "limit under the mark vs buying the mark (to today)", f"{r['family']} / {r['bucket']}", r.get("limit_minus_mark"), r.get("n"),
                f"fill {r.get('fill_share')}, mark {r.get('mark_dfx_now_mean')}, limit {r.get('limit_dfx_now_mean')}, unfilled names at the mark "
                f"{r.get('unfilled_mark_dfx_now')}, median gap {r.get('gap_med')}%, median days {r.get('days_now_med')}")
    for r in payload.get("calib_target") or []:
        if r["era"] == "all":
            add("levels", "target distance bucket", f"{r['family']} / {r['bucket']}", r.get("target_first_share"), r.get("n"),
                f"median days {r.get('days_to_target_med')}, median MFE {r.get('mfe_med')}")
    dec = [r for r in payload.get("calib_decile") or [] if r["era"] == "all" and r.get("decile") is not None]
    if len(dec) >= 4:
        for h in payload["spec"].get("label_horizons") or []:
            xs = [(r["decile"], r.get(f"fx_{h}_mean")) for r in dec if r.get(f"fx_{h}_mean") is not None]
            if len(xs) >= 4:
                add("model", f"decile vs excess {h}d (rank corr over deciles)", "covered names", _spearman(xs), sum(r["n"] for r in dec),
                    "; ".join(f"d{int(d)} {v}" for d, v in xs))
    return rows


def _spearman(xs: Sequence[tuple[float, float]]) -> float | None:
    if len(xs) < 3:
        return None

    def ranks(v: Sequence[float]) -> list[float]:
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        for k, i in enumerate(order):
            r[i] = float(k)
        return r

    a, b = ranks([x for x, _ in xs]), ranks([y for _, y in xs])
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    den = math.sqrt(sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b))
    return round(num / den, 3) if den else None


# ---------------------------------------------------------------- export


TABLES = ("episodes", "scorecard", "by_course", "by_grade", "verdicts", "discovery", "discovery_era", "discovery_conv", "missed",
          "missed_profile", "missed_cats", "missed_inds", "lift", "lift_q", "call_lift", "calib_decile", "calib_target", "calib_kill",
          "calib_entry", "pending", "adjust")


def highlights(payload: Mapping[str, Any], top: int = 8) -> str:
    sp = payload["spec"]
    lines = [f"call audit {sp['since']}..{sp['now']}: calls {sp['n_calls']}, episodes {sp['n_episodes']}, discovery entries {sp['n_entries']}, "
             f"movers {sp['n_movers']}, pack days {sp['pack_days']}; bench = median US store name >= ${sp['bench_floor_mcap'] / 1e9:.0f}B per (start, end) pair"]
    lines.append("SCORECARD era/family: n held/failed/missed/open/flat held_share sfx_end mean|med|hit fill ran_away target kill whipsaw")
    for r in payload.get("scorecard") or []:
        lines.append(f"  {r['era']}/{r['family']}: n {r['n']} {r['held']}/{r['failed']}/{r['missed']}/{r['open_n']}/{r['flat']} "
                     f"held {r['held_share_closed']} sfx {r['sfx_end_mean']}|{r['sfx_end_med']}|{r['sfx_end_hit']} fill {r['fill_share']} "
                     f"ran {r['ran_away_share']} tgt {r['target_share']} kill {r['kill_share']} whip {r['whipsaw_share']}")
    disc = [r for r in payload.get("discovery") or [] if (r.get("n_entries") or 0) >= 5]
    lines.append("DISCOVERY (entries >= 5) by fx_7_mean: source:tag n fx7 hit7 fx_now conv_long conv_edge_7 conv_edge_now")
    for r in sorted([r for r in disc if r.get("fx_7_mean") is not None], key=lambda r: -r["fx_7_mean"])[:top]:
        lines.append(f"  + {r['source']}:{r['tag']} n {r['n_entries']} fx7 {r['fx_7_mean']} hit {r.get('fx_7_hit')} now {r.get('fx_now_mean')} "
                     f"conv {r.get('conv_long_share')} edge {r.get('conv_edge_7')}/{r.get('conv_edge_now')}")
    for r in sorted([r for r in disc if r.get("fx_7_mean") is not None], key=lambda r: r["fx_7_mean"])[:top]:
        lines.append(f"  - {r['source']}:{r['tag']} n {r['n_entries']} fx7 {r['fx_7_mean']} hit {r.get('fx_7_hit')} now {r.get('fx_now_mean')} "
                     f"conv {r.get('conv_long_share')} edge {r.get('conv_edge_7')}/{r.get('conv_edge_now')}")
    lines.append("MISSED movers: win side status n median move print wave new_listing capture")
    for r in payload.get("missed_cats") or []:
        lines.append(f"  {r['win']} {r['side']} {r['status']}: n {r['n']} move {r['ret_med']} print {r['print_share']} wave {r['wave_share']} "
                     f"new {r['new_listing_share']} capture {r.get('capture_med')}")
    lines.append("READS (covered names, Q5-Q1 day spread, |t| top): era h field spread t n_indep")
    for r in [x for x in payload.get("lift") or [] if x.get("t") is not None][: top * 4]:
        if abs(r["t"]) >= 1.5:
            lines.append(f"  {r['era']} {r['h']}d {r['field']}: {r['spread_mean']} t {r['t']} n_indep {r['n_indep']}")
    lines.append("MODEL decile (all): decile n fx_7 fx_28")
    for r in [x for x in payload.get("calib_decile") or [] if x["era"] == "all"]:
        lines.append(f"  d{r['decile']}: n {r['n']} fx7 {r.get('fx_7_mean')} fx28 {r.get('fx_28_mean')}")
    pend = payload.get("pending") or []
    lines.append(f"PENDING open episodes: {len(pend)} (first {top} by signed excess now)")
    for r in pend[:top]:
        lines.append(f"  {r['symbol']} {r['family']} {r['course']} since {r['d_call']} sfx_now {r['sfx_now']} to_target {r['to_target_pct']} "
                     f"to_kill {r['to_kill_pct']} verdict {r['verdict']}")
    return "\n".join(lines) + "\n"


def _bucket_label(edges: Sequence[float], labels: Sequence[str], x: float | None) -> str | None:
    """Python twin of ``_bucket`` (same edges and labels), for one value."""
    if x is None:
        return None
    labels = list(labels) or [f"<{edges[0]}"] + [f"{a}-{b}" for a, b in zip(edges, edges[1:])] + [f"{edges[-1]}+"]
    for i, e in enumerate(edges):
        if x < float(e):
            return labels[i]
    return labels[len(edges)]


def _on_or_after(day: Any, d0: str) -> bool:
    return day is not None and str(day)[:10] >= d0


def daily_read(payload: Mapping[str, Any], recipe: Mapping[str, Any] | None = None) -> str:
    """The daily read (``daily.log``, about 2-3 KB): what our open calls did in the last ``daily.sessions`` store sessions (target / kill
    closes, limit fills), the open calls near their kill or target, the entries that ran away unfilled, the limits still waiting with
    their gap bucket's measured record, and one record line per family. Book lines first, then long / short, then watch; every line is
    a number from the tables, no course is chosen. The full read (``highlights.log``) and the page are the on-demand deep dive."""
    recipe = recipe or {}
    dr = recipe.get("daily") or {}
    sessions, top, near = int(dr.get("sessions") or 2), int(dr.get("top") or 6), float(dr.get("near_pct") or 3)
    fams = list(dr.get("families") or ["long", "watch", "short", "short_watch"])
    loss = float((recipe.get("verdict") or {}).get("loss_pp", -5))
    cal = recipe.get("calibration") or {}
    sp = payload["spec"]
    tail = sp.get("store_days_tail") or [sp["now"]]
    d0 = tail[-min(max(sessions, 1), len(tail))]
    eps = [e for e in payload.get("episodes") or [] if e.get("family") in fams]
    pend = [p for p in payload.get("pending") or [] if p.get("family") in fams]
    by_key = {(e["symbol"], str(e["d_call"]), e["family"]): e for e in eps}
    book = {p["symbol"] for p in pend if p.get("in_book") in (True, 1, "true", "True")}

    def sym(s: str) -> str:
        return s + (" [book]" if s in book else "")

    def pct(x: Any) -> str:
        return "-" if x is None else f"{float(x):+.1f}%"

    def num(x: Any) -> str:
        return "-" if x is None else f"{float(x):+.1f}"

    def key(c: Any) -> str:
        return re.split(r"[\s(:;,]", str(c or "").strip(), maxsplit=1)[0] or "-"

    def md(d: Any) -> str:
        return str(d)[5:10] if d is not None else "-"

    def rank(r: Mapping[str, Any]) -> tuple:
        return (r["symbol"] not in book, 0 if r.get("family") in ("long", "short") else 1)

    def block(title: str, rows: list[str]) -> list[str]:
        out = [title] + ([f"  {r}" for r in rows[:top]] or ["  none"])
        if len(rows) > top:
            out.append(f"  +{len(rows) - top} more")
        return out

    era = ((recipe.get("eras") or [{}])[-1] or {}).get("name") or "all"
    sc = {(r["era"], r["family"]): r for r in payload.get("scorecard") or []}
    rec = []
    for f in ("long", "watch", "short", "avoid", "reduce"):
        r = sc.get((era, f))
        if r and r.get("n"):
            rec.append(f"{f} n {r['n']} h/f/m {r['held']}/{r['failed']}/{r['missed']} end {num(r['sfx_end_mean'])} 28d {num(r.get('sfx_28_mean'))}")
    fam_n = {f: sum(1 for p in pend if p["family"] == f) for f in fams}
    lines = [f"call audit daily: close {sp['now']}, events {d0}..{sp['now']}; open {len(pend)} "
             f"({', '.join(f'{f} {n}' for f, n in fam_n.items() if n)}); deep read: highlights.log / page call_audit",
             f"record {era}, signed excess pp vs the median US store name (+ = call right): " + " | ".join(rec)]

    kills = {(r["family"], r["bucket"]): r for r in payload.get("calib_kill") or [] if r.get("era") == "all"}
    ev = []
    for e in eps:
        if _on_or_after(e.get("tgt_day"), d0) and e.get("fill_day") is not None:
            ev.append((rank(e), f"{sym(e['symbol'])} {e['family']} TARGET {md(e['tgt_day'])}: target {e['target']} close {e['close_now']} "
                                f"sfx {num(e['sfx_now'])} ({key(e['course'])} {md(e['d_call'])})"))
        if _on_or_after(e.get("kill_day"), d0):
            kb = _bucket_label(cal.get("kill_edges_pct") or [5, 10, 15], cal.get("kill_labels") or [], e.get("kill_dist_pct"))
            k = kills.get((e["family"], kb)) or {}
            hist = f"; {kb}: whipsaw {k.get('whipsaw_share')}, 28d after median {k.get('post_kill_ret_med')}% (n {k.get('n')})" if k else ""
            ev.append((rank(e), f"{sym(e['symbol'])} {e['family']} KILL {md(e['kill_day'])}: kill {e['kill']} close {e['close_now']} "
                                f"sfx {num(e['sfx_now'])}{hist}"))
        if _on_or_after(e.get("fill_day"), d0) and not e.get("at_mark"):
            ev.append((rank(e), f"{sym(e['symbol'])} {e['family']} FILLED {md(e['fill_day'])} at {e['fill_px']} ({pct(e.get('entry_gap_pct'))} "
                                f"under the call) close {e['close_now']} kill {e['kill']}"))
    new = [e for e in eps if _on_or_after(e.get("d_call"), d0)]
    lines += block(f"EVENTS {d0}..{sp['now']} (target / kill closes, limit fills; new episodes {len(new)})",
                   [t for _, t in sorted(ev, key=lambda x: x[0])])

    risk = [p for p in pend if (p.get("to_kill_pct") is not None and abs(p["to_kill_pct"]) <= near)
            or (p.get("fill_day") is not None and p.get("sfx_now") is not None and p["sfx_now"] <= loss)]
    risk.sort(key=lambda p: (rank(p), abs(p["to_kill_pct"]) if p.get("to_kill_pct") is not None else 99))
    lines += block(f"AT RISK (open: within {near:g}% of the kill, or filled and sfx <= {loss:g})",
                   [f"{sym(p['symbol'])} {p['family']} {key(p['last_course'])} {md(p['d_call'])}: close {p['close_now']} kill {p['kill']} "
                    f"({pct(p.get('to_kill_pct'))}) sfx {num(p['sfx_now'])} {p['verdict']}"
                    + (f" warn {p['warn_level']}" if p.get("warn_level") else "") for p in risk])

    tgt = [p for p in pend if p.get("fill_day") is not None and p.get("to_target_pct") is not None and abs(p["to_target_pct"]) <= near]
    tgt.sort(key=lambda p: (rank(p), abs(p["to_target_pct"])))
    lines += block(f"NEAR TARGET (open, filled, within {near:g}%)",
                   [f"{sym(p['symbol'])} {p['family']} {key(p['last_course'])}: close {p['close_now']} target {p['target']} "
                    f"({pct(p['to_target_pct'])}) sfx {num(p['sfx_now'])}" for p in tgt])

    ran = sorted([p for p in pend if p.get("verdict") == "RAN_AWAY"], key=lambda p: (rank(p), p.get("to_entry_pct") or 0))
    lines += block("RAN AWAY (open, never filled, the close went past the entry)",
                   [f"{sym(p['symbol'])} {p['family']} {key(p['last_course'])} {md(p['d_call'])}: entry {p['entry_hi']} close {p['close_now']} "
                    f"({pct(p.get('to_entry_pct'))} to the entry) sfx {num(p['sfx_now'])}" for p in ran])

    gaps = {(r["family"], r["bucket"]): r for r in payload.get("calib_entry") or [] if r.get("era") == "all"}
    wait = []
    for p in sorted([p for p in pend if p.get("verdict") == "WAITING"], key=lambda p: str(p["d_call"]), reverse=True):
        e = by_key.get((p["symbol"], str(p["d_call"]), p["family"])) or {}
        gb = _bucket_label(cal.get("entry_gap_edges_pct") or [2, 5, 10], cal.get("entry_gap_labels") or [], e.get("entry_gap_pct"))
        g = gaps.get((p["family"], gb)) or {}
        wait.append((rank(p), f"{sym(p['symbol'])} {p['family']} {key(p['last_course'])} {md(p['d_call'])}: limit {p['entry_hi']} "
                              f"({pct(e.get('entry_gap_pct'))} under the call) close {p['close_now']}"
                              + (f"; {gb}: limit - call {num(g.get('limit_minus_mark'))} pp, fill {g.get('fill_share')}, n {g.get('n')}" if g else "")))
    lines += block("WAITING AT A LIMIT (open, unfilled; record = waiting at that gap vs taking the call price, to today)",
                   [t for _, t in sorted(wait, key=lambda x: x[0])])
    return "\n".join(lines) + "\n"


def write_call_audit(payload: Mapping[str, Any], out_dir: str | Path, recipe: Mapping[str, Any] | None = None) -> dict[str, Any]:
    from generic_utils.run_export import write_run_export

    out = Path(out_dir)
    notes = [
        "episodes: a run of journal calls on one name in the same family (recipe families). Levels from the first call: the capital-plan limit, "
        "else the Reason's band / kill / target (kept only inside the recipe ratios to the entry), else the pack snapshot; a snapshot band over the "
        "mark is a reclaim band, so the entry is at the mark. Closes only (no intraday lows): a limit counts as filled when a close is at or through it, "
        "so fills are understated and a gap through the limit fills at the limit.",
        "Excess = the name's move minus the median US store name (market cap over the floor at the start) for the same (start, end) pair; sfx signs it "
        "by the call (bought / held +, passed / trimmed / sold / shorted -, watch read as the ticket at the call). dfx_fill_end = from the fill to the episode end.",
        "verdict: TARGET / KILLED (first close through, after the fill), WORKED / FAILED (signed excess to the end past win / loss pp), RAN_AWAY (no fill, "
        "the close went ran_away_pct over the entry), AVOIDED_LOSS / MISSED_GAIN (pass / trim / exit), PENDING / WAITING (open), FLAT / NO_FILL, "
        "SUPERSEDED (replaced the same day). outcome groups them HELD / FAILED / MISSED / OPEN / FLAT.",
        "discovery: entries = the first day of a run on a tag; fx at 7 / 14 / 28 days from the store labels minus the floor median that day, fx_now to "
        "the newest close; conv = what the judgment did with the name within conv_days (or the call in force).",
        "missed: per name the best / worst label window from `since` (or a period to today), top N each way on the missed floor; status from the calls "
        "and snaps before and during the move; pr_* = the feature's percentile in the start day on that floor (50 = median).",
        "lift: covered names only (journal snaps), quintiles within the day; t on day spreads with n_indep = span / horizon. call_lift: long and "
        "watch episodes in terciles of the read at the start. Small samples show their n.",
        "No ranking, no composite, no course chosen.",
    ]
    tables = {k: payload.get(k) or [] for k in TABLES}
    res = write_run_export(out, tool="generic_utils.call_audit", tables=tables, sources={"journal": payload["spec"]["journal"],
                           "store": payload["spec"]["store"]}, notes=notes, extra={"spec": payload["spec"]}, duckdb_name="call_audit.duckdb")
    (out / "highlights.log").write_text(highlights(payload), encoding="utf-8")
    res["highlights"] = (out / "highlights.log").as_posix()
    (out / "daily.log").write_text(daily_read(payload, recipe or load_recipe()), encoding="utf-8")
    res["daily"] = (out / "daily.log").as_posix()
    return res


def call_audit_local_main() -> None:
    payload = build_call_audit()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")
    res = write_call_audit(payload, REPO_ROOT / "logs" / "tradingview_analysis" / "call_audit" / stamp)
    print(res.get("out_dir"))


if __name__ == "__main__":
    call_audit_local_main()
