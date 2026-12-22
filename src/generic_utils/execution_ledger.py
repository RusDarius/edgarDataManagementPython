"""Execution ledger: the operator's own fills, rebuilt from the Book file history, scored against what followed and
against the call that was in force when they happened.

Source: every holdings-scoring run (``runs_glob`` + ``summary_csv``), one Book snapshot per run. Between two consecutive
runs a line's implied shares change -> a fill: ``BUY`` (price = the added cost / the added shares), ``SELL`` (the Book
file keeps the average on a sale, so the run's close stands in for the fill), ``OPEN`` (a line that was not in the
previous run; price = its average) and ``CLOSE`` (a line that left; price = its last close). A line that leaves while
another arrives with the same invested amount and shares in the same run is a rename (``GOOG`` -> ``GOOGL``), not a
trade. The first run is the starting Book. Dates are the run times (the Book is edited after the trade, so a fill
can be a day late); a change under ``min_share_change`` shares or ``min_rel_change`` of the line is bookkeeping.

Each fill gets (US lines on the panel store; one ``split_seq``):

- ``dd60`` / ``depth``: the close on the fill day against its 60-file high (the dip lab's depth), and the cluster;
- ``ret_<h>`` (raw, from the fill price to the first file at least h days later), ``fx_<h>`` (minus the median floor
  name over the same files) and ``ret_now`` / ``fx_now`` (to the newest close); ``edge_*`` = the same signed by the
  side (a sale is scored as the move it avoided: a later rise is a negative edge, the gain missed);
- ``call_*``: the journal's call in force at the fill (the newest ``calls`` row at or before the run time) and ``plan``:
  ``on_plan`` (a buy on a NEW / ADD course at or under the band top or the planned limit (``band_tol_pct``), a HOLD with
  a planned add at or under its limit, a sale on an EXIT / TRIM course), ``above_band`` (a buy on a NEW / ADD course over
  the band), ``off_plan`` (a buy on a WATCH / WAIT / HOLD course, a sale of a held or watched line), ``against`` (a buy
  on a PASS / EXIT / TRIM / SHORT course or on a course that says no add (``no_add_pattern``, e.g. HOLD_NO_ADD), a sale
  on a NEW / ADD course) or ``no_call``.

Tables: ``fills``; ``by_side`` / ``by_depth`` / ``by_plan`` / ``by_month`` / ``by_cluster`` (counts, USD, mean and median
edges, hit, the gain missed on sales); ``scorecard`` (the last 7 and 28 days and the whole window); ``lines`` (per name:
buys, sells, USD, average edges).

No ranking, no composite, no course, no size: the windows, the depth edges and the tolerances are recipe knobs
(config/generic_utils/execution_ledger.json). The Book file history is the only source: a fill the file never saw
(bought and sold between two runs) is not here.
"""

from __future__ import annotations

import csv
import json
import math
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Mapping, Sequence

from generic_utils.panel_store import REPO_ROOT, default_store_path, load_store_recipe
from generic_utils.ranking import to_float

_f = to_float
DEFAULT_RECIPE = REPO_ROOT / "config" / "generic_utils" / "execution_ledger.json"
RUN_RE = re.compile(r"holdings_scoring_(\d{8})_(\d{4})_utc")


def load_recipe(path: str | Path | None = None) -> dict[str, Any]:
    return json.loads(Path(path or DEFAULT_RECIPE).read_text(encoding="utf-8"))


def _r(value: Any, digits: int = 2) -> float | None:
    v = _f(value)
    return None if v is None or math.isnan(v) or math.isinf(v) else round(v, digits)


def _lit(values: Sequence[Any]) -> str:
    return ", ".join("'" + str(v).replace("'", "''") + "'" for v in values) or "''"


# --- Book snapshots -> fills -------------------------------------------------------------------------------------


