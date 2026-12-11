"""Research trim: keep the findings of one-time research runs and delete their datastores.

    python src/data_analysis_scripts/research_trim.py                        # estimate every kind (exact bytes)
    python src/data_analysis_scripts/research_trim.py --kinds backtests       # one kind
    python src/data_analysis_scripts/research_trim.py --kinds backwards --apply

Kinds (recipe ``config/generic_utils/research_trim.json`` ``kinds``): signal-family backtests, backwards prediction
runs, the June move-prediction run pool, history aggregations, horizon path panels, price-driven score weeks. Each
names its root and run folders, and may name datastore files (``store_files``), datastore / finding tables
(``store_tables`` / ``keep_tables``, regexes), temp folders and its ``focus`` queries.

Per run folder:

- **Findings stay in place**: every file that is not a datastore (reports .md / .json / .txt / .log, CSVs up to
  ``keep_file_max_mb``, pages, images) is left untouched; a DuckDB without a datastore table stays as it is.
- **Datastores**: files named in ``store_files``, Parquet files (copies), any file over ``keep_file_max_mb``; DuckDB
  tables named in ``store_tables`` or over ``keep_table_max_rows`` / ``keep_table_max_cells`` (``keep_tables`` wins).
- ``<run>/_findings/findings.duckdb`` holds what replaces them: the kept tables of every DuckDB that held a datastore
  (copied whole under their own names; ``<db stem>__<table>`` when a run has several such DuckDBs), ``focus__<name>``
  (the kind's focus queries, run on the datastores before they go: the aggregates the study was made to answer),
  ``profile`` (DuckDB SUMMARIZE of each datastore: type, min, max, approx unique, avg, std, quartiles, count, null %;
  only names and types past ``profile_max_columns``), ``items`` (every file / table / view with bytes, rows, columns
  and what happened to it), ``views`` (the SQL of the trimmed DuckDBs' views) and ``run``. ``_findings/FINDINGS.md``
  is the same as text, with the first ``md_rows`` rows of each focus table.
- Then the datastore files, the trimmed DuckDB files (with a ``.wal``) and the ``temp_dirs`` are deleted.

Central catalog ``<catalog_dir>`` (``logs/tradingview_analysis/research_findings``): ``catalog.duckdb`` (``runs``,
``items``, ``profiles``, ``focus``: appended per trimmed run), ``catalog.md`` (rewritten from it), ``_trim_log.jsonl``
and ``_runs/<stamp>_<estimate|apply>/report.md`` + ``plan.json``.

Estimate by default. ``--apply`` per run, oldest first: build the findings in ``_findings.tmp`` (CSV datastores are
staged once into a spill DuckDB there), check them (each kept table's row count equals its source, each focus table
and each profile written, the DuckDB opens), move them to ``_findings``, fingerprint the kept files, delete the
datastores, then check that the datastores are gone, the kept files are unchanged (size, mtime) and every
``reader_checks`` function resolves what it resolved before (``dataset_lock.latest_family_metrics``: the newest
backtest ``family_metrics.csv`` the operator suites read). The first failed check stops the run. Runs younger than
``min_age_days``, runs already trimmed and runs whose DuckDB cannot be opened are left alone and reported.

What it does not do: touch the daily flows (all-fields day files, prediction weeks, edge, MTP, projections and
briefing packs: ``run_storage_prune.py`` and the prune tools cap those), rerun a study, rank, or add a cutoff. Not
reversible: a deleted datastore comes back only by rerunning its study.
"""

from __future__ import annotations

import argparse
import importlib
import json
import os
import re
import shutil
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RECIPE = PROJECT_ROOT / "config" / "generic_utils" / "research_trim.json"
FINDINGS_DB = "findings.duckdb"
LOG_NAME = "_trim_log.jsonl"
_PLACEHOLDER = re.compile(r"\{([A-Za-z0-9_]+)\}")


def load_recipe(path: str | Path | None = None) -> dict[str, Any]:
    return json.loads(Path(path or DEFAULT_RECIPE).read_text(encoding="utf-8"))


def _abs(path: str | Path) -> Path:
    p = Path(path)
    return p if p.is_absolute() else PROJECT_ROOT / p


def _lit(text: Any) -> str:
    return "'" + str(text).replace("'", "''") + "'"


def _ident(text: str) -> str:
    return '"' + text.replace('"', '""') + '"'


def _gb(n: float) -> str:
    return f"{n / 1e9:.2f} GB"


def _dir_size(path: Path) -> int:
    total = 0
    for base, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.stat(os.path.join(base, name)).st_size
            except OSError:
                pass
    return total


def _many(con: Any, sql: str, rows: Sequence[Sequence[Any]]) -> None:
    """executemany that accepts no rows (DuckDB refuses an empty batch: a run without views or focus tables)."""
    if rows:
        con.executemany(sql, rows)


# ---------------------------------------------------------------- plan


@dataclass
class Item:
    name: str  # placeholder name: the table name, or the file stem
    kind: str  # file | db | table | view | temp
    rel: str  # path relative to the run (tables: "<db rel>::<table>")
    path: Path  # the file (tables / views: their DuckDB file)
    bytes: int = 0
    rows: int | None = None
    cols: int | None = None
    action: str = "keep"  # keep | store | trim_db | temp | record
    why: str = ""
    sql: str = ""  # views


