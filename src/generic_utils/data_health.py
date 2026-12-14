"""Data health: are the TradingView scans the daily flow rests on still whole, compared with their own history?

Three reads, each against the data's own past (recipe ``config/generic_utils/data_health.json``):

1. **Field history** (``field_history.duckdb``, built incrementally: a rerun only reads runs it has not seen). For every
   all-fields run and every focused column the run requested: the share of US floor rows filled, the share that parses as
   a number, the median. ``flags`` compares the newest comparable runs with the field's baseline:
   NEVER_FILLED (requested, empty in every run of the history), WENT_DEAD (empty in the last ``dead_runs`` comparable runs,
   >= ``alive_min`` filled before; with the last day it was filled), FILL_SHIFT (the recent median fill moved >= ``fill_shift_pp``
   from the baseline), NEW_FIELD (requested only recently), TEXT_IN_NUMBERS (filled but not numeric, newly),
   SCALE_SHIFT (a field with a stable positive median moved by >= ``scale_factor`` x: a unit change), UNIVERSE (the floor's
   row count moved >= ``universe_shift_pct``). Session fields (pre / post market) are judged only on runs of their own US
   session phase (``session_marks.us_phase`` pre / post): an empty post-market field in a cash-session scan is expected, not dead.
2. **Consumers**: every NEVER_FILLED / WENT_DEAD field joined to what weights or reads it: the active move-prediction suite's
   profiles (file and code profiles, weight per component), the panel store's raw fields, and any config JSON naming it.
3. **Labels** on the panel store: duplicate keys, day gaps, the 7-day label recomputed from the store's own closes, price
   jumps the split guard did not flag although the market cap stayed flat on the day and three files later (split-like),
   and one-day spikes (a jump that reverts within two files with the market cap flat).

Plus **catalog_diff**: the two newest full-catalog runs (the ~3.5k fields) side by side, fields that died or appeared
(each full run's fills are computed once and cached in the history).

Cost: an unchanged day file is not reopened (its stamp is kept), so a run with nothing new reads only the history.
``due`` says whether a run is worth doing (a new full-catalog run since the last one, or ``due_days`` passed);
``record_run`` logs each run and keeps the ``keep_runs`` newest run folders.

Read-only on the scans and the store; writes only its history DuckDB and the run folder. No fix is applied: a dead field's
replacement, a profile reweight or a guard change is the user's decision.
"""

from __future__ import annotations

import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from generic_utils.panel_store import REPO_ROOT, load_store_recipe

DEFAULT_RECIPE = REPO_ROOT / "config" / "generic_utils" / "data_health.json"
DEFAULT_OUT = REPO_ROOT / "logs" / "tradingview_analysis" / "data_health"
_DAY_DIR = re.compile(r"^(\d{2})_(\d{2})_(\d{4})$")


def load_recipe(path: str | Path | None = None) -> dict[str, Any]:
    return json.loads(Path(path or DEFAULT_RECIPE).read_text(encoding="utf-8"))


def _q(name: str) -> str:
    return '"' + str(name).replace('"', '""') + '"'


def _lit(text: Any) -> str:
    return "'" + str(text).replace("'", "''") + "'"


def _abs(path: str | Path) -> Path:
    p = Path(path)
    return p if p.is_absolute() else REPO_ROOT / p


def _r(v: Any, digits: int = 4) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else round(f, digits)


def day_files(root: Path) -> list[tuple[str, Path]]:
    out = []
    for folder in root.iterdir() if root.is_dir() else []:
        m = _DAY_DIR.match(folder.name)
        if not m or not folder.is_dir():
            continue
        for f in folder.glob("*.duckdb"):
            out.append((f"{m[3]}-{m[2]}-{m[1]}", f))
    return sorted(out)


def focused_reference(files: Sequence[tuple[str, Path]]) -> list[str]:
    """Columns of the newest focused-only day file (fewer than 1,000 columns): the focused export's list."""
    import duckdb

    for _day, f in reversed(files):
        con = duckdb.connect(str(f), read_only=True)
        try:
            cols = [c for (c,) in con.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'all_fields_rows' "
                                               "ORDER BY ordinal_position").fetchall()]
        finally:
            con.close()
        if len(cols) < 1000:
            return [c for c in cols if c not in ("run_id", "row_number")]
    return []


# --- 1. field history ----------------------------------------------------------------------------------------


