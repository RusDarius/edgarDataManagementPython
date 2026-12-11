from __future__ import annotations

import unittest


class TestSwingHedge(unittest.TestCase):
    def test_cost_pct_spread_plus_carry(self):
        from generic_utils.swing_hedge import cost_pct

        costs = {"spread_bps_roundtrip": 10, "financing_pct_year": 3.0, "borrow_pct_year": 0.65}
        self.assertAlmostEqual(cost_pct(0, costs), 0.10, places=6)
        self.assertAlmostEqual(cost_pct(365, costs), 0.10 + 3.65, places=6)
        self.assertAlmostEqual(cost_pct(7, costs), 0.10 + 3.65 * 7 / 365, places=6)

    def test_ticket_sign_and_hedged_tail(self):
        from generic_utils.swing_hedge import hedge_ticket

        state = {"move_mean": -2.0, "move_q10": -9.0, "move_q90": 5.0}  # the states table row (one horizon per row)
        t = hedge_ticket(10_000, 0.5, state, 0.2, 20)
        self.assertEqual(t["notional_usd"], 5000)
        self.assertEqual(t["cfd_cost_usd"], 10)
        self.assertEqual(t["hedge_ev_usd"], 90)          # 5000 x (2.0 - 0.2) / 100
        self.assertEqual(t["good_usd"], 440)       # the stock falls 9%: the short makes 8.8%
        self.assertEqual(t["bad_usd"], -260)       # the stock rises 5%: the short gives up 5.2%
        self.assertEqual(t["margin_usd"], 1000)
        self.assertEqual(t["line_q10_usd"], -900)
        self.assertEqual(t["line_q10_hedged_usd"], -460)  # half the q10 loss, less the cost

    def test_ticket_splits_base_and_edge(self):
        from generic_utils.swing_hedge import hedge_ticket

        state, base = {"move_mean": -2.0, "move_q10": -9.0, "move_q90": 5.0}, {"move_mean": 0.4}
        t = hedge_ticket(10_000, 0.5, state, 0.2, 20, base)
        self.assertEqual(t["base_hedge_usd"], -30)   # an average state: the short gives up 0.4% + 0.2% cost on $5,000
        self.assertEqual(t["edge_usd"], 120)         # the state's move is 2.4 pp under the base
        self.assertEqual(t["base_hedge_usd"] + t["edge_usd"], t["hedge_ev_usd"])
        self.assertIsNone(hedge_ticket(10_000, 0.5, state, 0.2, 20)["edge_usd"])

    def test_cost_fn_falls_back_to_the_recipe(self):
        from generic_utils.swing_hedge import cost_pct, state_cost_fn

        costs = {"spread_bps_roundtrip": 10, "financing_pct_year": 3.0, "borrow_pct_year": 0.5, "from_terms": False}
        fn, _ = state_cost_fn({"costs": costs})
        self.assertAlmostEqual(fn(7), cost_pct(7, costs))
        fn, note = state_cost_fn({"costs": {**costs, "from_terms": True}})
        self.assertIn("SAME", note)              # the default broker's share CFD from the hedge engine terms
        self.assertGreater(fn(7), 0.0)

    def test_levels_use_band_top_when_closer(self):
        from generic_utils.swing_hedge import hedge_levels

        lv = hedge_levels(100.0, 4.0, {"stop_atr": 1.5, "cover_atr": 2.0})
        self.assertAlmostEqual(lv["stop_px"], 106.0)
        self.assertAlmostEqual(lv["cover_px"], 92.0)
        lv = hedge_levels(100.0, 4.0, {"stop_atr": 1.5, "cover_atr": 2.0}, band=(95.0, 90.0))
        self.assertEqual((lv["cover_px"], lv["cover_from"]), (95.0, "band_top"))
        lv = hedge_levels(100.0, 4.0, {"stop_atr": 1.5, "cover_atr": 2.0}, band=(98.0, 93.0))  # band top within 1 ATR: use the low
        self.assertEqual((lv["cover_px"], lv["cover_from"]), (93.0, "band_low"))
        self.assertEqual(hedge_levels(None, 4.0, {})["cover_px"], None)

    def test_overlay_compounds_premarket(self):
        from generic_utils.swing_hedge import overlay

        row = {"close": 100.0, "r_1w": 10.0, "r_1m": -5.0, "vs50": 20.0, "gap": 0.5, "r_1d": 1.0}
        out = overlay(row, -4.0)
        self.assertAlmostEqual(out["close"], 96.0)
        self.assertAlmostEqual(out["gap"], -4.0)
        self.assertAlmostEqual(out["r_1d"], -4.0)
        self.assertAlmostEqual(out["r_1w"], 5.6)
        self.assertAlmostEqual(out["r_1m"], -8.8)
        self.assertAlmostEqual(out["vs50"], 15.2)
        self.assertEqual(overlay(row, None), row)

    def test_store_scan_open_gates_the_overlay(self):
        import duckdb
        from datetime import date

        from generic_utils.swing_hedge import store_scan_open

        con = duckdb.connect()
        con.execute("ATTACH ':memory:' AS s")
        con.execute("CREATE TABLE s.ingest_log (as_of DATE, scan_at TIMESTAMP)")
        con.execute("INSERT INTO s.ingest_log VALUES ('2026-12-04', '2026-12-04 10:48:00'), ('2026-12-03', '2026-12-03 23:02:00'),"
                    " ('2026-07-01', '2026-07-01 13:40:00'), ('2026-12-01', NULL)")
        recipe = {"premarket": {"session_utc": {"dst": [13.5, 20.0], "std": [14.5, 21.0]}}}
        self.assertEqual(store_scan_open(con, date(2026, 12, 4), recipe), (False, "2026-12-04T10:48"))  # premarket file
        self.assertTrue(store_scan_open(con, date(2026, 12, 3), recipe)[0])   # post-close file
        self.assertTrue(store_scan_open(con, date(2026, 7, 1), recipe)[0])    # daylight time: open at 13:30 UTC
        self.assertEqual(store_scan_open(con, date(2026, 12, 1), recipe), (False, None))


if __name__ == "__main__":
    unittest.main()