@dataclass
class RunPlan:
    kind: str
    path: Path
    mtime: float
    items: list[Item] = field(default_factory=list)
    skipped: str = ""

    @property
    def run_id(self) -> str:
        return self.path.name

    @property
    def bytes_before(self) -> int:
        return sum(i.bytes for i in self.items if i.kind in ("file", "db", "temp"))

    @property
    def bytes_freed(self) -> int:
        return sum(i.bytes for i in self.items if i.kind in ("file", "db", "temp") and i.action in ("store", "trim_db", "temp"))

    @property
    def store(self) -> list[Item]:
        return [i for i in self.items if i.action == "store"]


def _full(patterns: Sequence[str], name: str) -> bool:
    return any(re.fullmatch(p, name) for p in patterns)


def _match_file(patterns: Sequence[str], rel: str) -> bool:
    name = rel.rsplit("/", 1)[-1]
    return any(p == name or p == rel for p in patterns)


def _db_items(db: Path, rel: str, cfg: Mapping[str, Any], recipe: Mapping[str, Any]) -> list[Item]:
    """The DuckDB file plus one item per table (exact row counts) and view; raises when the file cannot be opened."""
    import duckdb

    con = duckdb.connect(str(db), read_only=True)
    try:
        tables = con.execute("SELECT schema_name, table_name, column_count FROM duckdb_tables() WHERE NOT internal "
                             "ORDER BY table_name").fetchall()
        views = con.execute("SELECT view_name, sql FROM duckdb_views() WHERE NOT internal ORDER BY view_name").fetchall()
        out: list[Item] = []
        max_rows = int(recipe.get("keep_table_max_rows") or 250000)
        max_cells = int(recipe.get("keep_table_max_cells") or 5000000)
        for schema, name, ncols in tables:
            rows = int(con.execute(f"SELECT count(*) FROM {_ident(schema)}.{_ident(name)}").fetchone()[0])
            item = Item(name, "table", f"{rel}::{name}", db, rows=rows, cols=int(ncols))
            if _full(cfg.get("keep_tables") or [], name):
                item.action, item.why = "keep", "keep_tables"
            elif _full(cfg.get("store_tables") or [], name):
                item.action, item.why = "store", "store_tables"
            elif rows > max_rows or rows * int(ncols) > max_cells:
                item.action, item.why = "store", f"over {max_rows:,} rows or {max_cells:,} cells"
            else:
                item.action, item.why = "keep", "finding (small table)"
            out.append(item)
        for name, sql in views:
            out.append(Item(name, "view", f"{rel}::{name}", db, action="record", why="view SQL recorded", sql=sql or ""))
    finally:
        con.close()
    trimmed = any(i.action == "store" for i in out if i.kind == "table")
    head = Item(db.stem, "db", rel, db, bytes=db.stat().st_size,
                action="trim_db" if trimmed else "keep",
                why="holds a datastore table: kept tables move to _findings" if trimmed else "no datastore table")
    return [head] + out


def plan_run(cfg: Mapping[str, Any], run_dir: Path, recipe: Mapping[str, Any], *, now: float | None = None) -> RunPlan:
    """Classify every file, DuckDB table and view of one run folder (read-only)."""
    now = time.time() if now is None else now
    plan = RunPlan(str(cfg["kind"]), run_dir, run_dir.stat().st_mtime)
    fdir = str(recipe.get("findings_dir") or "_findings")
    limit = float(recipe.get("keep_file_max_mb") or 25) * 1e6
    temp_dirs = list(cfg.get("temp_dirs") or [])
    newest = 0.0
    dbs: list[tuple[Path, str]] = []
    for base, dirs, files in os.walk(run_dir):
        here = Path(base)
        if here == run_dir:
            dirs[:] = [d for d in dirs if d not in (fdir, fdir + ".tmp")]
        for d in list(dirs):
            if d in temp_dirs:
                p = here / d
                plan.items.append(Item(d, "temp", p.relative_to(run_dir).as_posix(), p, bytes=_dir_size(p),
                                       action="temp", why="temp folder"))
                dirs.remove(d)
        for f in files:
            p = here / f
            rel = p.relative_to(run_dir).as_posix()
            st = p.stat()
            newest = max(newest, st.st_mtime)
            if f.endswith(".duckdb"):
                dbs.append((p, rel))
                continue
            if f.endswith(".duckdb.wal"):
                continue  # follows its DuckDB (below)
            item = Item(Path(f).stem, "file", rel, p, bytes=st.st_size)
            if _match_file(cfg.get("store_files") or [], rel):
                item.action, item.why = "store", "store_files"
            elif f.endswith(".parquet"):
                item.action, item.why = "store", "parquet copy"
            elif st.st_size > limit:
                item.action, item.why = "store", f"over {limit / 1e6:.0f} MB"
            else:
                item.why = "finding (report / small file)"
            plan.items.append(item)
    for db, rel in dbs:
        try:
            items = _db_items(db, rel, cfg, recipe)
        except Exception as exc:  # noqa: BLE001 - a locked or broken DuckDB: the run is reported, never touched
            plan.skipped = f"cannot open {rel}: {type(exc).__name__}: {str(exc)[:120]}"
            return plan
        wal = db.with_name(db.name + ".wal")
        if wal.exists():
            items[0].bytes += wal.stat().st_size
        plan.items.extend(items)
    min_age = float(recipe.get("min_age_days") or 0) * 86400
    if (run_dir / fdir).is_dir() and not any(i.action in ("store", "trim_db", "temp") for i in plan.items):
        plan.skipped = "already trimmed"
    elif (run_dir / fdir).is_dir():
        plan.skipped = f"{fdir}/ exists but datastores remain: check by hand"
    elif newest and now - newest < min_age:
        plan.skipped = f"written in the last {recipe.get('min_age_days')} days"
    elif not any(i.action in ("store", "trim_db", "temp") for i in plan.items):
        plan.skipped = "no datastore"
    return plan


