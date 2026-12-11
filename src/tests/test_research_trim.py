from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path


def _study(run: Path) -> None:
    import duckdb

    run.mkdir(parents=True)
    (run / "report.md").write_text("# study\nfound things\n", encoding="utf-8")
    (run / "rows.csv").write_text("day,symbol,ret\n" + "".join(f"2026-08-0{d % 9 + 1},NASDAQ:A{d},{d * 0.5}\n" for d in range(50)),
                                  encoding="utf-8")
    (run / "_duckdb_tmp").mkdir()
    (run / "_duckdb_tmp" / "spill.bin").write_bytes(b"x" * 500)
    con = duckdb.connect(str(run / "study.duckdb"))
    con.execute("CREATE TABLE deltas AS SELECT 'a' || (i % 3) AS anchor, i * 1.0 AS ret, (i % 7) * 1.0 AS score FROM range(100) t(i)")
    con.execute("CREATE TABLE anchors AS SELECT 'a' || i AS anchor, i AS offset_days FROM range(3) t(i)")
    con.execute("CREATE VIEW v_anchors AS SELECT * FROM anchors")
    con.execute(f"COPY (SELECT * FROM deltas) TO '{(run / 'copy.parquet').as_posix()}' (FORMAT parquet)")
    con.close()


class ResearchTrimTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name)
        self.run_dir = base / "study" / "runs" / "study_20260801"
        _study(self.run_dir)
        self.recipe = {
            "catalog_dir": str(base / "catalog"), "findings_dir": "_findings", "min_age_days": 0, "keep_file_max_mb": 25,
            "keep_table_max_rows": 250000, "keep_table_max_cells": 5000000, "profile_max_columns": 400, "md_rows": 5,
            "csv_sample_size": 1000, "reader_checks": ["tempfile:gettempdir"],
            "kinds": [{"kind": "study", "label": "a test study", "root": str(base / "study" / "runs"), "run_glob": "study_*",
                       "store_files": ["rows.csv"], "store_tables": ["deltas"], "temp_dirs": ["_duckdb_tmp"],
                       "focus": [{"name": "by_anchor", "sql": "SELECT anchor, count(*) AS n, avg(ret) AS ret FROM {deltas} GROUP BY 1"},
                                 {"name": "csv_mean", "sql": "SELECT avg(ret) AS r, count(*) AS n FROM {rows}"},
                                 {"name": "needs_other", "sql": "SELECT * FROM {nope}"}]}],
        }

    def tearDown(self):
        self._tmp.cleanup()

    def test_estimate_classifies_findings_and_datastores(self):
        from data_analysis_scripts.research_trim import discover

        (plan,) = discover(self.recipe)
        act = {i.rel: i.action for i in plan.items}
        self.assertEqual(act["report.md"], "keep")
        self.assertEqual(act["rows.csv"], "store")
        self.assertEqual(act["copy.parquet"], "store")
        self.assertEqual(act["study.duckdb"], "trim_db")
        self.assertEqual(act["study.duckdb::deltas"], "store")
        self.assertEqual(act["study.duckdb::anchors"], "keep")
        self.assertEqual(act["study.duckdb::v_anchors"], "record")
        self.assertEqual(act["_duckdb_tmp"], "temp")
        sizes = sum((self.run_dir / r).stat().st_size for r in ("rows.csv", "copy.parquet", "study.duckdb")) + 500
        self.assertEqual(plan.bytes_freed, sizes)
        self.assertEqual(plan.skipped, "")
        self.assertTrue(self.run_dir.joinpath("rows.csv").exists())  # an estimate deletes nothing

    def test_apply_keeps_findings_then_deletes_datastores(self):
        import duckdb

        from data_analysis_scripts.research_trim import discover, run

        report_before = (self.run_dir / "report.md").stat()
        res = run(apply=True, recipe=self.recipe, printer=lambda *_: None)
        (rec,) = res["applied"]
        self.assertNotIn("stopped", rec, rec)
        self.assertTrue(all(c["ok"] for c in rec["checks"]), rec["checks"])
        self.assertEqual(rec["focus"], {"by_anchor": 3, "csv_mean": 1})
        self.assertIn("needs_other", rec["focus_skipped"])
        for gone in ("rows.csv", "copy.parquet", "study.duckdb", "_duckdb_tmp"):
            self.assertFalse((self.run_dir / gone).exists(), gone)
        after = (self.run_dir / "report.md").stat()
        self.assertEqual((after.st_size, after.st_mtime_ns), (report_before.st_size, report_before.st_mtime_ns))
        con = duckdb.connect(str(self.run_dir / "_findings" / "findings.duckdb"), read_only=True)
        self.assertEqual(con.execute("SELECT count(*) FROM anchors").fetchone()[0], 3)
        self.assertEqual(con.execute("SELECT sum(n) FROM focus__by_anchor").fetchone()[0], 100)
        self.assertEqual(con.execute("SELECT n FROM focus__csv_mean").fetchone()[0], 50)
        prof = dict(con.execute("SELECT item, count(*) FROM profile GROUP BY 1").fetchall())
        self.assertEqual(prof, {"study.duckdb::deltas": 3, "rows.csv": 3, "copy.parquet": 3})
        self.assertEqual(con.execute("SELECT sql FROM views").fetchone()[0].split()[0].upper(), "CREATE")
        con.close()
        self.assertIn("focus__by_anchor", (self.run_dir / "_findings" / "FINDINGS.md").read_text(encoding="utf-8"))
        cat = Path(self.recipe["catalog_dir"])
        con = duckdb.connect(str(cat / "catalog.duckdb"), read_only=True)
        self.assertEqual(con.execute("SELECT count(*), sum(n_focus) FROM runs").fetchone(), (1, 2))
        con.close()
        self.assertIn("study_20260801", (cat / "catalog.md").read_text(encoding="utf-8"))
        (again,) = discover(self.recipe)
        self.assertEqual(again.skipped, "already trimmed")

    def test_a_broken_focus_stops_before_anything_is_deleted(self):
        from data_analysis_scripts.research_trim import run

        self.recipe["kinds"][0]["focus"] = [{"name": "bad", "sql": "SELECT no_such_column FROM {deltas}"}]
        res = run(apply=True, recipe=self.recipe, printer=lambda *_: None)
        self.assertIn("stopped", res["applied"][0])
        for kept in ("rows.csv", "copy.parquet", "study.duckdb", "_duckdb_tmp"):
            self.assertTrue((self.run_dir / kept).exists(), kept)
        self.assertFalse((self.run_dir / "_findings").exists())

    def test_a_run_without_views_or_focus_tables(self):
        import duckdb

        from data_analysis_scripts.research_trim import run

        con = duckdb.connect(str(self.run_dir / "study.duckdb"))
        con.execute("DROP VIEW v_anchors")
        con.execute("CREATE TABLE outcomes AS SELECT 1 AS placeholder WHERE false")  # an empty placeholder table
        con.close()
        self.recipe["kinds"][0]["store_tables"] = ["deltas", "outcomes"]
        self.recipe["kinds"][0]["focus"] = [{"name": "needs_other", "sql": "SELECT * FROM {nope}"},
                                            {"name": "by_horizon", "sql": "SELECT horizon_days, count(*) FROM {outcomes} GROUP BY 1"}]
        res = run(apply=True, recipe=self.recipe, printer=lambda *_: None)
        (rec,) = res["applied"]
        self.assertNotIn("stopped", rec, rec)
        self.assertEqual(rec["focus"], {})
        self.assertEqual(rec["focus_skipped"]["by_horizon"], "empty source: outcomes")
        self.assertFalse((self.run_dir / "study.duckdb").exists())
        con = duckdb.connect(str(self.run_dir / "_findings" / "findings.duckdb"), read_only=True)
        self.assertEqual(con.execute("SELECT count(*) FROM views").fetchone()[0], 0)
        con.close()

    def test_profile_falls_back_per_column_when_summarize_fails(self):
        import duckdb

        from data_analysis_scripts.research_trim import profile_rows

        con = duckdb.connect()
        con.execute("CREATE TABLE t AS SELECT 'x' || i AS s, CASE WHEN i = 0 THEN 1e300 ELSE i * 1.0 END AS v FROM range(5) t(i)")
        cols = con.execute("DESCRIBE SELECT * FROM t").fetchall()
        rows = profile_rows(con, "t", "t.csv", cols)
        self.assertEqual([r[1] for r in rows], ["s", "v"])
        v = rows[1]
        self.assertEqual((v[3], v[4], v[11]), ("1.0", "1e+300", "5"))  # min, max and count still there
        self.assertIsNone(v[7])  # the standard deviation that overflowed is left empty
        con.close()

    def test_young_runs_are_left_alone(self):
        from data_analysis_scripts.research_trim import discover

        self.recipe["min_age_days"] = 30
        (plan,) = discover(self.recipe)
        self.assertTrue(plan.skipped.startswith("written in the last"))
        self.assertEqual(json.loads(json.dumps(plan.bytes_freed)) > 0, True)


if __name__ == "__main__":
    unittest.main()
