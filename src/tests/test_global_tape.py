from __future__ import annotations

import tempfile
import unittest
from pathlib import Path


def _make_db(path: Path) -> None:
    import duckdb

    con = duckdb.connect(str(path))
    con.execute("CREATE TABLE run_metadata (run_id VARCHAR, created_at_utc TIMESTAMP)")
    # a 'full_' run id sorts after 'focused_' as text but is older: the newest run must win by created time
    con.execute("INSERT INTO run_metadata VALUES ('full_old', '2026-12-14 08:00:00'), ('focused_new', '2026-12-14 10:40:00')")
    con.execute("""CREATE TABLE all_fields_rows (run_id VARCHAR, exchange VARCHAR, name VARCHAR, description VARCHAR, industry VARCHAR,
        market_cap_basic VARCHAR, "change" VARCHAR, premarket_change VARCHAR, premarket_volume VARCHAR, "close" VARCHAR,
        gap VARCHAR, relative_volume_10d_calc VARCHAR, "RSI" VARCHAR, "SMA50" VARCHAR, "Perf.1M" VARCHAR, "Perf.YTD" VARCHAR,
        price_earnings_fwd VARCHAR)""")
    rows = [
        # US: premarket_change is the region's change; one name has no premarket print
        ("NASDAQ", "AAA", "Semis", 100e9, 0.5, 2.0, 10000, 100.0),
        ("NASDAQ", "BBB", "Semis", 50e9, -0.2, -1.0, 100, 50.0),     # $5k premarket turnover: under the turnover floor
        ("NYSE", "CCC", "Banks", 30e9, 0.1, None, None, 20.0),
        ("NYSE", "TINY", "Banks", 1e9, 0.1, 5.0, 10000, 20.0),       # under the market-cap floor
        # Europe: today's change
        ("XETR", "DDD", "Autos", 40e9, 3.0, None, None, 10.0),
        ("XETR", "EEE", "Autos", 20e9, -1.0, None, None, 10.0),
        ("LSE", "FFF", "Autos", 10e9, 1.0, None, None, 10.0),
        ("LSE", "GGG", "Autos", 5e9, 2.0, None, None, 10.0),
    ]
    for ex, nm, ind, mcap, chg, pre, pvol, close in rows:
        for run in ("full_old", "focused_new"):
            c = chg if run == "focused_new" else -9.0
            con.execute("INSERT INTO all_fields_rows VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '0.5', '1.2', '55', ?, '3', '10', '15')",
                        [run, ex, nm, nm + " Inc", ind, str(mcap), str(c), None if pre is None else str(pre),
                         None if pvol is None else str(pvol), str(close), str(close * 0.9)])
    con.close()


class GlobalTapeTest(unittest.TestCase):
    def test_regions_cells_movers_and_premarket(self) -> None:
        from generic_utils.global_tape import build_global_tape, load_recipe, summary_line

        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "day.duckdb"
            _make_db(db)
            board = Path(tmp) / "names.csv"
            board.write_text("symbol,ind,bounce_low,bounce_high,bounce_kill,dec_28d\nNASDAQ:AAA,Semiconductors,95,101,90,9\n", encoding="utf-8")
            rec = load_recipe()
            rec["cell_min_names"] = 4
            out = build_global_tape(db, board_csv=board, recipe=rec)

        self.assertEqual(out["spec"]["run_id"], "focused_new")
        totals = {r["region"]: r for r in out["regions"] if r["exchange"] == "(region)"}
        us = totals["US premarket"]
        self.assertEqual((us["n_floor"], us["n"]), (3, 2))                 # CCC has no premarket print; TINY under the floor
        self.assertAlmostEqual(us["cw_chg"], round((2.0 * 100 - 1.0 * 50) / 150, 2))
        self.assertAlmostEqual(us["fill_pct"], 66.7)
        eu = totals["Europe"]
        self.assertEqual(eu["n"], 4)
        self.assertEqual(eu["pct_up"], 75.0)
        cells = [(r["region"], r["ind"], r["n"]) for r in out["industries"]]
        self.assertEqual(cells, [("Europe", "Autos", 4)])                  # US cells have fewer than 4 names
        self.assertTrue(out["industries"][0]["largest"].startswith("XETR:DDD 3.0"))
        self.assertEqual({r["symbol"] for r in out["movers"]}, {"XETR:DDD", "XETR:EEE", "LSE:FFF", "LSE:GGG"})
        pre = {r["symbol"]: r for r in out["us_premarket"]}
        self.assertEqual(set(pre), {"NASDAQ:AAA"})                         # BBB under the turnover floor
        self.assertEqual(pre["NASDAQ:AAA"]["pre_px"], 102.0)
        self.assertEqual(pre["NASDAQ:AAA"]["pre_vs_band"], "ABOVE_BAND")
        self.assertEqual(pre["NASDAQ:AAA"]["ind"], "Semiconductors")
        self.assertIn("US premarket", summary_line(out["spec"]))

    def test_session_field_and_missing_board(self) -> None:
        from generic_utils.global_tape import build_global_tape

        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "day.duckdb"
            _make_db(db)
            out = build_global_tape(db, us_field="change", board_csv=Path(tmp) / "missing.csv")

        totals = {r["region"]: r for r in out["regions"] if r["exchange"] == "(region)"}
        self.assertEqual(totals["US change"]["n"], 3)
        self.assertIsNone(out["spec"]["board_csv"])
        self.assertIsNone(out["us_premarket"][0]["pre_vs_band"])


if __name__ == "__main__":
    unittest.main()
