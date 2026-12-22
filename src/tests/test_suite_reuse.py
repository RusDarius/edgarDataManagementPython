import unittest


class SuiteReuseTests(unittest.TestCase):
    def _store(self, path, days):
        import duckdb

        con = duckdb.connect(str(path))
        con.execute("CREATE TABLE ingest_log (as_of DATE, run_id VARCHAR)")
        con.executemany("INSERT INTO ingest_log VALUES (?, ?)", days)
        con.execute("CREATE TABLE derived_meta (recipe_key VARCHAR, built_at TIMESTAMP)")
        con.execute("INSERT INTO derived_meta VALUES ('k1', now())")
        con.close()

    def test_key_ignores_the_newest_day_and_reuse_copies(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        import duckdb

        from generic_utils import suite_reuse

        with TemporaryDirectory() as tmp:
            store = Path(tmp) / "store.duckdb"
            self._store(store, [("2026-12-16", "a"), ("2026-12-17", "b"), ("2026-12-18", "c_morning")])
            key1, basis = suite_reuse.history_key(store, {"lab": 1})
            self.assertEqual((basis["store"]["completed_days"], basis["newest_day"]), (2, "2026-12-18"))
            con = duckdb.connect(str(store))
            con.execute("UPDATE ingest_log SET run_id = 'c_noon' WHERE as_of = '2026-12-18'")  # an intraday scan replaces today
            con.close()
            self.assertEqual(suite_reuse.history_key(store, {"lab": 1})[0], key1)
            self.assertNotEqual(suite_reuse.history_key(store, {"lab": 2})[0], key1)  # recipe / code parts count
            runs = Path(tmp) / "runs"
            first = runs / "briefing_pack_20261218_1303_utc_x" / "signal_lab"
            first.mkdir(parents=True)
            (first / "factor_summary.csv").write_text("a,b\n1,2\n", encoding="utf-8")
            suite_reuse.write_key(first, key1, basis)
            second = runs / "briefing_pack_20261218_1451_utc_y" / "signal_lab"
            found = suite_reuse.find_reusable(second, key1)
            self.assertEqual(found, first.resolve())
            out = suite_reuse.copy_reused(found, second, key1, basis)
            self.assertEqual(out["items"], 1)
            self.assertTrue((second / "factor_summary.csv").exists())
            self.assertIsNone(suite_reuse.find_reusable(runs / "briefing_pack_20261218_1600_utc_z" / "signal_lab", "other"))
            # a copy is never the source of another copy (the chain always points at a full run)
            third = runs / "briefing_pack_20261218_1700_utc_w" / "signal_lab"
            self.assertEqual(suite_reuse.find_reusable(third, key1), first.resolve())
            con = duckdb.connect(str(store))
            con.execute("INSERT INTO ingest_log VALUES ('2026-12-19', 'd')")  # a new day: yesterday completes, the key moves
            con.close()
            self.assertNotEqual(suite_reuse.history_key(store, {"lab": 1})[0], key1)


if __name__ == "__main__":
    unittest.main()
