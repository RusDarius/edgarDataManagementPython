from __future__ import annotations

import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path


def _recipe() -> dict:
    return {
        "floor": {"mcap_min": 1e9, "exchanges": ["NASDAQ"]},
        "cluster": {"themes": [], "ids": ["AAA"]},
        "window_files": 60,
        "min_files": 5,
        "short_window_files": 20,
        "horizons_days": [7, 28],
        "clip_pct": [-90, 300],
        "tail_pct": 20,
        "estimates_field": "eps_rev_3m",
        "depth_edges": [-40, -20],
        "depth_labels": ["40+", "20-40", "0-20"],
        "min_cell_rows": 1,
        "min_plan_rows": 1,
        "cash_rate_pct": 0.0,
        "plans": {"entry_pct": 20, "gap_files": 40, "rungs_pct": [20, 30, 40], "knife_pct": 40, "confirm_files": 5,
                  "confirm_max_dd_pct": 25, "confirm_within_files": 30},
        "rebuy": {"loser_pct": [8], "bounce_dd_pct": 20, "bounce_pct": [12], "rebuy_pct": [10], "gap_files": 20},
        "live": {"rungs_pct": [20, 40], "rebuy_horizon_days": 28},
        "joins": [],
    }


def _close_aaa(k: int) -> float:
    """100 for 10 files, down to 50 by file 50, back to 70 by file 70."""
    if k < 10:
        return 100.0
    if k <= 50:
        return 100.0 - 50.0 * (k - 10) / 40
    return 50.0 + 20.0 * (k - 50) / 20 if k <= 70 else 70.0


def _store(root: Path, n_days: int = 80) -> Path:
    import duckdb

    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(n_days)]
    path = root / "store.duckdb"
    con = duckdb.connect(str(path))
    con.execute("""CREATE TABLE features (as_of DATE, symbol VARCHAR, ind VARCHAR, exchange VARCHAR, mcap DOUBLE, close DOUBLE,
                   split_seq INTEGER, r_1m DOUBLE, eps_rev_3m DOUBLE)""")
    con.execute("CREATE TABLE labels (symbol VARCHAR, as_of DATE, fwd_7d DOUBLE, fwd_28d DOUBLE)")
    for k, d in enumerate(days):
        for sym in ("NASDAQ:AAA", "NASDAQ:BBB", "NASDAQ:CCC"):
            close = _close_aaa(k) if sym == "NASDAQ:AAA" else 100.0
            con.execute("INSERT INTO features VALUES (?, ?, 'Other', 'NASDAQ', 5e9, ?, 0, 1.0, 2.0)", [d, sym, close])
    # labels from the closes (first file >= h days later, the store's definition)
    con.execute("""INSERT INTO labels SELECT a.symbol, a.as_of,
                     (SELECT (b.close / a.close - 1) * 100 FROM features b WHERE b.symbol = a.symbol AND b.as_of >= a.as_of + 7 ORDER BY b.as_of LIMIT 1),
                     (SELECT (b.close / a.close - 1) * 100 FROM features b WHERE b.symbol = a.symbol AND b.as_of >= a.as_of + 28 ORDER BY b.as_of LIMIT 1)
                   FROM features a""")
    con.close()
    return path