def discover(recipe: Mapping[str, Any], kinds: Sequence[str] | None = None, *, runs: Sequence[str] | None = None,
             now: float | None = None) -> list[RunPlan]:
    out: list[RunPlan] = []
    for cfg in recipe.get("kinds") or []:
        if kinds and cfg["kind"] not in kinds:
            continue
        root = _abs(cfg["root"])
        if not root.is_dir():
            continue
        for run_dir in sorted(p for p in root.glob(cfg["run_glob"]) if p.is_dir()):
            if runs and not any(r in run_dir.name for r in runs):
                continue
            out.append(plan_run(cfg, run_dir, recipe, now=now))
    return out


# ---------------------------------------------------------------- findings


def _kind_cfg(recipe: Mapping[str, Any], kind: str) -> Mapping[str, Any]:
    return next(c for c in recipe.get("kinds") or [] if c["kind"] == kind)


def build_findings(plan: RunPlan, recipe: Mapping[str, Any], out_dir: Path) -> dict[str, Any]:
    """Write ``out_dir/findings.duckdb`` + ``FINDINGS.md`` for a planned run; returns what was written (for the checks)."""
    import duckdb

    cfg = _kind_cfg(recipe, plan.kind)
    out_dir.mkdir(parents=True, exist_ok=True)
    spill = out_dir / "_spill"
    spill.mkdir(exist_ok=True)
    db_path = out_dir / FINDINGS_DB
    con = duckdb.connect(str(db_path))
    written: dict[str, Any] = {"kept": {}, "focus": {}, "focus_skipped": {}, "profiled": {}}
    try:
        con.execute(f"SET temp_directory = {_lit(spill.as_posix())}")
        con.execute("SET preserve_insertion_order = false")
        trimmed = [i for i in plan.items if i.kind == "db" and i.action == "trim_db"]
        alias: dict[Path, str] = {}
        for n, db in enumerate(sorted({i.path for i in plan.items if i.kind in ("db",)})):
            alias[db] = f"src{n}"
            con.execute(f"ATTACH {_lit(db.as_posix())} AS src{n} (READ_ONLY)")
        refs: dict[str, str] = {}
        for i in plan.items:  # tables first: a table wins over a file of the same stem
            if i.kind == "table":
                refs.setdefault(i.name, f"{alias[i.path]}.main.{_ident(i.name)}")
        sample = int(recipe.get("csv_sample_size") or 1000000)
        stage = None
        for i in plan.items:
            if i.kind != "file" or i.action != "store" or i.name in refs:
                continue
            if i.rel.endswith(".csv"):
                if stage is None:
                    con.execute(f"ATTACH {_lit((spill / 'stage.duckdb').as_posix())} AS stage")
                    stage = "stage"
                target = f"stage.{_ident(i.name)}"
                try:
                    con.execute(f"CREATE TABLE {target} AS SELECT * FROM "
                                f"read_csv_auto({_lit(i.path.as_posix())}, sample_size={sample})")
                except duckdb.Error:
                    # a column whose type changes past the sample (e.g. row 51M of a backtest's signal_rows):
                    # detect the types over the whole file instead
                    con.execute(f"DROP TABLE IF EXISTS {target}")
                    con.execute(f"CREATE TABLE {target} AS SELECT * FROM "
                                f"read_csv_auto({_lit(i.path.as_posix())}, sample_size=-1)")
                refs[i.name] = f"stage.main.{_ident(i.name)}"
            elif i.rel.endswith(".parquet"):
                refs[i.name] = f"read_parquet({_lit(i.path.as_posix())})"
        # kept tables of the DuckDBs that are trimmed
        many = len(trimmed) > 1
        for i in plan.items:
            if i.kind == "table" and i.action == "keep" and any(t.path == i.path for t in trimmed):
                name = f"{i.path.stem}__{i.name}" if many else i.name
                con.execute(f"CREATE TABLE {_ident(name)} AS SELECT * FROM {refs[i.name] if not many else alias[i.path] + '.main.' + _ident(i.name)}")
                written["kept"][name] = i.rows
        # focus queries
        for f in cfg.get("focus") or []:
            need = _PLACEHOLDER.findall(f["sql"])
            missing = [n for n in need if n not in refs]
            if missing:
                written["focus_skipped"][f["name"]] = f"needs {', '.join(missing)}"
                continue
            # an empty source (e.g. a placeholder table with a dummy column) has nothing to aggregate
            empty = [n for n in dict.fromkeys(need) if not con.execute(f"SELECT 1 FROM {refs[n]} LIMIT 1").fetchone()]
            if empty:
                written["focus_skipped"][f["name"]] = f"empty source: {', '.join(empty)}"
                continue
            sql = _PLACEHOLDER.sub(lambda m: refs[m.group(1)], f["sql"])
            con.execute(f"CREATE TABLE {_ident('focus__' + f['name'])} AS {sql}")
            written["focus"][f["name"]] = int(con.execute(f"SELECT count(*) FROM {_ident('focus__' + f['name'])}").fetchone()[0])
        # profiles of every datastore
        con.execute("CREATE TABLE profile (item VARCHAR, column_name VARCHAR, column_type VARCHAR, min VARCHAR, max VARCHAR, "
                    "approx_unique VARCHAR, avg VARCHAR, std VARCHAR, q25 VARCHAR, q50 VARCHAR, q75 VARCHAR, count VARCHAR, "
                    "null_percentage VARCHAR)")
        max_cols = int(recipe.get("profile_max_columns") or 400)
        for i in plan.items:
            if i.action != "store" or i.name not in refs:
                continue
            ref = refs[i.name]
            cols = con.execute(f"DESCRIBE SELECT * FROM {ref}").fetchall()
            i.cols = i.cols or len(cols)
            if i.rows is None:
                i.rows = int(con.execute(f"SELECT count(*) FROM {ref}").fetchone()[0])
            if len(cols) <= max_cols:
                rows = profile_rows(con, ref, i.rel, cols)
            else:
                rows = [[i.rel, c[0], c[1]] + [None] * 10 for c in cols]
            _many(con, "INSERT INTO profile VALUES (" + ", ".join(["?"] * 13) + ")", rows)
            written["profiled"][i.rel] = len(rows)
        # items, views, run
        con.execute("CREATE TABLE items (rel VARCHAR, name VARCHAR, kind VARCHAR, bytes BIGINT, rows BIGINT, cols BIGINT, "
                    "action VARCHAR, why VARCHAR)")
        _many(con, "INSERT INTO items VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        [[i.rel, i.name, i.kind, i.bytes, i.rows, i.cols, i.action, i.why] for i in plan.items])
        con.execute("CREATE TABLE views (rel VARCHAR, name VARCHAR, sql VARCHAR)")
        _many(con, "INSERT INTO views VALUES (?, ?, ?)", [[i.rel, i.name, i.sql] for i in plan.items if i.kind == "view"])
        con.execute("CREATE TABLE run (kind VARCHAR, run VARCHAR, path VARCHAR, label VARCHAR, trimmed_at_utc VARCHAR, "
                    "bytes_before BIGINT, bytes_freed BIGINT)")
        con.execute("INSERT INTO run VALUES (?, ?, ?, ?, ?, ?, ?)",
                    [plan.kind, plan.run_id, plan.path.relative_to(PROJECT_ROOT).as_posix() if plan.path.is_relative_to(PROJECT_ROOT) else plan.path.as_posix(),
                     cfg.get("label"), datetime.now(timezone.utc).isoformat(timespec="seconds"), plan.bytes_before, plan.bytes_freed])
        md = findings_md(plan, cfg, con, written, int(recipe.get("md_rows") or 12))
    finally:
        con.close()
    (out_dir / "FINDINGS.md").write_text(md, encoding="utf-8")
    shutil.rmtree(spill, ignore_errors=True)
    written["bytes"] = db_path.stat().st_size + (out_dir / "FINDINGS.md").stat().st_size
    return written


_NUMERIC = re.compile(r"^(TINYINT|SMALLINT|INTEGER|BIGINT|HUGEINT|UTINYINT|USMALLINT|UINTEGER|UBIGINT|FLOAT|DOUBLE|DECIMAL)")


def profile_rows(con: Any, ref: str, rel: str, cols: Sequence[Sequence[Any]]) -> list[list[Any]]:
    """``profile`` rows for one datastore: DuckDB SUMMARIZE, or per column when SUMMARIZE fails (a standard deviation
    out of range on bad-quote returns); a statistic that cannot be computed is left empty."""
    import duckdb

    try:
        return [[rel] + [None if v is None else str(v) for v in r[:12]] for r in con.execute(f"SUMMARIZE SELECT * FROM {ref}").fetchall()]
    except duckdb.Error:
        pass
    out: list[list[Any]] = []
    for name, ctype, *_ in cols:
        c = _ident(str(name))
        stats = {"min": f"min({c})", "max": f"max({c})", "approx_unique": f"approx_count_distinct({c})",
                 "count": f"count({c})", "null_percentage": f"100.0 * (count(*) - count({c})) / nullif(count(*), 0)"}
        if _NUMERIC.match(str(ctype)):
            stats.update({"avg": f"avg({c})", "std": f"stddev_samp({c})", "q25": f"quantile_cont({c}, 0.25)",
                          "q50": f"quantile_cont({c}, 0.5)", "q75": f"quantile_cont({c}, 0.75)"})
        got: dict[str, Any] = {}
        for key, expr in stats.items():
            try:
                v = con.execute(f"SELECT {expr} FROM {ref}").fetchone()[0]
                got[key] = None if v is None else str(v)
            except duckdb.Error:
                got[key] = None
        out.append([rel, str(name), str(ctype)] + [got.get(k) for k in ("min", "max", "approx_unique", "avg", "std", "q25",
                                                                          "q50", "q75", "count", "null_percentage")])
    return out


def _md_table(cols: Sequence[str], rows: Sequence[Sequence[Any]]) -> list[str]:
    def cell(v: Any) -> str:
        if isinstance(v, float):
            return f"{v:.4g}"
        return str(v).replace("|", "/")[:60] if v is not None else ""

    return ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)] + ["| " + " | ".join(cell(v) for v in r) + " |" for r in rows]


