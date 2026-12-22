from __future__ import annotations

import math
import unittest


def _paths(h_max: int = 25):
    import numpy as np

    from generic_utils.ticket_odds import build_paths

    days = 30
    sym, day, close, seg, start = [], [], [], [], []
    for code, step in enumerate((0.01, -0.01, 0.0)):  # A rises 1% a day (log), B falls, C flat
        for d in range(days):
            sym.append(code)
            day.append(d)
            close.append(100.0 * math.exp(step * d))
            seg.append(0)
            start.append(d == 0)
    sig = np.full(len(sym), 0.01)
    return build_paths(sym, day, close, seg, sig, start, h_max=h_max)


def _x(level: float, sign: int = 1, mark: float = 100.0, sig: float = 0.01) -> float:
    return sign * math.log(level / mark) / sig


class TicketOddsTests(unittest.TestCase):
    def test_mark_long_win_loss_open(self) -> None:
        from generic_utils.ticket_odds import evaluate

        out = evaluate(_paths(), x_fill=0.0, x_target=_x(105), x_kill=_x(95), sig_t=0.01, sign=1, h=20, tol=0)
        self.assertEqual(list(out["state"]), [2, 3, 4])
        self.assertAlmostEqual(out["profit"][0], (math.exp(0.05) - 1) * 100, places=3)
        self.assertEqual(out["days"][0], 5)
        self.assertAlmostEqual(out["profit"][1], (math.exp(-0.06) - 1) * 100, places=3)
        self.assertTrue(math.isnan(out["days"][2]))

    def test_limit_long_run_fill_and_nofill(self) -> None:
        from generic_utils.ticket_odds import evaluate

        out = evaluate(_paths(), x_fill=_x(98), x_target=_x(105), x_kill=_x(95), sig_t=0.01, sign=1, h=20, tol=0)
        self.assertEqual(list(out["state"]), [1, 3, 0])  # A ran to the target unfilled, B filled then killed, C never filled
        self.assertAlmostEqual(out["profit"][1], (math.exp(-0.06 - math.log(0.98)) - 1) * 100, places=3)
        self.assertTrue(math.isnan(out["profit"][2]))

    def test_short_wins_on_the_faller(self) -> None:
        from generic_utils.ticket_odds import evaluate

        out = evaluate(_paths(), x_fill=0.0, x_target=_x(95, -1), x_kill=_x(105, -1), sig_t=0.01, sign=-1, h=20, tol=0)
        self.assertEqual(list(out["state"]), [3, 2, 4])
        self.assertAlmostEqual(out["profit"][1], (1 - math.exp(-0.06)) * 100, places=3)

    def test_incomplete_window_is_not_read(self) -> None:
        from generic_utils.ticket_odds import evaluate

        out = evaluate(_paths(h_max=40), x_fill=0.0, x_target=_x(105), x_kill=_x(95), sig_t=0.01, sign=1, h=40, tol=0)
        self.assertEqual(list(out["state"]), [-1, -1, -1])

    def test_summary_dollars(self) -> None:
        import numpy as np

        from generic_utils.ticket_odds import evaluate, summarize

        p = _paths()
        out = evaluate(p, x_fill=0.0, x_target=_x(105), x_kill=_x(95), sig_t=0.01, sign=1, h=20, tol=0)
        rec = summarize(out, np.ones(3, dtype=bool), p, size=5000.0, cash_pct=0.26, mark_order=True)
        self.assertEqual(rec["n"], 3)
        self.assertEqual(rec["p_win"], 33.3)
        self.assertEqual(rec["p_fill"], 100.0)
        self.assertEqual(rec["win_usd"], round(rec["win_pct"] * 50))
        self.assertEqual(rec["missed_usd"], round(0.333 * rec["win_usd"]))
        self.assertEqual(rec["ev_cash_usd"], round(rec["ev_cash_pct"] * 50))


if __name__ == "__main__":
    unittest.main()


class TicketOddsFastReadTests(unittest.TestCase):
    def test_fast_read_matches_mask_read(self) -> None:
        """Random walks with symbol, split and calendar gaps: the cached first-hit read equals the mask read."""
        import numpy as np

        from generic_utils.ticket_odds import _evaluate_masks, build_paths, evaluate, summarize

        rng = np.random.default_rng(7)
        sym, day, close, seg, start = [], [], [], [], []
        for code in range(40):
            d, px, sg = 0, 100.0, 0
            for i in range(int(rng.integers(20, 90))):
                d += int(rng.choice([1, 1, 1, 3, 9]))  # weekends and the odd data gap
                if rng.random() < 0.01:
                    sg += 1  # a split starts a new segment
                px *= math.exp(rng.normal(0.0, 0.03))
                sym.append(code)
                day.append(d)
                close.append(px)
                seg.append(sg)
                start.append(rng.random() < 0.5)
        sig = rng.uniform(0.01, 0.06, len(sym))
        paths = build_paths(sym, day, close, seg, sig, start, h_max=40)
        cases = 0
        for _ in range(120):
            sign = int(rng.choice([1, -1]))
            sig_t = float(rng.uniform(0.01, 0.05))
            x_fill = float(rng.choice([0.0, 0.5, -rng.uniform(0.1, 1.5)]))
            x_target = max(x_fill, 0.0) + float(rng.uniform(0.2, 3.0))
            x_kill = min(x_fill, 0.0) - float(rng.uniform(0.2, 3.0))
            for h in (10, 25, 40):
                kw = dict(x_fill=x_fill, x_target=x_target, x_kill=x_kill, sig_t=sig_t, sign=sign, h=h, tol=2)
                fast, ref = evaluate(paths, **kw), _evaluate_masks(paths, **kw)
                np.testing.assert_array_equal(fast["state"], ref["state"])
                np.testing.assert_allclose(fast["profit"], ref["profit"], equal_nan=True)
                np.testing.assert_allclose(fast["days"], ref["days"], equal_nan=True)
                mask = paths["sig"] >= sig_t
                a = summarize(fast, mask, paths, size=5000, cash_pct=0.5, mark_order=x_fill >= 0)
                b = summarize(ref, mask, paths, size=5000, cash_pct=0.5, mark_order=x_fill >= 0)
                self.assertEqual(a, b)
                cases += 1
        self.assertEqual(cases, 360)
        self.assertIsNotNone(paths["_cache"][("window", 25)])

    def test_last_day_of_run_vectorised(self) -> None:
        import numpy as np

        from generic_utils.ticket_odds import build_paths

        paths = build_paths([0, 0, 0, 1, 1], [1, 2, 5, 1, 3], [1, 1, 1, 1, 1], [0, 0, 1, 0, 0], np.full(5, 0.01),
                            [True] * 5, h_max=10)
        self.assertEqual(list(paths["seen"]), [1, 0, 0, 2, 0])
