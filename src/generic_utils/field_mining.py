"""Field mining: which raw TradingView all-fields columns, and their changes over a few files, led later returns.

Wider than the signal lab (which reads the panel store's curated features): every numeric column of the all-fields day
files - the focused daily list, or the full ~3.5k catalog on the days a full scan ran - plus the change of each slow
focused column over ``change_files`` files, against the panel store's forward labels. Features are read from the run the
store ingested that day (``ingest_log``), so they are known at the close that starts the label.

Columns that scale with the share price (moving averages, pivots, targets, per-share fundamentals: rank corr of |x| with
close >= ``scale_corr_min`` on a reference day) are divided by the close (``/px``); columns that scale with the company's
size (revenue, debt, volume in dollars) are divided by the market cap (``/mcap``); a column the test leaves raw is still
scaled when its name matches ``scale_name_rules`` (long averages, pivots, per-share amounts; dollar flows such as stock
issuance); the rest stay raw (``scaling``).
Session fields (pre / post market) are excluded: an after-hours scan's post-market move is part of the close-to-close
label. Identity and text columns are excluded by ``exclude_regex``; text never parses as a number anyway.

Per day and feature (US floor of the recipe; per horizon of the store):

- ``ic``: Spearman rank correlation with the forward excess (``fwd - floor median``); ``ic_ind`` the same with both ranks
  demeaned inside the industry; ``spread`` the top-minus-bottom ``quantile`` mean excess (pp);
- tail counts: names in the top / bottom quantile with a big up (``fwd >= tail_pct``) or big down (``<= -tail_pct``) move,
  pooled over days into lifts against the day's base rate.

Per feature x horizon (``features``): mean IC with a Newey-West t (lag = the horizon in files - 1), the share of positive
days, both halves by date, a purged discovery / holdout split (the last ``holdout_share`` of the feature's own labelled
days, so a column that only full scans carry is held out on its own late days; the ``files`` days before the cut are
dropped from discovery so no label straddles it), the Benjamini-Hochberg q-value of the
discovery t across every feature tested at that horizon, the IC of the last ``recent_days`` days, the monthly IC
(``months``), the tail lifts, and the novelty against the store's features (``nov_corr``: max |rank corr| on
``novelty_sample_days`` days; ``nov_feature`` the nearest). ``tilt_top`` / ``tilt_bot`` = the quintile's big-up lift over
its big-down lift: above 1 its big moves lean up, below 1 down; both lifts above 1 with a tilt near 1 is volatility, not
direction.

``months_same`` / ``months_n``: months (``month_min_days`` days or more) whose IC has the full sample's sign.

``status``: CONFIRMED (q <= ``q_max`` on discovery, the holdout has the same sign with |t| >= ``t_hold_min`` and at
least ``hold_min_indep`` independent windows, ``hold_indep`` = holdout days / horizon files),
REPLICATED (same sign, |t| >= 1), UNCONFIRMED (q passes, the holdout does not), NOISE. ``promote`` lists CONFIRMED features
with ``nov_corr`` < ``novelty_max``: candidates for the panel store recipe, never added by this tool.

``market`` (exploratory): each feature's floor median per day against the floor's median forward return, a time series
with n_indep = days / horizon files; never an arrow.

No composite, no course, no size; every order is one column. In-sample on one store, mostly one regime.
"""

from __future__ import annotations

import json
import math
import re
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

from generic_utils.panel_store import REPO_ROOT, horizon_specs, load_store_recipe

DEFAULT_RECIPE = REPO_ROOT / "config" / "generic_utils" / "field_mining.json"
DEFAULT_OUT = REPO_ROOT / "logs" / "tradingview_analysis" / "field_mining"
STATUSES = ("CONFIRMED", "REPLICATED", "UNCONFIRMED", "NOISE")


def load_recipe(path: str | Path | None = None) -> dict[str, Any]:
    return json.loads(Path(path or DEFAULT_RECIPE).read_text(encoding="utf-8"))


def _q(name: str) -> str:
    return '"' + str(name).replace('"', '""') + '"'


def _lit(text: Any) -> str:
    return "'" + str(text).replace("'", "''") + "'"


def _r(v: Any, digits: int = 4) -> float | None:
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else round(f, digits)


# --- statistics (pure numpy) -------------------------------------------------------------------------------


def rank_columns(X: Any) -> Any:
    """Average ranks per column (1..n_valid), NaN kept NaN."""
    import pandas as pd

    return pd.DataFrame(X).rank(method="average", na_option="keep").to_numpy(dtype=float)


def subset_ranks(y: Any, M: Any) -> Any:
    """Ordinal ranks of ``y`` inside each column's valid rows (``M`` n x k bool); NaN where a column is missing."""
    import numpy as np

    order = np.argsort(y, kind="mergesort")
    inv = np.empty_like(order)
    inv[order] = np.arange(len(order))
    cum = np.cumsum(M[order], axis=0)[inv].astype(float)
    cum[~M] = np.nan
    return cum


def column_corr(a: Any, b: Any, M: Any, min_n: int) -> Any:
    """Pearson correlation per column over the rows ``M`` marks valid; NaN under ``min_n`` rows or a flat column."""
    import numpy as np

    n = M.sum(axis=0)
    with np.errstate(invalid="ignore", divide="ignore"):
        am = np.where(M, a, 0.0).sum(axis=0) / np.where(n > 0, n, 1)
        bm = np.where(M, b, 0.0).sum(axis=0) / np.where(n > 0, n, 1)
        ac = np.where(M, a - am, 0.0)
        bc = np.where(M, b - bm, 0.0)
        num = (ac * bc).sum(axis=0)
        den = np.sqrt((ac * ac).sum(axis=0) * (bc * bc).sum(axis=0))
        out = np.where((den > 0) & (n >= min_n), num / den, np.nan)
    return out


def group_demean(V: Any, groups: Any) -> Any:
    """Subtract each column's mean inside its group (NaN-aware); NaN stays NaN."""
    import pandas as pd

    df = pd.DataFrame(V)
    return (df - df.groupby(groups).transform("mean")).to_numpy(dtype=float)


