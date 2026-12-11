from __future__ import annotations

import unittest
from datetime import date


class TestPrintScorecard(unittest.TestCase):
    def test_season_counts_window_excludes_the_day(self):
        from generic_utils.print_scorecard import season_counts

        days = [date(2026, 11, 1)] * 3 + [date(2026, 11, 10)] * 2 + [date(2026, 11, 20)]
        out = season_counts(days, [date(2026, 11, 10), date(2026, 11, 15), date(2026, 11, 30)], 14)
        self.assertEqual(out[date(2026, 11, 10)], 3)   # 1 Nov in [27 Oct, 9 Nov]; the day itself is out
        self.assertEqual(out[date(2026, 11, 15)], 5)   # 1 Nov and 10 Nov
        self.assertEqual(out[date(2026, 11, 30)], 1)   # 16 Nov..29 Nov holds 20 Nov only
        out2 = season_counts(days, [date(2026, 11, 24)], 14)
        self.assertEqual(out2[date(2026, 11, 24)], 3)  # 10 Nov (x2) and 20 Nov

    def test_season_state_and_terciles(self):
        from generic_utils.print_scorecard import season_state, tercile, tercile_edges

        labels = ["off", "shoulder", "peak"]
        self.assertEqual(season_state(105, [150, 600], labels), "off")
        self.assertEqual(season_state(150, [150, 600], labels), "shoulder")
        self.assertEqual(season_state(900, [150, 600], labels), "peak")
        self.assertIsNone(season_state(None, [150, 600], labels))
        edges = tercile_edges([float(i) for i in range(9)])
        self.assertEqual(edges, [3.0, 6.0])
        self.assertEqual([tercile(x, edges) for x in (0, 3, 5.9, 6, 100)], ["T1", "T2", "T2", "T3", "T3"])
        self.assertIsNone(tercile(None, edges))

    def test_cell_stats_beats_tails_and_halves(self):
        from generic_utils.print_scorecard import cell_stats

        rows = []
        for i in range(20):
            day = f"2026-11-{1 + i // 4:02d}"
            beat = i % 2 == 0
            rows.append({"react_on": day, "react_fx": (-12.0 if i == 0 else (2.0 if beat else -1.0)) + (1.0 if i >= 10 else 0.0),
                         "hold_fx_7d": 1.0, "hold_fx_28d": None, "eps_surprise": 5.0 if beat else -2.0})
        out = cell_stats(rows, [("react_fx", "rx"), ("hold_fx_7d", "h7"), ("hold_fx_28d", "h28")], tail=10)
        self.assertEqual((out["n"], out["n_dates"], out["n_beat"], out["n_miss"]), (20, 5, 10, 10))
        self.assertAlmostEqual(out["p_dn"], 0.05, places=3)
        self.assertEqual(out["p_up"], 0.0)
        self.assertAlmostEqual(out["beat_sold"], 0.1, places=3)
        self.assertEqual(out["h28_n"], 0)
        self.assertIsNone(out["h28_mean"])
        self.assertLess(out["rx_h1"], out["rx_h2"])

    def test_pick_context_most_specific_with_depth(self):
        from generic_utils.print_scorecard import pick_context

        pick = {"min_n": 30, "min_dates": 8, "order": [["season", "bar", "run"], ["season", "bar"], ["season"]]}
        cells = {("season+bar+run", "season:off & bar:T3 & run:T1"): {"cell": "a", "n": 12, "n_dates": 9},
                 ("season+bar", "season:off & bar:T3"): {"cell": "b", "n": 175, "n_dates": 38},
                 ("season", "season:off"): {"cell": "c", "n": 988, "n_dates": 89}}
        cell, depth = pick_context({"season": "off", "bar": "T3", "run": "T1"}, cells, pick)
        self.assertEqual((cell["cell"], depth), ("b", 1))
        cell, depth = pick_context({"season": "off", "bar": None, "run": "T1"}, cells, pick)
        self.assertEqual((cell["cell"], depth), ("c", 2))

    def test_group_of(self):
        from generic_utils.print_scorecard import group_of

        groups = {"map": {"software": ["Packaged Software"]}, "other": "other"}
        self.assertEqual(group_of("Packaged Software", groups), "software")
        self.assertEqual(group_of("Semiconductors", groups), "other")


if __name__ == "__main__":
    unittest.main()