def findings_md(plan: RunPlan, cfg: Mapping[str, Any], con: Any, written: Mapping[str, Any], md_rows: int) -> str:
    lines = [f"# Findings: {plan.run_id}", "",
             f"Kind `{plan.kind}`: {cfg.get('label') or ''}", "",
             f"Trimmed {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC by `data_analysis_scripts/research_trim.py`: "
             f"{_gb(plan.bytes_before)} before, {_gb(plan.bytes_freed)} of datastores deleted. "
             "Everything below is in `findings.duckdb` beside this file (tables `focus__*`, `profile`, `items`, `views`, `run`, "
             "and the kept tables). Reports and small files of the run are still in the run folder.", ""]
    store = [i for i in plan.items if i.action in ("store", "trim_db", "temp")]
    lines += ["## Deleted datastores", ""] + _md_table(
        ["item", "kind", "rows", "columns", "GB", "why"],
        [[i.rel, i.kind, f"{i.rows:,}" if i.rows is not None else "", i.cols or "", f"{i.bytes / 1e9:.2f}" if i.bytes else "", i.why]
         for i in store]) + [""]
    if written["kept"]:
        lines += ["## Kept tables (copied whole)", ""] + _md_table(["table", "rows"], [[k, f"{v:,}"] for k, v in written["kept"].items()]) + [""]
    for f in cfg.get("focus") or []:
        name = f["name"]
        if name in written["focus_skipped"]:
            lines += [f"## focus__{name} (not written: {written['focus_skipped'][name]})", ""]
            continue
        if name not in written["focus"]:
            continue
        res = con.execute(f"SELECT * FROM {_ident('focus__' + name)} LIMIT {md_rows}")
        cols = [d[0] for d in res.description]
        lines += [f"## focus__{name} ({written['focus'][name]:,} rows)", "", f.get("label") or "", ""] + _md_table(cols, res.fetchall()) + [""]
    kept_files = [i for i in plan.items if i.kind == "file" and i.action == "keep"]
    if kept_files:
        lines += ["## Files kept in the run folder", ""] + [f"- `{i.rel}` ({i.bytes / 1e6:.1f} MB)" for i in kept_files[:60]]
        if len(kept_files) > 60:
            lines.append(f"- ... {len(kept_files) - 60} more (table `items`)")
        lines.append("")
    return "\n".join(lines)