def _history_con(path: Path) -> Any:
    import duckdb

    path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(path))
    con.execute("CREATE TABLE IF NOT EXISTS runs (day VARCHAR, run_id VARCHAR, created_utc TIMESTAMP, phase VARCHAR, requested INTEGER, "
                "file_cols INTEGER, floor_n INTEGER, path VARCHAR)")
    con.execute("CREATE TABLE IF NOT EXISTS fields (run_id VARCHAR, col VARCHAR, filled DOUBLE, numeric DOUBLE, median DOUBLE)")
    # day files already read (path, mtime, size): an unchanged file is not reopened on the next ingest
    con.execute("CREATE TABLE IF NOT EXISTS files (path VARCHAR, mtime DOUBLE, size BIGINT)")
    # full-catalog runs' per-column fill on the floor, computed once per run (catalog_diff, field-discovery)
    con.execute("CREATE TABLE IF NOT EXISTS full_fills (run_id VARCHAR, day VARCHAR, phase VARCHAR, col VARCHAR, filled DOUBLE)")
    # one row per health run: when, the newest full-catalog run it saw, where it wrote (the --if-due check reads it)
    con.execute("CREATE TABLE IF NOT EXISTS health_runs (created_utc TIMESTAMP, newest_full_run VARCHAR, mode VARCHAR, out_dir VARCHAR)")
    return con


