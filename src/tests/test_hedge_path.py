from __future__ import annotations

import unittest


def _rows(closes_by_name: dict[str, list[float]], atrp: float = 2.0):
    """A Rows frame from close paths (one row per session, consecutive days), no rule flags."""
    import numpy as np

    from generic_utils.hedge_path import Rows

    names = sorted(closes_by_name)
    sym, day, close = [], [], []
    for code, name in enumerate(names):
        for i, c in enumerate(closes_by_name[name]):
            sym.append(code)
            day.append(20_000 + i)
            close.append(c)
    n = len(close)
    return Rows(names=names, sym=np.asarray(sym, dtype=np.int64), day=np.asarray(day, dtype=np.int64),
                close=np.asarray(close, dtype=float), seg=np.zeros(n), atrp=np.full(n, atrp), starts={}, exits={},
                ind_of={s: "Semis" for s in names}, ai_of={s: True for s in names})


class TestExitPoints(unittest.TestCase):
    def test_levels_time_and_precedence(self):
        import numpy as np

        from generic_utils.hedge_path import exit_points, forward_paths

        # stop at +3% (1.5 x ATR 2%), cover at -4% (2 x ATR 2%)
        rows = _rows({"A": [100, 101, 104, 99, 95, 96, 96.5, 97, 97.5, 98]})
        ahead, valid = forward_paths(rows.close, rows.sym, rows.seg, 3)
        off = np.zeros(rows.n, bool)
        k, code, move = exit_points(rows.close, rows.atrp, ahead, valid, off, h=3, stop_atr=1.5, cover_atr=2.0)
        self.assertEqual((k[0], code[0]), (2, 1))           # 104 is +4%: the stop on the second close
        self.assertAlmostEqual(move[0], 4.0)
        self.assertEqual((k[2], code[2]), (1, 2))           # 104 -> 99 is -4.8%: the cover on the first close
        self.assertEqual((k[5], code[5]), (3, 4))           # 96 -> 97.5 (+1.6%): no level, the time stop on the third close
        self.assertEqual(k[8], 0)                           # the path leaves the store before any exit
        off[3] = True                                       # the rule turns off on row 3
        k, code, _ = exit_points(rows.close, rows.atrp, ahead, valid, off, h=3, stop_atr=9.0, cover_atr=9.0)
        self.assertEqual((k[1], code[1]), (2, 3))

    def test_a_path_never_crosses_a_name(self):
        import numpy as np

        from generic_utils.hedge_path import exit_points, forward_paths

        rows = _rows({"A": [100, 100], "B": [50, 50, 50, 50]})
        ahead, valid = forward_paths(rows.close, rows.sym, rows.seg, 2)
        k, _, _ = exit_points(rows.close, rows.atrp, ahead, valid, np.zeros(rows.n, bool), h=2, stop_atr=1.5, cover_atr=2.0)
        self.assertEqual(k[0], 0)   # A has one session ahead: incomplete, not B's closes
        self.assertEqual(k[2], 2)   # B's first row reaches its time stop


class TestSequential(unittest.TestCase):
    def test_one_hedge_at_a_time_per_name(self):
        import numpy as np

        from generic_utils.hedge_path import take_sequential

        start = np.array([True, True, True, True, True, True])
        k = np.array([3, 3, 3, 1, 1, 0])
        sym = np.array([0, 0, 0, 0, 1, 1])
        self.assertEqual(take_sequential(start, k, sym).tolist(), [0, 3, 4])     # row 3 reopens at row 0's exit close
        self.assertEqual(take_sequential(start, k, sym, cooldown=1).tolist(), [0, 4])


class TestOverlay(unittest.TestCase):
    def test_a_full_hedge_over_the_fall_removes_it(self):
        import numpy as np

        from generic_utils.hedge_path import name_curves

        rows = _rows({"A": [100, 110, 88, 90, 99]})
        k = np.zeros(rows.n, dtype=np.int64)
        k[1] = 2                                            # hedged from the 110 close to the 90 close
        out = name_curves(rows, np.array([1]), k, np.zeros(rows.n), coverage=1.0)
        # Unhedged: 100 -> 110 -> 88 -> 90 -> 99 (-1%, drawdown -20%). Hedged: the 110 -> 88 -> 90 steps are flat, then
        # +10% to the last close: 100 -> 110 -> 110 -> 110 -> 121 (+21%, no drawdown).
        self.assertAlmostEqual(out.maxdd_pct[0], -20.0)
        self.assertAlmostEqual(out.d_maxdd_pp[0], 20.0)
        self.assertAlmostEqual(out.d_ret_pp[0], 22.0)
        self.assertAlmostEqual(out.hedged_time_pct[0], 40.0)
        cost = np.zeros(rows.n)
        cost[1] = 1.0                                       # 1% of the hedged notional, taken on the exit row
        paid = name_curves(rows, np.array([1]), k, cost, coverage=1.0)
        self.assertLess(paid.d_ret_pp[0], out.d_ret_pp[0])


