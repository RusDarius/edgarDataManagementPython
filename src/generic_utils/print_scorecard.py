"""Print scorecard: what the pre-print reads said before each print, and what the print did.

Two parts, both added evidence beside the existing print tools (print night, beat bar, week plays); none of
their cells change here.

1. ``pre_reads`` / ``scorecard``: every pack's ``print_night/names.csv`` (and ``beat_bar/names.csv``) holds the
   reads published before a print. The latest pack before the print (phase ``pre``) is kept per symbol and
   reaction session and joined to the realized reaction in the newest pack's ``signal_lab/print_events.csv``
   (reaction vs the market, hold-through excess at 7 / 28 days). The day judgment's course on that name
   (``logs/canvases/<scan day>/judgment.json``, first word) rides along. Each recipe ``read`` is a SQL
   expression that bins one read; the scorecard measures each bin on its own (mean, median, hit, odds of a
   +/- ``tail_pp`` session, q10, a t on react-day means, both halves by date), over all rows and the last
   ``recent_sessions`` react days. Reads are never summed with each other.
2. ``context`` / ``upcoming``: context cells on every floor print in the lab: the season state (how many
   floor prints reacted in the ``window_days`` before the react day: off / shoulder / peak), the industry group
   (software or other), the three-month EPS estimate change tercile (the bar: T3 = estimates raised most) and
   the run-up tercile. Each recipe ``study`` is one combination of axes. A coming reporter (beat-bar W0 / W1
   rows) gets the most specific cell with ``min_n`` prints on ``min_dates`` react days; its season counts the
   floor prints already reacted plus those scheduled in the outlook calendar.

No cutoff beyond the market-cap floor, no ranking, no composite, no course, never a gate or a size.
"""

from __future__ import annotations

import json
import math
import statistics
from bisect import bisect_right
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Mapping, Sequence

from generic_utils.panel_store import REPO_ROOT
from generic_utils.ranking import to_float

_f = to_float
DEFAULT_RECIPE = REPO_ROOT / "config" / "generic_utils" / "print_scorecard.json"
RUNS_ROOT = REPO_ROOT / "logs" / "tradingview_analysis" / "operator_briefing" / "runs"
CANVAS_ROOT = REPO_ROOT / "logs" / "canvases"


def load_recipe(path: str | Path | None = None) -> dict[str, Any]:
    return json.loads(Path(path or DEFAULT_RECIPE).read_text(encoding="utf-8"))


def _r(value: Any, digits: int = 3) -> float | None:
    number = _f(value)
    return None if number is None or math.isnan(number) else round(number, digits)


def _day(value: Any) -> date | None:
    text = str(value or "")[:10]
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def season_counts(react_days: Sequence[date], targets: Sequence[date], window_days: int) -> dict[date, int]:
    """Floor prints whose reaction landed in ``[target - window_days, target)`` for each target day."""
    days = sorted(react_days)
    out: dict[date, int] = {}
    for t in targets:
        lo = bisect_right(days, t - timedelta(days=window_days + 1))
        hi = bisect_right(days, t - timedelta(days=1))
        out[t] = max(hi - lo, 0)
    return out


def season_state(count: int | None, edges: Sequence[float], labels: Sequence[str]) -> str | None:
    if count is None:
        return None
    return labels[bisect_right(list(edges), count)] if len(labels) == len(edges) + 1 else None


