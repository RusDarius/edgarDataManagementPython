"""Ticket odds: what a ticket's own levels did on the panel store's price paths - the win at the target, the loss at
the kill, the win missed when the ticket is skipped or left resting, and the cash the money earns instead.

Backward, on the panel store (split-guarded closes, US floor): every floor name on every ``start_every_files``-th
store day with a 20-row volatility (``rvol_20``, the standard deviation of the daily change in percent) is an
analog start. A ticket's levels (limit, target, kill, measured from its mark) are put in units of the ticket's own
volatility today and laid on every analog path in the analog's units, so a 3%-a-day name and a 9%-a-day name are
read at the same stretch. Per ticket x horizon x cell (recipe ``cells``: every start, the ticket's cluster, a
volatility band around the ticket's, the recent starts, a dated window of starts ``start_from`` / ``start_to``):

- fill: a long fills on the first close at or under its limit (no limit, or a limit at or over the mark = a mark
  order, filled at the start); a short on the first close at or over its limit.
- NOFILL_RUN: the target printed before the limit filled (the missed win of waiting); NOFILL: neither.
- after the fill, WIN = the first close through the target, LOSS = the first close through the kill (the close
  that crossed, so a gap through the kill counts in full), OPEN = neither inside the horizon (its last close).

Only starts whose window is complete count (the horizon fits inside the store and the segment), so the last
``horizon`` days of starts are not read. Closes only: a limit that filled intraday without a close through it is
not seen, and a fill is booked at the limit price.

Dollars on the ticket's size: ``win_usd`` / ``loss_usd`` / ``open_usd`` (the mean outcome in that state),
``ev_usd`` (filled paths at their outcome, unfilled paths at the cash rate), ``cash_usd`` (the size at the cash
rate for the horizon), ``ev_cash_usd`` = ev_usd - cash_usd, ``missed_usd`` (a mark order: p_win x win_usd, what
skipping it gives up when it works; a limit: p_run x the win from the mark, what waiting gives up), ``loss_risk_usd``
= p_loss x loss_usd. Frequencies of a young store (mostly rising until October 2026), not forecasts. No ranking, no
composite, no course: tickets, sizes and levels are the caller's; cells, horizons, the floor and the cash rate are
recipe knobs (config/generic_utils/ticket_odds.json).
"""

from __future__ import annotations

import csv
import json
import math
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Mapping, Sequence

from generic_utils.panel_store import REPO_ROOT, load_store_recipe
from generic_utils.ranking import to_float

_f = to_float
DEFAULT_RECIPE = REPO_ROOT / "config" / "generic_utils" / "ticket_odds.json"
STATES = ("NOFILL", "NOFILL_RUN", "WIN", "LOSS", "OPEN")
_EPOCH = date(1970, 1, 1)


def load_recipe(path: str | Path | None = None) -> dict[str, Any]:
    p = Path(path) if path else DEFAULT_RECIPE
    return json.loads(p.read_text(encoding="utf-8"))


def _r(value: Any, digits: int = 2) -> float | None:
    v = _f(value)
    return None if v is None or math.isnan(v) else round(v, digits)


# --- paths ---------------------------------------------------------------------------------------------------


