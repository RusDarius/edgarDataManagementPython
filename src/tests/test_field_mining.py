from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path


class TestStatistics(unittest.TestCase):
    def test_day_stats_finds_a_planted_signal_and_its_mirror(self):
        import numpy as np

        from generic_utils.field_mining import day_stats

        rng = np.random.default_rng(1)
        n = 600
        y = rng.normal(size=n)
        X = np.column_stack([y + rng.normal(scale=0.3, size=n), rng.normal(size=n), -y])
        X[:50, 0] = np.nan                               # a column with gaps is ranked on its own rows
        s = day_stats(X, y, y * 10, np.zeros(n, dtype=int), quantile=0.2, tail_pct=10.0, min_n=100)
        self.assertGreater(s["ic"][0], 0.9)
        self.assertLess(abs(s["ic"][1]), 0.15)
        self.assertAlmostEqual(s["ic"][2], -1.0, places=6)
        self.assertGreater(s["spread"][0], 0)
        self.assertLess(s["spread"][2], 0)
        self.assertEqual(int(s["n"][0]), n - 50)
        # the top quintile of the signal holds most of the big up moves
        self.assertGreater(s["top_up"][0] / s["top_n"][0], s["all_up"][0] / s["all_n"][0])

    def test_unlabelled_rows_are_dropped_before_ranking(self):
        import numpy as np

        from generic_utils.field_mining import day_stats

        n = 300
        y = np.arange(n, dtype=float)
        X = y[:, None].copy()
        y_lab = y.copy()
        y_lab[::3] = np.nan
        s = day_stats(X, y_lab, y_lab, np.zeros(n, dtype=int), quantile=0.2, tail_pct=1e9, min_n=50)
        self.assertAlmostEqual(s["ic"][0], 1.0, places=9)
        self.assertEqual(int(s["n"][0]), n - len(range(0, n, 3)))

    def test_subset_ranks_are_ranks_inside_each_columns_rows(self):
        import numpy as np

        from generic_utils.field_mining import subset_ranks

        y = np.array([5.0, 1.0, 4.0, 2.0, 3.0])
        M = np.array([[True, True], [True, False], [True, True], [False, True], [True, True]])
        r = subset_ranks(y, M)
        self.assertEqual(r[:, 0][M[:, 0]].tolist(), [4.0, 1.0, 3.0, 2.0])   # 5,1,4,3 ranked among themselves
        self.assertEqual(r[:, 1][M[:, 1]].tolist(), [4.0, 3.0, 1.0, 2.0])   # 5,4,2,3
        self.assertTrue(np.isnan(r[1, 1]) and np.isnan(r[3, 0]))

    def test_industry_neutral_ic_removes_a_pure_industry_effect(self):
        import numpy as np

        from generic_utils.field_mining import day_stats

        rng = np.random.default_rng(2)
        ind = np.repeat(np.arange(10), 60)
        level = rng.normal(size=10)[ind]                  # each industry moves together
        y = level + rng.normal(scale=0.2, size=len(ind))
        X = level[:, None] + rng.normal(scale=1e-6, size=(len(ind), 1))   # the feature only knows the industry
        s = day_stats(X, y, y, ind, quantile=0.2, tail_pct=1e9, min_n=100)
        self.assertGreater(s["ic"][0], 0.8)
        self.assertLess(abs(s["ic_ind"][0]), 0.2)

    def test_bh_qvalues(self):
        from generic_utils.field_mining import bh_qvalues

        q = bh_qvalues([0.01, 0.04, 0.03, None, 0.5])
        self.assertAlmostEqual(q[0], 0.04)               # 0.01 x 4 / 1
        self.assertAlmostEqual(q[2], 0.0533333, places=5)
        self.assertAlmostEqual(q[1], 0.0533333, places=5)  # monotone: min(0.04 x 4 / 3, the next)
        self.assertIsNone(q[3])
        self.assertAlmostEqual(q[4], 0.5)

    def test_holdout_split_purges_the_horizon_before_the_cut(self):
        from generic_utils.field_mining import holdout_split

        days = [f"d{i:02d}" for i in range(20)]
        disc, hold = holdout_split(days, 0.3, 3)
        self.assertEqual(hold, days[14:])
        self.assertEqual(disc, days[:11])                 # d11..d13 dropped: their labels reach into the holdout

    def test_status(self):
        from generic_utils.field_mining import status_of

        kw = {"q_max": 0.1, "t_hold_min": 2.0}
        self.assertEqual(status_of(0.01, 0.02, 0.03, 2.5, **kw), "CONFIRMED")
        self.assertEqual(status_of(0.01, 0.02, 0.01, 1.2, **kw), "REPLICATED")
        self.assertEqual(status_of(0.01, 0.02, -0.03, -2.5, **kw), "UNCONFIRMED")
        self.assertEqual(status_of(0.30, 0.02, 0.03, 4.0, **kw), "NOISE")
        self.assertEqual(status_of(0.01, 0.02, 0.03, 9.0, hold_indep=1.5, hold_min_indep=3, **kw), "REPLICATED")  # too few windows
        self.assertEqual(status_of(0.01, 0.02, 0.03, 2.5, hold_indep=4.0, hold_min_indep=3, **kw), "CONFIRMED")

    def test_scaling_and_changes(self):
        import numpy as np

        from generic_utils.field_mining import apply_scaling, change_matrix, scaling_for

        rng = np.random.default_rng(3)
        n = 400
        close = np.exp(rng.normal(3, 1, n))
        mcap = np.exp(rng.normal(22, 1, n))
        X = np.column_stack([close * 1.03, mcap * 0.3 * np.exp(rng.normal(0, 0.05, n)), 1.75e9 + rng.integers(0, 9e6, n),
                             rng.normal(size=n)])
        sc = scaling_for(X, close, mcap, ["sma", "revenue", "stamp", "ratio"], 0.8, [9e8, 3e9])
        self.assertEqual(sc, ["px", "mcap", "stamp", "raw"])
        Y = apply_scaling(X, close, mcap, sc)
        self.assertTrue(np.allclose(Y[:, 0], 1.03))
        self.assertTrue(np.array_equal(Y[:, 3], X[:, 3]))
        now, prev = np.array([[2.0, -1.0]]), np.array([[1.0, 2.0]])
        self.assertEqual(change_matrix(now, prev, "d").tolist(), [[1.0, -3.0]])
        p = change_matrix(now, prev, "p")
        self.assertAlmostEqual(p[0, 0], 100.0)
        self.assertTrue(np.isnan(p[0, 1]))               # a sign change has no percent

    def test_scaling_name_rules(self):
        """A level the correlation test leaves raw (a 25-year average, a signed dollar flow) is scaled by its name;
        a ratio that matches no rule stays raw. The rules come from the shipped recipe."""
        import numpy as np

        from generic_utils.field_mining import load_recipe, scaling_for

        rng = np.random.default_rng(5)
        n = 400
        close = np.exp(rng.normal(3, 1, n))
        mcap = np.exp(rng.normal(22, 1, n))
        loose = rng.normal(size=(n, 4))                   # no link to price or size: the test alone says raw
        names = ["SMA300|1M", "issuance_of_stock_net_ttm", "gross_margin_ttm", "free_cash_flow_yoy_growth_fy"]
        self.assertEqual(scaling_for(loose, close, mcap, names, 0.8, [9e8, 3e9]), ["raw"] * 4)
        rules = load_recipe()["scale_name_rules"]
        self.assertEqual(scaling_for(loose, close, mcap, names, 0.8, [9e8, 3e9], rules), ["px", "mcap", "raw", "raw"])


