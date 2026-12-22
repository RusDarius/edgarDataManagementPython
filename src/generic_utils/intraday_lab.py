"""Intraday lab: the US session's path from every all-fields run of a day, and what each intraday state did next.

From the all-fields day files (every run: premarket, session, after-hours) on the US floor (recipe ``floor_mcap``,
``exchanges``, ``types``), cached run by run in ``cache.duckdb`` so a refresh only reads the new runs:

- ``runs``: one row per run: UTC and ET time, phase (pre / open1h / morning / midday / afternoon / post; closed and settle
  runs are kept for closes only), the share of the session elapsed, a stale flag (a session run still showing the previous
  run's closes), and the market's readings at that moment (cap-weighted day change, gap, move since the open, breadth,
  names up since the open, names over the session VWAP, the median volume pace, dispersion, the AI cluster against the
  rest, the cap-weighted premarket / after-hours change) with what the cap-weighted floor did next.
- ``cells``: group (each phase, plus ``session`` = every session phase pooled) x feature x quintile (cut inside each run)
  x target (``to_open`` premarket / after-hours mark to the open it leads into, ``to_close`` from the scan's mark to the
  close it leads into, ``overnight`` the next open's gap, ``next_day`` and ``d5`` close to close): mean excess over the run's floor median, ``lift`` against every name of the same runs (mean of
  daily differences), ``lift_t`` on days (days / span independent), each half's lift, ``hit_lift``, the raw target's
  q10 / q90 and the odds of a large drop (``p_dn``). ``dir`` up / down only when t, days, both halves and the hit rate agree
  (``print_night.direction``); ``-`` = measured, not clear.
- ``patterns``: named name-level states (recipe ``patterns``: SQL on the lab row) with the same statistics, the last day
  seen and how many names are in each now.
- ``market_reads`` / ``market_cells`` / ``market_patterns``: the market readings per group, one run per day (the latest),
  against the cap-weighted floor's next moves: rank IC with t on days / span, halves, today's quintile lift; an arrow only
  when all agree and today's reading leans. One observation a day: thin, context.
- ``today``: the last sessions' runs in order (the swing), ``today_ind``: per industry and run of the newest day the
  median move, ``ind_now``: per industry the drift from the first session run of the day to the newest run.
- ``live``: every floor name on the newest run (plus the Book and named ids) with its features, the measured cells it
  sits in per target (arrow counts and family counts, never summed), its live patterns, the risk cell's tail (recipe
  ``risk_feature``) and the Book's dollars at that tail, joined to the pack's Book and board levels.

No ranking, no cutoff beyond the floor, no course, no 0-100 composite. The day files start in late March 2026 and most
session runs are from July on: one regime, about a hundred session days. ``n_days`` says how thin a read is; an arrow is
a measured lean of excess return, not a forecast of the price.
"""

from __future__ import annotations

import json
import math
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import mean, stdev
from typing import Any, Mapping, Sequence

from generic_utils.downside_risk import cluster_members
from generic_utils.intraday import session_path
from generic_utils.market_sentiment import bucket, quantile_edges, spearman, us_dst
from generic_utils.panel_store import REPO_ROOT
from generic_utils.print_night import direction
from generic_utils.run_export import write_run_export

DEFAULT_RECIPE = REPO_ROOT / "config" / "generic_utils" / "intraday_lab.json"
TARGETS = ("to_open", "to_close", "overnight", "next_day", "d5")
SESSION = "session"
TEXT_COLUMNS = ("symbol", "exchange", "type", "company", "ind", "sector")


def load_recipe(path: str | Path | None = None) -> dict[str, Any]:
    return json.loads(Path(path or DEFAULT_RECIPE).read_text(encoding="utf-8"))


def _r(value: Any, digits: int = 3) -> float | None:
    if value is None:
        return None
    try:
        x = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) or math.isinf(x) else round(x, digits)


def _abs(path: str | Path) -> Path:
    p = Path(path)
    return p if p.is_absolute() else REPO_ROOT / p


def _sql_list(values: Sequence[Any]) -> str:
    return ", ".join("'" + str(v).replace("'", "''") + "'" for v in values) or "''"


def _qi(name: str) -> str:
    return '"' + str(name).replace('"', '""') + '"'


# --- session calendar ------------------------------------------------------------------------------------------


def holidays(recipe: Mapping[str, Any]) -> set[date]:
    return {date.fromisoformat(str(d)) for d in recipe.get("holidays") or []}


def early_closes(recipe: Mapping[str, Any]) -> set[date]:
    """US half days (13:00 ET close) from the recipe's ``early_close`` list."""
    return {date.fromisoformat(str(d)) for d in recipe.get("early_close") or []}


def is_trading(day: date, hol: set[date]) -> bool:
    return day.weekday() < 5 and day not in hol


def prev_trading(day: date, hol: set[date]) -> date:
    d = day - timedelta(days=1)
    while not is_trading(d, hol):
        d -= timedelta(days=1)
    return d


def next_trading(day: date, hol: set[date], k: int = 1) -> date:
    d = day
    for _ in range(k):
        d += timedelta(days=1)
        while not is_trading(d, hol):
            d += timedelta(days=1)
    return d


def session_phases(recipe: Mapping[str, Any]) -> list[str]:
    return [str(p[0]) for p in recipe.get("phases") or []]


def expand_phases(phases: Sequence[str], recipe: Mapping[str, Any]) -> list[str]:
    """``session`` in a recipe phase list stands for every session phase."""
    out: list[str] = []
    for p in phases:
        out += session_phases(recipe) if p == SESSION else [str(p)]
    return out


def phase_of(at: datetime, recipe: Mapping[str, Any], hol: set[date], early: set[date] | None = None) -> tuple[str, float | None]:
    """(phase, share of the cash session elapsed) of a UTC scan time. On a half day (``early``, by default the recipe's
    ``early_close``) the session ends at ``early_close_utc``: the share runs on the short session and later runs are settle / post."""
    if at.tzinfo is not None:
        at = at.astimezone(timezone.utc).replace(tzinfo=None)
    day = at.date()
    if not is_trading(day, hol):
        return "closed", None
    clock = "dst" if us_dst(day) else "std"
    lo, hi = (recipe.get("session") or {}).get(clock) or [14.5, 21.0]
    lo, hi = float(lo), float(hi)
    if day in (early_closes(recipe) if early is None else early):
        hi = float((recipe.get("early_close_utc") or {}).get(clock) or hi - 3.0)
    hour = at.hour + at.minute / 60.0 + at.second / 3600.0
    if hour < lo:
        return "pre", None
    if hour >= hi + float(recipe.get("settle_min") or 0) / 60.0:
        return "post", 1.0
    if hour >= hi:
        return "settle", 1.0
    frac = (hour - lo) / (hi - lo)
    phases = recipe.get("phases") or [["session", 0.0, 1.0]]
    for name, a, b in phases:
        if float(a) <= frac < float(b):
            return str(name), frac
    return str(phases[-1][0]), frac


def volume_pace(frac: float | None, curve: Sequence[Sequence[float]]) -> float | None:
    """Share of a normal day's volume traded by ``frac`` of the session (linear between the recipe's points)."""
    if frac is None or not curve:
        return None
    pts = sorted((float(a), float(b)) for a, b in curve)
    if frac <= pts[0][0]:
        return pts[0][1]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if frac <= x1:
            return y0 + (y1 - y0) * (frac - x0) / (x1 - x0) if x1 > x0 else y1
    return pts[-1][1]


def et_label(at: datetime) -> str:
    offset = 4 if us_dst(at.date()) else 5
    return (at - timedelta(hours=offset)).strftime("%Y-%m-%d %H:%M ET")


# --- cache -------------------------------------------------------------------------------------------------------


