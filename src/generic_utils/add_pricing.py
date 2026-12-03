"""Add pricing: how much to add to a line, at which price, for it to break even or earn a return at a target price.

A line is a held position (shares, average price) or a candidate with no shares. Each line joins its levels from a
briefing pack (``board/names.csv``: close, the street's 12-month target, the forward-value base, the peer-fit price,
the entry book's first target, the bounce band and kill, the 50-day band) and a live price where one was refreshed
(``premarket_book/premarket.csv`` ``pre_px``). Outputs:

- ``lines``: one row per line: the line now (value, cost, P&L, the rise back to the average); per target its price,
  the line's return there as it stands (``ret_<t>_pct``) and a new dollar's upside from the close and from the band
  (``up_<t>_pct``, ``up_<t>_band_pct``); for the headline targets the add at the close and at the band top after
  which the target returns each hurdle on the whole line (``add_<h>_<t>_usd`` / ``add_<h>_<t>_band_usd``; hurdle
  ``be`` = break even); the kill, its distance and the line's loss there; ``risk_cap_<b>_usd`` = the largest add at
  the close (``_band_usd``: at the band) whose own loss at the kill is b% of NAV.
- ``solve``: line x target x entry level x hurdle: ``status`` (SOLVED, NO_ADD_NEEDED, OUT_OF_REACH, NEW_LINE), the add
  in USD and shares, the new average, the add's own upside to the target, the add as % of NAV, its loss at the kill.
- ``sizes``: line x entry level x add size: the new average, how far that cuts it, the rise from the buy price back to
  break even, the line's return at each target after the add, and the add's and the line's loss at the kill.

Earning h% at a target T is breaking even at T / (1 + h%), so one solver serves both
(``recovery_ladder.add_to_break_even_at``). Prices are in the line's quote currency; dollars are USD through the
line's price-to-USD rate. A street or fair-value price quoted for a USD listing is rebuilt on a non-USD line from its
percent field on the quote close, and any other level equal to that USD value is dropped on such a line.

No ranking, no cutoff, no course and no 0-100: targets, entry levels, hurdles, add sizes and risk budgets are recipe
knobs (config/generic_utils/add_pricing.json). A SOLVED add is arithmetic, not advice: the polar rule, letters, the
band, the kill, the AI cluster cap and the cash floor still decide.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from generic_utils.ranking import to_float
from generic_utils.recovery_ladder import add_to_break_even_at, average_after_add
from generic_utils.scan_sources import rows_from_csv

_f = to_float
REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RECIPE = REPO_ROOT / "config" / "generic_utils" / "add_pricing.json"
PACK_RUNS = REPO_ROOT / "logs" / "tradingview_analysis" / "operator_briefing" / "runs"

SOLVED, NO_ADD_NEEDED, OUT_OF_REACH, NEW_LINE = "SOLVED", "NO_ADD_NEEDED", "OUT_OF_REACH", "NEW_LINE"


def load_recipe(path: str | Path | None = None) -> dict[str, Any]:
    return json.loads(Path(path or DEFAULT_RECIPE).read_text(encoding="utf-8"))


def _r(value: float | None, digits: int = 2) -> float | None:
    return None if value is None else round(value, digits)


def _pct(to: float | None, frm: float | None) -> float | None:
    return None if to is None or not frm else round((to / frm - 1.0) * 100.0, 2)


def _hurdles(recipe: Mapping[str, Any]) -> list[tuple[str, float]]:
    return [(str(h["key"]), float(h["pct"])) for h in recipe.get("hurdles") or []]


def solve_add(shares: float | None, avg_px: float | None, entry_px: float, target_px: float,
              hurdle_pct: float = 0.0) -> tuple[str, float | None]:
    """(status, quote-currency add at ``entry_px``) after which ``target_px`` returns ``hurdle_pct`` on the whole line.

    NO_ADD_NEEDED (0): the line already earns it at the target. OUT_OF_REACH (None): target / (1 + hurdle) is not
    above the entry, so a new dollar at that price does not earn the hurdle and no add size gets the line there.
    NEW_LINE (None): nothing held; the add's own upside is the line's return.
    """
    need = target_px / (1.0 + hurdle_pct / 100.0)
    if not shares or not avg_px:
        return NEW_LINE, None
    q = add_to_break_even_at(shares, avg_px, entry_px, need)
    if q is None:
        return OUT_OF_REACH, None
    if q <= 0:
        return NO_ADD_NEEDED, 0.0
    return SOLVED, q


def risk_cap_usd(nav_usd: float | None, budget_pct: float, entry_px: float | None, kill_px: float | None) -> float | None:
    """Largest USD add at ``entry_px`` whose own loss at ``kill_px`` is ``budget_pct`` of NAV (None without a kill under the entry)."""
    if not nav_usd or not entry_px or not kill_px or kill_px >= entry_px:
        return None
    return nav_usd * budget_pct / 100.0 / (1.0 - kill_px / entry_px)


def resolve_targets(levels: Mapping[str, Any], recipe: Mapping[str, Any], *, close: float | None, ccy: str | None,
                    dropped: set[str] | frozenset[str] = frozenset()) -> dict[str, float | None]:
    """Target prices in the line's quote currency (USD-listing prices rebuilt from their percent field on a non-USD line;
    ``dropped`` = level fields found equal to a USD-listing price on that line)."""
    usd_line = str(ccy or "USD").upper() == "USD"
    out: dict[str, float | None] = {}
    for t in recipe.get("targets") or []:
        px = None if t["field"] in dropped else _f(levels.get(t["field"]))
        if t.get("usd_listing") and not usd_line:
            pct = _f(levels.get(t["pct_field"])) if t.get("pct_field") else None
            px = close * (1.0 + pct / 100.0) if (pct is not None and close) else None
        out[str(t["key"])] = px if px and px > 0 else None
    return out


def _clean_levels(levels: Mapping[str, Any], recipe: Mapping[str, Any], ccy: str | None) -> dict[str, Any]:
    """Numeric levels; on a non-USD line drop any level equal (within 0.1%) to a USD-listing price (a street fallback, not a quote level)."""
    out = {k: (_f(v) if _f(v) is not None else v) for k, v in levels.items()}
    if str(ccy or "USD").upper() != "USD":
        usd_vals = {_f(levels.get(t["field"])) for t in recipe.get("targets") or [] if t.get("usd_listing")} - {None}
        for k, v in list(out.items()):
            if isinstance(v, float) and any(abs(v - u) <= 1e-3 * abs(u) for u in usd_vals):  # same price, other rounding
                out[k] = None
    return out


def build_add_pricing(lines_in: Sequence[Mapping[str, Any]], levels: Mapping[str, Mapping[str, Any]], *,
                      recipe: Mapping[str, Any] | None = None, nav_usd: float | None = None,
                      cash_usd: float | None = None, sources: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Lines (``symbol``, ``shares``, ``avg_px``, ``close``, ``fx``, ``ccy``, optional ``value_usd`` / ``cost_usd`` / ``ind``)
    x their pack levels -> ``lines`` / ``solve`` / ``sizes`` (see the module docstring)."""
    recipe = dict(recipe or load_recipe())
    targets_cfg = [str(t["key"]) for t in recipe.get("targets") or []]
    headline = [t for t in recipe.get("headline_targets") or targets_cfg if t in targets_cfg]
    hurdles = _hurdles(recipe)
    budgets = [float(b) for b in recipe.get("risk_budget_nav_pct") or []]
    sizes_usd = [float(a) for a in recipe.get("add_usd") or []]
    lines: list[dict[str, Any]] = []
    solve: list[dict[str, Any]] = []
    sizes: list[dict[str, Any]] = []
    missing: list[str] = []
    for src in lines_in:
        sym = str(src.get("symbol") or "")
        if not sym:
            continue
        ccy = str(src.get("ccy") or "USD")
        raw = levels.get(sym)
        if raw is None:
            missing.append(sym)
        lv = _clean_levels(raw or {}, recipe, ccy)
        shares = _f(src.get("shares")) or 0.0
        avg = _f(src.get("avg_px"))
        close = _f(src.get("close")) or _f(lv.get("close"))
        fx = _f(src.get("fx")) or 1.0
        if not close:
            missing.append(sym)
            continue
        held = bool(shares and avg)
        entries = {"close": close}
        for name in recipe.get("entry_levels") or []:
            if name != "close" and _f(lv.get(name)):
                entries[name] = _f(lv.get(name))
        band_name = next((k for k in recipe.get("band_levels") or [] if _f(lv.get(k))), None)
        band_px = _f(lv.get(band_name)) if band_name else None
        kill = next((_f(lv.get(k)) for k in recipe.get("kill_fields") or [] if _f(lv.get(k)) and _f(lv.get(k)) < close), None)
        dropped = {k for k, v in lv.items() if v is None and _f((raw or {}).get(k)) is not None}
        tg = resolve_targets(raw or {}, recipe, close=close, ccy=ccy, dropped=dropped)
        value = _f(src.get("value_usd"))
        if value is None and held:
            value = shares * close * fx
        cost = _f(src.get("cost_usd"))
        if cost is None and held:
            cost = shares * avg * fx
        line: dict[str, Any] = {
            "symbol": sym, "ind": src.get("ind"), "ccy": ccy, "held": held,
            "shares": _r(shares, 3) if held else None, "avg_px": _r(avg) if held else None,
            "close": _r(close), "live_px": _r(_f(lv.get("live_px"))), "live_vs_close_pct": _pct(_f(lv.get("live_px")), close),
            "value_usd": _r(value, 0), "cost_usd": _r(cost, 0),
            "pnl_pct": _pct(value, cost) if held else None,
            "be_from_close_pct": _pct(avg, close) if held else None,
            "band_level": band_name, "band_px": _r(band_px), "band_vs_close_pct": _pct(band_px, close),
            "kill": _r(kill), "kill_dist_pct": _pct(kill, close),
            "line_kill_usd": _r(shares * (kill - close) * fx, 0) if (held and kill) else None,
        }
        for k in ("sma_role", "band_state", "earn_date", "pe_nfy", "peer_gap_pct", "warn_level", "det", "dec_28d", "pred_28d"):
            if k in lv:
                line[k] = lv.get(k)
        for t in targets_cfg:
            px = tg.get(t)
            line[f"{t}_px"] = _r(px)
            line[f"ret_{t}_pct"] = _pct(px, avg) if held else None
            line[f"up_{t}_pct"] = _pct(px, close)
            line[f"up_{t}_band_pct"] = _pct(px, band_px)
        for t in headline:
            px = tg.get(t)
            for hk, hp in hurdles:
                for suffix, at in (("", close), ("_band", band_px)):
                    col = f"add_{hk}_{t}{suffix}_usd"
                    if not (px and at and held):
                        line[col] = None
                        continue
                    status, q = solve_add(shares, avg, at, px, hp)
                    line[col] = _r(q * fx, 0) if q is not None else None
        for b in budgets:
            tag = f"{b:g}".replace(".", "p")
            line[f"risk_cap_{tag}_usd"] = _r(risk_cap_usd(nav_usd, b, close, kill), 0)
            line[f"risk_cap_{tag}_band_usd"] = _r(risk_cap_usd(nav_usd, b, band_px, kill), 0)
        lines.append(line)

        for t in targets_cfg:
            px = tg.get(t)
            if not px:
                continue
            for entry, at in entries.items():
                for hk, hp in hurdles:
                    status, q = solve_add(shares, avg, at, px, hp)
                    add_usd = q * fx if q is not None else None
                    new_avg = average_after_add(shares, avg, q, at)[1] if (held and q) else (avg if held else None)
                    solve.append({
                        "symbol": sym, "target": t, "target_px": _r(px), "entry": entry, "entry_px": _r(at), "hurdle": hk,
                        "hurdle_pct": hp, "status": status, "add_usd": _r(add_usd, 0), "add_shares": _r(q / at, 3) if q else (0.0 if q == 0 else None),
                        "new_avg": _r(new_avg), "add_up_pct": _pct(px, at),
                        "add_nav_pct": _r(add_usd / nav_usd * 100.0, 2) if (add_usd is not None and nav_usd) else None,
                        "add_kill_usd": _r(add_usd * (kill / at - 1.0), 0) if (add_usd and kill and kill < at) else None,
                        "line_ret_after_pct": _pct(px, new_avg) if new_avg else None,
                    })
        for entry, at in entries.items():
            for a in sizes_usd:
                new_shares, new_avg = average_after_add(shares, avg or 0.0, a / fx, at)
                row: dict[str, Any] = {
                    "symbol": sym, "entry": entry, "entry_px": _r(at), "add_usd": a, "new_avg": _r(new_avg),
                    "avg_cut_pct": _pct(new_avg, avg) if held else None, "be_from_entry_pct": _pct(new_avg, at),
                    "add_nav_pct": _r(a / nav_usd * 100.0, 2) if nav_usd else None,
                }
                for t in targets_cfg:
                    row[f"ret_{t}_after_pct"] = _pct(tg.get(t), new_avg)
                row["kill"] = _r(kill)
                row["add_kill_usd"] = _r(a * (kill / at - 1.0), 0) if (kill and kill < at) else None
                row["line_kill_usd"] = _r(new_shares * (kill - at) * fx, 0) if (kill and kill < at) else None
                sizes.append(row)

    floor = _f(recipe.get("cash_floor_pct"))
    spec = {
        "n_lines": len(lines), "n_solve": len(solve), "n_sizes": len(sizes), "nav_usd": _r(nav_usd, 0), "cash_usd": _r(cash_usd, 0),
        "cash_floor_pct": floor,
        "cash_room_usd": _r(cash_usd - nav_usd * floor / 100.0, 0) if (cash_usd is not None and nav_usd and floor is not None) else None,
        "targets": targets_cfg, "headline_targets": headline, "hurdles": hurdles, "entry_levels": recipe.get("entry_levels"),
        "band_levels": recipe.get("band_levels"), "add_usd": sizes_usd, "risk_budget_nav_pct": budgets,
        "kill_fields": recipe.get("kill_fields"), "missing_levels": sorted(set(missing)), "sources": dict(sources or {}),
    }
    return {"spec": spec, "lines": lines, "solve": solve, "sizes": sizes}


