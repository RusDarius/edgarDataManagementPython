"""Basket lab: which groupings of stocks led later returns, by how much, and is it worth the risk.

A basket is the set of floor names that meet a condition on a store day, held equal-weight to each horizon and
measured against the floor's equal-weight mean that day (clipped returns, the store's split-safe labels):

- named baskets (recipe ``named``): index-style eligibility rules (S&P 500 / 400 / 600-like cap, GAAP profit, float
  and liquidity; names that just crossed a cap line; top-1000 / next-2000 by cap), classic factor screens and
  outside-flow events, each one SQL condition;
- mined baskets: every leg (a feature's bottom / top fifth that day, an outside event, a size tier, a sector), every
  pair of legs from different sources, and triples grown from the strongest pairs (beam). Chosen on the discovery
  dates, judged on the held-out later dates (a purge of one horizon between them), Benjamini-Hochberg q over every
  basket tested at that horizon; ``lift`` says whether a pair / triple beat its own legs.

Per basket and horizon: names per date, mean excess and raw return, Newey-West t (lag = the horizon's overlap in
formation steps), the annualised excess, hit share, the share of names with a big move up / down, halves, months,
discovery / holdout. ``high`` marks a basket whose annualised excess clears the recipe hurdle in full and half of it
in the holdout (long or short side). Statuses follow field mining (CONFIRMED / REPLICATED / UNCONFIRMED / NOISE).

What it does not do: no 0-100, no blended rank, no trade, no size. One store (March-December 2026, mostly one regime):
a CONFIRMED basket is a candidate to watch in the next months, and the live table lists who is in it today.
Knobs: config/generic_utils/basket_lab.json. Data: the panel store (features, panel, labels) and, when built, the
outside-flow store (generic_utils/outside_flow.py).
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

from generic_utils.field_mining import bh_qvalues, p_from_t, status_of
from generic_utils.series import qident

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RECIPE = REPO_ROOT / "config" / "generic_utils" / "basket_lab.json"
DEFAULT_OUT = REPO_ROOT / "logs" / "tradingview_analysis" / "basket_lab"

_RAW = ("type", "eps_ttm", "eps_last_q", "avgvol30", "float_pct")


def load_recipe(path: str | Path | None = None) -> dict[str, Any]:
    return json.loads(Path(path or DEFAULT_RECIPE).read_text(encoding="utf-8"))


def default_out_dir() -> Path:
    return DEFAULT_OUT / datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")


def _r(value: Any, digits: int = 3) -> float | None:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(v) or math.isinf(v) else round(v, digits)


def _knob(recipe: Mapping[str, Any], key: str, default: float) -> float:
    """A numeric recipe knob; only a missing / null value takes the default (0 is a setting, not a gap)."""
    value = recipe.get(key)
    return float(default if value is None else value)


# --- frame --------------------------------------------------------------------------------------------------


def formation_days(con: Any, step: int) -> list[Any]:
    """Every ``step``-th store day counted back from the newest (the newest day is always in)."""
    days = [r[0] for r in con.execute("SELECT DISTINCT as_of FROM st.features ORDER BY as_of").fetchall()]
    return sorted(days[::-1][:: max(1, int(step))])


def build_frame(con: Any, recipe: Mapping[str, Any], store_recipe: Mapping[str, Any], days: Sequence[Any],
                horizons: Sequence[str], outside: bool) -> dict[str, Any]:
    """TEMP tables ``frame`` (floor rows of the formation days, raw fields, labels, outside features) and ``ranked``
    (frame plus ``<feature>_pr``, the day's percent rank). Returns the quintile feature list."""
    from generic_utils.panel_store import feature_names

    floor = dict(recipe.get("store_floor") or {})
    exch = list(floor.get("exchanges") or ["NASDAQ", "NYSE", "AMEX"])
    types = list(floor.get("types") or ["stock", "dr"])
    feats = feature_names(store_recipe)
    have = {r[0] for r in con.execute("SELECT column_name FROM information_schema.columns WHERE table_catalog = 'st' "
                                      "AND table_name = 'features'").fetchall()}
    feats = [f for f in feats if f in have]
    out_cols: list[str] = []
    if outside:
        out_cols = [r[0] for r in con.execute("SELECT column_name FROM information_schema.columns WHERE table_catalog = 'ofl' "
                                              "AND table_name = 'features'").fetchall() if r[0] not in ("as_of", "symbol", "cik")]
    labels = [f"l.fwd_{h}" for h in horizons]
    con.execute("CREATE OR REPLACE TEMP TABLE days AS SELECT unnest(?::DATE[]) AS as_of", [list(days)])
    raw = ", ".join(f"p.{qident(c)}" for c in _RAW)
    oselect = (", " + ", ".join(f"o.{qident(c)}" for c in out_cols)) if out_cols else ""
    ojoin = "LEFT JOIN ofl.features o USING (as_of, symbol)" if out_cols else ""
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE frame AS
        WITH lagged AS (
            SELECT as_of, symbol, lag(mcap, 20) OVER (PARTITION BY symbol ORDER BY as_of) AS mcap_lag20 FROM st.features),
        ranks AS (
            SELECT as_of, symbol, rank() OVER (PARTITION BY as_of ORDER BY mcap DESC) AS cap_rank
            FROM st.panel WHERE type = 'stock' AND split_part(symbol, ':', 1) IN ({', '.join('?' for _ in exch)}) AND mcap > 0)
        SELECT f.as_of, f.symbol, f.ind, f.sector, f.mcap, f.close, {', '.join('f.' + qident(c) for c in feats)}, {raw},
               lg.mcap_lag20, rk.cap_rank,
               CASE WHEN f.mcap > 0 AND p.avgvol30 > 0 AND f.close > 0
                    THEN p.avgvol30 * f.close * 252 / (f.mcap * coalesce(nullif(p.float_pct, 0), 100) / 100) END AS liq_ratio,
               {', '.join(labels)}{oselect}
        FROM st.features f JOIN days USING (as_of)
        JOIN st.panel p USING (as_of, symbol)
        LEFT JOIN st.labels l USING (as_of, symbol)
        LEFT JOIN lagged lg USING (as_of, symbol)
        LEFT JOIN ranks rk USING (as_of, symbol)
        {ojoin}
        WHERE f.mcap >= ? AND split_part(f.symbol, ':', 1) IN ({', '.join('?' for _ in exch)})
          AND p.type IN ({', '.join('?' for _ in types)})
        ORDER BY f.as_of, f.symbol""", exch + [float(floor.get("min_market_cap_usd") or 0)] + exch + types)
    excl = set(recipe.get("quintile_exclude") or [])
    qfeats = [f for f in feats if f not in excl]
    qfeats += [c for c in recipe.get("quintile_outside") or [] if c in out_cols]
    pr = [f"CASE WHEN {qident(f)} IS NOT NULL THEN percent_rank() OVER (PARTITION BY as_of, {qident(f)} IS NULL "
          f"ORDER BY {qident(f)}) END AS {qident(f + '_pr')}" for f in qfeats]
    con.execute(f"CREATE OR REPLACE TEMP TABLE ranked AS SELECT frame.*, {', '.join(pr)} FROM frame ORDER BY as_of, symbol")
    return {"features": feats, "quintile": qfeats, "outside": out_cols}


def leg_specs(con: Any, recipe: Mapping[str, Any], frame: Mapping[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    """Mined legs: (name, sql, source). A leg whose columns the frame lacks is dropped and reported."""
    cols = {r[0] for r in con.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'ranked'").fetchall()}
    q = float(recipe.get("quintile") or 0.2)
    legs: list[dict[str, Any]] = []
    for f in frame["quintile"]:
        legs.append({"name": f"{f}:lo", "sql": f"{qident(f + '_pr')} <= {q}", "source": f, "kind": "quintile"})
        legs.append({"name": f"{f}:hi", "sql": f"{qident(f + '_pr')} >= {1 - q}", "source": f, "kind": "quintile"})
    dropped = []
    for name, cond in (recipe.get("event_legs") or {}).items():
        if _columns_ok(con, cond):
            legs.append({"name": name, "sql": cond, "source": f"event:{name}", "kind": "event"})
        else:
            dropped.append(name)
    for name, cond in (recipe.get("size_legs") or {}).items():
        legs.append({"name": name, "sql": cond, "source": "size", "kind": "size"})
    if recipe.get("sector_legs") and "sector" in cols:
        for (sector,) in con.execute("SELECT DISTINCT sector FROM ranked WHERE sector IS NOT NULL ORDER BY 1").fetchall():
            legs.append({"name": f"sector:{sector}", "sql": f"sector = '{str(sector).replace(chr(39), chr(39) * 2)}'",
                         "source": "sector", "kind": "sector"})
    return legs, dropped


def _columns_ok(con: Any, cond: str) -> bool:
    try:
        con.execute(f"SELECT count(*) FROM ranked WHERE {cond} LIMIT 1").fetchone()
        return True
    except Exception:  # noqa: BLE001 - a condition on a column this frame lacks (no outside store) is skipped
        return False


def condition_matrix(con: Any, conditions: Sequence[str]) -> Any:
    """rows x conditions booleans (NULL = False), rows in ``ranked`` order."""
    import numpy as np

    out = np.zeros((con.execute("SELECT count(*) FROM ranked").fetchone()[0], len(conditions)), dtype=bool)
    for start in range(0, len(conditions), 200):
        chunk = conditions[start:start + 200]
        sql = ", ".join(f"coalesce(({c}), false) AS c{i}" for i, c in enumerate(chunk))
        data = con.execute(f"SELECT {sql} FROM ranked ORDER BY as_of, symbol").fetchnumpy()
        for i in range(len(chunk)):
            out[:, start + i] = np.asarray(data[f"c{i}"], dtype=bool)
    return out


# --- statistics ---------------------------------------------------------------------------------------------


def nw_t_columns(E: Any, lag: int) -> tuple[Any, Any, Any]:
    """(mean, Newey-West t, n) per column of a dates x candidates matrix (NaN = no basket that date)."""
    import numpy as np

    M = ~np.isnan(E)
    n = M.sum(axis=0).astype(float)
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = np.where(n > 0, np.nansum(E, axis=0) / np.maximum(n, 1), np.nan)
        D = np.where(M, E - mean, 0.0)
        var = (D * D).sum(axis=0) / np.maximum(n, 1)
        for k in range(1, max(0, int(lag)) + 1):
            if k >= E.shape[0]:
                break
            var = var + 2.0 * (1.0 - k / (lag + 1.0)) * (D[k:] * D[:-k]).sum(axis=0) / np.maximum(n, 1)
        t = np.where((n >= 3) & (var > 0), mean / np.sqrt(np.maximum(var, 1e-300) / np.maximum(n, 1)), np.nan)
    return mean, t, n


def annualise(mean_pct: Any, days: int) -> Any:
    import numpy as np

    with np.errstate(invalid="ignore"):
        return (np.power(1.0 + np.asarray(mean_pct, dtype=float) / 100.0, 365.0 / days) - 1.0) * 100.0


def day_blocks(day_index: Any) -> list[tuple[int, int]]:
    """(start, stop) row ranges per formation day (rows sorted by day)."""
    import numpy as np

    cuts = np.flatnonzero(np.diff(day_index)) + 1
    starts = np.concatenate([[0], cuts])
    stops = np.concatenate([cuts, [len(day_index)]])
    return list(zip(starts.tolist(), stops.tolist()))


def outcome(y: Any, blocks: Sequence[tuple[int, int]], clip: Sequence[float], big: float, *,
            day_index: Any = None, ind: Any = None, sector: Any = None, min_group: int = 5) -> dict[str, Any]:
    """Per row: clipped raw, excess vs the day's floor mean, excess vs the day's industry mean (``exi``: the sector's
    when the industry has fewer than ``min_group`` labelled names, else the floor's), valid mask, big-up / big-down
    flags, beat flag."""
    import numpy as np

    y = np.clip(np.asarray(y, dtype=float), clip[0], clip[1])
    valid = ~np.isnan(y)
    floor = np.full(len(y), np.nan)
    floor_day = []
    for s, e in blocks:
        v = valid[s:e]
        m = float(np.mean(y[s:e][v])) if v.any() else np.nan
        floor[s:e] = m
        floor_day.append(m)
    ex = y - floor
    bench = floor.copy()
    if day_index is not None and ind is not None:
        import pandas as pd

        frame = pd.DataFrame({"d": day_index, "ind": ind, "sec": sector if sector is not None else ind, "y": y})
        for key in ("sec", "ind"):  # the industry overwrites the sector where it is wide enough
            g = frame.groupby(["d", key])["y"]
            mean, n = g.transform("mean").to_numpy(), g.transform("count").to_numpy()
            use = (n >= min_group) & frame[key].notna().to_numpy()
            bench = np.where(use, mean, bench)
    exi = y - bench
    return {"raw": np.where(valid, y, 0.0), "ex": np.where(valid, ex, 0.0), "exi": np.where(valid, exi, 0.0),
            "valid": valid.astype(float), "up": (valid & (y >= big)).astype(float), "dn": (valid & (y <= -big)).astype(float),
            "beat": (valid & (ex > 0)).astype(float), "floor_day": np.array(floor_day)}


def day_sums(A: Any, B: Any | None, oc: Mapping[str, Any], blocks: Sequence[tuple[int, int]]) -> dict[str, Any]:
    """Per day, for every column pair (A col, B col) - or every A column when B is None - the names, and the sums of
    excess, raw, beat, big up, big down over names in both. Shapes: days x a (x b)."""
    import numpy as np

    keys = ("valid", "ex", "exi", "raw", "beat", "up", "dn")
    out = {k: [] for k in keys}
    for s, e in blocks:
        a = A[s:e].astype(np.float32)
        if B is None:
            for k in keys:
                out[k].append(oc[k][s:e].astype(np.float32) @ a)
        else:
            b = B[s:e].astype(np.float32)
            for k in keys:
                out[k].append((a * oc[k][s:e, None].astype(np.float32)).T @ b)
    return {k: np.stack(v).astype(float) for k, v in out.items()}


def summarize(S: Mapping[str, Any], *, min_names: int, disc: Any, hold: Any, months: Any, h_days: int, lag: int,
              min_share: float) -> dict[str, Any]:
    """Statistics per candidate from day sums (days x ...). Arrays come back flat over the candidate axes."""
    import warnings

    import numpy as np

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # all-NaN columns (a basket never filled) stay NaN
        return _summarize(S, min_names=min_names, disc=disc, hold=hold, months=months, h_days=h_days, lag=lag,
                          min_share=min_share, np=np)


def _summarize(S: Mapping[str, Any], *, min_names: int, disc: Any, hold: Any, months: Any, h_days: int, lag: int,
               min_share: float, np: Any) -> dict[str, Any]:
    shape = S["valid"].shape[1:]
    flat = {k: v.reshape(v.shape[0], -1) for k, v in S.items()}
    n = flat["valid"]
    ok = n >= min_names
    with np.errstate(invalid="ignore", divide="ignore"):
        E = np.where(ok, flat["ex"] / np.maximum(n, 1), np.nan)
        EI = np.where(ok, flat["exi"] / np.maximum(n, 1), np.nan)
        R = np.where(ok, flat["raw"] / np.maximum(n, 1), np.nan)
        hit = np.where(ok, flat["beat"] / np.maximum(n, 1), np.nan)
        up = np.where(ok, flat["up"] / np.maximum(n, 1), np.nan)
        dn = np.where(ok, flat["dn"] / np.maximum(n, 1), np.nan)
        names = np.where(ok, n, np.nan)
    m_all, t_all, n_all = nw_t_columns(E, lag)
    m_d, t_d, n_d = nw_t_columns(E[disc], lag)
    m_h, t_h, n_h = nw_t_columns(E[hold], lag)
    m_i, t_i, _ = nw_t_columns(EI, lag)
    valid_days = np.flatnonzero(~np.isnan(E).all(axis=1))
    half = len(valid_days) // 2
    first, second = valid_days[:half], valid_days[half:]
    with np.errstate(invalid="ignore"):
        h1 = np.nanmean(E[first], axis=0) if len(first) else np.full(E.shape[1], np.nan)
        h2 = np.nanmean(E[second], axis=0) if len(second) else np.full(E.shape[1], np.nan)
        month_ids = np.unique(months)
        mm = np.stack([np.nanmean(np.where(months[:, None] == mid, E, np.nan), axis=0) for mid in month_ids])
        months_n = (~np.isnan(mm)).sum(axis=0)
        months_pos = (mm > 0).sum(axis=0)
        months_neg = (mm < 0).sum(axis=0)
    enough = (n_d >= min_share * max(1, len(disc))) & (n_h >= min_share * max(1, len(hold)))
    return {"shape": shape, "mean": m_all, "t": t_all, "days": n_all, "mean_disc": m_d, "t_disc": t_d, "days_disc": n_d,
            "mean_hold": m_h, "t_hold": t_h, "days_hold": n_h, "raw": np.nanmean(R, axis=0), "names": np.nanmean(names, axis=0),
            "hit": np.nanmean(hit, axis=0), "up": np.nanmean(up, axis=0), "dn": np.nanmean(dn, axis=0),
            "half1": h1, "half2": h2, "months": months_n, "months_pos": months_pos, "months_neg": months_neg,
            "ann": annualise(m_all, h_days), "ann_hold": annualise(m_h, h_days), "enough": enough, "E": E, "month_means": mm,
            "mean_ind": m_i, "t_ind": t_i, "ann_ind": annualise(m_i, h_days),
            "month_ids": month_ids}


# --- driver -------------------------------------------------------------------------------------------------


def run(recipe: Mapping[str, Any] | None = None, *, store: str | Path | None = None, outside_store: str | Path | None = None,
        horizons: Sequence[str] | None = None, mine: bool = True, printer: Any = print) -> dict[str, Any]:
    import duckdb
    import numpy as np

    from generic_utils.outside_flow import load_recipe as load_outside_recipe, store_path as outside_path
    from generic_utils.panel_store import default_store_path, horizon_specs, load_store_recipe

    recipe = dict(recipe or load_recipe())
    store_recipe = load_store_recipe()
    store = Path(store) if store else default_store_path(store_recipe)
    hs = list(horizons or recipe.get("horizons") or ["28d"])
    specs = {str(h["name"]): h for h in horizon_specs(store_recipe, hs)}
    hs = [h for h in hs if h in specs]
    con = duckdb.connect()
    con.execute(f"ATTACH '{Path(store).as_posix()}' AS st (READ_ONLY)")
    outside = False
    ofl = Path(outside_store) if outside_store else outside_path(load_outside_recipe())
    if recipe.get("outside_flow", True) and ofl.exists():
        try:
            con.execute(f"ATTACH '{ofl.as_posix()}' AS ofl (READ_ONLY)")
            outside = bool(con.execute("SELECT count(*) FROM information_schema.tables WHERE table_catalog = 'ofl' "
                                       "AND table_name = 'features'").fetchone()[0])
        except Exception as exc:  # noqa: BLE001 - a locked or missing outside store: the run goes on without it
            printer(f"outside flow not attached: {exc}")
    step = int(recipe.get("step_files") or 2)
    days = formation_days(con, step)
    frame = build_frame(con, recipe, store_recipe, days, hs, outside)
    legs, dropped = leg_specs(con, recipe, frame)
    named = {k: dict(v) for k, v in (recipe.get("named") or {}).items()}
    named_ok = {k: v for k, v in named.items() if _columns_ok(con, v["where"])}
    keys = con.execute("SELECT as_of, symbol FROM ranked ORDER BY as_of, symbol").fetchnumpy()
    groups = {k: [None if v is None else str(v) for v in col.tolist()] for k, col in
              con.execute("SELECT ind, sector FROM ranked ORDER BY as_of, symbol").fetchnumpy().items()}
    day_vals = keys["as_of"]
    uniq, day_index = np.unique(day_vals, return_inverse=True)
    blocks = day_blocks(day_index)
    months = np.array([str(np.datetime64(d, "M")) for d in uniq])
    L = condition_matrix(con, [leg["sql"] for leg in legs])
    N = condition_matrix(con, [v["where"] for v in named_ok.values()]) if named_ok else np.zeros((len(day_index), 0), bool)
    printer(f"basket lab: {len(uniq)} formation days (every {step} files) {str(uniq[0])[:10]}..{str(uniq[-1])[:10]}, "
            f"{len(day_index)} rows, {len(legs)} legs, {len(named_ok)} named baskets, outside={'yes' if outside else 'no'}")
    clip = list(recipe.get("clip_pct") or [-90, 300])
    min_names = int(_knob(recipe, "min_names", 8))
    min_share = _knob(recipe, "min_date_share", 0.5)
    q_max = _knob(recipe, "q_max", 0.10)
    hurdle = _knob(recipe, "hurdle_ann_pct", 15)
    results: dict[str, Any] = {"named": [], "mined": [], "months": [], "live": [], "legs": [], "walkforward": []}
    sources = [leg["source"] for leg in legs]
    keep_for_live: list[tuple[str, str, list[int], str]] = []
    for h in hs:
        spec = specs[h]
        h_days, h_files = int(spec["days"]), int(spec["files"])
        lag = max(0, math.ceil(h_files / step) - 1)
        y = con.execute(f"SELECT fwd_{h} FROM ranked ORDER BY as_of, symbol").fetchnumpy()[f"fwd_{h}"]
        y = np.asarray(np.ma.filled(np.ma.masked_invalid(np.ma.asarray(y, dtype=float)), np.nan), dtype=float)
        oc = outcome(y, blocks, clip, float((recipe.get("big_move_pct") or {}).get(h, 20)), day_index=day_index,
                     ind=groups["ind"], sector=groups["sector"], min_group=int(_knob(recipe, "ind_min_n", 5)))
        labelled = np.flatnonzero(~np.isnan(oc["floor_day"]))
        cut = int(round(len(labelled) * (1.0 - _knob(recipe, "holdout_share", 0.42))))
        purge = lag + 1
        disc, hold = labelled[: max(cut - purge, 0)], labelled[cut:]
        hold_indep = len(hold) * step / max(h_files, 1)
        judge = dict(q_max=q_max, hurdle=hurdle, hold_indep=hold_indep, hold_min_indep=_knob(recipe, "hold_min_indep", 3),
                     t_hold_min=_knob(recipe, "t_hold_min", 1.5))
        common = dict(min_names=min_names, disc=disc, hold=hold, months=months, h_days=h_days, lag=lag, min_share=min_share)
        base = {"horizon": h, "h_days": h_days, "floor_raw": _r(np.nanmean(oc["floor_day"])), "hold_indep": _r(hold_indep, 1),
                "disc_days": len(disc), "hold_days": len(hold)}
        # named baskets
        if N.shape[1]:
            st = summarize(day_sums(N, None, oc, blocks), **common)
            qn = bh_qvalues([p_from_t(_r(t, 6)) if ok else None for t, ok in zip(st["t_disc"], st["enough"])])
            for i, (name, spec_n) in enumerate(named_ok.items()):
                results["named"].append({**base, **_row(st, i, qn[i], **judge),
                                         "basket": name, "family": spec_n.get("family"), "legs": spec_n["where"]})
                results["months"].extend(_month_rows(st, i, h, name))
        if not mine:
            continue
        # single legs
        s1 = summarize(day_sums(L, None, oc, blocks), **common)
        single_mean = s1["mean"]
        rows: list[dict[str, Any]] = []
        cand_p: list[float | None] = []
        for i, leg in enumerate(legs):
            rows.append({"kind": "single", "idx": (i,), "st": ("s1", i)})
            cand_p.append(p_from_t(_r(s1["t_disc"][i], 6)) if s1["enough"][i] else None)
        # pairs
        s2 = summarize(day_sums(L, L, oc, blocks), **common)
        m = len(legs)
        pair_ok = np.zeros((m, m), bool)
        iu = np.triu_indices(m, 1)
        for a, b in zip(*iu):
            if sources[a] != sources[b]:
                pair_ok[a, b] = True
        enough2 = s2["enough"].reshape(m, m) & pair_ok
        for a, b in zip(*np.nonzero(enough2)):
            rows.append({"kind": "pair", "idx": (int(a), int(b)), "st": ("s2", int(a) * m + int(b))})
            cand_p.append(p_from_t(_r(s2["t_disc"][int(a) * m + int(b)], 6)))
        # triples from the strongest pairs (both signs)
        t2 = np.where(enough2.ravel(), np.abs(np.nan_to_num(s2["t_disc"], nan=0.0)), 0.0)
        beam = [int(k) for k in np.argsort(-t2)[: int(recipe.get("beam_pairs") or 300)] if t2[k] > 0]
        s3 = None
        if beam and int(recipe.get("max_legs") or 3) >= 3:
            P = np.stack([L[:, k // m] & L[:, k % m] for k in beam], axis=1)
            s3 = summarize(day_sums(P, L, oc, blocks), **common)
            seen: set[tuple[int, ...]] = set()
            for bi, k in enumerate(beam):
                a, b = k // m, k % m
                for c in range(m):
                    if sources[c] in (sources[a], sources[b]):
                        continue
                    key = tuple(sorted((a, b, c)))
                    j = bi * m + c
                    if key in seen or not s3["enough"][j]:
                        continue
                    seen.add(key)
                    rows.append({"kind": "triple", "idx": key, "st": ("s3", j)})
                    cand_p.append(p_from_t(_r(s3["t_disc"][j], 6)))
        wf_names = [leg["name"] for leg in legs] + [f"{legs[a]['name']} & {legs[b]['name']}" for a, b in zip(*np.nonzero(pair_ok))]
        wf_E = np.concatenate([s1["E"], s2["E"][:, pair_ok.ravel()]], axis=1)
        wf_legs = [(i,) for i in range(m)] + [(int(a), int(b)) for a, b in zip(*np.nonzero(pair_ok))]
        results.setdefault("walkforward", []).extend(walk_forward(
            wf_E, wf_names, wf_legs, uniq, h=h, h_days=h_days, lag=lag, hurdle=hurdle, k=int(_knob(recipe, "wf_k", 10)),
            min_known=int(_knob(recipe, "wf_min_known_days", 20)), per_leg=int(_knob(recipe, "wf_per_leg", 2)),
            t_min=_knob(recipe, "wf_t_min", 2.0)))
        qv = bh_qvalues(cand_p)
        stats = {"s1": s1, "s2": s2, "s3": s3}
        built = []
        for row, q in zip(rows, qv):
            st_name, j = row["st"]
            rec = {**base, **_row(stats[st_name], j, q, **judge)}
            idx = row["idx"]
            rec["legs"] = " & ".join(legs[i]["name"] for i in idx)
            rec["kind"] = row["kind"]
            if len(idx) > 1:
                sign = 1.0 if (rec["mean_ex"] or 0) >= 0 else -1.0
                best = max(sign * float(single_mean[i]) for i in idx if not math.isnan(single_mean[i])) if any(
                    not math.isnan(single_mean[i]) for i in idx) else None
                rec["leg_best"] = _r(sign * best) if best is not None else None
                rec["lift"] = _r(sign * (rec["mean_ex"] or 0) - best) if best is not None else None
            rec["_idx"] = idx
            rec["_st"] = row["st"]
            built.append(rec)
        tested = len(built)
        keep = [r for r in built if r["status"] != "NOISE" or r["high"]]
        keep.sort(key=lambda r: (-(r["high"] is not None), -abs(r["t"] or 0)))
        top_n = int(recipe.get("top_n") or 40)
        noise = sorted((r for r in built if r not in keep), key=lambda r: -abs(r["t"] or 0))[:top_n]
        printer(f"  {h}: {tested} baskets tested (singles {len(legs)}, pairs {sum(1 for r in built if r['kind'] == 'pair')}, "
                f"triples {sum(1 for r in built if r['kind'] == 'triple')}); kept {len(keep)} not NOISE or high; "
                f"disc {len(disc)} / hold {len(hold)} days ({hold_indep:.1f} independent holdout windows)")
        reps = representatives(keep, L, float(recipe.get("dup_jaccard") or 0.5), top_n)
        for r in reps:
            keep_for_live.append((h, r["legs"], list(r["_idx"]), r["high"]))
        month_done: set[str] = set()
        for r in reps + keep[: 2 * top_n]:
            if r["legs"] in month_done:
                continue
            month_done.add(r["legs"])
            st_name, j = r["_st"]
            results["months"].extend(_month_rows(stats[st_name], j, h, r["legs"]))
        for r in keep + noise:
            r["tested"] = tested
            results["mined"].append({k: v for k, v in r.items() if not k.startswith("_")})
    results["legs"] = [{"leg": leg["name"], "kind": leg["kind"], "source": leg["source"], "sql": leg["sql"],
                        "names_today": int(L[day_index == len(uniq) - 1, i].sum())} for i, leg in enumerate(legs)]
    results["live"] = live_rows(con, L, N, list(named_ok), keep_for_live, day_index == len(uniq) - 1,
                                int(recipe.get("live_top") or 25))
    meta = {"store": Path(store).as_posix(), "outside": ofl.as_posix() if outside else None,
            "days": [str(uniq[0])[:10], str(uniq[-1])[:10]], "formation_days": len(uniq), "step_files": step,
            "rows": int(len(day_index)), "legs": len(legs), "legs_dropped": dropped,
            "named_dropped": sorted(set(named) - set(named_ok)), "horizons": hs, "hurdle_ann_pct": hurdle,
            "floor": recipe.get("store_floor")}
    con.close()
    return {"meta": meta, **results}


def _row(st: Mapping[str, Any], j: int, q: float | None, *, q_max: float, hurdle: float, hold_indep: float,
         hold_min_indep: float, t_hold_min: float) -> dict[str, Any]:
    """One basket's record. ``sector_bet``: the industry-neutral excess is under a third of the floor excess (or the
    other sign), so the basket mostly rode its industries. ``high`` needs the hurdle in full, half of it in the holdout
    and half of it industry-neutral, on the same side."""
    mean, mean_h, t_h = st["mean"][j], st["mean_hold"][j], st["t_hold"][j]
    status = status_of(q, _r(st["mean_disc"][j], 6), _r(mean_h, 6), _r(t_h, 6), q_max=q_max, t_hold_min=t_hold_min,
                       hold_indep=hold_indep, hold_min_indep=hold_min_indep)
    ann, ann_h, ann_i, mean_i = st["ann"][j], st["ann_hold"][j], st["ann_ind"][j], st["mean_ind"][j]
    sector_bet = None
    if not math.isnan(mean) and not math.isnan(mean_i) and mean != 0:
        sector_bet = bool(mean_i / mean < 1 / 3)
    high = None
    if not any(math.isnan(v) for v in (ann, ann_h, ann_i)):
        if ann >= hurdle and ann_h >= hurdle / 2 and ann_i >= hurdle / 2:
            high = "LONG"
        elif ann <= -hurdle and ann_h <= -hurdle / 2 and ann_i <= -hurdle / 2:
            high = "SHORT"
    return {"names": _r(st["names"][j], 1), "days": int(st["days"][j]), "mean_ex": _r(mean), "t": _r(st["t"][j], 2),
            "ann_ex": _r(ann, 1), "mean_ex_ind": _r(mean_i), "t_ind": _r(st["t_ind"][j], 2), "ann_ind": _r(ann_i, 1),
            "sector_bet": sector_bet, "mean_raw": _r(st["raw"][j]), "hit": _r(st["hit"][j]), "big_up": _r(st["up"][j]),
            "big_dn": _r(st["dn"][j]), "half1": _r(st["half1"][j]), "half2": _r(st["half2"][j]),
            "months": int(st["months"][j]), "months_pos": int(st["months_pos"][j]), "months_neg": int(st["months_neg"][j]),
            "ex_disc": _r(st["mean_disc"][j]), "t_disc": _r(st["t_disc"][j], 2), "q": _r(q, 4),
            "ex_hold": _r(mean_h), "t_hold": _r(t_h, 2), "ann_hold": _r(ann_h, 1), "status": status, "high": high}


def walk_forward(E: Any, names: Sequence[str], leg_sets: Sequence[tuple[int, ...]], days: Any, *, h: str, h_days: int,
                 lag: int, hurdle: float, k: int, min_known: int, per_leg: int, t_min: float) -> list[dict[str, Any]]:
    """The mining process out of sample. At the start of each month, rank every single leg and pair on the formation
    days whose labels were already known (day + horizon before the month), keep the top ``k`` per side with t >=
    ``t_min`` and the annualised hurdle (at most ``per_leg`` baskets sharing one leg), then measure those baskets on
    that month's formation days. One row per (month, side): the selection's in-sample mean and its month mean."""
    import warnings

    import numpy as np

    out: list[dict[str, Any]] = []
    day64 = np.asarray(days, dtype="datetime64[D]")
    months = np.unique(day64.astype("datetime64[M]"))
    for month in months:
        start = month.astype("datetime64[D]")
        in_month = np.flatnonzero(day64.astype("datetime64[M]") == month)
        known = np.flatnonzero(day64 + np.timedelta64(h_days, "D") < start)
        if len(known) < min_known or not len(in_month):
            continue
        mean, t, n = nw_t_columns(E[known], lag)
        ok = n >= 0.5 * len(known)
        ann = annualise(mean, h_days)
        for side, sign in (("LONG", 1.0), ("SHORT", -1.0)):
            score = np.where(ok & (sign * t >= t_min) & (sign * ann >= hurdle), sign * t, -np.inf)
            order = np.argsort(-score)
            picked, uses = [], {}
            for j in order:
                if not np.isfinite(score[j]) or len(picked) >= k:
                    break
                if any(uses.get(i, 0) >= per_leg for i in leg_sets[j]):
                    continue
                picked.append(int(j))
                for i in leg_sets[j]:
                    uses[i] = uses.get(i, 0) + 1
            if not picked:
                out.append({"horizon": h, "month": str(month), "side": side, "picked": 0})
                continue
            block = E[np.ix_(in_month, picked)]
            with np.errstate(invalid="ignore"), warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                oos = np.nanmean(block, axis=0)
            valid = np.isfinite(oos)
            # A month whose labels have not resolved yet (the newest months at long horizons) has no out-of-sample read:
            # its mean and hit stay empty rather than a hit of 0.
            out.append({"horizon": h, "month": str(month), "side": side, "picked": len(picked), "known_days": len(known),
                        "is_mean_ex": _r(float(np.nanmean(mean[picked]))),
                        "oos_mean_ex": _r(float(oos[valid].mean())) if valid.any() else None,
                        "oos_hit": _r(float((sign * oos[valid] > 0).mean())) if valid.any() else None,
                        "oos_days": int(np.isfinite(block).any(axis=1).sum()),
                        "baskets": " | ".join(names[j] for j in picked)})
    return out


def walk_forward_summary(rows: Sequence[Mapping[str, Any]], h: str, h_days: int) -> dict[str, Any]:
    """Mean of the monthly out-of-sample excess per side (signed so a working short is positive), annualised."""
    out: dict[str, Any] = {}
    for side, sign in (("LONG", 1.0), ("SHORT", -1.0)):
        xs = [sign * r["oos_mean_ex"] for r in rows if r["horizon"] == h and r["side"] == side and r.get("oos_mean_ex") is not None]
        if xs:
            mean = sum(xs) / len(xs)
            out[side] = {"months": len(xs), "mean_ex": round(mean, 3), "months_pos": sum(1 for x in xs if x > 0),
                         "ann": round(((1 + mean / 100) ** (365 / h_days) - 1) * 100, 1)}
    return out


def representatives(rows: Sequence[dict[str, Any]], L: Any, jaccard: float, top: int) -> list[dict[str, Any]]:
    """The high CONFIRMED / REPLICATED baskets, strongest holdout first, skipping one whose (day, name) membership
    overlaps an earlier pick by ``jaccard`` or more; the skipped row gets ``dup_of`` = the pick's legs."""
    import numpy as np

    picks: list[tuple[dict[str, Any], Any]] = []
    pool = [r for r in rows if r["high"] and r["status"] in ("CONFIRMED", "REPLICATED")]
    pool.sort(key=lambda r: -abs(r.get("ann_hold") or 0))
    for r in pool[: 20 * top]:
        mask = np.ones(L.shape[0], bool)
        for i in r["_idx"]:
            mask &= L[:, i]
        dup = None
        for p, pm in picks:
            if p["high"] != r["high"]:
                continue
            inter = np.count_nonzero(mask & pm)
            union = np.count_nonzero(mask | pm)
            if union and inter / union >= jaccard:
                dup = p["legs"]
                break
        if dup:
            r["dup_of"] = dup
        elif len(picks) < 2 * top:
            r["dup_of"] = None
            picks.append((r, mask))
    return [p for p, _ in picks]


def _month_rows(st: Mapping[str, Any], j: int, h: str, basket: str) -> list[dict[str, Any]]:
    return [{"horizon": h, "basket": basket, "month": str(mid), "mean_ex": _r(st["month_means"][k, j])}
            for k, mid in enumerate(st["month_ids"]) if not math.isnan(st["month_means"][k, j])]


def live_rows(con: Any, L: Any, N: Any, named: Sequence[str], mined: Sequence[tuple[str, str, list[int], str]],
              today: Any, top: int) -> list[dict[str, Any]]:
    """Names in each named basket and each high mined basket on the newest store day (largest first)."""
    import numpy as np

    cols = ["as_of", "symbol", "ind", "sector", "mcap", "close", "r_1m", "r_3m", "ey_fwd", "pt_up", "fcf_margin", "sloan",
            "eps_rev_3m", "rsi", "hi_prox"]
    have = {r[0] for r in con.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'ranked'").fetchall()}
    cols = [c for c in cols if c in have]
    data = con.execute(f"SELECT {', '.join(qident(c) for c in cols)} FROM ranked ORDER BY as_of, symbol").fetchnumpy()
    rows_today = np.flatnonzero(today)
    out: list[dict[str, Any]] = []
    sets: list[tuple[str, str, Any, str | None]] = [("named", name, N[:, i], None) for i, name in enumerate(named)]
    seen = set()
    for h, legs, idx, side in mined:
        if legs in seen:
            continue
        seen.add(legs)
        mask = np.ones(L.shape[0], bool)
        for i in idx:
            mask &= L[:, i]
        sets.append((f"mined {h}", legs, mask, side))
    for kind, name, mask, side in sets:
        picked = rows_today[mask[rows_today]]
        picked = picked[np.argsort(-np.nan_to_num(np.asarray(data["mcap"], dtype=float)[picked], nan=0.0))]
        for rank, r in enumerate(picked[:top], start=1):
            rec = {"kind": kind, "basket": name, "side": side, "n_today": int(len(picked)), "rank_mcap": rank}
            for c in cols:
                v = data[c][r]
                if np.ma.is_masked(v):
                    v = None
                rec[c] = str(v)[:10] if c == "as_of" else (v if isinstance(v, str) or v is None else _r(v, 3))
            out.append(rec)
    return out


def highlights(payload: Mapping[str, Any], *, top: int = 10) -> list[str]:
    meta = payload["meta"]
    lines = [f"basket lab {meta['days'][0]}..{meta['days'][1]}: {meta['formation_days']} formation days, {meta['rows']} rows, "
             f"{meta['legs']} legs, floor {meta['floor']}, outside flow {'on' if meta['outside'] else 'off'}; "
             f"hurdle {meta['hurdle_ann_pct']}% a year excess (half of it in the holdout)"]
    if meta.get("legs_dropped") or meta.get("named_dropped"):
        lines.append(f"  dropped (columns missing): legs {meta.get('legs_dropped')} named {meta.get('named_dropped')}")
    for h in meta["horizons"]:
        named = [r for r in payload["named"] if r["horizon"] == h and r.get("ann_ex") is not None]
        if named:
            lines.append(f"[{h}] named baskets (ann excess %, t, holdout ann %, names, status):")
            for r in sorted(named, key=lambda r: -(r["ann_ex"] or 0)):
                lines.append(f"  {r['basket']:<20} {r['ann_ex']:>7} t {r['t']} hold {r['ann_hold']} n {r['names']} "
                             f"months +{r['months_pos']}/-{r['months_neg']} {r['status']}{' HIGH ' + r['high'] if r['high'] else ''}")
        mined = [r for r in payload["mined"] if r["horizon"] == h]
        if mined:
            counts: dict[str, int] = {}
            for r in mined:
                counts[r["status"]] = counts.get(r["status"], 0) + 1
            lines.append(f"[{h}] mined: {mined[0].get('tested')} tested; kept {counts}")
            sectors = sum(1 for r in mined if r["sector_bet"] and r["status"] in ("CONFIRMED", "REPLICATED"))
            lines.append(f"  {sectors} of the CONFIRMED / REPLICATED baskets are sector bets (industry-neutral excess under "
                         "a third of the floor excess); HIGH needs half the hurdle industry-neutral too")
            for side in ("LONG", "SHORT"):
                best = [r for r in mined if r["high"] == side and r["status"] in ("CONFIRMED", "REPLICATED")
                        and "dup_of" in r and r["dup_of"] is None]
                dups = sum(1 for r in mined if r["high"] == side and r.get("dup_of"))
                best.sort(key=lambda r: -abs(r["ann_hold"] or 0))
                lines.append(f"  {side}: {len(best)} distinct high baskets ({dups} near-copies folded in)")
                for r in best[:top]:
                    lines.append(f"  {side:<5} {r['legs']:<64} ann {r['ann_ex']} ind {r['ann_ind']} hold {r['ann_hold']} "
                                 f"t {r['t']}/{r['t_ind']}/{r['t_hold']} n {r['names']} hit {r['hit']} up {r['big_up']} "
                                 f"dn {r['big_dn']} lift {r.get('lift')} {r['status']}")
    wf = payload.get("walkforward") or []
    for h in meta["horizons"]:
        rows = [r for r in wf if r["horizon"] == h]
        if not rows:
            continue
        h_days = next((r.get("h_days") for r in payload["named"] if r["horizon"] == h), None) or int(h.rstrip("d"))
        summ = walk_forward_summary(rows, h, h_days)
        lines.append(f"[{h}] walk-forward (pick the top baskets on what was known before each month, hold them that month; "
                     f"short side signed so a working short is positive): " + "; ".join(
                         f"{side} {v['months']} months, mean {v['mean_ex']}% per {h} excess (ann {v['ann']}%), "
                         f"{v['months_pos']} months positive" for side, v in summ.items()))
        for r in rows:
            if r.get("picked"):
                month_read = (f"month {r['oos_mean_ex']} (hit {r['oos_hit']})" if r.get("oos_mean_ex") is not None
                              else "month labels pending")
                lines.append(f"    {r['month']} {r['side']:<5} picked {r['picked']} in-sample {r['is_mean_ex']} -> {month_read}")
    lines.append("In-sample on one store (mostly one regime); holdout windows are few at 56d / 91d. A basket is a "
                 "candidate to watch, not a trade; the live table lists today's names.")
    return lines


def write_basket_lab(payload: Mapping[str, Any], out_dir: str | Path) -> dict[str, Any]:
    from generic_utils.run_export import write_run_export
    from generic_utils.scan_sources import rows_to_csv

    out = Path(out_dir)
    tables = {k: payload.get(k) or [] for k in ("named", "mined", "months", "live", "legs", "walkforward")}
    exported = write_run_export(out, tool="basket_lab", tables=tables, sources=payload["meta"], schema_version="basket_lab_v1",
                                notes=["mean_ex / ann_ex: basket minus the floor's equal-weight mean, clipped returns.",
                                       "t: Newey-West over formation days (lag = horizon overlap in steps).",
                                       "high LONG / SHORT: ann_ex past the hurdle and half of it in the holdout.",
                                       "lift: pair / triple mean minus its best single leg, in the basket's direction."],
                                duckdb_name="basket_lab.duckdb", log_name="overview.log", write_csv=False)
    (out / "highlights.log").write_text("\n".join(highlights(payload)) + "\n", encoding="utf-8")
    for name in ("named", "live"):
        rows_to_csv(out / f"{name}.csv", payload[name])
    top = [r for r in payload["mined"] if r["high"] and r["status"] in ("CONFIRMED", "REPLICATED") and r.get("dup_of") is None
           and "dup_of" in r]
    rows_to_csv(out / "mined_high.csv", top)
    return {**exported, "highlights": (out / "highlights.log").as_posix()}


def basket_lab_local_main() -> None:
    """Edit here, then run with no arguments."""
    # ===== edit params here =====
    horizons = None  # None = the recipe's list
    mine = True
    # ===== end params =====
    payload = run(horizons=horizons, mine=mine)
    out = default_out_dir()
    write_basket_lab(payload, out)
    print("\n".join(highlights(payload)))
    print(f"out={out.as_posix()}")


if __name__ == "__main__":
    basket_lab_local_main()
