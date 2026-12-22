"""Same-day reuse of a history-only suite's output folder.

A suite whose tables are built from the panel store's completed days (every stored day before the newest one) can
copy the folder an earlier pack wrote when its history key matches. The key holds the store's completed days with the
run each was ingested from, the store's derived-recipe key (``panel_store.derived_recipe_key``: a changed feature
expression changes it), and the caller's own parts (its arguments, recipe files, module sources). A new day, a newer
run of a completed day, a recipe or code change misses, and the suite runs as before.

What the reuse leaves out is the newest day's moving row: an intraday scan replaces it, which moves the labels that end
on it (yesterday's 1-day return) and adds prints that react on it. Measured on 18 Dec 2026 for the signal lab
(13:03 vs 14:51 UTC packs): feature IC moved by at most 0.0022 (1d) and 0.0004 (7d+), t by at most 0.21, no verdict
changed, 2 of 6,807 print events were new. Intraday readers (sentiment, intraday, intraday_lab, movers, premarket,
board, focus_book ...) never take the flag.

No ranking, no cutoff, no decision: a lookup and a copy.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

KEY_FILE = "reuse_key.json"


def file_digest(paths: Sequence[str | Path]) -> str:
    """Hash of the named files' bytes (a missing file hashes as its name only)."""
    h = hashlib.sha256()
    for p in paths:
        path = Path(p)
        h.update(str(path.name).encode("utf-8"))
        if path.exists():
            h.update(path.read_bytes())
    return h.hexdigest()[:16]


def store_history(store: str | Path) -> dict[str, Any]:
    """The store's completed days (before its newest day) with their runs, and the derived-recipe key it was built
    with. Read-only."""
    import duckdb

    con = duckdb.connect(str(store), read_only=True)
    try:
        newest = con.execute("SELECT max(as_of) FROM ingest_log").fetchone()[0]
        rows = con.execute("SELECT as_of, run_id FROM ingest_log WHERE as_of < ? ORDER BY as_of", [newest]).fetchall()
        tables = {r[0] for r in con.execute("SELECT table_name FROM information_schema.tables").fetchall()}
        derived = (con.execute("SELECT recipe_key FROM derived_meta ORDER BY built_at DESC LIMIT 1").fetchone()
                   if "derived_meta" in tables else None)
    finally:
        con.close()
    digest = hashlib.sha256(json.dumps([[str(a), str(r)] for a, r in rows]).encode("utf-8")).hexdigest()[:16]
    return {"newest_day": str(newest) if newest else None, "completed_days": len(rows), "completed_digest": digest,
            "derived_key": derived[0] if derived else None}


def history_key(store: str | Path, parts: Mapping[str, Any]) -> tuple[str, dict[str, Any]]:
    """(key, what it was built from). ``parts``: the caller's arguments, recipe and code digests."""
    hist = store_history(store)
    basis = {"store": {k: hist[k] for k in ("completed_days", "completed_digest", "derived_key")}, "parts": dict(parts)}
    key = hashlib.sha256(json.dumps(basis, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:20]
    return key, dict(basis, newest_day=hist["newest_day"])


def find_reusable(out_dir: str | Path, key: str, *, look_back: int = 12) -> Path | None:
    """The newest sibling folder with the same name under another pack (``<runs>/<pack>/<name>``) whose key file
    holds ``key``; None when there is none. Looks at the ``look_back`` newest packs."""
    out = Path(out_dir).resolve()
    runs, name = out.parent.parent, out.name
    if not runs.exists():
        return None
    packs = sorted((p for p in runs.iterdir() if p.is_dir() and p.name.startswith("briefing_pack_") and p != out.parent),
                   key=lambda p: p.name, reverse=True)[:look_back]
    for pack in packs:
        candidate = pack / name
        key_file = candidate / KEY_FILE
        if not key_file.exists():
            continue
        try:
            stored = json.loads(key_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if stored.get("key") == key and not stored.get("reused_from"):
            return candidate
    return None


def copy_reused(src: str | Path, out_dir: str | Path, key: str, basis: Mapping[str, Any]) -> dict[str, Any]:
    """Copy ``src`` into ``out_dir`` and write the key file with where it came from."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    n = 0
    for item in Path(src).iterdir():
        if item.name == KEY_FILE:
            continue
        target = out / item.name
        if item.is_dir():
            shutil.copytree(item, target, dirs_exist_ok=True)
        else:
            shutil.copy2(item, target)
        n += 1
    write_key(out, key, basis, reused_from=Path(src).as_posix())
    return {"reused_from": Path(src).as_posix(), "items": n, "out_dir": out.as_posix()}


def write_key(out_dir: str | Path, key: str, basis: Mapping[str, Any], *, reused_from: str | None = None) -> None:
    payload = {"key": key, "basis": dict(basis), "written_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    if reused_from:
        payload["reused_from"] = reused_from
    Path(out_dir, KEY_FILE).write_text(json.dumps(payload, indent=1, default=str), encoding="utf-8")
