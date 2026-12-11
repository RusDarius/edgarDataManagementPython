"""Hedge instruments: what one unit of a hedge is, what holding it costs, and how much cash it ties up.

One ``Instrument`` per tradable hedge (recipe ``instruments`` in config/generic_utils/hedge_engine.json: XTB index / ETF /
share CFDs, IBKR index / share CFDs, micro futures, short ETF shares, puts). The operator's own terms
(config/generic_utils/hedge_terms.json) sit on top: a non-null field there wins and ``terms_from`` names it.

Pure arithmetic, no data reads:

- ``units_for``: a target notional -> units on the lot step, the notional actually hedged, the rounding in dollars.
- ``carry_pct_year``: what holding the short pays (+) or costs (-) per year on the notional, by carry model.
- ``hold_cost``: spread, commissions, carry and dividends over the hold, in dollars (+ = cost) and percent of the notional.
- ``put_quote``: a Black-Scholes put on realised volatility, the comfort estimate for an option hedge.
- ``cash_needed``: the cash at the broker for margin plus an adverse move, at a given margin level.

Sign convention: a hedge is a SHORT of the instrument (or a long put); its P&L is positive when the instrument falls.
No ranking, no size, no course. Every estimate is labelled (``spec_check``); a broker's real quote wins.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Mapping

from generic_utils.panel_store import REPO_ROOT

DEFAULT_TERMS = REPO_ROOT / "config" / "generic_utils" / "hedge_terms.json"

UNIT_LABELS = {"cfd_index": "lots", "future": "contracts", "put": "contracts"}

# Terms-file field -> Instrument field. ``leverage`` is the only one that is converted (1:20 -> 5% margin).
OVERRIDABLE = {
    "margin_pct": "margin_pct",
    "swap_short_pct_year": "swap_short_pct_year",
    "spread_pct_roundtrip": "spread_pct_roundtrip",
    "multiplier": "multiplier",
    "price": "price_override",
    "borrow_pct_year": "borrow_pct_year",
    "iv_pct": "iv_pct",
    "closeout_level_pct": "closeout_level_pct",
}


@dataclass(frozen=True)
class Instrument:
    key: str
    broker: str
    label: str
    kind: str                      # cfd_index | cfd_etf | cfd_share | future | short_shares | put
    proxy: str                     # SPX | NDX | SMH | SOXX | SAME (the line itself)
    price_etf: str | None          # ETF whose scan close prices the instrument (None = the line's own close)
    price_mult: float              # instrument price = ETF close x price_mult (an index level per ETF unit)
    multiplier: float              # USD per 1.0 move of the instrument price, per unit
    lot_step: float
    min_lot: float
    margin_pct: float              # initial margin, percent of the notional
    closeout_level_pct: float      # equity / margin at which the broker closes the position
    carry: str                     # basis | swap | financing | borrow | none
    markup_short_pct: float = 0.0
    borrow_pct_year: float = 0.0
    div_yield_pct: float = 0.0
    dividends: str = "none"        # in_basis | debit_short | none
    spread_pct_roundtrip: float = 0.0
    commission_pct_side: float = 0.0
    commission_usd_per_unit_side: float = 0.0
    commission_min_usd: float = 0.0
    premarket: bool = False
    hours: str = ""
    source: str = ""
    verified: tuple[str, ...] = ()
    estimate_note: str = ""
    otm_pct: float = 0.0
    iv_over_rv: float = 1.0
    iv_over_rv_print: float = 1.0
    iv_floor_pct: float = 0.0
    spread_pct_of_premium: float = 0.0
    swap_short_pct_year: float | None = None   # operator figure for the whole short carry (replaces the model)
    price_override: float | None = None
    iv_pct: float | None = None
    terms_from: str = "estimate"

    @property
    def is_put(self) -> bool:
        return self.kind == "put"

    @property
    def same_name(self) -> bool:
        return self.proxy == "SAME"

    @property
    def unit_label(self) -> str:
        return UNIT_LABELS.get(self.kind, "shares")

    def spec_check(self) -> str:
        """Which inputs are read from a source page, which are the operator's, which are estimates."""
        mine = self.terms_from.removeprefix("yours: ").split(", ") if self.terms_from.startswith("yours") else []
        fields = ["leverage", "multiplier", "lot", "spread", "carry", "commission"]
        if self.is_put:
            fields = ["multiplier", "iv", "spread", "commission"]
        est = [f for f in fields if f not in self.verified and f not in mine]
        parts = []
        if self.verified:
            parts.append("page: " + ", ".join(self.verified))
        if mine:
            parts.append("yours: " + ", ".join(mine))
        if est:
            parts.append("estimate: " + ", ".join(est))
        return "; ".join(parts)


# --- loading -----------------------------------------------------------------------------------------------


