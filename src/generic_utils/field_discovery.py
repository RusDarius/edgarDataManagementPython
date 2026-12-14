"""Field discovery: which TradingView scanner fields exist, which return data, and on which kinds of company.

Three reads (recipe ``config/generic_utils/field_discovery.json``):

1. **The list.** TradingView's own field list (``<market>/metainfo``: name and type) for each market in the recipe. It is
   authoritative for names (a rename shows up as one name leaving and one arriving against the previous run's list), but a
   listed field can still be empty everywhere: listing is not filling.
2. **The probe.** The largest names of each group (stocks: per industry on the US floor and per sector abroad; ETFs: per
   focus) are requested with every listed and catalogued field, in chunks. Per field: the share of probe rows filled, the
   groups it fills in (a bank-only or a non-US-only field shows a narrow group list), the share that is numeric, an example.
3. **The history.** Each field's fill on the US floor in the newest full-catalog day file (``data_health.full_run_fills``,
   computed once per run).

Status per field and kind (stock / etf): LIVE (listed and filled on the probe); NEW_LIVE / NEW_EMPTY (listed, not in the
catalog CSV); WENT_DEAD (empty on the probe although the newest full run's floor fill predicts at least
``dead_expected_hits`` probe hits); RARE (empty on the probe, filled on the full run but too thinly to expect a hit);
SESSION (a pre / post-market field probed outside its session: not judged); OTHER_KIND (empty for this kind, filled for
another: an ETF field in the stock catalog); DEAD (listed, catalogued, empty on the probe and on the full run); UNLISTED_LIVE (catalogued, not listed, returns data: a virtual column such as
``Value.Traded``); GONE (catalogued, not listed, empty). Plus a check of every pair in ``field_substitutes.json`` and, for
each DEAD / GONE field that a profile, the panel store or a config reads, the live fields with the closest names.

Changes nothing unless ``augment`` is asked: NEW_LIVE fields are then appended to the kind's catalog CSV after a dated
backup. Nothing is removed: a dead field stays requested so data-health sees a revival. No ranking, no cutoff: the
groups' ``per_group`` and ``range`` are sample sizes.
"""

from __future__ import annotations

import csv
import json
import math
import re
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RECIPE = REPO_ROOT / "config" / "generic_utils" / "field_discovery.json"
DEFAULT_OUT = REPO_ROOT / "logs" / "tradingview_analysis" / "field_discovery"
CATALOG_COLUMNS = ("Name", "Display name", "Type", "explanation", "model_use")
Fetch = Callable[[str, str, Mapping[str, Any] | None], Mapping[str, Any]]
STATUSES = ("LIVE", "NEW_LIVE", "NEW_EMPTY", "RARE", "SESSION", "OTHER_KIND", "WENT_DEAD", "DEAD", "UNLISTED_LIVE", "GONE")
# TradingView types shown first in the NEW_LIVE list (fundamentals before indicator flags)
_TYPE_ORDER = {"fundamental_price": 0, "percent": 1, "price": 2, "time": 3, "text": 4, "number": 5}


def load_recipe(path: str | Path | None = None) -> dict[str, Any]:
    return json.loads(Path(path or DEFAULT_RECIPE).read_text(encoding="utf-8"))


def _abs(path: str | Path) -> Path:
    p = Path(path)
    return p if p.is_absolute() else REPO_ROOT / p


def http_fetch(recipe: Mapping[str, Any]) -> Fetch:
    """``fetch(method, url, payload)`` over ``requests`` with the recipe's user agent, timeout and pause."""
    import requests

    headers = {"User-Agent": str(recipe.get("user_agent") or "Mozilla/5.0"), "Accept": "application/json",
               "Content-Type": "text/plain;charset=UTF-8"}
    timeout, pause = float(recipe.get("timeout_seconds", 60)), float(recipe.get("pause_seconds", 0.4))
    session = requests.Session()

    def fetch(method: str, url: str, payload: Mapping[str, Any] | None = None) -> Mapping[str, Any]:
        for attempt in range(3):
            try:
                if method == "GET":
                    r = session.get(url, headers=headers, timeout=timeout)
                else:
                    r = session.post(url, headers=headers, data=json.dumps(payload or {}), timeout=timeout)
                r.raise_for_status()
                time.sleep(pause)
                return r.json()
            except Exception:  # noqa: BLE001 - retried, then raised
                if attempt == 2:
                    raise
                time.sleep(pause * 4 * (attempt + 1))
        return {}

    return fetch