def day_stats(X: Any, fx: Any, fwd: Any, ind: Any, *, quantile: float, tail_pct: float, min_n: int) -> dict[str, Any]:
    """One day, one horizon: per column n, ic, ic_ind, spread and the tail counts (see the module docstring).

    ``X`` n x k features (NaN = missing), ``fx`` excess and ``fwd`` raw forward return (NaN = unlabelled), ``ind``
    industry codes. Rows without a label are dropped first, so every rank is taken over labelled rows only.
    """
    import numpy as np

    keep = ~np.isnan(fx)
    X, fx, fwd, ind = X[keep], fx[keep], fwd[keep], ind[keep]
    k = X.shape[1]
    M = ~np.isnan(X)
    n = M.sum(axis=0)
    out: dict[str, Any] = {"n": n}
    if len(fx) < min_n:
        for key in ("ic", "ic_ind", "spread"):
            out[key] = np.full(k, np.nan)
        for key in ("top_n", "bot_n", "all_n", "top_up", "bot_up", "all_up", "top_dn", "bot_dn", "all_dn"):
            out[key] = np.zeros(k)
        return out
    rx = rank_columns(X)
    ry = subset_ranks(fx, M)
    out["ic"] = column_corr(rx, ry, M, min_n)
    out["ic_ind"] = column_corr(group_demean(rx, ind), group_demean(ry, ind), M, min_n)
    with np.errstate(invalid="ignore"):
        lo = np.nanquantile(np.where(M, X, np.nan), quantile, axis=0) if n.any() else np.full(k, np.nan)
        hi = np.nanquantile(np.where(M, X, np.nan), 1.0 - quantile, axis=0) if n.any() else np.full(k, np.nan)
        top = M & (X >= hi)
        bot = M & (X <= lo)
    y = fx[:, None]
    with np.errstate(invalid="ignore", divide="ignore"):
        top_n, bot_n = top.sum(axis=0), bot.sum(axis=0)
        spread = np.where(top, y, 0.0).sum(axis=0) / np.where(top_n > 0, top_n, 1) - \
            np.where(bot, y, 0.0).sum(axis=0) / np.where(bot_n > 0, bot_n, 1)
        out["spread"] = np.where((top_n >= min_n * quantile / 2) & (bot_n >= min_n * quantile / 2) & (n >= min_n), spread, np.nan)
    up = (fwd >= tail_pct)[:, None]
    dn = (fwd <= -tail_pct)[:, None]
    valid = M & (n >= min_n)
    out.update({"top_n": (top & valid).sum(axis=0), "bot_n": (bot & valid).sum(axis=0), "all_n": valid.sum(axis=0),
                "top_up": (top & valid & up).sum(axis=0), "bot_up": (bot & valid & up).sum(axis=0), "all_up": (valid & up).sum(axis=0),
                "top_dn": (top & valid & dn).sum(axis=0), "bot_dn": (bot & valid & dn).sum(axis=0), "all_dn": (valid & dn).sum(axis=0)})
    return out


def bh_qvalues(pvalues: Sequence[float | None]) -> list[float | None]:
    """Benjamini-Hochberg q-values (None stays None); monotone, capped at 1."""
    idx = [i for i, p in enumerate(pvalues) if p is not None and not math.isnan(p)]
    m = len(idx)
    out: list[float | None] = [None] * len(pvalues)
    if not m:
        return out
    order = sorted(idx, key=lambda i: pvalues[i])
    running = 1.0
    for rank in range(m, 0, -1):
        i = order[rank - 1]
        running = min(running, float(pvalues[i]) * m / rank)
        out[i] = min(running, 1.0)
    return out


def p_from_t(t: float | None) -> float | None:
    """Two-sided normal p-value of a t (large samples)."""
    if t is None or math.isnan(t):
        return None
    return math.erfc(abs(t) / math.sqrt(2.0))


def status_of(q: float | None, ic_disc: float | None, ic_hold: float | None, t_hold: float | None, *, q_max: float,
              t_hold_min: float, hold_indep: float | None = None, hold_min_indep: float = 0.0) -> str:
    """``hold_indep`` = holdout days / horizon files: a holdout with fewer independent windows than ``hold_min_indep``
    cannot confirm (its overlap-corrected t is unreliable that short), so the feature is REPLICATED at most."""
    if q is None or ic_disc is None or q > q_max:
        return "NOISE"
    same = ic_hold is not None and t_hold is not None and (ic_hold > 0) == (ic_disc > 0)
    if same and abs(t_hold) >= t_hold_min and (hold_indep is None or hold_indep >= hold_min_indep):
        return "CONFIRMED"
    if same and abs(t_hold) >= 1.0:
        return "REPLICATED"
    return "UNCONFIRMED"


def holdout_split(days: Sequence[str], share: float, purge: int) -> tuple[list[str], list[str]]:
    """(discovery, holdout): the last ``share`` of the days held out, the ``purge`` days before the cut dropped."""
    days = list(days)
    cut = int(round(len(days) * (1.0 - share)))
    return days[: max(cut - purge, 0)], days[cut:]


# --- data --------------------------------------------------------------------------------------------------


def _day_label(d: date) -> str:
    return f"{d.day:02d}_{d.month:02d}_{d.year}"


def day_file(root: Path, d: date) -> Path | None:
    folder = root / _day_label(d)
    found = sorted(folder.glob("*.duckdb")) if folder.is_dir() else []
    return found[0] if found else None


