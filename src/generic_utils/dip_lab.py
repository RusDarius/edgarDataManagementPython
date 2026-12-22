"""Dip lab: what buying (and selling) on the way down paid on the panel store, by how far the close sat under its
60-file high, the name's cluster and whether estimates were rising; and where each Book line and named id sits now.

Every read is on split-guarded store closes (one ``split_seq``), US floor names (recipe ``floor``), the recipe's cluster
(the AI build-out industries + hyperscalers, as in the lane book and downside risk) against everything else:

- ``cells``: every floor name-day by depth (close vs the highest close of the last ``window_files`` files, at least
  ``min_files`` seen), cluster and estimate direction (``estimates_field`` above / at-or-under 0; ``all`` = both). Per
  horizon: raw mean / median, ``fx`` = excess over that day's floor median (label horizons of the store), hit, q10 / q90,
  the odds of a raw +``tail_pct`` / -``tail_pct``, ``t`` over non-overlapping calendar blocks of the horizon (``n_blk``),
  months with a positive mean (``m_pos`` of ``m_n``) and the store's two halves.
- ``plans``: entry plans on episodes (the first close ``entry_pct``% under the 60-file high, none in the prior
  ``gap_files`` files). ``single`` buys that close; ``ladder`` rests equal-dollar buys at each ``rungs_pct`` depth of the
  high at the trigger (filled at the limit on the first close at or under it, the first rung at the trigger close),
  read on the dollars deployed and on the dollars committed (an unfilled rung earns the cash rate); ``knife`` buys the
  first close ``knife_pct``% under the high; ``bounce`` waits for the first close over the prior ``confirm_files`` closes
  while still ``confirm_max_dd_pct``% under the high (within ``confirm_within_files`` files of the knife).
- ``rebuy``: sell-and-rebuy plans against holding at two triggers: ``loser`` (the first close X% under the 20-file high)
  and ``bounce`` (20%+ under the 60-file high and the first close Y% over the 20-file low). ``out`` sells and stays in
  cash, ``rebuy_<b>`` sells and rests a buy b% under the sale (filled at the limit on the first close at or under it,
  else cash), ``reclaim`` buys back on the first close at or over the sale price. Each plan minus holding in % of the
  line; ``fill`` the share filled, ``win`` the share ahead of holding, ``miss`` the mean when the rebuy did not fill.
  ``rebuy_months`` is the same by month of the trigger (one bad month can carry a plan).
- ``names``: every floor name of the newest store day plus the Book and named ids: depth now, the 60-file high / low,
  the 20-file low, the rung prices at ``live.rungs_pct`` of the high with the record of the depth bucket each rung lands
  in (same cluster and estimates), the cell the close sits in now, the trigger states today with the rebuy prices and
  that plan's record, and the Book joins (value, cost, NAV weight).

No ranking, no composite, no course, no size: depths, rungs, triggers, horizons and the cash rate are recipe knobs
(config/generic_utils/dip_lab.json). The store is young (from 29 Mar 2026) and holds few independent AI drawdowns
(April and October-November 2026): frequencies with their n and months, direction not proof. Whether to add, trim or
wait is the judgment's (deterioration and book-risk skills).
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Mapping, Sequence

from generic_utils.panel_store import REPO_ROOT, default_store_path, load_store_recipe
from generic_utils.ranking import to_float

_f = to_float
DEFAULT_RECIPE = REPO_ROOT / "config" / "generic_utils" / "dip_lab.json"


def load_recipe(path: str | Path | None = None) -> dict[str, Any]:
    return json.loads(Path(path or DEFAULT_RECIPE).read_text(encoding="utf-8"))


def _r(value: Any, digits: int = 2) -> float | None:
    v = _f(value)
    return None if v is None or math.isnan(v) or math.isinf(v) else round(v, digits)


def _lit(values: Sequence[Any]) -> str:
    return ", ".join("'" + str(v).replace("'", "''") + "'" for v in values) or "''"


# --- frame -------------------------------------------------------------------------------------------------------


def depth_labels(edges: Sequence[float], labels: Sequence[str] | None = None) -> list[str]:
    """Bucket names for ascending (negative) ``edges``: ``labels`` when the count fits, else ``<a..b``."""
    es = sorted(float(e) for e in edges)
    names = list(labels or [])
    if len(names) == len(es) + 1:
        return names
    bounds = ["min"] + [f"{e:g}" for e in es] + ["0"]
    return [f"{bounds[k]}..{bounds[k + 1]}" for k in range(len(es) + 1)]


def depth_bucket(dd: float | None, edges: Sequence[float], labels: Sequence[str]) -> str | None:
    """Label of ``dd`` (close vs the high, %): labels[k] for edges[k-1] <= dd < edges[k] (edges ascending)."""
    if dd is None or (isinstance(dd, float) and math.isnan(dd)):
        return None
    es = sorted(float(e) for e in edges)
    for e, lab in zip(es, labels):
        if dd < e:
            return lab
    return labels[len(es)]


def load_frame(con: Any, recipe: Mapping[str, Any]) -> Any:
    """Store rows of the floor's exchanges (every cap: the windows see rows under the floor) with the 60 / 20-file
    windows per (symbol, split_seq), labels, the cluster flag, the floor flag and the excess over the day's floor median."""
    import pandas as pd

    from generic_utils.downside_risk import cluster_members

    floor = recipe.get("floor") or {}
    exchanges = list(floor.get("exchanges") or ["NASDAQ", "NYSE", "AMEX"])
    w, sw = int(recipe.get("window_files") or 60), int(recipe.get("short_window_files") or 20)
    hs = [int(h) for h in recipe.get("horizons_days") or [7, 28, 56]]
    est = str(recipe.get("estimates_field") or "eps_rev_3m")
    labels = ", ".join(f"l.fwd_{h}d" for h in hs)
    ds = recipe.get("day_state") or {}
    day_cols = [str(c) for c in (ds.get("move_field"), ds.get("volume_field")) if c] if ds else []
    day_sql = "".join(f", {c}" for c in dict.fromkeys(day_cols) if c not in ("r_1m", "close", "mcap"))
    part = "PARTITION BY symbol, split_seq ORDER BY as_of"
    df = con.execute(f"""
        WITH f AS (
            SELECT as_of, symbol, ind, mcap, close, split_seq, r_1m, {est} AS est{day_sql},
                   max(close) OVER ({part} ROWS BETWEEN {w - 1} PRECEDING AND CURRENT ROW) AS hi60,
                   min(close) OVER ({part} ROWS BETWEEN {w - 1} PRECEDING AND CURRENT ROW) AS lo60,
                   count(close) OVER ({part} ROWS BETWEEN {w - 1} PRECEDING AND CURRENT ROW) AS n60,
                   max(close) OVER ({part} ROWS BETWEEN {sw - 1} PRECEDING AND CURRENT ROW) AS hi20,
                   min(close) OVER ({part} ROWS BETWEEN {sw - 1} PRECEDING AND CURRENT ROW) AS lo20
            FROM s.features WHERE exchange IN ({_lit(exchanges)}) AND close > 0)
        SELECT f.*, {labels} FROM f LEFT JOIN s.labels l USING (symbol, as_of)""").df()
    df["as_of"] = pd.to_datetime(df["as_of"])
    inds, ids = cluster_members(recipe)
    df["cluster"] = (df["ind"].isin(inds) | df["symbol"].str.split(":").str[1].isin(ids)).map({True: "ai", False: "other"})
    min_files = int(recipe.get("min_files") or 20)
    df["dd60"] = (df["close"] / df["hi60"] - 1.0) * 100.0
    df.loc[df["n60"] < min_files, "dd60"] = float("nan")
    df["up_lo20"] = (df["close"] / df["lo20"] - 1.0) * 100.0
    df["up_lo60"] = (df["close"] / df["lo60"] - 1.0) * 100.0
    df["est_dir"] = df["est"].map(lambda v: None if v is None or (isinstance(v, float) and math.isnan(v)) else ("up" if v > 0 else "down"))
    df["floor"] = df["mcap"] >= float(floor.get("mcap_min") or 0)
    lo, hi = (recipe.get("clip_pct") or [-90, 300])[:2]
    for h in hs:
        col = f"fwd_{h}d"
        df[col] = df[col].clip(lower=float(lo), upper=float(hi))
        med = df[df["floor"]].groupby("as_of")[col].median()
        df[f"fx_{h}d"] = df[col] - df["as_of"].map(med)
    mkt = df[df["floor"]].groupby("as_of")["r_1m"].median()
    df["mkt"] = df["as_of"].map(mkt).map(lambda v: None if v is None or (isinstance(v, float) and math.isnan(v)) else ("up" if v > 0 else "down"))
    edges = recipe.get("depth_edges") or [-50, -40, -35, -25, -15, -5]
    names = depth_labels(edges, recipe.get("depth_labels"))
    df["depth"] = df["dd60"].map(lambda v: depth_bucket(v, edges, names))
    df["month"] = df["as_of"].dt.strftime("%Y-%m")
    return df.sort_values(["symbol", "split_seq", "as_of"]).reset_index(drop=True)