def build_paths(sym: Any, day: Any, close: Any, seg: Any, sig: Any, start: Any, *, h_max: int) -> dict[str, Any]:
    """Forward log paths for every start row (rows sorted by symbol, day).

    ``sym`` / ``seg`` are integer codes (symbol, split segment), ``day`` integer days, ``sig`` the start's daily
    volatility as a fraction, ``start`` a bool mask. Returns ``lr`` (starts x steps, log close vs the start, NaN off
    the path), ``dd`` (days from the start), ``seen`` (days to the segment's last row) and the start arrays.
    """
    import numpy as np

    sym, day, seg = np.asarray(sym), np.asarray(day, dtype=np.int64), np.asarray(seg)
    lc = np.log(np.asarray(close, dtype=np.float64))
    n = len(lc)
    udays = np.unique(day)
    reach = np.searchsorted(udays, udays + h_max, side="right") - np.arange(len(udays)) - 1
    k_max = max(int(reach.max()) if len(reach) else 0, 1)
    idx = np.nonzero(np.asarray(start, dtype=bool))[0]
    lr = np.full((len(idx), k_max), np.nan, dtype=np.float32)
    dd = np.full((len(idx), k_max), 32767, dtype=np.int32)
    for k in range(1, k_max + 1):
        j = idx + k
        ok = j < n
        jj = np.where(ok, j, n - 1)
        ok &= (sym[jj] == sym[idx]) & (seg[jj] == seg[idx])
        gap = day[jj] - day[idx]
        ok &= gap <= h_max
        lr[:, k - 1] = np.where(ok, lc[jj] - lc[idx], np.nan)
        dd[:, k - 1] = np.where(ok, gap, 32767)
    # last day of each (symbol, segment) run (rows are sorted, so a run is contiguous)
    brk = np.ones(n, dtype=bool)
    if n > 1:
        brk[:-1] = (sym[1:] != sym[:-1]) | (seg[1:] != seg[:-1])
    ends = np.nonzero(brk)[0]
    last = day[ends][np.searchsorted(ends, np.arange(n))] if n else day.copy()
    _, day_code = np.unique(day[idx], return_inverse=True)
    return {"lr": lr, "dd": dd, "seen": (last - day)[idx], "idx": idx, "day": day[idx], "sym": sym[idx],
            "sig": np.asarray(sig, dtype=np.float64)[idx], "day_code": day_code.astype(np.int64)}


def _first(mask: Any, big: int) -> Any:
    import numpy as np

    return np.where(mask.any(1), mask.argmax(1), big)


def _side_cache(paths: Any, sign: int) -> dict[str, Any]:
    """Ticket-independent arrays for one side, built once per ``paths``: z (log path over the start's volatility,
    signed), its running max / min along the row (NaN off the path), cached in ``paths['_cache']``."""
    import numpy as np

    cache = paths.setdefault("_cache", {}) if isinstance(paths, dict) else {}
    key = ("side", int(sign))
    if key not in cache:
        with np.errstate(invalid="ignore", divide="ignore"):
            z = sign * paths["lr"] / paths["sig"][:, None]
        cache[key] = {"z": z, "runmax": np.fmax.accumulate(z, axis=1), "runmin": np.fmin.accumulate(z, axis=1)}
    return cache[key]


def _window_cache(paths: Any, h: int) -> dict[str, Any] | None:
    """Per horizon: the length of each start's window (``dd <= h`` and on the path). None when a window is not a
    prefix of its row (the fast first-hit read needs one); callers then use the mask read."""
    import numpy as np

    cache = paths.setdefault("_cache", {}) if isinstance(paths, dict) else {}
    key = ("window", int(h))
    if key not in cache:
        inside = (paths["dd"] <= h) & ~np.isnan(paths["lr"])
        prefix = bool(np.all(inside[:, 1:] <= inside[:, :-1])) if inside.shape[1] > 1 else True
        cache[key] = {"length": inside.sum(1)} if prefix else None
    return cache[key]


def _first_cross(run: Any, level: float, length: Any, big: int, *, up: bool) -> Any:
    """First column whose running max reaches ``level`` (``up``) or whose running min reaches it, inside the window;
    ``big`` when it does not happen. The running extreme is monotone, so the first hit is the count of columns
    before it."""
    import numpy as np

    with np.errstate(invalid="ignore"):
        before = (run < level).sum(1) if up else (run > level).sum(1)
    return np.where(before < length, before, big)