def check_findings(plan: RunPlan, out_dir: Path, written: Mapping[str, Any], recipe: Mapping[str, Any]) -> list[dict[str, Any]]:
    import duckdb

    found: list[dict[str, Any]] = []

    def add(check: str, ok: bool, detail: str = "") -> None:
        found.append({"check": check, "ok": bool(ok), "detail": detail})

    try:
        con = duckdb.connect(str(out_dir / FINDINGS_DB), read_only=True)
    except Exception as exc:  # noqa: BLE001
        add("findings DuckDB opens", False, str(exc)[:200])
        return found
    try:
        have = {r[0] for r in con.execute("SELECT table_name FROM duckdb_tables()").fetchall()}
        bad = [k for k, n in written["kept"].items() if k not in have
               or int(con.execute(f"SELECT count(*) FROM {_ident(k)}").fetchone()[0]) != n]
        add("kept tables copied whole (row counts match)", not bad, ", ".join(bad[:5]))
        cfg = _kind_cfg(recipe, plan.kind)
        want = [f["name"] for f in cfg.get("focus") or [] if f["name"] not in written["focus_skipped"]]
        miss = [n for n in want if "focus__" + n not in have]
        add(f"focus tables written ({len(want) - len(miss)}/{len(want)})", not miss, ", ".join(miss))
        stores = [i.rel for i in plan.items if i.action == "store"]
        unprof = [r for r in stores if not written["profiled"].get(r)]
        add(f"every datastore profiled ({len(stores) - len(unprof)}/{len(stores)})", not unprof, ", ".join(unprof[:5]))
        n_items = int(con.execute("SELECT count(*) FROM items").fetchone()[0])
        add("items recorded", n_items == len(plan.items), f"{n_items} vs {len(plan.items)}")
    finally:
        con.close()
    add("FINDINGS.md written", (out_dir / "FINDINGS.md").is_file())
    return found


# ---------------------------------------------------------------- apply