def store_days(store: str | Path, recipe: Mapping[str, Any], horizons: Sequence[str], *, day_from: date | None = None,
               day_to: date | None = None) -> dict[str, Any]:
    """The store's floor rows per day with labels (excess, raw), industry codes, the ingested run, and store features."""
    import duckdb
    import numpy as np

    floor = recipe.get("floor") or {}
    ex = ", ".join(_lit(e) for e in floor.get("exchanges") or ["NASDAQ", "NYSE", "AMEX"])
    types = ", ".join(_lit(t) for t in floor.get("types") or ["stock", "dr"])
    mcap = float(floor.get("min_market_cap_usd") or 0)
    where = [f"f.exchange IN ({ex})", f"p.type IN ({types})", f"f.mcap >= {mcap}"]
    if day_from:
        where.append(f"f.as_of >= DATE '{day_from.isoformat()}'")
    if day_to:
        where.append(f"f.as_of <= DATE '{day_to.isoformat()}'")
    fwd_cols = ", ".join(f"l.{_q('fwd_' + h)}" for h in horizons)
    con = duckdb.connect(str(store), read_only=True)
    try:
        df = con.execute(f"""SELECT f.as_of, f.symbol, f.ind, f.close, f.mcap, {fwd_cols}
            FROM features f JOIN labels l USING (symbol, as_of) JOIN panel p USING (symbol, as_of)
            WHERE {' AND '.join(where)} ORDER BY f.as_of, f.symbol""").fetchdf()
        runs = dict(con.execute("SELECT CAST(as_of AS VARCHAR), run_id FROM ingest_log").fetchall())
        store_cols = [c for (c,) in con.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'features'").fetchall()]
    finally:
        con.close()
    df["as_of"] = df["as_of"].astype(str)
    df["ind_code"] = df["ind"].fillna("").astype("category").cat.codes.astype(np.int64)
    for h in horizons:
        med = df.groupby("as_of")[f"fwd_{h}"].transform("median")
        df[f"fx_{h}"] = df[f"fwd_{h}"] - med
    numeric_store = [c for c in store_cols if c not in ("as_of", "symbol", "ind", "sector", "exchange", "close", "mcap", "split_seq")]
    return {"frame": df, "runs": runs, "store_features": numeric_store}


def run_for_day(con: Any, store_run: str | None, catalog: str, min_cols: int) -> tuple[str | None, str]:
    """The run to read features from: the store's own run (focused catalog), else the newest run that has the full
    catalog (full); ``why`` says which."""
    runs = con.execute("SELECT run_id, api_request_columns_json FROM run_metadata ORDER BY created_at_utc").fetchall()
    have = {r for r, _ in runs}
    width = con.execute("SELECT count(*) FROM information_schema.columns WHERE table_name = 'all_fields_rows'").fetchone()[0]
    if catalog == "focused":
        if store_run in have:
            return store_run, "store_run"
        return (runs[-1][0], "newest_run (store run pruned)") if runs else (None, "no run")
    full = [r for r, cols in runs if (cols and len(json.loads(cols)) >= min_cols) or (not cols and width >= min_cols)]
    return (full[-1], "newest_full_run") if full else (None, "no full run")


def numeric_columns(con: Any, run_id: str, symbols: Sequence[str], recipe: Mapping[str, Any], *,
                    allowed: Iterable[str] | None = None) -> list[str]:
    """Columns of the day file that parse as numbers on at least ``min_fill`` of the floor rows (``allowed`` limits them)."""
    excl = re.compile(str(recipe.get("exclude_regex") or "^$"))
    cols = [c for (c,) in con.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'all_fields_rows' "
                                       "ORDER BY ordinal_position").fetchall() if not excl.search(c)]
    if allowed is not None:
        allow = set(allowed)
        cols = [c for c in cols if c in allow]
    import pandas as pd

    min_fill = float(recipe.get("min_fill", 0.3))
    con.register("fm_syms", pd.DataFrame({"symbol": list(symbols)}))
    keep: list[str] = []
    for i in range(0, len(cols), 400):
        part = cols[i:i + 400]
        aggs = ", ".join(f"count(try_cast({_q(c)} AS DOUBLE))" for c in part)
        r = con.execute(f"SELECT count(*), {aggs} FROM all_fields_rows a JOIN fm_syms s USING (symbol) WHERE a.run_id = ?", [run_id]).fetchone()
        n = r[0] or 0
        keep += [c for c, v in zip(part, r[1:]) if n and v / n >= min_fill]
    return keep


def load_values(con: Any, run_id: str, symbols: Sequence[str], columns: Sequence[str]) -> Any:
    """n_symbols x n_columns float matrix (NaN when missing or not a number), rows in ``symbols`` order."""
    import numpy as np
    import pandas as pd

    con.register("fm_syms", pd.DataFrame({"symbol": list(symbols), "pos": np.arange(len(symbols), dtype=np.int64)}))
    out = np.full((len(symbols), len(columns)), np.nan)
    for i in range(0, len(columns), 500):
        part = list(columns[i:i + 500])
        sel = ", ".join(f"try_cast({_q(c)} AS DOUBLE) AS v{j}" for j, c in enumerate(part))
        rows = con.execute(f"SELECT s.pos, {sel} FROM all_fields_rows a JOIN fm_syms s USING (symbol) WHERE a.run_id = ? "
                           "QUALIFY row_number() OVER (PARTITION BY s.pos ORDER BY a.row_number) = 1", [run_id]).fetchnumpy()
        pos = np.asarray(rows["pos"], dtype=np.int64)
        for j in range(len(part)):
            col = rows[f"v{j}"]
            vals = np.ma.filled(col.astype(float), np.nan) if isinstance(col, np.ma.MaskedArray) else np.asarray(col, dtype=float)
            out[pos, i + j] = vals
    return out


def scaling_for(X: Any, close: Any, mcap: Any, columns: Sequence[str], corr_min: float, stamp_range: Sequence[float],
                name_rules: Mapping[str, str] | None = None) -> list[str]:
    """Per column: 'px' (scales with the share price), 'mcap' (scales with company size), 'stamp' (a date stamp), or 'raw'.
    ``name_rules`` ({'px': regex, 'mcap': regex}) decide a column the correlation test leaves raw: a 25-year average or a
    signed dollar flow tracks the price / the size too loosely for the test but is still a level, not a ratio."""
    import numpy as np

    rules = [(k, re.compile(v)) for k, v in (name_rules or {}).items() if v]

    M = ~np.isnan(X)
    absx = np.abs(X)
    rc = rank_columns(absx)
    out: list[str] = []
    for j, c in enumerate(columns):
        m = M[:, j]
        if m.sum() < 50:
            out.append("raw")
            continue
        v = X[m, j]
        if np.mean((v >= stamp_range[0]) & (v <= stamp_range[1])) > 0.9:
            out.append("stamp")
            continue
        a = rc[m, j]
        with np.errstate(invalid="ignore", divide="ignore"):
            cc = np.corrcoef(a, rank_columns(close[m][:, None])[:, 0])[0, 1] if np.std(a) > 0 else 0.0
            cm = np.corrcoef(a, rank_columns(mcap[m][:, None])[:, 0])[0, 1] if np.std(a) > 0 else 0.0
        cc, cm = (0.0 if np.isnan(cc) else cc), (0.0 if np.isnan(cm) else cm)
        if cc >= corr_min and cc >= cm:
            out.append("px")
        elif cm >= corr_min:
            out.append("mcap")
        else:
            out.append(next((k for k, rx in rules if rx.search(c)), "raw"))
    return out