def evaluate(paths: Mapping[str, Any], *, x_fill: float, x_target: float, x_kill: float, sig_t: float, sign: int,
             h: int, tol: int, clip: Sequence[float] = (-100.0, 400.0)) -> dict[str, Any]:
    """Per start: state code (index into STATES, -1 = window incomplete), profit % from the fill (from the mark for
    NOFILL_RUN), days to the event. Levels ``x_*`` are sign-adjusted log distances from the mark over ``sig_t``.

    Fast read: z, its running extremes and each window's length are built once per ``paths`` (``_side_cache``,
    ``_window_cache``) and every first hit is read off them. A kill sits behind the fill and a target beyond it, so
    the first target / kill after the fill is the first one overall unless the target printed before the fill
    (NOFILL_RUN). The mask read (``_evaluate_masks``) gives the same states and is used when a window is not a
    prefix of its row."""
    import numpy as np

    win = _window_cache(paths, h) if x_target > max(x_fill, 0.0) and x_kill < min(x_fill, 0.0) else None
    if win is None:
        return _evaluate_masks(paths, x_fill=x_fill, x_target=x_target, x_kill=x_kill, sig_t=sig_t, sign=sign, h=h,
                               tol=tol, clip=clip)
    side = _side_cache(paths, sign)
    z, length = side["z"], win["length"]
    n, k = z.shape
    big = k + 1
    mark_order = x_fill >= 0
    if mark_order:
        kf = np.full(n, -1)
        filled = np.ones(n, dtype=bool)
    else:
        kf = _first_cross(side["runmin"], x_fill, length, big, up=False)
        filled = kf < big
    kt_any = _first_cross(side["runmax"], x_target, length, big, up=True)
    kk_any = _first_cross(side["runmin"], x_kill, length, big, up=False)
    run = (kt_any < kf) if not mark_order else np.zeros(n, dtype=bool)
    kt = np.where(filled, kt_any, big)
    kk = np.where(filled, kk_any, big)
    last_in = np.where(length > 0, length - 1, 0)
    return _states(paths, z, kf, kt_any, kt, kk, run, filled, last_in, x_fill=x_fill, sig_t=sig_t, sign=sign, h=h,
                   tol=tol, clip=clip, mark_order=mark_order)


def _evaluate_masks(paths: Mapping[str, Any], *, x_fill: float, x_target: float, x_kill: float, sig_t: float, sign: int,
                    h: int, tol: int, clip: Sequence[float] = (-100.0, 400.0)) -> dict[str, Any]:
    """The mask read of ``evaluate`` (one n x k mask per level): the reference the fast read is tested against."""
    import numpy as np

    lr, dd = paths["lr"], paths["dd"]
    n, k = lr.shape
    big = k + 1
    with np.errstate(invalid="ignore", divide="ignore"):
        z = sign * lr / paths["sig"][:, None]
    inside = (dd <= h) & ~np.isnan(z)
    cols = np.arange(k)[None, :]
    mark_order = x_fill >= 0
    if mark_order:
        kf = np.full(n, -1)
        filled = np.ones(n, dtype=bool)
    else:
        kf = _first(inside & (z <= x_fill), big)
        filled = kf < big
    kt_any = _first(inside & (z >= x_target), big)
    after = cols >= kf[:, None]
    kt = _first(inside & after & (z >= x_target), big)
    kk = _first(inside & after & (z <= x_kill), big)
    run = (kt_any < kf) if not mark_order else np.zeros(n, dtype=bool)
    last_in = np.where(inside.any(1), k - 1 - inside[:, ::-1].argmax(1), 0)
    return _states(paths, z, kf, kt_any, kt, kk, run, filled, last_in, x_fill=x_fill, sig_t=sig_t, sign=sign, h=h,
                   tol=tol, clip=clip, mark_order=mark_order)