class TestEndToEnd(unittest.TestCase):
    def _build(self, base: Path, days: list[date], n: int = 400):
        import duckdb
        import numpy as np

        rng = np.random.default_rng(7)
        syms = [f"NASDAQ:S{i:03d}" for i in range(n)]
        ind = [f"ind{i % 8}" for i in range(n)]
        store = base / "store.duckdb"
        con = duckdb.connect(str(store))
        con.execute("CREATE TABLE features (as_of DATE, symbol VARCHAR, ind VARCHAR, sector VARCHAR, exchange VARCHAR, mcap DOUBLE, "
                    "close DOUBLE, split_seq DOUBLE, r_1m DOUBLE)")
        con.execute("CREATE TABLE labels (symbol VARCHAR, as_of DATE, fwd_7d DOUBLE, lab_7d DATE)")
        con.execute("CREATE TABLE panel (as_of DATE, symbol VARCHAR, type VARCHAR)")
        con.execute("CREATE TABLE ingest_log (as_of DATE, run_id VARCHAR)")
        root = base / "af"
        import pandas as pd

        feats, labs, pans, logs = [], [], [], []
        for d in days:
            run = f"run_{d:%Y%m%d}"
            alpha = rng.normal(size=n)
            noise = rng.normal(size=(n, 3))
            fwd = 3.0 * alpha + rng.normal(scale=3.0, size=n)
            close = np.exp(rng.normal(3, 0.5, n))
            feats.append(pd.DataFrame({"as_of": d, "symbol": syms, "ind": ind, "sector": "S", "exchange": "NASDAQ", "mcap": 5e9,
                                       "close": close, "split_seq": 0.0, "r_1m": rng.normal(size=n)}))
            labs.append(pd.DataFrame({"symbol": syms, "as_of": d, "fwd_7d": fwd, "lab_7d": d + timedelta(days=7)}))
            pans.append(pd.DataFrame({"as_of": d, "symbol": syms, "type": "stock"}))
            logs.append(pd.DataFrame({"as_of": [d], "run_id": [run]}))
            folder = root / f"{d.day:02d}_{d.month:02d}_{d.year}"
            folder.mkdir(parents=True)
            rows = pd.DataFrame({"run_id": run, "row_number": range(n), "symbol": syms, "exchange": "NASDAQ",
                                 "alpha_field": alpha.astype(str), "noise_a": noise[:, 0].astype(str), "noise_b": noise[:, 1].astype(str),
                                 "noise_c": noise[:, 2].astype(str), "postmarket_change": fwd.astype(str),   # the label itself: a leak
                                 "market_cap_basic": "5000000000", "close": close.astype(str)})
            meta = pd.DataFrame({"run_id": [run], "created_at_utc": [pd.Timestamp(f"{d} 18:00:00")],
                                 "api_request_columns_json": [json.dumps(["alpha_field"])]})
            dc = duckdb.connect(str(folder / f"tradingview_all_fields_{d.day:02d}_{d.month:02d}_{d.year}.duckdb"))
            dc.register("rows_df", rows)
            dc.register("meta_df", meta)
            dc.execute("CREATE TABLE all_fields_rows AS SELECT * FROM rows_df")
            dc.execute("CREATE TABLE run_metadata AS SELECT * FROM meta_df")
            dc.close()
        for name, frames in (("features", feats), ("labels", labs), ("panel", pans), ("ingest_log", logs)):
            con.register("tmp_df", pd.concat(frames, ignore_index=True))
            con.execute(f"INSERT INTO {name} SELECT * FROM tmp_df")
            con.unregister("tmp_df")
        con.close()
        return store, root

    def test_mine_confirms_the_planted_field_and_guards_the_leak(self):
        from generic_utils.field_mining import mine, write_field_mining

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            days, d = [], date(2026, 6, 1)
            while len(days) < 45:
                if d.weekday() < 5:
                    days.append(d)
                d += timedelta(days=1)
            store, root = self._build(base, days)
            recipe = {"floor": {"exchanges": ["NASDAQ"], "types": ["stock"], "min_market_cap_usd": 1e9}, "horizons": ["7d"],
                      "tail_pct": {"7d": 5}, "min_names": 100, "min_fill": 0.3, "min_days": 20, "quantile": 0.2,
                      "holdout_share": 0.3, "q_max": 0.1, "t_hold_min": 2.0, "hold_min_indep": 2, "recent_days": 10, "change_files": [5],
                      "scale_corr_min": 0.8, "novelty_sample_days": 4, "novelty_max": 0.6, "market_min_days": 10,
                      "exclude_regex": "(?i)^(run_id|row_number|symbol|exchange)$|^(pre|post)market_",
                      "change_exclude_regex": "(?i)^(close|market_cap)", "date_stamp_range": [9e8, 3e9],
                      "full_catalog_min_columns": 3000}
            payload = mine(catalog="focused", recipe=recipe, store=store, all_fields_root=root)
            rows = {(r["feature"], r["h"]): r for r in payload["features"]}
            alpha = rows[("alpha_field", "7d")]
            self.assertEqual(alpha["status"], "CONFIRMED")
            self.assertGreaterEqual(alpha["hold_indep"], 2)
            self.assertEqual(alpha["months_same"], alpha["months_n"])   # the planted field leads in every month
            self.assertEqual(alpha["side"], "HIGH")
            self.assertGreater(alpha["ic"], 0.5)
            self.assertGreater(alpha["lift_up_top"], 1.5)
            self.assertGreater(alpha["tilt_top"], 1.0)               # the top quintile's big moves lean up
            self.assertLess(alpha["tilt_bot"], 1.0)
            for f in ("noise_a", "noise_b", "noise_c"):
                self.assertIn(rows[(f, "7d")]["status"], ("NOISE", "UNCONFIRMED"), f)
            self.assertFalse(any(k[0].startswith("postmarket_") for k in rows))   # the session field never enters
            self.assertIn("alpha_field", [p["feature"] for p in payload["promote"]])
            self.assertTrue(any(k[0] == "alpha_field__d5" for k in rows))        # a raw score gets a difference
            out = write_field_mining(payload, base / "out")
            self.assertTrue(Path(out["highlights"]).exists())


if __name__ == "__main__":
    unittest.main()