def apply_scaling(X: Any, close: Any, mcap: Any, scaling: Sequence[str]) -> Any:
    import numpy as np

    Y = X.copy()
    with np.errstate(invalid="ignore", divide="ignore"):
        for j, s in enumerate(scaling):
            if s == "px":
                Y[:, j] = np.where(close > 0, X[:, j] / close, np.nan)
            elif s == "mcap":
                Y[:, j] = np.where(mcap > 0, X[:, j] / mcap, np.nan)
    return Y


def change_matrix(now: Any, prev: Any, kind: str) -> Any:
    """Change of aligned matrices: 'd' difference, 'p' percent change where both values are > 0."""
    import numpy as np

    with np.errstate(invalid="ignore", divide="ignore"):
        if kind == "d":
            return now - prev
        return np.where((now > 0) & (prev > 0), (now / prev - 1.0) * 100.0, np.nan)


# --- the run -----------------------------------------------------------------------------------------------


def mine(*, catalog: str = "focused", recipe: Mapping[str, Any] | None = None, store: str | Path | None = None,
         all_fields_root: str | Path | None = None, horizons: Sequence[str] | None = None, day_from: date | None = None,
         day_to: date | None = None, column_regex: str | None = None, max_days: int | None = None,
         printer: Callable[[str], None] | None = None) -> dict[str, Any]:
    """Stream the day files, accumulate per-day stats per feature and horizon, summarize. See the module docstring."""
    import duckdb
    import numpy as np
    import pandas as pd

    recipe = dict(recipe or load_recipe())
    store_recipe = load_store_recipe()
    store_path = Path(store or store_recipe.get("path") or "")
    store_path = store_path if store_path.is_absolute() else REPO_ROOT / store_path
    root = Path(all_fields_root or store_recipe.get("all_fields_root") or "")
    root = root if root.is_absolute() else REPO_ROOT / root
    hs = list(horizons or recipe.get("horizons") or ["7d", "28d"])
    files_h = {h["name"]: int(h.get("files") or 1) for h in horizon_specs(store_recipe, hs)}
    min_n = int(recipe.get("min_names", 300))
    quant = float(recipe.get("quantile", 0.2))
    tails = {h: float((recipe.get("tail_pct") or {}).get(h, 10)) for h in hs}
    ks = [int(k) for k in recipe.get("change_files") or []] if catalog == "focused" else []
    chg_excl = re.compile(str(recipe.get("change_exclude_regex") or "^$"))
    col_re = re.compile(column_regex) if column_regex else None
    st = store_days(store_path, recipe, hs, day_from=day_from, day_to=day_to)
    frame, runs = st["frame"], st["runs"]
    days = sorted(frame["as_of"].unique())
    if max_days:
        days = days[-int(max_days):]
    say = printer or (lambda _m: None)

    feature_names: list[str] = []
    fidx: dict[str, int] = {}
    meta: dict[str, dict[str, Any]] = {}
    daily: dict[str, dict[str, list[Any]]] = {h: {"day": [], "f": [], "n": [], "ic": [], "ic_ind": [], "spread": []} for h in hs}
    tails_acc: dict[str, Any] = {}
    market_med: dict[str, tuple[Any, Any]] = {}     # day -> (feature idx, floor median)
    market_fwd: dict[str, dict[str, float]] = {h: {} for h in hs}   # h -> day -> floor median forward return
    history: dict[str, tuple[list[str], Any, list[str]]] = {}   # day -> (symbols, matrix of base columns, base column names)
    scaling: dict[str, str] = {}
    sample_days = set(days[:: max(1, len(days) // int(recipe.get("novelty_sample_days", 10)))]) if days else set()
    novelty_store: list[tuple[Any, Any]] = []   # (feature matrix, store matrix) on sample days
    read_log: list[dict[str, Any]] = []

    def register(name: str, info: Mapping[str, Any]) -> int:
        if name not in fidx:
            fidx[name] = len(feature_names)
            feature_names.append(name)
            meta[name] = dict(info)
        return fidx[name]

    for di, day in enumerate(days):
        d = date.fromisoformat(day)
        path = day_file(root, d)
        if path is None:
            read_log.append({"day": day, "note": "no day file"})
            continue
        sub = frame[frame["as_of"] == day]
        symbols = sub["symbol"].tolist()
        con = duckdb.connect(str(path), read_only=True)
        try:
            run, why = run_for_day(con, runs.get(day), catalog, int(recipe.get("full_catalog_min_columns", 3000)))
            if run is None:
                read_log.append({"day": day, "note": why})
                continue
            # focused catalog: the focused export's columns on every day, also when the store run was a full scan
            focus_ref = focused_columns_reference(root) if catalog == "focused" else None
            cols = numeric_columns(con, run, symbols, recipe, allowed=focus_ref or None)
            if col_re is not None:
                cols = [c for c in cols if col_re.search(c)]
            X = load_values(con, run, symbols, cols)
        finally:
            con.close()
        close = sub["close"].to_numpy(dtype=float)
        mcap = sub["mcap"].to_numpy(dtype=float)
        new = [c for c in cols if c not in scaling]
        if new:
            sc = scaling_for(X[:, [cols.index(c) for c in new]], close, mcap, new, float(recipe.get("scale_corr_min", 0.8)),
                             recipe.get("date_stamp_range") or [9e8, 3e9], recipe.get("scale_name_rules"))
            scaling.update(dict(zip(new, sc)))
        Xs = apply_scaling(X, close, mcap, [scaling[c] for c in cols])
        names = [c + ("/px" if scaling[c] == "px" else "/mcap" if scaling[c] == "mcap" else "") for c in cols]
        blocks = [(Xs, names, [{"column": c, "kind": "level", "scaling": scaling[c]} for c in cols])]
        base_cols = [c for c in cols if not chg_excl.search(c) and scaling[c] != "stamp"]
        base = X[:, [cols.index(c) for c in base_cols]] if base_cols else np.empty((len(symbols), 0))   # raw values
        history[day] = (symbols, base, base_cols)
        for k in ks:
            if di - k < 0 or days[di - k] not in history:
                continue
            p_syms, p_mat, p_cols = history[days[di - k]]
            common = [c for c in base_cols if c in p_cols]
            if not common:
                continue
            prev = pd.DataFrame(p_mat[:, [p_cols.index(c) for c in common]], index=p_syms, columns=common).reindex(symbols).to_numpy(dtype=float)
            now = base[:, [base_cols.index(c) for c in common]]
            # price- or size-scaled fields (estimates, targets, revenue, debt): percent change of the raw value;
            # ratios and scores (margins, ratings, F-score): the difference
            for kind, chosen in (("p", [c for c in common if scaling[c] in ("px", "mcap")]), ("d", [c for c in common if scaling[c] == "raw"])):
                if not chosen:
                    continue
                pos = [common.index(c) for c in chosen]
                blocks.append((change_matrix(now[:, pos], prev[:, pos], kind), [f"{c}__{kind}{k}" for c in chosen],
                               [{"column": c, "kind": f"change_{kind}{k}", "scaling": scaling[c]} for c in chosen]))
        for old in [x for x in history if days.index(x) < di - max(ks or [0])]:
            history.pop(old, None)
        F = np.concatenate([b[0] for b in blocks], axis=1) if blocks else np.empty((len(symbols), 0))
        fnames = [n for b in blocks for n in b[1]]
        finfo = [m for b in blocks for m in b[2]]
        idx = np.array([register(n, m) for n, m in zip(fnames, finfo)], dtype=np.int64)
        ind = sub["ind_code"].to_numpy()
        for h in hs:
            fx = sub[f"fx_{h}"].to_numpy(dtype=float)
            fwd = sub[f"fwd_{h}"].to_numpy(dtype=float)
            if np.isnan(fx).all():
                continue
            s = day_stats(F, fx, fwd, ind, quantile=quant, tail_pct=tails[h], min_n=min_n)
            ok = ~np.isnan(s["ic"])
            dd = daily[h]
            dd["day"] += [day] * int(ok.sum())
            dd["f"] += idx[ok].tolist()
            dd["n"] += s["n"][ok].tolist()
            dd["ic"] += s["ic"][ok].tolist()
            dd["ic_ind"] += s["ic_ind"][ok].tolist()
            dd["spread"] += s["spread"][ok].tolist()
            acc = tails_acc.setdefault(h, {})
            for key in ("top_n", "bot_n", "all_n", "top_up", "bot_up", "all_up", "top_dn", "bot_dn", "all_dn"):
                arr = acc.get(key)
                need = len(feature_names)
                if arr is None or len(arr) < need:
                    arr = np.concatenate([arr if arr is not None else np.zeros(0), np.zeros(need - (0 if arr is None else len(arr)))])
                np.add.at(arr, idx, s[key])
                acc[key] = arr
            if not np.isnan(fwd).all():
                market_fwd[h][day] = float(np.nanmedian(fwd))
        if F.size:
            with np.errstate(all="ignore"):
                import warnings

                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", RuntimeWarning)
                    market_med[day] = (idx, np.nanmedian(F, axis=0))
        if day in sample_days:
            store_mat = sample_store_matrix(store_path, day, symbols, st["store_features"])
            novelty_store.append((idx, F, store_mat))
        read_log.append({"day": day, "run": run, "why": why, "names": len(symbols), "features": len(fnames)})
        if di % 10 == 0:
            say(f"  {day}: {len(symbols)} names, {len(fnames)} features ({why})")

    feats = summarize(feature_names, meta, daily, tails_acc, files_h, recipe, hs)
    nov = novelty(feature_names, novelty_store, st["store_features"])
    for r in feats:
        n = nov.get(r["feature"]) or {}
        r["nov_corr"], r["nov_feature"] = n.get("corr"), n.get("feature")
    months = month_table(feature_names, daily)
    market = market_table(feature_names, meta, market_med, market_fwd, files_h, recipe)
    promote = [{"feature": r["feature"], "h": r["h"], "column": r["column"], "kind": r["kind"], "scaling": r["scaling"],
                "ic": r["ic"], "t_disc": r["t_disc"], "t_hold": r["t_hold"], "q": r["q"], "nov_corr": r["nov_corr"],
                "nov_feature": r["nov_feature"], "side": r["side"]}
               for r in feats if r["status"] == "CONFIRMED" and (r["nov_corr"] is None or r["nov_corr"] < float(recipe.get("novelty_max", 0.6)))]
    daily_rows = []
    for h in hs:
        dd = daily[h]
        for day, f, n, ic, ici, sp in zip(dd["day"], dd["f"], dd["n"], dd["ic"], dd["ic_ind"], dd["spread"]):
            daily_rows.append({"h": h, "day": day, "feature": feature_names[f], "n": int(n), "ic": _r(ic), "ic_ind": _r(ici), "spread": _r(sp, 3)})
    spec = {"catalog": catalog, "horizons": hs, "files": files_h, "days": len([r for r in read_log if r.get("run")]),
            "first_day": days[0] if days else None, "last_day": days[-1] if days else None, "features": len(feature_names),
            "store": store_path.as_posix(), "all_fields_root": root.as_posix(), "floor": recipe.get("floor"),
            "statuses": {h: {s: sum(1 for r in feats if r["h"] == h and r["status"] == s) for s in STATUSES} for h in hs},
            "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    return {"spec": spec, "features": feats, "months": months, "market": market, "promote": promote, "daily": daily_rows,
            "read_log": read_log}


_FOCUS_REF: dict[str, set[str]] = {}


def focused_columns_reference(root: Path) -> set[str]:
    """Columns of the newest focused-only day file (the focused export's list), cached per root."""
    import duckdb

    key = root.as_posix()
    if key in _FOCUS_REF:
        return _FOCUS_REF[key]
    out: set[str] = set()
    for folder in sorted((p for p in root.iterdir() if p.is_dir() and re.fullmatch(r"\d{2}_\d{2}_\d{4}", p.name)),
                         key=lambda p: (p.name[6:], p.name[3:5], p.name[:2]), reverse=True):
        for f in folder.glob("*.duckdb"):
            con = duckdb.connect(str(f), read_only=True)
            try:
                cols = [c for (c,) in con.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'all_fields_rows'").fetchall()]
            finally:
                con.close()
            if len(cols) < 1000:
                out = set(cols)
                break
        if out:
            break
    _FOCUS_REF[key] = out
    return out


def sample_store_matrix(store: Path, day: str, symbols: Sequence[str], features: Sequence[str]) -> Any:
    import duckdb
    import numpy as np

    con = duckdb.connect(str(store), read_only=True)
    try:
        sel = ", ".join(f"try_cast({_q(c)} AS DOUBLE)" for c in features)
        df = con.execute(f"SELECT symbol, {sel} FROM features WHERE as_of = DATE '{day}'").fetchdf().set_index("symbol")
    finally:
        con.close()
    return df.reindex(list(symbols)).to_numpy(dtype=float) if len(df) else np.full((len(symbols), len(features)), np.nan)


def novelty(names: Sequence[str], samples: Sequence[tuple[Any, Any, Any]], store_features: Sequence[str]) -> dict[str, dict[str, Any]]:
    """Per feature: the store feature with the highest mean |rank corr| over the sample days, and that value."""
    import numpy as np

    sums: dict[int, Any] = {}
    counts: dict[int, Any] = {}
    for idx, F, S in samples:
        if not F.size or not S.size:
            continue
        rf, rs = rank_columns(F), rank_columns(S)
        for j in range(S.shape[1]):
            s = rs[:, j]
            M = ~np.isnan(rf) & ~np.isnan(s)[:, None]
            c = np.abs(column_corr(rf, np.repeat(s[:, None], rf.shape[1], axis=1), M, 50))
            for jj, fi in enumerate(idx):
                if np.isnan(c[jj]):
                    continue
                sums.setdefault(int(fi), np.zeros(S.shape[1]))[j] += c[jj]
                counts.setdefault(int(fi), np.zeros(S.shape[1]))[j] += 1
    out: dict[str, dict[str, Any]] = {}
    for fi, s in sums.items():
        with np.errstate(invalid="ignore", divide="ignore"):
            m = s / np.where(counts[fi] > 0, counts[fi], np.nan)
        if np.isnan(m).all():
            continue
        j = int(np.nanargmax(m))
        out[names[fi]] = {"corr": _r(m[j], 3), "feature": store_features[j]}
    return out


def summarize(names: Sequence[str], meta: Mapping[str, Mapping[str, Any]], daily: Mapping[str, Mapping[str, list[Any]]],
              tails: Mapping[str, Mapping[str, Any]], files_h: Mapping[str, int], recipe: Mapping[str, Any],
              horizons: Sequence[str]) -> list[dict[str, Any]]:
    """One row per feature x horizon (see the module docstring); q-values across the features of each horizon."""
    import numpy as np
    import pandas as pd

    from generic_utils.signal_lab import newey_west_t

    rows: list[dict[str, Any]] = []
    for h in horizons:
        dd = daily[h]
        if not dd["day"]:
            continue
        df = pd.DataFrame({"day": dd["day"], "f": dd["f"], "n": dd["n"], "ic": dd["ic"], "ic_ind": dd["ic_ind"], "spread": dd["spread"]})
        lag = max(int(files_h.get(h, 1)) - 1, 0)
        all_days = sorted(df["day"].unique())
        share, purge = float(recipe.get("holdout_share", 0.3)), int(files_h.get(h, 1))
        min_month_days = int(recipe.get("month_min_days", 10))
        recent = set(all_days[-int(recipe.get("recent_days", 21)):])
        mid = all_days[len(all_days) // 2] if all_days else None
        acc = tails.get(h) or {}
        part: list[dict[str, Any]] = []
        for f, g in df.groupby("f"):
            g = g.sort_values("day")
            ic = g["ic"].to_numpy()
            n_days = len(g)
            if n_days < int(recipe.get("min_days", 30)):
                continue
            disc, hold = holdout_split(g["day"].tolist(), share, purge)
            gd, gh = g[g["day"].isin(set(disc))], g[g["day"].isin(set(hold))]
            t_disc = newey_west_t(gd["ic"].tolist(), lag) if len(gd) >= 3 else None
            t_hold = newey_west_t(gh["ic"].tolist(), lag) if len(gh) >= 3 else None
            name = names[f]

            def lift(a: str, b: str, c: str, d: str) -> float | None:
                arr = lambda k: float(acc[k][f]) if k in acc and f < len(acc[k]) else 0.0  # noqa: E731
                if arr(b) <= 0 or arr(d) <= 0 or arr(c) <= 0:
                    return None
                return _r((arr(a) / arr(b)) / (arr(c) / arr(d)), 3)

            base_up = (float(acc["all_up"][f]) / float(acc["all_n"][f])) if "all_n" in acc and f < len(acc["all_n"]) and acc["all_n"][f] else None
            base_dn = (float(acc["all_dn"][f]) / float(acc["all_n"][f])) if "all_n" in acc and f < len(acc["all_n"]) and acc["all_n"][f] else None
            part.append({
                "feature": name, "h": h, **{k: meta[name].get(k) for k in ("column", "kind", "scaling")},
                "n_days": n_days, "avg_n": int(round(g["n"].mean())),
                "ic": _r(np.nanmean(ic)), "t_all": _r(newey_west_t(ic.tolist(), lag), 2), "hit": _r(np.mean(ic > 0), 3),
                "ic_ind": _r(g["ic_ind"].mean()), "t_ind": _r(newey_west_t(g["ic_ind"].dropna().tolist(), lag), 2),
                "spread": _r(g["spread"].mean(), 3), "t_spread": _r(newey_west_t(g["spread"].dropna().tolist(), lag), 2),
                "ic_h1": _r(g[g["day"] < mid]["ic"].mean()) if mid else None, "ic_h2": _r(g[g["day"] >= mid]["ic"].mean()) if mid else None,
                "n_disc": len(gd), "ic_disc": _r(gd["ic"].mean()) if len(gd) else None, "t_disc": _r(t_disc, 2),
                "n_hold": len(gh), "ic_hold": _r(gh["ic"].mean()) if len(gh) else None, "t_hold": _r(t_hold, 2),
                "hold_indep": _r(len(gh) / max(purge, 1), 1), **month_signs(g, min_month_days),
                "ic_recent": _r(g[g["day"].isin(recent)]["ic"].mean()),
                "p_up_base": _r(base_up, 4), "lift_up_top": lift("top_up", "top_n", "all_up", "all_n"),
                "lift_up_bot": lift("bot_up", "bot_n", "all_up", "all_n"),
                "p_dn_base": _r(base_dn, 4), "lift_dn_top": lift("top_dn", "top_n", "all_dn", "all_n"),
                "lift_dn_bot": lift("bot_dn", "bot_n", "all_dn", "all_n"),
                "p_disc": p_from_t(t_disc),
            })
            row = part[-1]
            for q_ in ("top", "bot"):
                up, dn = row[f"lift_up_{q_}"], row[f"lift_dn_{q_}"]
                row[f"tilt_{q_}"] = _r(up / dn, 3) if up is not None and dn else None
        qs = bh_qvalues([r["p_disc"] for r in part])
        for r, q in zip(part, qs):
            r["q"] = _r(q, 4)
            r["status"] = status_of(q, r["ic_disc"], r["ic_hold"], r["t_hold"], q_max=float(recipe.get("q_max", 0.10)),
                                    t_hold_min=float(recipe.get("t_hold_min", 2.0)), hold_indep=r["hold_indep"],
                                    hold_min_indep=float(recipe.get("hold_min_indep", 3)))
            r["side"] = None if r["ic"] is None else ("HIGH" if r["ic"] > 0 else "LOW")
            r["p_disc"] = _r(r["p_disc"], 6)
        rows += part
    order = {s: i for i, s in enumerate(STATUSES)}
    rows.sort(key=lambda r: (r["h"], order[r["status"]], -abs(r["t_disc"] or 0.0)))
    return rows


def month_signs(g: Any, min_days: int) -> dict[str, Any]:
    """Months with at least ``min_days`` labelled days, and how many of them have a mean IC of the full sample's sign:
    a regime read beside the t (a factor that paid only in one stretch shows few same-sign months)."""
    import numpy as np

    m = g.assign(month=g["day"].str[:7]).groupby("month")["ic"].agg(["mean", "count"])
    m = m[m["count"] >= min_days]
    sign = np.sign(np.nanmean(g["ic"].to_numpy()))
    return {"months_n": int(len(m)), "months_same": int((np.sign(m["mean"]) == sign).sum()) if sign else 0}


def month_table(names: Sequence[str], daily: Mapping[str, Mapping[str, list[Any]]]) -> list[dict[str, Any]]:
    import pandas as pd

    out: list[dict[str, Any]] = []
    for h, dd in daily.items():
        if not dd["day"]:
            continue
        df = pd.DataFrame({"month": [d[:7] for d in dd["day"]], "f": dd["f"], "ic": dd["ic"]})
        g = df.groupby(["f", "month"])["ic"].agg(["mean", "count"]).reset_index()
        out += [{"feature": names[int(r.f)], "h": h, "month": r.month, "ic": _r(r["mean"]), "n_days": int(r["count"])} for _, r in g.iterrows()]
    return out


def market_table(names: Sequence[str], meta: Mapping[str, Mapping[str, Any]], medians: Mapping[str, tuple[Any, Any]],
                 fwd: Mapping[str, Mapping[str, float]], files_h: Mapping[str, int], recipe: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Exploratory: per feature x horizon, the rank correlation of its daily floor median with the floor's median forward
    return; n_indep = days / horizon files; halves by date. Date stamps are skipped (they trend with the calendar)."""
    import numpy as np
    import pandas as pd

    rows = [{"h": h, "day": day, "f": int(fi), "median": float(m), "mkt_fwd": fwd[h][day]}
            for day, (idx, med) in medians.items() for fi, m in zip(idx, med) if not np.isnan(m)
            for h in fwd if day in fwd[h]]
    if not rows:
        return []
    df = pd.DataFrame(rows)
    out: list[dict[str, Any]] = []
    min_days = int(recipe.get("market_min_days", 40))
    for (h, f), g in df.groupby(["h", "f"]):
        name = names[int(f)]
        if meta[name].get("scaling") == "stamp" or len(g) < min_days:
            continue
        g = g.sort_values("day")
        a = g["median"].rank().to_numpy()
        b = g["mkt_fwd"].rank().to_numpy()
        if np.std(a) == 0 or np.std(b) == 0:
            continue
        r = float(np.corrcoef(a, b)[0, 1])
        n_ind = max(len(g) / max(int(files_h.get(h, 1)), 1), 1.0)
        t = r * math.sqrt(max(n_ind - 2, 0) / max(1 - r * r, 1e-9)) if n_ind > 2 else None
        half = len(g) // 2
        r1 = float(np.corrcoef(a[:half], b[:half])[0, 1]) if half > 5 and np.std(a[:half]) > 0 and np.std(b[:half]) > 0 else None
        r2 = float(np.corrcoef(a[half:], b[half:])[0, 1]) if half > 5 and np.std(a[half:]) > 0 and np.std(b[half:]) > 0 else None
        out.append({"feature": name, "h": h, "n_days": len(g), "n_indep": _r(n_ind, 1), "rho": _r(r, 3), "t_indep": _r(t, 2),
                    "rho_h1": _r(r1, 3), "rho_h2": _r(r2, 3), "median_now": _r(g["median"].iloc[-1], 4),
                    "median_pct_rank_now": _r(g["median"].rank(pct=True).iloc[-1], 3)})
    out.sort(key=lambda r: -abs(r["t_indep"] or 0.0))
    return out


# --- output ------------------------------------------------------------------------------------------------


def highlights(payload: Mapping[str, Any], *, top: int = 12) -> list[str]:
    spec = payload["spec"]
    lines = [f"Field mining ({spec['catalog']} catalog) {spec['first_day']} to {spec['last_day']}: {spec['days']} days read, "
             f"{spec['features']} features, floor {spec['floor']}.",
             "status per horizon: " + "; ".join(f"{h}: " + ", ".join(f"{k} {v}" for k, v in s.items()) for h, s in spec["statuses"].items()),
             "Read t_disc / t_hold / q / halves / months before a mean; in-sample on one store, mostly one regime.", ""]
    feats = payload["features"]
    for h in spec["horizons"]:
        good = [r for r in feats if r["h"] == h and r["status"] in ("CONFIRMED", "REPLICATED")]
        lines.append(f"[{h}] CONFIRMED / REPLICATED by |t_disc| (side = which end leads; nov = max |corr| with a store feature):")
        for r in sorted(good, key=lambda r: -abs(r["t_disc"] or 0))[:top]:
            lines.append(f"  {r['status'][:4]} {r['feature']:58s} side {r['side']:4s} ic {r['ic']:+.4f} t_disc {r['t_disc']} t_hold {r['t_hold']} "
                         f"q {r['q']} months {r['months_same']}/{r['months_n']} h1/h2 {r['ic_h1']}/{r['ic_h2']} recent {r['ic_recent']} spread {r['spread']} "
                         f"up_top x{r['lift_up_top']} dn_bot x{r['lift_dn_bot']} nov {r['nov_corr']} ({r['nov_feature']})")
        legs = [(r, q_) for r in feats if r["h"] == h and r["status"] != "NOISE" for q_ in ("top", "bot") if r.get(f"tilt_{q_}")]
        fmt = lambda r, q_: f"{r['feature']} {q_} up x{r[f'lift_up_{q_}']} dn x{r[f'lift_dn_{q_}']} tilt {r[f'tilt_{q_}']}"  # noqa: E731
        for label, key in (("big moves lean UP (quintile by tilt, among features that pass q)", lambda x: -x[0][f"tilt_{x[1]}"]),
                           ("big moves lean DOWN", lambda x: x[0][f"tilt_{x[1]}"]),
                           ("both tails fat (volatility, no direction: min of the two lifts)",
                            lambda x: -min(x[0][f"lift_up_{x[1]}"] or 0, x[0][f"lift_dn_{x[1]}"] or 0))):
            if legs:
                lines.append(f"[{h}] {label}: " + "; ".join(fmt(r, q_) for r, q_ in sorted(legs, key=key)[:6]))
        lines.append("")
    if payload.get("promote"):
        lines.append("PROMOTE candidates (CONFIRMED, not a copy of a store feature): " +
                     "; ".join(f"{p['feature']} [{p['h']}] side {p['side']}" for p in payload["promote"][:20]))
    mk = [m for m in payload.get("market") or [] if m.get("t_indep") is not None][:8]
    if mk:
        lines.append("MARKET (exploratory, floor median vs the floor's forward return): " +
                     "; ".join(f"{m['feature']} [{m['h']}] rho {m['rho']} t {m['t_indep']} h1/h2 {m['rho_h1']}/{m['rho_h2']} now pct {m['median_pct_rank_now']}" for m in mk))
    return lines


def write_field_mining(payload: Mapping[str, Any], out_dir: str | Path) -> dict[str, Any]:
    """Run folder: features / months / market / promote / read_log via run_export, plus the ``daily`` table in the
    same DuckDB and highlights.log."""
    import duckdb
    import pandas as pd

    from generic_utils.run_export import write_run_export

    spec = payload["spec"]
    notes = [
        "features: one row per feature x horizon: ic (mean daily Spearman IC with the forward excess), t_all (Newey-West, lag = "
        "horizon files - 1), hit (share of days with IC > 0), ic_ind / t_ind (industry-neutral), spread / t_spread (top minus bottom "
        "quantile excess, pp), ic_h1 / ic_h2 (halves by date), ic_disc / t_disc on the discovery days, ic_hold / t_hold on the held-out "
        "last days (purged by the horizon), q (Benjamini-Hochberg on t_disc across the horizon's features), status, side (HIGH: the "
        "high end leads; LOW: the low end), lift_up_* / lift_dn_* (pooled share of big up / down moves in the top / bottom quantile "
        "over the base rate p_*_base), nov_corr / nov_feature (max mean |rank corr| with a panel store feature).",
        "feature names: <column>[/px | /mcap][__d<k> | __p<k>]: /px divided by the close, /mcap by the market cap, __d<k> the change "
        "over k files, __p<k> the percent change (both values > 0). kind / scaling repeat that.",
        "months: mean IC per calendar month; daily: every day's n, ic, ic_ind, spread (in the DuckDB only); market: exploratory time "
        "series (floor median vs floor forward return, n_indep = days / files); promote: CONFIRMED and not a copy of a store feature.",
        "In-sample on one store and mostly one regime; overlapping labels; tails pooled over overlapping days. A candidate is for the "
        "store recipe and the signal lab to follow, never a trade or a gate.",
    ]
    exported = write_run_export(out_dir, tool="generic_utils.field_mining",
                                tables={"features": payload["features"], "months": payload["months"], "market": payload["market"],
                                        "promote": payload["promote"], "read_log": payload["read_log"]},
                                sources={"store": spec["store"], "all_fields_root": spec["all_fields_root"]}, notes=notes,
                                extra={"spec": spec}, duckdb_name="field_mining.duckdb")
    if payload.get("daily"):
        con = duckdb.connect(str(Path(out_dir) / "field_mining.duckdb"))
        try:
            daily_df = pd.DataFrame(payload["daily"])
            con.register("daily_df", daily_df)
            con.execute("CREATE OR REPLACE TABLE daily AS SELECT * FROM daily_df")
        finally:
            con.close()
    (Path(out_dir) / "highlights.log").write_text("\n".join(highlights(payload)) + "\n", encoding="utf-8")
    exported["highlights"] = (Path(out_dir) / "highlights.log").as_posix()
    return exported


def default_out_dir(catalog: str) -> Path:
    return DEFAULT_OUT / f"{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M')}_{catalog}"


def field_mining_local_main() -> None:
    # ===== edit params here =====
    catalog = "focused"   # or "full" (the ~3.5k catalog on the days a full scan ran)
    # ===== end params =====
    payload = mine(catalog=catalog, printer=print)
    print(write_field_mining(payload, default_out_dir(catalog)))


if __name__ == "__main__":
    field_mining_local_main()