def read_snapshots(recipe: Mapping[str, Any]) -> list[tuple[datetime, dict[str, dict[str, Any]]]]:
    """[(run time, {symbol: line})] oldest first; a line = shares, invested (price currency), average, close, currency, USD rate."""
    root = REPO_ROOT / str(recipe.get("runs_root") or "logs/tradingview_analysis/holdings_scoring_analysis/runs")
    rel = str(recipe.get("summary_csv") or "scans/move_prediction_v1/holdings__summary.csv")
    out = []
    for run in sorted(root.glob(str(recipe.get("runs_glob") or "holdings_scoring_*"))):
        m = RUN_RE.search(run.name)
        path = run / rel
        if not m or not path.exists():
            continue
        ts = datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M")
        lines: dict[str, dict[str, Any]] = {}
        with path.open(encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                sym = row.get("matched_symbol") or row.get("config_symbol") or row.get("config_ticker")
                sh = _f(row.get("implied_shares"))
                inv = _f(row.get("invested_sum_in_price_currency")) or _f(row.get("invested_sum"))
                if not sym or sh is None or inv is None:
                    continue
                lines[str(sym)] = {"shares": sh, "invested": inv, "avg": _f(row.get("average_price")),
                                   "close": _f(row.get("close_quote")) or _f(row.get("close")), "cur": row.get("price_currency") or "",
                                   "fx_usd": _f(row.get("fx_rate_price_to_usd")) or 1.0, "industry": row.get("industry")}
        if lines:
            out.append((ts, lines))
    return out


def _rename_pairs(prev: Mapping[str, Mapping[str, Any]], cur: Mapping[str, Mapping[str, Any]], tol: float) -> dict[str, str]:
    """{old: new} for lines that left while another arrived with the same invested amount and shares (within ``tol``)."""
    gone = [s for s in prev if s not in cur]
    new = [s for s in cur if s not in prev]
    pairs: dict[str, str] = {}
    for g in gone:
        for n in new:
            if n in pairs.values():
                continue
            a, b = prev[g], cur[n]
            if (abs(a["invested"] - b["invested"]) <= tol * max(abs(a["invested"]), 1.0)
                    and abs(a["shares"] - b["shares"]) <= tol * max(abs(a["shares"]), 1.0)):
                pairs[g] = n
                break
    return pairs


def snapshot_fills(snaps: Sequence[tuple[datetime, Mapping[str, Mapping[str, Any]]]], recipe: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Fills between consecutive snapshots (the first snapshot is the starting Book)."""
    min_sh = float(recipe.get("min_share_change") or 0.05)
    min_rel = float(recipe.get("min_rel_change") or 0.01)
    tol = float(recipe.get("rename_tol") or 0.02)
    out: list[dict[str, Any]] = []
    for (t0, prev), (t1, cur) in zip(snaps, snaps[1:]):
        renames = _rename_pairs(prev, cur, tol)
        for sym, line in cur.items():
            if sym in renames.values():
                continue
            old = prev.get(sym)
            if old is None:
                px = line["avg"] or (line["invested"] / line["shares"] if line["shares"] else None)
                out.append(_fill(t1, sym, "OPEN", line["shares"], px, line))
                continue
            d = line["shares"] - old["shares"]
            if abs(d) < min_sh or abs(d) / max(abs(old["shares"]), 1.0) < min_rel:
                continue
            if d > 0:
                px = (line["invested"] - old["invested"]) / d
                if px <= 0:
                    px = line["close"]
                out.append(_fill(t1, sym, "BUY", d, px, line))
            else:
                out.append(_fill(t1, sym, "SELL", d, line["close"], line))
        for sym, old in prev.items():
            if sym not in cur and sym not in renames:
                out.append(_fill(t1, sym, "CLOSE", -old["shares"], old["close"], old))
    return out


def _fill(ts: datetime, sym: str, side: str, d_sh: float, px: float | None, line: Mapping[str, Any]) -> dict[str, Any]:
    usd = abs(d_sh) * (px or 0.0) * (line.get("fx_usd") or 1.0)
    return {"ts": ts, "day": ts.date().isoformat(), "symbol": sym, "side": side, "dir": 1 if side in ("BUY", "OPEN") else -1,
            "d_shares": _r(d_sh, 4), "px": _r(px, 4), "usd": _r(usd, 0), "cur": line.get("cur"), "industry": line.get("industry")}


# --- store scores ------------------------------------------------------------------------------------------------


def store_scores(fills: Sequence[dict[str, Any]], recipe: Mapping[str, Any], store: Path) -> dict[str, Any]:
    """Attach depth, cluster and forward / excess returns from the panel store; returns the store's newest day."""
    import duckdb

    from generic_utils.dip_lab import depth_bucket, depth_labels
    from generic_utils.downside_risk import cluster_members

    syms = sorted({f["symbol"] for f in fills})
    hs = [int(h) for h in recipe.get("horizons_days") or [7, 28]]
    floor = recipe.get("floor") or {}
    w = int(recipe.get("window_files") or 60)
    con = duckdb.connect()
    try:
        con.execute(f"ATTACH '{store.as_posix()}' AS s (READ_ONLY)")
        newest = con.execute("SELECT max(as_of) FROM s.features").fetchone()[0]
        px = con.execute(f"""
            SELECT symbol, as_of, close, split_seq, ind, mcap,
                   max(close) OVER (PARTITION BY symbol, split_seq ORDER BY as_of ROWS BETWEEN {w - 1} PRECEDING AND CURRENT ROW) AS hi60,
                   count(close) OVER (PARTITION BY symbol, split_seq ORDER BY as_of ROWS BETWEEN {w - 1} PRECEDING AND CURRENT ROW) AS n60
            FROM s.features WHERE symbol IN ({_lit(syms)}) AND close > 0 ORDER BY symbol, as_of""").df()
        days = sorted({f["day"] for f in fills})
        med: dict[tuple[str, str], float | None] = {}
        exch = _lit(floor.get("exchanges") or ["NASDAQ", "NYSE", "AMEX"])
        cap = float(floor.get("mcap_min") or 0)
        for d in days:
            base = con.execute("SELECT max(as_of) FROM s.features WHERE as_of <= ?", [d]).fetchone()[0]
            if base is None:
                continue
            for h in hs + [None]:
                end = (con.execute("SELECT min(as_of) FROM s.features WHERE as_of >= ?", [base + timedelta(days=h)]).fetchone()[0]
                       if h is not None else newest)
                if end is None or end <= base:
                    med[(d, str(h))] = None
                    continue
                v = con.execute(f"""
                    SELECT median((b.close / a.close - 1) * 100) FROM s.features a
                    JOIN s.features b ON b.symbol = a.symbol AND b.as_of = ? AND b.split_seq IS NOT DISTINCT FROM a.split_seq
                    WHERE a.as_of = ? AND a.mcap >= {cap} AND a.exchange IN ({exch}) AND a.close > 0""", [end, base]).fetchone()[0]
                med[(d, str(h))] = _f(v)
    finally:
        con.close()
    inds, ids = cluster_members(recipe)
    edges = recipe.get("depth_edges") or [-35, -20, -10]
    labels = depth_labels(edges, recipe.get("depth_labels"))
    min_files = int(recipe.get("min_files") or 10)
    by_sym = {s: g.reset_index(drop=True) for s, g in px.groupby("symbol")}
    import numpy as np

    for f in fills:
        g = by_sym.get(f["symbol"])
        f["in_store"] = g is not None
        if g is None:
            continue
        days_arr = g["as_of"].to_numpy("datetime64[D]")
        k = int(np.searchsorted(days_arr, np.datetime64(f["day"]), side="right")) - 1
        if k < 0:
            f["in_store"] = False
            continue
        row = g.iloc[k]
        f["store_day"] = str(days_arr[k])
        ticker = f["symbol"].split(":")[-1].upper()
        f["cluster"] = "ai" if (row["ind"] in inds or ticker in ids) else "other"
        f["dd60"] = _r((row["close"] / row["hi60"] - 1) * 100) if row["n60"] >= min_files and row["hi60"] else None
        f["depth"] = depth_bucket(f["dd60"], edges, labels)
        seq = row["split_seq"]
        same = g[g["split_seq"] == seq]
        sd = same["as_of"].to_numpy("datetime64[D]")
        p0 = _f(f.get("px"))
        for h in hs + [None]:
            tag = f"{h}" if h is not None else "now"
            if h is None:
                j = len(same) - 1
                ok = sd[j] > days_arr[k]
            else:
                j = int(np.searchsorted(sd, days_arr[k] + np.timedelta64(h, "D")))
                ok = j < len(same)
            if not ok or not p0:
                f[f"ret_{tag}"] = f[f"fx_{tag}"] = f[f"edge_{tag}"] = None
                continue
            ret = (float(same.iloc[j]["close"]) / p0 - 1) * 100
            m = med.get((f["day"], str(h)))
            f[f"ret_{tag}"] = _r(ret)
            f[f"fx_{tag}"] = _r(ret - m) if m is not None else None
            f[f"edge_{tag}"] = _r(ret * f["dir"])
            if h is None:
                f["now_day"] = str(sd[j])
    return {"newest": newest.isoformat() if newest else None}


# --- calls -------------------------------------------------------------------------------------------------------


def attach_calls(fills: Sequence[dict[str, Any]], recipe: Mapping[str, Any]) -> dict[str, Any]:
    """The journal call in force at each fill (newest at or before the run time) and the plan tag."""
    from generic_utils.journal import connect

    tol = float(1.0 if recipe.get("band_tol_pct") is None else recipe["band_tol_pct"]) / 100.0  # 0 = the band exactly
    no_add = re.compile(str(recipe.get("no_add_pattern") or r"NO[_ ]ADD"), re.I)
    syms = sorted({f["symbol"] for f in fills})
    try:
        con = connect(recipe.get("journal_path"), read_only=True)
    except FileNotFoundError:
        for f in fills:
            f["plan"] = "no_call"
        return {"journal": None}
    try:
        rows = con.execute(f"""SELECT symbol, day, ts, course, cls, sign, px, plan_px, band_lo, band_hi, kill, target FROM calls
                               WHERE symbol IN ({_lit(syms)}) ORDER BY symbol, ts""").fetchall()
    finally:
        con.close()
    by_sym: dict[str, list[tuple[Any, ...]]] = {}
    for r in rows:
        by_sym.setdefault(r[0], []).append(r)
    for f in fills:
        calls = [c for c in by_sym.get(f["symbol"], []) if c[2] is not None and c[2] <= f["ts"]]
        c = calls[-1] if calls else None
        f["call_day"] = c[1].isoformat() if c else None
        f["call_course"] = (str(c[3])[:120] if c and c[3] else None)
        f["call_cls"] = c[4] if c else None
        f["call_plan_px"] = _r(c[7], 4) if c else None
        f["call_band_lo"] = _r(c[8], 4) if c else None
        f["call_band_hi"] = _r(c[9], 4) if c else None
        f["call_kill"] = _r(c[10], 4) if c else None
        f["plan"] = plan_tag(f, tol, no_add=bool(c and c[3] and no_add.search(str(c[3]))))
    return {"journal": "calls"}


def plan_tag(fill: Mapping[str, Any], tol: float, *, no_add: bool = False) -> str:
    """on_plan / above_band / off_plan / against / no_call for one fill (``no_add``: the course said no add, e.g. HOLD_NO_ADD)."""
    cls = str(fill.get("call_cls") or "")
    if not cls:
        return "no_call"
    if no_add and fill.get("dir", 1) > 0:
        return "against"
    px = _f(fill.get("px"))
    top = _f(fill.get("call_band_hi"))
    lim = _f(fill.get("call_plan_px"))
    if fill.get("dir", 1) > 0:
        if cls == "buy":
            ceiling = max([v for v in (top, lim) if v] or [0.0])
            return "on_plan" if px is not None and ceiling and px <= ceiling * (1 + tol) else ("above_band" if ceiling else "on_plan")
        if cls == "hold":
            return "on_plan" if px is not None and lim and px <= lim * (1 + tol) else "off_plan"
        if cls in ("watch", "short_watch", "other"):
            return "off_plan"
        return "against"
    if cls in ("exit", "trim"):
        return "on_plan"
    if cls == "buy":
        return "against"
    return "off_plan"


# --- summaries ---------------------------------------------------------------------------------------------------


def group_rows(fills: Sequence[Mapping[str, Any]], keys: Sequence[str], hs: Sequence[str]) -> list[dict[str, Any]]:
    import pandas as pd

    if not fills:
        return []
    df = pd.DataFrame(fills)
    for k in keys:
        if k not in df:
            df[k] = None
    df = df.fillna({k: "-" for k in keys})
    out = []
    for key, g in df.groupby(list(keys), dropna=False):
        key = key if isinstance(key, tuple) else (key,)
        row: dict[str, Any] = dict(zip(keys, key))
        row.update({"n": int(len(g)), "usd": _r(g["usd"].sum(), 0), "names": int(g["symbol"].nunique())})
        for h in hs:
            col = f"edge_{h}"
            if col not in g:
                continue
            v = pd.to_numeric(g[col], errors="coerce").dropna()
            row[f"n_{h}"] = int(len(v))
            row[f"edge_{h}"] = _r(v.mean()) if len(v) else None
            row[f"edge_{h}_med"] = _r(v.median()) if len(v) else None
            row[f"hit_{h}"] = _r((v > 0).mean() * 100, 1) if len(v) else None
            fx = pd.to_numeric(g.get(f"fx_{h}"), errors="coerce").dropna() if f"fx_{h}" in g else None
            row[f"fx_{h}"] = _r((fx * g.loc[fx.index, "dir"]).mean()) if fx is not None and len(fx) else None
            if len(v):
                w = pd.to_numeric(g.loc[v.index, "usd"], errors="coerce").fillna(0)
                row[f"usd_edge_{h}"] = _r((v * w / 100).sum(), 0)
        out.append(row)
    return out


def scorecard(fills: Sequence[Mapping[str, Any]], newest: str | None, windows: Sequence[int], hs: Sequence[str]) -> list[dict[str, Any]]:
    if not fills:
        return []
    end = date.fromisoformat(newest) if newest else max(date.fromisoformat(f["day"]) for f in fills)
    out = []
    for wd in list(windows) + [None]:
        start = end - timedelta(days=wd) if wd else None
        sub = [f for f in fills if start is None or date.fromisoformat(f["day"]) > start]
        for side in ("buys", "sells"):
            pick = [f for f in sub if (f["dir"] > 0) == (side == "buys")]
            usd = sum(_f(f.get("usd")) or 0 for f in pick)
            on = sum(_f(f.get("usd")) or 0 for f in pick if f.get("plan") == "on_plan")
            row = {"window": f"last {wd} days" if wd else "whole window", "side": side, "n": len(pick), "usd": _r(usd, 0),
                   "on_plan_usd_pct": _r(on / usd * 100, 1) if usd else None,
                   "deep_usd_pct": _r(sum(_f(f.get("usd")) or 0 for f in pick if (_f(f.get("dd60")) or 0) <= -35) / usd * 100, 1) if usd else None}
            for h in hs:
                v = [_f(f.get(f"edge_{h}")) for f in pick if _f(f.get(f"edge_{h}")) is not None]
                row[f"edge_{h}"] = _r(sum(v) / len(v)) if v else None
                row[f"n_{h}"] = len(v)
            out.append(row)
    return out


def build_execution_ledger(pack_dir: str | Path | None = None, *, recipe: Mapping[str, Any] | None = None,
                           since: str | None = None, store: str | Path | None = None) -> dict[str, Any]:
    recipe = dict(recipe or load_recipe())
    path = Path(store) if store else default_store_path(load_store_recipe())
    snaps = read_snapshots(recipe)
    if len(snaps) < 2:
        raise SystemExit("execution ledger: fewer than two holdings-scoring runs found")
    fills = snapshot_fills(snaps, recipe)
    first = since or recipe.get("since")
    if first:
        fills = [f for f in fills if f["day"] >= str(first)]
    hs = [str(int(h)) for h in recipe.get("horizons_days") or [7, 28]] + ["now"]
    store_info = store_scores(fills, recipe, path) if path.exists() and fills else {"newest": None}
    call_info = attach_calls(fills, recipe) if fills else {"journal": None}
    for f in fills:
        f["ts"] = f["ts"].isoformat(timespec="minutes")
    fills.sort(key=lambda f: (f["ts"], f["symbol"]))
    tables = {
        "fills": fills,
        "by_side": group_rows(fills, ["side"], hs),
        "by_depth": group_rows([f for f in fills if f["dir"] > 0], ["depth"], hs),
        "by_plan": group_rows(fills, ["side", "plan"], hs),
        "by_cluster": group_rows(fills, ["cluster", "side"], hs),
        "by_month": group_rows([{**f, "month": f["day"][:7]} for f in fills], ["month", "side"], hs),
        "lines": group_rows(fills, ["symbol", "side"], hs),
        "scorecard": scorecard(fills, store_info.get("newest"), [int(x) for x in recipe.get("scorecard_days") or [7, 28]], hs),
    }
    spec = {"pack": Path(pack_dir).as_posix() if pack_dir else None, "store": path.as_posix(), "runs": len(snaps),
            "first_run": snaps[0][0].isoformat(timespec="minutes"), "last_run": snaps[-1][0].isoformat(timespec="minutes"),
            "since": first, "n_fills": len(fills), "newest_store_day": store_info.get("newest"), "journal": call_info.get("journal"),
            "horizons": hs, "band_tol_pct": recipe.get("band_tol_pct"), "depth_edges": recipe.get("depth_edges")}
    return {"spec": spec, **tables}


def highlight_lines(payload: Mapping[str, Any]) -> list[str]:
    spec = payload["spec"]
    out = [f"execution ledger: {spec['n_fills']} fills from {spec['runs']} Book snapshots {spec['first_run']}..{spec['last_run']} "
           f"(since {spec.get('since')}); store to {spec.get('newest_store_day')}; edge = return from the fill, signed by side (a sale scores the move it avoided)"]
    out.append("scorecard: window side n usd on_plan_usd% deep_usd% (35%+ under the 60-file high) edge_7 edge_28 edge_now")
    for r in payload["scorecard"]:
        out.append(f"  {r['window']} {r['side']}: n={r['n']} ${r['usd']} on_plan={r['on_plan_usd_pct']}% deep={r['deep_usd_pct']}% "
                   f"e7={r.get('edge_7')} e28={r.get('edge_28')} now={r.get('edge_now')}")
    out.append("buys by depth under the 60-file high: depth n usd edge_7 edge_28 edge_now hit_now")
    for r in payload["by_depth"]:
        out.append(f"  {r['depth']}: n={r['n']} ${r['usd']} e7={r.get('edge_7')} e28={r.get('edge_28')} now={r.get('edge_now')} hit={r.get('hit_now')}")
    out.append("by plan: side plan n usd edge_7 edge_28 edge_now")
    for r in payload["by_plan"]:
        out.append(f"  {r['side']} {r['plan']}: n={r['n']} ${r['usd']} e7={r.get('edge_7')} e28={r.get('edge_28')} now={r.get('edge_now')}")
    recent = [f for f in payload["fills"]][-12:]
    out.append("latest fills: day symbol side shares px usd depth plan edge_7 edge_now")
    for f in recent:
        out.append(f"  {f['day']} {f['symbol']} {f['side']} {f['d_shares']} @ {f['px']} ${f['usd']} dd60={f.get('dd60')} {f.get('plan')} "
                   f"e7={f.get('edge_7')} now={f.get('edge_now')}")
    return out


def write_execution_ledger(payload: Mapping[str, Any], out_dir: str | Path) -> dict[str, Any]:
    from generic_utils.run_export import write_run_export

    spec = payload["spec"]
    notes = [
        f"Fills rebuilt from {spec['runs']} holdings-scoring runs ({spec['first_run']}..{spec['last_run']}): BUY = shares added (price = added cost / added "
        "shares), SELL = shares removed (price = the run's close: the Book keeps the average on a sale), OPEN = a new line (its average), CLOSE = a line that "
        "left (its last close); renames (same invested and shares under a new id in one run) are skipped. The run time is the fill time: a fill can be a day late.",
        "dd60 / depth = the store close on the fill day against its 60-file high (one split_seq); cluster = the recipe's AI cluster or other.",
        f"ret_h = raw % from the fill price to the first store file at least h days later (now = the newest close); fx_h = minus the median floor name's return over "
        f"the same files; edge_h = ret_h x side (+1 buy, -1 sale: a sale scores the move it avoided). Horizons {spec['horizons']}.",
        f"call_* = the journal call in force at the fill; plan = on_plan / above_band / off_plan / against / no_call (band tolerance {spec.get('band_tol_pct')}%: "
        "see the module docstring).",
        "by_* tables: n, usd, names; per horizon n_h, edge_h (mean), edge_h_med, hit_h (share with edge > 0), fx_h (side-signed excess), usd_edge_h (dollars "
        "of edge at the fill's size). scorecard: the last 7 / 28 days and the whole window, buys and sales, with the on-plan and deep (35%+ under) dollar shares.",
        "No ranking, no composite, no course, no size.",
    ]
    exported = write_run_export(out_dir, tool="generic_utils.execution_ledger",
                                tables={k: payload.get(k) or [] for k in ("fills", "scorecard", "by_side", "by_depth", "by_plan", "by_cluster",
                                                                           "by_month", "lines")},
                                sources={"runs": spec["first_run"] + ".." + spec["last_run"], "store": spec["store"], "journal": spec.get("journal")},
                                notes=notes, extra={"spec": spec}, duckdb_name="execution_ledger.duckdb")
    hl = Path(out_dir) / "highlights.log"
    hl.write_text("\n".join(highlight_lines(payload)) + "\n", encoding="utf-8")
    exported["highlights"] = hl.as_posix()
    return exported


def execution_ledger_local_main() -> None:
    from generic_utils.brief_history import latest_pack_dir

    pack = latest_pack_dir(REPO_ROOT / "logs" / "tradingview_analysis" / "operator_briefing" / "runs")
    out = (pack / "execution_ledger") if pack else (REPO_ROOT / "logs" / "tradingview_analysis" / "execution_ledger")
    print(write_execution_ledger(build_execution_ledger(pack), out))


if __name__ == "__main__":
    execution_ledger_local_main()
