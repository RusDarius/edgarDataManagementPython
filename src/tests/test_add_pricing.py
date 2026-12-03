from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path


def _write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


RECIPE = {
    "targets": [
        {"key": "street", "field": "street_px", "pct_field": "pt_up", "usd_listing": True},
        {"key": "first", "field": "first_target"},
    ],
    "headline_targets": ["street", "first"],
    "entry_levels": ["close", "live_px", "bounce_high"],
    "band_levels": ["bounce_high"],
    "hurdles": [{"key": "be", "pct": 0}, {"key": "r10", "pct": 10}],
    "add_usd": [1000, 5000],
    "risk_budget_nav_pct": [1.0],
    "cash_floor_pct": 20,
    "kill_fields": ["bounce_kill", "kill_px"],
    "level_fields": ["close", "street_px", "pt_up", "first_target", "bounce_high", "bounce_kill", "kill_px"],
    "levels_csv": "board/names.csv",
    "live_sources": [{"csv": "premarket_book/premarket.csv", "field": "pre_px", "only_if": {"us_phase": ["pre"]}}],
}


class AddPricingMathTests(unittest.TestCase):
    def test_break_even_and_hurdle_share_one_solver(self):
        from generic_utils.add_pricing import NEW_LINE, NO_ADD_NEEDED, OUT_OF_REACH, SOLVED, solve_add
        from generic_utils.recovery_ladder import average_after_add

        status, add = solve_add(10.0, 100.0, 50.0, 80.0)  # 10 @ 100, buy at 50, break even at 80
        self.assertEqual(status, SOLVED)
        self.assertAlmostEqual(add, 333.333, places=2)  # 10 x (100 - 80) / (80 / 50 - 1)
        self.assertAlmostEqual(average_after_add(10.0, 100.0, add, 50.0)[1], 80.0)
        status, add10 = solve_add(10.0, 100.0, 50.0, 88.0, 10.0)  # +10% at 88 = break even at 80
        self.assertEqual(status, SOLVED)
        self.assertAlmostEqual(add10, add, places=6)
        self.assertEqual(solve_add(10.0, 100.0, 50.0, 120.0), (NO_ADD_NEEDED, 0.0))  # the line already earns it
        self.assertEqual(solve_add(10.0, 100.0, 50.0, 55.0, 10.0), (OUT_OF_REACH, None))  # 55 / 1.1 is not above 50
        self.assertEqual(solve_add(0.0, None, 50.0, 80.0), (NEW_LINE, None))

    def test_risk_cap_is_the_add_whose_loss_at_the_kill_is_the_budget(self):
        from generic_utils.add_pricing import risk_cap_usd

        self.assertAlmostEqual(risk_cap_usd(100_000.0, 1.0, 100.0, 80.0), 5000.0)  # $1,000 / 20%
        self.assertIsNone(risk_cap_usd(100_000.0, 1.0, 100.0, 105.0))  # no kill under the entry
        self.assertIsNone(risk_cap_usd(None, 1.0, 100.0, 80.0))


