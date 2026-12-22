"""Pack digest: one compact read of the day's suite highlights for an agent run.

For each suite folder in the pack that has a ``highlights.log`` (recipe order first, then any other suite), the digest
keeps the first ``head`` lines, every later line that names a Book id or a named id (up to ``id_lines``), and later lines
that match the suite's ``keep`` patterns (up to ``keep_lines``), in file order; each kept line is cut at ``width``
characters. A footer per suite says how many lines and bytes were left out and the file's age against the pack, so a
suite that did not re-run shows up. Extra text files (an UPDATE run's ``update.md``) can be put first.

It does not rank, score or filter by value and it changes no number: it only chooses which lines are printed, by
position, by id and by pattern. The full highlights stay in each suite folder. Recipe:
``config/generic_utils/pack_digest.json`` (order, per-suite head / caps / patterns, width, the default for other suites).
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RECIPE = REPO_ROOT / "config" / "generic_utils" / "pack_digest.json"


def load_recipe(path: str | Path | None = None) -> dict[str, Any]:
    return json.loads(Path(path or DEFAULT_RECIPE).read_text(encoding="utf-8"))


def book_ids(pack_dir: str | Path) -> list[str]:
    """Book ids (EXCHANGE:TICKER) from the pack JSON, in Book order."""
    path = Path(pack_dir) / "briefing_pack.json"
    if not path.exists():
        return []
    pack = json.loads(path.read_text(encoding="utf-8"))
    out: list[str] = []
    for row in pack.get("book") or []:
        sym = str((row or {}).get("symbol") or "").strip()
        if sym and sym not in out:
            out.append(sym)
    return out


def id_pattern(ids: Sequence[str]) -> re.Pattern[str] | None:
    """One regex that finds any of the ids as a whole token (NASDAQ:MU does not match NASDAQ:MUX)."""
    ids = [i for i in ids if i]
    if not ids:
        return None
    alt = "|".join(re.escape(i) for i in sorted(set(ids), key=len, reverse=True))
    return re.compile(rf"(?<![A-Za-z0-9_:.])(?:{alt})(?![A-Za-z0-9_.])")


def cut(line: str, width: int) -> str:
    line = line.rstrip("\n")
    if width <= 0 or len(line) <= width:
        return line
    return line[:width] + f" ...[+{len(line) - width}]"


def digest_lines(lines: Sequence[str], *, head: int, id_re: re.Pattern[str] | None, id_lines: int,
                 keep: Sequence[str] = (), keep_lines: int = 0, width: int = 240) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Kept lines (file order) with why = head / id / keep, and the counts."""
    keep_re = [re.compile(p) for p in keep or []]
    kept: list[dict[str, Any]] = []
    n_id = n_keep = 0
    for i, raw in enumerate(lines):
        text = raw.rstrip("\n")
        why = None
        if i < head:
            why = "head"
        elif id_re is not None and n_id < id_lines and id_re.search(text):
            why, n_id = "id", n_id + 1
        elif keep_re and n_keep < keep_lines and any(r.search(text) for r in keep_re):
            why, n_keep = "keep", n_keep + 1
        if why is None or (why == "head" and not text.strip() and i == len(lines) - 1):
            continue
        kept.append({"n": i + 1, "why": why, "text": cut(text, width)})
    bytes_total = sum(len(x.encode("utf-8")) for x in lines)
    bytes_kept = sum(len(k["text"].encode("utf-8")) + 1 for k in kept)
    return kept, {"lines_total": len(lines), "lines_kept": len(kept), "bytes_total": bytes_total, "bytes_kept": bytes_kept,
                  "id_kept": n_id, "keep_kept": n_keep}


def _age_hours(path: Path, ref: datetime | None) -> float | None:
    if ref is None:
        return None
    mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    return round((ref - mtime).total_seconds() / 3600.0, 1)


