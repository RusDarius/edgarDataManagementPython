from __future__ import annotations

import math
import unittest


def _series(n: int = 120, seed: int = 3):
    import numpy as np

    rng = np.random.default_rng(seed)
    proxy = rng.normal(0.05, 1.0, n)
    line = 1.5 * proxy + rng.normal(0.0, 1.0, n)
    return line, proxy


class TestWindows(unittest.TestCase):
    def test_compounding_and_gaps(self):
        import numpy as np

        from generic_utils.hedge_sizing import paired_windows

        line = np.array([10.0, 10.0, np.nan, 10.0, 10.0])
        proxy = np.array([1.0, 1.0, 1.0, 1.0, 1.0])
        wl, wp = paired_windows(line, proxy, 2)
        self.assertEqual(len(wl), 2)  # windows touching the missing step are dropped
        self.assertAlmostEqual(wl[0], 21.0)  # 1.1 x 1.1 - 1
        self.assertAlmostEqual(wp[0], (1.01 ** 2 - 1) * 100)
        wl, _ = paired_windows(np.ones(10), np.ones(10), 3, overlap=False)
        self.assertEqual(len(wl), 3)  # starts 0, 3, 6


class TestRatio(unittest.TestCase):
    def test_ols_recovers_a_known_slope(self):
        from generic_utils.hedge_sizing import ols

        x = [-2.0, -1.0, 0.0, 1.0, 2.0, 3.0]
        fit = ols([2 * v + 1 for v in x], x)
        self.assertAlmostEqual(fit.beta, 2.0)
        self.assertAlmostEqual(fit.se, 0.0)
        self.assertAlmostEqual(fit.r2, 1.0)
        self.assertIsNone(ols([1, 2], [1, 2]))
        self.assertIsNone(ols([1, 2, 3], [1, 1, 1]))

    def test_shrink_sits_between_data_and_prior(self):
        from generic_utils.hedge_sizing import shrink

        b, se, w = shrink(2.0, 0.35, 1.0, 0.35)
        self.assertAlmostEqual((b, w), (1.5, 0.5))
        self.assertAlmostEqual(se, 0.35 / math.sqrt(2))
        self.assertEqual(shrink(None, None, 1.2, 0.4), (1.2, 0.4, 0.0))
        self.assertGreater(shrink(2.0, 0.01, 1.0, 0.35)[0], 1.99)  # precise data dominate

    def test_out_of_sample_he_is_one_on_an_exact_relation(self):
        import numpy as np

        from generic_utils.hedge_sizing import out_of_sample_he

        x = np.linspace(-3, 3, 20)
        self.assertAlmostEqual(out_of_sample_he(2 * x, x)["he_oos"], 1.0)
        self.assertIsNone(out_of_sample_he(x[:6], x[:6]))


