"""Field substitutes: a dead TradingView column read through the live columns that stand in for it.

Recipe ``config/generic_utils/field_substitutes.json``: ``substitutes.<dead field>.columns`` is an ordered list of
live columns. The original always comes first, so a substitute fills a value only where the original is empty, and a
field TradingView revives takes over again without a change here. Three ways to read through the map:

- ``substitute_columns``: what a scan request needs added so the substitutes arrive with the fields it already asks for;
- ``fill_rows``: scan rows (dicts) filled in place, with the count of rows each substitute filled;
- ``coalesce_sql``: ``COALESCE(TRY_CAST(original), TRY_CAST(substitute) ...)`` over the columns a table really has.

No unit conversion and no cutoff: a pair goes into the recipe only when both read the same quantity in the same unit.
``tv_scan_cli.py field-discovery`` re-checks every pair (listed by TradingView, filled on its probe).
"""

from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Mapping, MutableMapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RECIPE = REPO_ROOT / "config" / "generic_utils" / "field_substitutes.json"


@lru_cache(maxsize=4)
def _load(path: str) -> dict[str, tuple[str, ...]]:
    p = Path(path)
    if not p.is_file():
        return {}
    raw = json.loads(p.read_text(encoding="utf-8")).get("substitutes") or {}
    return {str(k): tuple(str(c) for c in (v.get("columns") if isinstance(v, Mapping) else v) or []) for k, v in raw.items()}


def load_substitutes(path: str | Path | None = None) -> dict[str, tuple[str, ...]]:
    """``{dead field: (substitute, ...)}`` in reading order."""
    return dict(_load(str(Path(path or DEFAULT_RECIPE))))


def chain(field: str, subs: Mapping[str, Sequence[str]] | None = None) -> list[str]:
    """The original followed by its substitutes (just the original when it has none)."""
    m = load_substitutes() if subs is None else subs
    return [field, *[c for c in m.get(field, ()) if c != field]]


def substitute_columns(fields: Iterable[str], subs: Mapping[str, Sequence[str]] | None = None) -> list[str]:
    """Substitutes of ``fields`` that ``fields`` does not already hold, in first-seen order."""
    m = load_substitutes() if subs is None else subs
    have = list(dict.fromkeys(fields))
    seen = set(have)
    out: list[str] = []
    for f in have:
        for c in m.get(f, ()):
            if c not in seen:
                seen.add(c)
                out.append(c)
    return out


def _empty(v: Any) -> bool:
    if v is None:
        return True
    if isinstance(v, float):
        return math.isnan(v)
    if isinstance(v, str):
        return not v.strip()
    return False


def fill_rows(rows: Iterable[MutableMapping[str, Any]], subs: Mapping[str, Sequence[str]] | None = None) -> dict[str, int]:
    """Fill each dead field from its first non-empty substitute, in place, where the row's own value is empty.

    Returns ``{"<dead> <- <substitute>": rows filled}``; a pair that filled nothing is left out.
    """
    m = load_substitutes() if subs is None else subs
    counts: dict[str, int] = {}
    if not m:
        return counts
    for row in rows:
        for dead, cols in m.items():
            if not _empty(row.get(dead)):
                continue
            for c in cols:
                v = row.get(c)
                if not _empty(v):
                    row[dead] = v
                    key = f"{dead} <- {c}"
                    counts[key] = counts.get(key, 0) + 1
                    break
    return counts


def _qi(name: str) -> str:
    return '"' + str(name).replace('"', '""') + '"'


def coalesce_sql(field: str, present: Iterable[str], *, cast: str | None = "DOUBLE", prefix: str = "",
                 subs: Mapping[str, Sequence[str]] | None = None) -> str:
    """SQL for the field read through its substitutes, over the columns in ``present`` only.

    ``prefix`` is a table alias with its dot (``"r."``); ``cast=None`` keeps the raw type. ``NULL`` when no column of the
    chain is present.
    """
    have = set(present)
    cols = [c for c in chain(field, subs) if c in have]
    if not cols:
        return f"CAST(NULL AS {cast})" if cast else "NULL"
    parts = [f"TRY_CAST({prefix}{_qi(c)} AS {cast})" if cast else f"{prefix}{_qi(c)}" for c in cols]
    return parts[0] if len(parts) == 1 else f"COALESCE({', '.join(parts)})"


def describe(counts: Mapping[str, int]) -> str:
    """One line for a log: ``field substitutes: a <- b 120, c <- d 40`` (empty string when nothing was filled)."""
    if not counts:
        return ""
    return "field substitutes: " + ", ".join(f"{k} {v:,}" for k, v in sorted(counts.items()))