def load_terms(path: str | Path | None = None) -> dict[str, Any]:
    p = Path(path) if path else DEFAULT_TERMS
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _apply(inst: Instrument, fields: Mapping[str, Any], who: str = "yours") -> Instrument:
    """Instrument with the non-null terms fields applied; ``terms_from`` lists them."""
    changes: dict[str, Any] = {}
    named: list[str] = []
    for name, value in fields.items():
        if value is None or name.startswith("_"):
            continue
        if name == "leverage":
            changes["margin_pct"] = 100.0 / float(value)
            named.append("leverage")
        elif name in OVERRIDABLE:
            changes[OVERRIDABLE[name]] = float(value)
            named.append({"swap_short_pct_year": "carry", "borrow_pct_year": "carry", "margin_pct": "leverage",
                          "spread_pct_roundtrip": "spread", "price": "price", "iv_pct": "iv"}.get(name, name))
    if not changes:
        return inst
    prior = inst.terms_from.removeprefix("yours: ").split(", ") if inst.terms_from.startswith("yours") else []
    return replace(inst, **changes, terms_from=f"{who}: " + ", ".join(dict.fromkeys(prior + named)))


def instruments_from(recipe: Mapping[str, Any], terms: Mapping[str, Any] | None = None) -> list[Instrument]:
    """Recipe instruments with the broker and instrument terms applied (symbol terms come later, per line)."""
    terms = terms or {}
    brokers = terms.get("brokers") or {}
    by_key = terms.get("instruments") or {}
    known = {f for f in Instrument.__dataclass_fields__}
    out = []
    for spec in recipe.get("instruments") or []:
        row = {k: v for k, v in spec.items() if k in known}
        if "leverage" in spec and spec.get("leverage"):
            row["margin_pct"] = 100.0 / float(spec["leverage"])
        if spec.get("kind") == "put":
            row.setdefault("margin_pct", 0.0)
            row.setdefault("closeout_level_pct", 0.0)
        row["verified"] = tuple(spec.get("verified") or ())
        inst = Instrument(**row)
        level = (brokers.get(inst.broker) or {}).get("closeout_level_pct")
        if level is not None:
            inst = _apply(inst, {"closeout_level_pct": level})
        out.append(_apply(inst, by_key.get(inst.key) or {}))
    return out


def for_symbol(inst: Instrument, terms: Mapping[str, Any] | None, symbol: str) -> Instrument:
    """A same-name instrument with the line's own terms (terms ``symbols.<EXCHANGE:TICKER>``) applied."""
    if not inst.same_name:
        return inst
    fields = ((terms or {}).get("symbols") or {}).get(symbol) or {}
    return _apply(inst, {k: v for k, v in fields.items() if k not in ("broker", "dividend_per_share")})


def symbol_terms(terms: Mapping[str, Any] | None, symbol: str) -> dict[str, Any]:
    return dict(((terms or {}).get("symbols") or {}).get(symbol) or {})


def broker_cash(terms: Mapping[str, Any] | None, broker: str) -> float | None:
    v = (((terms or {}).get("brokers") or {}).get(broker) or {}).get("cash_usd")
    return None if v is None else float(v)


def benchmark_pct(terms: Mapping[str, Any] | None, currency: str = "USD") -> float:
    rates = (terms or {}).get("benchmark_pct_year") or {}
    v = rates.get(currency or "USD", rates.get("USD"))
    return float(v) if v is not None else 0.0


# --- arithmetic --------------------------------------------------------------------------------------------


def units_for(notional_usd: float, unit_value_usd: float | None, lot_step: float, min_lot: float) -> dict[str, Any]:
    """Units that hedge ``notional_usd`` when one unit is worth ``unit_value_usd`` (price x multiplier), on the nearest lot step.

    Under the minimum lot the hedge cannot be placed at that size: 0 units, ``lot_flag`` BELOW_MIN_LOT, and
    ``min_notional_usd`` is the smallest hedge the instrument allows. ``rounding_usd`` is the hedged notional minus the target.
    """
    if not unit_value_usd or unit_value_usd <= 0:
        return {"units": None, "hedged_notional_usd": None, "rounding_usd": None, "min_notional_usd": None, "lot_flag": "NO_PRICE"}
    if not notional_usd or notional_usd <= 0:
        return {"units": 0.0, "hedged_notional_usd": 0.0, "rounding_usd": 0.0, "min_notional_usd": min_lot * unit_value_usd,
                "lot_flag": None}
    decimals = max(0, -int(math.floor(math.log10(lot_step)))) if lot_step < 1 else 0
    units = round(round(notional_usd / unit_value_usd / lot_step) * lot_step, decimals)
    flag = None
    if units < min_lot - 1e-12:
        units, flag = 0.0, "BELOW_MIN_LOT"
    hedged = units * unit_value_usd
    return {"units": units, "hedged_notional_usd": hedged, "rounding_usd": hedged - notional_usd,
            "min_notional_usd": min_lot * unit_value_usd, "lot_flag": flag}


