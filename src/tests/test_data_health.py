from __future__ import annotations

import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path


def _history(path: Path, series: dict[str, list[tuple[str, float, float, float | None]]], floor_n: list[int] | None = None) -> None:
    """series: col -> per run (phase, filled, numeric, median); every column has one entry per run."""
    import duckdb

    from generic_utils.data_health import _history_con

    con = _history_con(path)
    n_runs = len(next(iter(series.values())))
    t0 = datetime(2026, 9, 1, 15, 0)
    for k in range(n_runs):
        run = f"run{k:03d}"
        phase = next(iter(series.values()))[k][0]
        con.execute("INSERT INTO runs VALUES (?, ?, ?, ?, 250, 256, ?, 'x')",
                    [(t0 + timedelta(days=k)).date().isoformat(), run, t0 + timedelta(days=k), phase, (floor_n or [2000] * n_runs)[k]])
        for col, rows in series.items():
            ph, f, d, m = rows[k]
            con.execute("INSERT INTO fields VALUES (?, ?, ?, ?, ?)", [run, col, f, d, m])
    con.close()
    duckdb  # noqa: B018 - imported for the helper


class TestFlags(unittest.TestCase):
    def test_flags_dead_session_scale_text_and_shift(self):
        from generic_utils.data_health import flags, load_recipe

        n = 40
        phases = ["post" if k % 4 == 0 else "cash" for k in range(n)]
        series = {
            "went_dead": [(phases[k], 0.6 if k < 30 else 0.0, 0.6 if k < 30 else 0.0, 1.0 if k < 30 else None) for k in range(n)],
            "never": [(phases[k], 0.0, 0.0, None) for k in range(n)],
            "postmarket_change": [(phases[k], 0.9 if phases[k] == "post" else 0.0, 0.9 if phases[k] == "post" else 0.0, 0.1) for k in range(n)],
            "scaled": [(phases[k], 1.0, 1.0, 100.0 + (k % 3) if k < n - 1 else 1.0) for k in range(n)],
            "texty": [(phases[k], 1.0, 1.0 if k < n - 1 else 0.8, 5.0) for k in range(n)],
            "thinner": [(phases[k], 0.9 if k < n - 8 else 0.5, 0.9 if k < n - 8 else 0.5, 2.0) for k in range(n)],
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "h.duckdb"
            _history(path, series)
            fl, now = flags(path, load_recipe())
        got = {(f["flag"], f["col"]) for f in fl}
        self.assertIn(("WENT_DEAD", "went_dead"), got)
        self.assertIn(("NEVER_FILLED", "never"), got)
        self.assertIn(("SCALE_SHIFT", "scaled"), got)
        self.assertIn(("TEXT_IN_NUMBERS", "texty"), got)
        self.assertIn(("FILL_SHIFT", "thinner"), got)
        self.assertFalse(any(c == "postmarket_change" for _, c in got))   # empty in cash runs is its nature
        last = next(f for f in fl if f["col"] == "went_dead")
        self.assertEqual(last["last_filled"], (date(2026, 9, 1) + timedelta(days=29)).isoformat())
        self.assertEqual(next(r for r in now if r["col"] == "postmarket_change")["phase_compared"], "post")

    def test_universe_shift(self):
        from generic_utils.data_health import flags, load_recipe

        n = 20
        series = {"a": [("cash", 1.0, 1.0, 1.0)] * n}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "h.duckdb"
            _history(path, series, floor_n=[2000] * (n - 1) + [2300])
            fl, _ = flags(path, load_recipe())
        self.assertEqual([f["flag"] for f in fl], ["UNIVERSE"])


class TestLabels(unittest.TestCase):
    def test_split_like_and_spike_are_told_apart(self):
        import duckdb

        from generic_utils.data_health import label_checks, load_recipe

        days = [date(2026, 8, 3) + timedelta(days=k) for k in range(10) if (date(2026, 8, 3) + timedelta(days=k)).weekday() < 5]
        paths = {
            "NASDAQ:SPLT": ([50.0] * 3 + [4.0] * (len(days) - 3), [2.0e9] * len(days)),       # price / 12, cap flat: a split
            "NASDAQ:SPIK": ([40.0, 40.0, 40.0, 20.0, 40.0] + [40.0] * (len(days) - 5), [2.0e9] * len(days)),   # one bad close
            "NASDAQ:REAL": ([30.0] * 3 + [12.0] * (len(days) - 3), [2.0e9] * 3 + [0.8e9] * (len(days) - 3)),  # a real fall
        }
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "store.duckdb"
            con = duckdb.connect(str(store))
            con.execute("CREATE TABLE panel (symbol VARCHAR, as_of DATE, close DOUBLE, mcap DOUBLE)")
            con.execute("CREATE TABLE series (symbol VARCHAR, as_of DATE, split_flag INTEGER, split_seq INTEGER)")
            con.execute("CREATE TABLE features (symbol VARCHAR, as_of DATE, close DOUBLE)")
            con.execute("CREATE TABLE labels (symbol VARCHAR, as_of DATE, fwd_7d DOUBLE, lab_7d DATE)")
            for sym, (px, cap) in paths.items():
                for d, p, m in zip(days, px, cap):
                    con.execute("INSERT INTO panel VALUES (?, ?, ?, ?)", [sym, d, p, m])
                    con.execute("INSERT INTO series VALUES (?, ?, 0, 0)", [sym, d])
                    con.execute("INSERT INTO features VALUES (?, ?, ?)", [sym, d, p])
                con.execute("INSERT INTO labels VALUES (?, ?, ?, ?)", [sym, days[0], (px[5] / px[0] - 1) * 100, days[5]])
            con.close()
            res = label_checks(store, load_recipe())
        kinds = {(a["symbol"], a["kind"]) for a in res["anomalies"]}
        self.assertIn(("NASDAQ:SPLT", "SPLIT_LIKE_UNFLAGGED"), kinds)
        self.assertIn(("NASDAQ:SPIK", "ONE_DAY_SPIKE"), kinds)
        self.assertFalse(any(s == "NASDAQ:REAL" for s, _ in kinds))
        self.assertEqual(res["label_7d_mismatch"], 0)
        self.assertEqual(res["duplicates"], {"features": 0, "labels": 0, "series": 0})


if __name__ == "__main__":
    unittest.main()


class TestDueAndRetention(unittest.TestCase):
    def test_due_after_a_new_full_run_or_the_interval(self):
        import duckdb

        from generic_utils.data_health import _history_con, due, record_run

        with tempfile.TemporaryDirectory() as tmp:
            hist = Path(tmp) / "h.duckdb"
            recipe = {"due_days": 7}
            self.assertEqual(due(recipe, history=hist)[0], True)          # no history at all
            con = _history_con(hist)
            con.execute("INSERT INTO runs VALUES ('2026-12-01', 'full_a', TIMESTAMP '2026-12-01 10:00', 'cash', 3500, 3500, 2000, 'x')")
            con.close()
            self.assertEqual(due(recipe, history=hist)[0], True)          # no health run recorded
            record_run(hist, mode="manual", out_dir=Path(tmp) / "runs" / "a")
            ok, why = due(recipe, history=hist)
            self.assertFalse(ok, why)                                      # just ran, same full run
            con = duckdb.connect(str(hist))
            con.execute("INSERT INTO runs VALUES ('2026-12-08', 'full_b', TIMESTAMP '2026-12-08 10:00', 'cash', 3500, 3500, 2000, 'x')")
            con.close()
            ok, why = due(recipe, history=hist)
            self.assertTrue(ok)
            self.assertIn("full_b", why)                                   # a new full-catalog run arrived
            record_run(hist, mode="if_due", out_dir=Path(tmp) / "runs" / "b")
            later = datetime.now() + timedelta(days=8)
            self.assertTrue(due(recipe, history=hist, now=later)[0])       # the interval passed

    def test_record_run_prunes_only_its_own_run_folders(self):
        from unittest import mock

        from generic_utils import data_health

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "data_health"
            runs = base / "runs"
            for name in ("20261201_1000", "20261202_1000", "20261203_1000"):
                (runs / name).mkdir(parents=True)
            hist = base / "field_history.duckdb"
            with mock.patch.object(data_health, "DEFAULT_OUT", base):
                removed = data_health.record_run(hist, mode="manual", out_dir=runs / "20261203_1000", keep=2)
            self.assertEqual([Path(p).name for p in removed], ["20261201_1000"])
            self.assertTrue(hist.is_file())
            self.assertEqual(sorted(p.name for p in runs.iterdir()), ["20261202_1000", "20261203_1000"])