def day_files(root: str | Path, first_day: date | None = None) -> list[tuple[date, Path]]:
    out: list[tuple[date, Path]] = []
    base = _abs(root)
    if not base.exists():
        return out
    for folder in base.iterdir():
        m = re.fullmatch(r"(\d{2})_(\d{2})_(\d{4})", folder.name)
        if not m or not folder.is_dir():
            continue
        day = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        if first_day and day < first_day:
            continue
        files = sorted(folder.glob("tradingview_all_fields_*.duckdb"))
        if files:
            out.append((day, files[0]))
    return sorted(out)


def _cache_columns(recipe: Mapping[str, Any]) -> list[str]:
    return list(TEXT_COLUMNS) + list((recipe.get("fields") or {}).keys())


def _ensure_cache(con: Any, recipe: Mapping[str, Any]) -> bool:
    """Create the cache tables; drop them when the recipe's fields changed. True when the cache was reset."""
    want = _cache_columns(recipe)
    have = [r[0] for r in con.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name = 'rows' AND table_schema = 'main' ORDER BY ordinal_position").fetchall()]
    reset = bool(have) and have[1:] != want
    if reset:
        con.execute("DROP TABLE IF EXISTS rows")
        con.execute("DROP TABLE IF EXISTS runs")
    con.execute("CREATE TABLE IF NOT EXISTS runs (run_id VARCHAR, day DATE, at_utc TIMESTAMP, file VARCHAR, n BIGINT, read_at TIMESTAMP)")
    cols = ", ".join([f"{_qi(c)} VARCHAR" for c in TEXT_COLUMNS] + [f"{_qi(a)} DOUBLE" for a in (recipe.get("fields") or {})])
    con.execute(f"CREATE TABLE IF NOT EXISTS rows (run_id VARCHAR, {cols})")
    return reset


def connect_cache(path: str | Path, *, wait_s: float = 90.0, step_s: float = 2.0) -> Any:
    """Open the run cache read-write; while another run holds it (a refresh suite and a manual run at the same time), wait up to
    ``wait_s`` seconds instead of failing."""
    import time

    import duckdb

    deadline = time.monotonic() + max(0.0, wait_s)
    while True:
        try:
            return duckdb.connect(str(path))
        except duckdb.IOException as exc:
            text = str(exc).lower()
            busy = "being used by another process" in text or "lock" in text
            if not busy or time.monotonic() >= deadline:
                raise
            time.sleep(step_s)


def update_cache(recipe: Mapping[str, Any], *, cache: str | Path | None = None, rebuild: bool = False) -> dict[str, Any]:
    """Append every run not yet cached (floor rows, the recipe's fields) from the day files."""

    path = _abs(cache or recipe.get("cache") or "logs/tradingview_analysis/intraday_lab/cache.duckdb")
    path.parent.mkdir(parents=True, exist_ok=True)
    first = date.fromisoformat(str(recipe["first_day"])) if recipe.get("first_day") else None
    fields: Mapping[str, str] = recipe.get("fields") or {}
    floor = float(recipe.get("floor_mcap") or 0)
    con = connect_cache(path, wait_s=float(recipe.get("cache_wait_s") or 90))
    added, skipped, files = 0, [], 0
    try:
        if rebuild:
            con.execute("DROP TABLE IF EXISTS rows")
            con.execute("DROP TABLE IF EXISTS runs")
        reset = _ensure_cache(con, recipe)
        seen = {r[0] for r in con.execute("SELECT run_id FROM runs").fetchall()}
        for day, file in day_files(recipe.get("root") or "", first):
            try:
                con.execute(f"ATTACH '{file.as_posix()}' AS src (READ_ONLY)")
            except Exception as exc:  # noqa: BLE001 - a locked or broken day file is reported and skipped, the rest still load
                skipped.append(f"{file.name}: {str(exc).splitlines()[0][:120]}")
                continue
            try:
                files += 1
                cols = {r[0] for r in con.execute(
                    "SELECT column_name FROM information_schema.columns WHERE table_catalog = 'src' AND table_name = 'all_fields_rows'").fetchall()}
                runs = con.execute("SELECT run_id, created_at_utc FROM src.run_metadata").fetchall()
                new = [(rid, at) for rid, at in runs if rid not in seen]
                if not new:
                    continue
                if not {"symbol", "market_cap_basic"} <= cols:
                    con.executemany("INSERT INTO runs VALUES (?, ?, ?, ?, 0, now())", [(rid, day, at, file.as_posix()) for rid, at in new])
                    continue
                text = [
                    "symbol",
                    "split_part(symbol, ':', 1)",
                    "CAST(type AS VARCHAR)" if "type" in cols else "CAST(NULL AS VARCHAR)",
                    "CAST(description AS VARCHAR)" if "description" in cols else "CAST(NULL AS VARCHAR)",
                    "CAST(industry AS VARCHAR)" if "industry" in cols else "CAST(NULL AS VARCHAR)",
                    "CAST(sector AS VARCHAR)" if "sector" in cols else "CAST(NULL AS VARCHAR)",
                ]
                nums = [f"TRY_CAST({_qi(f)} AS DOUBLE)" if f in cols else "CAST(NULL AS DOUBLE)" for f in fields.values()]
                where = [f"run_id IN ({_sql_list([r for r, _ in new])})",
                         f"split_part(symbol, ':', 1) IN ({_sql_list(recipe.get('exchanges') or [])})",
                         f"TRY_CAST(market_cap_basic AS DOUBLE) >= {floor}"]
                if "type" in cols and recipe.get("types"):
                    where.append(f"CAST(type AS VARCHAR) IN ({_sql_list(recipe['types'])})")
                con.execute(f"INSERT INTO rows SELECT run_id, {', '.join(text + nums)} FROM src.all_fields_rows WHERE {' AND '.join(where)}")
                counts = dict(con.execute(f"SELECT run_id, count(*) FROM rows WHERE run_id IN ({_sql_list([r for r, _ in new])}) GROUP BY 1").fetchall())
                con.executemany("INSERT INTO runs VALUES (?, ?, ?, ?, ?, now())",
                                [(rid, day, at, file.as_posix(), int(counts.get(rid) or 0)) for rid, at in new])
                added += len(new)
                seen.update(r for r, _ in new)
            finally:
                con.execute("DETACH src")
        n_runs, n_rows = con.execute("SELECT count(*), sum(n) FROM runs").fetchone()
    finally:
        con.close()
    return {"cache": path.as_posix(), "files": files, "added_runs": added, "runs": int(n_runs or 0), "rows": int(n_rows or 0),
            "skipped": skipped, "reset": bool(rebuild or reset)}


# --- runs, closes, the lab table -----------------------------------------------------------------------------------


def annotate_runs(con: Any, recipe: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Phase, pace, stale flag, close source and target days per cached run; also written to the temp table ``rp``."""
    hol, early = holidays(recipe), early_closes(recipe)
    sess = set(session_phases(recipe))
    curve = recipe.get("volume_curve") or []
    rows = con.execute("SELECT run_id, day, at_utc, n FROM runs WHERE n > 0 ORDER BY at_utc").fetchall()
    out: list[dict[str, Any]] = []
    for rid, day, at, n in rows:
        phase, frac = phase_of(at, recipe, hol, early)
        pace = 1.0 if phase == "post" else volume_pace(frac, curve) if phase in sess else None
        out.append({"run_id": rid, "day": at.date(), "file_day": day, "at_utc": at, "n": int(n), "phase": phase, "frac": _r(frac, 3),
                    "pace": _r(pace, 3), "stale": False})
    pairs = [(r["run_id"], out[i - 1]["run_id"]) for i, r in enumerate(out) if i and r["phase"] in sess]
    if pairs:
        con.execute("CREATE OR REPLACE TEMP TABLE pm (run_id VARCHAR, prev_id VARCHAR)")
        con.executemany("INSERT INTO pm VALUES (?, ?)", pairs)
        share = dict(con.execute("""
            SELECT pm.run_id, avg(CASE WHEN a.close = b.close THEN 1.0 ELSE 0.0 END)
            FROM pm JOIN rows a ON a.run_id = pm.run_id JOIN rows b ON b.run_id = pm.prev_id AND b.symbol = a.symbol
            GROUP BY 1""").fetchall())
        cut = float(recipe.get("stale_same_close_share") or 0.8)
        for r in out:
            if r["phase"] in sess and (share.get(r["run_id"]) or 0.0) >= cut:
                r["stale"] = True
    for r in out:
        day, phase = r["day"], r["phase"]
        live = phase in sess and not r["stale"]
        r["anchor"] = None
        if phase == "pre" or live:
            r["anchor"] = day
        elif phase == "post":
            r["anchor"] = next_trading(day, hol)
        r["n1"] = next_trading(r["anchor"], hol) if r["anchor"] else None
        r["n5"] = next_trading(r["anchor"], hol, 5) if r["anchor"] else None
        if phase == "post":
            r["cday"], r["cprio"], r["ckind"] = day, 1, "close"
        elif phase in ("pre", "closed") or (phase in sess and r["stale"]):
            r["cday"], r["cprio"], r["ckind"] = prev_trading(day, hol), 2, "close"
        elif live:
            r["cday"], r["cprio"], r["ckind"] = prev_trading(day, hol), 3, "implied"
        else:
            r["cday"], r["cprio"], r["ckind"] = None, None, None
        r["gap_ok"] = bool(live or phase == "post")
        r["lab"] = bool(phase in ("pre", "post") or live)
        r["at_et"] = et_label(r["at_utc"])
    con.execute("""CREATE OR REPLACE TEMP TABLE rp (run_id VARCHAR, day DATE, at_utc TIMESTAMP, phase VARCHAR, frac DOUBLE, pace DOUBLE,
                   stale BOOLEAN, anchor DATE, n1 DATE, n5 DATE, cday DATE, cprio INTEGER, ckind VARCHAR, gap_ok BOOLEAN, lab BOOLEAN)""")
    con.executemany("INSERT INTO rp VALUES (" + ", ".join("?" * 15) + ")",
                    [(r["run_id"], r["day"], r["at_utc"], r["phase"], r["frac"], r["pace"], r["stale"], r["anchor"], r["n1"], r["n5"],
                      r["cday"], r["cprio"], r["ckind"], r["gap_ok"], r["lab"]) for r in out])
    return out


def build_closes(con: Any) -> None:
    """Temp tables ``closes`` (symbol, day, close) and ``opens`` (symbol, day, gap) from the annotated runs."""
    con.execute("""
        CREATE OR REPLACE TEMP TABLE closes AS
        SELECT r.symbol, rp.cday AS day,
               arg_min(CASE WHEN rp.ckind = 'implied' THEN r.close / (1 + r.change / 100) ELSE r.close END,
                       rp.cprio * 1e10 + epoch(rp.at_utc)) AS close
        FROM rows r JOIN rp USING (run_id)
        WHERE rp.cday IS NOT NULL AND r.close > 0 AND (rp.ckind = 'close' OR (r.change IS NOT NULL AND r.change > -99))
        GROUP BY 1, 2""")
    con.execute("""
        CREATE OR REPLACE TEMP TABLE opens AS
        SELECT r.symbol, rp.day, arg_min(r.gap, epoch(rp.at_utc)) AS gap
        FROM rows r JOIN rp USING (run_id) WHERE rp.gap_ok AND r.gap IS NOT NULL GROUP BY 1, 2""")


def feature_sql(recipe: Mapping[str, Any]) -> list[str]:
    out = []
    for name, spec in (recipe.get("features") or {}).items():
        phases = expand_phases(spec.get("phases") or [SESSION], recipe)
        out.append(f"CASE WHEN phase IN ({_sql_list(phases)}) THEN ({spec['sql']}) END AS {_qi(name)}")
    return out


def build_lab(con: Any, recipe: Mapping[str, Any]) -> None:
    """Temp table ``lab``: one row per name and lab run with the mark, features, raw targets and their excess (``x_<t>``)."""
    inds, ids = cluster_members(recipe)
    clus = f"(ind IN ({_sql_list(inds)}) OR split_part(symbol, ':', 2) IN ({_sql_list(ids)}))"
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE lab0 AS
        WITH b AS (
            SELECT r.*, rp.day, rp.at_utc, rp.phase, rp.frac, rp.pace, rp.anchor, rp.n1, rp.n5,
                   CASE WHEN rp.phase = 'pre' THEN r.close * (1 + r.pm_chg / 100)
                        WHEN rp.phase = 'post' THEN r.close * (1 + r.ah_chg / 100)
                        ELSE r.close END AS px,
                   {clus} AS ai
            FROM rows r JOIN rp USING (run_id)
            WHERE rp.lab
            QUALIFY row_number() OVER (PARTITION BY r.run_id, r.symbol ORDER BY r.mcap DESC NULLS LAST) = 1
        )
        SELECT b.*,
               CASE WHEN b.phase = 'pre' THEN 100 * ((1 + o0.gap / 100) / NULLIF(1 + b.pm_chg / 100, 0) - 1)
                    WHEN b.phase = 'post' THEN 100 * ((1 + o0.gap / 100) / NULLIF(1 + b.ah_chg / 100, 0) - 1) END AS to_open,
               100 * (ca.close / NULLIF(b.px, 0) - 1) AS to_close,
               og.gap AS overnight,
               100 * (c1.close / NULLIF(ca.close, 0) - 1) AS next_day,
               100 * (c5.close / NULLIF(ca.close, 0) - 1) AS d5
        FROM b
        LEFT JOIN closes ca ON ca.symbol = b.symbol AND ca.day = b.anchor
        LEFT JOIN opens o0 ON o0.symbol = b.symbol AND o0.day = b.anchor
        LEFT JOIN opens og ON og.symbol = b.symbol AND og.day = b.n1
        LEFT JOIN closes c1 ON c1.symbol = b.symbol AND c1.day = b.n1
        LEFT JOIN closes c5 ON c5.symbol = b.symbol AND c5.day = b.n5""")
    for t, spec in (recipe.get("targets") or {}).items():
        cap = float(spec.get("max_abs") or 1e9)
        con.execute(f"UPDATE lab0 SET {_qi(t)} = NULL WHERE abs({_qi(t)}) > {cap}")
    xs = ", ".join(f"{_qi(t)} - median({_qi(t)}) OVER (PARTITION BY run_id) AS {_qi('x_' + t)}" for t in TARGETS)
    # a feature named like a raw field (gap, from_open, pm_chg ...) replaces it: the raw value is yesterday's outside its phases
    raw_cols = {r[0] for r in con.execute("DESCRIBE lab0").fetchall()}
    shadow = [f for f in (recipe.get("features") or {}) if f in raw_cols]
    star = f"* EXCLUDE ({', '.join(_qi(f) for f in shadow)})" if shadow else "*"
    con.execute(f"CREATE OR REPLACE TEMP TABLE lab AS SELECT {star}, {', '.join(feature_sql(recipe))}, {xs} FROM lab0")
    con.execute("DROP TABLE lab0")


# --- name-level cells ---------------------------------------------------------------------------------------------


def day_stats(cell: Mapping[date, Sequence[float]], base: Mapping[date, Sequence[float]], *, span: int, min_cell_day: int) -> dict[str, Any]:
    """Daily differences cell - base (each a (sum, n, pos) triple per day): lift, t on days / span, halves, hit lift."""
    days = sorted(d for d, v in cell.items() if v[1] >= min_cell_day and base.get(d) and base[d][1] > 0)
    diffs = [cell[d][0] / cell[d][1] - base[d][0] / base[d][1] for d in days]
    s_c, n_c, p_c = (sum(cell[d][i] for d in days) for i in range(3))
    s_b, n_b, p_b = (sum(base[d][i] for d in days) for i in range(3))
    out: dict[str, Any] = {"n_days": len(days), "n": int(n_c), "mean_x": _r(s_c / n_c, 3) if n_c else None}
    if len(diffs) < 3:
        return out | {"lift": _r(mean(diffs), 3) if diffs else None}
    lift = mean(diffs)
    sd = stdev(diffs)
    n_ind = len(diffs) / max(1, span)
    half = len(diffs) // 2
    out.update({
        "lift": _r(lift, 3),
        "lift_t": _r(lift / sd * math.sqrt(n_ind), 2) if sd > 0 and n_ind > 0 else None,
        "half1_lift": _r(mean(diffs[:half]), 3) if half else None,
        "half2_lift": _r(mean(diffs[half:]), 3) if len(diffs) - half else None,
        "hit": _r(100.0 * p_c / n_c, 1) if n_c else None,
        "hit_lift": _r(100.0 * p_c / n_c - 100.0 * p_b / n_b, 1) if n_c and n_b else None,
        "first_day": days[0].isoformat(), "last_day": days[-1].isoformat(),
    })
    return out


def _mark(cell: Mapping[str, Any]) -> str | None:
    lift = cell.get("lift")
    if lift is None:
        return None
    arrow = {"up": "▲", "down": "▼"}.get(str(cell.get("dir") or ""), "")
    return f"{arrow}{lift:+.2f}"


def name_cells(con: Any, recipe: Mapping[str, Any]) -> list[dict[str, Any]]:
    cfg = recipe.get("measure") or {}
    k, min_run = int(cfg.get("quantiles") or 5), int(cfg.get("min_run_names") or 100)
    feats = list((recipe.get("features") or {}).keys())
    tspec = recipe.get("targets") or {}
    sess = session_phases(recipe)
    keep = ", ".join(["run_id", "day", "phase"] + [_qi(t) for t in TARGETS] + [_qi("x_" + t) for t in TARGETS] + [_qi(f) for f in feats])
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE lq AS
        SELECT *, ntile({k}) OVER (PARTITION BY run_id, feature ORDER BY x) AS q, count(*) OVER (PARTITION BY run_id, feature) AS n_run
        FROM (UNPIVOT (SELECT {keep} FROM lab) ON {', '.join(_qi(f) for f in feats)} INTO NAME feature VALUE x)""")
    con.execute(f"DELETE FROM lq WHERE n_run < {min_run}")
    sums = ", ".join(f"sum({_qi('x_' + t)}), count({_qi('x_' + t)}), count(*) FILTER (WHERE {_qi('x_' + t)} > 0)" for t in TARGETS)
    raw = con.execute(f"SELECT phase, feature, q, day, {sums} FROM lq GROUP BY ALL").fetchall()
    # acc[(grp, feature, q, target)][day] = [sum, n, pos]; q = 0 is every name of the group's runs
    acc: dict[tuple, dict[date, list[float]]] = {}
    for row in raw:
        phase, feat, q, day = row[:4]
        grps = [phase] + ([SESSION] if phase in sess else [])
        for i, t in enumerate(TARGETS):
            s, n, p = row[4 + 3 * i: 7 + 3 * i]
            if not n:
                continue
            for g in grps:
                for qq in (q, 0):
                    cur = acc.setdefault((g, feat, qq, t), {}).setdefault(day, [0.0, 0, 0])
                    cur[0] += s or 0.0
                    cur[1] += n
                    cur[2] += p
    tails: dict[tuple, dict[str, Any]] = {}
    tail_sql = ", ".join(
        f"quantile_cont({_qi(t)}, 0.1), quantile_cont({_qi(t)}, 0.9), "
        f"avg(CASE WHEN {_qi(t)} <= -{float((tspec.get(t) or {}).get('drop_pct') or 5)} THEN 1.0 WHEN {_qi(t)} IS NOT NULL THEN 0.0 END)"
        for t in TARGETS)
    for row in con.execute(f"""
            SELECT coalesce(phase, sgrp) AS grp, feature, coalesce(q, 0) AS q, {tail_sql}
            FROM (SELECT *, CASE WHEN phase IN ({_sql_list(sess)}) THEN '{SESSION}' END AS sgrp FROM lq)
            GROUP BY GROUPING SETS ((phase, feature, q), (sgrp, feature, q), (phase, feature), (sgrp, feature))""").fetchall():
        grp, feat, q = row[:3]
        if grp is None:
            continue
        tails[(grp, feat, int(q))] = {t: row[3 + 3 * i: 6 + 3 * i] for i, t in enumerate(TARGETS)}
    t_min, min_days = float(cfg.get("t_min") or 2.0), int(cfg.get("min_days") or 20)
    min_cell_day = int(cfg.get("min_cell_day") or 10)
    fam = {f: (recipe["features"][f] or {}).get("family") for f in feats}
    out: list[dict[str, Any]] = []
    for (grp, feat, q, t), days in acc.items():
        if q == 0:
            continue
        base = acc.get((grp, feat, 0, t)) or {}
        st = day_stats(days, base, span=int((tspec.get(t) or {}).get("span") or 1), min_cell_day=min_cell_day)
        tl = (tails.get((grp, feat, q)) or {}).get(t) or (None, None, None)
        bt = (tails.get((grp, feat, 0)) or {}).get(t) or (None, None, None)
        row = {"grp": grp, "feature": feat, "family": fam.get(feat), "q": int(q), "target": t, **st,
               "q10": _r(tl[0], 2), "q90": _r(tl[1], 2), "p_dn": _r(100.0 * tl[2], 1) if tl[2] is not None else None,
               "base_q10": _r(bt[0], 2), "base_p_dn": _r(100.0 * bt[2], 1) if bt[2] is not None else None}
        row["dir"] = direction({**row, "n": row.get("n_days")}, t_min=t_min, min_n=min_days, require_halves=bool(cfg.get("require_halves", True)),
                               require_hit=bool(cfg.get("require_hit", True)))
        row["read"] = _mark(row)
        out.append(row)
    order = {g: i for i, g in enumerate(["pre"] + sess + [SESSION, "post"])}
    out.sort(key=lambda r: (order.get(r["grp"], 99), r["feature"], r["target"], r["q"]))
    return out


# --- patterns ---------------------------------------------------------------------------------------------------


def name_patterns(con: Any, recipe: Mapping[str, Any], live_run: str | None) -> tuple[list[dict[str, Any]], dict[str, list[str]]]:
    cfg = recipe.get("measure") or {}
    tspec = recipe.get("targets") or {}
    t_min, min_days = float(cfg.get("t_min") or 2.0), int(cfg.get("min_days") or 20)
    sums = ", ".join(f"sum({_qi('x_' + t)}), count({_qi('x_' + t)}), count(*) FILTER (WHERE {_qi('x_' + t)} > 0)" for t in TARGETS)
    base_cache: dict[tuple, dict[str, dict[date, list[float]]]] = {}
    out: list[dict[str, Any]] = []
    live: dict[str, list[str]] = {}
    for pat in recipe.get("patterns") or []:
        phases = expand_phases(pat.get("phases") or [SESSION], recipe)
        key = tuple(phases)
        if key not in base_cache:
            rows = con.execute(f"SELECT day, {sums} FROM lab WHERE phase IN ({_sql_list(phases)}) GROUP BY day").fetchall()
            base_cache[key] = {t: {r[0]: list(r[1 + 3 * i: 4 + 3 * i]) for r in rows if r[2 + 3 * i]} for i, t in enumerate(TARGETS)}
        try:
            rows = con.execute(f"SELECT day, {sums} FROM lab WHERE phase IN ({_sql_list(phases)}) AND ({pat['where']}) GROUP BY day").fetchall()
            tails = con.execute("SELECT " + ", ".join(
                f"quantile_cont({_qi(t)}, 0.1), avg(CASE WHEN {_qi(t)} <= -{float((tspec.get(t) or {}).get('drop_pct') or 5)} THEN 1.0 "
                f"WHEN {_qi(t)} IS NOT NULL THEN 0.0 END)" for t in TARGETS)
                + f", count(*), max(day) FROM lab WHERE phase IN ({_sql_list(phases)}) AND ({pat['where']})").fetchone()
            members = [r[0] for r in con.execute(
                f"SELECT symbol FROM lab WHERE run_id = ? AND phase IN ({_sql_list(phases)}) AND ({pat['where']}) ORDER BY mcap DESC",
                [live_run]).fetchall()] if live_run else []
        except Exception as exc:  # noqa: BLE001 - a recipe condition naming a missing column is reported, not fatal
            out.append({"pattern": pat.get("name"), "family": pat.get("family"), "where": pat.get("where"), "error": str(exc).splitlines()[0]})
            continue
        row: dict[str, Any] = {"pattern": pat.get("name"), "family": pat.get("family"), "phases": " ".join(pat.get("phases") or []),
                               "where": pat.get("where"), "read_note": pat.get("read"), "n_rows": int(tails[-2] or 0),
                               "last_day": tails[-1].isoformat() if tails[-1] else None, "live_n": len(members),
                               "live_names": " ".join(members[:12])}
        for i, t in enumerate(TARGETS):
            cell = {r[0]: list(r[1 + 3 * i: 4 + 3 * i]) for r in rows if r[2 + 3 * i]}
            st = day_stats(cell, base_cache[key][t], span=int((tspec.get(t) or {}).get("span") or 1), min_cell_day=1)
            st["dir"] = direction({**st, "n": st.get("n_days")}, t_min=t_min, min_n=min_days, require_halves=bool(cfg.get("require_halves", True)),
                                  require_hit=bool(cfg.get("require_hit", True)))
            row.update({f"{t}_days": st.get("n_days"), f"{t}_mean": st.get("mean_x"), f"{t}_lift": st.get("lift"), f"{t}_t": st.get("lift_t"),
                        f"{t}_h1": st.get("half1_lift"), f"{t}_h2": st.get("half2_lift"), f"{t}_hit_lift": st.get("hit_lift"),
                        f"{t}_dir": st.get("dir"), f"{t}_read": _mark(st),
                        f"{t}_q10": _r(tails[2 * i], 2), f"{t}_p_dn": _r(100.0 * tails[2 * i + 1], 1) if tails[2 * i + 1] is not None else None})
        out.append(row)
        for sym in members:
            live.setdefault(sym, []).append(str(pat.get("name")))
    return out, live


# --- market readings ----------------------------------------------------------------------------------------------


def market_runs(con: Any, recipe: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Per lab run: the market readings and the cap-weighted floor's targets."""
    def capw(expr: str) -> str:
        return f"sum(mcap * ({expr})) FILTER (WHERE ({expr}) IS NOT NULL AND mcap > 0) / sum(mcap) FILTER (WHERE ({expr}) IS NOT NULL AND mcap > 0)"

    def share(cond: str, known: str) -> str:
        return f"100 * avg(CASE WHEN {cond} THEN 1.0 WHEN {known} IS NOT NULL THEN 0.0 END)"

    sql = f"""
        SELECT run_id, count(*) AS n,
               {capw('change')} AS cap_chg, {capw('gap')} AS cap_gap, {capw('from_open')} AS cap_from_open,
               {share('change > 0', 'change')} AS breadth, {share('from_open > 0', 'from_open')} AS up_open,
               {share('close > vwap', 'vwap')} AS above_vwap, median(relvol_pace) AS relvol_med, stddev_samp(change) AS disp,
               sum(mcap * change) FILTER (WHERE ai AND change IS NOT NULL) / sum(mcap) FILTER (WHERE ai AND change IS NOT NULL)
                 - sum(mcap * change) FILTER (WHERE NOT ai AND change IS NOT NULL) / sum(mcap) FILTER (WHERE NOT ai AND change IS NOT NULL) AS ai_spread,
               {capw('pm_chg')} AS cap_pm, {share('pm_chg > 0', 'pm_chg')} AS pm_breadth, {capw('ah_chg')} AS cap_ah,
               {', '.join(f"{capw(_qi(t))} AS {_qi('m_' + t)}" for t in TARGETS)}
        FROM lab GROUP BY run_id"""
    cur = con.execute(sql)
    names = [d[0] for d in cur.description]
    out = {r[0]: dict(zip(names, r)) for r in cur.fetchall()}
    return out


def _market_rows(runs: Sequence[Mapping[str, Any]], mkt: Mapping[str, Mapping[str, Any]], recipe: Mapping[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """Per group: one row per day (the latest lab run of that group that day), indicators kept only in their phases."""
    sess = set(session_phases(recipe))
    ind_ph = {k: set(expand_phases(v.get("phases") or [SESSION], recipe)) for k, v in (recipe.get("market_indicators") or {}).items()}
    groups: dict[str, dict[date, dict[str, Any]]] = {}
    for r in runs:
        if not r.get("lab") or r["run_id"] not in mkt:
            continue
        m = mkt[r["run_id"]]
        row = {"day": r["day"], "run_id": r["run_id"], "phase": r["phase"], "at_et": r["at_et"]}
        for k, ph in ind_ph.items():
            row[k] = _r(m.get(k), 4) if r["phase"] in ph else None
        for t in TARGETS:
            row[t] = _r(m.get("m_" + t), 4)
        for g in [r["phase"]] + ([SESSION] if r["phase"] in sess else []):
            groups.setdefault(g, {})[r["day"]] = row
    return {g: [v[d] for d in sorted(v)] for g, v in groups.items()}


def market_measure(rows_by_grp: Mapping[str, Sequence[Mapping[str, Any]]], recipe: Mapping[str, Any], today: date) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    cfg = recipe.get("market_measure") or {}
    k, t_min, min_days = int(cfg.get("quantiles") or 5), float(cfg.get("t_min") or 2.0), int(cfg.get("min_days") or 15)
    min_cell, hi_p, lo_p = int(cfg.get("min_cell_n") or 4), float(cfg.get("hi_pctl") or 60), float(cfg.get("lo_pctl") or 40)
    tspec = recipe.get("targets") or {}
    reads, cells = [], []
    for grp, rows in rows_by_grp.items():
        now_row = rows[-1] if rows and rows[-1]["day"] == today else None
        for name, meta in (recipe.get("market_indicators") or {}).items():
            hist = [r for r in rows if r.get(name) is not None]
            if len(hist) < 5:
                continue
            now = now_row.get(name) if now_row else None
            vals = [float(r[name]) for r in hist]
            row: dict[str, Any] = {"grp": grp, "indicator": name, "family": meta.get("family"), "label": meta.get("label"),
                                   "value": _r(now, 3), "n_days": len(hist), "at_et": now_row["at_et"] if now_row else None}
            edges = quantile_edges(vals, k) if len(vals) >= k * 2 else []
            q_now = bucket(float(now), edges) if now is not None and edges else None
            if now is not None:
                below = sum(1 for v in vals if v < now) + 0.5 * sum(1 for v in vals if v == now)
                row["pctl"] = _r(100.0 * below / len(vals), 0)
            row["q"] = q_now
            for t in TARGETS:
                span = int((tspec.get(t) or {}).get("span") or 1)
                pairs = [(float(r[name]), float(r[t])) for r in hist if r.get(t) is not None]
                n = len(pairs)
                ic = spearman([p[0] for p in pairs], [p[1] for p in pairs]) if n >= 10 else None
                n_ind = n / span
                tt = ic * math.sqrt((n_ind - 2) / max(1e-9, 1 - ic * ic)) if ic is not None and n_ind > 2 else None
                half = n // 2
                ic1 = spearman([p[0] for p in pairs[:half]], [p[1] for p in pairs[:half]]) if half >= 8 else None
                ic2 = spearman([p[0] for p in pairs[half:]], [p[1] for p in pairs[half:]]) if n - half >= 8 else None
                base = mean(p[1] for p in pairs) if pairs else None
                by_q: dict[int, list[float]] = {}
                if edges:
                    for x, y in pairs:
                        by_q.setdefault(bucket(x, edges), []).append(y)
                    for q in range(1, k + 1):
                        ys = by_q.get(q) or []
                        cells.append({"grp": grp, "indicator": name, "target": t, "q": q, "n": len(ys),
                                      "mean": _r(mean(ys), 3) if ys else None,
                                      "hit": _r(100.0 * sum(1 for y in ys if y > 0) / len(ys), 0) if ys else None,
                                      "lift": _r(mean(ys) - base, 3) if ys and base is not None else None, "today": q == q_now})
                ys = by_q.get(q_now) or [] if q_now else []
                lift = mean(ys) - base if ys and base is not None else None
                lean = 0
                if ic is not None and row.get("pctl") is not None:
                    sign = 1 if ic > 0 else -1
                    lean = sign if row["pctl"] >= hi_p else -sign if row["pctl"] <= lo_p else 0
                sure = (tt is not None and abs(tt) >= t_min and n >= min_days and ic1 is not None and ic2 is not None
                        and ic1 * ic > 0 and ic2 * ic > 0 and len(ys) >= min_cell and lift is not None and lean != 0 and lift * lean > 0)
                row.update({f"ic_{t}": _r(ic, 3), f"t_{t}": _r(tt, 2), f"n_{t}": n, f"lift_{t}": _r(lift, 3),
                            f"dir_{t}": ("up" if lean > 0 else "down") if sure else "",
                            f"read_{t}": (f"{'▲' if lean > 0 else '▼'}{lift:+.2f}" if sure else (f"{lift:+.2f}" if lift is not None else None))})
            reads.append(row)
    return reads, cells


def market_patterns(rows_by_grp: Mapping[str, Sequence[Mapping[str, Any]]], recipe: Mapping[str, Any], today: date) -> list[dict[str, Any]]:
    import duckdb

    out = []
    cols = ["day"] + list((recipe.get("market_indicators") or {}).keys()) + list(TARGETS)
    for pat in recipe.get("market_patterns") or []:
        for grp in pat.get("phases") or [SESSION]:
            rows = rows_by_grp.get(grp) or []
            if not rows:
                continue
            con = duckdb.connect()
            try:
                con.execute("CREATE TABLE d (" + ", ".join(f"{_qi(c)} {'DATE' if c == 'day' else 'DOUBLE'}" for c in cols) + ")")
                con.executemany("INSERT INTO d VALUES (" + ", ".join("?" * len(cols)) + ")", [[r.get(c) for c in cols] for r in rows])
                try:
                    hits = sorted(d for (d,) in con.execute(f"SELECT day FROM d WHERE {pat['where']}").fetchall())
                except Exception as exc:  # noqa: BLE001 - a recipe condition naming a missing column is reported, not fatal
                    out.append({"pattern": pat.get("name"), "grp": grp, "error": str(exc).splitlines()[0]})
                    continue
            finally:
                con.close()
            hit_set = set(hits)
            row: dict[str, Any] = {"pattern": pat.get("name"), "grp": grp, "where": pat.get("where"), "read_note": pat.get("read"),
                                   "days": len(hits), "last": hits[-1].isoformat() if hits else None, "live": today in hit_set}
            for t in TARGETS:
                ys = [r[t] for r in rows if r["day"] in hit_set and r.get(t) is not None]
                base = [r[t] for r in rows if r.get(t) is not None]
                row.update({f"n_{t}": len(ys), f"mean_{t}": _r(mean(ys), 3) if ys else None,
                            f"hit_{t}": _r(100.0 * sum(1 for y in ys if y > 0) / len(ys), 0) if ys else None,
                            f"lift_{t}": _r(mean(ys) - mean(base), 3) if ys and base else None})
            out.append(row)
    return out


# --- today and live names ------------------------------------------------------------------------------------------


def _pick_live(runs: Sequence[Mapping[str, Any]], recipe: Mapping[str, Any]) -> dict[str, Any] | None:
    lab = [r for r in runs if r.get("lab")]
    if not lab:
        return None
    day = lab[-1]["day"]
    sess = set(session_phases(recipe))
    todays = [r for r in lab if r["day"] == day]
    for pick in ([r for r in todays if r["phase"] in sess or r["phase"] == "post"], todays):
        if pick:
            return pick[-1]
    return lab[-1]


def today_tables(con: Any, runs: Sequence[Mapping[str, Any]], mkt: Mapping[str, Mapping[str, Any]], recipe: Mapping[str, Any],
                 live: Mapping[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], dict[str, dict[str, Any]]]:
    hol = holidays(recipe)
    sess = set(session_phases(recipe))
    day = live["day"]
    first_day = day
    for _ in range(max(0, int(recipe.get("today_sessions") or 2) - 1)):
        first_day = prev_trading(first_day, hol)
    keep = [k for k in (recipe.get("market_indicators") or {})]
    ind_ph = {k: set(expand_phases(v.get("phases") or [SESSION], recipe)) for k, v in (recipe.get("market_indicators") or {}).items()}
    today = []
    for r in runs:
        if r["day"] < first_day or not r.get("lab"):
            continue
        m = mkt.get(r["run_id"]) or {}
        row = {"at_et": r["at_et"], "day": r["day"].isoformat(), "phase": r["phase"], "frac": r["frac"], "run_id": r["run_id"], "n": m.get("n")}
        for k in keep:
            row[k] = _r(m.get(k), 3) if r["phase"] in ind_ph[k] else None
        for t in TARGETS:
            row["m_" + t] = _r(m.get("m_" + t), 3)
        today.append(row)
    day_runs = [r for r in runs if r["day"] == day and r.get("lab")]
    ind_rows = []
    for r in day_runs:
        expr = "pm_chg" if r["phase"] == "pre" else "ah_chg" if r["phase"] == "post" else "change"
        for ind, n, med, vw in con.execute(f"""
                SELECT ind, count(*), median({expr}), 100 * avg(CASE WHEN close > vwap THEN 1.0 WHEN vwap IS NOT NULL THEN 0.0 END)
                FROM lab WHERE run_id = ? AND ind IS NOT NULL GROUP BY ind""", [r["run_id"]]).fetchall():
            ind_rows.append({"ind": ind, "at_et": r["at_et"], "phase": r["phase"], "field": expr, "n": n, "med": _r(med, 2),
                             "above_vwap": _r(vw, 0) if r["phase"] in sess else None})
    first_live = next((r for r in day_runs if r["phase"] in sess), None)
    ind_now: list[dict[str, Any]] = []
    drift: dict[str, dict[str, Any]] = {}
    if first_live and live["phase"] in sess | {"post"} and first_live["run_id"] != live["run_id"]:
        for sym, chg_a, chg_b, d in con.execute("""
                SELECT b.symbol, a.change, b.change, 100 * (b.close / NULLIF(a.close, 0) - 1)
                FROM lab b JOIN lab a ON a.symbol = b.symbol AND a.run_id = ? WHERE b.run_id = ?""",
                [first_live["run_id"], live["run_id"]]).fetchall():
            drift[sym] = {"drift_today": _r(d, 2), "path_today": session_path(chg_a, d)}
        for row in con.execute("""
                SELECT b.ind, count(*), median(a.change), median(b.change), median(100 * (b.close / NULLIF(a.close, 0) - 1)),
                       100 * avg(CASE WHEN b.close > a.close THEN 1.0 ELSE 0.0 END), sum(b.mcap) / 1e9
                FROM lab b JOIN lab a ON a.symbol = b.symbol AND a.run_id = ? WHERE b.run_id = ? AND b.ind IS NOT NULL GROUP BY b.ind""",
                [first_live["run_id"], live["run_id"]]).fetchall():
            ind, n, ca, cb, dm, up, cap = row
            ind_now.append({"ind": ind, "n": n, "mcap_b": _r(cap, 1), "chg_first": _r(ca, 2), "chg_now": _r(cb, 2), "drift_med": _r(dm, 2),
                            "drift_up_pct": _r(up, 0), "path": session_path(ca, dm), "first_et": first_live["at_et"], "now_et": live["at_et"]})
        ind_now.sort(key=lambda r: -(r["drift_med"] or 0))
    return today, ind_rows, ind_now, drift


def _join_rows(pack: Path | None, spec: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    import duckdb

    if not pack:
        return {}
    db = Path(str(spec.get("db") or "").replace("{PACK}", pack.as_posix()))
    if not db.exists():
        return {}
    fields = [str(f) for f in spec.get("fields") or []]
    con = duckdb.connect(str(db), read_only=True)
    try:
        have = {r[0] for r in con.execute("SELECT column_name FROM information_schema.columns WHERE table_name = ?", [spec["table"]]).fetchall()}
        cols = [f for f in fields if f in have]
        if "symbol" not in have:
            return {}
        sel = ", ".join(["symbol"] + [_qi(c) for c in cols])
        return {str(r[0]): dict(zip(cols, r[1:])) for r in con.execute(f"SELECT {sel} FROM {_qi(spec['table'])}").fetchall()}
    finally:
        con.close()


def live_names(con: Any, recipe: Mapping[str, Any], live: Mapping[str, Any], cells: Sequence[Mapping[str, Any]],
               pats: Mapping[str, list[str]], drift: Mapping[str, Mapping[str, Any]], pack: Path | None, ids: Sequence[str]) -> list[dict[str, Any]]:
    feats = recipe.get("features") or {}
    cfg = recipe.get("measure") or {}
    k, min_days = int(cfg.get("quantiles") or 5), int(cfg.get("min_days") or 20)
    phase = live["phase"]
    sess = set(session_phases(recipe))
    by = {(c["grp"], c["feature"], c["q"], c["target"]): c for c in cells}
    # the live phase's own cells when they have the days, else the pooled session cells
    grp_for: dict[str, str] = {}
    for f in feats:
        own = by.get((phase, f, (k + 1) // 2, "next_day"))
        grp_for[f] = phase if own and (own.get("n_days") or 0) >= min_days else (SESSION if phase in sess else phase)
    cur = con.execute("SELECT * FROM lab WHERE run_id = ?", [live["run_id"]])
    names = [d[0] for d in cur.description]
    rows = [dict(zip(names, r)) for r in cur.fetchall()]
    edges = {}
    for f in feats:
        vals = [float(r[f]) for r in rows if r.get(f) is not None]
        edges[f] = quantile_edges(vals, k) if len(vals) >= int(cfg.get("min_run_names") or 100) else None
    book = _join_rows(pack, (recipe.get("joins") or {}).get("book") or {})
    board = _join_rows(pack, (recipe.get("joins") or {}).get("board") or {})
    risk_f = str(recipe.get("risk_feature") or "chg_z")
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for r in rows:
        sym = str(r["symbol"])
        seen.add(sym)
        row: dict[str, Any] = {"symbol": sym, "ticker": sym.split(":")[-1], "company": r.get("company"), "ind": r.get("ind"),
                               "sector": r.get("sector"), "mcap_b": _r((r.get("mcap") or 0) / 1e9, 1), "close": _r(r.get("close"), 2),
                               "chg": _r(r.get("change"), 2), "vol_d": _r(r.get("vol_d"), 2), "phase": phase, "at_et": live["at_et"]}
        for f in feats:
            row[f] = _r(r.get(f), 2)
        row.update(drift.get(sym) or {"drift_today": None, "path_today": None})
        for t in TARGETS:
            ups, dns, fu, fd = [], [], set(), set()
            for f, spec in feats.items():
                x = r.get(f)
                if x is None or not edges.get(f):
                    continue
                c = by.get((grp_for[f], f, bucket(float(x), edges[f]), t))
                if not c:
                    continue
                if c.get("dir") == "up":
                    ups.append(f)
                    fu.add(spec.get("family"))
                elif c.get("dir") == "down":
                    dns.append(f)
                    fd.add(spec.get("family"))
            row.update({f"{t}_up": len(ups), f"{t}_dn": len(dns), f"{t}_fam_up": len(fu), f"{t}_fam_dn": len(fd),
                        f"{t}_up_list": " ".join(ups), f"{t}_dn_list": " ".join(dns)})
        x = r.get(risk_f)
        rc = None
        if x is not None and edges.get(risk_f):
            rq = bucket(float(x), edges[risk_f])
            rc = {t: by.get((grp_for.get(risk_f, phase), risk_f, rq, t)) for t in ("next_day", "d5")}
        for t in ("next_day", "d5"):
            c = (rc or {}).get(t) or {}
            row[f"risk_q10_{t}"] = c.get("q10")
            row[f"risk_pdn_{t}"] = c.get("p_dn")
        row["pats"] = " ".join(pats.get(sym) or [])
        out.append(row)
    idset = {str(i) for i in ids if ":" in str(i)}
    bare = {str(i).upper() for i in ids if ":" not in str(i)}
    tickers = {sym.split(":")[-1].upper() for sym in seen}
    for sym in list(book) + sorted(idset) + sorted(bare - tickers):
        if sym not in seen:
            seen.add(sym)
            out.append({"symbol": sym, "ticker": sym.split(":")[-1], "phase": phase, "at_et": live["at_et"], "note": "not on the floor run"})
    for row in out:
        b = book.get(row["symbol"]) or {}
        row["in_book"] = row["symbol"] in book
        row["named"] = row["symbol"] in idset or str(row.get("ticker") or "").upper() in bare
        for key, val in b.items():
            row[key] = _r(val, 2) if isinstance(val, (int, float)) else val
        for key, val in (board.get(row["symbol"]) or {}).items():
            row[key] = _r(val, 2) if isinstance(val, (int, float)) else val
        v = row.get("value_usd")
        for t in ("next_day", "d5"):
            q10 = row.get(f"risk_q10_{t}")
            row[f"risk_usd_{t}"] = _r(float(v) * float(q10) / 100.0, 0) if v is not None and q10 is not None else None
    out.sort(key=lambda r: (not r.get("in_book"), not r.get("named"), -(r.get("mcap_b") or 0)))
    return out


# --- build / write ------------------------------------------------------------------------------------------------


def build_intraday_lab(*, recipe: Mapping[str, Any] | None = None, pack: str | Path | None = None, ids: Sequence[str] = (),
                       cache: str | Path | None = None, rebuild: bool = False) -> dict[str, Any]:

    recipe = dict(recipe or load_recipe())
    cache_info = update_cache(recipe, cache=cache, rebuild=rebuild)
    con = connect_cache(cache_info["cache"], wait_s=float(recipe.get("cache_wait_s") or 90))
    try:
        runs = annotate_runs(con, recipe)
        build_closes(con)
        build_lab(con, recipe)
        live = _pick_live(runs, recipe)
        cells = name_cells(con, recipe)
        pat_rows, pat_live = name_patterns(con, recipe, live["run_id"] if live else None)
        mkt = market_runs(con, recipe)
        by_grp = _market_rows(runs, mkt, recipe)
        today_day = live["day"] if live else date.today()
        reads, mcells = market_measure(by_grp, recipe, today_day)
        mpats = market_patterns(by_grp, recipe, today_day)
        today, today_ind, ind_now, drift = today_tables(con, runs, mkt, recipe, live) if live else ([], [], [], {})
        pack_dir = Path(pack) if pack else None
        live_rows = live_names(con, recipe, live, cells, pat_live, drift, pack_dir, ids) if live else []
        n_close_days = con.execute("SELECT count(DISTINCT day) FROM closes").fetchone()[0]
    finally:
        con.close()
    run_rows = []
    for r in runs:
        m = mkt.get(r["run_id"]) or {}
        row = {k: (v.isoformat() if isinstance(v, (date, datetime)) else v) for k, v in r.items()}
        row.update({k: _r(m.get(k), 3) for k in list((recipe.get("market_indicators") or {}).keys()) + ["m_" + t for t in TARGETS]})
        run_rows.append(row)
    sess = set(session_phases(recipe))
    lab_runs = [r for r in runs if r.get("lab")]
    spec = {
        "cache": cache_info, "first_run": runs[0]["at_et"] if runs else None, "last_run": runs[-1]["at_et"] if runs else None,
        "n_runs": len(runs), "n_lab_runs": len(lab_runs), "n_stale": sum(1 for r in runs if r["stale"]),
        "session_days": len({r["day"] for r in lab_runs if r["phase"] in sess}), "close_days": int(n_close_days or 0),
        "live_run": live["run_id"] if live else None, "live_at": live["at_et"] if live else None, "live_phase": live["phase"] if live else None,
        "pack": pack_dir.as_posix() if pack_dir else None, "ids": list(ids),
        "arrows": sum(1 for c in cells if c.get("dir") in ("up", "down")), "cells": len(cells),
        "live_patterns": sorted({p for v in pat_live.values() for p in v}),
    }
    return {"spec": spec, "runs": run_rows, "cells": cells, "patterns": pat_rows, "market_reads": reads, "market_cells": mcells,
            "market_patterns": mpats, "today": today, "today_ind": today_ind, "ind_now": ind_now, "live": live_rows}


def highlights_text(payload: Mapping[str, Any], *, max_cells: int = 14) -> str:
    spec = payload["spec"]
    lines = [f"Intraday lab: live run {spec.get('live_at')} ({spec.get('live_phase')}); {spec['n_lab_runs']} lab runs, "
             f"{spec['session_days']} session days, {spec['close_days']} close days, stale runs {spec['n_stale']}; arrows {spec['arrows']} of {spec['cells']} cells."]
    lines.append("Path (cap-weighted floor):")
    for r in payload.get("today") or []:
        bits = [f"{k} {r[k]:+.2f}" if isinstance(r.get(k), float) and k.startswith("cap") else f"{k} {r[k]:.0f}" if isinstance(r.get(k), float) and k in (
            "breadth", "up_open", "above_vwap", "pm_breadth") else f"{k} {r[k]:+.2f}" if isinstance(r.get(k), float) and k == "ai_spread" else ""
            for k in ("cap_pm", "pm_breadth", "cap_chg", "cap_gap", "cap_from_open", "breadth", "up_open", "above_vwap", "ai_spread", "cap_ah")]
        rv = r.get("relvol_med")
        lines.append(f"  {r['at_et']} {r['phase']:<9} " + " ".join(b for b in bits if b) + (f" relvol {rv:.2f}" if isinstance(rv, float) else ""))
    live_grp = spec.get("live_phase")
    mr = [r for r in payload.get("market_reads") or [] if r.get("grp") in (live_grp, SESSION) and r.get("value") is not None]
    arrows = [r for r in mr if any(r.get(f"dir_{t}") for t in TARGETS)]
    lines.append(f"Market reads ({live_grp} / session) with an arrow: " + ("; ".join(
        f"{r['grp']}:{r['indicator']}={r['value']} p{r.get('pctl')} " + " ".join(f"{t}{r.get(f'read_{t}')}" for t in TARGETS if r.get(f"dir_{t}"))
        for r in arrows) or "none"))
    live_mp = [p for p in payload.get("market_patterns") or [] if p.get("live")]
    lines.append("Market patterns live: " + ("; ".join(
        f"{p['pattern']}({p['grp']}) days {p['days']} next_day {p.get('mean_next_day')} lift {p.get('lift_next_day')} d5 lift {p.get('lift_d5')}"
        for p in live_mp) or "none"))
    cells = [c for c in payload.get("cells") or [] if c.get("dir") in ("up", "down") and c.get("grp") in (live_grp, SESSION)]
    cells.sort(key=lambda c: -abs(c.get("lift") or 0))
    lines.append(f"Name cells with an arrow ({live_grp} / session), largest lift first:")
    for c in cells[:max_cells]:
        lines.append(f"  {c['grp']} {c['feature']} q{c['q']} {c['target']} {c['read']} t {c.get('lift_t')} days {c.get('n_days')} "
                     f"halves {c.get('half1_lift')}/{c.get('half2_lift')} q10 {c.get('q10')} p_dn {c.get('p_dn')}")
    lines.append("Patterns (live count, then lift with t per target; ▲ / ▼ measured):")
    for p in payload.get("patterns") or []:
        if p.get("error"):
            lines.append(f"  {p['pattern']}: error {p['error']}")
            continue
        lines.append(f"  {p['pattern']} live {p['live_n']} | " + " ".join(
            f"{t} {p.get(f'{t}_read')} t{p.get(f'{t}_t')} d{p.get(f'{t}_days')}" for t in TARGETS)
            + (f" | {p['live_names']}" if p.get("live_n") else ""))
    ind = payload.get("ind_now") or []
    if ind:
        big = [r for r in ind if (r.get("n") or 0) >= 5]
        lines.append("Industries since the first session run (median drift, n 5+): up " + ", ".join(
            f"{r['ind']} {r['drift_med']:+.2f}" for r in big[:5]) + " | down " + ", ".join(f"{r['ind']} {r['drift_med']:+.2f}" for r in big[-5:]))
    book = [r for r in payload.get("live") or [] if r.get("in_book") and r.get("note") is None]
    if book:
        lines.append("Book lines (arrows up/down per target; risk cell q10 next_day / d5, $ at d5 q10):")
        for r in book:
            lines.append(f"  {r['symbol']} chg {r.get('chg')} open {r.get('from_open')} vwap {r.get('vwap_dist')} pace {r.get('relvol_pace')} "
                         f"drift {r.get('drift_today')} | " + " ".join(f"{t} {r.get(f'{t}_up')}/{r.get(f'{t}_dn')}" for t in TARGETS)
                         + f" | q10 {r.get('risk_q10_next_day')} / {r.get('risk_q10_d5')} ${r.get('risk_usd_d5')}" + (f" | {r['pats']}" if r.get("pats") else ""))
    return "\n".join(lines) + "\n"


def write_intraday_lab(payload: Mapping[str, Any], out_dir: str | Path) -> dict[str, Any]:
    tables = {k: payload[k] for k in ("runs", "today", "today_ind", "ind_now", "live", "cells", "patterns", "market_reads", "market_cells",
                                      "market_patterns")}
    exported = write_run_export(
        out_dir, tool="intraday_lab", tables=tables, sources={"cache": payload["spec"]["cache"]["cache"], "pack": payload["spec"].get("pack")},
        schema_version="intraday_lab_v1", extra={"spec": payload["spec"]}, duckdb_name="intraday_lab.duckdb",
        notes=[
            "Targets (percent): to_open = a premarket / after-hours mark to the open it leads into (pre and post runs only); to_close = the scan's mark (session price, premarket price, after-hours price) to the close it leads into; "
            "overnight = the next open's gap; next_day / d5 = close to close after that close. x_<t> = minus the run's floor median.",
            "cells: lift = mean over days of (cell mean - every name's mean) of the excess; lift_t on days / span; dir up / down only when "
            "t, min_days, both halves and the hit rate agree. q10 / q90 / p_dn are the raw target's tail in the cell.",
            "market_reads: one run per day (the latest of the group); arrows need |t|, both halves, a leaning reading today and the quintile lift.",
            "Counts and families are never summed into a score; no course, no 0-100.",
        ])
    (Path(out_dir) / "highlights.log").write_text(highlights_text(payload), encoding="utf-8")
    return exported


def intraday_lab_local_main() -> None:
    payload = build_intraday_lab()
    out = load_recipe().get("default_out") or "logs/tradingview_analysis/intraday_lab/latest"
    write_intraday_lab(payload, _abs(out))
    print(highlights_text(payload))


if __name__ == "__main__":
    intraday_lab_local_main()
