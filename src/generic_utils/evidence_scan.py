"""Evidence scan: every US floor name read by every source the project measures, each read with its own record.

One direction per read, counted per horizon class (short 7d, mid 28d, long 56d) and per family, with the measured record
that stands behind the read beside it:

- store reads: the signal lab's measured features (``factor_summary``: verdict, IC, Newey-West t, industry-neutral IC,
  halves, up / down-market ICs). A read fires when the name sits in the top or bottom tail of the newest store day; its
  direction is the measured IC direction. BACKED = a STRONG / CONSISTENT verdict whose industry-neutral IC agrees; REGIME
  features are signed by the current market regime and counted apart; WEAK features are not read.
- pack reads with their own record: lane-book lanes (excess, block t, halves), basket-lab named baskets, the pack lists the
  name carries (scored on the call audit's record of each list), the alpha model's decile (trusted only in an OK / WEAK
  state, with the call audit's decile calibration), print-night set-up cells and pointers, the beat bar's expected reaction,
  the deterioration cell.
- context reads (event risk, value, street, outside flow): shown, never counted as backed.

Per name: backed up / down counts, families, REGIME and context counts, CONTRA reads (a read whose own record says the
opposite), a class per horizon (BACKED_UP / BACKED_DOWN / CONFLICT / MIXED / THIN), data-quality flags and the levels.
It does not rank into a composite, pick a course or size a ticket: classes are labels from counts and stated thresholds.
"""

from __future__ import annotations

import json
import math
import re
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RECIPE = REPO_ROOT / "config" / "generic_utils" / "evidence_scan.json"
HKEYS = ("short", "mid", "long")
BACKED = {"BACKED", "CELL", "MEASURED"}


def load_recipe(path: str | Path | None = None) -> dict[str, Any]:
    return json.loads(Path(path or DEFAULT_RECIPE).read_text(encoding="utf-8"))


def _f(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _r(v: Any, nd: int = 2) -> float | None:
    x = _f(v)
    return None if x is None else round(x, nd)


def _path(p: str | Path) -> Path:
    p = Path(p)
    return p if p.is_absolute() else REPO_ROOT / p


def _q(name: str) -> str:
    return '"' + str(name).replace('"', '""') + '"'


def _cond(value: Any, rule: str | None) -> bool:
    """'>0', '<=-2', 'in A|B' against one value; False when the rule or the value is missing."""
    if not rule or value in (None, ""):
        return False
    if rule.startswith("in "):
        return str(value) in rule[3:].split("|")
    m = re.match(r"^(>=|<=|>|<|=)\s*(-?[\d.]+)$", rule.strip())
    v = _f(value)
    if not m or v is None:
        return False
    x = float(m.group(2))
    return {">": v > x, "<": v < x, ">=": v >= x, "<=": v <= x, "=": v == x}[m.group(1)]


def _rows(con: Any, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
    cur = con.execute(sql, list(params))
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r)) for r in cur.fetchall()]


def _table(db: Path, table: str, cols: Sequence[str] | None = None, where: str = "") -> list[dict[str, Any]]:
    """Rows of one table (the columns that exist); [] when the file or the table is missing."""
    import duckdb

    if not db.exists():
        return []
    con = duckdb.connect(str(db), read_only=True)
    try:
        have = [r[0] for r in con.execute("SELECT column_name FROM information_schema.columns WHERE table_name = ?", [table]).fetchall()]
        if not have:
            return []
        sel = ", ".join(_q(c) for c in (cols or have) if c in have) or "*"
        return _rows(con, f"SELECT {sel} FROM {_q(table)} {where}")
    finally:
        con.close()


# ---------------------------------------------------------------- records


def _store_records(pack: Path, recipe: Mapping[str, Any], regime_up: bool) -> list[dict[str, Any]]:
    """The measured features to read at each horizon class: one row per (feature, horizon) with its record."""
    sr = recipe.get("store_reads") or {}
    backed, regime = set(sr.get("backed_verdicts") or ["STRONG", "CONSISTENT"]), set(sr.get("regime_verdicts") or ["REGIME"])
    fam_map = sr.get("family_map") or {}
    hmap = recipe.get("horizons") or {"short": "7d", "mid": "28d", "long": "56d"}
    rows = _table(pack / "signal_lab" / "signal_lab.duckdb", "factor_summary")
    out = []
    for r in rows:
        hk = next((k for k, h in hmap.items() if h == r.get("horizon")), None)
        if hk is None or r.get("verdict") not in backed | regime:
            continue
        ic, ind = _f(r.get("ic_mean")), _f(r.get("ic_ind"))
        if r["verdict"] in regime:
            ic_side = _f(r.get("ic_up_mkt" if regime_up else "ic_down_mkt"))
            if ic_side is None or ic_side == 0:
                continue
            sign, status = (1 if ic_side > 0 else -1), "REGIME"
        else:
            sign = 1 if (r.get("direction") == "higher") else -1
            agree = ind is not None and ic is not None and (ind > 0) == (ic > 0)
            status = "BACKED" if (agree or not sr.get("require_ind_sign", True)) else "IND_DRIVEN"
        out.append({"horizon": hk, "feature": r["feature"], "family": fam_map.get(r.get("family"), r.get("family")), "label": r.get("label"),
                    "verdict": r["verdict"], "status": status, "sign": sign, "ic": _r(ic, 4), "ic_ind": _r(ind, 4), "t_nw": _r(r.get("ic_t_nw")),
                    "ic_h1": _r(r.get("ic_h1"), 4), "ic_h2": _r(r.get("ic_h2"), 4), "ic_recent": _r(r.get("ic_recent"), 4),
                    "ic_up_mkt": _r(r.get("ic_up_mkt"), 4), "ic_down_mkt": _r(r.get("ic_down_mkt"), 4), "last_label_day": str(r.get("last") or "")})
    return out


