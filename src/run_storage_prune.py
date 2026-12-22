"""Month-by-month storage prune of the scan outputs, estimated per month first.

    python src/run_storage_prune.py                               # estimate every month on disk (writes the report only)
    python src/run_storage_prune.py --from 2026-03 --to 2026-10   # those months
    python src/run_storage_prune.py --months 2026-11 --apply      # prune those months, oldest first
    python src/run_storage_prune.py --flows allfields,edge        # a subset of the flows
    python src/run_storage_prune.py --flows packs                 # the brief cap: opt-in, never in the default set

Flows and rules (the two prune tools; their docstrings hold the full order):

- ``allfields``: the day files ``export_all_tradingview_fields_duckdb`` (full catalog) and
  ``export_focused_tradingview_fields_duckdb`` write: max ``--keep`` (3) runs per day, of which max ``--max-full`` (2)
  full (``data_analysis_scripts/trading_view_all_fields_prune_runs.py``).
- ``edge`` (``run_upside_opportunity_scan.py --full-flow``), ``mtp`` (``run_market_timing_policy.py``), ``finproj``
  (``run_financial_projection.py``) and ``packs`` (the ``briefing_pack_*`` folders): max ``--keep`` (3) run folders per
  scan day, reader picks and the newest pack's sources always kept (``data_analysis_scripts/flow_runs_prune.py``).
- Every pruned day also keeps its first and its last run (operator rule of 18 Dec 2026, ``keep_ends`` in both tools),
  on top of the picks, so a day keeps 3 or more runs.
- After those rules the free slots go to US open-hours runs first (cash session 09:30-16:00 New York,
  ``session_marks.us_phase``); ``--no-prefer-open`` keeps the order used before 24 Nov 2026.

Estimate (default): writes nothing outside ``logs/tradingview_analysis/storage_prune/<stamp>_estimate/``
(``months.csv``, ``days.csv``, ``report.md``, ``report.json``). Per month and flow: bytes on disk now, bytes a prune
frees (all-fields scaled per run with ``estimate_day``, a slight over-count of what a rewrite leaves; the flows exact,
run folders go whole), days and runs over the rule, and days where the open-hours order keeps a different set than
the old order. ``report.md`` ends with the commands to run each month and the paste block for an agent run.

Apply (``--apply``): month by month, oldest first: the month's all-fields days, then each flow, each with a
temporary backup, validated by the tools' own checks; the month's backups are deleted once every check of that month
passed (``--keep-backups`` leaves them). The first failed check stops the run and leaves that month's backup in place
(all-fields rollback: ``trading_view_all_fields_prune_runs.py --rollback --days ...``; flows: the
``<root>/_prune_backup/<stamp>/`` folder named in the report).

What it does not do: touch today's day or a run written in the last hour, rerun a producer, rank runs by content, or
choose runs itself (the two tools' ``choose_runs`` do).
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from data_analysis_scripts import flow_runs_prune as fp  # noqa: E402
from data_analysis_scripts import trading_view_all_fields_prune_runs as af  # noqa: E402

OUT_ROOT = ROOT / "logs" / "tradingview_analysis" / "storage_prune"
ALL_FLOWS = ("allfields",) + fp.FLOW_NAMES
DEFAULT_FLOWS = ("allfields",) + fp.DEFAULT_FLOWS  # packs only with --flows packs
DAY_FIELDS = ("month", "flow", "day", "runs", "full_runs", "open_runs", "keep", "drop", "open_kept", "bytes_now",
              "freed", "changed_by_open", "skipped", "kept")
MONTH_FIELDS = ("month", "flow", "days", "days_over", "runs", "runs_drop", "open_runs", "open_kept", "bytes_now",
                "freed", "changed_by_open", "skipped", "freed_before")


def _month(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def _af_date(label: str) -> date:
    return datetime.strptime(label, "%d_%m_%Y").date()


def _dir_bytes(folder: Path) -> int:
    return sum(p.stat().st_size for p in folder.rglob("*") if p.is_file()) if folder.is_dir() else 0


def _gb(n: float) -> str:
    return f"{n / 1e9:.2f}"


def _in(month: str, months: set[str] | None) -> bool:
    return months is None or month in months


# ---------------------------------------------------------------- per-day rows


def allfields_days(months: set[str] | None, *, keep: int, max_full: int, prefer_open: bool,
                   data_dir: Path = af.DATA_DIR) -> list[dict[str, Any]]:
    """One row per all-fields day file in ``months`` (read-only)."""
    plans = [af.plan_day(p, keep, max_full=max_full, prefer_open=prefer_open) for p in af.day_files(data_dir)]
    units = af.focused_row_bytes([p for p in plans if not p.skipped])
    rows = []
    for plan in plans:
        month = _month(_af_date(plan.day))
        if not _in(month, months):
            continue
        folder = plan.database_path.parent
        now = plan.size_before + _dir_bytes(folder / "parquet") + _dir_bytes(folder / "runs")
        freed, changed = 0, 0
        if plan.drop:
            freed = af.estimate_day(plan, units=units)["freed"]
            old = af.choose_runs(plan.runs, keep, "spread", max_full, prefer_open=False)
            changed = int(set(old) != set(plan.why))
        open_ids = {r.run_id for r in plan.runs if r.phase == af.OPEN_PHASE}
        rows.append({
            "month": month, "flow": "allfields", "day": _af_date(plan.day).isoformat(), "runs": len(plan.runs),
            "full_runs": sum(1 for r in plan.runs if r.full), "open_runs": len(open_ids),
            "keep": len(plan.keep), "drop": len(plan.drop), "open_kept": len(open_ids & set(plan.keep)),
            "bytes_now": now, "freed": int(freed), "changed_by_open": changed, "skipped": plan.skipped or "",
            "kept": ";".join(f"{r}={plan.why.get(r, 'within_limit')}" for r in plan.keep),
        })
    return rows


def flow_days(flow: str, months: set[str] | None, *, keep: int, prefer_open: bool,
              root: Path | None = None) -> tuple[list[dict[str, Any]], list[str]]:
    """One row per scan day of one flow in ``months`` (read-only; bytes exact), plus the unreadable run folders."""
    root = root or fp.default_roots()[flow]
    groups, unreadable, protected = fp.plan_flow(flow, root, keep, prefer_open=prefer_open)
    rows = []
    for g in groups:
        month = _month(g.day)
        if not _in(month, months):
            continue
        changed = 0
        if g.drop:
            old = fp.choose_runs(g.runs, keep, protected, prefer_open=False)
            changed = int(set(old) != set(g.keep))
        open_ids = {r.run_id for r in g.runs if r.phase == fp.OPEN_PHASE}
        kept = list(g.keep) if g.keep else [r.run_id for r in g.runs]
        rows.append({
            "month": month, "flow": flow, "day": g.day.isoformat(), "runs": len(g.runs), "full_runs": "",
            "open_runs": len(open_ids), "keep": len(kept), "drop": len(g.drop),
            "open_kept": len(open_ids & set(kept)), "bytes_now": sum(r.bytes for r in g.runs),
            "freed": sum(r.bytes for r in g.drop), "changed_by_open": changed, "skipped": g.skipped,
            "kept": ";".join(f"{k}={w}" for k, w in g.keep.items()),
        })
    return rows, [p.name for p in unreadable]


def month_rows(day_rows: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Per month and flow, then one ``total`` row per month."""
    agg: dict[tuple[str, str], dict[str, Any]] = {}
    for r in day_rows:
        for key in ((r["month"], r["flow"]), (r["month"], "total")):
            a = agg.setdefault(key, {"month": key[0], "flow": key[1], "days": 0, "days_over": 0, "runs": 0,
                                     "runs_drop": 0, "open_runs": 0, "open_kept": 0, "bytes_now": 0, "freed": 0,
                                     "changed_by_open": 0, "skipped": 0})
            a["days"] += 1
            a["days_over"] += int(r["drop"] > 0)
            a["runs"] += r["runs"]
            a["runs_drop"] += r["drop"]
            a["open_runs"] += r["open_runs"]
            a["open_kept"] += r["open_kept"]
            a["bytes_now"] += r["bytes_now"]
            a["freed"] += r["freed"]
            a["changed_by_open"] += r["changed_by_open"]
            a["skipped"] += int(bool(r["skipped"]))
    flow_order = {f: i for i, f in enumerate(ALL_FLOWS + ("total",))}
    return sorted(agg.values(), key=lambda a: (a["month"], flow_order.get(a["flow"], 99)))