class TestWindowSet(unittest.TestCase):
    def test_invariants(self):
        import numpy as np

        from generic_utils.hedge_sizing import WindowSet

        line, proxy = _series()
        ws = WindowSet(line, proxy, 5, reps=200, seed=7)
        self.assertEqual(ws.hedged(0.0)["protect"], 0.0)  # no hedge, no change
        h = ws.hedged(1.5 * 0.5)
        self.assertGreater(h["protect"], 0.0)  # a short on a positively related proxy cuts the bad case
        self.assertLess(h["protect_lo"], h["protect_hi"])
        # The same seed gives the same band.
        self.assertEqual(WindowSet(line, proxy, 5, reps=200, seed=7).hedged(0.75)["protect_lo"], h["protect_lo"])
        # A full same-name hedge leaves only the cost on every window.
        same = WindowSet(line, line, 5, reps=0)
        full = same.hedged(1.0, cost_pct=0.4)
        self.assertAlmostEqual(full["q05_hedged"], -0.4, places=9)
        self.assertAlmostEqual(full["worst_hedged"], -0.4, places=9)
        self.assertTrue(np.isfinite(full["drag"]))

    def test_band_covers_the_point_estimate_across_samples(self):
        import numpy as np

        from generic_utils.hedge_sizing import WindowSet

        inside = 0
        for seed in range(10):
            rng = np.random.default_rng(seed)
            proxy = rng.normal(0.05, 1.0, 168)
            line = 1.5 * proxy + rng.normal(0.0, 1.0, 168)
            h = WindowSet(line, proxy, 5, reps=300, seed=7).hedged(0.75)
            inside += h["protect_lo"] <= h["protect"] <= h["protect_hi"]
        self.assertGreaterEqual(inside, 9)  # a 90% band; one short sample can sit outside its own band

    def test_put_payoff_and_scale(self):
        import numpy as np

        from generic_utils.hedge_sizing import WindowSet, hedge_payoff_pct

        self.assertEqual(list(hedge_payoff_pct(np.array([-10.0, -2.0, 5.0]), 3.0)), [7.0, 0.0, 0.0])
        self.assertEqual(list(hedge_payoff_pct(np.array([-10.0, 5.0]))), [10.0, -5.0])
        line, proxy = _series()
        ws = WindowSet(line, proxy, 5, reps=0)
        # An instrument that moves twice the proxy at half the notional is the same hedge.
        self.assertAlmostEqual(ws.hedged(0.5, scale=2.0)["q05_hedged"], ws.hedged(1.0)["q05_hedged"])

    def test_solve_coverage(self):
        from generic_utils.hedge_sizing import WindowSet

        line, proxy = _series()
        ws = WindowSet(line, proxy, 5, reps=0)
        q05 = ws.unhedged()["q05"]
        self.assertEqual(ws.solve_coverage(1.5, q05 - 1.0), 0.0)  # already met unhedged
        same = WindowSet(line, line, 5, reps=0)
        c = same.solve_coverage(1.0, q05 / 2.0)
        self.assertIsNotNone(c)
        self.assertGreaterEqual(same.hedged(c)["q05_hedged"], q05 / 2.0)
        self.assertIsNone(ws.solve_coverage(1.5, 5.0))  # a positive q05 is out of reach


class TestAdverseMove(unittest.TestCase):
    def test_stop_caps_the_move_unless_the_move_is_smaller(self):
        from generic_utils.hedge_sizing import adverse_move_pct

        self.assertAlmostEqual(adverse_move_pct(20.0, 2.0, 5, z=2.326, tail_mult=1.25, stop_pct=9.0, gap_q99_pct=4.0), 13.0)
        self.assertAlmostEqual(adverse_move_pct(6.0, 1.0, 5, z=2.326, tail_mult=1.0, stop_pct=9.0, gap_q99_pct=4.0),
                               max(6.0, 2.326 * math.sqrt(5)))
        self.assertAlmostEqual(adverse_move_pct(None, 1.0, 4, z=2.0, tail_mult=1.0), 4.0)


class TestBookHelpers(unittest.TestCase):
    def test_capped_weights(self):
        import numpy as np

        from generic_utils.hedge_book import capped_weights

        w = capped_weights(np.array([70.0, 10.0, 10.0, 5.0, 5.0]), 0.3)
        self.assertAlmostEqual(w.sum(), 1.0)
        self.assertLessEqual(w.max(), 0.3 + 1e-9)
        self.assertAlmostEqual(w[1] / w[3], 2.0)  # the excess goes pro rata
        self.assertAlmostEqual(capped_weights(np.array([1.0, 3.0]), None)[1], 0.75)

    def test_tracking_drops_split_windows_and_shrinks(self):
        from datetime import date, timedelta

        import numpy as np

        from generic_utils.hedge_book import _split_dates, _tracking

        days = [date(2026, 9, 1) + timedelta(days=i) for i in range(41)]
        steps = np.array([1.0 if i % 2 else -0.8 for i in range(40)])
        level, etf = 100.0, {}
        for i, d in enumerate(days):
            etf[d] = level
            if i < 40:
                level *= 1 + 0.9 * steps[i] / 100.0
        split_day = days[22]
        etf = {d: (v / 3.0 if d >= split_day else v) for d, v in etf.items()}
        self.assertEqual(_split_dates(etf), [split_day])
        nxt = {days[i]: days[i + 1] for i in range(40)}
        got = _tracking(days[:40], nxt, steps, etf, h=5, prior_se=0.1)
        self.assertEqual(got["etf_splits"], split_day.isoformat())
        self.assertEqual(got["track_n"], 7)  # 8 windows, one across the split
        self.assertGreater(got["track_corr"], 0.99)
        self.assertTrue(0.9 <= got["track_scale"] <= 1.0)


if __name__ == "__main__":
    unittest.main()