def _kept_fingerprint(plan: RunPlan, fdir: str) -> dict[str, list[int]]:
    gone = {i.path for i in plan.items if i.action in ("store", "trim_db")}
    temp = [i.path for i in plan.items if i.action == "temp"]
    out: dict[str, list[int]] = {}
    for base, dirs, files in os.walk(plan.path):
        here = Path(base)
        if here == plan.path:
            dirs[:] = [d for d in dirs if d not in (fdir, fdir + ".tmp")]
        dirs[:] = [d for d in dirs if here / d not in temp]
        for f in files:
            p = here / f
            if p in gone or (f.endswith(".duckdb.wal") and p.with_name(f[:-4]) in gone):
                continue
            st = p.stat()
            out[p.relative_to(plan.path).as_posix()] = [st.st_size, st.st_mtime_ns]
    return out


def reader_snapshot(recipe: Mapping[str, Any]) -> dict[str, str]:
    """``module:function`` -> what it resolves now (no-arg reader functions named in ``reader_checks``)."""
    out: dict[str, str] = {}
    for spec in recipe.get("reader_checks") or []:
        mod, fn = spec.split(":", 1)
        try:
            out[spec] = str(getattr(importlib.import_module(mod), fn)())
        except Exception as exc:  # noqa: BLE001 - recorded; a change of the error text fails the check
            out[spec] = f"error: {type(exc).__name__}"
    return out


def delete_datastores(plan: RunPlan) -> None:
    for i in plan.items:
        if i.action == "store" and i.kind == "file":
            i.path.unlink()
        elif i.action == "trim_db":
            i.path.unlink()
            wal = i.path.with_name(i.path.name + ".wal")
            if wal.exists():
                wal.unlink()
        elif i.action == "temp":
            shutil.rmtree(i.path)
    for base in sorted((t[0] for t in os.walk(plan.path)), key=len, reverse=True):  # folders the deletes emptied
        if Path(base) != plan.path and not os.listdir(base):
            os.rmdir(base)


