from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path


class StoragePruneRunnerTests(unittest.TestCase):
    def setUp(self):
        from datetime import datetime

        from tests.test_all_fields_prune_runs import RUNS, _make_day
        from tests.test_flow_runs_prune import _edge

        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name)
        self.data_dir = base / "af"
        self.data_dir.mkdir()
        self.db = _make_day(self.data_dir, "18_11_2026", RUNS)
        _make_day(self.data_dir, "17_10_2026", RUNS[:3])
        self.roots = {"edge": base / "edge", "mtp": base / "mtp", "finproj": base / "fp"}
        stamp = datetime(2026, 11, 19, 12).timestamp()
        for i, hhmm in enumerate(["1300", "1400", "1500", "1600", "1700", "2130"]):
            _edge(self.roots["edge"], f"edge_latest_500m_full_parent_20261119_{hhmm}_utc_{i:08x}", "2026-11-19",
                  stamp + i * 600)
        self.out = base / "out"
        self.logs = base

    def tearDown(self):
        self._tmp.cleanup()

    def _run(self, apply: bool):
        import run_storage_prune as sp

        return sp.run(None, ["allfields", "edge"], apply=apply, out_root=self.out, data_dir=self.data_dir,
                      roots=self.roots, logs_dir=self.logs)

    def _months(self, res) -> dict[tuple[str, str], dict]:
        with (Path(res["out_dir"]) / "months.csv").open(encoding="utf-8") as fh:
            return {(r["month"], r["flow"]): r for r in csv.DictReader(fh)}

    def test_estimate_per_month_writes_only_the_report(self):
        size = self.db.stat().st_size
        res = self._run(False)
        months = self._months(res)
        self.assertEqual(int(months[("2026-10", "total")]["runs_drop"]), 0)
        nov_af = months[("2026-11", "allfields")]
        self.assertEqual(int(nov_af["runs_drop"]), 2)  # the first scan stays (keep_ends)
        self.assertEqual(int(nov_af["changed_by_open"]), 1)  # the old order kept the premarket run
        self.assertGreater(int(nov_af["freed"]), 0)
        nov_edge = months[("2026-11", "edge")]
        self.assertEqual(int(nov_edge["runs_drop"]), 2)
        self.assertEqual(int(months[("2026-11", "total")]["freed"]),
                         int(nov_af["freed"]) + int(nov_edge["freed"]))
        report = (Path(res["out_dir"]) / "report.md").read_text(encoding="utf-8")
        self.assertIn("python src/run_storage_prune.py --months 2026-11 --apply", report)
        self.assertIn("--- STORAGE PRUNE", report)
        self.assertEqual(self.db.stat().st_size, size)
        self.assertEqual(len(list(self.roots["edge"].iterdir())), 6)

    def test_apply_month_leaves_no_backup(self):
        import duckdb

        res = self._run(True)
        self.assertEqual([m["failed"] for m in res["applied"]], [[]])
        con = duckdb.connect(str(self.db), read_only=True)
        runs = {r[0] for r in con.execute("SELECT run_id FROM run_metadata").fetchall()}
        con.close()
        self.assertEqual(runs, {"post_1", "full_cash", "cash_3", "pre_1"})
        self.assertEqual(list(self.data_dir.rglob("*.prune.bak")), [])
        self.assertFalse((self.roots["edge"] / "_prune_backup").exists())
        self.assertEqual(len(list(self.roots["edge"].iterdir())), 4)  # 3 picks + the first run (keep_ends)
        after = self._months(res)
        # read from _prune_log.jsonl (a tiny test file can come out one DuckDB block larger, so only non-zero)
        self.assertNotEqual(int(after[("2026-11", "allfields")]["freed_before"]), 0)
        self.assertEqual(int(after[("2026-11", "edge")]["freed_before"]), int(after[("2026-11", "edge")]["freed"]))
        again = self._months(self._run(False))
        self.assertEqual(int(again[("2026-11", "total")]["runs_drop"]), 0)


if __name__ == "__main__":
    unittest.main()