def _states(paths: Mapping[str, Any], z: Any, kf: Any, kt_any: Any, kt: Any, kk: Any, run: Any, filled: Any, last_in: Any, *,
            x_fill: float, sig_t: float, sign: int, h: int, tol: int, clip: Sequence[float], mark_order: bool) -> dict[str, Any]:
    import numpy as np

    dd = paths["dd"]
    n, k = z.shape
    big = k + 1
    state = np.full(n, 0)
    state[run] = 1
    live = filled & ~run
    state[live & (kt < kk)] = 2
    state[live & (kk < kt)] = 3
    state[live & (kt == big) & (kk == big)] = 4
    state[paths["seen"] < h - tol] = -1
    event = np.select([state == 1, state == 2, state == 3, state == 4], [kt_any, kt, kk, last_in], default=0)
    event = np.clip(event, 0, k - 1)
    rows = np.arange(n)
    z_ev = np.nan_to_num(z[rows, event].astype(np.float64))
    base = np.where(state == 1, 0.0, 0.0 if mark_order else x_fill)
    u = (z_ev - base) * sig_t
    profit = (np.expm1(u) if sign > 0 else -np.expm1(-u)) * 100.0
    profit = np.clip(profit, clip[0], clip[1])
    days = dd[rows, event].astype(np.float64)
    profit[(state == 0) | (state == -1)] = np.nan
    days[(state == 0) | (state == -1) | (state == 4)] = np.nan
    return {"state": state, "profit": profit, "days": days}


def _n_distinct(codes: Any) -> int:
    """Distinct non-negative integer codes (a bincount instead of a sort)."""
    import numpy as np

    codes = np.asarray(codes)
    if not len(codes):
        return 0
    if codes.dtype.kind not in "iu" or int(codes.min()) < 0:
        return int(len(np.unique(codes)))
    return int(np.count_nonzero(np.bincount(codes)))


def summarize(out: Mapping[str, Any], mask: Any, paths: Mapping[str, Any], *, size: float, cash_pct: float,
              mark_order: bool) -> dict[str, Any]:
    """One cell's read: counts, state odds, mean outcome per state, EV against cash, dollars on ``size``."""
    import numpy as np

    st, pf, dy = out["state"], out["profit"], out["days"]
    use = np.asarray(mask, dtype=bool) & (st >= 0)
    n = int(use.sum())
    rec: dict[str, Any] = {"n": n, "n_names": _n_distinct(paths["sym"][use]) if n else 0,
                           "n_days": _n_distinct(paths["day_code"][use]) if n and "day_code" in paths else
                           int(len(np.unique(paths["day"][use]))) if n else 0}
    if n:
        d0 = int(paths["day"][use].min())
        d1 = int(paths["day"][use].max())
        rec["first_start"] = (_EPOCH + timedelta(days=d0)).isoformat()
        rec["last_start"] = (_EPOCH + timedelta(days=d1)).isoformat()
    if not n:
        return rec
    s, p, d = st[use], pf[use], dy[use]
    for code, name in ((1, "run"), (2, "win"), (3, "loss"), (4, "open")):
        hit = s == code
        rec[f"p_{name}"] = round(float(hit.mean()) * 100.0, 1)
        rec[f"{name}_pct"] = _r(float(np.nanmean(p[hit]))) if hit.any() else None
    filled = (s >= 2) & (s <= 4)
    rec["p_fill"] = round(float(filled.mean()) * 100.0, 1)
    rec["q10_pct"] = _r(float(np.nanquantile(p[filled], 0.10))) if filled.any() else None
    ev = np.where(filled, np.nan_to_num(p), cash_pct)
    rec["ev_pct"] = _r(float(ev.mean()))
    rec["cash_pct"] = _r(cash_pct, 3)
    rec["ev_cash_pct"] = _r(float(ev.mean()) - cash_pct)
    for code, name in ((2, "win"), (3, "loss")):
        hit = s == code
        rec[f"days_{name}_med"] = _r(float(np.nanmedian(d[hit])), 0) if hit.any() else None
    k = size / 100.0
    for name in ("win", "loss", "open", "run"):
        v = rec.get(f"{name}_pct")
        rec[f"{name}_usd"] = None if v is None else round(v * k)
    rec["ev_usd"] = round(rec["ev_pct"] * k)
    rec["cash_usd"] = round(cash_pct * k)
    rec["ev_cash_usd"] = round(rec["ev_cash_pct"] * k)
    win_usd, run_usd, loss_usd = rec.get("win_usd") or 0, rec.get("run_usd") or 0, rec.get("loss_usd") or 0
    rec["missed_usd"] = round(rec["p_win"] / 100.0 * win_usd) if mark_order else round(rec["p_run"] / 100.0 * run_usd)
    rec["loss_risk_usd"] = round(rec["p_loss"] / 100.0 * loss_usd)
    return rec