def check_after(plan: RunPlan, before: Mapping[str, Any], recipe: Mapping[str, Any], fdir: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []

    def add(check: str, ok: bool, detail: str = "") -> None:
        found.append({"check": check, "ok": bool(ok), "detail": detail})

    left = [i.rel for i in plan.items if i.action in ("store", "trim_db", "temp") and i.kind != "table" and i.path.exists()]
    add("datastores gone", not left, ", ".join(left[:5]))
    now = _kept_fingerprint(plan, fdir)
    changed = [k for k, v in before["files"].items() if now.get(k) != v]
    added = [k for k in now if k not in before["files"]]
    add("kept files unchanged (size, mtime)", not changed, ", ".join(changed[:5]))
    add("no file added outside _findings", not added, ", ".join(added[:5]))
    add("_findings in place", (plan.path / fdir / FINDINGS_DB).is_file())
    readers = reader_snapshot(recipe)
    add("readers resolve the same files", readers == before["readers"],
        json.dumps({k: v for k, v in readers.items() if before["readers"].get(k) != v})[:300])
    return found


def _catalog_append(catalog: Path, plan: RunPlan, findings_dir: Path, written: Mapping[str, Any]) -> None:
    import duckdb

    catalog.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(catalog / "catalog.duckdb"))
    try:
        con.execute("CREATE TABLE IF NOT EXISTS runs (kind VARCHAR, run VARCHAR, path VARCHAR, findings VARCHAR, "
                    "trimmed_at_utc VARCHAR, bytes_before BIGINT, bytes_freed BIGINT, bytes_findings BIGINT, n_items INT, "
                    "n_store INT, n_focus INT, n_kept_tables INT)")
        con.execute("CREATE TABLE IF NOT EXISTS items (kind VARCHAR, run VARCHAR, rel VARCHAR, name VARCHAR, item_kind VARCHAR, "
                    "bytes BIGINT, rows BIGINT, cols BIGINT, action VARCHAR, why VARCHAR)")
        con.execute("CREATE TABLE IF NOT EXISTS focus (kind VARCHAR, run VARCHAR, focus VARCHAR, rows BIGINT, findings VARCHAR)")
        con.execute("CREATE TABLE IF NOT EXISTS profiles (kind VARCHAR, run VARCHAR, item VARCHAR, column_name VARCHAR, "
                    "column_type VARCHAR, min VARCHAR, max VARCHAR, approx_unique VARCHAR, avg VARCHAR, std VARCHAR, q25 VARCHAR, "
                    "q50 VARCHAR, q75 VARCHAR, count VARCHAR, null_percentage VARCHAR)")
        rel = lambda p: p.relative_to(PROJECT_ROOT).as_posix() if p.is_relative_to(PROJECT_ROOT) else p.as_posix()  # noqa: E731
        fdb = findings_dir / FINDINGS_DB
        for t in ("runs", "items", "focus", "profiles"):
            con.execute(f"DELETE FROM {t} WHERE kind = ? AND run = ?", [plan.kind, plan.run_id])
        con.execute("INSERT INTO runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [plan.kind, plan.run_id, rel(plan.path), rel(fdb), datetime.now(timezone.utc).isoformat(timespec="seconds"),
                     plan.bytes_before, plan.bytes_freed, written.get("bytes"), len(plan.items), len(plan.store),
                     len(written["focus"]), len(written["kept"])])
        _many(con, "INSERT INTO items VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        [[plan.kind, plan.run_id, i.rel, i.name, i.kind, i.bytes, i.rows, i.cols, i.action, i.why] for i in plan.items])
        _many(con, "INSERT INTO focus VALUES (?, ?, ?, ?, ?)",
                        [[plan.kind, plan.run_id, k, v, rel(fdb)] for k, v in written["focus"].items()])
        con.execute(f"ATTACH {_lit(fdb.as_posix())} AS f (READ_ONLY)")
        con.execute("INSERT INTO profiles SELECT ?, ?, * FROM f.main.profile", [plan.kind, plan.run_id])
        con.execute("DETACH f")
    finally:
        con.close()
    write_catalog_md(catalog)


def write_catalog_md(catalog: Path) -> Path:
    import duckdb

    con = duckdb.connect(str(catalog / "catalog.duckdb"), read_only=True)
    try:
        runs = con.execute("SELECT kind, run, findings, trimmed_at_utc, bytes_before, bytes_freed, n_focus, n_kept_tables "
                           "FROM runs ORDER BY kind, run").fetchall()
        focus = con.execute("SELECT kind, run, string_agg(focus || ' (' || rows || ')', ', ' ORDER BY focus) FROM focus "
                            "GROUP BY ALL").fetchall()
    finally:
        con.close()
    fmap = {(k, r): s for k, r, s in focus}
    lines = ["# Research findings catalog", "",
             "One-time research runs trimmed by `src/data_analysis_scripts/research_trim.py`: their datastores were deleted after "
             "the findings were kept. Per run, `findings.duckdb` (focus tables, kept tables, column profiles of what was "
             "deleted, the item list) and `FINDINGS.md` sit in the run's `_findings/`. Query across runs here: `catalog.duckdb` "
             "(`runs`, `items`, `focus`, `profiles`).", "",
             f"{len(runs)} runs; {sum(r[5] for r in runs) / 1e9:.1f} GB of datastores deleted.", "",
             "| kind | run | trimmed (UTC) | GB before | GB freed | focus tables | kept tables | findings |",
             "|---|---|---|---|---|---|---|---|"]
    for kind, run, fdb, at, before, freed, nf, nk in runs:
        lines.append(f"| {kind} | {run} | {at[:16]} | {before / 1e9:.2f} | {freed / 1e9:.2f} | {fmap.get((kind, run), '')} | {nk} | `{fdb}` |")
    path = catalog / "catalog.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def trim_run(plan: RunPlan, recipe: Mapping[str, Any], *, printer: Callable[[str], None] = print) -> dict[str, Any]:
    """Build and check the findings, then delete the datastores and check again. Returns the run's record."""
    fdir = str(recipe.get("findings_dir") or "_findings")
    tmp = plan.path / (fdir + ".tmp")
    if tmp.exists():
        shutil.rmtree(tmp)
    t0 = time.time()
    try:
        written = build_findings(plan, recipe, tmp)
    except Exception as exc:  # noqa: BLE001 - a focus / staging error stops the run before anything is deleted
        return {"kind": plan.kind, "run": plan.run_id, "bytes_freed": plan.bytes_freed, "focus": {}, "kept": {},
                "checks": [{"check": "findings built", "ok": False, "detail": f"{type(exc).__name__}: {str(exc)[:300]}"}],
                "stopped": f"findings not built; nothing deleted ({fdir}.tmp left for a look)"}
    checks = check_findings(plan, tmp, written, recipe)
    record: dict[str, Any] = {"kind": plan.kind, "run": plan.run_id, "bytes_freed": plan.bytes_freed, "checks": checks,
                              "focus": written["focus"], "focus_skipped": written["focus_skipped"], "kept": written["kept"],
                              "bytes_findings": written.get("bytes"), "seconds_build": round(time.time() - t0, 1)}
    if any(not c["ok"] for c in checks):
        record["stopped"] = "findings check failed; nothing deleted (see _findings.tmp)"
        return record
    before = {"files": _kept_fingerprint(plan, fdir), "readers": reader_snapshot(recipe)}
    os.replace(tmp, plan.path / fdir)
    delete_datastores(plan)
    after = check_after(plan, before, recipe, fdir)
    record["checks"] = checks + after
    record["seconds"] = round(time.time() - t0, 1)
    if any(not c["ok"] for c in after):
        record["stopped"] = "a check after the delete failed"
        return record
    _catalog_append(_abs(recipe.get("catalog_dir") or "logs/tradingview_analysis/research_findings"), plan, plan.path / fdir, written)
    return record


# ---------------------------------------------------------------- report / run


def render_report(plans: Sequence[RunPlan], applied: Sequence[Mapping[str, Any]], out_dir: Path, apply: bool) -> Path:
    lines = [f"# Research trim {'apply' if apply else 'estimate'} ({datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC)", "",
             "Per run: bytes on disk, bytes of datastores the trim deletes (exact), the datastores, the focus tables it "
             "writes first. GB = 1e9 bytes.", "",
             "| kind | run | GB now | GB freed | datastores | kept tables moved | skipped |", "|---|---|---|---|---|---|---|"]
    for p in plans:
        stores = ", ".join(f"{i.rel.split('::')[-1]} ({i.rows:,})" if i.rows is not None else i.rel
                           for i in p.items if i.action in ("store", "temp"))
        moved = sum(1 for i in p.items if i.kind == "table" and i.action == "keep"
                    and any(d.kind == "db" and d.action == "trim_db" and d.path == i.path for d in p.items))
        lines.append(f"| {p.kind} | {p.run_id} | {p.bytes_before / 1e9:.2f} | {p.bytes_freed / 1e9 if not p.skipped else 0:.2f} | "
                     f"{stores[:300]} | {moved} | {p.skipped} |")
    live = [p for p in plans if not p.skipped]
    lines += ["", f"Total: {len(live)} runs to trim, {_gb(sum(p.bytes_freed for p in live))} of datastores.", ""]
    if applied:
        lines += ["## Applied", ""]
        for r in applied:
            ok = sum(1 for c in r["checks"] if c["ok"])
            lines.append(f"- {r['kind']} {r['run']}: {_gb(r['bytes_freed'])} freed, findings {(r.get('bytes_findings') or 0) / 1e6:.1f} MB, "
                         f"focus {r['focus']}, {ok}/{len(r['checks'])} checks passed"
                         + (f"; STOPPED: {r['stopped']}" if r.get("stopped") else ""))
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "report.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def run(kinds: Sequence[str] | None = None, *, apply: bool = False, runs: Sequence[str] | None = None,
        recipe: Mapping[str, Any] | None = None, printer: Callable[[str], None] = print) -> dict[str, Any]:
    recipe = dict(recipe or load_recipe())
    plans = discover(recipe, kinds, runs=runs)
    catalog = _abs(recipe.get("catalog_dir") or "logs/tradingview_analysis/research_findings")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_dir = catalog / "_runs" / f"{stamp}_{'apply' if apply else 'estimate'}"
    for p in plans:
        printer(f"{p.kind:13s} {p.run_id[:60]:60s} {_gb(p.bytes_before):>9s} free {_gb(p.bytes_freed if not p.skipped else 0):>9s}"
                + (f"  [{p.skipped}]" if p.skipped else ""))
    live = [p for p in plans if not p.skipped]
    printer(f"{'apply' if apply else 'estimate'}: {len(live)} runs, {_gb(sum(p.bytes_freed for p in live))} of datastores")
    applied: list[dict[str, Any]] = []
    if apply:
        catalog.mkdir(parents=True, exist_ok=True)
        for p in sorted(live, key=lambda p: p.mtime):
            printer(f"-- trimming {p.kind} {p.run_id}")
            rec = trim_run(p, recipe, printer=printer)
            applied.append(rec)
            with (catalog / LOG_NAME).open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({"at_utc": stamp, **rec}, default=str) + "\n")
            ok = sum(1 for c in rec["checks"] if c["ok"])
            printer(f"   {ok}/{len(rec['checks'])} checks passed; focus {rec['focus']}; findings "
                    f"{(rec.get('bytes_findings') or 0) / 1e6:.1f} MB; {rec.get('seconds', rec.get('seconds_build'))} s")
            for c in rec["checks"]:
                if not c["ok"]:
                    printer(f"   FAIL {c['check']}: {c['detail']}")
            if rec.get("stopped"):
                printer(f"stopped: {rec['stopped']}")
                break
    report = render_report(plans, applied, out_dir, apply)
    (out_dir / "plan.json").write_text(json.dumps(
        [{"kind": p.kind, "run": p.run_id, "skipped": p.skipped, "bytes_before": p.bytes_before, "bytes_freed": p.bytes_freed,
          "items": [{"rel": i.rel, "kind": i.kind, "bytes": i.bytes, "rows": i.rows, "cols": i.cols, "action": i.action, "why": i.why}
                    for i in p.items]} for p in plans], indent=1), encoding="utf-8")
    printer(f"report: {report}")
    return {"plans": plans, "applied": applied, "report": str(report),
            "bytes_freed": sum(r["bytes_freed"] for r in applied if not r.get("stopped"))}