class TestDipLabHelpers(unittest.TestCase):
    def test_depth_buckets(self):
        from generic_utils.dip_lab import depth_bucket, depth_labels

        names = depth_labels([-40, -20], ["40+", "20-40", "0-20"])
        self.assertEqual(depth_bucket(-45.0, [-40, -20], names), "40+")
        self.assertEqual(depth_bucket(-40.0, [-40, -20], names), "20-40")  # an edge belongs to the shallower bucket
        self.assertEqual(depth_bucket(-5.0, [-40, -20], names), "0-20")
        self.assertIsNone(depth_bucket(None, [-40, -20], names))
        self.assertEqual(depth_labels([-40, -20]), ["min..-40", "-40..-20", "-20..0"])

    def test_ladder_return_equal_dollars(self):
        import numpy as np

        from generic_utils.dip_lab import ladder_return

        path = np.array([97.0, 92.0, 85.0, 95.0])
        dep, com, n = ladder_return(path, 95.0, [100.0, 90.0, 80.0], cash=0.0)
        self.assertEqual(n, 2)  # 100 at the trigger, 90 on the path, 80 never printed
        self.assertAlmostEqual(dep, (95.0 * (1 / 100 + 1 / 90) / 2 - 1) * 100, places=6)
        self.assertAlmostEqual(com, ((0.95 - 1) + (95 / 90 - 1)) / 3 * 100, places=6)

    def test_first_crossings_respects_the_gap(self):
        from generic_utils.dip_lab import first_crossings

        mask = [False, True, True, False, True, False, False, True]
        self.assertEqual(first_crossings(range(8), mask, 2), [1, 4, 7])
        self.assertEqual(first_crossings(range(8), mask, 3), [1, 7])


class TestDipLab(unittest.TestCase):
    def test_build_on_a_synthetic_store(self):
        from generic_utils.dip_lab import build_dip_lab, write_dip_lab

        with tempfile.TemporaryDirectory() as tmp:
            store = _store(Path(tmp))
            payload = build_dip_lab(None, recipe=_recipe(), store=store, ids=["AAA"])
            names = {r["symbol"]: r for r in payload["names"]}
            a = names["NASDAQ:AAA"]
            self.assertEqual(a["cluster"], "ai")
            self.assertTrue(a["named"])
            self.assertAlmostEqual(a["hi60"], 87.5)  # the 60-file window at file 79 starts at file 20 (close 87.5), past the old 100s
            self.assertAlmostEqual(a["rung_20_px"], 70.0)
            self.assertAlmostEqual(a["rung_40_px"], 52.5)
            self.assertAlmostEqual(a["dd60"], (70.0 / 87.5 - 1) * 100, places=2)
            self.assertEqual(names["NASDAQ:BBB"]["cluster"], "other")
            self.assertAlmostEqual(names["NASDAQ:BBB"]["dd60"], 0.0)

            plans = {(p["plan"], p["cluster"], p["est"], p["h"]): p for p in payload["plans"]}
            single = plans[("single", "ai", "all", 28)]
            self.assertEqual(single["n"], 1)
            # trigger = the first close more than 20% under the 60-file high (100): file 27 (80 / 100 - 1 rounds to -19.99999 at
            # file 26), 28 days later = file 55
            self.assertAlmostEqual(single["mean"], (_close_aaa(55) / _close_aaa(27) - 1) * 100, places=1)
            self.assertIn(("ladder_deployed", "ai", "all", 28), plans)
            self.assertIn(("knife", "ai", "all", 28), plans)

            cells = {(c["cluster"], c["est"], c["depth"]): c for c in payload["cells"]}
            self.assertIn(("ai", "up", "40+"), cells)
            self.assertIn(("other", "all", "0-20"), cells)
            self.assertAlmostEqual(cells[("other", "all", "0-20")]["fwd_28"], 0.0)

            reb = [r for r in payload["rebuy"] if r["trigger"] == "loser" and r["cluster"] == "ai" and r["est"] == "all" and r["h"] == 28]
            self.assertEqual(len(reb), 1)
            self.assertEqual(reb[0]["fill_10"], 100.0)  # the fall carried on past the 10% rebuy
            self.assertGreater(reb[0]["rebuy_10"], 0.0)

            out = write_dip_lab(payload, Path(tmp) / "out")
            self.assertTrue(Path(out["duckdb"]).exists())
            text = Path(out["highlights"]).read_text(encoding="utf-8")
            self.assertIn("dip lab", text)
            self.assertIn("NASDAQ:AAA", text)