# --- store and tickets ---------------------------------------------------------------------------------------


def _lit(text: str) -> str:
    return "'" + str(text).replace("'", "''") + "'"


def load_store(con: Any, recipe: Mapping[str, Any]) -> dict[str, Any]:
    """Rows of the store's features on the recipe's exchanges, sorted by symbol and day, plus the cluster flag."""
    import numpy as np

    from generic_utils.downside_risk import cluster_members

    ex = ", ".join(_lit(e) for e in (recipe.get("floor") or {}).get("exchanges") or ["NASDAQ", "NYSE", "AMEX"])
    df = con.execute(f"""SELECT symbol, ind, as_of, close, coalesce(split_seq, 0) AS seg, rvol_20, mcap
        FROM features WHERE close > 0 AND exchange IN ({ex}) ORDER BY symbol, as_of""").fetchdf()
    inds, ids = cluster_members(recipe)
    tick = df["symbol"].str.split(":").str[-1].str.upper()
    df["cl"] = df["ind"].isin(inds) | tick.isin(ids)
    df["day"] = (df["as_of"] - np.datetime64("1970-01-01")).dt.days.astype(np.int64)
    df["code"] = df["symbol"].astype("category").cat.codes.astype(np.int64)
    return {"df": df, "cluster_inds": inds, "cluster_ids": ids}


def read_tickets(path: str | Path) -> list[dict[str, Any]]:
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return [dict(r) for r in csv.DictReader(fh) if (r.get("symbol") or "").strip()]