def research_trim_local_main() -> dict[str, Any]:
    # ===== edit params here =====
    kinds: list[str] | None = None  # e.g. ["backtests"]
    apply = False
    # ===== end params =====
    return run(kinds, apply=apply)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--kinds", default="", help="comma list of recipe kinds (default: every kind)")
    ap.add_argument("--runs", default="", help="comma list of run-folder name parts to limit to")
    ap.add_argument("--apply", action="store_true", help="write the findings and delete the datastores (default: estimate)")
    ap.add_argument("--recipe", default=None, help="default config/generic_utils/research_trim.json")
    a = ap.parse_args(argv)
    recipe = load_recipe(a.recipe)
    kinds = [k.strip() for k in a.kinds.split(",") if k.strip()] or None
    known = [c["kind"] for c in recipe.get("kinds") or []]
    if kinds and any(k not in known for k in kinds):
        ap.error(f"kinds must be in {known}")
    res = run(kinds, apply=a.apply, runs=[r for r in a.runs.split(",") if r] or None, recipe=recipe)
    return 1 if any(r.get("stopped") for r in res["applied"]) else 0


if __name__ == "__main__":
    if len(sys.argv) > 1:
        sys.path.insert(0, str(PROJECT_ROOT / "src"))
        raise SystemExit(main())
    sys.path.insert(0, str(PROJECT_ROOT / "src"))
    research_trim_local_main()
