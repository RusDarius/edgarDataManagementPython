from __future__ import annotations

import unittest


def _inst(**kw):
    from generic_utils.hedge_instruments import Instrument

    base = dict(key="T:X", broker="T", label="test", kind="cfd_etf", proxy="SMH", price_etf=None, price_mult=1.0, multiplier=1.0,
                lot_step=1.0, min_lot=1.0, margin_pct=20.0, closeout_level_pct=50.0, carry="swap", markup_short_pct=3.5)
    base.update(kw)
    return Instrument(**base)


class TestUnits(unittest.TestCase):
    def test_rounds_to_the_nearest_lot_and_reports_the_rounding(self):
        from generic_utils.hedge_instruments import units_for

        got = units_for(12_874.0, 736.37, 1.0, 1.0)  # half of a $25,747 line in a $736 share
        self.assertEqual(got["units"], 17.0)
        self.assertAlmostEqual(got["hedged_notional_usd"], 17 * 736.37)
        self.assertAlmostEqual(got["rounding_usd"], 17 * 736.37 - 12_874.0)
        self.assertIsNone(got["lot_flag"])

    def test_fractional_lot_step(self):
        from generic_utils.hedge_instruments import units_for

        unit = 50 * 7317.2  # one US500 lot at 50 USD per point
        got = units_for(14_848.0, unit, 0.01, 0.01)
        self.assertEqual(got["units"], 0.04)
        self.assertLessEqual(abs(got["rounding_usd"]), 0.5 * 0.01 * unit)  # within half a lot step

    def test_under_the_minimum_lot(self):
        from generic_utils.hedge_instruments import units_for

        got = units_for(1_700.0, 50 * 7317.2, 0.01, 0.01)
        self.assertEqual((got["units"], got["lot_flag"]), (0.0, "BELOW_MIN_LOT"))
        self.assertAlmostEqual(got["min_notional_usd"], 0.01 * 50 * 7317.2)
        self.assertEqual(units_for(1_000.0, None, 1, 1)["lot_flag"], "NO_PRICE")


class TestCarryAndCost(unittest.TestCase):
    def test_carry_sign_by_model(self):
        from generic_utils.hedge_instruments import carry_pct_year

        self.assertAlmostEqual(carry_pct_year(_inst(carry="swap", markup_short_pct=3.5), 3.88), 0.38)     # credited
        self.assertAlmostEqual(carry_pct_year(_inst(carry="swap", markup_short_pct=3.5), 2.0), -1.5)      # charged
        self.assertAlmostEqual(carry_pct_year(_inst(carry="basis", div_yield_pct=1.1), 3.88), 2.78)       # the basis rolls down
        self.assertAlmostEqual(carry_pct_year(_inst(carry="financing", markup_short_pct=2.5, borrow_pct_year=0.3), 3.88), 1.08)
        self.assertAlmostEqual(carry_pct_year(_inst(carry="borrow", borrow_pct_year=0.3), 3.88), -0.3)
        self.assertAlmostEqual(carry_pct_year(_inst(carry="swap", swap_short_pct_year=-2.0), 3.88), -2.0)  # your figure wins

    def test_hold_cost_adds_up(self):
        from generic_utils.hedge_instruments import hold_cost

        inst = _inst(spread_pct_roundtrip=0.6, carry="swap", markup_short_pct=3.5, dividends="debit_short",
                     commission_usd_per_unit_side=0.005, commission_min_usd=1.0)
        got = hold_cost(inst, 10_000.0, 100.0, days=7.0, benchmark=3.88, dividend_usd=25.0)
        self.assertAlmostEqual(got["spread_usd"], 60.0)
        self.assertAlmostEqual(got["commission_usd"], 2.0)                  # the 1 USD minimum, both sides
        self.assertAlmostEqual(got["carry_usd"], -10_000 * 0.38 / 100 * 7 / 365)  # a credit is a negative cost
        self.assertAlmostEqual(got["dividend_usd"], 25.0)
        self.assertAlmostEqual(got["cost_usd"], 60 + 2 + got["carry_usd"] + 25)
        self.assertAlmostEqual(got["cost_pct"], got["cost_usd"] / 100.0)

    def test_dividend_yield_accrues_without_a_known_date(self):
        from generic_utils.hedge_instruments import hold_cost

        inst = _inst(carry="borrow", borrow_pct_year=0.0, dividends="debit_short", div_yield_pct=0.73)
        self.assertAlmostEqual(hold_cost(inst, 36_500.0, 1.0, days=10, benchmark=0.0)["dividend_usd"], 36_500 * 0.0073 * 10 / 365)

    def test_cash_needed_at_closeout_and_at_100(self):
        from generic_utils.hedge_instruments import cash_needed

        # $10k short, 20% margin, the instrument rises 8%: lose $800, the margin grows to $2,160.
        self.assertAlmostEqual(cash_needed(10_000, 20, 8, 100), 800 + 2_160)
        self.assertAlmostEqual(cash_needed(10_000, 20, 8, 50), 800 + 1_080)
        self.assertAlmostEqual(cash_needed(10_000, 20, 0, 100), 2_000)