def levels_from_pack(pack_dir: str | Path, recipe: Mapping[str, Any] | None = None,
                     extra_csvs: Sequence[str | Path] = ()) -> dict[str, dict[str, Any]]:
    """Per symbol the recipe's level fields from ``PACK/<levels_csv>`` plus ``live_px`` from each live source (rows failing
    its ``only_if`` {column: [values]} are skipped);
    ``extra_csvs`` (symbol + the same field names, e.g. a name-levels ``safety_band.csv``) fill only fields left empty."""
    recipe = dict(recipe or load_recipe())
    pack = Path(pack_dir)
    out: dict[str, dict[str, Any]] = {}
    path = pack / str(recipe.get("levels_csv") or "board/names.csv")
    fields = list(recipe.get("level_fields") or [])
    if path.exists():
        for row in rows_from_csv(path):
            sym = str(row.get("symbol") or "")
            if sym:
                out[sym] = {k: row.get(k) for k in fields}
    for extra in extra_csvs:
        for row in rows_from_csv(Path(extra)):
            sym = str(row.get("symbol") or "")
            if not sym:
                continue
            cur = out.setdefault(sym, {})
            for k in fields:
                if cur.get(k) in (None, "") and row.get(k) not in (None, ""):
                    cur[k] = row.get(k)
    for src in recipe.get("live_sources") or []:
        p = pack / str(src["csv"])
        if not p.exists():
            continue
        only_if = {str(k): {str(v) for v in (vals if isinstance(vals, list) else [vals])} for k, vals in (src.get("only_if") or {}).items()}
        for row in rows_from_csv(p):
            sym, px = str(row.get("symbol") or ""), _f(row.get(src["field"]))
            if any(str(row.get(k) or "") not in vals for k, vals in only_if.items()):
                continue  # e.g. a premarket price once the cash session has opened
            if sym and px:
                out.setdefault(sym, {})["live_px"] = px
    return out


