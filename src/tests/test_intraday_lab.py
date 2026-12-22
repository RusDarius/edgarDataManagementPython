from __future__ import annotations

import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

COLUMNS = ["run_id", "symbol", "type", "description", "industry", "sector", "close", "change", "change_from_open", "gap", "VWAP",
           "relative_volume_10d_calc", "volume", "market_cap_basic", "Volatility.D", "ATRP", "RSI", "Perf.W", "Perf.1M",
           "premarket_change", "postmarket_change", "high", "low"]


def _day_file(root: Path, day: date, runs: list[tuple[str, str]], rows: list[dict]) -> None:
    import duckdb

    folder = root / day.strftime("%d_%m_%Y")
    folder.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(folder / f"tradingview_all_fields_{day.strftime('%d_%m_%Y')}.duckdb"))
    con.execute("CREATE TABLE run_metadata (run_id VARCHAR, created_at_utc TIMESTAMP)")
    con.executemany("INSERT INTO run_metadata VALUES (?, ?)", runs)
    con.execute("CREATE TABLE all_fields_rows (" + ", ".join(f'"{c}" VARCHAR' for c in COLUMNS) + ")")
    con.executemany("INSERT INTO all_fields_rows VALUES (" + ", ".join("?" * len(COLUMNS)) + ")",
                    [[None if r.get(c) is None else str(r.get(c)) for c in COLUMNS] for r in rows])
    con.close()


def _row(run: str, sym: str, close: float, **kw) -> dict:
    base = {"run_id": run, "symbol": sym, "type": "stock", "description": sym, "industry": "Semis" if sym.endswith("A") else "Banks",
            "sector": "Tech", "close": close, "market_cap_basic": 5e9, "Volatility.D": 2.0, "RSI": 50, "Perf.W": 1, "Perf.1M": 2}
    base.update(kw)
    return base


def _recipe(root: Path) -> dict:
    from generic_utils.intraday_lab import load_recipe

    r = load_recipe()
    r.update({"root": str(root), "cache": str(root / "cache.duckdb"), "first_day": "2026-12-01", "floor_mcap": 1e9})
    r["measure"] = dict(r["measure"], min_run_names=2, min_days=1, min_cell_day=1)
    return r