class TestPut(unittest.TestCase):
    def test_black_scholes_reference_value(self):
        from generic_utils.hedge_instruments import bs_put

        self.assertAlmostEqual(bs_put(100, 100, 1.0, 0.2), 7.9656, places=3)
        self.assertEqual(bs_put(100, 110, 0.0, 0.2), 10.0)  # expiry: intrinsic

    def test_quote_uses_the_print_knob(self):
        from generic_utils.hedge_instruments import put_quote

        inst = _inst(kind="put", carry="none", otm_pct=3.0, iv_over_rv=1.0, iv_over_rv_print=2.0, iv_floor_pct=5.0, multiplier=100)
        calm = put_quote(inst, 100.0, 5, 1.0, print_inside=False, benchmark=0.0)
        hot = put_quote(inst, 100.0, 5, 1.0, print_inside=True, benchmark=0.0)
        self.assertAlmostEqual(calm["strike"], 97.0)
        self.assertAlmostEqual(calm["iv_pct"], 15.8745, places=3)  # 1% daily x sqrt(252)
        self.assertGreater(hot["premium_pct"], calm["premium_pct"])


class TestTerms(unittest.TestCase):
    RECIPE = {"instruments": [
        {"key": "XTB:US500", "broker": "XTB", "label": "US500", "kind": "cfd_index", "proxy": "SPX", "price_etf": "AMEX:SPY",
         "price_mult": 10.05, "multiplier": 50, "lot_step": 0.01, "min_lot": 0.01, "leverage": 20, "closeout_level_pct": 50,
         "carry": "basis", "verified": ["leverage"]},
        {"key": "XTB:SAME", "broker": "XTB", "label": "share", "kind": "cfd_share", "proxy": "SAME", "price_etf": None,
         "price_mult": 1, "multiplier": 1, "lot_step": 1, "min_lot": 1, "leverage": 5, "closeout_level_pct": 50, "carry": "swap",
         "markup_short_pct": 3.5}]}

    def test_your_terms_win_and_are_labelled(self):
        from generic_utils.hedge_instruments import instruments_from

        terms = {"brokers": {"XTB": {"closeout_level_pct": 30}}, "instruments": {"XTB:US500": {"leverage": 10, "swap_short_pct_year": None}}}
        us500, same = instruments_from(self.RECIPE, terms)
        self.assertAlmostEqual(us500.margin_pct, 10.0)
        self.assertEqual(us500.closeout_level_pct, 30.0)
        self.assertIn("leverage", us500.terms_from)
        self.assertIn("page: leverage", us500.spec_check())
        self.assertAlmostEqual(same.margin_pct, 20.0)
        self.assertEqual(same.closeout_level_pct, 30.0)

    def test_symbol_terms_only_touch_the_same_name_instrument(self):
        from generic_utils.hedge_instruments import for_symbol, instruments_from

        terms = {"symbols": {"NASDAQ:MU": {"swap_short_pct_year": -1.0, "broker": "XTB"}}}
        us500, same = instruments_from(self.RECIPE, terms)
        self.assertEqual(for_symbol(us500, terms, "NASDAQ:MU"), us500)
        mu = for_symbol(same, terms, "NASDAQ:MU")
        self.assertEqual(mu.swap_short_pct_year, -1.0)
        self.assertTrue(mu.terms_from.startswith("yours"))
        self.assertEqual(for_symbol(same, terms, "NASDAQ:NVDA").terms_from, "estimate")


if __name__ == "__main__":
    unittest.main()