def ingest_history(root: Path, recipe: Mapping[str, Any], *, history: Path, rebuild: bool = False,
                   printer: Callable[[str], None] | None = None) -> dict[str, Any]:
    """Add every all-fields run not yet in ``history`` (per focused column the run requested: filled / numeric / median)."""
    import duckdb

    from generic_utils.session_marks import us_phase

    say = printer or (lambda _m: None)
    files = day_files(root)
    focus = focused_reference(files)
    floor = recipe.get("floor") or {}
    ex = ", ".join(_lit(e) for e in floor.get("exchanges") or ["NASDAQ", "NYSE", "AMEX"])
    where = f"exchange IN ({ex}) AND try_cast(market_cap_basic AS DOUBLE) >= {float(floor.get('min_market_cap_usd') or 0)}"
    hcon = _history_con(history)
    if rebuild:
        for table in ("runs", "fields", "files"):
            hcon.execute(f"DELETE FROM {table}")
    seen = {r for (r,) in hcon.execute("SELECT run_id FROM runs").fetchall()}
    stamps = {p: (m, z) for p, m, z in hcon.execute("SELECT path, mtime, size FROM files").fetchall()}
    added = 0
    try:
        for day, f in files:
            st = f.stat()
            if stamps.get(f.as_posix()) == (st.st_mtime, st.st_size):
                continue   # read before and unchanged since: no new run in it
            con = duckdb.connect(str(f), read_only=True)
            try:
                have = {c for (c,) in con.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'all_fields_rows'").fetchall()}
                runs = con.execute("SELECT run_id, created_at_utc, api_request_columns_json FROM run_metadata ORDER BY created_at_utc").fetchall()
                for run_id, created, req in runs:
                    if run_id in seen:
                        continue
                    reqset = set(json.loads(req)) if req else None
                    cols = [c for c in focus if c in have and (reqset is None or c in reqset)]
                    exprs = []
                    for i, c in enumerate(cols):
                        exprs += [f"count(nullif(trim({_q(c)}), '')) AS f{i}", f"count(try_cast({_q(c)} AS DOUBLE)) AS d{i}",
                                  f"median(try_cast({_q(c)} AS DOUBLE)) AS m{i}"]
                    row = con.execute(f"SELECT count(*){', ' if exprs else ''}{', '.join(exprs)} FROM all_fields_rows "
                                      f"WHERE run_id = ? AND {where}", [run_id]).fetchone()
                    n = row[0] or 0
                    hcon.execute("INSERT INTO runs VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                                 [day, run_id, created, us_phase(created), len(reqset) if reqset else None, len(have), n, f.as_posix()])
                    vals = [[run_id, c, (row[1 + 3 * i] / n) if n else None, (row[2 + 3 * i] / n) if n else None, row[3 + 3 * i]]
                            for i, c in enumerate(cols)]
                    if vals:
                        hcon.executemany("INSERT INTO fields VALUES (?, ?, ?, ?, ?)", vals)
                    seen.add(run_id)
                    added += 1
            finally:
                con.close()
            hcon.execute("DELETE FROM files WHERE path = ?", [f.as_posix()])
            hcon.execute("INSERT INTO files VALUES (?, ?, ?)", [f.as_posix(), st.st_mtime, st.st_size])
            if added and added % 50 == 0:
                say(f"  history: {added} runs added (at {day})")
        total = hcon.execute("SELECT count(*), min(day), max(day) FROM runs").fetchone()
    finally:
        hcon.close()
    return {"added": added, "runs": total[0], "first_day": total[1], "last_day": total[2], "focused_columns": len(focus)}


def flags(history: Path, recipe: Mapping[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(flags, fields_now): see the module docstring. ``fields_now`` = every column's newest comparable read and baseline."""
    import duckdb
    import numpy as np
    import pandas as pd

    con = duckdb.connect(str(history), read_only=True)
    try:
        runs = con.execute("SELECT * FROM runs ORDER BY created_utc").fetchdf()
        fields = con.execute("SELECT * FROM fields").fetchdf()
    finally:
        con.close()
    if runs.empty:
        return [], []
    sess = re.compile(str(recipe.get("session_regex") or "^$"))
    dead_k, alive = int(recipe.get("dead_runs", 5)), float(recipe.get("alive_min", 0.2))
    base_k, rec_k = int(recipe.get("baseline_runs", 30)), int(recipe.get("recent_runs", 8))
    shift, gap = float(recipe.get("fill_shift_pp", 0.15)), float(recipe.get("text_gap_pp", 0.05))
    factor, mad_max = float(recipe.get("scale_factor", 5.0)), float(recipe.get("scale_mad_max", 0.5))
    df = fields.merge(runs[["run_id", "day", "created_utc", "phase"]], on="run_id").sort_values("created_utc")
    newest = runs.iloc[-1]
    out: list[dict[str, Any]] = []
    now_rows: list[dict[str, Any]] = []
    recent_cut = runs["created_utc"].iloc[-base_k] if len(runs) >= base_k else runs["created_utc"].iloc[0]
    for col, g in df.groupby("col", sort=True):
        first_any = g["created_utc"].min()   # first run (any session) that requested the field
        session = bool(sess.search(col))
        own_phase = ("pre" if col.lower().startswith("pre") else "post") if session else "all"
        if session:
            g = g[g["phase"] == own_phase]   # a pre / post-market field is only ever filled in its own session
        if g.empty:
            continue
        last = g.iloc[-1]
        filled = g["filled"].to_numpy(dtype=float)
        recent, base = g.iloc[-rec_k:], g.iloc[-(rec_k + base_k):-rec_k]
        rec = {"col": col, "session_field": session, "phase_compared": own_phase, "runs": len(g),
               "first_day": g["day"].iloc[0], "last_day": last["day"], "filled_now": _r(last["filled"], 3), "numeric_now": _r(last["numeric"], 3),
               "median_now": _r(last["median"], 6), "filled_base": _r(base["filled"].median(), 3) if len(base) else None,
               "median_base": _r(base["median"].median(), 6) if len(base) else None}
        now_rows.append(rec)

        def flag(kind: str, detail: str, **extra: Any) -> None:
            out.append({"flag": kind, "col": col, "detail": detail, **{k: rec[k] for k in ("session_field", "phase_compared", "first_day",
                                                                                     "last_day", "filled_now", "filled_base")}, **extra})

        tail = filled[-dead_k:]
        if len(filled) >= dead_k and np.nanmax(tail) == 0:
            alive_days = g[g["filled"] >= alive]
            if alive_days.empty and np.nanmax(filled) == 0:
                flag("NEVER_FILLED", f"requested in {len(g)} runs since {rec['first_day']}, never filled on the floor")
            elif not alive_days.empty:
                any_fill = g[g["filled"] > 0]
                last_day = any_fill["day"].iloc[-1]
                flag("WENT_DEAD", f"0% in the last {dead_k} comparable runs; last filled {last_day} ({any_fill['filled'].iloc[-1]:.0%}; "
                                  f"up to {alive_days['filled'].max():.0%} before)", last_filled=last_day)
            continue
        if len(base) >= 10 and abs(float(recent["filled"].median()) - float(base["filled"].median())) >= shift:
            flag("FILL_SHIFT", f"fill {base['filled'].median():.0%} -> {recent['filled'].median():.0%} (baseline vs the last {rec_k} runs)")
        elif first_any >= recent_cut and len(runs) > base_k:
            flag("NEW_FIELD", f"requested since {rec['first_day']} ({len(g)} runs), filled {last['filled']:.0%} now")
        if last["filled"] - last["numeric"] >= gap and (base["filled"] - base["numeric"]).median() < gap / 2:
            flag("TEXT_IN_NUMBERS", f"{last['filled'] - last['numeric']:.0%} of rows filled but not numeric now (baseline "
                                    f"{(base['filled'] - base['numeric']).median():.0%})")
        meds = base["median"].dropna()
        meds = meds[meds > 0]
        if len(meds) >= 10 and last["median"] is not None and not pd.isna(last["median"]) and last["median"] > 0:
            lm = np.log(meds.to_numpy())
            mad = float(np.median(np.abs(lm - np.median(lm))))
            jump = abs(math.log(float(last["median"])) - float(np.median(lm)))
            if mad <= mad_max and jump >= math.log(factor):
                flag("SCALE_SHIFT", f"median {np.exp(np.median(lm)):.4g} -> {last['median']:.4g} (x{math.exp(jump):.1f}; baseline MAD "
                                    f"{mad:.2f} in log)")
    base_n = runs["floor_n"].iloc[-(base_k + 1):-1].median() if len(runs) > 1 else None
    if base_n and abs(newest["floor_n"] / base_n - 1) * 100 >= float(recipe.get("universe_shift_pct", 10)):
        out.append({"flag": "UNIVERSE", "col": "(floor rows)", "detail": f"{int(base_n)} -> {int(newest['floor_n'])} US floor rows"})
    order = {"NEVER_FILLED": 0, "WENT_DEAD": 1, "TEXT_IN_NUMBERS": 2, "SCALE_SHIFT": 3, "UNIVERSE": 4, "FILL_SHIFT": 5, "NEW_FIELD": 6}
    out.sort(key=lambda r: (order.get(r["flag"], 9), r["col"]))
    return out, now_rows


# --- 2. consumers ----------------------------------------------------------------------------------------------


def consumers(fields: Sequence[str], recipe: Mapping[str, Any], *, with_code: bool = False) -> list[dict[str, Any]]:
    """Who weights or reads each field: active prediction profiles (with weights), the panel store, config JSONs, and with
    ``with_code`` every quoted occurrence in ``src/**/*.py`` outside the tests (a text search: a name built at run time is
    not found)."""
    rows: list[dict[str, Any]] = []
    want = set(fields)
    if not want:
        return rows
    try:
        from data_analysis_scripts import trading_view_move_prediction_analysis as mp
        from data_analysis_scripts.trading_view_move_prediction_profile_config import resolve_profile_suite

        suite = resolve_profile_suite(_abs(str(recipe.get("profile_suite"))))
        reg = suite["registry"]
        derived = set(getattr(mp, "DERIVED_PROFILE_FIELDS", []))   # computed inside the pipeline: an empty scan column does not reach them
        for name in suite["profile_names"]:
            prof = reg.get_profile(name) or mp.PRESET_SCORING_PROFILES.get(name)
            src = "profile file" if reg.get_profile(name) else "profile in code"
            for comp, ws in (getattr(prof, "component_signal_weights", None) or {}).items():
                for sig, w in ws.items():
                    if sig in want and w and sig not in derived:
                        rows.append({"col": sig, "consumer": f"move_prediction:{name}", "where": f"{src}, component {comp}", "weight": w})
    except Exception as exc:  # noqa: BLE001 - the profile modules are optional for this read
        rows.append({"col": "(profiles)", "consumer": "move_prediction", "where": f"not read: {type(exc).__name__}: {exc}", "weight": None})
    store = load_store_recipe()
    for name, field in (store.get("fields") or {}).items():
        for f in (field if isinstance(field, list) else [field]):   # a store field can list fallback columns
            if f in want:
                rows.append({"col": f, "consumer": f"panel_store:{name}", "where": "config/generic_utils/panel_store.json fields", "weight": None})
    for path in sorted((REPO_ROOT / "config").rglob("*.json")):
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        for col in want:
            if f'"{col}"' in text and not path.name.startswith("data_health"):
                rows.append({"col": col, "consumer": f"config:{path.stem}", "where": path.relative_to(REPO_ROOT).as_posix(), "weight": None})
    if with_code:
        pats = {col: (f'"{col}"', f"'{col}'") for col in want}
        for path in sorted((REPO_ROOT / "src").rglob("*.py")):
            if "tests" in path.parts:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            for col, (a, b) in pats.items():
                if a in text or b in text:
                    rows.append({"col": col, "consumer": f"code:{path.stem}", "where": path.relative_to(REPO_ROOT).as_posix(), "weight": None})
    seen, out = set(), []
    for r in rows:
        key = (r["col"], r["consumer"], r["where"])
        if key not in seen:
            seen.add(key)
            out.append(r)
    return out


# --- 3. labels ---------------------------------------------------------------------------------------------


def label_checks(store: Path, recipe: Mapping[str, Any]) -> dict[str, Any]:
    import duckdb

    jump = float(recipe.get("split_jump_ratio", 1.8))
    lo, hi = (recipe.get("mcap_flat") or [0.77, 1.3])[:2]
    con = duckdb.connect(str(store), read_only=True)
    try:
        dup = {t: con.execute(f"SELECT count(*) FROM (SELECT symbol, as_of, count(*) c FROM {t} GROUP BY ALL HAVING c > 1)").fetchone()[0]
               for t in ("features", "labels", "series")}
        days = [d for (d,) in con.execute("SELECT DISTINCT as_of FROM features ORDER BY 1").fetchall()]
        gaps = [{"after": a.isoformat(), "before": b.isoformat(), "days": (b - a).days} for a, b in zip(days, days[1:]) if (b - a).days > 4]
        recomputed = con.execute("""SELECT count(*), count(*) FILTER (WHERE abs(l.fwd_7d - (b.close / a.close - 1) * 100) > 0.01)
            FROM labels l JOIN features a ON a.symbol = l.symbol AND a.as_of = l.as_of
            JOIN features b ON b.symbol = l.symbol AND b.as_of = l.lab_7d WHERE l.fwd_7d IS NOT NULL""").fetchone()
        series_cols = {c for (c,) in con.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'series'").fetchall()}
        spike_col = "se.spike_flag" if "spike_flag" in series_cols else "0"   # the store's own spike guard (F4), when built
        base = f"""WITH s AS (SELECT p.symbol, p.as_of, p.close, p.mcap, se.split_flag, {spike_col} AS spike_flag, lag(p.close) OVER w pc, lag(p.mcap) OVER w pm,
                   lag(p.as_of) OVER w pd, lead(p.mcap, 3) OVER w m3, lead(p.close, 1) OVER w c1, lead(p.close, 2) OVER w c2
                   FROM panel p JOIN series se USING (symbol, as_of) WINDOW w AS (PARTITION BY p.symbol ORDER BY p.as_of))
            SELECT symbol, CAST(as_of AS VARCHAR) AS as_of, close / pc AS px_ratio, mcap / pm AS mcap_ratio, m3 / pm AS mcap_ratio_3,
                   c1 / pc AS px_ratio_next, c2 / pc AS px_ratio_next2, split_flag, spike_flag
            FROM s WHERE pc > 0 AND close > 0 AND pm > 0 AND mcap > 0 AND as_of - pd <= 5
              AND (close / pc >= {jump} OR close / pc <= 1.0 / {jump})"""
        jumps = con.execute(base).fetchdf()
    finally:
        con.close()
    flat = lambda v: v is not None and lo <= v <= hi  # noqa: E731
    split_like, spikes = [], []
    for r in jumps.to_dict("records"):
        if r["split_flag"] or r.get("spike_flag"):
            continue   # the store's guards already flag it
        back = [x for x in (r["px_ratio_next"], r["px_ratio_next2"]) if x is not None and x == x]
        if flat(r["mcap_ratio"]) and back and any(abs(math.log(x)) < abs(math.log(r["px_ratio"])) / 3 for x in back):
            spikes.append({**r, "kind": "ONE_DAY_SPIKE"})
        elif flat(r["mcap_ratio"]) and flat(r["mcap_ratio_3"]):
            split_like.append({**r, "kind": "SPLIT_LIKE_UNFLAGGED"})
    clean = lambda rows: [{k: (_r(v, 4) if isinstance(v, float) else v) for k, v in row.items()} for row in rows]  # noqa: E731
    return {"duplicates": dup, "days": len(days), "first_day": days[0].isoformat() if days else None,
            "last_day": days[-1].isoformat() if days else None, "gaps": gaps,
            "label_7d_checked": recomputed[0], "label_7d_mismatch": recomputed[1], "jumps": len(jumps),
            "jumps_flagged_split": int(jumps["split_flag"].sum()) if len(jumps) else 0,
            "jumps_flagged_spike": int(jumps["spike_flag"].sum()) if len(jumps) else 0,
            "anomalies": clean(split_like + spikes)}


# --- catalog diff ------------------------------------------------------------------------------------------


def full_run_fills(root: Path, recipe: Mapping[str, Any], *, history: Path, count: int = 2,
                   min_cols: int = 3000) -> list[dict[str, Any]]:
    """The ``count`` newest full-catalog runs (one per day file, from the field history: ``ingest_history`` first), newest
    first: ``{"day", "run", "phase", "fills": {column: filled share on the floor}}``. A run's fills are computed once and
    kept in the history's ``full_fills`` table."""
    import duckdb

    floor = recipe.get("floor") or {}
    ex = ", ".join(_lit(e) for e in floor.get("exchanges") or ["NASDAQ", "NYSE", "AMEX"])
    where = f"exchange IN ({ex}) AND try_cast(market_cap_basic AS DOUBLE) >= {float(floor.get('min_market_cap_usd') or 0)}"
    hcon = _history_con(history)
    try:
        picks = hcon.execute("""SELECT day, run_id, phase, path FROM (
                SELECT *, row_number() OVER (PARTITION BY path ORDER BY created_utc DESC) AS k FROM runs WHERE requested >= ?)
            WHERE k = 1 ORDER BY created_utc DESC LIMIT ?""", [min_cols, count]).fetchall()
        out = []
        for day, run_id, phase, path in picks:
            cached = dict(hcon.execute("SELECT col, filled FROM full_fills WHERE run_id = ?", [run_id]).fetchall())
            if not cached and Path(path).is_file():
                con = duckdb.connect(str(path), read_only=True)
                try:
                    cols = [c for (c,) in con.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'all_fields_rows'")
                            .fetchall() if c not in ("run_id", "row_number")]
                    for i in range(0, len(cols), 400):
                        part = cols[i:i + 400]
                        aggs = ", ".join("count(nullif(trim(" + _q(c) + "), ''))" for c in part)
                        r = con.execute(f"SELECT count(*), {aggs} FROM all_fields_rows WHERE run_id = ? AND {where}", [run_id]).fetchone()
                        cached.update({c: (v / r[0] if r[0] else 0.0) for c, v in zip(part, r[1:])})
                finally:
                    con.close()
                hcon.executemany("INSERT INTO full_fills VALUES (?, ?, ?, ?, ?)", [[run_id, day, phase, c, v] for c, v in cached.items()])
            out.append({"day": day, "run": run_id, "phase": phase, "fills": cached})
        return out
    finally:
        hcon.close()


def catalog_diff(root: Path, recipe: Mapping[str, Any], *, history: Path | None = None, min_cols: int = 3000) -> dict[str, Any]:
    """The two newest full-catalog runs: per column filled share on the floor; died / appeared (session fields only when
    both runs share the US session phase)."""
    history = history or _abs(recipe.get("history_path") or "logs/tradingview_analysis/data_health/field_history.duckdb")
    fills = full_run_fills(root, recipe, history=history, count=2, min_cols=min_cols)
    if len(fills) < 2:
        return {"note": "fewer than two full-catalog runs on disk", "runs": [x["run"] for x in fills]}
    newer, older = fills
    new, old = newer["fills"], older["fills"]
    p_new, p_old = newer["phase"], older["phase"]
    sess = re.compile(str(recipe.get("session_regex") or "^$"))
    alive = float(recipe.get("alive_min", 0.2))
    died, born = [], []
    for c in sorted(set(new) | set(old)):
        if sess.search(c) and p_new != p_old:
            continue
        a, b = old.get(c, 0.0), new.get(c, 0.0)
        if a >= alive and b == 0:
            died.append({"col": c, "filled_before": _r(a, 3)})
        elif a == 0 and b >= alive:
            born.append({"col": c, "filled_now": _r(b, 3)})
    return {"newer": {"day": newer["day"], "run": newer["run"], "phase": p_new},
            "older": {"day": older["day"], "run": older["run"], "phase": p_old},
            "columns": len(new), "never_filled_newer": sum(1 for v in new.values() if v == 0), "died": died, "appeared": born}


def newest_full_run(history: Path, *, min_cols: int = 3000) -> str | None:
    """The newest full-catalog run the field history knows (``None`` before any)."""
    import duckdb

    if not history.is_file():
        return None
    con = duckdb.connect(str(history), read_only=True)
    try:
        return newest_full_run_from(con, min_cols=min_cols)
    finally:
        con.close()


def due(recipe: Mapping[str, Any], *, history: Path, now: datetime | None = None) -> tuple[bool, str]:
    """Is a health run due? Yes when none was recorded, when a full-catalog run arrived since the last one, or when the
    last one is ``due_days`` (recipe) old. Call after ``ingest_history`` so new runs are known."""
    import duckdb

    if not history.is_file():
        return True, "no health run recorded"
    con = duckdb.connect(str(history), read_only=True)
    try:
        last = con.execute("SELECT created_utc, newest_full_run FROM health_runs ORDER BY created_utc DESC LIMIT 1").fetchone()
    finally:
        con.close()
    if not last:
        return True, "no health run recorded"
    full = newest_full_run(history)
    if full and full != last[1]:
        return True, f"new full-catalog run {full}"
    now = now or datetime.now(timezone.utc)
    age = (now.replace(tzinfo=None) - last[0]).total_seconds() / 86400
    days = float(recipe.get("due_days", 7))
    if age >= days:
        return True, f"last health run {age:.1f} days ago (due every {days:g})"
    return False, f"last health run {age:.1f} days ago, no new full-catalog run; next due in {days - age:.1f} days"


def record_run(history: Path, *, mode: str, out_dir: str | Path, keep: int | None = None) -> list[str]:
    """Log this health run (the ``due`` check reads it) and keep only the ``keep`` newest run folders under ``runs/``.
    Returns the folders removed (only data_health's own run folders, never the history)."""
    import shutil

    con = _history_con(history)
    try:
        con.execute("INSERT INTO health_runs VALUES (?, ?, ?, ?)",
                    [datetime.now(timezone.utc).replace(tzinfo=None), newest_full_run_from(con), mode, Path(out_dir).as_posix()])
    finally:
        con.close()
    removed: list[str] = []
    runs_dir = Path(out_dir).parent
    if keep and runs_dir.name == "runs" and runs_dir.parent == DEFAULT_OUT:
        folders = sorted((p for p in runs_dir.iterdir() if p.is_dir()), key=lambda p: p.name, reverse=True)
        for old in folders[keep:]:
            shutil.rmtree(old, ignore_errors=True)
            removed.append(old.as_posix())
    return removed


def newest_full_run_from(con: Any, *, min_cols: int = 3000) -> str | None:
    row = con.execute("SELECT run_id FROM runs WHERE requested >= ? ORDER BY created_utc DESC LIMIT 1", [min_cols]).fetchone()
    return row[0] if row else None


# --- run ---------------------------------------------------------------------------------------------------


def build_data_health(*, recipe: Mapping[str, Any] | None = None, rebuild: bool = False, with_catalog: bool = True,
                      with_labels: bool = True, printer: Callable[[str], None] | None = None) -> dict[str, Any]:
    recipe = dict(recipe or load_recipe())
    store_recipe = load_store_recipe()
    root = _abs(store_recipe.get("all_fields_root") or "")
    store = _abs(store_recipe.get("path") or "")
    history = _abs(recipe.get("history_path") or "logs/tradingview_analysis/data_health/field_history.duckdb")
    ingest = ingest_history(root, recipe, history=history, rebuild=rebuild, printer=printer)
    fl, now = flags(history, recipe)
    dead = [f["col"] for f in fl if f["flag"] in ("NEVER_FILLED", "WENT_DEAD")]
    cons = consumers(dead, recipe)
    labels = label_checks(store, recipe) if with_labels and store.exists() else {}
    cat = catalog_diff(root, recipe, history=history) if with_catalog else {}
    spec = {"history": history.as_posix(), "ingest": ingest, "flags": {k: sum(1 for f in fl if f["flag"] == k) for k in
            ("NEVER_FILLED", "WENT_DEAD", "TEXT_IN_NUMBERS", "SCALE_SHIFT", "UNIVERSE", "FILL_SHIFT", "NEW_FIELD")},
            "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    return {"spec": spec, "flags": fl, "fields_now": now, "consumers": cons, "labels": labels, "catalog": cat}


def highlights(payload: Mapping[str, Any]) -> list[str]:
    spec, ing = payload["spec"], payload["spec"]["ingest"]
    lines = [f"Data health {spec['created_utc']}: {ing['runs']} all-fields runs {ing['first_day']}..{ing['last_day']} "
             f"({ing['added']} new), {ing['focused_columns']} focused columns, US floor.",
             "flags: " + ", ".join(f"{k} {v}" for k, v in spec["flags"].items() if v), ""]
    by_col: dict[str, list[str]] = {}
    for c in payload["consumers"]:
        by_col.setdefault(c["col"], []).append(f"{c['consumer']}" + (f" w{c['weight']}" if c.get("weight") else ""))
    for f in payload["flags"]:
        if f["flag"] in ("FILL_SHIFT", "NEW_FIELD"):
            continue
        users = by_col.get(f["col"])
        lines.append(f"  {f['flag']:16s} {f['col']:48s} {f['detail']}" + (f" | used by: {'; '.join(users[:8])}" if users else ""))
    minor = [f for f in payload["flags"] if f["flag"] in ("FILL_SHIFT", "NEW_FIELD")]
    if minor:
        lines.append(f"  ({len(minor)} FILL_SHIFT / NEW_FIELD rows in the flags table)")
    lab = payload.get("labels") or {}
    if lab:
        lines += ["", f"Panel store {lab['first_day']}..{lab['last_day']} ({lab['days']} days): duplicates {lab['duplicates']}, gaps > 4 days "
                      f"{[(g['after'], g['before']) for g in lab['gaps']]}; 7-day labels recomputed {lab['label_7d_checked']}, mismatched "
                      f"{lab['label_7d_mismatch']}; price jumps >= split ratio {lab['jumps']} ({lab['jumps_flagged_split']} flagged as splits, {lab.get('jumps_flagged_spike', 0)} as one-day spikes)."]
        for a in lab["anomalies"]:
            lines.append(f"  {a['kind']:22s} {a['symbol']:16s} {a['as_of']} price x{a['px_ratio']} mcap x{a['mcap_ratio']} "
                         f"(3 files later x{a['mcap_ratio_3']}; next closes x{a['px_ratio_next']} / x{a['px_ratio_next2']})")
    cat = payload.get("catalog") or {}
    if cat.get("newer"):
        lines += ["", f"Full catalog {cat['older']['day']} ({cat['older']['phase']}) vs {cat['newer']['day']} ({cat['newer']['phase']}): "
                      f"{cat['columns']} columns, {cat['never_filled_newer']} empty on the floor in the newer run; died "
                      f"{[d['col'] for d in cat['died']][:20]}; appeared {[d['col'] for d in cat['appeared']][:20]}"]
    return lines


def write_data_health(payload: Mapping[str, Any], out_dir: str | Path) -> dict[str, Any]:
    from generic_utils.run_export import write_run_export

    lab = payload.get("labels") or {}
    cat = payload.get("catalog") or {}
    notes = ["flags: one row per field flag (see the module docstring for the rules; session fields compared within one US session phase).",
             "fields_now: every focused column's newest comparable fill / numeric share / median beside its baseline.",
             "consumers: who weights or reads each NEVER_FILLED / WENT_DEAD field. label_anomalies: price jumps the split guard did not flag.",
             "catalog_died / catalog_appeared: the two newest full-catalog runs compared. Nothing here changes data or recipes."]
    exported = write_run_export(out_dir, tool="generic_utils.data_health",
                                tables={"flags": payload["flags"], "fields_now": payload["fields_now"], "consumers": payload["consumers"],
                                        "label_anomalies": lab.get("anomalies") or [], "catalog_died": cat.get("died") or [],
                                        "catalog_appeared": cat.get("appeared") or []},
                                sources={"history": payload["spec"]["history"]}, notes=notes,
                                extra={"spec": payload["spec"], "labels": {k: v for k, v in lab.items() if k != "anomalies"},
                                       "catalog": {k: v for k, v in cat.items() if k not in ("died", "appeared")}},
                                duckdb_name="data_health.duckdb")
    (Path(out_dir) / "highlights.log").write_text("\n".join(highlights(payload)) + "\n", encoding="utf-8")
    exported["highlights"] = (Path(out_dir) / "highlights.log").as_posix()
    return exported


def default_out_dir() -> Path:
    return DEFAULT_OUT / "runs" / datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")


def data_health_local_main() -> None:
    payload = build_data_health(printer=print)
    print(write_data_health(payload, default_out_dir()))


if __name__ == "__main__":
    data_health_local_main()