def _newest_basket_run(recipe: Mapping[str, Any], today: date) -> tuple[Path | None, int | None]:
    b = recipe.get("baskets") or {}
    root = _path(b.get("root") or "logs/tradingview_analysis/basket_lab")
    runs = sorted([p for p in root.glob("*/basket_lab.duckdb")], key=lambda p: p.parent.name) if root.exists() else []
    if not runs:
        return None, None
    db = runs[-1]
    try:
        age = (today - datetime.strptime(db.parent.name[:8], "%Y%m%d").date()).days
    except ValueError:
        age = None
    return db, age


# ---------------------------------------------------------------- build


def build_evidence_scan(pack: str | Path, recipe: Mapping[str, Any] | None = None, *, ids: Sequence[str] = (),
                        themes: Sequence[str] = (), store: str | Path | None = None, floor: float | None = None) -> dict[str, Any]:
    import duckdb

    from generic_utils.panel_store import default_store_path

    t0 = time.perf_counter()
    recipe = dict(recipe or load_recipe())
    pack = Path(pack)
    t_min = float(recipe.get("t_min") or 2.0)
    # a 0 in the recipe is a setting (no floor), so only a missing value takes the default
    floor = float(floor if floor is not None else 1e9 if recipe.get("floor_mcap") is None else recipe["floor_mcap"])
    exch = list(recipe.get("exchanges") or ["NASDAQ", "NYSE", "AMEX"])
    hmap = recipe.get("horizons") or {"short": "7d", "mid": "28d", "long": "56d"}
    sp = Path(store) if store else default_store_path()

    # ---- market regime (the signal lab's trailing-month cap-weighted move) and run-level checks
    market = _table(pack / "signal_lab" / "signal_lab.duckdb", "market", ["as_of", "mkt_regime"], "ORDER BY as_of DESC LIMIT 1")
    mkt_regime = _f(market[0]["mkt_regime"]) if market else None
    regime_up = (mkt_regime or 0) > 0
    srec = _store_records(pack, recipe, regime_up)
    feats = sorted({r["feature"] for r in srec})

    # ---- universe and tail ranks on the newest store day
    con = duckdb.connect()
    con.execute(f"ATTACH '{sp.as_posix()}' AS st (READ_ONLY)")
    fcols = {r[0] for r in con.execute("SELECT column_name FROM information_schema.columns WHERE table_catalog = 'st' AND table_name = 'features'").fetchall()}
    feats = [f for f in feats if f in fcols]
    day = con.execute("SELECT max(as_of) FROM st.features").fetchone()[0]
    named = {str(i).strip() for i in ids if str(i).strip()}
    theme_rows = []
    if themes:
        from generic_utils.event_risk import theme_members

        all_th = json.loads((REPO_ROOT / "config" / "generic_utils" / "themes.json").read_text(encoding="utf-8"))
        theme_rows = [theme_members(all_th[t]) for t in themes if t in all_th]
    keep = " OR ".join([f"f.symbol IN ({', '.join(repr(s) for s in sorted(n for n in named if ':' in n))})"] if any(":" in n for n in named) else [])
    ex_list = ", ".join(repr(e) for e in exch)
    where = f"(f.mcap >= {floor} AND f.exchange IN ({ex_list}))" + (f" OR {keep}" if keep else "")
    prs = ", ".join(f"CASE WHEN f.{_q(c)} IS NULL THEN NULL ELSE percent_rank() OVER (PARTITION BY f.{_q(c)} IS NULL ORDER BY f.{_q(c)}) END AS {_q('pr_' + c)}"
                    for c in feats)
    extra = [c for c in ("dollar_vol", "ind", "sector", "exchange", "mcap", "close", "split_seq") if c in fcols]
    base = _rows(con, f"""SELECT f.symbol, {', '.join('f.' + _q(c) for c in extra)}{', ' + ', '.join('f.' + _q(c) for c in feats) if feats else ''}{', ' + prs if prs else ''}
        FROM st.features f WHERE f.as_of = ? AND ({where})""", [day])
    # bare named tickers (no exchange) match by ticker
    bare = {n.upper() for n in named if ":" not in n}
    if bare:
        have = {r["symbol"] for r in base}
        more = [r for r in _rows(con, f"SELECT f.symbol, {', '.join('f.' + _q(c) for c in extra)} FROM st.features f WHERE f.as_of = ?", [day])
                if r["symbol"].split(":")[-1].upper() in bare and r["symbol"] not in have]
        base += more
    tables = {r[0] for r in con.execute("SELECT table_name FROM information_schema.tables WHERE table_catalog = 'st'").fetchall()}
    flags: dict[str, tuple[int, int]] = {}
    if "series" in tables:
        q = recipe.get("quality") or {}
        for r in _rows(con, f"""SELECT symbol, max(COALESCE(split_flag, 0)::INT) AS sp, max(COALESCE(spike_flag, 0)::INT) AS sk FROM st.series
                WHERE as_of > ?::DATE - INTERVAL {int(q.get('split_days') or 10)} DAY GROUP BY symbol""", [day]):
            flags[r["symbol"]] = (int(r["sp"] or 0), int(r["sk"] or 0))
    con.close()

    # ---- pack joins
    def by_symbol(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        return {str(r["symbol"]): r for r in rows if r.get("symbol")}

    board = by_symbol(_table(pack / "board" / "board.duckdb", "names", ["symbol"] + list(recipe.get("board_fields") or [])))
    lb_names = by_symbol(_table(pack / "lane_book" / "lane_book.duckdb", "names", ["symbol", "lanes", "avoid", "ai"]))
    lanes = {str(r["lane"]): r for r in _table(pack / "lane_book" / "lane_book.duckdb", "lanes") if str(r.get("split") or "all") in ("all", "")}
    det = by_symbol(_table(pack / "deterioration" / "deterioration.duckdb", "names", ["symbol", "cnt_cell", "cnt_fx_28d_mean", "cnt_fx_28d_t"]))
    pn_path = pack / "print_night_week" / "print_night.duckdb"
    pn = by_symbol(_table(pn_path if pn_path.exists() else pack / "print_night" / "print_night.duckdb", "names",
                          ["symbol", "setup_cell", "setup_mean", "setup_t", "setup_n", "h7_up", "h7_dn", "h28_up", "h28_dn", "printed"]))
    for r in pn.values():
        for h in ("h7", "h28"):
            up, dn = _f(r.get(f"{h}_up")), _f(r.get(f"{h}_dn"))
            r[f"{h}_net"] = (up or 0) - (dn or 0) if up is not None or dn is not None else None
    bb = by_symbol(_table(pack / "beat_bar" / "beat_bar.duckdb", "names", ["symbol", "cell", "c_n", "ev_rx", "ev_h28", "c_bar_text"]))
    disc = {str(r["tag"]): r for r in _table(pack / "call_audit" / "call_audit.duckdb", "discovery", where="WHERE source = 'pack_list'")}
    calib = {int(_f(r["decile"])): r for r in _table(pack / "call_audit" / "call_audit.duckdb", "calib_decile", where="WHERE era = 'all'")
             if _f(r.get("decile")) is not None}
    states = {str(r["horizon"]): r for r in _table(pack / "alpha_model" / "alpha_model.duckdb", "state")}
    of = recipe.get("outside_flow") or {}
    of_rows: dict[str, dict[str, Any]] = {}
    of_db = _path(of.get("path") or "")
    if of.get("fields") and of_db.exists():
        cols = ", ".join(_q(c) for c in of["fields"])
        try:
            con = duckdb.connect(str(of_db), read_only=True)
            have = {r[0] for r in con.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'features'").fetchall()}
            cols = ", ".join(_q(c) for c in of["fields"] if c in have)
            if cols:
                for r in _rows(con, f"SELECT symbol, as_of, {cols} FROM features QUALIFY row_number() OVER (PARTITION BY symbol ORDER BY as_of DESC) = 1"):
                    of_rows[str(r["symbol"])] = {("of_" + k if k not in ("symbol",) else k): v for k, v in r.items()}
            of_newest = con.execute("SELECT max(as_of) FROM features").fetchone()[0]
            con.close()
        except Exception:  # outside flow is optional context
            of_newest = None
    else:
        of_newest = None
    bdb, b_age = _newest_basket_run(recipe, day if isinstance(day, date) else date.today())
    bcfg = recipe.get("baskets") or {}
    basket_live: dict[str, list[str]] = {}
    basket_rec: dict[tuple[str, str], dict[str, Any]] = {}
    if bdb is not None and (b_age is None or b_age <= int(bcfg.get("max_age_days") or 10)):
        kinds = set(bcfg.get("kinds") or ["named"])
        for r in _table(bdb, "live", ["kind", "basket", "symbol"]):
            if str(r.get("kind")) in kinds:
                basket_live.setdefault(str(r["symbol"]), []).append(str(r["basket"]))
        for r in _table(bdb, "named"):
            basket_rec[(str(r.get("basket")), str(r.get("horizon")))] = r
    oil = set()
    prof = recipe.get("profile") or {}
    if prof.get("from") and _path(prof["from"]).exists():
        oil = set((json.loads(_path(prof["from"]).read_text(encoding="utf-8")).get("profile") or {}).get("oil_industries") or [])

    lcfg, lscfg, mcfg = recipe.get("lists") or {}, recipe.get("lanes") or {}, recipe.get("model") or {}
    course_words = set(lcfg.get("course_words") or [])
    tq = float((recipe.get("store_reads") or {}).get("tail_q") or 0.2)
    cl = recipe.get("classes") or {}
    qa = recipe.get("quality") or {}

    gcfg = recipe.get("groups") or {}
    gfam, glanes, gbask = gcfg.get("family") or {}, gcfg.get("lanes") or {}, gcfg.get("baskets") or {}
    same = (recipe.get("store_reads") or {}).get("same_concept") or {}
    names_out, reads_out = [], []
    for row in base:
        sym = str(row["symbol"])
        b = board.get(sym, {})
        if theme_rows:
            from generic_utils.event_risk import in_theme

            row["theme"] = any(in_theme(sym, row.get("ind"), m) for m in theme_rows)
        rs: list[dict[str, Any]] = []

        def add(hk: str, family: str, source: str, item: str, value: Any, sign: int, status: str, record: str, t: Any = None,
                code: str | None = None, group: str | None = None) -> None:
            code = code or item
            rs.append({"symbol": sym, "horizon": hk, "family": family, "group": group or gfam.get(family, family), "source": source,
                       "code": code, "concept": same.get(code, code), "item": item,
                       "value": _r(value, 3) if _f(value) is not None else value, "direction": "up" if sign > 0 else "down",
                       "status": status, "t": _r(t), "record": record})

        # store reads
        missing = 0
        for rec in srec:
            pr = _f(row.get("pr_" + rec["feature"]))
            if pr is None:
                missing += 1
                continue
            tail = 1 if pr >= 1 - tq else (-1 if pr <= tq else 0)
            if tail == 0:
                continue
            add(rec["horizon"], rec["family"] or "other", "store", f"{rec['label'] or rec['feature']} ({'top' if tail > 0 else 'bottom'} {int(tq * 100)}%)",
                row.get(rec["feature"]), tail * rec["sign"], rec["status"],
                f"{rec['feature']} {rec['verdict']} IC {rec['ic']} t {rec['t_nw']} ind {rec['ic_ind']} halves {rec['ic_h1']}/{rec['ic_h2']}", rec["t_nw"],
                code=rec["feature"])
        # lanes
        ln = lb_names.get(sym, {})
        for side, field in ((1, "lanes"), (-1, "avoid")):
            for lane in [x.strip() for x in str(ln.get(field) or "").split(",") if x.strip()]:
                L = lanes.get(lane)
                if not L:
                    continue
                for hk in HKEYS:
                    d = int((lscfg.get("days") or {}).get(hk) or 28)
                    xs, t = _f(L.get(f"xs_{d}")), _f(L.get(f"t_{d}"))
                    h1, h2 = _f(L.get(f"xs_{d}_h1")), _f(L.get(f"xs_{d}_h2"))
                    if xs is None:
                        continue
                    sign = 1 if xs > 0 else -1
                    if sign != side:
                        status = "CONTRA"
                    else:
                        status = "BACKED" if (t is not None and abs(t) >= t_min and h1 is not None and h2 is not None and (h1 > 0) == (h2 > 0) == (sign > 0)) else "WEAK"
                    add(hk, "lanes", "lane_book", f"{'lane' if side > 0 else 'avoid lane'} {lane}", xs, sign, status,
                        f"xs_{d} {_r(xs)} t {_r(t)} halves {_r(h1)}/{_r(h2)}", t, code=f"{'L' if side > 0 else 'AV'}:{lane}",
                        group=glanes.get(lane, "lanes"))
        # baskets
        for bk in basket_live.get(sym, []):
            for hk in HKEYS:
                rec = basket_rec.get((bk, (bcfg.get("horizons") or {}).get(hk, "28d")))
                if not rec or _f(rec.get("mean_ex")) is None:
                    continue
                me, t, h1, h2 = _f(rec["mean_ex"]), _f(rec.get("t")), _f(rec.get("half1")), _f(rec.get("half2"))
                sign = 1 if me > 0 else -1
                status = "BACKED" if str(rec.get("status") or "") in set(bcfg.get("backed_status") or ["CONFIRMED", "REPLICATED"]) else "WEAK"
                add(hk, "baskets", "basket_lab", f"basket {bk}", me, sign, status, f"mean_ex {_r(me, 3)} t {_r(t)} halves {_r(h1, 3)}/{_r(h2, 3)} {rec.get('status') or ''}", t,
                    code=f"B:{bk}", group=gbask.get(bk, "baskets"))
        # lists (our own record of each list)
        for tag in [x.strip() for x in re.split(lcfg.get("split") or "[;,]", str(b.get("pack_lists") or "")) if x.strip()]:
            key = (lcfg.get("prefix") or "pack ") + tag if tag in course_words else tag
            rec = disc.get(key)
            if not rec:
                continue
            for hk in HKEYS:
                d = int((lcfg.get("days") or {}).get(hk) or 28)
                fx, t = _f(rec.get(f"fx_{d}_mean")), _f(rec.get(f"t_{d}"))
                if fx is None:
                    continue
                add(hk, "lists", "call_audit", f"pack list {key}", fx, 1 if fx > 0 else -1,
                    "BACKED" if (t is not None and abs(t) >= t_min) else "WEAK", f"our record fx_{d} {_r(fx)} t {_r(t)} n {rec.get('n_entries')}", t,
                    code=f"list:{key}")
        # model decile, trusted by its out-of-sample state
        for hk in HKEYS:
            dec = _f(b.get((mcfg.get("dec_fields") or {}).get(hk, "")))
            if dec is None:
                continue
            sign = 1 if dec >= float(mcfg.get("up_dec") or 9) else (-1 if dec <= float(mcfg.get("down_dec") or 2) else 0)
            if sign == 0:
                continue
            st_row = states.get((mcfg.get("state_horizons") or {}).get(hk, ""), {})
            state = str(st_row.get("state") or "")
            cal = calib.get(int(round(dec)), {})
            cfx = _f(cal.get("fx_28_mean"))
            if state not in set(mcfg.get("trusted_states") or ["OK", "WEAK"]):
                status = "UNTRUSTED"
            elif cfx is not None and (cfx > 0) != (sign > 0):
                status = "CONTRA"
            else:
                status = "BACKED"
            add(hk, "model", "alpha_model", f"alpha decile {int(dec)}", dec, sign, status,
                f"state {state or '-'} (OOS ic {st_row.get('ic_mean')}); our decile record fx_28 {_r(cfx)} n {cal.get('n')}", code=f"dec{int(dec)}")
        # measured cells
        src = {"print_night": pn.get(sym, {}), "beat_bar": bb.get(sym, {}), "deterioration": det.get(sym, {})}
        for c in recipe.get("cells") or []:
            r0 = src.get(c.get("source"), {})
            v = r0.get(c["field"])
            if _f(v) is None:
                continue
            sign = 1 if _cond(v, c.get("up")) else (-1 if _cond(v, c.get("down")) else 0)
            if sign == 0:
                continue
            if c.get("measured"):
                status, rtxt, t = "MEASURED", "pointer arrows (t, n, halves, hit agree by construction)", None
            elif c.get("t_field"):
                t = _f(r0.get(c["t_field"]))
                status, rtxt = ("CELL" if (t is not None and abs(t) >= t_min) else "WEAK"), f"{c['field']} {_r(v)} t {_r(t)}"
            else:
                n = _f(r0.get(c.get("n_field") or ""))
                status = "CELL" if (n is not None and n >= float(c.get("n_min") or 30)) else "WEAK"
                rtxt, t = f"{c['field']} {_r(v)} n {n}", None
            add(c["horizon"], c["family"], c["source"], c["item"], v, sign, status, rtxt, t, code=c.get("code") or c["field"], group=c.get("group"))
        # context
        ctx_row = {**b, **of_rows.get(sym, {})}
        for c in recipe.get("context") or []:
            v = ctx_row.get(c["field"])
            if v in (None, ""):
                continue
            sign = 1 if _cond(v, c.get("up")) else (-1 if _cond(v, c.get("down")) else 0)
            if sign:
                add(c["horizon"], c["family"], "context", c["item"], v, sign, "CONTEXT", "unmeasured: context or review trigger", code=c.get("code") or c["field"])

        # counts and classes
        out = {"symbol": sym, "company": b.get("company"), "ind": row.get("ind") or b.get("ind"), "mcap_b": _r((_f(row.get("mcap")) or 0) / 1e9),
               "close": _r(b.get("close") if b.get("close") is not None else row.get("close"), 4), "day": _r(b.get("day")),
               "in_book": bool(b.get("in_book")), "book_usd": _r(b.get("book_usd"), 0), "named": sym in named or sym.split(":")[-1].upper() in bare,
               "theme": bool(row.get("theme")), "ai": bool(ln.get("ai")), "oil": (row.get("ind") or b.get("ind")) in oil, "pack_row": bool(b)}
        for hk in HKEYS:
            hr = [r for r in rs if r["horizon"] == hk]
            bu = [r for r in hr if r["status"] in BACKED and r["direction"] == "up"]
            bd = [r for r in hr if r["status"] in BACKED and r["direction"] == "down"]
            fu = {r["group"] for r in bu} - {r["group"] for r in bd}   # independent evidence groups on one side only
            fd = {r["group"] for r in bd} - {r["group"] for r in bu}
            nu, nd = len({r["concept"] for r in bu}), len({r["concept"] for r in bd})   # one count per concept (ttm and fy alike)
            mb, mg, mf = int(cl.get("min_backed") or 2), int(cl.get("margin") or 2), int(cl.get("min_families") or 2)
            if nu >= mb and nd >= mb:
                klass = "CONFLICT"
            elif nu >= mb and nu - nd >= mg and len(fu) >= mf:
                klass = "BACKED_UP"
            elif nd >= mb and nd - nu >= mg and len(fd) >= mf:
                klass = "BACKED_DOWN"
            elif nu + nd < mb:
                klass = "THIN"
            else:
                klass = "MIXED"
            out.update({f"class_{hk}": klass, f"backed_up_{hk}": nu, f"backed_dn_{hk}": nd, f"fam_up_{hk}": len(fu), f"fam_dn_{hk}": len(fd),
                        f"regime_up_{hk}": sum(1 for r in hr if r["status"] == "REGIME" and r["direction"] == "up"),
                        f"regime_dn_{hk}": sum(1 for r in hr if r["status"] == "REGIME" and r["direction"] == "down"),
                        f"ctx_up_{hk}": sum(1 for r in hr if r["status"] == "CONTEXT" and r["direction"] == "up"),
                        f"ctx_dn_{hk}": sum(1 for r in hr if r["status"] == "CONTEXT" and r["direction"] == "down"),
                        f"groups_up_{hk}": ",".join(sorted(fu)) or None, f"groups_dn_{hk}": ",".join(sorted(fd)) or None,
                        f"why_up_{hk}": " ".join(sorted({r["code"] for r in bu}))[:200],
                        f"why_dn_{hk}": " ".join(sorted({r["code"] for r in bd}))[:200]})
        out["contra_n"] = len({r["item"] for r in rs if r["status"] == "CONTRA"})
        out["contra"] = " ".join(sorted({r["code"] for r in rs if r["status"] == "CONTRA"}))[:200]
        out["untrusted_n"] = len({r["item"] for r in rs if r["status"] == "UNTRUSTED"})
        out["lanes"], out["avoid"] = ln.get("lanes"), ln.get("avoid")
        out["baskets"] = ", ".join(basket_live.get(sym, [])) or None
        # levels and the upside / risk frame (separate columns, never blended)
        close = _f(out["close"])
        kill = _f(b.get("bounce_kill")) if _f(b.get("bounce_kill")) and close and _f(b.get("bounce_kill")) < close else _f(b.get("kill_px"))
        kill = kill if (kill and close and kill < close) else None
        t1, t1_src = _f(b.get("first_target")), "board"
        sma50_gap = _f(b.get("to_sma50_pct"))
        if not t1 and close and sma50_gap is not None and sma50_gap > 0:  # names outside the levels set: the 50-day overhead
            t1, t1_src = close * (1 + sma50_gap / 100), "sma50"
        out.update({"first_target": _r(t1), "t1_src": t1_src if t1 else None, "street_px": _r(b.get("street_px")), "kill": _r(kill), "bounce_low": _r(b.get("bounce_low")),
                    "bounce_high": _r(b.get("bounce_high")), "band_state": b.get("band_state"),
                    "up_t1_pct": _r((t1 / close - 1) * 100) if t1 and close else None,
                    "up_street_pct": _r((_f(b.get("street_px")) / close - 1) * 100) if _f(b.get("street_px")) and close else None,
                    "risk_kill_pct": _r((1 - kill / close) * 100) if kill and close else None})
        out["t1_per_kill"] = _r(out["up_t1_pct"] / out["risk_kill_pct"]) if out["up_t1_pct"] and out["risk_kill_pct"] else None
        for k in ("beta", "rvol_20", "tape_state", "vs50", "rsi", "m1", "m3", "updown_vol", "earn_date", "earn_days", "next_kind", "next_date",
                  "dec_28d", "pred_28d", "peer_gap_pct", "fv_upside_pct", "warn_level", "det", "lenses", "analysts"):
            out[k] = b.get(k)
        dv = _f(row.get("dollar_vol"))
        dv = math.exp(dv) if (dv is not None and qa.get("dollar_vol_log", True) and dv < 60) else dv  # the store keeps log dollar volume
        out["dollar_vol_m"] = _r(dv / 1e6, 1) if dv is not None else None
        # quality flags
        qf = []
        if not b:
            qf.append("NO_PACK_ROW")
        if (_f(b.get("analysts")) is not None) and _f(b.get("analysts")) < float(3 if qa.get("min_analysts") is None else qa["min_analysts"]):
            qf.append("THIN_ANALYSTS")
        if dv is not None and dv < float(5e6 if qa.get("min_dollar_vol") is None else qa["min_dollar_vol"]):
            qf.append("ILLIQUID")
        if srec and missing / max(len(srec), 1) > float(qa.get("max_feature_gap") or 0.4):
            qf.append("FEATURE_GAPS")
        sp_, sk_ = flags.get(sym, (0, 0))
        if sp_:
            qf.append("SPLIT_RECENT")
        if sk_:
            qf.append("SPIKE_RECENT")
        pg = _f(b.get("peer_gap_pct"))
        if (pg is not None and abs(pg) > float(qa.get("value_outlier_pct") or 150)) or (_f(b.get("pe_nfy")) is not None and _f(b.get("pe_nfy")) <= 0):
            qf.append("VALUE_OUTLIER")
        ed = _f(b.get("earn_days"))
        if ed is not None and 0 <= ed <= float(qa.get("print_soon_days") or 3):
            qf.append("PRINT_SOON")
        out["quality"] = ",".join(qf) or None
        out["quality_n"] = len(qf)
        names_out.append(out)
        reads_out.extend(rs)

    # ---- run-level checks
    now = datetime.now(timezone.utc)
    pack_m = re.search(r"briefing_pack_(\d{8})_(\d{4})_utc", pack.name)
    pack_at = datetime.strptime(pack_m.group(1) + pack_m.group(2), "%Y%m%d%H%M").replace(tzinfo=timezone.utc) if pack_m else None
    quality = [
        {"check": "pack age (hours)", "value": _r((now - pack_at).total_seconds() / 3600, 1) if pack_at else None,
         "flag": bool(pack_at and (now - pack_at).total_seconds() / 3600 > float(qa.get("scan_age_hours") or 20)), "note": pack.name},
        {"check": "store newest day", "value": str(day), "flag": False, "note": sp.as_posix()},
        {"check": "label end (signal lab, per horizon)", "value": "; ".join(sorted({f"{r['horizon']} {r['last_label_day']}" for r in srec})), "flag": False,
         "note": "reads are measured on labels up to these days"},
        {"check": "market regime (trailing month, cap-weighted)", "value": _r(mkt_regime), "flag": False,
         "note": "REGIME features read with the " + ("up" if regime_up else "down") + "-market IC"},
        {"check": "alpha model states", "value": ", ".join(f"{h} {r.get('state')}" for h, r in sorted(states.items())), "flag": any(
            str(r.get("state")) not in set(mcfg.get("trusted_states") or ["OK", "WEAK"]) for r in states.values()),
         "note": "deciles read only in a trusted state"},
        {"check": "basket lab run age (days)", "value": b_age, "flag": bdb is None or (b_age or 0) > int(bcfg.get("max_age_days") or 10),
         "note": bdb.parent.as_posix() if bdb else "no run"},
        {"check": "outside flow newest day", "value": str(of_newest) if of_newest else None, "flag": of_newest is None, "note": of_db.as_posix() if of_db else ""},
        {"check": "backed store features per horizon", "value": "; ".join(f"{hk} {sum(1 for r in srec if r['horizon'] == hk and r['status'] == 'BACKED')}" for hk in HKEYS),
         "flag": False, "note": "STRONG / CONSISTENT with industry-neutral agreement"},
        {"check": "lane / list / cell sources", "value": f"lanes {len(lanes)}, lists {len(disc)}, print rows {len(pn)}, beat rows {len(bb)}, det rows {len(det)}, basket names {len(basket_live)}",
         "flag": not lanes or not disc, "note": "a missing source drops its reads"},
    ]
    spec = {"pack": pack.as_posix(), "store": sp.as_posix(), "store_day": str(day), "floor_mcap": floor, "n_names": len(names_out),
            "n_reads": len(reads_out), "regime_up": regime_up, "mkt_regime": _r(mkt_regime), "t_min": t_min, "horizons": hmap,
            "alpha_states": {h: r.get("state") for h, r in states.items()}, "basket_run": bdb.parent.name if bdb else None,
            "seconds": round(time.perf_counter() - t0, 1)}
    payload = {"spec": spec, "names": names_out, "reads": reads_out, "rules": srec, "quality": quality}
    payload["screens"] = screens(payload, recipe)
    return payload


def screens(payload: Mapping[str, Any], recipe: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Each recipe screen (a WHERE / ORDER on the names table) as long rows: screen, rank, symbol."""
    import duckdb
    import pandas as pd

    names = payload.get("names") or []
    if not names:
        return []
    con = duckdb.connect()
    con.register("names", pd.DataFrame(names))
    out = []
    for s in recipe.get("screens") or []:
        try:
            rows = con.execute(f"SELECT symbol FROM names WHERE {s['where']} ORDER BY {s.get('order') or 'symbol'}").fetchall()
        except Exception as exc:  # a screen naming a missing column is reported, not fatal
            out.append({"screen": s["name"], "label": s.get("label"), "rank": None, "symbol": None, "note": f"screen error: {exc}"[:200]})
            continue
        out += [{"screen": s["name"], "label": s.get("label"), "rank": i + 1, "symbol": r[0], "note": None} for i, r in enumerate(rows)]
    con.close()
    return out


# ---------------------------------------------------------------- export


def highlights(payload: Mapping[str, Any], recipe: Mapping[str, Any]) -> str:
    sp, top = payload["spec"], int((recipe.get("highlights") or {}).get("top") or 10)
    names = {r["symbol"]: r for r in payload["names"]}
    lines = [f"evidence scan {sp['store_day']} ({sp['n_names']} names >= ${sp['floor_mcap'] / 1e9:.1f}B, {sp['n_reads']} reads; regime "
             f"{'up' if sp['regime_up'] else 'down'} {sp['mkt_regime']}; alpha {sp['alpha_states']}; basket run {sp['basket_run']}; t_min {sp['t_min']})"]
    lines.append("QUALITY (run): " + " | ".join(f"{q['check']}: {q['value']}{' FLAG' if q['flag'] else ''}" for q in payload["quality"]))
    backed = [r for r in payload["rules"] if r["status"] == "BACKED"]
    for hk in HKEYS:
        lines.append(f"BACKED READS {hk}: " + ", ".join(f"{r['feature']}({'+' if r['sign'] > 0 else '-'}, t {r['t_nw']})" for r in backed if r["horizon"] == hk))
    counts = {}
    for r in payload["names"]:
        counts[r["class_mid"]] = counts.get(r["class_mid"], 0) + 1
    lines.append("CLASSES mid: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    for s in recipe.get("screens") or []:
        syms = [x["symbol"] for x in payload["screens"] if x["screen"] == s["name"] and x["symbol"]]
        lines.append(f"{s['name'].upper()} ({len(syms)}): {s.get('label')}")
        for sym in syms[: int(s.get("top") or top)]:
            r = names[sym]
            lines.append("  " + short_line(r))
    return "\n".join(lines) + "\n"


def short_line(r: Mapping[str, Any]) -> str:
    """One compact line per name for highlights and --screen."""
    beta = _r(r.get("beta"))
    return (f"{r['symbol']}{' [book]' if r.get('in_book') else ''}{' [oil]' if r.get('oil') else ''}{' [ai]' if r.get('ai') else ''} {r.get('ind') or ''} "
            f"${r['mcap_b']}B | {r['class_short'][:6]}/{r['class_mid'][:6]}/{r['class_long'][:6]} | m +{r['backed_up_mid']}/-{r['backed_dn_mid']} "
            f"g {r.get('groups_up_mid') or '-'} | up {r['why_up_mid'] or '-'} | dn {r['why_dn_mid'] or '-'}"
            + (f" | contra {r['contra']}" if r.get("contra") else "")
            + f" | T1 {r['up_t1_pct']}%{'(50d)' if r.get('t1_src') == 'sma50' else ''} kill {r['risk_kill_pct']}% st {r['up_street_pct']}% b {beta}"
            + (f" | next {r.get('next_kind')} {r.get('next_date')}" if r.get("next_date") else "")
            + (f" | Q {r['quality']}" if r.get("quality") else ""))


def name_line(r: Mapping[str, Any]) -> str:
    return (f"{r['symbol']} s {r['class_short']} (+{r['backed_up_short']}/-{r['backed_dn_short']}) m {r['class_mid']} (+{r['backed_up_mid']}/-{r['backed_dn_mid']}, "
            f"fam {r['fam_up_mid']}/{r['fam_dn_mid']}, regime {r['regime_up_mid']}/{r['regime_dn_mid']}) l {r['class_long']} (+{r['backed_up_long']}/-{r['backed_dn_long']}) "
            f"| up: {r['why_up_mid'] or '-'} | dn: {r['why_dn_mid'] or '-'} | contra: {r.get('contra') or '-'} | untrusted {r['untrusted_n']} "
            f"| T1 {r['up_t1_pct']}% street {r['up_street_pct']}% kill {r['risk_kill_pct']}% beta {r['beta']} | Q {r.get('quality') or '-'}")


def write_evidence_scan(payload: Mapping[str, Any], out_dir: str | Path, recipe: Mapping[str, Any] | None = None) -> dict[str, Any]:
    from generic_utils.run_export import write_run_export

    recipe = recipe or load_recipe()
    out = Path(out_dir)
    notes = [
        "Store reads: signal-lab features at the horizon (factor_summary). Fired in the top / bottom tail of the newest store day; direction from the "
        "measured IC. BACKED = STRONG / CONSISTENT with the industry-neutral IC on the same side; IND_DRIVEN = significant but carried by industry mix; "
        "REGIME = signed by the IC of the current market side, counted apart.",
        "Pack reads: lanes and baskets by their own excess, t and halves (CONTRA when a long lane's record is negative); lists by the call audit's record "
        "of that list; alpha deciles only in a trusted state (UNTRUSTED otherwise, CONTRA when our decile record has the other sign); print / beat / "
        "deterioration cells by their t or n; CONTEXT reads are unmeasured.",
        "Classes per horizon from counts: BACKED_UP / BACKED_DOWN / CONFLICT / MIXED / THIN (recipe classes). No score, no course, no size.",
    ]
    tables = {"names": payload["names"], "reads": payload["reads"], "rules": payload["rules"], "quality": payload["quality"], "screens": payload["screens"]}
    res = write_run_export(out, tool="generic_utils.evidence_scan", tables=tables, sources={"pack": payload["spec"]["pack"], "store": payload["spec"]["store"]},
                           notes=notes, extra={"spec": payload["spec"]}, duckdb_name="evidence_scan.duckdb")
    (out / "highlights.log").write_text(highlights(payload, recipe), encoding="utf-8")
    res["highlights"] = (out / "highlights.log").as_posix()
    return res


def evidence_scan_local_main() -> None:
    runs = REPO_ROOT / "logs" / "tradingview_analysis" / "operator_briefing" / "runs"
    pack = sorted(runs.glob("briefing_pack_*"))[-1]
    payload = build_evidence_scan(pack)
    print(write_evidence_scan(payload, pack / "evidence_scan").get("out_dir"))


if __name__ == "__main__":
    evidence_scan_local_main()