class IntradayLabClockTest(unittest.TestCase):
    def test_phase_of_standard_and_daylight_time(self):
        from generic_utils.intraday_lab import holidays, load_recipe, phase_of

        r = load_recipe()
        hol = holidays(r)
        self.assertEqual(phase_of(datetime(2026, 12, 17, 14, 10), r, hol)[0], "pre")       # 09:10 ET, standard time
        self.assertEqual(phase_of(datetime(2026, 12, 17, 14, 46), r, hol)[0], "open1h")    # 09:46 ET
        self.assertEqual(phase_of(datetime(2026, 12, 17, 17, 11), r, hol)[0], "morning")   # 12:11 ET
        self.assertEqual(phase_of(datetime(2026, 12, 17, 21, 5), r, hol)[0], "settle")     # 16:05 ET, inside settle_min
        self.assertEqual(phase_of(datetime(2026, 12, 17, 22, 0), r, hol)[0], "post")
        self.assertEqual(phase_of(datetime(2026, 7, 15, 13, 45), r, hol)[0], "open1h")     # 09:45 ET in daylight time
        self.assertEqual(phase_of(datetime(2026, 12, 19, 15, 0), r, hol)[0], "closed")     # Saturday
        self.assertEqual(phase_of(datetime(2026, 12, 25, 15, 0), r, hol)[0], "closed")     # holiday

    def test_phase_of_half_day_ends_at_13_et(self):
        from generic_utils.intraday_lab import early_closes, holidays, load_recipe, phase_of, volume_pace

        r = load_recipe()
        hol = holidays(r)
        self.assertTrue({date(2026, 11, 27), date(2026, 12, 24), date(2027, 11, 26)} <= early_closes(r))
        self.assertEqual(phase_of(datetime(2026, 12, 24, 14, 46), r, hol)[0], "open1h")    # 09:46 ET
        phase, frac = phase_of(datetime(2026, 12, 24, 16, 15), r, hol)                      # 11:15 ET: half of a 3.5 h session
        self.assertEqual((phase, round(frac, 3)), ("midday", 0.5))
        self.assertEqual(phase_of(datetime(2026, 12, 24, 17, 30), r, hol)[0], "afternoon")  # 12:30 ET
        self.assertEqual(phase_of(datetime(2026, 12, 24, 18, 5), r, hol), ("settle", 1.0))  # 13:05 ET, inside settle_min
        for hh, mm in ((18, 30), (19, 0), (20, 59), (21, 30)):
            self.assertEqual(phase_of(datetime(2026, 12, 24, hh, mm), r, hol), ("post", 1.0))
        self.assertEqual(phase_of(datetime(2026, 11, 27, 19, 0), r, hol)[0], "post")        # day after Thanksgiving
        self.assertEqual(phase_of(datetime(2027, 11, 26, 18, 30), r, hol)[0], "post")
        self.assertEqual(phase_of(datetime(2026, 12, 23, 19, 0), r, hol)[0], "midday")      # a full day is unchanged
        self.assertEqual(phase_of(datetime(2026, 12, 24, 19, 0), r, hol, early=set())[0], "midday")  # no half days given
        # daylight-time half day: 13:00 ET = 17:00 UTC
        dst = dict(r, early_close=["2026-07-15"])
        self.assertEqual(phase_of(datetime(2026, 7, 15, 16, 55), dst, hol)[0], "afternoon")
        self.assertEqual(phase_of(datetime(2026, 7, 15, 17, 30), dst, hol)[0], "post")
        # the volume pace reads the short session's share: 1.0 at the early close
        self.assertAlmostEqual(volume_pace(phase_of(datetime(2026, 12, 24, 17, 59, 59), r, hol)[1], r["volume_curve"]), 1.0, places=2)

    def test_calendar_and_pace(self):
        from generic_utils.intraday_lab import next_trading, prev_trading, volume_pace

        hol = {date(2026, 12, 25)}
        self.assertEqual(next_trading(date(2026, 12, 24), hol), date(2026, 12, 28))
        self.assertEqual(next_trading(date(2026, 12, 17), hol, 5), date(2026, 12, 24))
        self.assertEqual(prev_trading(date(2026, 12, 28), hol), date(2026, 12, 24))
        curve = [[0.0, 0.0], [0.5, 0.5], [1.0, 1.0]]
        self.assertAlmostEqual(volume_pace(0.25, curve), 0.25)
        self.assertIsNone(volume_pace(None, curve))

    def test_day_stats_lift_t_and_halves(self):
        from generic_utils.intraday_lab import day_stats

        days = [date(2026, 12, d) for d in range(1, 11)]
        cell = {d: [1.0 * (5 + (i % 2)), 5, 4] for i, d in enumerate(days)}   # daily mean 1.0 or 1.2
        base = {d: [0.0, 50, 25] for d in days}
        st = day_stats(cell, base, span=1, min_cell_day=1)
        self.assertEqual(st["n_days"], 10)
        self.assertAlmostEqual(st["lift"], 1.1, places=3)
        self.assertGreater(st["lift_t"], 10)
        self.assertGreater(st["half1_lift"], 0)
        self.assertGreater(st["half2_lift"], 0)
        self.assertAlmostEqual(st["hit_lift"], 30.0)