def tercile_edges(values: Sequence[float]) -> list[float]:
    xs = sorted(v for v in values if v is not None and not math.isnan(v))
    if len(xs) < 3:
        return []
    return [xs[len(xs) // 3], xs[(2 * len(xs)) // 3]]


def tercile(value: Any, edges: Sequence[float]) -> str | None:
    number = _f(value)
    if number is None or len(edges) != 2:
        return None
    return f"T{bisect_right(list(edges), number) + 1}"


def group_of(ind: Any, groups: Mapping[str, Any]) -> str:
    for name, members in (groups.get("map") or {}).items():
        if str(ind or "") in set(members):
            return name
    return str(groups.get("other") or "other")


def cell_stats(rows: Sequence[Mapping[str, Any]], measures: Sequence[Sequence[str]], *, tail: float,
               day_field: str = "react_on", beat_field: str = "eps_surprise") -> dict[str, Any]:
    """Per measure: mean, median, hit, q10, n; reaction tails; beats' mean and share sold; t on react-day means and halves."""
    out: dict[str, Any] = {"n": len(rows), "n_dates": len({str(r.get(day_field)) for r in rows})}
    for field, code, *_ in measures:
        xs = [x for x in (_f(r.get(field)) for r in rows) if x is not None]
        out[f"{code}_n"] = len(xs)
        out[f"{code}_mean"] = _r(statistics.fmean(xs), 2) if xs else None
        out[f"{code}_med"] = _r(statistics.median(xs), 2) if xs else None
        out[f"{code}_hit"] = _r(sum(1 for x in xs if x > 0) / len(xs)) if xs else None
        out[f"{code}_q10"] = _r(sorted(xs)[int(0.1 * (len(xs) - 1))], 1) if xs else None
    rx_field = measures[0][0]
    pairs = [(r, _f(r.get(rx_field))) for r in rows]
    pairs = [(r, x) for r, x in pairs if x is not None]
    out["p_dn"] = _r(sum(1 for _, x in pairs if x <= -tail) / len(pairs)) if pairs else None
    out["p_up"] = _r(sum(1 for _, x in pairs if x >= tail) / len(pairs)) if pairs else None
    beats = [x for r, x in pairs if (_f(r.get(beat_field)) or 0) > 0 and r.get(beat_field) not in (None, "")]
    misses = [x for r, x in pairs if _f(r.get(beat_field)) is not None and (_f(r.get(beat_field)) or 0) <= 0]
    out["n_beat"], out["n_miss"] = len(beats), len(misses)
    out["beat_rx"] = _r(statistics.fmean(beats), 2) if beats else None
    out["beat_sold"] = _r(sum(1 for x in beats if x < 0) / len(beats)) if beats else None
    out["miss_rx"] = _r(statistics.fmean(misses), 2) if misses else None
    by_day: dict[str, list[float]] = defaultdict(list)
    for r, x in pairs:
        by_day[str(r.get(day_field))].append(x)
    means = [statistics.fmean(v) for _, v in sorted(by_day.items())]
    if len(means) >= 3 and statistics.pstdev(means) > 0:
        out["t_dates"] = _r(statistics.fmean(means) / (statistics.stdev(means) / math.sqrt(len(means))), 2)
    else:
        out["t_dates"] = None
    days = sorted(by_day)
    if len(days) >= 2:
        mid = days[len(days) // 2]
        first = [x for r, x in pairs if str(r.get(day_field)) < mid]
        second = [x for r, x in pairs if str(r.get(day_field)) >= mid]
        out["rx_h1"] = _r(statistics.fmean(first), 2) if first else None
        out["rx_h2"] = _r(statistics.fmean(second), 2) if second else None
        out["split_day"] = mid
    return out


def load_events(pack: Path, recipe: Mapping[str, Any]) -> list[dict[str, Any]]:
    from generic_utils.scan_sources import rows_from_csv

    path = pack / "signal_lab" / "print_events.csv"
    if not path.exists():
        raise FileNotFoundError(f"{path} missing: run python src/run_signal_lab.py first")
    floor = float(recipe.get("floor_mcap") or 0)
    rows = []
    for r in rows_from_csv(path):
        if _f(r.get("react_fx")) is None or (_f(r.get("mcap_pre")) or 0) < floor or _day(r.get("react_on")) is None:
            continue
        rows.append(dict(r))
    return rows


def tag_context(events: list[dict[str, Any]], recipe: Mapping[str, Any]) -> dict[str, Any]:
    """Season / group / bar / run labels on every event (in place); returns the edges used."""
    season = recipe["season"]
    days = [_day(e["react_on"]) for e in events]
    counts = season_counts([d for d in days if d], sorted({d for d in days if d}), int(season["window_days"]))
    axes = recipe["axes"]
    edges = {k: tercile_edges([_f(e.get(a["event"])) for e in events]) for k, a in axes.items()}
    for e, d in zip(events, days):
        e["n_window"] = counts.get(d)
        e["season"] = season_state(counts.get(d), season["edges"], season["labels"])
        e["group"] = group_of(e.get(recipe["groups"]["field"]), recipe["groups"])
        for k, a in axes.items():
            e[k] = tercile(e.get(a["event"]), edges[k])
    return {"season_counts": counts, "edges": edges}


def context_cells(events: Sequence[Mapping[str, Any]], recipe: Mapping[str, Any]) -> list[dict[str, Any]]:
    measures = [tuple(m) for m in recipe["measures"]]
    tail = float(recipe.get("tail_pp", 10))
    out: list[dict[str, Any]] = []
    for study in recipe["studies"]:
        buckets: dict[tuple, list[Mapping[str, Any]]] = defaultdict(list)
        for e in events:
            key = tuple(e.get(a) for a in study)
            if all(k is not None for k in key):
                buckets[key].append(e)
        for key, rows in sorted(buckets.items()):
            label = " & ".join(f"{a}:{k}" for a, k in zip(study, key))
            out.append({"study": "+".join(study), "cell": label, **dict(zip(study, key)),
                        **cell_stats(rows, measures, tail=tail)})
    return out


def pick_context(live: Mapping[str, Any], cells: Mapping[tuple[str, str], Mapping[str, Any]], pick: Mapping[str, Any]) -> tuple[dict | None, int | None]:
    """Most specific study cell with min_n prints on min_dates react days; returns (cell, depth)."""
    for depth, study in enumerate(pick["order"]):
        key = tuple(live.get(a) for a in study)
        if any(k is None for k in key):
            continue
        label = " & ".join(f"{a}:{k}" for a, k in zip(study, key))
        cell = cells.get(("+".join(study), label))
        if cell and int(cell.get("n") or 0) >= int(pick["min_n"]) and int(cell.get("n_dates") or 0) >= int(pick["min_dates"]):
            return dict(cell), depth
    return None, None


def _judgment_course(day: str, cache: dict[str, dict[str, Any]]) -> dict[str, Any]:
    if day not in cache:
        path = CANVAS_ROOT / day / "judgment.json"
        try:
            cache[day] = json.loads(path.read_text(encoding="utf-8")).get("courses") or {} if path.exists() else {}
        except (OSError, ValueError):
            cache[day] = {}
    return cache[day]


def pre_read_rows(runs_root: Path, events: Sequence[Mapping[str, Any]], recipe: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Latest pre-print print-night row per (symbol, react_on) across every pack, with beat-bar reads and the outcome."""
    import duckdb

    src = recipe["pre_read_sources"]
    con = duckdb.connect()
    pn_glob = (runs_root / "briefing_pack_*" / "print_night" / "names.csv").as_posix()
    bb_glob = (runs_root / "briefing_pack_*" / "beat_bar" / "names.csv").as_posix()
    stamp = "regexp_extract(filename, 'briefing_pack_([0-9]{8}_[0-9]{4})', 1)"
    pn_cols = ", ".join(f'"{c}"' for c in src["print_night"])
    bb_cols = ", ".join(f'b."{c}"' for c in src["beat_bar"])
    try:
        con.execute(f"""CREATE TABLE pn AS SELECT * FROM (
            SELECT {stamp} AS pack_stamp, symbol, CAST(react_on AS VARCHAR) AS react_on, {pn_cols},
              row_number() OVER (PARTITION BY symbol, CAST(react_on AS VARCHAR) ORDER BY {stamp} DESC) AS rk
            FROM read_csv_auto('{pn_glob}', union_by_name=true, filename=true, all_varchar=true) WHERE phase = 'pre') WHERE rk = 1""")
    except duckdb.Error:
        return []
    try:
        con.execute(f"""CREATE TABLE bb AS SELECT * FROM (
            SELECT {stamp} AS pack_stamp, *, row_number() OVER (PARTITION BY symbol, CAST(react_on AS VARCHAR) ORDER BY {stamp} DESC) AS rk
            FROM read_csv_auto('{bb_glob}', union_by_name=true, filename=true, all_varchar=true)
            WHERE try_cast(dte AS DOUBLE) >= 0) WHERE rk = 1""")
        rows = con.execute(f"SELECT pn.*, {bb_cols} FROM pn LEFT JOIN bb b ON b.symbol = pn.symbol AND CAST(b.react_on AS VARCHAR) = pn.react_on").fetchall()
        cols = [d[0] for d in con.description]
    except duckdb.Error:
        rows = con.execute("SELECT * FROM pn").fetchall()
        cols = [d[0] for d in con.description]
    by_key = {(str(e.get("symbol")), str(e.get("react_on"))[:10]): e for e in events}
    numeric = set(src["print_night"]) | set(src["beat_bar"])
    text = {"setup_cell", "ind", "slot", "cell", "c_bar_text"}
    cache: dict[str, dict[str, Any]] = {}
    out: list[dict[str, Any]] = []
    for row in rows:
        rec = dict(zip(cols, row))
        rec.pop("rk", None)
        ev = by_key.get((str(rec["symbol"]), str(rec["react_on"])[:10]))
        if ev is None:
            continue
        for c in numeric - text:
            if c in rec:
                rec[c] = _f(rec[c])
        day = str(rec["pack_stamp"])[:8]
        course = (_judgment_course(day, cache).get(rec["symbol"]) or {}).get("Course")
        rec["course"] = str(course).split()[0].upper() if course else "none"
        rec["course_full"] = course
        for m in recipe["measures"]:
            rec[m[0]] = _f(ev.get(m[0]))
        rec.update({"eps_surprise": _f(ev.get("eps_surprise")), "surprise_mix": ev.get("surprise_mix"), "ah_read": _f(ev.get("ah_read")),
                    "season": ev.get("season"), "n_window": ev.get("n_window"), "grp": ev.get("group"), "bar": ev.get("bar"), "run": ev.get("run")})
        out.append(rec)
    return out


def scorecard(rows: Sequence[Mapping[str, Any]], recipe: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Each recipe read binned on its own (SQL expression over pre_reads), all rows and the last recent_sessions react days."""
    import duckdb

    if not rows:
        return []
    measures = [tuple(m) for m in recipe["measures"]]
    tail = float(recipe.get("tail_pp", 10))
    cols = list(rows[0].keys())
    con = duckdb.connect()
    con.execute("CREATE TABLE t (" + ", ".join(f'"{c}" VARCHAR' for c in cols) + ")")
    con.executemany(f"INSERT INTO t VALUES ({', '.join('?' for _ in cols)})", [[None if r.get(c) is None else str(r.get(c)) for c in cols] for r in rows])
    numeric = [c for c in cols if all(isinstance(r.get(c), (int, float)) or r.get(c) is None for r in rows)]
    casts = ", ".join(f'try_cast("{c}" AS DOUBLE) AS "{c}"' if c in numeric else f'"{c}"' for c in cols)
    con.execute(f"CREATE TABLE v AS SELECT {casts} FROM t")
    react_days = sorted({str(r.get("react_on"))[:10] for r in rows})
    recent_from = react_days[-int(recipe.get("recent_sessions", 10))] if react_days else "0000"
    out: list[dict[str, Any]] = []
    for read in recipe["reads"]:
        try:
            got = con.execute(f"SELECT ({read['expr']}) AS g, * FROM v").fetchall()
            names = [d[0] for d in con.description]
        except duckdb.Error as exc:
            out.append({"read": read["key"], "bin": f"error: {exc}"[:200]})
            continue
        for span, keep in (("all", lambda d: True), ("recent", lambda d: d >= recent_from)):
            buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for row in got:
                rec = dict(zip(names, row))
                if rec["g"] is None or not keep(str(rec["react_on"])[:10]):
                    continue
                buckets[str(rec["g"])].append(rec)
            for g, members in sorted(buckets.items()):
                out.append({"read": read["key"], "label": read.get("label"), "span": span, "bin": g,
                            **cell_stats(members, measures, tail=tail)})
    return out


def scheduled_days(pack: Path, floor_b: float) -> list[date]:
    from generic_utils.scan_sources import rows_from_csv

    path = pack / "outlook" / "names.csv"
    if not path.exists():
        return []
    out = []
    for r in rows_from_csv(path):
        d = _day(r.get("earn_date"))
        if d and (_f(r.get("mcap_b")) or 0) >= floor_b:
            out.append(d)
    return out


def build_print_scorecard(pack_dir: str | Path, *, recipe: Mapping[str, Any] | None = None, runs_root: str | Path | None = None,
                          ids: Sequence[str] = ()) -> dict[str, Any]:
    from generic_utils.scan_sources import rows_from_csv
    from generic_utils.week_plays import scan_day_of

    pack = Path(pack_dir) if Path(pack_dir).is_absolute() else REPO_ROOT / pack_dir
    recipe = dict(recipe or load_recipe())
    runs = Path(runs_root) if runs_root else RUNS_ROOT
    events = load_events(pack, recipe)
    tagged = tag_context(events, recipe)
    cells = context_cells(events, recipe)
    by_cell = {(c["study"], c["cell"]): c for c in cells}
    pre = pre_read_rows(runs, events, recipe)
    card = scorecard(pre, recipe)

    scan_day = _day(scan_day_of(pack)) or date.today()
    season = recipe["season"]
    floor_b = float(recipe.get("floor_mcap") or 0) / 1e9
    realized = [_day(e["react_on"]) for e in events]
    scheduled = [d for d in scheduled_days(pack, floor_b) if d >= scan_day]
    all_days = [d for d in realized if d] + scheduled
    bb_path = pack / "beat_bar" / "names.csv"
    bb_rows = rows_from_csv(bb_path) if bb_path.exists() else []
    weeks = set(recipe.get("upcoming_weeks") or ["W0", "W1"])
    wanted = {i.split(":")[-1].upper() for i in ids}
    upcoming: list[dict[str, Any]] = []
    for r in bb_rows:
        if str(r.get("week")) not in weeks and str(r.get("symbol", "")).split(":")[-1].upper() not in wanted:
            continue
        react = _day(r.get("react_on")) or _day(r.get("earn_date")) or scan_day
        n_win = season_counts(all_days, [react], int(season["window_days"]))[react]
        live = {"season": season_state(n_win, season["edges"], season["labels"]),
                "group": group_of(r.get(recipe["groups"]["field"]), recipe["groups"])}
        for k, a in recipe["axes"].items():
            value = _f(r.get(a["live"]))
            live[k] = tercile(value if value is not None else r.get(a.get("fallback") or ""), tagged["edges"][k])
        cell, depth = pick_context(live, by_cell, recipe["pick"])
        rec = {f: r.get(f) for f in recipe.get("upcoming_fields") or []}
        rec.update({"ind": r.get("ind"), "ctx_n_window": n_win, "ctx_season": live["season"], "ctx_group": live["group"],
                    "ctx_bar": live.get("bar"), "ctx_run": live.get("run"), "ctx_cell": (cell or {}).get("cell"), "ctx_depth": depth})
        for k in ("n", "n_dates", "rx_mean", "rx_med", "rx_hit", "rx_q10", "p_dn", "p_up", "beat_rx", "beat_sold", "miss_rx",
                  "h7_mean", "h28_mean", "t_dates", "rx_h1", "rx_h2"):
            rec[f"ctx_{k}"] = (cell or {}).get(k)
        upcoming.append(rec)

    now_n = season_counts(all_days, [scan_day], int(season["window_days"]))[scan_day]
    series = [{"react_on": d.isoformat(), "n_window": n, "season": season_state(n, season["edges"], season["labels"])}
              for d, n in sorted(tagged["season_counts"].items())]
    return {
        "pre_reads": pre, "scorecard": card, "context": cells, "upcoming": upcoming, "season": series,
        "spec": {"pack": pack.as_posix(), "scan_day": scan_day.isoformat(), "n_events": len(events), "n_pre_reads": len(pre),
                 "first_pre_read": min((str(r["react_on"])[:10] for r in pre), default=None),
                 "last_pre_read": max((str(r["react_on"])[:10] for r in pre), default=None),
                 "n_cells": len(cells), "n_upcoming": len(upcoming), "season_now": season_state(now_n, season["edges"], season["labels"]),
                 "season_now_n": now_n, "window_days": season["window_days"], "season_edges": season["edges"],
                 "axis_edges": {k: [round(x, 2) for x in v] for k, v in tagged["edges"].items()},
                 "floor_mcap": recipe.get("floor_mcap"), "tail_pp": recipe.get("tail_pp")},
    }


def write_print_scorecard(payload: Mapping[str, Any], out_dir: str | Path) -> dict[str, Any]:
    from generic_utils.run_export import write_run_export

    spec = payload["spec"]
    notes = [
        f"scan day {spec['scan_day']}; season now {spec['season_now']} ({spec['season_now_n']} floor prints reacted or scheduled in the "
        f"{spec['window_days']} days before; edges {spec['season_edges']}: off / shoulder / peak).",
        f"pre_reads: {spec['n_pre_reads']} prints {spec['first_pre_read']}..{spec['last_pre_read']}, each with the latest pre-print pack's "
        "print-night and beat-bar reads and the day judgment's course (first word), joined to the reaction in the newest signal-lab events.",
        "scorecard: one row per read x bin x span (all / recent = the last recent_sessions react days); rx = reaction vs the market (pp), "
        f"p_dn / p_up = odds of a <= -{spec['tail_pp']} / >= +{spec['tail_pp']} pp session, t_dates = t of the react-day means, "
        "rx_h1 / rx_h2 = halves by react day. Reads are measured one at a time, never summed.",
        f"context: {spec['n_events']} lab prints on the ${float(spec['floor_mcap'] or 0) / 1e9:.0f}B floor; bar = EPS estimate change over "
        f"3 months, run = run-up into the print, terciles on the lab (edges {spec['axis_edges']}); beat_sold = share of beats with a "
        "negative reaction. upcoming: beat-bar W0 / W1 reporters with the most specific cell holding min_n prints on min_dates days (ctx_depth 0 = all axes).",
        "In-sample, one store: read n, n_dates, t_dates and both halves before a mean. No ranking, no composite, no course; never a gate or a size.",
    ]
    return write_run_export(out_dir, tool="generic_utils.print_scorecard",
                            tables={k: payload.get(k) or [] for k in ("upcoming", "scorecard", "context", "pre_reads", "season")},
                            sources={"pack": spec["pack"], "runs": RUNS_ROOT.as_posix()}, notes=notes, extra={"spec": spec},
                            duckdb_name="print_scorecard.duckdb")


def print_scorecard_local_main() -> None:
    from generic_utils.brief_history import latest_pack_dir

    pack = latest_pack_dir(RUNS_ROOT)
    if pack is None:
        raise SystemExit("No briefing_pack_* folder found")
    print(write_print_scorecard(build_print_scorecard(pack), pack / "print_scorecard"))


if __name__ == "__main__":
    print_scorecard_local_main()
