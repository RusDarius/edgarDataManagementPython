import unittest


def _store(path, days=75, names=60, seed=7):
    """A small store: low ``sloan`` adds +4% to the 28-day return (a stock effect); industry A adds +5% to every
    member (an industry effect)."""
    from datetime import date, timedelta

    import duckdb
    import numpy as np

    rng = np.random.default_rng(seed)
    con = duckdb.connect(str(path))
    con.execute("CREATE TABLE features (as_of DATE, symbol VARCHAR, ind VARCHAR, sector VARCHAR, exchange VARCHAR, mcap DOUBLE, "
                "close DOUBLE, split_seq INT, sloan DOUBLE, r_1m DOUBLE)")
    con.execute("CREATE TABLE panel (as_of DATE, symbol VARCHAR, type VARCHAR, mcap DOUBLE, eps_ttm DOUBLE, eps_last_q DOUBLE, "
                "avgvol30 DOUBLE, float_pct DOUBLE)")
    con.execute("CREATE TABLE labels (as_of DATE, symbol VARCHAR, fwd_28d DOUBLE)")
    sloan = rng.normal(0, 10, names)
    feats, panel, labels = [], [], []
    for d in range(days):
        day = date(2026, 1, 1) + timedelta(days=d)
        for i in range(names):
            sym = f"NYSE:N{i:02d}"
            ind = "A" if i < 12 else ("B" if i < 36 else "C")
            mcap = 1e9 * (1 + i)
            s = sloan[i] + rng.normal(0, 1)
            feats.append((day, sym, ind, ind, "NYSE", mcap, 10.0, 0, s, rng.normal(0, 5)))
            panel.append((day, sym, "stock", mcap, 1.0, 0.3, 1e6, 90.0))
            fwd = rng.normal(0, 6) + (4.0 if sloan[i] < np.quantile(sloan, 0.2) else 0.0) + (5.0 if ind == "A" else 0.0)
            labels.append((day, sym, fwd))
    import pandas as pd

    for table, rows in (("features", feats), ("panel", panel), ("labels", labels)):
        cols = [r[0] for r in con.execute(f"DESCRIBE {table}").fetchall()]
        con.register("rows_df", pd.DataFrame(rows, columns=cols))
        con.execute(f"INSERT INTO {table} SELECT * FROM rows_df")
        con.unregister("rows_df")
    con.close()


class TestBasketLab(unittest.TestCase):
    def test_named_mined_sector_flag_walk_forward_and_live(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from generic_utils.basket_lab import load_recipe, run, write_basket_lab

        with TemporaryDirectory() as tmp:
            store = Path(tmp) / "store.duckdb"
            _store(store)
            recipe = load_recipe()
            recipe.update({"outside_flow": False, "horizons": ["28d"], "step_files": 1, "min_names": 5, "beam_pairs": 20,
                           "store_floor": {"exchanges": ["NYSE"], "types": ["stock"], "min_market_cap_usd": 0},
                           "named": {"low_accruals": {"family": "test", "where": "sloan_pr <= 0.2"},
                                     "needs_outside": {"family": "test", "where": "ins_buyers_30 >= 1"}},
                           "quintile_exclude": [], "wf_min_known_days": 10, "hurdle_ann_pct": 15})
            payload = run(recipe, store=store, outside_store=Path(tmp) / "none.duckdb", printer=lambda *_: None)
            out = write_basket_lab(payload, Path(tmp) / "out")
            self.assertTrue(Path(out["highlights"]).exists())
        named = {r["basket"]: r for r in payload["named"]}
        self.assertEqual(set(named), {"low_accruals"})
        self.assertEqual(payload["meta"]["named_dropped"], ["needs_outside"])  # its column is not in this frame
        self.assertGreater(named["low_accruals"]["mean_ex"], 2.0)
        self.assertGreater(named["low_accruals"]["mean_ex_ind"], 2.0)
        mined = {r["legs"]: r for r in payload["mined"]}
        lo = mined["sloan:lo"]
        self.assertEqual(lo["high"], "LONG")
        self.assertFalse(lo["sector_bet"])
        sector = mined["sector:A"]
        self.assertGreater(sector["mean_ex"], 3.0)
        self.assertTrue(sector["sector_bet"])  # the industry, not the stock, carried it
        self.assertIsNone(sector["high"])
        wf = [r for r in payload["walkforward"] if r.get("picked")]
        self.assertTrue(wf)
        self.assertTrue(any("sloan:lo" in r["baskets"] for r in wf if r["side"] == "LONG"))
        for r in wf:  # a month whose labels have not resolved has no hit either (not a hit of 0)
            self.assertEqual(r["oos_mean_ex"] is None, r["oos_hit"] is None)
        live = [r for r in payload["live"] if r["basket"] == "low_accruals"]
        self.assertTrue(live and all(r["as_of"] == "2026-03-16" for r in live))
        self.assertEqual(live[0]["rank_mcap"], 1)


if __name__ == "__main__":
    unittest.main()