def build_ticket_odds(tickets: Sequence[Mapping[str, Any]], *, recipe: Mapping[str, Any] | None = None,
                      store: str | Path | None = None, source: str = "") -> dict[str, Any]:
    import duckdb
    import numpy as np

    recipe = dict(recipe or load_recipe())
    store_recipe = load_store_recipe()
    path = Path(store or store_recipe.get("path") or "")
    path = path if path.is_absolute() else REPO_ROOT / path
    if not path.exists():
        raise FileNotFoundError(f"{path} missing: run tv_scan_cli.py panel-store first")
    hs = [int(h) for h in recipe.get("horizons_days") or [14, 28, 56]]
    tol = int(recipe.get("window_tolerance_days") or 3)
    every = max(int(recipe.get("start_every_files") or 1), 1)
    floor = recipe.get("floor") or {}
    sig_lo, sig_hi = (recipe.get("vol_clip_pct") or [0.5, 25.0])[:2]
    clip = recipe.get("clip_pct") or [-100.0, 400.0]
    cash_rate = float(recipe.get("cash_rate_pct") or 0.0)
    con = duckdb.connect(str(path), read_only=True)
    try:
        st = load_store(con, recipe)
    finally:
        con.close()
    df = st["df"]
    udays = np.unique(df["day"].to_numpy())
    pick = set(udays[::-1][::every].tolist())
    vol = df["rvol_20"].to_numpy(dtype=np.float64)
    start = (df["day"].isin(pick).to_numpy() & (df["mcap"].fillna(0).to_numpy() >= float(floor.get("mcap_min") or 0))
             & np.isfinite(vol) & (vol > 0))
    sig = np.clip(np.nan_to_num(vol, nan=1.0), sig_lo, sig_hi) / 100.0
    paths = build_paths(df["code"].to_numpy(), df["day"].to_numpy(), df["close"].to_numpy(dtype=np.float64),
                        df["seg"].to_numpy(), sig, start, h_max=max(hs))
    cl = df["cl"].to_numpy()[paths["idx"]]
    store_last = int(udays.max())
    newest = df[df["day"] == store_last].set_index("symbol")
    newest_any = df.groupby("symbol").tail(1).set_index("symbol")
    cells = list(recipe.get("cells") or [{"cell": "all"}])
    primary, check = str(recipe.get("primary_cell") or cells[0]["cell"]), str(recipe.get("check_cell") or cells[-1]["cell"])
    odds: list[dict[str, Any]] = []
    wide: list[dict[str, Any]] = []
    missing: list[str] = []
    for t in tickets:
        symbol = str(t.get("symbol") or "").strip()
        side = str(t.get("side") or "long").strip().lower()
        sign = -1 if side.startswith("s") else 1
        row = newest.loc[symbol] if symbol in newest.index else (newest_any.loc[symbol] if symbol in newest_any.index else None)
        mark = _f(t.get("mark")) or (_f(row["close"]) if row is not None else None)
        vol_t = _f(t.get("vol")) or (_f(row["rvol_20"]) if row is not None else None)
        size, target, kill = _f(t.get("size_usd")), _f(t.get("target")), _f(t.get("kill"))
        limit = _f(t.get("limit"))
        if not (mark and vol_t and size and target and kill):
            missing.append(symbol)
            wide.append({**t, "note": "missing mark / vol / size / target / kill"})
            continue
        sig_t = min(max(vol_t, sig_lo), sig_hi) / 100.0
        fill = limit if limit and (limit < mark if sign > 0 else limit > mark) else mark
        x_fill = sign * math.log(fill / mark) / sig_t
        x_target = sign * math.log(target / mark) / sig_t
        x_kill = sign * math.log(kill / mark) / sig_t
        mark_order = x_fill >= 0
        flag = str(t.get("cluster") or "").strip().lower()
        t_cl = (flag in ("1", "true", "ai", "yes")) if flag else bool(row["cl"]) if row is not None else False
        base = {k: t.get(k) for k in t.keys()}
        base.update({"symbol": symbol, "side": "short" if sign < 0 else "long", "mark": _r(mark, 4), "fill_px": _r(fill, 4),
                     "order": "mark" if mark_order else "limit", "vol_pct": _r(vol_t), "cluster": "ai" if t_cl else "rest",
                     "fill_vs_mark_pct": _r((fill / mark - 1) * 100), "target_from_fill_pct": _r((target / fill - 1) * 100),
                     "kill_from_fill_pct": _r((kill / fill - 1) * 100), "target_sig": _r(x_target - min(x_fill, 0.0)),
                     "kill_sig": _r(x_kill - min(x_fill, 0.0))})
        if x_target <= max(x_fill, 0.0) or x_kill >= min(x_fill, 0.0):
            missing.append(symbol)
            wide.append({**base, "note": "target must sit beyond the fill and the kill behind it on the ticket's side"})
            continue
        flat = dict(base)
        for h in hs:
            out = evaluate(paths, x_fill=x_fill, x_target=x_target, x_kill=x_kill, sig_t=sig_t, sign=sign, h=h, tol=tol, clip=clip)
            last_start = store_last - (h - tol)
            cash_pct = cash_rate * h / 365.0
            for c in cells:
                m = np.ones(len(cl), dtype=bool)
                if c.get("same_cluster"):
                    m &= cl == t_cl
                vr = c.get("vol_ratio")
                if vr:
                    m &= (paths["sig"] >= sig_t * float(vr[0])) & (paths["sig"] <= sig_t * float(vr[1]))
                rd = c.get("recent_days")
                if rd:
                    m &= paths["day"] >= last_start - int(rd)
                if c.get("start_from"):
                    m &= paths["day"] >= (date.fromisoformat(str(c["start_from"])) - _EPOCH).days
                if c.get("start_to"):
                    m &= paths["day"] <= (date.fromisoformat(str(c["start_to"])) - _EPOCH).days
                rec = summarize(out, m, paths, size=size, cash_pct=cash_pct, mark_order=mark_order)
                odds.append({"symbol": symbol, "label": t.get("label"), "side": base["side"], "order": base["order"],
                             "h": h, "cell": c["cell"], "size_usd": size, **rec})
                if c["cell"] in (primary, check):
                    pre = "" if c["cell"] == primary else "rc_"
                    for key in ("n", "p_fill", "p_run", "p_win", "p_loss", "p_open", "win_pct", "loss_pct", "q10_pct",
                                "ev_cash_pct", "win_usd", "loss_usd", "ev_cash_usd", "missed_usd", "loss_risk_usd",
                                "days_win_med", "days_loss_med"):
                        if pre and key not in ("n", "p_win", "p_loss", "p_run", "ev_cash_usd", "missed_usd"):
                            continue
                        flat[f"{pre}{key}_{h}"] = rec.get(key)
        wide.append(flat)
    spec = {"store": str(path), "source": source, "first_day": (_EPOCH + timedelta(days=int(udays.min()))).isoformat(),
            "last_day": (_EPOCH + timedelta(days=store_last)).isoformat(), "starts": int(len(paths["idx"])),
            "start_every_files": every, "horizons_days": hs, "cells": [c["cell"] for c in cells], "primary_cell": primary,
            "check_cell": check, "cash_rate_pct": cash_rate, "n_tickets": len(tickets), "missing": missing,
            "cluster_industries": st["cluster_inds"], "cluster_ids": st["cluster_ids"]}
    return {"spec": spec, "tickets": wide, "odds": odds}