class AddPricingBuildTests(unittest.TestCase):
    def _pack(self, tmp: str) -> Path:
        pack = Path(tmp)
        _write_csv(pack / "board" / "names.csv", [
            {"symbol": "NASDAQ:DOWN", "close": 50, "street_px": 80, "pt_up": 60, "first_target": 60, "bounce_high": 48,
             "bounce_kill": 40, "kill_px": 70},
            {"symbol": "OMXCOP:EU", "close": 250, "street_px": 45.9989, "pt_up": 20, "first_target": 46.0, "bounce_high": 245,
             "bounce_kill": 230, "kill_px": ""},
            {"symbol": "NYSE:NEW", "close": 20, "street_px": 30, "pt_up": 50, "first_target": 24, "bounce_high": 19,
             "bounce_kill": 17, "kill_px": ""},
        ])
        _write_csv(pack / "premarket_book" / "premarket.csv", [
            {"symbol": "NASDAQ:DOWN", "pre_px": 49, "us_phase": "pre"}, {"symbol": "NYSE:NEW", "pre_px": "", "us_phase": "pre"},
            {"symbol": "OMXCOP:EU", "pre_px": 251, "us_phase": "cash"}])  # a premarket print after the open is not live
        return pack

    def test_held_line_candidate_and_non_usd_line(self):
        from generic_utils.add_pricing import build_add_pricing, levels_from_pack, lines_from_candidates, lines_from_holdings

        with tempfile.TemporaryDirectory() as tmp:
            levels = levels_from_pack(self._pack(tmp), RECIPE)
        held = lines_from_holdings([
            {"matched_symbol": "NASDAQ:DOWN", "implied_shares": 10, "average_price": 100, "close": 50, "price_currency": "USD",
             "fx_rate_price_to_usd": 1.0, "current_value_usd": 500, "invested_sum_usd": 1000},
            {"matched_symbol": "OMXCOP:EU", "implied_shares": 10, "average_price": 300, "close": 250, "price_currency": "DKK",
             "fx_rate_price_to_usd": 0.15, "current_value_usd": 375, "invested_sum_usd": 450},
        ])
        payload = build_add_pricing(held + lines_from_candidates([{"symbol": "NYSE:NEW"}]), levels, recipe=RECIPE,
                                    nav_usd=100_000.0, cash_usd=30_000.0)
        lines = {r["symbol"]: r for r in payload["lines"]}
        down = lines["NASDAQ:DOWN"]
        self.assertEqual((down["live_px"], down["band_px"], down["kill"]), (49.0, 48.0, 40.0))  # kill_px 70 sits above the close
        self.assertEqual((down["ret_street_pct"], down["up_street_pct"], down["be_from_close_pct"]), (-20.0, 60.0, 100.0))
        self.assertAlmostEqual(down["add_be_street_usd"], 333, places=0)  # 10 x (100 - 80) / (80 / 50 - 1)
        self.assertAlmostEqual(down["add_r10_first_usd"], 5000, places=0)  # +10% at 60 = break even at 54.55
        self.assertAlmostEqual(down["risk_cap_1_usd"], 5000, places=0)  # $1,000 / (1 - 40 / 50)
        self.assertEqual(down["line_kill_usd"], -100)
        eu = lines["OMXCOP:EU"]
        self.assertIsNone(eu["live_px"])  # its source row is from the cash session
        self.assertEqual(eu["street_px"], 300.0)  # the USD-listing target rebuilt from pt_up on the DKK close
        self.assertIsNone(eu["first_px"])  # first_target equal to the USD street is not a DKK level
        self.assertEqual(eu["add_be_street_usd"], 0)  # 300 = the average
        self.assertAlmostEqual(eu["add_r10_street_usd"], 0.15 * 10 * (300 - 300 / 1.1) / ((300 / 1.1) / 250 - 1), places=0)
        new = lines["NYSE:NEW"]
        self.assertFalse(new["held"])
        self.assertEqual((new["up_street_pct"], new["up_street_band_pct"]), (50.0, 57.89))
        self.assertIsNone(new["add_be_street_usd"])
        statuses = {(r["symbol"], r["target"], r["entry"], r["hurdle"]): r["status"] for r in payload["solve"]}
        self.assertEqual(statuses[("NASDAQ:DOWN", "street", "close", "be")], "SOLVED")
        self.assertEqual(statuses[("OMXCOP:EU", "street", "close", "be")], "NO_ADD_NEEDED")
        self.assertEqual(statuses[("NYSE:NEW", "street", "close", "be")], "NEW_LINE")
        sized = [r for r in payload["sizes"] if r["symbol"] == "NASDAQ:DOWN" and r["entry"] == "close" and r["add_usd"] == 5000]
        self.assertEqual(len(sized), 1)
        self.assertEqual(sized[0]["new_avg"], 54.55)  # (1000 + 5000) / (10 + 100)
        self.assertEqual(sized[0]["ret_street_after_pct"], 46.67)
        self.assertEqual(sized[0]["add_kill_usd"], -1000)  # 5000 x (40 / 50 - 1)
        self.assertEqual(payload["spec"]["cash_room_usd"], 10_000)

    def test_extra_level_csvs_fill_only_empty_fields(self):
        from generic_utils.add_pricing import levels_from_pack

        with tempfile.TemporaryDirectory() as tmp:
            pack = self._pack(tmp)
            _write_csv(Path(tmp) / "extra.csv", [
                {"symbol": "NASDAQ:DOWN", "bounce_high": 47, "kill_px": 65},  # board has both: kept
                {"symbol": "OMXCOP:EU", "bounce_high": 1, "kill_px": 240},    # board kill_px empty: filled
                {"symbol": "NYSE:ADD", "bounce_high": 9, "kill_px": 8},        # not on the board: added
            ])
            levels = levels_from_pack(pack, RECIPE, extra_csvs=[Path(tmp) / "extra.csv"])
        self.assertEqual((levels["NASDAQ:DOWN"]["bounce_high"], levels["NASDAQ:DOWN"]["kill_px"]), ("48", "70"))
        self.assertEqual((levels["OMXCOP:EU"]["bounce_high"], levels["OMXCOP:EU"]["kill_px"]), ("245", "240"))
        self.assertEqual(levels["NYSE:ADD"]["bounce_high"], "9")

    def test_holdings_export_writes_the_folder_and_the_shortlist_section(self):
        from data_analysis_scripts.trading_view_holdings_scoring_analysis import CashPositionConfig, _export_add_pricing

        with tempfile.TemporaryDirectory() as tmp:
            pack = self._pack(str(Path(tmp) / "pack"))
            out = Path(tmp) / "run"
            rows = [{"matched_symbol": "NASDAQ:DOWN", "implied_shares": 10, "average_price": 100, "close": 50, "price_currency": "USD",
                     "fx_rate_price_to_usd": 1.0, "current_value_usd": 500, "invested_sum_usd": 1000}]
            info, text = _export_add_pricing(out, rows, CashPositionConfig(value=1000.0, currency="USD", value_in_portfolio_currency=1000.0),
                                             pack_dir=pack)
            self.assertTrue((out / "add_pricing" / "add_pricing.duckdb").exists())
            self.assertTrue((out / "add_pricing" / "lines.csv").exists())
        self.assertEqual(info["n_lines"], 1)
        self.assertEqual(info["nav_usd"], 1500)
        self.assertTrue(text[0].startswith("ADD PRICING"))
        self.assertTrue(any(line.strip().startswith("NASDAQ:DOWN") for line in text))

    def test_holdings_export_records_an_error_instead_of_failing(self):
        from unittest import mock

        from data_analysis_scripts.trading_view_holdings_scoring_analysis import _export_add_pricing

        with tempfile.TemporaryDirectory() as tmp,                 mock.patch("generic_utils.add_pricing.holdings_add_pricing", side_effect=ValueError("no levels")):
            info, text = _export_add_pricing(Path(tmp), [], None)
        self.assertEqual(info, {"error": "ValueError: no levels"})
        self.assertEqual(text, [])

    def test_a_book_with_no_priced_line_still_writes(self):
        from generic_utils.add_pricing import holdings_add_pricing

        with tempfile.TemporaryDirectory() as tmp:
            payload = holdings_add_pricing([{"matched_symbol": "NASDAQ:X"}], cash_usd=100.0, pack_dir=Path(tmp) / "no_pack",
                                           recipe=RECIPE, out_dir=Path(tmp) / "out")
        self.assertEqual(payload["spec"]["n_lines"], 0)
        self.assertEqual(payload["spec"]["missing_levels"], ["NASDAQ:X"])


if __name__ == "__main__":
    unittest.main()