def build_digest(pack_dir: str | Path, recipe: Mapping[str, Any] | None = None, *, ids: Sequence[str] = (),
                 extra_files: Sequence[str] = ()) -> dict[str, Any]:
    recipe = dict(recipe or load_recipe())
    pack = Path(pack_dir)
    width = int(recipe.get("width", 240))
    default = dict(recipe.get("default") or {})
    order = [dict(s) for s in recipe.get("suites") or []]
    listed = {s["name"] for s in order}
    skip = set(recipe.get("skip") or [])
    if recipe.get("other_suites", True):
        for hl in sorted(pack.glob("*/highlights.log")):
            name = hl.parent.name
            if name not in listed and name not in skip:
                order.append({"name": name})
    book = book_ids(pack)
    named = [i for i in ids if i and i not in book]
    id_re = id_pattern(book + named)
    pack_json = pack / "briefing_pack.json"
    ref = datetime.fromtimestamp(pack_json.stat().st_mtime, tz=timezone.utc) if pack_json.exists() else None
    suites: list[dict[str, Any]] = []
    lines: list[dict[str, Any]] = []
    for path in extra_files or []:
        p = Path(str(path).split("::")[0])
        head = int(str(path).split("::")[1]) if "::" in str(path) else int(recipe.get("extra_head", 80))
        if not p.exists():
            suites.append({"suite": p.as_posix(), "missing": True})
            continue
        text = p.read_text(encoding="utf-8").splitlines(True)
        kept, cnt = digest_lines(text, head=head, id_re=None, id_lines=0, width=width)
        suites.append({"suite": p.as_posix(), "kind": "extra", **cnt, "age_h": _age_hours(p, ref)})
        lines += [{"suite": p.as_posix(), **k} for k in kept]
    for s in order:
        name = s["name"]
        if name in skip:
            continue
        hl = pack / name / "highlights.log"
        if not hl.exists():
            if s.get("required"):
                suites.append({"suite": name, "missing": True})
            continue
        cfg = {**default, **s}
        text = hl.read_text(encoding="utf-8").splitlines(True)
        kept, cnt = digest_lines(text, head=int(cfg.get("head", 6)), id_re=id_re, id_lines=int(cfg.get("id_lines", 12)),
                                 keep=cfg.get("keep") or [], keep_lines=int(cfg.get("keep_lines", 8)), width=int(cfg.get("width", width)))
        suites.append({"suite": name, "kind": "suite", **cnt, "age_h": _age_hours(hl, ref)})
        lines += [{"suite": name, **k} for k in kept]
    spec = {"pack": pack.as_posix(), "book_ids": book, "named_ids": named, "width": width,
            "suites": sum(1 for s in suites if s.get("kind") == "suite"),
            "bytes_total": sum(s.get("bytes_total", 0) for s in suites), "bytes_kept": sum(s.get("bytes_kept", 0) for s in suites),
            "built_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")}
    return {"spec": spec, "suites": suites, "lines": lines}


def digest_text(payload: Mapping[str, Any]) -> str:
    spec = payload["spec"]
    out = [f"# Pack digest {Path(spec['pack']).name} (built {spec['built_utc']} UTC)",
           f"{spec['suites']} suites; kept {spec['bytes_kept'] / 1024:.1f} of {spec['bytes_total'] / 1024:.1f} KB. "
           f"Lines: the head of each highlights.log, every line naming a Book id ({len(spec['book_ids'])}) or a named id "
           f"({', '.join(spec['named_ids']) or 'none'}), recipe patterns; cut at {spec['width']} chars. The full files stay in each suite folder.",
           ""]
    by_suite: dict[str, list[Mapping[str, Any]]] = {}
    for ln in payload["lines"]:
        by_suite.setdefault(ln["suite"], []).append(ln)
    for s in payload["suites"]:
        name = s["suite"]
        if s.get("missing"):
            out.append(f"## {name}: missing")
            out.append("")
            continue
        age = s.get("age_h")
        age_txt = ""
        if age is not None and age > 0.05:
            age_txt = f", written {age:.1f} h before the pack"
        elif age is not None and age < -0.05:
            age_txt = f", re-run {-age:.1f} h after the pack"
        out.append(f"## {name} ({s['lines_kept']} of {s['lines_total']} lines{age_txt})")
        prev = 0
        for ln in by_suite.get(name, []):
            if prev and ln["n"] > prev + 1:
                out.append(f"  ... ({ln['n'] - prev - 1} lines)")
            out.append(ln["text"])
            prev = ln["n"]
        if s["lines_total"] > prev:
            where = name if s.get("kind") == "extra" else f"{name}/highlights.log"
            out.append(f"  ... ({s['lines_total'] - prev} more lines: {where})")
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def write_digest(payload: Mapping[str, Any], out_dir: str | Path) -> dict[str, Any]:
    from generic_utils.run_export import write_run_export

    spec = payload["spec"]
    notes = ["digest.md = the kept lines per suite (head / Book or named id / recipe pattern), in file order, cut at the recipe width; "
             "suites = per suite lines and bytes total vs kept and the file's age against the pack JSON (a positive age = written before the pack).",
             "No ranking, no score, no filter by value: the full highlights.log files are unchanged."]
    exported = write_run_export(out_dir, tool="generic_utils.pack_digest",
                                tables={"suites": [dict(s) for s in payload["suites"]],
                                        "lines": [dict(x) for x in payload["lines"]]},
                                sources={"pack": spec["pack"]}, notes=notes, extra={"spec": spec},
                                duckdb_name="pack_digest.duckdb", write_csv=False)
    md = Path(out_dir) / "digest.md"
    md.write_text(digest_text(payload), encoding="utf-8")
    exported["digest"] = md.as_posix()
    return exported


def pack_digest_local_main() -> None:
    from generic_utils.brief_history import latest_pack_dir

    pack = latest_pack_dir(REPO_ROOT / "logs" / "tradingview_analysis" / "operator_briefing" / "runs")
    if pack is None:
        raise SystemExit("no briefing pack")
    print(write_digest(build_digest(pack), pack / "digest"))


if __name__ == "__main__":
    pack_digest_local_main()