def write_ticket_odds(payload: Mapping[str, Any], out_dir: str | Path) -> dict[str, Any]:
    from generic_utils.run_export import write_run_export

    spec = payload["spec"]
    notes = [
        f"Store {spec['first_day']} to {spec['last_day']}: {spec['starts']} analog starts (US floor, a start every "
        f"{spec['start_every_files']} files); complete windows only, so the last horizon's days of starts are not read.",
        "Each ticket's levels are in units of its own rvol_20 today and laid on each analog path in the analog's units. "
        "Fills, targets and kills are read on closes; a limit fills at its price on the first close through it.",
        "odds: per ticket x horizon x cell: p_fill, p_run (target before the fill), p_win / p_loss / p_open after the fill, the mean "
        "outcome per state from the fill (win_pct, loss_pct incl. gaps through the kill, open_pct at the horizon), q10_pct of filled "
        "outcomes, ev_pct (unfilled paths earn cash), cash_pct (cash_rate_pct x h / 365), dollars on size_usd, missed_usd "
        "(mark order: p_win x win_usd; limit: p_run x run_usd), loss_risk_usd (p_loss x loss_usd).",
        f"tickets: the input rows with the primary cell ({spec['primary_cell']}) per horizon and rc_* = the check cell ({spec['check_cell']}).",
        "Frequencies of a young, mostly rising store; overlapping starts. No ranking, no composite, no course.",
    ]
    return write_run_export(out_dir, tool="generic_utils.ticket_odds", tables={"tickets": payload["tickets"], "odds": payload["odds"]},
                            sources={"store": spec["store"], "tickets": spec["source"]}, notes=notes, extra={"spec": spec},
                            duckdb_name="ticket_odds.duckdb")


def ticket_odds_local_main() -> None:
    from generic_utils.brief_history import latest_pack_dir

    pack = latest_pack_dir(REPO_ROOT / "logs" / "tradingview_analysis" / "operator_briefing" / "runs")
    if pack is None:
        raise SystemExit("No briefing_pack_* folder found")
    src = pack / "ticket_odds" / "tickets_in.csv"
    if not src.exists():
        raise SystemExit(f"{src} missing: write the tickets (symbol, side, size_usd, mark, limit, target, kill) first")
    print(write_ticket_odds(build_ticket_odds(read_tickets(src), source=str(src)), pack / "ticket_odds"))


if __name__ == "__main__":
    ticket_odds_local_main()