def logged_freed(data_dir: Path = af.DATA_DIR, logs_dir: Path = fp.LOGS) -> tuple[dict[tuple[str, str], int], list[str]]:
    """What earlier applies freed, from the tools' own logs: {(month, flow): bytes}, plus lines for flow records
    without per-run bytes (written before 24 Nov 2026; never split by guess). All-fields counts the DuckDB file
    (``bytes_before - bytes_after``), not ``parquet/`` or ``runs/``."""
    out: dict[tuple[str, str], int] = {}
    lumps: list[str] = []
    for path, flow_key in ((data_dir / af.PRUNE_LOG_NAME, None), (logs_dir / fp.LOG_NAME, "flow")):
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if flow_key is None:
                if rec.get("status") != "pruned" or not rec.get("day"):
                    continue
                key = (_month(_af_date(rec["day"])), "allfields")
                out[key] = out.get(key, 0) + int(rec.get("bytes_before") or 0) - int(rec.get("bytes_after") or 0)
            elif rec.get("per_run"):
                for item in rec["per_run"].values():
                    key = (_month(date.fromisoformat(item["day"])), rec["flow"])
                    out[key] = out.get(key, 0) + int(item.get("bytes") or 0)
            elif rec.get("bytes_dropped"):
                lumps.append(f"{rec['flow']} {rec.get('at_utc', '')}: {_gb(rec['bytes_dropped'])} GB over "
                             f"{len(rec.get('dropped') or [])} runs (no per-day bytes in this record)")
    return out, lumps