class TestLabels(unittest.TestCase):
    def test_evidence_label(self):
        from generic_utils.hedge_path import evidence_label

        ev = {"min_days": 15, "min_hedges": 30, "t_min": 2.0}
        base = {"start_days": 40, "n_hedges": 100, "net_blk_pct": 0.8, "net_t": 2.4, "net_h1_pct": 0.3, "net_h2_pct": 1.1}
        self.assertEqual(evidence_label(base, ev), "MEASURED")
        self.assertEqual(evidence_label({**base, "net_h1_pct": -0.1}, ev), "DIRECTION")
        self.assertEqual(evidence_label({**base, "net_blk_pct": -0.2, "net_t": -0.5}, ev), "NO_EDGE")
        self.assertEqual(evidence_label({**base, "start_days": 9}, ev), "FEW_HEDGES")

    def test_insurance_label(self):
        from generic_utils.hedge_path import insurance_label

        self.assertEqual(insurance_label(0.2, 3.0, 0.1), "FREE")
        self.assertEqual(insurance_label(0.2, 3.0, -0.5), "COSTS")     # the average hedge lost: not free
        self.assertEqual(insurance_label(-1.5, 3.0, -0.5), "COSTS")
        self.assertEqual(insurance_label(-1.5, -0.1, 0.0), "NO_CUT")
        self.assertIsNone(insurance_label(None, 3.0))


class TestDecision(unittest.TestCase):
    ROWS = [
        {"symbol": "X:A", "rule": "always", "rule_family": "baseline", "live_now": True, "q_evidence": "NO_EDGE", "q_net_t": -1.0,
         "q_insure_read": "COSTS", "q_dd_per_ret": 2.2, "q_d_maxdd_pp": 18.0, "q_names_hedged": 30, "q_scope": "industry: Semis"},
        {"symbol": "X:A", "rule": "trend_down", "rule_family": "trend", "live_now": False, "arm_px": 95.0, "q_evidence": "NO_EDGE",
         "q_net_t": -2.0, "q_insure_read": "COSTS", "q_dd_per_ret": 3.0, "q_d_maxdd_pp": 4.9, "q_names_hedged": 30},
        {"symbol": "X:A", "rule": "state_run", "rule_family": "swing state", "live_now": True, "q_evidence": "DIRECTION", "q_net_t": 0.4,
         "q_insure_read": "FREE", "q_d_maxdd_pp": 4.7, "q_names_hedged": 25, "n_hedges": 18, "net_usd_total": 576},
        {"symbol": "X:A", "rule": "lost_20d", "rule_family": "trend", "live_now": False, "arm_px": 120.0, "q_evidence": "NO_EDGE",
         "q_net_t": -1.0, "q_insure_read": "COSTS", "q_dd_per_ret": 9.0, "q_d_maxdd_pp": 2.0, "q_names_hedged": 30},
    ]

    def test_trade_and_insurance_are_separate_reads(self):
        from generic_utils.hedge_path import line_decision

        d = line_decision(self.ROWS, "X:A", 100.0)
        self.assertNotIn("trade_rule", d)                          # nothing MEASURED: no trade trigger
        self.assertEqual(d["trade_best_rule"], "state_run")        # the reference read
        self.assertEqual((d["insure_rule"], d["insure_read"]), ("state_run", "FREE"))   # FREE first; the baseline never
        self.assertEqual((d["arm_rule"], d["arm_px"]), ("trend_down", 95.0))  # lost_20d's arm sits above the close
        self.assertEqual(d["path_scope"], "industry: Semis")

    def test_a_measured_live_rule_is_the_trade(self):
        from generic_utils.hedge_path import line_decision

        rows = [dict(r) for r in self.ROWS]
        rows[2].update({"q_evidence": "MEASURED", "q_net_pct": 0.9, "q_net_t": 2.5, "q_net_h1_pct": 0.4, "q_net_h2_pct": 1.2})
        d = line_decision(rows, "X:A", 100.0)
        self.assertEqual((d["trade_rule"], d["trade_net_pct"], d["trade_halves"]), ("state_run", 0.9, "0.4 / 1.2"))

    def test_expensive_insurance_is_not_offered(self):
        from generic_utils.hedge_path import line_decision

        rows = [dict(r) for r in self.ROWS[:2]]
        rows[1]["q_dd_per_ret"] = 0.4                              # 0.4 drawdown points per return point
        self.assertNotIn("arm_rule", line_decision(rows, "X:A", 100.0, {"min_dd_per_ret": 1.0}))


class TestWalkForward(unittest.TestCase):
    def test_recovers_the_ratio_out_of_sample(self):
        import numpy as np

        from generic_utils.hedge_sizing import walk_forward

        rng = np.random.default_rng(1)
        proxy = rng.normal(0.0, 1.0, 240)
        line = 1.8 * proxy + rng.normal(0.0, 0.6, 240)
        months = [f"2026-{1 + i // 21:02d}" for i in range(240)]
        got = walk_forward(line, proxy, months, 5, min_windows=8)
        self.assertGreater(got["he_wf"], 0.8)                       # most of the line's squared moves removed
        self.assertLess(got["breach_pct"], 25.0)                    # about 5 when calibrated; few windows
        self.assertEqual(got["n_wf"], sum(r["wf_windows"] for r in got["rows"]))
        self.assertTrue(all(abs(r["beta_prior"] - 1.8) < 0.4 for r in got["rows"]))
        self.assertEqual(walk_forward(line[:30], proxy[:30], months[:30], 5), {})   # too short


if __name__ == "__main__":
    unittest.main()