# --- statistics --------------------------------------------------------------------------------------------------


def block_t(day_means: Any, first_day: Any, h: int) -> tuple[float | None, int]:
    """t of the mean over non-overlapping calendar blocks of ``h`` days (block = mean of its days' means)."""
    d = day_means.dropna()
    if d.empty:
        return None, 0
    blocks = d.groupby(((d.index - first_day).days // max(h, 1))).mean()
    n = len(blocks)
    if n < 3:
        return None, n
    sd = float(blocks.std(ddof=1))
    return (None if sd == 0 or math.isnan(sd) else round(float(blocks.mean()) / (sd / math.sqrt(n)), 2)), n


def cell_stats(sub: Any, h: int, *, first_day: Any, mid_day: Any, tail: float) -> dict[str, Any]:
    raw, fx = sub[f"fwd_{h}d"], sub[f"fx_{h}d"]
    ok = raw.notna()
    raw, fx, s = raw[ok], fx[ok], sub[ok]
    out: dict[str, Any] = {f"n_{h}": int(ok.sum())}
    if not len(raw):
        return out
    t, nb = block_t(s.groupby("as_of")[f"fx_{h}d"].mean(), first_day, h)
    months = s.groupby("month")[f"fx_{h}d"].mean()
    out.update({
        f"fwd_{h}": _r(raw.mean()), f"med_{h}": _r(raw.median()), f"fx_{h}": _r(fx.mean()), f"fx_med_{h}": _r(fx.median()),
        f"hit_{h}": _r((fx > 0).mean() * 100, 1), f"q10_{h}": _r(raw.quantile(0.1)), f"q90_{h}": _r(raw.quantile(0.9)),
        f"p_up_{h}": _r((raw >= tail).mean() * 100, 1), f"p_dn_{h}": _r((raw <= -tail).mean() * 100, 1),
        f"t_{h}": t, f"n_blk_{h}": nb, f"m_pos_{h}": int((months > 0).sum()), f"m_n_{h}": int(len(months)),
        f"fx_{h}_h1": _r(s[s["as_of"] < mid_day][f"fx_{h}d"].mean()), f"fx_{h}_h2": _r(s[s["as_of"] >= mid_day][f"fx_{h}d"].mean()),
    })
    return out


def cell_tables(df: Any, recipe: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Depth x cluster x estimates (and the ``all`` rows of each key) on floor name-days."""
    hs = [int(h) for h in recipe.get("horizons_days") or [7, 28, 56]]
    tail = float(recipe.get("tail_pct") or 20)
    min_rows = int(recipe.get("min_cell_rows") or 60)
    d = df[df["floor"] & df["depth"].notna()]
    first = d["as_of"].min()
    mids = {}
    for h in hs:
        lab = d[d[f"fwd_{h}d"].notna()]["as_of"]
        mids[h] = lab.min() + (lab.max() - lab.min()) / 2 if len(lab) else first
    order = depth_labels(recipe.get("depth_edges") or [-50, -40, -35, -25, -15, -5], recipe.get("depth_labels"))
    out = []
    for cluster in ("all", "ai", "other"):
        dc = d if cluster == "all" else d[d["cluster"] == cluster]
        for est in ("all", "up", "down"):
            de = dc if est == "all" else dc[dc["est_dir"] == est]
            for depth in order + ["all"]:
                sub = de if depth == "all" else de[de["depth"] == depth]
                if len(sub) < min_rows:
                    continue
                row: dict[str, Any] = {"cluster": cluster, "est": est, "depth": depth, "cell": f"{cluster} | {depth} | est {est}",
                                       "n_rows": int(len(sub)), "n_days": int(sub["as_of"].nunique()), "n_names": int(sub["symbol"].nunique())}
                for h in hs:
                    row.update(cell_stats(sub, h, first_day=first, mid_day=mids[h], tail=tail))
                out.append(row)
    return out


# --- day state (what the day's move said about the weeks after) --------------------------------------------------


def day_class(m_all: Any, m_ai: Any, m_other: Any, classes: Sequence[Mapping[str, Any]]) -> str | None:
    """The first recipe class whose bounds the day meets: mkt_max / mkt_min on the floor's median move, ai_max / ai_min on
    the AI cluster's median, other_max / other_min on the rest's median. A class with no bounds catches every day."""
    vals = {"mkt": _f(m_all), "ai": _f(m_ai), "other": _f(m_other)}
    for c in classes:
        ok = True
        for key, bound in c.items():
            side, _, kind = str(key).rpartition("_")
            if side not in vals or kind not in ("max", "min"):
                continue
            v = vals[side]
            if v is None or math.isnan(v) or (kind == "max" and v > float(bound)) or (kind == "min" and v < float(bound)):
                ok = False
                break
        if ok:
            return str(c["key"])
    return None


def day_states(df: Any, recipe: Mapping[str, Any]) -> Any:
    """One row per store day: the floor's median move, the AI cluster's and the rest's, and the day's class."""
    import pandas as pd

    ds = recipe.get("day_state") or {}
    mf = str(ds.get("move_field") or "r_1d")
    d = df[df["floor"] & df[mf].notna()]
    out = pd.DataFrame({"m_all": d.groupby("as_of")[mf].median(), "n": d.groupby("as_of").size(),
                        "m_ai": d[d["cluster"] == "ai"].groupby("as_of")[mf].median(),
                        "m_other": d[d["cluster"] == "other"].groupby("as_of")[mf].median()})
    out["cls"] = [day_class(r.m_all, r.m_ai, r.m_other, ds.get("classes") or []) for r in out.itertuples()]
    return out


def day_bins(df: Any, days: Any, recipe: Mapping[str, Any]) -> Any:
    """Floor rows get the day's class, the move bin (0 = fell most) among their cluster that day and the volume bin
    (0 = lightest) among all floor names that day; other rows stay empty."""
    ds = recipe.get("day_state") or {}
    mf, vf = str(ds.get("move_field") or "r_1d"), str(ds.get("volume_field") or "relvol")
    kb, kv = int(ds.get("move_bins") or 3), int(ds.get("volume_bins") or 3)
    df["day_cls"] = df["as_of"].map(days["cls"])
    ok = df["floor"] & df[mf].notna()

    def bins(sub: Any, keys: list[str], col: str, k: int) -> Any:
        g = sub.groupby(keys)[col]
        pos = (g.rank(method="average") - 1.0) / g.transform("count")  # 0 for the lowest, (n - 1) / n for the highest
        return (pos * k).clip(upper=k - 1e-9).astype(int)

    df["mv_bin"] = float("nan")
    df.loc[ok, "mv_bin"] = bins(df.loc[ok], ["as_of", "cluster"], mf, kb)
    df["vol_bin"] = float("nan")
    if vf in df:
        okv = ok & df[vf].notna()
        df.loc[okv, "vol_bin"] = bins(df.loc[okv], ["as_of"], vf, kv)
    return df


def day_cells(df: Any, recipe: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Day class x cluster x move bin (x volume bin, and all volumes): per-day mean excess over the floor median at each
    day-state horizon, t over non-overlapping calendar blocks, days with a positive mean."""
    ds = recipe.get("day_state") or {}
    kb, kv = int(ds.get("move_bins") or 3), int(ds.get("volume_bins") or 3)
    hs = [int(h) for h in ds.get("horizons_days") or [7, 28]]
    min_days = int(ds.get("min_days") or 4)
    d = df[df["floor"] & df["mv_bin"].notna() & df["day_cls"].notna()]
    first = d["as_of"].min()
    out: list[dict[str, Any]] = []
    for cls in [str(c["key"]) for c in ds.get("classes") or []]:
        dc = d[d["day_cls"] == cls]
        for cluster in ("ai", "other"):
            dd = dc[dc["cluster"] == cluster]
            for mb in range(kb):
                dm_ = dd[dd["mv_bin"] == mb]
                for vb in [None] + list(range(kv)):
                    sub = dm_ if vb is None else dm_[dm_["vol_bin"] == vb]
                    n_days = int(sub["as_of"].nunique())
                    if n_days < min_days:
                        continue
                    vtag = "all" if vb is None else f"{vb + 1}/{kv}"
                    row: dict[str, Any] = {"day_class": cls, "cluster": cluster, "move_bin": f"{mb + 1}/{kb}", "vol_bin": vtag,
                                           "cell": f"{cls} | {cluster} | move {mb + 1}/{kb} | vol {vtag}", "n_days": n_days,
                                           "n_rows": int(len(sub))}
                    for h in hs:
                        means = sub.groupby("as_of")[f"fx_{h}d"].mean().dropna()
                        t, nb = block_t(means, first, h)
                        row.update({f"fx_{h}": _r(means.mean()) if len(means) else None, f"t_{h}": t, f"n_blk_{h}": nb,
                                    f"days_pos_{h}": _r((means > 0).mean() * 100, 0) if len(means) else None, f"n_days_{h}": int(len(means))})
                    out.append(row)
    return out


def day_live(names: list[dict[str, Any]], df: Any, days: Any, cells: Sequence[Mapping[str, Any]], recipe: Mapping[str, Any]) -> dict[str, Any]:
    """Today's class on every live name row, with its move / volume bins and the record of its cell (the volume cell
    when it has enough days, else all volumes)."""
    ds = recipe.get("day_state") or {}
    kb, kv = int(ds.get("move_bins") or 3), int(ds.get("volume_bins") or 3)
    hs = [int(h) for h in ds.get("horizons_days") or [7, 28]]
    day = df["as_of"].max()
    today = df[(df["as_of"] == day) & df["mv_bin"].notna()].set_index("symbol")
    by = {(c["day_class"], c["cluster"], c["move_bin"], c["vol_bin"]): c for c in cells}
    cls = days["cls"].get(day) if day in days.index else None
    for row in names:
        sym = row["symbol"]
        if sym not in today.index:
            continue
        r = today.loc[sym]
        mb = f"{int(r['mv_bin']) + 1}/{kb}"
        vb = f"{int(r['vol_bin']) + 1}/{kv}" if r["vol_bin"] == r["vol_bin"] else None
        c = (by.get((cls, row.get("cluster"), mb, vb)) if vb else None) or by.get((cls, row.get("cluster"), mb, "all")) or {}
        row.update({"day_class": cls, "day_move_bin": mb, "day_vol_bin": vb, "day_cell": c.get("cell"), "day_n_days": c.get("n_days")})
        for h in hs:
            row[f"day_fx_{h}"] = c.get(f"fx_{h}")
            row[f"day_t_{h}"] = c.get(f"t_{h}")
    st = days.loc[day] if day in days.index else None
    return {"day": day.date().isoformat(), "class": cls, "m_all": _r(st["m_all"]) if st is not None else None,
            "m_ai": _r(st["m_ai"]) if st is not None else None, "m_other": _r(st["m_other"]) if st is not None else None,
            "class_days": {str(k): int(v) for k, v in days["cls"].value_counts().items()}}


# --- episodes ----------------------------------------------------------------------------------------------------


def first_crossings(values: Any, mask: Any, gap: int) -> list[int]:
    """Indexes where ``mask`` turns on (off the row before), at least ``gap`` rows after the previous kept one."""
    out, last = [], -10 ** 9
    for i in range(len(values)):
        if mask[i] and (i == 0 or not mask[i - 1]) and i - last > gap:
            out.append(i)
            last = i
    return out


def horizon_end(days: Any, i: int, h: int) -> int | None:
    """Index of the first file at least ``h`` calendar days after row ``i`` (None past the store)."""
    import numpy as np

    j = int(np.searchsorted(days, days[i] + np.timedelta64(h, "D")))
    return j if j < len(days) else None


def ladder_return(path: Any, p_end: float, rungs: Sequence[float], *, cash: float) -> tuple[float | None, float, int]:
    """(return on dollars deployed, return on dollars committed, rungs filled) for equal-dollar resting buys.

    ``rungs`` are limit prices; the first one is the trigger close (filled at once). A rung fills at its limit on the
    first close at or under it inside ``path``; an unfilled rung's dollars earn ``cash`` (a fraction for the horizon)."""
    fills = []
    for k, lim in enumerate(rungs):
        if k == 0 or (path <= lim).any():
            fills.append(lim)
    if not fills:
        return None, cash * 100.0, 0
    deployed = (p_end * sum(1.0 / p for p in fills) / len(fills) - 1.0) * 100.0
    committed = (sum(p_end / p - 1.0 for p in fills) + cash * (len(rungs) - len(fills))) / len(rungs) * 100.0
    return deployed, committed, len(fills)


def plan_episodes(df: Any, recipe: Mapping[str, Any]) -> list[dict[str, Any]]:
    """One row per (episode, plan, horizon): single / ladder deployed / ladder committed / knife / bounce."""
    import numpy as np

    spec = recipe.get("plans") or {}
    hs = [int(h) for h in recipe.get("horizons_days") or [7, 28, 56]]
    entry, gap = float(spec.get("entry_pct", 20)), int(spec.get("gap_files", 40))
    rungs_pct = [float(x) for x in spec.get("rungs_pct") or [20, 30, 40]]
    knife, cf = float(spec.get("knife_pct", 40)), int(spec.get("confirm_files", 10))
    cmax, cwin = float(spec.get("confirm_max_dd_pct", 25)), int(spec.get("confirm_within_files", 30))
    rate = float(recipe.get("cash_rate_pct") or 0) / 100.0
    floor = float((recipe.get("floor") or {}).get("mcap_min") or 0)
    out: list[dict[str, Any]] = []
    for (sym, _), x in df.groupby(["symbol", "split_seq"], sort=False):
        if len(x) < 30 or x["mcap"].max() < floor:
            continue
        cl = x["close"].to_numpy(float)
        dd = x["dd60"].to_numpy(float)
        hi = x["hi60"].to_numpy(float)
        days = x["as_of"].to_numpy("datetime64[D]")
        mc = x["mcap"].to_numpy(float)
        est = x["est_dir"].to_numpy(object)
        cluster = str(x["cluster"].iloc[0])
        months = x["month"].to_numpy(object)
        valid = ~np.isnan(dd)

        def emit(kind: str, i: int, values: Mapping[int, float | None], extra: Mapping[str, Any] | None = None) -> None:
            for h, v in values.items():
                if v is None:
                    continue
                out.append({"plan": kind, "symbol": sym, "day": str(days[i]), "month": months[i], "cluster": cluster,
                            "est": est[i] or "unknown", "h": h, "ret": v, **(extra or {})})

        for i in first_crossings(dd, valid & (dd <= -entry), gap):
            if mc[i] < floor:
                continue
            limits = [cl[i]] + [hi[i] * (1 - r / 100.0) for r in rungs_pct[1:]]
            single, dep, com = {}, {}, {}
            filled = {}
            for h in hs:
                j = horizon_end(days, i, h)
                if j is None:
                    continue
                single[h] = (cl[j] / cl[i] - 1.0) * 100.0
                d, c, n = ladder_return(cl[i + 1:j + 1], cl[j], limits, cash=rate * h / 365.0)
                dep[h], com[h], filled[h] = d, c, n
            emit("single", i, single)
            for h in dep:
                emit("ladder_deployed", i, {h: dep[h]}, {"rungs_filled": filled[h]})
                emit("ladder_committed", i, {h: com[h]}, {"rungs_filled": filled[h]})
        for i in first_crossings(dd, valid & (dd <= -knife), gap // 2):
            if mc[i] < floor:
                continue
            vals = {}
            for h in hs:
                j = horizon_end(days, i, h)
                vals[h] = None if j is None else (cl[j] / cl[i] - 1.0) * 100.0
            emit("knife", i, vals)
            for k in range(i + 1, min(i + cwin + 1, len(cl))):
                if k >= cf and cl[k] > cl[k - cf:k].max() and dd[k] <= -cmax:
                    low = cl[i:k + 1].min()
                    vals = {}
                    for h in hs:
                        j = horizon_end(days, k, h)
                        vals[h] = None if j is None else (cl[j] / cl[k] - 1.0) * 100.0
                    emit("bounce", k, vals, {"off_low_pct": round((cl[k] / low - 1.0) * 100.0, 1)})
                    break
    return out


def rebuy_events(df: Any, recipe: Mapping[str, Any]) -> list[dict[str, Any]]:
    """One row per (trigger, level, horizon) event: hold, out, rebuy_<b> (minus hold), fills, reclaim (minus hold)."""
    import numpy as np

    spec = recipe.get("rebuy") or {}
    hs = [int(h) for h in recipe.get("horizons_days") or [7, 28, 56] if int(h) >= 14]
    gap = int(spec.get("gap_files", 20))
    rate = float(recipe.get("cash_rate_pct") or 0) / 100.0
    rebuys = [float(b) for b in spec.get("rebuy_pct") or [5, 10, 15]]
    bdd = float(spec.get("bounce_dd_pct", 20))
    floor = float((recipe.get("floor") or {}).get("mcap_min") or 0)
    out: list[dict[str, Any]] = []
    for (sym, _), x in df.groupby(["symbol", "split_seq"], sort=False):
        if len(x) < 30 or x["mcap"].max() < floor:
            continue
        cl = x["close"].to_numpy(float)
        hi20, lo20, dd = x["hi20"].to_numpy(float), x["lo20"].to_numpy(float), x["dd60"].to_numpy(float)
        days = x["as_of"].to_numpy("datetime64[D]")
        mc = x["mcap"].to_numpy(float)
        est = x["est_dir"].to_numpy(object)
        months = x["month"].to_numpy(object)
        cluster = str(x["cluster"].iloc[0])
        triggers = [("loser", float(v), cl <= hi20 * (1 - float(v) / 100.0)) for v in spec.get("loser_pct") or [8, 12, 15]]
        with np.errstate(invalid="ignore"):
            triggers += [("bounce", float(v), (dd <= -bdd) & (cl >= lo20 * (1 + float(v) / 100.0))) for v in spec.get("bounce_pct") or [8, 12]]
        for trig, level, mask in triggers:
            mask = np.asarray(mask, dtype=bool)
            mask[:20] = False
            for i in first_crossings(cl, mask, gap):
                if mc[i] < floor:
                    continue
                p0 = cl[i]
                for h in hs:
                    j = horizon_end(days, i, h)
                    if j is None:
                        continue
                    seg, ph = cl[i + 1:j + 1], cl[j]
                    hold = ph / p0
                    cash = 1.0 + rate * h / 365.0
                    rec: dict[str, Any] = {"trigger": trig, "level": level, "symbol": sym, "day": str(days[i]), "month": months[i],
                                           "cluster": cluster, "est": est[i] or "unknown", "h": h, "hold": (hold - 1.0) * 100.0,
                                           "low": (seg.min() / p0 - 1.0) * 100.0 if len(seg) else 0.0, "out": (cash - hold) * 100.0}
                    for b in rebuys:
                        lim = p0 * (1 - b / 100.0)
                        filled = bool((seg <= lim).any())
                        rec[f"fill_{b:g}"] = filled
                        rec[f"rebuy_{b:g}"] = ((ph / lim if filled else cash) - hold) * 100.0
                    back = np.nonzero(seg >= p0)[0]
                    rec["reclaim"] = ((ph / seg[back[0]] if len(back) else cash) - hold) * 100.0
                    out.append(rec)
    return out


def plan_table(rows: Sequence[Mapping[str, Any]], recipe: Mapping[str, Any]) -> list[dict[str, Any]]:
    import pandas as pd

    if not rows:
        return []
    r = pd.DataFrame(rows)
    tail = float(recipe.get("tail_pct") or 20)
    min_n = int(recipe.get("min_plan_rows") or 20)
    out = []
    for cluster in ("all", "ai", "other"):
        rc = r if cluster == "all" else r[r["cluster"] == cluster]
        for est in ("all", "up", "down"):
            re = rc if est == "all" else rc[rc["est"] == est]
            for (plan, h), g in re.groupby(["plan", "h"]):
                if len(g) < min_n:
                    continue
                v = g["ret"]
                row = {"plan": plan, "cluster": cluster, "est": est, "h": int(h), "n": int(len(g)), "names": int(g["symbol"].nunique()),
                       "days": int(g["day"].nunique()), "mean": _r(v.mean()), "med": _r(v.median()), "hit": _r((v > 0).mean() * 100, 1),
                       "q10": _r(v.quantile(0.1)), "q90": _r(v.quantile(0.9)), "p_up": _r((v >= tail).mean() * 100, 1),
                       "p_dn": _r((v <= -tail).mean() * 100, 1), "m_pos": int((g.groupby("month")["ret"].mean() > 0).sum()),
                       "m_n": int(g["month"].nunique())}
                if "rungs_filled" in g and g["rungs_filled"].notna().any():
                    rf = g["rungs_filled"].dropna()
                    row["rungs_mean"] = _r(rf.mean())
                    row["all_rungs_pct"] = _r((rf >= rf.max()).mean() * 100, 1)
                if "off_low_pct" in g and g["off_low_pct"].notna().any():
                    row["off_low_med"] = _r(g["off_low_pct"].median())
                out.append(row)
    order = {p: i for i, p in enumerate(("single", "ladder_deployed", "ladder_committed", "knife", "bounce"))}
    out.sort(key=lambda x: (x["cluster"], x["est"], x["h"], order.get(x["plan"], 9)))
    return out


def rebuy_tables(rows: Sequence[Mapping[str, Any]], recipe: Mapping[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    import pandas as pd

    if not rows:
        return [], []
    r = pd.DataFrame(rows)
    rebuys = [f"{float(b):g}" for b in (recipe.get("rebuy") or {}).get("rebuy_pct") or [5, 10, 15]]
    min_n = int(recipe.get("min_plan_rows") or 20)

    def summ(g: Any) -> dict[str, Any]:
        s: dict[str, Any] = {"n": int(len(g)), "names": int(g["symbol"].nunique()), "days": int(g["day"].nunique()),
                             "hold": _r(g["hold"].mean()), "hold_med": _r(g["hold"].median()), "low_med": _r(g["low"].median()),
                             "out": _r(g["out"].mean()), "out_win": _r((g["out"] > 0).mean() * 100, 1)}
        for b in rebuys:
            filled = g[f"fill_{b}"].astype(bool)
            s[f"fill_{b}"] = _r(filled.mean() * 100, 1)
            s[f"rebuy_{b}"] = _r(g[f"rebuy_{b}"].mean())
            s[f"win_{b}"] = _r((g[f"rebuy_{b}"] > 0).mean() * 100, 1)
            s[f"miss_{b}"] = _r(g.loc[~filled, f"rebuy_{b}"].mean()) if (~filled).any() else None
        s["reclaim"] = _r(g["reclaim"].mean())
        return s

    table, months = [], []
    for cluster in ("all", "ai", "other"):
        rc = r if cluster == "all" else r[r["cluster"] == cluster]
        for est in ("all", "up", "down"):
            re = rc if est == "all" else rc[rc["est"] == est]
            for (trig, level, h), g in re.groupby(["trigger", "level", "h"]):
                if len(g) < min_n:
                    continue
                table.append({"trigger": trig, "level": float(level), "cluster": cluster, "est": est, "h": int(h), **summ(g)})
                if est == "all":
                    for m, gm in g.groupby("month"):
                        months.append({"trigger": trig, "level": float(level), "cluster": cluster, "h": int(h), "month": m, **summ(gm)})
    table.sort(key=lambda x: (x["trigger"], x["level"], x["h"], x["cluster"], x["est"]))
    months.sort(key=lambda x: (x["trigger"], x["level"], x["h"], x["cluster"], x["month"]))
    return table, months


# --- live --------------------------------------------------------------------------------------------------------


def _resolve_ids(ids: Sequence[str], symbols: Sequence[str]) -> list[str]:
    from generic_utils.symbol_identity import ticker_map

    by_ticker = ticker_map(symbols)
    return [i if ":" in i else by_ticker.get(i.upper(), i.upper()) for i in ids if i]


def live_rows(df: Any, cells: Sequence[Mapping[str, Any]], rebuy: Sequence[Mapping[str, Any]], recipe: Mapping[str, Any],
              *, extra_ids: Sequence[str]) -> tuple[list[dict[str, Any]], Any]:
    """The newest store day: floor names plus ``extra_ids`` with depth, rungs and their records, triggers and rebuy prices."""
    live = recipe.get("live") or {}
    day = df["as_of"].max()
    today = df[df["as_of"] == day]
    keep = today[today["floor"] | today["symbol"].isin(list(extra_ids))]
    edges = recipe.get("depth_edges") or [-50, -40, -35, -25, -15, -5]
    labels = depth_labels(edges, recipe.get("depth_labels"))
    cell = {(c["cluster"], c["est"], c["depth"]): c for c in cells}
    hs = [int(h) for h in recipe.get("horizons_days") or [7, 28, 56]]
    rungs = [float(x) for x in live.get("rungs_pct") or [20, 30, 40, 50]]
    rb = {(x["trigger"], x["level"], x["cluster"], x["est"], x["h"]): x for x in rebuy}
    spec = recipe.get("rebuy") or {}
    rebuys = [float(b) for b in spec.get("rebuy_pct") or [5, 10, 15]]
    rb_h = int(live.get("rebuy_horizon_days") or 28)
    bdd = float(spec.get("bounce_dd_pct", 20))
    out = []
    for r in keep.to_dict("records"):
        cl, hi, dd = _f(r.get("close")), _f(r.get("hi60")), _f(r.get("dd60"))
        cluster, est = r.get("cluster"), r.get("est_dir") or "all"
        row: dict[str, Any] = {"symbol": r["symbol"], "as_of": r["as_of"].date().isoformat(), "ind": r.get("ind"), "cluster": cluster,
                               "mcap_b": _r((_f(r.get("mcap")) or 0) / 1e9, 1), "close": _r(cl), "hi60": _r(hi), "lo60": _r(r.get("lo60")),
                               "lo20": _r(r.get("lo20")), "hi20": _r(r.get("hi20")), "dd60": _r(dd), "up_lo20": _r(r.get("up_lo20")),
                               "up_lo60": _r(r.get("up_lo60")), "est": _r(r.get("est")), "est_dir": r.get("est_dir"), "depth": r.get("depth")}
        now = cell.get((cluster, est, r.get("depth"))) or cell.get((cluster, "all", r.get("depth"))) or {}
        row["cell"] = now.get("cell")
        for h in hs:
            for k in ("fx", "hit", "p_up", "p_dn", "t", "m_pos", "m_n"):
                row[f"cell_{k}_{h}"] = now.get(f"{k}_{h}")
            row[f"cell_n_{h}"] = now.get(f"n_{h}")
        for d in rungs:
            px = hi * (1 - d / 100.0) if hi else None
            tag = f"{d:g}"
            row[f"rung_{tag}_px"] = _r(px)
            row[f"rung_{tag}_gap_pct"] = _r((px / cl - 1.0) * 100.0) if px and cl else None
            lab = depth_bucket(-d - 1e-9, edges, labels)
            rc = cell.get((cluster, est, lab)) or cell.get((cluster, "all", lab)) or {}
            row[f"rung_{tag}_cell"] = rc.get("cell")
            row[f"rung_{tag}_fx_28"] = rc.get("fx_28")
            row[f"rung_{tag}_fx_56"] = rc.get("fx_56")
            row[f"rung_{tag}_hit_28"] = rc.get("hit_28")
        # trigger states today (the largest level the close satisfies) and that trigger's rebuy record
        loser = [float(v) for v in spec.get("loser_pct") or [8, 12, 15] if cl and _f(r.get("hi20")) and cl <= _f(r.get("hi20")) * (1 - float(v) / 100.0)]
        bounce = [float(v) for v in spec.get("bounce_pct") or [8, 12]
                  if dd is not None and dd <= -bdd and _f(r.get("up_lo20")) is not None and _f(r.get("up_lo20")) >= float(v)]
        trig, level = (("bounce", max(bounce)) if bounce else ("loser", max(loser)) if loser else (None, None))
        row["trigger"] = f"{trig} {level:g}" if trig else None
        rec = (rb.get((trig, level, cluster, est, rb_h)) or rb.get((trig, level, cluster, "all", rb_h))) if trig else None
        row["rb_h"] = rb_h if rec else None
        row["rb_n"] = rec.get("n") if rec else None
        row["rb_hold"] = rec.get("hold") if rec else None
        row["rb_out"] = rec.get("out") if rec else None
        for b in rebuys:
            tag = f"{b:g}"
            row[f"rebuy_{tag}_px"] = _r(cl * (1 - b / 100.0)) if cl and trig else None
            row[f"rb_{tag}"] = rec.get(f"rebuy_{tag}") if rec else None
            row[f"rb_fill_{tag}"] = rec.get(f"fill_{tag}") if rec else None
            row[f"rb_miss_{tag}"] = rec.get(f"miss_{tag}") if rec else None
        out.append(row)
    return out, day


def build_dip_lab(pack_dir: str | Path | None = None, *, recipe: Mapping[str, Any] | None = None, ids: Sequence[str] = (),
                  store: str | Path | None = None) -> dict[str, Any]:
    import duckdb

    from generic_utils.earnings_week import attach_joins, load_join

    recipe = dict(recipe or load_recipe())
    path = Path(store) if store else default_store_path(load_store_recipe())
    if not path.exists():
        raise FileNotFoundError(f"{path} missing: run tv_scan_cli.py panel-store first")
    pack = Path(pack_dir) if pack_dir else None
    joins = list(recipe.get("joins") or [])
    book_spec = next((j for j in joins if j.get("name") == "book"), None)
    book_ids = sorted(load_join(book_spec, pack=pack)[0]) if (book_spec and pack) else []
    con = duckdb.connect()
    try:
        con.execute(f"ATTACH '{path.as_posix()}' AS s (READ_ONLY)")
        df = load_frame(con, recipe)
    finally:
        con.close()
    symbols = df.loc[df["as_of"] == df["as_of"].max(), "symbol"].astype(str).tolist()
    named = _resolve_ids([i.strip() for i in ids if i and i.strip()], symbols)
    cells = cell_tables(df, recipe)
    plans = plan_table(plan_episodes(df, recipe), recipe)
    rebuy, rebuy_months = rebuy_tables(rebuy_events(df, recipe), recipe)
    names, day = live_rows(df, cells, rebuy, recipe, extra_ids=named + book_ids)
    dcells: list[dict[str, Any]] = []
    dstates: list[dict[str, Any]] = []
    dlive: dict[str, Any] = {}
    if recipe.get("day_state"):
        days = day_states(df, recipe)
        df = day_bins(df, days, recipe)
        dcells = day_cells(df, recipe)
        dlive = day_live(names, df, days, dcells, recipe)
        dstates = [{"as_of": k.date().isoformat(), "m_all": _r(v.m_all), "m_ai": _r(v.m_ai), "m_other": _r(v.m_other), "n": int(v.n),
                    "day_class": v.cls} for k, v in days.iterrows()]
    seen = {r["symbol"] for r in names}
    for sym in book_ids + named:
        if sym not in seen:
            names.append({"symbol": sym, "as_of": None})
            seen.add(sym)
    book_set, named_set = set(book_ids), set(named)
    for rec in names:
        rec["in_book"] = rec["symbol"] in book_set
        rec["named"] = rec["symbol"] in named_set
        rec["in_store"] = rec.get("as_of") is not None
    used = attach_joins(names, joins, pack=pack) if pack else {}
    names.sort(key=lambda r: (not r["in_book"], not r["named"], _f(r.get("dd60")) if _f(r.get("dd60")) is not None else 0.0, r["symbol"]))
    frame = {"rows": int(len(df)), "floor_rows": int(df["floor"].sum()), "first": df["as_of"].min().date().isoformat(),
             "last": df["as_of"].max().date().isoformat(), "days": int(df["as_of"].nunique())}
    missing = [s for s in book_ids + named if not next((r for r in names if r["symbol"] == s and r.get("in_store")), None)]
    spec = {"pack": pack.as_posix() if pack else None, "store": path.as_posix(), "day": day.date().isoformat(), "frame": frame,
            "cluster": recipe.get("cluster"), "window_files": recipe.get("window_files"), "horizons": recipe.get("horizons_days"),
            "depth_labels": depth_labels(recipe.get("depth_edges") or [-50, -40, -35, -25, -15, -5], recipe.get("depth_labels")),
            "plans": recipe.get("plans"), "rebuy": recipe.get("rebuy"), "live": recipe.get("live"), "cash_rate_pct": recipe.get("cash_rate_pct"),
            "tail_pct": recipe.get("tail_pct"), "n_cells": len(cells), "n_plans": len(plans), "n_rebuy": len(rebuy), "n_names": len(names),
            "book_ids": book_ids, "named_ids": named, "missing_ids": missing, "joins": used,
            "day_state": dict(recipe.get("day_state") or {}, live=dlive) if recipe.get("day_state") else None, "n_day_cells": len(dcells)}
    return {"spec": spec, "cells": cells, "plans": plans, "rebuy": rebuy, "rebuy_months": rebuy_months, "names": names,
            "day_cells": dcells, "day_states": dstates}


# --- write -------------------------------------------------------------------------------------------------------


def highlight_lines(payload: Mapping[str, Any]) -> list[str]:
    spec = payload["spec"]
    fr = spec["frame"]
    out = [f"dip lab {spec['day']}: store {fr['first']}..{fr['last']} ({fr['days']} days, {fr['floor_rows']} floor name-days); "
           f"depth = close vs the {spec['window_files']}-file high; cells {spec['n_cells']}, plan rows {spec['n_plans']}, rebuy rows {spec['n_rebuy']}"]
    ds = spec.get("day_state") or {}
    live = ds.get("live") or {}
    if live:
        hs = [int(h) for h in ds.get("horizons_days") or [7, 28]]
        out.append(f"day state {live.get('day')}: {live.get('class')} (median floor name {live.get('m_all')}%, AI cluster {live.get('m_ai')}%, the rest "
                   f"{live.get('m_other')}%; an in-session file reads the move so far); store days per class {live.get('class_days')}")
        out.append(f"  {live.get('class')} cells, all volumes (move 1 = fell most in its cluster that day): cluster move "
                   + " ".join(f"fx_{h} (t, days+%)" for h in hs) + " n_days")
        for c in payload.get("day_cells") or []:
            if c["day_class"] == live.get("class") and c["vol_bin"] == "all":
                out.append(f"    {c['cluster']:5s} {c['move_bin']} " + " ".join(f"{c.get(f'fx_{h}')} ({c.get(f't_{h}')}, {c.get(f'days_pos_{h}')})" for h in hs)
                           + f" n={c['n_days']}")
    out.append("depth cells, estimates all: cluster depth n_28 fx_28 hit_28 p_up/p_dn_28 m+ | fx_56 m+")
    for c in payload["cells"]:
        if c["est"] == "all" and c["cluster"] in ("ai", "other") and c["depth"] != "all":
            out.append(f"  {c['cluster']:5s} {c['depth']:6s} n={c.get('n_28')} fx28={c.get('fx_28')} hit={c.get('hit_28')} "
                       f"up/dn={c.get('p_up_28')}/{c.get('p_dn_28')} m+={c.get('m_pos_28')}/{c.get('m_n_28')} | fx56={c.get('fx_56')} m+={c.get('m_pos_56')}/{c.get('m_n_56')}")
    out.append("entry plans (estimates all), 56 days: cluster plan n mean med hit q10 q90")
    for p in payload["plans"]:
        if p["est"] == "all" and p["h"] == 56 and p["cluster"] in ("ai", "other"):
            out.append(f"  {p['cluster']:5s} {p['plan']:17s} n={p['n']} mean={p['mean']} med={p['med']} hit={p['hit']} q10/q90={p['q10']}/{p['q90']}"
                       + (f" rungs={p.get('rungs_mean')} all={p.get('all_rungs_pct')}%" if p.get("rungs_mean") is not None else "")
                       + (f" off_low={p.get('off_low_med')}" if p.get("off_low_med") is not None else ""))
    out.append("sell and rebuy vs hold (estimates all, 28 days): trigger level cluster n hold | out rebuy_10 (fill) rebuy_15 (fill) miss_15")
    for x in payload["rebuy"]:
        if x["est"] == "all" and x["h"] == 28 and x["cluster"] in ("ai", "other"):
            out.append(f"  {x['trigger']} {x['level']:g} {x['cluster']:5s} n={x['n']} hold={x['hold']} | out={x['out']} "
                       f"rb10={x.get('rebuy_10')} ({x.get('fill_10')}%) rb15={x.get('rebuy_15')} ({x.get('fill_15')}%) miss15={x.get('miss_15')}")
    out.append("Book and named lines: depth, cell record now, rung prices (record), trigger and rebuy prices (record)")
    rungs = [f"{float(d):g}" for d in (spec.get("live") or {}).get("rungs_pct") or [20, 30, 40, 50]]
    for n in payload["names"]:
        if not (n.get("in_book") or n.get("named")):
            continue
        if not n.get("in_store"):
            out.append(f"  {n['symbol']}: not on the store's newest day")
            continue
        rung_txt = " ".join(f"-{d}%={n.get(f'rung_{d}_px')}({n.get(f'rung_{d}_fx_28')})" for d in rungs)
        trig = (f" trigger={n['trigger']}: rebuy -10%={n.get('rebuy_10_px')} rb10={n.get('rb_10')} fill={n.get('rb_fill_10')}%, "
                f"-15%={n.get('rebuy_15_px')} rb15={n.get('rb_15')} fill={n.get('rb_fill_15')}% (hold {n.get('rb_hold')}, n {n.get('rb_n')})"
                if n.get("trigger") else " trigger=none")
        day_txt = (f" | day {n.get('day_move_bin')} vol {n.get('day_vol_bin')}: fx7={n.get('day_fx_7')} (t {n.get('day_t_7')}) "
                   f"fx28={n.get('day_fx_28')} (t {n.get('day_t_28')}) n={n.get('day_n_days')}" if n.get("day_class") else "")
        out.append(f"  {n['symbol']} {n.get('cluster')} close={n.get('close')} hi60={n.get('hi60')} dd60={n.get('dd60')} est={n.get('est_dir')} "
                   f"cell fx28={n.get('cell_fx_28')} hit={n.get('cell_hit_28')} | rungs {rung_txt} |{trig}{day_txt}")
    return out


def write_dip_lab(payload: Mapping[str, Any], out_dir: str | Path) -> dict[str, Any]:
    from generic_utils.run_export import write_run_export

    spec = payload["spec"]
    fr = spec["frame"]
    plans, rb = spec.get("plans") or {}, spec.get("rebuy") or {}
    notes = [
        f"Store {fr['first']}..{fr['last']} ({fr['days']} days), floor name-days {fr['floor_rows']} (recipe floor); depth = close vs the highest close of "
        f"the last {spec['window_files']} files inside one split_seq (at least the recipe's min_files seen); cluster = {spec.get('cluster', {}).get('label')}.",
        f"cells: depth bucket x cluster (all / ai / other) x estimates (up = eps_rev_3m > 0, down = at or under 0, all); per horizon h: fwd_h raw mean (clipped), "
        f"med_h, fx_h = mean excess over the day's floor median, hit_h = share with fx > 0, q10_h / q90_h raw, p_up_h / p_dn_h = odds of a raw "
        f"+{spec.get('tail_pct')}% / -{spec.get('tail_pct')}%, t_h over non-overlapping calendar blocks of h days (n_blk_h), m_pos_h of m_n_h months with a "
        "positive mean, fx_h_h1 / _h2 the store's halves. Name-days overlap: the day, not the row, is the unit of the t.",
        f"plans: episodes = the first close {plans.get('entry_pct')}% under the 60-file high (none in the prior {plans.get('gap_files')} files). single = buy that "
        f"close; ladder = equal-dollar resting buys at {plans.get('rungs_pct')}% under the high at the trigger (the first at the trigger close, the rest filled "
        "at the limit on the first close at or under it): ladder_deployed = return on the dollars that filled, ladder_committed = on all the rungs (unfilled "
        f"rungs earn the cash rate {spec.get('cash_rate_pct')}%/yr); knife = the first close {plans.get('knife_pct')}% under the high; bounce = the first close "
        f"over the prior {plans.get('confirm_files')} closes while still {plans.get('confirm_max_dd_pct')}% under the high (off_low_med = how far off the low it bought).",
        f"rebuy: triggers loser {rb.get('loser_pct')} (first close X% under the 20-file high) and bounce {rb.get('bounce_pct')} ({rb.get('bounce_dd_pct')}%+ "
        "under the 60-file high, first close Y% over the 20-file low). hold = the raw return; out = sell and keep cash minus hold; rebuy_b = sell, rest a buy b% "
        "lower (filled at the limit on the first close at or under it, else cash) minus hold; fill_b = share filled; win_b = share ahead of hold; miss_b = the "
        "mean when it did not fill; reclaim = buy back on the first close at or over the sale price. rebuy_months: the same per month of the trigger.",
        "names: the newest store day's floor names plus the Book and named ids. rung_<d>_px = the 60-file high x (1 - d%); rung_<d>_gap_pct = that price vs "
        "the close; rung_<d>_fx_28 / _56 = the record of the depth bucket the rung lands in (same cluster and estimates); cell_* = the record of today's cell; "
        "trigger = the trigger state today (largest level met; a state can be days old, while the record is of first crossings); rebuy_<b>_px = the close x "
        "(1 - b%); rb_* = that trigger's plan record at rb_h days.",
        "The store is young and holds few independent AI drawdowns: frequencies with n and months, direction not proof. No ranking, no composite, no course, no size.",
    ]
    ds = spec.get("day_state") or {}
    if ds:
        notes.append(
            f"day_states: per store day the floor's median {ds.get('move_field')}, the AI cluster's (m_ai) and the rest's (m_other), and day_class = the first "
            f"recipe class the day meets ({', '.join(str(c.get('key')) for c in ds.get('classes') or [])}; bounds in the recipe). day_cells: class x cluster x "
            f"move bin (1 = fell most among its cluster that day, of {ds.get('move_bins')}) x volume bin ({ds.get('volume_field')} among all floor names that day, "
            f"1 = lightest, of {ds.get('volume_bins')}; and all): fx_h = mean over days of the day's mean excess over the floor median, t_h over non-overlapping "
            f"calendar blocks of h days, days_pos_h = % of days with a positive mean; cells with fewer than {ds.get('min_days')} days are left out. names day_*: "
            "today's class, bins and the record of that cell (the volume cell when present, else all volumes). The newest file can be an in-session scan.")
    exported = write_run_export(out_dir, tool="generic_utils.dip_lab",
                                tables={k: payload.get(k) or [] for k in ("names", "cells", "plans", "rebuy", "rebuy_months", "day_cells", "day_states")},
                                sources={"pack": spec["pack"], "store": spec["store"]}, notes=notes, extra={"spec": spec},
                                duckdb_name="dip_lab.duckdb")
    hl = Path(out_dir) / "highlights.log"
    hl.write_text("\n".join(highlight_lines(payload)) + "\n", encoding="utf-8")
    exported["highlights"] = hl.as_posix()
    return exported


def dip_lab_local_main() -> None:
    from generic_utils.brief_history import latest_pack_dir

    pack = latest_pack_dir(REPO_ROOT / "logs" / "tradingview_analysis" / "operator_briefing" / "runs")
    if pack is None:
        raise SystemExit("No briefing_pack_* folder found")
    print(write_dip_lab(build_dip_lab(pack), pack / "dip_lab"))


if __name__ == "__main__":
    dip_lab_local_main()