class TestDipLabDayState(unittest.TestCase):
    CLASSES = [{"key": "mkt_down", "mkt_max": -1.0}, {"key": "ai_rotation", "ai_max": -2.0, "other_min": -0.6},
               {"key": "ai_down", "ai_max": -2.0}, {"key": "other_day"}]

    def test_day_class_bounds(self):
        from generic_utils.dip_lab import day_class

        self.assertEqual(day_class(-1.2, -3.0, -1.0, self.CLASSES), "mkt_down")
        self.assertEqual(day_class(-0.1, -2.5, 0.0, self.CLASSES), "ai_rotation")
        self.assertEqual(day_class(-0.5, -2.5, -0.9, self.CLASSES), "ai_down")
        self.assertEqual(day_class(0.3, float("nan"), 0.2, self.CLASSES), "other_day")
        self.assertIsNone(day_class(0.3, 0.1, 0.2, self.CLASSES[:3]))

    def test_day_state_on_a_synthetic_store(self):
        import duckdb

        from generic_utils.dip_lab import build_dip_lab, highlight_lines

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "store.duckdb"
            con = duckdb.connect(str(path))
            con.execute("""CREATE TABLE features (as_of DATE, symbol VARCHAR, ind VARCHAR, exchange VARCHAR, mcap DOUBLE, close DOUBLE,
                           split_seq INTEGER, r_1m DOUBLE, eps_rev_3m DOUBLE, r_1d DOUBLE, relvol DOUBLE)""")
            con.execute("CREATE TABLE labels (symbol VARCHAR, as_of DATE, fwd_7d DOUBLE, fwd_28d DOUBLE)")
            days = [date(2026, 1, 1) + timedelta(days=i) for i in range(60)]
            moves = {"NASDAQ:AI1": -3.0, "NASDAQ:AI2": -5.0, "NASDAQ:AI3": -7.0, "NASDAQ:OT1": 0.5, "NASDAQ:OT2": 0.0, "NASDAQ:OT3": -0.2,
                     "NASDAQ:OT4": 0.3, "NASDAQ:OT5": 0.1, "NASDAQ:OT6": 0.2}  # the floor median stays at 0.0: not a market down day
            for k, d in enumerate(days):
                rot = k % 10 == 0 or k == len(days) - 1
                for sym, mv in moves.items():
                    r1 = mv if rot else 0.1
                    con.execute("INSERT INTO features VALUES (?, ?, 'Other', 'NASDAQ', 5e9, 100.0, 0, 1.0, 2.0, ?, ?)",
                                [d, sym, r1, 3.0 if sym == "NASDAQ:AI3" else 1.0])
                    fx7 = 4.0 if (rot and sym == "NASDAQ:AI3") else 0.0
                    con.execute("INSERT INTO labels VALUES (?, ?, ?, 0.0)", [sym, d, fx7])
            con.close()
            recipe = _recipe()
            recipe["cluster"] = {"themes": [], "ids": ["AI1", "AI2", "AI3"]}
            recipe["day_state"] = {"move_field": "r_1d", "volume_field": "relvol", "move_bins": 3, "volume_bins": 3,
                                   "horizons_days": [7, 28], "min_days": 2, "classes": self.CLASSES}
            payload = build_dip_lab(None, recipe=recipe, store=path, ids=["AI3", "OT1"])
            states = [s for s in payload["day_states"] if s["day_class"] == "ai_rotation"]
            self.assertEqual(len(states), 7)
            cells = {(c["day_class"], c["cluster"], c["move_bin"], c["vol_bin"]): c for c in payload["day_cells"]}
            fell_most = cells[("ai_rotation", "ai", "1/3", "all")]
            self.assertEqual(fell_most["n_days"], 7)
            self.assertGreater(fell_most["fx_7"], 2.0)  # AI3 (+4 vs a 0 median) is the only name in the bin that fell most
            names = {r["symbol"]: r for r in payload["names"]}
            self.assertEqual(names["NASDAQ:AI3"]["day_class"], "ai_rotation")
            self.assertEqual(names["NASDAQ:AI3"]["day_move_bin"], "1/3")
            self.assertEqual(names["NASDAQ:AI1"]["day_move_bin"], "3/3")
            self.assertEqual(payload["spec"]["day_state"]["live"]["class"], "ai_rotation")
            text = "\n".join(highlight_lines(payload))
            self.assertIn("day state", text)
            self.assertIn("ai_rotation", text)

if __name__ == "__main__":
    unittest.main()