def lines_from_holdings(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Holdings scoring summary rows (or PACK/book_risk rows) -> add-pricing lines."""
    out: list[dict[str, Any]] = []
    for r in rows:
        sym = r.get("matched_symbol") or r.get("symbol") or r.get("config_symbol") or r.get("config_ticker")
        if not sym:
            continue
        out.append({
            "symbol": str(sym), "ind": r.get("industry") or r.get("ind"),
            "shares": _f(r.get("implied_shares") or r.get("shares")), "avg_px": _f(r.get("average_price")),
            "close": _f(r.get("close_quote") or r.get("close")), "fx": _f(r.get("fx_rate_price_to_usd")) or 1.0,
            "ccy": r.get("price_currency") or r.get("quote_currency") or "USD",
            "value_usd": _f(r.get("current_value_usd") or r.get("value_usd")),
            "cost_usd": _f(r.get("invested_sum_usd") or r.get("cost_usd")),
        })
    return out


def lines_from_candidates(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Candidate rows (``symbol``, optional ``close``) -> add-pricing lines with no shares (new lines, USD listings)."""
    return [{"symbol": str(r.get("symbol")), "ind": r.get("ind") or r.get("industry"), "shares": 0.0, "avg_px": None,
             "close": _f(r.get("close")), "fx": 1.0, "ccy": r.get("ccy") or "USD"} for r in rows if r.get("symbol")]


def holdings_add_pricing(summary_rows: Sequence[Mapping[str, Any]], *, cash_usd: float | None, pack_dir: str | Path | None = None,
                         recipe: Mapping[str, Any] | None = None, out_dir: str | Path | None = None) -> dict[str, Any]:
    """Add pricing for the holdings scan's lines on the newest (or the given) pack's levels; writes ``out_dir`` when given."""
    from generic_utils.brief_history import latest_pack_dir

    recipe = dict(recipe or load_recipe())
    pack = Path(pack_dir) if pack_dir else latest_pack_dir(PACK_RUNS)
    levels = levels_from_pack(pack, recipe) if pack else {}
    lines = lines_from_holdings(summary_rows)
    nav = sum(_f(l.get("value_usd")) or 0.0 for l in lines) + (cash_usd or 0.0)
    payload = build_add_pricing(lines, levels, recipe=recipe, nav_usd=nav or None, cash_usd=cash_usd,
                                sources={"levels_pack": pack.as_posix() if pack else None, "lines": "holdings scoring summary rows"})
    if out_dir is not None:
        payload["exported"] = write_add_pricing(payload, out_dir)
    return payload


def write_add_pricing(payload: Mapping[str, Any], out_dir: str | Path) -> dict[str, Any]:
    from generic_utils.run_export import write_run_export

    spec = payload["spec"]
    hk = ", ".join(f"{k} = {p:g}%" for k, p in spec.get("hurdles") or [])
    notes = [
        "lines: one row per line (held: shares, avg_px, value, P&L, be_from_close_pct = the rise from the close back to the average). "
        "<t>_px per target in the quote currency; ret_<t>_pct = the line's return at <t> as it stands; up_<t>_pct / up_<t>_band_pct = a new "
        "dollar's upside to <t> from the close / the band.",
        f"add_<h>_<t>_usd (at the close) / add_<h>_<t>_band_usd (at band_px): the USD add after which <t> returns hurdle <h> on the whole line ({hk}); "
        "0 = the line already earns it at <t>; empty = <t> is not above the buy price by the hurdle (a new dollar there does not earn it, "
        "so no add size gets the line there) or the line is not held.",
        "risk_cap_<b>_usd / _band_usd: the largest add at the close / the band whose own loss at the kill is b% of NAV (empty: no kill under "
        "the price). line_kill_usd = the line's loss from the close to the kill now.",
        "solve: line x target x entry level x hurdle with status (SOLVED, NO_ADD_NEEDED, OUT_OF_REACH, NEW_LINE), add_usd / add_shares, "
        "new_avg, add_up_pct (the add's own upside to the target), add_nav_pct, add_kill_usd (the add's loss at the kill), line_ret_after_pct.",
        "sizes: line x entry level x add size: new_avg, avg_cut_pct, be_from_entry_pct, ret_<t>_after_pct, add_kill_usd, line_kill_usd.",
        "Street / fair prices quoted for a USD listing are rebuilt on a non-USD line from pt_up / fv_upside_pct on the quote close. "
        "Arithmetic, not advice: no ranking, no cutoff, no course; the polar rule, letters, band, kill, cluster cap and cash floor decide.",
    ]
    return write_run_export(out_dir, tool="generic_utils.add_pricing",
                            tables={"lines": payload.get("lines") or [], "solve": payload.get("solve") or [],
                                    "sizes": payload.get("sizes") or []},
                            sources=spec.get("sources") or {}, notes=notes, extra={"spec": spec}, duckdb_name="add_pricing.duckdb")


def add_pricing_text(payload: Mapping[str, Any], *, width: int = 96) -> list[str]:
    """Plain-text section for the holdings shortlist: per held line the return at each headline target and the add for each hurdle."""
    spec = payload.get("spec") or {}
    hurdles = spec.get("hurdles") or []
    out = ["ADD PRICING (how much to add for break-even / a return at the target)", "-" * width]
    src = (spec.get("sources") or {}).get("levels_pack")
    out.append(f"  Levels: {src or 'none (no pack)'}  NAV ${spec.get('nav_usd') or 0:,.0f}  cash room above the "
               f"{spec.get('cash_floor_pct')}% floor ${spec.get('cash_room_usd') or 0:,.0f}")
    out.append("  add @close / @band = USD to buy so the whole line returns the hurdle if the price reaches the target; "
               "0 = already does, '-' = out of reach at that price")

    def _usd(v: Any) -> str:
        v = _f(v)
        return "-" if v is None else f"${v:,.0f}"

    def _p(v: Any) -> str:
        v = _f(v)
        return "-" if v is None else f"{v:+.1f}%"

    for line in payload.get("lines") or []:
        if not line.get("held"):
            continue
        caps = " ".join(f"risk {k.split('_')[2].replace('p', '.')}% NAV {_usd(v)}" for k, v in line.items()
                        if k.startswith("risk_cap_") and not k.endswith("_band_usd"))
        out.append(f"  {line['symbol']}: close {line.get('close')} ({line.get('ccy')}) avg {line.get('avg_px')} P&L {_p(line.get('pnl_pct'))} "
                   f"to cost {_p(line.get('be_from_close_pct'))} | band {line.get('band_px') or '-'} kill {line.get('kill') or '-'} | {caps}")
        for t in spec.get("headline_targets") or []:
            px = line.get(f"{t}_px")
            if not px:
                continue
            adds = "  ".join(f"{k}: {_usd(line.get(f'add_{k}_{t}_usd'))} / {_usd(line.get(f'add_{k}_{t}_band_usd'))}" for k, _ in hurdles)
            out.append(f"      {t:<6} {px:>10,.2f}  line {_p(line.get(f'ret_{t}_pct'))}  new $ {_p(line.get(f'up_{t}_pct'))}  "
                       f"add @close / @band  {adds}")
    if spec.get("missing_levels"):
        out.append(f"  No pack levels: {', '.join(spec['missing_levels'])}")
    out.append("")
    return out


def add_pricing_local_main() -> None:
    pack = __import__("generic_utils.brief_history", fromlist=["latest_pack_dir"]).latest_pack_dir(PACK_RUNS)
    if pack is None:
        raise SystemExit("No briefing_pack_* folder found")
    book = rows_from_csv(Path(pack) / "book_risk" / "book_risk.csv")
    cash = _f((json.loads((Path(pack) / "briefing_pack.json").read_text(encoding="utf-8")).get("capital") or {}).get("cash_usd"))
    print(holdings_add_pricing(book, cash_usd=cash, pack_dir=pack, out_dir=Path(pack) / "add_pricing")["exported"])


if __name__ == "__main__":
    add_pricing_local_main()
