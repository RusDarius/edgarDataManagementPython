from __future__ import annotations

import csv
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

FIELDS = ["matched_symbol", "implied_shares", "invested_sum_in_price_currency", "average_price", "close_quote", "price_currency",
          "fx_rate_price_to_usd", "industry"]


def _run(root: Path, stamp: str, rows: list[list]) -> None:
    folder = root / "runs" / f"holdings_scoring_{stamp}_utc_x" / "scans" / "move_prediction_v1"
    folder.mkdir(parents=True)
    with (folder / "holdings__summary.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(FIELDS)
        for r in rows:
            w.writerow(r + ["USD", 1.0, "Other"])


def _fixture(root: Path) -> tuple[dict, Path]:
    import duckdb

    # Book history: AAA 10 sh -> +5 sh at 110 -> -3 sh; BBB opened then closed; GOOG renamed to GOOGL
    _run(root, "20260105_1000", [["NASDAQ:AAA", 10, 1000, 100, 100], ["NASDAQ:GOOG", 2, 400, 200, 200]])
    _run(root, "20260110_1000", [["NASDAQ:AAA", 15, 1550, 103.33, 110], ["NASDAQ:BBB", 10, 500, 50, 50], ["NASDAQ:GOOG", 2, 400, 200, 205]])
    _run(root, "20260120_1000", [["NASDAQ:AAA", 12, 1240, 103.33, 120], ["NASDAQ:GOOGL", 2, 400, 200, 210]])
    store = root / "store.duckdb"
    con = duckdb.connect(str(store))
    con.execute("CREATE TABLE features (as_of DATE, symbol VARCHAR, ind VARCHAR, exchange VARCHAR, mcap DOUBLE, close DOUBLE, split_seq INTEGER)")
    for k in range(60):
        d = date(2026, 1, 1) + timedelta(days=k)
        con.execute("INSERT INTO features VALUES (?, 'NASDAQ:AAA', 'Semiconductors', 'NASDAQ', 5e9, ?, 0)", [d, 100.0 + k])
        con.execute("INSERT INTO features VALUES (?, 'NASDAQ:BBB', 'Other', 'NASDAQ', 5e9, ?, 0)", [d, 50.0])
        con.execute("INSERT INTO features VALUES (?, 'NASDAQ:ZZZ', 'Other', 'NASDAQ', 5e9, 10.0, 0)", [d])
    con.close()
    journal = root / "journal.duckdb"
    j = duckdb.connect(str(journal))
    j.execute("""CREATE TABLE calls (session_id VARCHAR, day DATE, ts TIMESTAMP, symbol VARCHAR, course VARCHAR, cls VARCHAR, sign TINYINT,
                 grade VARCHAR, horizon VARCHAR, px FLOAT, plan_px FLOAT, plan_usd FLOAT, plan_frac FLOAT, band_lo FLOAT, band_hi FLOAT,
                 kill FLOAT, target FLOAT, text_id VARCHAR, source VARCHAR)""")
    j.execute("""INSERT INTO calls VALUES ('s1', '2026-01-08', '2026-01-08 09:00', 'NASDAQ:AAA', 'ADD $500 at 112', 'buy', 1, 'High', 'MONTH',
                 108, 112, 500, NULL, 100, 112, 90, 130, NULL, 'judgment')""")
    j.execute("""INSERT INTO calls VALUES ('s2', '2026-01-09', '2026-01-09 09:00', 'NASDAQ:BBB', 'HOLD_NO_ADD', 'hold', 1, 'Med', 'MONTH',
                 50, NULL, NULL, NULL, NULL, NULL, 40, 60, NULL, 'judgment')""")
    j.close()
    recipe = {"runs_root": (root / "runs").as_posix(), "runs_glob": "holdings_scoring_*", "summary_csv": "scans/move_prediction_v1/holdings__summary.csv",
              "since": None, "min_share_change": 0.05, "min_rel_change": 0.01, "rename_tol": 0.02, "horizons_days": [7, 28],
              "scorecard_days": [7], "band_tol_pct": 1.0, "no_add_pattern": "NO[_ ]ADD", "floor": {"mcap_min": 1e9, "exchanges": ["NASDAQ"]},
              "cluster": {"themes": [], "ids": ["AAA"]}, "window_files": 60, "min_files": 3, "depth_edges": [-35, -20, -10],
              "depth_labels": ["35%+ under", "20-35% under", "10-20% under", "0-10% under"], "journal_path": journal.as_posix()}
    return recipe, store


class TestExecutionLedger(unittest.TestCase):
    def test_plan_tags(self):
        from generic_utils.execution_ledger import plan_tag

        buy = {"dir": 1, "px": 111.0, "call_cls": "buy", "call_band_hi": 112.0, "call_plan_px": 112.0}
        self.assertEqual(plan_tag(buy, 0.01), "on_plan")
        self.assertEqual(plan_tag({**buy, "px": 120.0}, 0.01), "above_band")
        self.assertEqual(plan_tag({**buy, "call_cls": "watch"}, 0.01), "off_plan")
        self.assertEqual(plan_tag({**buy, "call_cls": "pass"}, 0.01), "against")
        self.assertEqual(plan_tag({**buy, "call_cls": "hold"}, 0.01, no_add=True), "against")
        self.assertEqual(plan_tag({"dir": -1, "call_cls": "trim"}, 0.01), "on_plan")
        self.assertEqual(plan_tag({"dir": -1, "call_cls": "buy"}, 0.01), "against")
        self.assertEqual(plan_tag({"dir": 1}, 0.01), "no_call")

    def test_fills_scores_and_calls(self):
        from generic_utils.execution_ledger import build_execution_ledger, write_execution_ledger

        with tempfile.TemporaryDirectory() as tmp:
            recipe, store = _fixture(Path(tmp))
            payload = build_execution_ledger(None, recipe=recipe, store=store)
            fills = {(f["symbol"], f["side"]): f for f in payload["fills"]}
            self.assertNotIn(("NASDAQ:GOOG", "CLOSE"), fills)  # renamed, not sold
            self.assertNotIn(("NASDAQ:GOOGL", "OPEN"), fills)
            buy = fills[("NASDAQ:AAA", "BUY")]
            self.assertAlmostEqual(buy["px"], 110.0)  # (1550 - 1000) / 5
            self.assertEqual(buy["plan"], "on_plan")  # ADD course with the band top at 112
            self.assertEqual(buy["cluster"], "ai")
            # fill on 10 Jan at 110; the store close 7 days later (17 Jan) is 116
            self.assertAlmostEqual(buy["ret_7"], (116.0 / 110.0 - 1) * 100, places=2)
            self.assertAlmostEqual(buy["edge_7"], buy["ret_7"])
            sell = fills[("NASDAQ:AAA", "SELL")]
            self.assertAlmostEqual(sell["px"], 120.0)
            self.assertLess(sell["edge_7"], 0)  # the price kept rising after the sale: a gain missed
            self.assertEqual(fills[("NASDAQ:BBB", "OPEN")]["plan"], "against")  # bought on HOLD_NO_ADD
            self.assertIn(("NASDAQ:BBB", "CLOSE"), fills)
            self.assertEqual(payload["spec"]["n_fills"], 4)
            sides = {r["side"]: r for r in payload["by_side"]}
            self.assertEqual(sides["BUY"]["n"], 1)
            out = write_execution_ledger(payload, Path(tmp) / "out")
            self.assertTrue(Path(out["duckdb"]).exists())
            self.assertIn("execution ledger", Path(out["highlights"]).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