# ---------------------------------------------------------------- report


def _write_csv(path: Path, rows: Sequence[dict[str, Any]], fields: Sequence[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(fields), extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


PASTE_FILE = ROOT / "src" / "research_prompt" / "agent_copy_paste.txt"
PASTE_HEADER = "--- STORAGE PRUNE"


def paste_block(months: Sequence[str], flows: Sequence[str], paste_file: Path = PASTE_FILE) -> str:
    """The STORAGE PRUNE block from agent_copy_paste.txt (one copy of the wording) with the months and flows filled."""
    try:
        text = paste_file.read_text(encoding="utf-8")
        body = text[text.index(PASTE_HEADER):]
        nxt = body.find("\n--- ", 1)
        body = (body if nxt < 0 else body[:nxt]).rstrip()
    except (OSError, ValueError):
        body = (f"{PASTE_HEADER} ---\nRun python src/run_storage_prune.py, read report.md, apply month by month only "
                "on the user's word.")
    filled = ",".join(months) if months else "all"
    if tuple(flows) != DEFAULT_FLOWS:
        filled += f"   (--flows {','.join(flows)})"
    return "\n".join(f"Months: {filled}" if ln.startswith("Months:") else ln for ln in body.splitlines())


def render_report(out_dir: Path, months_tbl: Sequence[dict[str, Any]], day_rows: Sequence[dict[str, Any]],
                  meta: dict[str, Any]) -> str:
    lines = [f"# Storage prune {meta['mode']} ({meta['at_utc']} UTC)", "",
             f"Rules: max {meta['keep']} runs per day plus each day's first and last run (all-fields: max {meta['max_full']} full); "
             f"open hours first: {'yes' if meta['prefer_open'] else 'no'}. Flows: {', '.join(meta['flows'])}.",
             "All-fields freed bytes are scaled per run (`estimate_day`); the flows are exact. GB = 1e9 bytes.", "",
             "## Per month", "",
             "| month | " + " | ".join(f"{f} now / freed GB" for f in meta["flows"])
             + " | total now GB | total freed GB | days over | runs dropped | open-order swaps "
               "| kept runs (open hours) | already freed GB (logged) |",
             "|---|" + "---|" * (len(meta["flows"]) + 7)]
    by = {(r["month"], r["flow"]): r for r in months_tbl}
    for month in sorted({r["month"] for r in months_tbl}):
        cells = []
        for f in meta["flows"]:
            r = by.get((month, f))
            cells.append(f"{_gb(r['bytes_now'])} / {_gb(r['freed'])}" if r else "-")
        t = by[(month, "total")]
        lines.append(f"| {month} | " + " | ".join(cells) + f" | {_gb(t['bytes_now'])} | {_gb(t['freed'])} | "
                     f"{t['days_over']} | {t['runs_drop']} | {t['changed_by_open']} | "
                     f"{t['runs'] - t['runs_drop']} ({t['open_kept']}) | {_gb(t['freed_before'])} |")
    tot_now = sum(r["bytes_now"] for r in months_tbl if r["flow"] == "total")
    tot_freed = sum(r["freed"] for r in months_tbl if r["flow"] == "total")
    tot_before = sum(r["freed_before"] for r in months_tbl if r["flow"] == "total")
    lines += ["", f"All months: {_gb(tot_now)} GB on disk, {_gb(tot_freed)} GB to free; {_gb(tot_before)} GB already "
              "freed by logged applies (all-fields: the DuckDB file only).", ""]
    lines += [f"- {x}" for x in meta.get("logged_lumps") or []] + ([""] if meta.get("logged_lumps") else [])
    skipped = [r for r in day_rows if r["skipped"] and r["drop"] == 0 and r["runs"] > meta["keep"]]
    if skipped:
        lines += ["## Skipped days (over the rule, left alone)", ""]
        lines += [f"- {r['day']} {r['flow']}: {r['skipped']}" for r in skipped] + [""]
    if meta.get("unreadable"):
        lines += ["## Unreadable run folders (left alone)", ""]
        lines += [f"- {flow}: {', '.join(names)}" for flow, names in meta["unreadable"].items() if names] + [""]
    todo = [m for m in sorted({r["month"] for r in months_tbl}) if by[(m, "total")]["runs_drop"] > 0]
    lines += ["## Run it", ""]
    if todo:
        lines += ["Yourself, oldest month first (each month: prune, validate, drop that month's backups):", "", "```"]
        lines += [f"python src/run_storage_prune.py --months {m} --apply" for m in todo] + ["```", ""]
    else:
        lines += ["Nothing to prune in these months under these rules.", ""]
    lines += ["Or paste to the agent:", "", "```", paste_block(meta.get("months_asked") or [], meta["flows"]), "```", ""]
    lines += [f"Tables: `{out_dir / 'months.csv'}`, `{out_dir / 'days.csv'}` (per day: kept runs and why)."]
    text = "\n".join(lines) + "\n"
    (out_dir / "report.md").write_text(text, encoding="utf-8")
    return text


# ---------------------------------------------------------------- estimate / apply


def estimate(months: set[str] | None, flows: Sequence[str], *, keep: int = af.DEFAULT_KEEP,
             max_full: int = af.DEFAULT_MAX_FULL, prefer_open: bool = True, data_dir: Path = af.DATA_DIR,
             roots: dict[str, Path] | None = None) -> tuple[list[dict], list[dict], dict]:
    roots = roots or fp.default_roots()
    day_rows: list[dict[str, Any]] = []
    unreadable: dict[str, list[str]] = {}
    if "allfields" in flows:
        day_rows += allfields_days(months, keep=keep, max_full=max_full, prefer_open=prefer_open, data_dir=data_dir)
    for flow in flows:
        if flow == "allfields":
            continue
        rows, bad = flow_days(flow, months, keep=keep, prefer_open=prefer_open, root=roots[flow])
        day_rows += rows
        unreadable[flow] = bad
    return day_rows, month_rows(day_rows), unreadable


def _apply_month(month: str, day_rows: Sequence[dict[str, Any]], flows: Sequence[str], *, keep: int, max_full: int,
                 prefer_open: bool, keep_backups: bool, data_dir: Path, roots: dict[str, Path],
                 logs_dir: Path) -> dict[str, Any]:
    """Prune one month with temporary backups; delete them when every check passed."""
    out: dict[str, Any] = {"month": month, "failed": [], "freed": 0, "backups_left": []}
    af_days = [datetime.fromisoformat(r["day"]).strftime("%d_%m_%Y") for r in day_rows
               if r["flow"] == "allfields" and r["month"] == month and r["drop"] > 0]
    if "allfields" in flows and af_days:
        res = af.prune_all_fields_day_runs(keep, True, days=af_days, max_full=max_full, keep_backup=True,
                                           prefer_open=prefer_open, data_dir=data_dir)
        bad = [f for r in res for f in (r.get("failed") or [])]
        out["failed"] += [{"flow": "allfields", **f} for f in bad]
        for r in res:
            if r.get("status") == "pruned":
                out["freed"] += int(r.get("bytes_before") or 0) - int(r.get("bytes_after") or 0)
        baks = [data_dir / d / f"tradingview_all_fields_{d}.duckdb.prune.bak" for d in af_days]
        if bad or keep_backups:
            out["backups_left"] += [str(b) for b in baks if b.exists()]
        else:
            for b in baks:
                if b.exists():
                    b.unlink()
        if bad:
            return out
    days = {date.fromisoformat(r["day"]) for r in day_rows if r["month"] == month and r["flow"] != "allfields"}
    for flow in flows:
        if flow == "allfields" or not any(r["flow"] == flow and r["month"] == month and r["drop"] for r in day_rows):
            continue
        rep = fp.prune_flow_runs(keep, True, flows=[flow], roots=roots, logs_dir=logs_dir, keep_backup=True,
                                 prefer_open=prefer_open, days={d for d in days if _month(d) == month})
        s = rep["flows"][flow]
        out["freed"] += s["bytes_dropped"]
        backup = s.get("backup")
        if s.get("failed") or keep_backups:
            out["failed"] += [{"flow": flow, **f} for f in (s.get("failed") or [])]
            if backup:
                out["backups_left"].append(backup)
        elif backup and Path(backup).is_dir():
            shutil.rmtree(backup)
            parent = Path(backup).parent
            if parent.name == fp.BACKUP_DIR_NAME and parent.is_dir() and not any(parent.iterdir()):
                parent.rmdir()
        if s.get("failed"):
            return out
    return out


def run(months: set[str] | None, flows: Sequence[str], *, apply: bool = False, keep: int = af.DEFAULT_KEEP,
        max_full: int = af.DEFAULT_MAX_FULL, prefer_open: bool = True, keep_backups: bool = False,
        out_root: Path = OUT_ROOT, data_dir: Path = af.DATA_DIR, roots: dict[str, Path] | None = None,
        logs_dir: Path = fp.LOGS) -> dict[str, Any]:
    roots = roots or fp.default_roots()
    stamp = datetime.now(timezone.utc)
    out_dir = out_root / f"{stamp:%Y%m%d_%H%M%S}_{'apply' if apply else 'estimate'}"
    out_dir.mkdir(parents=True, exist_ok=True)
    day_rows, months_tbl, unreadable = estimate(months, flows, keep=keep, max_full=max_full, prefer_open=prefer_open,
                                                data_dir=data_dir, roots=roots)
    applied: list[dict[str, Any]] = []
    if apply:
        for month in sorted({r["month"] for r in months_tbl if r["flow"] == "total" and r["runs_drop"] > 0}):
            print(f"== {month}", flush=True)
            result = _apply_month(month, day_rows, flows, keep=keep, max_full=max_full, prefer_open=prefer_open,
                                  keep_backups=keep_backups, data_dir=data_dir, roots=roots, logs_dir=logs_dir)
            applied.append(result)
            print(f"   {month}: freed {_gb(result['freed'])} GB, {len(result['failed'])} failed check(s), "
                  f"backups left: {len(result['backups_left'])}", flush=True)
            if result["failed"]:
                print(f"stopped at {month}: a check failed; backup(s) kept: {result['backups_left']}")
                break
    logged, lumps = logged_freed(data_dir, logs_dir)  # after the apply, so this run's records count
    for r in months_tbl:
        r["freed_before"] = (sum(v for (m, f), v in logged.items() if m == r["month"] and f in flows)
                             if r["flow"] == "total" else logged.get((r["month"], r["flow"]), 0))
    meta = {"mode": "apply" if apply else "estimate", "at_utc": f"{stamp:%Y-%m-%d %H:%M}", "keep": keep,
            "max_full": max_full, "prefer_open": prefer_open, "flows": list(flows), "unreadable": unreadable,
            "months_asked": sorted(months) if months else [],
            "logged_lumps": [x for x in lumps if x.split(" ", 1)[0] in flows], "applied": applied}
    _write_csv(out_dir / "days.csv", day_rows, DAY_FIELDS)
    _write_csv(out_dir / "months.csv", months_tbl, MONTH_FIELDS)
    text = render_report(out_dir, months_tbl, day_rows, meta)
    (out_dir / "report.json").write_text(json.dumps({**meta, "months": months_tbl}, indent=1, default=str),
                                         encoding="utf-8")
    print(text.split("## Run it")[0].rstrip())
    print(f"\nreport: {out_dir / 'report.md'}")
    return {"out_dir": str(out_dir), "months": months_tbl, "applied": applied}


def _months_arg(a: argparse.Namespace) -> set[str] | None:
    if a.months:
        return {m.strip() for m in a.months.split(",") if m.strip()}
    if a.from_month or a.to_month:
        lo, hi = a.from_month or "0000-00", a.to_month or "9999-99"
        found = {_month(_af_date(p.parent.name)) for p in af.day_files()}
        for flow, root in fp.default_roots().items():
            runs, _ = fp.discover_runs(flow, root, sizes=False)
            found |= {_month(r.day) for r in runs}
        return {m for m in found if lo <= m <= hi}
    return None


def run_storage_prune_local_main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--months", default="", help="comma list of YYYY-MM (default: every month on disk)")
    ap.add_argument("--from", dest="from_month", default="", help="first month YYYY-MM")
    ap.add_argument("--to", dest="to_month", default="", help="last month YYYY-MM")
    ap.add_argument("--flows", default=",".join(DEFAULT_FLOWS),
                    help="comma list of allfields,edge,mtp,finproj,packs (default: all but packs, which runs only when named)")
    ap.add_argument("--keep", type=int, default=af.DEFAULT_KEEP, help="runs to keep per day (default 3)")
    ap.add_argument("--max-full", type=int, default=af.DEFAULT_MAX_FULL, help="all-fields full runs per day (default 2)")
    ap.add_argument("--no-prefer-open", action="store_true", help="do not put US open-hours runs first in the free slots")
    ap.add_argument("--apply", action="store_true", help="prune month by month (default: estimate only)")
    ap.add_argument("--keep-backups", action="store_true", help="leave the backups after a month validates")
    a = ap.parse_args(argv)
    flows = [f.strip() for f in a.flows.split(",") if f.strip()]
    unknown = [f for f in flows if f not in ALL_FLOWS]
    if unknown or a.keep < 1 or a.max_full < 1:
        ap.error(f"flows must be in {ALL_FLOWS}; --keep and --max-full at least 1 (got {unknown or ''})")
    res = run(_months_arg(a), flows, apply=a.apply, keep=a.keep, max_full=a.max_full,
              prefer_open=not a.no_prefer_open, keep_backups=a.keep_backups)
    return 1 if any(m["failed"] for m in res["applied"]) else 0


if __name__ == "__main__":
    raise SystemExit(run_storage_prune_local_main())