class IntradayLabBuildTest(unittest.TestCase):
    def _fixture(self, root: Path) -> None:
        # Mon 7 Dec (standard time): a session run and a post-close run; Tue 8 Dec: premarket + session; Wed 9 Dec: session.
        # Official closes: AAA 100 -> 110 (Tue) ; BBB 50 -> 49.
        _day_file(root, date(2026, 12, 7), [("s7", "2026-12-07 15:00:00"), ("p7", "2026-12-07 22:00:00")], [
            _row("s7", "NASDAQ:AAA", 98.0, change=2.0, change_from_open=1.0, gap=1.0, VWAP=97.0, relative_volume_10d_calc=0.2),
            _row("s7", "NYSE:BBB", 51.0, change=-1.0, change_from_open=-0.5, gap=-0.5, VWAP=51.5, relative_volume_10d_calc=0.1),
            _row("p7", "NASDAQ:AAA", 100.0, change=4.0, gap=1.0, postmarket_change=5.0),
            _row("p7", "NYSE:BBB", 50.0, change=-2.0, gap=-0.5, postmarket_change=-1.0),
        ])
        _day_file(root, date(2026, 12, 8), [("pre8", "2026-12-08 12:00:00"), ("s8", "2026-12-08 16:00:00")], [
            _row("pre8", "NASDAQ:AAA", 100.0, change=4.0, premarket_change=6.0),
            _row("pre8", "NYSE:BBB", 50.0, change=-2.0, premarket_change=-1.0),
            _row("s8", "NASDAQ:AAA", 108.0, change=8.0, change_from_open=2.0, gap=5.0, VWAP=107.0, relative_volume_10d_calc=0.6),
            _row("s8", "NYSE:BBB", 49.5, change=-1.0, change_from_open=-0.5, gap=-0.6, VWAP=49.8, relative_volume_10d_calc=0.3),
        ])
        _day_file(root, date(2026, 12, 9), [("s9", "2026-12-09 16:00:00")], [
            _row("s9", "NASDAQ:AAA", 111.1, change=1.0, change_from_open=0.2, gap=0.5, VWAP=111.0, relative_volume_10d_calc=0.5),
            _row("s9", "NYSE:BBB", 49.98, change=2.0, change_from_open=1.0, gap=1.0, VWAP=49.5, relative_volume_10d_calc=0.5),
        ])

    def test_closes_targets_and_cache(self):
        import duckdb

        from generic_utils.intraday_lab import annotate_runs, build_closes, build_lab, update_cache

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._fixture(root)
            recipe = _recipe(root)
            info = update_cache(recipe)
            self.assertEqual(info["added_runs"], 5)
            self.assertEqual(update_cache(recipe)["added_runs"], 0)   # incremental: nothing new
            con = duckdb.connect(info["cache"])
            try:
                runs = {r["run_id"]: r for r in annotate_runs(con, recipe)}
                self.assertEqual([runs[k]["phase"] for k in ("s7", "p7", "pre8", "s8", "s9")], ["open1h", "post", "pre", "morning", "morning"])
                build_closes(con)
                closes = {(s, d): c for s, d, c in con.execute("SELECT symbol, day, close FROM closes").fetchall()}
                self.assertAlmostEqual(closes[("NASDAQ:AAA", date(2026, 12, 7))], 100.0)
                self.assertAlmostEqual(closes[("NASDAQ:AAA", date(2026, 12, 8))], 110.0, places=4)   # 111.1 / 1.01
                self.assertAlmostEqual(closes[("NYSE:BBB", date(2026, 12, 8))], 49.0, places=4)      # 49.98 / 1.02
                build_lab(con, recipe)
                lab = {(r[0], r[1]): r[2:] for r in con.execute(
                    "SELECT run_id, symbol, to_open, to_close, overnight, next_day, gap, pm_chg FROM lab").fetchall()}
                to_open, to_close, overnight, next_day, gap, pm = lab[("s7", "NASDAQ:AAA")]
                self.assertIsNone(to_open)
                self.assertAlmostEqual(to_close, 100 * (100 / 98 - 1), places=4)
                self.assertAlmostEqual(overnight, 5.0)                       # Tuesday's gap
                self.assertAlmostEqual(next_day, 10.0, places=4)
                to_open, to_close, overnight, next_day, gap, pm = lab[("pre8", "NASDAQ:AAA")]
                self.assertIsNone(gap)                                       # yesterday's gap is not a premarket feature
                self.assertAlmostEqual(pm, 6.0)
                self.assertAlmostEqual(to_open, 100 * (1.05 / 1.06 - 1), places=4)
                self.assertAlmostEqual(to_close, 100 * (110 / 106 - 1), places=4)
                to_open, to_close, *_ = lab[("p7", "NASDAQ:AAA")]            # after hours +5%: next open +5% gap
                self.assertAlmostEqual(to_open, 0.0, places=4)
                self.assertAlmostEqual(to_close, 100 * (110 / 105 - 1), places=4)
            finally:
                con.close()

    def test_build_payload_live_and_book_join(self):
        from generic_utils.intraday_lab import build_intraday_lab, highlights_text

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._fixture(root)
            payload = build_intraday_lab(recipe=_recipe(root), ids=["BBB", "NASDAQ:ZZZ"])
            spec = payload["spec"]
            self.assertEqual(spec["live_run"], "s9")
            live = {r["symbol"]: r for r in payload["live"]}
            self.assertTrue(live["NYSE:BBB"]["named"])                    # bare id matched by ticker
            self.assertEqual(live["NASDAQ:ZZZ"]["note"], "not on the floor run")
            self.assertIn("to_close_up", live["NASDAQ:AAA"])
            self.assertTrue(any(r["run_id"] == "s9" for r in payload["today"]))
            self.assertIn("Intraday lab", highlights_text(payload))

    def test_stale_session_run_is_used_as_a_close(self):
        import duckdb

        from generic_utils.intraday_lab import annotate_runs, update_cache

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _day_file(root, date(2026, 12, 7), [("p7", "2026-12-07 22:00:00")], [
                _row("p7", "NASDAQ:AAA", 100.0, change=1.0), _row("p7", "NYSE:BBB", 50.0, change=1.0)])
            _day_file(root, date(2026, 12, 8), [("s8", "2026-12-08 14:40:00")], [     # 09:40 ET but still yesterday's closes
                _row("s8", "NASDAQ:AAA", 100.0, change=1.0), _row("s8", "NYSE:BBB", 50.0, change=1.0)])
            recipe = _recipe(root)
            info = update_cache(recipe)
            con = duckdb.connect(info["cache"])
            try:
                runs = {r["run_id"]: r for r in annotate_runs(con, recipe)}
            finally:
                con.close()
            self.assertTrue(runs["s8"]["stale"])
            self.assertFalse(runs["s8"]["lab"])
            self.assertEqual(runs["s8"]["cday"], date(2026, 12, 7))


if __name__ == "__main__":
    unittest.main()
