from __future__ import annotations

import unittest
from datetime import date


def _book():
    from generic_utils.hedge_positions import open_position

    data = {"open": [], "closed": []}
    open_position(data, symbol="NASDAQ:MU", instrument="XTB:SAME", broker="XTB", units=17, entry_px=700.0, entry_date="2026-12-01",
                  stop_px=750.0, cover_px=650.0, time_stop_sessions=5, rule="trend_down")
    open_position(data, symbol="NASDAQ:MU", instrument="XTB:US500", broker="XTB", units=0.04, multiplier=50, entry_px=6800.0,
                  entry_date="2026-12-02", unit_label="lots")
    return data


class TestLedger(unittest.TestCase):
    def test_ids_and_validation(self):
        from generic_utils.hedge_positions import open_position

        data = _book()
        self.assertEqual([r["id"] for r in data["open"]], ["NASDAQ:MU-20261201-1", "NASDAQ:MU-20261202-1"])
        row = open_position(data, symbol="NASDAQ:MU", instrument="IBKR:SAME", broker="IBKR", units=5, entry_px=1.0, entry_date="2026-12-01")
        self.assertEqual(row["id"], "NASDAQ:MU-20261201-2")
        with self.assertRaises(ValueError):
            open_position(data, symbol="NASDAQ:MU", instrument="XTB:SAME", broker="XTB", units=0, entry_px=1.0, entry_date="2026-12-01")

    def test_close_partial_then_all(self):
        from generic_utils.hedge_positions import close_position, realized_by_symbol

        data = _book()
        done = close_position(data, symbol="NASDAQ:MU", instrument="XTB:SAME", exit_px=660.0, exit_date="2026-12-04", units=7, reason="cover")
        self.assertEqual((done[0]["units"], done[0]["pnl_usd"]), (7.0, 280.0))        # (700 - 660) x 7
        self.assertEqual(next(r for r in data["open"] if r["instrument"] == "XTB:SAME")["units"], 10.0)
        done = close_position(data, symbol="NASDAQ:MU", exit_px=6732.0, exit_date="2026-12-05", instrument="XTB:US500")
        self.assertAlmostEqual(done[0]["pnl_usd"], (6800 - 6732) * 0.04 * 50)             # lots x USD per point
        self.assertAlmostEqual(realized_by_symbol(data["closed"])["NASDAQ:MU"], 280.0 + 136.0)
        with self.assertRaises(ValueError):
            close_position(data, symbol="NASDAQ:GOOG", exit_px=1.0, exit_date="2026-12-05")

    def test_a_stated_pnl_is_split_across_the_rows_by_units(self):
        from generic_utils.hedge_positions import close_position, open_position

        data = _book()
        open_position(data, symbol="NASDAQ:MU", instrument="XTB:SAME", broker="XTB", units=3, entry_px=710.0, entry_date="2026-12-03")
        done = close_position(data, symbol="NASDAQ:MU", instrument="XTB:SAME", exit_px=1.0, exit_date="2026-12-05", pnl=400.0)
        self.assertEqual([(r["units"], r["pnl_usd"]) for r in done], [(17.0, 340.0), (3.0, 60.0)])
        self.assertAlmostEqual(sum(r["pnl_usd"] for r in done), 400.0)

    def test_net_breakeven(self):
        from generic_utils.hedge_positions import net_breakeven

        got = net_breakeven(30_000.0, 34.965, 1_000.0)
        self.assertAlmostEqual(got["be_px"], 858.0, places=1)
        self.assertAlmostEqual(got["be_net_px"], 29_000 / 34.965, places=1)
        self.assertEqual(net_breakeven(None, 10, 5.0), {})


class TestMarks(unittest.TestCase):
    def test_first_event_walks_the_closes(self):
        from generic_utils.hedge_positions import first_event

        pos = {"stop_px": 750.0, "cover_px": 650.0, "time_stop_sessions": 3}
        d = [date(2026, 12, i) for i in range(2, 8)]
        self.assertEqual(first_event(pos, list(zip(d, [690, 640, 760])))[:2], ("COVER_HIT", d[1]))   # the cover came first
        self.assertEqual(first_event(pos, list(zip(d, [690, 760, 640])))[:2], ("STOP_HIT", d[1]))
        self.assertEqual(first_event(pos, list(zip(d, [690, 700, 710, 640])))[:2], ("TIME_UP", d[2]))
        self.assertEqual(first_event(pos, list(zip(d, [690])))[0], "OPEN")

    def test_mark_row_status_and_fx(self):
        from generic_utils.hedge_positions import mark_row

        pos = _book()["open"][0]
        d = [date(2026, 12, 2), date(2026, 12, 3)]
        row = mark_row(pos, path=list(zip(d, [690.0, 640.0])), line_held=True, mark_source="store close")
        self.assertEqual((row["open_status"], row["hit_date"], row["hedge_pnl_usd"]), ("COVER_HIT", "2026-12-03", 1020.0))
        self.assertEqual(row["sessions_left"], 3)
        eur = mark_row(pos, path=[(d[0], 690.0)], line_held=True, mark_source="store close", fx=1.1)
        self.assertAlmostEqual(eur["hedge_pnl_usd"], 10 * 17 * 1.1)
        self.assertEqual(mark_row(pos, path=[], line_held=False, mark_source="none")["open_status"], "LINE_SOLD")
        self.assertEqual(mark_row(pos, path=[], line_held=True, mark_source="none")["open_status"], "NO_MARK")
        entry_day = mark_row(pos, path=[], line_held=True, mark_source="entry", mark_px=700.0, mark_date=d[0])
        self.assertEqual((entry_day["open_status"], entry_day["hedge_pnl_usd"], entry_day["sessions_held"]), ("OPEN", 0.0, 0))
        put = mark_row({**pos, "kind": "put"}, path=[(d[0], 690.0)], line_held=True, mark_source="manual")
        self.assertEqual((put["open_status"], put["hedge_pnl_usd"]), ("MANUAL", None))


class TestUpdateFlag(unittest.TestCase):
    def test_hedge_plan_changes_between_packs(self):
        import tempfile
        from pathlib import Path

        import duckdb

        from generic_utils.page_update import hedge_changes

        with tempfile.TemporaryDirectory() as tmp:
            def pack(name: str, rows: list[tuple]) -> str:
                db = Path(tmp) / name / "hedge" / "hedge.duckdb"
                db.parent.mkdir(parents=True)
                con = duckdb.connect(str(db))
                con.execute("CREATE TABLE sheet (symbol VARCHAR, held BOOLEAN, plan_action VARCHAR, open_status VARCHAR)")
                con.executemany("INSERT INTO sheet VALUES (?, TRUE, ?, ?)", rows)
                con.close()
                return str(Path(tmp) / name)

            old = pack("a", [("NASDAQ:MU", "HOLD_HEDGE", "OPEN"), ("NASDAQ:GOOG", "ARM", None), ("NYSE:DY", "NONE", None)])
            new = pack("b", [("NASDAQ:MU", "TAKE", "COVER_HIT"), ("NASDAQ:GOOG", "INSURE", None), ("NYSE:DY", "NONE", None)])
            got = hedge_changes(old, new)
        self.assertEqual(got["NASDAQ:MU"], {"old": "HOLD_HEDGE", "new": "TAKE", "open": "COVER_HIT", "act": True})
        self.assertFalse(got["NASDAQ:GOOG"]["act"])          # insurance flips are minor
        self.assertNotIn("NYSE:DY", got)


if __name__ == "__main__":
    unittest.main()