# --- 1. the list -----------------------------------------------------------------------------------------


def fetch_listed(recipe: Mapping[str, Any], fetch: Fetch) -> dict[str, dict[str, Any]]:
    """``{field: {"type", "markets": [...]}}`` over the recipe's metainfo markets."""
    out: dict[str, dict[str, Any]] = {}
    for market in recipe.get("metainfo_markets") or ["america"]:
        url = str(recipe.get("metainfo_url") or "https://scanner.tradingview.com/{market}/metainfo").format(market=market)
        for f in fetch("POST", url, {}).get("fields") or []:   # global/metainfo answers POST only
            name = str(f.get("n") or "")
            if not name:
                continue
            rec = out.setdefault(name, {"type": f.get("t"), "markets": []})
            rec["markets"].append(market)
    return out


def read_catalog(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        return [dict(r) for r in csv.DictReader(fh)]


# --- 2. the probe ----------------------------------------------------------------------------------------


def _markets(group: Mapping[str, Any]) -> list[str]:
    if group.get("markets"):
        return list(group["markets"])
    if group.get("markets_from") == "TRADING_VIEW_ALL_MARKETS_ARRAY":
        from constants.trading_view_constants import TRADING_VIEW_ALL_MARKETS_ARRAY

        skip = set(group.get("exclude_markets") or [])
        return [m for m in TRADING_VIEW_ALL_MARKETS_ARRAY if m not in skip]
    return ["america"]


def probe_names(group: Mapping[str, Any], fetch: Fetch) -> list[dict[str, Any]]:
    """The ``per_group`` largest names (by ``sort_by``) of every ``group_by`` value: one universe request."""
    by, sort_by = str(group["group_by"]), str(group.get("sort_by") or "market_cap_basic")
    payload = {"columns": ["name", by, sort_by], "filter": list(group.get("filter") or []), "markets": _markets(group),
               "sort": {"sortBy": sort_by, "sortOrder": "desc"}, "range": [0, int(group.get("range", 3000))],
               "ignore_unknown_fields": True}
    rows = fetch("POST", str(group["url"]), payload).get("data") or []
    taken: dict[str, int] = {}
    out = []
    for r in rows:
        d = r.get("d") or []
        key = d[1] if len(d) > 1 else None
        if key in (None, ""):
            continue
        key = str(key)
        if taken.get(key, 0) >= int(group.get("per_group", 1)):
            continue
        taken[key] = taken.get(key, 0) + 1
        out.append({"symbol": r.get("s"), "group": f"{group['name']}:{key}", "probe_group": group["name"], "key": key,
                    "size": d[2] if len(d) > 2 else None})
    return out


def probe_fields(symbols: Sequence[str], fields: Sequence[str], *, url: str, chunk: int, fetch: Fetch) -> dict[str, dict[str, Any]]:
    """``{symbol: {field: value}}`` for every field, ``chunk`` fields per request."""
    out: dict[str, dict[str, Any]] = {s: {} for s in symbols}
    for i in range(0, len(fields), max(1, chunk)):
        part = list(fields[i:i + chunk])
        payload = {"symbols": {"tickers": list(symbols)}, "columns": part, "ignore_unknown_fields": True}
        for r in fetch("POST", url, payload).get("data") or []:
            vals = r.get("d") or []
            row = out.setdefault(r.get("s"), {})
            row.update({f: (vals[k] if k < len(vals) else None) for k, f in enumerate(part)})
    return out


def _filled(v: Any) -> bool:
    if v is None:
        return False
    if isinstance(v, float):
        return not math.isnan(v)
    if isinstance(v, str):
        return bool(v.strip())
    if isinstance(v, (list, dict)):
        return bool(v)
    return True


def _numeric(v: Any) -> bool:
    if isinstance(v, bool):
        return False
    if isinstance(v, (int, float)):
        return not (isinstance(v, float) and math.isnan(v))
    try:
        float(str(v))
        return True
    except (TypeError, ValueError):
        return False


def field_stats(values: Mapping[str, Mapping[str, Any]], names: Sequence[Mapping[str, Any]], fields: Sequence[str]) -> dict[str, dict[str, Any]]:
    group_of = {n["symbol"]: n["group"] for n in names}
    groups_total = len(set(group_of.values()))
    out: dict[str, dict[str, Any]] = {}
    syms = [s for s in values if s in group_of]
    for f in fields:
        hit = [s for s in syms if _filled(values[s].get(f))]
        groups = sorted({group_of[s] for s in hit})
        num = sum(1 for s in hit if _numeric(values[s].get(f)))
        ex = hit[0] if hit else None
        ex_val = values[ex].get(f) if ex else None
        out[f] = {"probe_n": len(syms), "probe_filled": len(hit), "probe_share": round(len(hit) / len(syms), 4) if syms else None,
                  "groups_filled": len(groups), "groups_total": groups_total,
                  "probe_groups": ", ".join(sorted({g.split(":", 1)[0] for g in groups})),
                  "numeric_share": round(num / len(hit), 4) if hit else None, "example_symbol": ex,
                  "example_value": json.dumps(ex_val, default=str)[:80] if ex is not None else None}
    return out


# --- 3. status, substitutes, candidates ------------------------------------------------------------------


def status_of(*, listed: bool, catalogued: bool, probe_filled: int, full_fill: float | None, session: bool,
              probe_n: int = 0, expected_hits: float = 3.0) -> str:
    """Status of one field for one kind (see the module docstring). An empty probe on a field the newest full run filled is
    WENT_DEAD when that fill predicts at least ``expected_hits`` probe hits (the chance of none is then about e^-3, 5%),
    else RARE."""
    if listed and probe_filled:
        return "LIVE" if catalogued else "NEW_LIVE"
    if listed and not catalogued:
        return "NEW_EMPTY"
    if listed:
        if full_fill:
            return "WENT_DEAD" if full_fill * probe_n >= expected_hits else "RARE"
        return "SESSION" if session else "DEAD"
    if probe_filled:
        return "UNLISTED_LIVE"
    return "GONE"


def _tokens(name: str, recipe: Mapping[str, Any]) -> set[str]:
    period = set(recipe.get("period_tokens") or [])
    syn = dict(recipe.get("synonyms") or {})
    base = name.split("|")[0].lower()
    return {syn.get(t, t) for t in re.split(r"[_.\-]+", base) if t and t not in period}


def name_candidates(field: str, live: Sequence[str], recipe: Mapping[str, Any], *, types: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """Live fields whose name tokens overlap the field's most (Jaccard; same TradingView type first). Read them as leads to
    check, never as a match: a pair enters field_substitutes.json only after a unit check."""
    want = _tokens(field, recipe)
    if not want:
        return []
    t0 = (types or {}).get(field)
    scored = []
    for c in live:
        if c == field or "|" in c:
            continue
        have = _tokens(c, recipe)
        inter = len(want & have)
        if not inter:
            continue
        scored.append((-(inter / len(want | have)), 0 if (types or {}).get(c) == t0 else 1, c))
    scored.sort()
    return [{"candidate": c, "jaccard": round(-j, 3), "same_type": t == 0} for j, t, c in scored[: int(recipe.get("name_candidates", 5))]]


def previous_listed(out_root: Path, current: Path | None = None) -> tuple[str | None, dict[str, str]]:
    """The listed fields of the newest earlier discovery run (``{name: type}``), for the rename / removal diff."""
    import duckdb

    runs = sorted((p for p in out_root.glob("*/field_discovery.duckdb") if current is None or p.parent != current), key=lambda p: p.parent.name)
    if not runs:
        return None, {}
    con = duckdb.connect(str(runs[-1]), read_only=True)
    try:
        rows = con.execute("SELECT field, type FROM listed").fetchall()
    except Exception:  # noqa: BLE001 - an older run folder without the table
        rows = []
    finally:
        con.close()
    return runs[-1].parent.name, {str(a): str(b) for a, b in rows}


def discover(recipe: Mapping[str, Any] | None = None, *, fetch: Fetch | None = None, kinds: Sequence[str] | None = None,
             with_history: bool = True, out_root: Path | None = None, printer: Callable[[str], None] | None = None) -> dict[str, Any]:
    from generic_utils.field_substitutes import load_substitutes

    recipe = dict(recipe or load_recipe())
    fetch = fetch or http_fetch(recipe)
    say = printer or (lambda _m: None)
    listed = fetch_listed(recipe, fetch)
    types = {k: v.get("type") for k, v in listed.items()}
    say(f"listed: {len(listed)} fields over {recipe.get('metainfo_markets')}")
    sess = re.compile(r"(?i)^(pre|post)(market)?_|^(pre|post)_change")
    try:
        from generic_utils.data_health import load_recipe as dh_recipe

        sess = re.compile(str(dh_recipe().get("session_regex") or sess.pattern))
    except Exception:  # noqa: BLE001 - the default pattern stands
        pass
    from generic_utils.session_marks import us_phase

    phase = us_phase(datetime.now(timezone.utc))
    full_fill: dict[str, float] = {}
    full_run = None
    if with_history:
        try:
            from generic_utils import data_health as dh
            from generic_utils.panel_store import load_store_recipe

            dr = dh.load_recipe()
            hist = dh._abs(dr.get("history_path") or "logs/tradingview_analysis/data_health/field_history.duckdb")
            dh.ingest_history(dh._abs(load_store_recipe().get("all_fields_root") or ""), dr, history=hist)
            fills = dh.full_run_fills(dh._abs(load_store_recipe().get("all_fields_root") or ""), dr, history=hist, count=1)
            if fills:
                full_fill, full_run = fills[0]["fills"], f"{fills[0]['day']} {fills[0]['run']}"
        except Exception as exc:  # noqa: BLE001 - history is optional context
            say(f"history not read: {type(exc).__name__}: {exc}")
    subs = load_substitutes()
    fields_rows: list[dict[str, Any]] = []
    names_rows: list[dict[str, Any]] = []
    kind_specs = recipe.get("kinds") or {}
    for kind in kinds or list(kind_specs):
        spec = kind_specs[kind]
        catalog = read_catalog(_abs(spec["catalog_csv"]))
        cat_names = [r.get("Name") or "" for r in catalog if r.get("Name")]
        names: list[dict[str, Any]] = []
        for group in spec.get("groups") or []:
            got = probe_names(group, fetch)
            say(f"{kind}: {group['name']} -> {len(got)} probe names")
            names += got
        seen, uniq = set(), []
        for n in names:
            if n["symbol"] not in seen:
                seen.add(n["symbol"])
                uniq.append(n)
        names = uniq
        fields = list(dict.fromkeys([*listed, *cat_names]))
        values = probe_fields([n["symbol"] for n in names], fields, url=str(spec["probe_url"]), chunk=int(recipe.get("chunk_size", 500)),
                              fetch=fetch)
        stats = field_stats(values, names, fields)
        cat_set = set(cat_names)
        for f in fields:
            s = stats[f]
            is_sess = bool(sess.search(f))
            ff = full_fill.get(f) if kind == "stock" else None
            own_phase = "pre" if f.lower().startswith("pre") else "post"
            st = status_of(listed=f in listed, catalogued=f in cat_set, probe_filled=s["probe_filled"], full_fill=ff,
                           session=is_sess and phase != own_phase,   # a pre / post-market field probed outside its session
                           probe_n=s["probe_n"], expected_hits=float(recipe.get("dead_expected_hits", 3)))
            fields_rows.append({"kind": kind, "field": f, "base": f.split("|")[0], "status": st, "type": types.get(f),
                                "listed_markets": ",".join((listed.get(f) or {}).get("markets") or []), "in_catalog": f in cat_set,
                                **s, "full_fill": round(ff, 4) if ff is not None else None, "session_field": is_sess})
        names_rows += [dict(n, kind=kind) for n in names]
        say(f"{kind}: {len(names)} names x {len(fields)} fields probed")
    # a field empty for one kind that fills for another (an ETF field in the stock catalog) is not dead: OTHER_KIND
    by_key = {(r["kind"], r["field"]): r for r in fields_rows}
    for r in fields_rows:
        if r["status"] in ("DEAD", "GONE") and any(o["status"] in ("LIVE", "NEW_LIVE", "UNLISTED_LIVE") for (k, f), o in by_key.items()
                                                   if f == r["field"] and k != r["kind"]):
            r["status"] = "OTHER_KIND"
    # substitutes: is each pair still alive?
    sub_rows = []
    for dead, cols in subs.items():
        d = by_key.get(("stock", dead)) or {}
        for rank, c in enumerate(cols, 1):
            r = by_key.get(("stock", c)) or {}
            sub_rows.append({"dead_field": dead, "dead_status": d.get("status"), "substitute": c, "order": rank,
                             "substitute_status": r.get("status"), "substitute_probe_share": r.get("probe_share"),
                             "substitute_full_fill": r.get("full_fill"),
                             "ok": r.get("status") in ("LIVE", "NEW_LIVE", "UNLISTED_LIVE", "RARE")})
    # leads for dead fields someone reads
    dead = [r["field"] for r in fields_rows if r["kind"] == "stock" and r["status"] in ("DEAD", "GONE", "WENT_DEAD")]
    users: dict[str, list[str]] = {}
    try:
        from generic_utils.data_health import consumers, load_recipe as dh_recipe

        for c in consumers(dead, dh_recipe(), with_code=True):
            if c["consumer"] == "config:field_substitutes":
                continue   # the substitute map names the dead field on purpose
            users.setdefault(c["col"], []).append(c["consumer"] + (f" w{c['weight']}" if c.get("weight") else ""))
    except Exception as exc:  # noqa: BLE001
        say(f"consumers not read: {type(exc).__name__}: {exc}")
    for r in fields_rows:
        if r["kind"] == "stock" and r["field"] in users:
            r["used_by"] = "; ".join(users[r["field"]][:8])
    live_stock = [r["field"] for r in fields_rows if r["kind"] == "stock" and r["status"] in ("LIVE", "NEW_LIVE")]
    cand_rows = []
    for f in dead:
        if f not in users:
            continue
        for c in name_candidates(f, live_stock, recipe, types=types):
            cr = by_key.get(("stock", c["candidate"])) or {}
            cand_rows.append({"dead_field": f, "used_by": "; ".join(users[f][:6]), "covered_by_substitute": f in subs, **c,
                              "candidate_status": cr.get("status"), "candidate_probe_share": cr.get("probe_share")})
    prev_run, prev = previous_listed(out_root or DEFAULT_OUT)
    list_diff = []
    if prev:
        list_diff += [{"change": "added", "field": f, "type": types.get(f)} for f in sorted(set(listed) - set(prev))]
        list_diff += [{"change": "removed", "field": f, "type": prev[f]} for f in sorted(set(prev) - set(listed))]
    spec_out = {"created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "us_phase": phase, "listed": len(listed),
                "full_run": full_run, "previous_run": prev_run, "kinds": list(kinds or kind_specs),
                "counts": {k: {s: sum(1 for r in fields_rows if r["kind"] == k and r["status"] == s) for s in STATUSES}
                           for k in (kinds or kind_specs)}}
    return {"spec": spec_out, "fields": fields_rows, "names": names_rows, "substitutes": sub_rows, "candidates": cand_rows,
            "listed": [{"field": k, "type": v.get("type"), "markets": ",".join(v.get("markets") or [])} for k, v in sorted(listed.items())],
            "list_diff": list_diff}


# --- augment ---------------------------------------------------------------------------------------------


def _catalog_row(field: str, ftype: str | None) -> dict[str, str]:
    display = field
    explanation = model_use = ""
    try:
        from data_analysis_scripts.trading_view_field_semantic_classifier import explain_field, parse_name

        base, timeframe, lag = parse_name(field)
        display = " ".join(w.capitalize() if w.islower() else w for w in re.split(r"[_.]+", base) if w)
        if timeframe:
            display += f" ({timeframe})"
        explanation, model_use = explain_field(base, display, ftype or "", timeframe, lag)
    except Exception:  # noqa: BLE001 - the classifier is optional; the name and type are enough to request the field
        pass
    return {"Name": field, "Display name": display, "Type": ftype or "", "explanation": explanation, "model_use": model_use}


def augment_catalog(path: Path, rows: Sequence[Mapping[str, Any]], *, stamp: str) -> dict[str, Any]:
    """Append ``rows`` (``field``, ``type``) not already in the catalog CSV, after a dated backup beside it."""
    have = read_catalog(path)
    names = {r.get("Name") for r in have}
    add = [_catalog_row(str(r["field"]), r.get("type")) for r in rows if r["field"] not in names]
    if not add:
        return {"catalog": path.as_posix(), "added": 0}
    backup = path.with_name(f"{path.stem}.backup_{stamp}{path.suffix}")
    shutil.copy2(path, backup)
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        header = next(csv.reader(fh), list(CATALOG_COLUMNS))
    with path.open("a", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=header, quoting=csv.QUOTE_ALL, extrasaction="ignore")
        for r in add:
            w.writerow({k: r.get(k.lstrip("﻿"), "") for k in header})
    return {"catalog": path.as_posix(), "added": len(add), "backup": backup.as_posix(), "fields": [r["Name"] for r in add]}


def augment(payload: Mapping[str, Any], recipe: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    recipe = dict(recipe or load_recipe())
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")
    out = []
    for kind, spec in (recipe.get("kinds") or {}).items():
        rows = [r for r in payload["fields"] if r["kind"] == kind and r["status"] == "NEW_LIVE"]
        if rows:
            out.append({"kind": kind, **augment_catalog(_abs(spec["catalog_csv"]), rows, stamp=stamp)})
    return out


# --- output ----------------------------------------------------------------------------------------------


def highlights(payload: Mapping[str, Any], *, top: int = 25) -> list[str]:
    spec = payload["spec"]
    lines = [f"Field discovery {spec['created_utc']} (US session: {spec['us_phase']}): {spec['listed']} fields listed by TradingView; "
             f"newest full-catalog run {spec['full_run'] or '(not read)'}; previous discovery {spec['previous_run'] or '(none)'}."]
    for kind, c in spec["counts"].items():
        names = sum(1 for n in payload["names"] if n["kind"] == kind)
        lines.append(f"  {kind}: {names} probe names; " + ", ".join(f"{k} {v}" for k, v in c.items() if v))
    lines += ["", "Substitutes (config/generic_utils/field_substitutes.json):"]
    for r in payload["substitutes"]:
        lines.append(f"  {'ok ' if r['ok'] else 'BAD'} {r['dead_field']} ({r['dead_status']}) <- {r['substitute']} ({r['substitute_status']}, "
                     f"probe {r['substitute_probe_share']}, full run {r['substitute_full_fill']})")
    for kind in spec["counts"]:
        rows = [r for r in payload["fields"] if r["kind"] == kind]
        new = sorted((r for r in rows if r["status"] == "NEW_LIVE"),
                     key=lambda r: (_TYPE_ORDER.get(str(r["type"]), 9), "|" in r["field"], -(r["probe_share"] or 0), r["field"]))
        bases = list(dict.fromkeys(f"{r['base']} ({r['type']}, {r['probe_share']:.0%})" for r in new if "|" not in r["field"]))
        lines += ["", f"[{kind}] NEW_LIVE: {len(new)} fields not in the catalog that return data ({len(bases)} without a timeframe; "
                      f"fundamentals first, probe fill): " + ", ".join(bases[:top * 2]) + (" ..." if len(bases) > top * 2 else "")]
        for st in ("WENT_DEAD", "DEAD", "GONE"):
            dead = [r for r in rows if r["status"] == st and r["in_catalog"]]
            if dead:
                lines.append(f"[{kind}] {st} in the catalog: {len(dead)}: "
                             + ", ".join(r["field"] + (f" [read by {r['used_by']}]" if r.get("used_by") else "") for r in dead[:top])
                             + (" ..." if len(dead) > top else ""))
        narrow = [r for r in rows if r["status"] in ("LIVE", "NEW_LIVE") and r["groups_total"] and r["groups_filled"] * 4 < r["groups_total"]
                  and "|" not in r["field"]]
        if narrow:
            lines.append(f"[{kind}] filled in under a quarter of the probe groups (company / industry specific): {len(narrow)}: "
                         + ", ".join(f"{r['field']} ({r['groups_filled']}/{r['groups_total']})" for r in narrow[:top]))
    if payload["candidates"]:
        lines += ["", "Dead fields someone reads, with the closest live names (leads to check, not matches):"]
        by: dict[str, list[str]] = {}
        for c in payload["candidates"]:
            by.setdefault(f"{c['dead_field']}{' [has substitute]' if c['covered_by_substitute'] else ''} (used by {c['used_by']})", []).append(
                f"{c['candidate']} j{c['jaccard']}")
        lines += [f"  {k}: {', '.join(v)}" for k, v in by.items()]
    if payload["list_diff"]:
        added = [d["field"] for d in payload["list_diff"] if d["change"] == "added"]
        removed = [d["field"] for d in payload["list_diff"] if d["change"] == "removed"]
        lines += ["", f"List vs the previous discovery run: added {len(added)} {added[:top]}; removed {len(removed)} {removed[:top]}"]
    return lines


def write_field_discovery(payload: Mapping[str, Any], out_dir: str | Path, *, augmented: Sequence[Mapping[str, Any]] = ()) -> dict[str, Any]:
    from generic_utils.run_export import write_run_export

    notes = ["fields: one row per field and kind (status rules in the module docstring); probe_* on the probe names, full_fill on the US floor of the newest full-catalog run.",
             "names: the probe names per group. substitutes: each field_substitutes.json pair re-checked. candidates: live fields named like a dead field someone reads (leads, not matches).",
             "listed: TradingView's field list this run (the next run diffs against it); list_diff: added / removed since the previous run.",
             "Nothing is changed unless --augment: then NEW_LIVE fields are appended to the catalog CSV after a dated backup; nothing is removed."]
    exported = write_run_export(out_dir, tool="generic_utils.field_discovery",
                                tables={"fields": payload["fields"], "names": payload["names"], "substitutes": payload["substitutes"],
                                        "candidates": payload["candidates"], "listed": payload["listed"], "list_diff": payload["list_diff"],
                                        "augmented": list(augmented)},
                                notes=notes, extra={"spec": payload["spec"]}, duckdb_name="field_discovery.duckdb")
    lines = highlights(payload)
    if augmented:
        lines += ["", "Augmented: " + "; ".join(f"{a['kind']} +{a['added']} -> {a['catalog']} (backup {a.get('backup')})" for a in augmented)]
    (Path(out_dir) / "highlights.log").write_text("\n".join(lines) + "\n", encoding="utf-8")
    exported["highlights"] = (Path(out_dir) / "highlights.log").as_posix()
    return exported


def default_out_dir() -> Path:
    return DEFAULT_OUT / datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")


def field_discovery_local_main() -> None:
    payload = discover(printer=print)
    print(write_field_discovery(payload, default_out_dir()))


if __name__ == "__main__":
    field_discovery_local_main()