def carry_pct_year(inst: Instrument, benchmark: float) -> float:
    """Per year on the notional for the SHORT: + = credited, - = charged. An operator swap figure replaces the model.

    basis (futures and futures-priced CFDs): the price holds the carry, so a short earns benchmark - dividend yield as the
    basis rolls down. swap (XTB share / ETF CFDs): benchmark - markup. financing (IBKR CFDs): benchmark - markup - borrow.
    borrow (short shares): the borrow fee only (interest on the proceeds is not counted).
    """
    if inst.swap_short_pct_year is not None:
        return inst.swap_short_pct_year
    if inst.carry == "basis":
        return benchmark - inst.div_yield_pct
    if inst.carry == "swap":
        return benchmark - inst.markup_short_pct
    if inst.carry == "financing":
        return benchmark - inst.markup_short_pct - inst.borrow_pct_year
    if inst.carry == "borrow":
        return -inst.borrow_pct_year
    return 0.0


def _commission_side(inst: Instrument, notional_usd: float, units: float) -> float:
    if not units:
        return 0.0
    fee = units * inst.commission_usd_per_unit_side + notional_usd * inst.commission_pct_side / 100.0
    return max(fee, inst.commission_min_usd)


def hold_cost(inst: Instrument, notional_usd: float, units: float, *, days: float, benchmark: float,
              dividend_usd: float | None = None) -> dict[str, float]:
    """Cost of opening, holding ``days`` calendar nights and closing the short, in dollars (+ = cost).

    ``dividend_usd`` is a known payment inside the window (an ex-date on the line); without it a ``debit_short``
    instrument accrues its dividend yield. Not for puts (``put_quote``).
    """
    spread = notional_usd * inst.spread_pct_roundtrip / 100.0
    commission = 2.0 * _commission_side(inst, notional_usd, units)
    carry = -notional_usd * carry_pct_year(inst, benchmark) / 100.0 * days / 365.0
    if inst.dividends == "debit_short":
        div = dividend_usd if dividend_usd is not None else notional_usd * inst.div_yield_pct / 100.0 * days / 365.0
    else:
        div = 0.0
    total = spread + commission + carry + div
    return {"spread_usd": spread, "commission_usd": commission, "carry_usd": carry, "dividend_usd": div, "cost_usd": total,
            "cost_pct": total / notional_usd * 100.0 if notional_usd else 0.0}


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def bs_put(spot: float, strike: float, t_years: float, sigma: float, rate: float = 0.0) -> float:
    """Black-Scholes European put (no dividends); intrinsic value when t or sigma is 0."""
    if t_years <= 0 or sigma <= 0:
        return max(strike - spot, 0.0)
    sd = sigma * math.sqrt(t_years)
    d1 = (math.log(spot / strike) + (rate + 0.5 * sigma * sigma) * t_years) / sd
    d2 = d1 - sd
    return strike * math.exp(-rate * t_years) * _norm_cdf(-d2) - spot * _norm_cdf(-d1)


def put_quote(inst: Instrument, spot: float, h_sessions: int, daily_sd_pct: float | None, *, print_inside: bool,
              benchmark: float) -> dict[str, Any]:
    """Estimated premium of a put ``otm_pct`` under the spot that expires at the horizon.

    Volatility = the operator's ``iv_pct`` when set, else realised daily sd x sqrt(252) x iv_over_rv (iv_over_rv_print when
    the line prints inside the window), floored at ``iv_floor_pct``. Percent fields are per 100 dollars of notional.
    """
    if inst.iv_pct is not None:
        iv, iv_src = inst.iv_pct, "yours"
    elif daily_sd_pct:
        iv = daily_sd_pct * math.sqrt(252.0) * (inst.iv_over_rv_print if print_inside else inst.iv_over_rv)
        iv, iv_src = max(iv, inst.iv_floor_pct), "realised x knob"
    else:
        iv, iv_src = inst.iv_floor_pct, "floor"
    strike = spot * (1.0 - inst.otm_pct / 100.0)
    premium = bs_put(spot, strike, h_sessions / 252.0, iv / 100.0, benchmark / 100.0)
    return {"iv_pct": iv, "iv_src": iv_src, "strike": strike, "premium": premium, "premium_pct": premium / spot * 100.0}


def put_cost(inst: Instrument, notional_usd: float, contracts: float, premium_pct: float) -> dict[str, float]:
    """Dollars out for a long put position: premium, the bid-ask share of it, commissions both sides (+ = cost)."""
    premium = notional_usd * premium_pct / 100.0
    spread = premium * inst.spread_pct_of_premium / 100.0
    commission = 2.0 * _commission_side(inst, notional_usd, contracts)
    total = premium + spread + commission
    return {"premium_usd": premium, "spread_usd": spread, "commission_usd": commission, "carry_usd": 0.0, "dividend_usd": 0.0,
            "cost_usd": total, "cost_pct": total / notional_usd * 100.0 if notional_usd else 0.0}


def cash_needed(notional_usd: float, margin_pct: float, adverse_pct: float, level_pct: float) -> float:
    """Cash at the broker so that after the instrument rises ``adverse_pct`` against the short, equity still covers
    ``level_pct`` of the (now larger) margin: notional x (a + level x m x (1 + a)).

    level 100 = no margin call (the comfort figure); the broker's close-out level (50 on ESMA retail CFDs) = the minimum.
    """
    a, m, lv = adverse_pct / 100.0, margin_pct / 100.0, level_pct / 100.0
    return notional_usd * (a + lv * m * (1.0 + a))
