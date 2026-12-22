from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path


def _edge(root: Path, name: str, scan_day: str, mtime: float) -> Path:
    run = root / name
    (run / "aggregate").mkdir(parents=True)
    (run / "parent_run_manifest.json").write_text(json.dumps({"scan_day": scan_day}), encoding="utf-8")
    (run / "aggregate" / "x.csv").write_text("a,b\n1,2\n" * 50, encoding="utf-8")
    for p in (run / "aggregate" / "x.csv", run / "parent_run_manifest.json", run / "aggregate", run):
        os.utime(p, (mtime, mtime))
    return run


def _mtp(root: Path, name: str, scan_day: str, created: str) -> Path:
    run = root / name
    run.mkdir(parents=True)
    (run / "market_timing_policy_manifest.json").write_text(
        json.dumps({"scan_day": scan_day, "created_at_utc": created}), encoding="utf-8")
    (run / "action_policy_recommendations.csv").write_text("s\n" * 20, encoding="utf-8")
    return run


def _fin(root: Path, day: str, name: str) -> Path:
    run = root / day / name
    run.mkdir(parents=True)
    created = datetime.strptime(name.split("_")[1], "%Y%m%dT%H%M%SZ")
    (run / f"{name}.duckdb").write_bytes(b"x" * 100)
    # mtime from the name stamp: files written in the same clock tick tie, and the newest-by-mtime reader then
    # picked an older run now and then
    os.utime(run / f"{name}.duckdb", (created.timestamp(), created.timestamp()))
    meta = {"run_id": name, "day_label": day, "created_at_utc": created.isoformat()}
    if not name.startswith("finvalue_"):
        (run / "run_metadata.json").write_text(json.dumps(meta), encoding="utf-8")
    return run


class FlowPruneTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.logs = Path(self._tmp.name)
        self.roots = {"edge": self.logs / "edge", "mtp": self.logs / "mtp", "finproj": self.logs / "fp"}
        base = datetime(2026, 11, 19, 12).timestamp()
        for i, hhmm in enumerate(["1300", "1400", "1500", "1600", "1700"]):
            _edge(self.roots["edge"], f"edge_latest_500m_full_parent_20261119_{hhmm}_utc_{i:08x}", "2026-11-19", base + i * 600)
            _mtp(self.roots["mtp"], f"market_timing_policy_20261119_{hhmm}_utc_{i:08x}", "2026-11-19",
                 f"2026-11-19T{hhmm[:2]}:{hhmm[2:]}:00+00:00")
        # an older-named run touched last: the backtest and latest-mtime readers pick it
        _edge(self.roots["edge"], "edge_latest_500m_full_parent_20261119_1200_utc_000000ff", "2026-11-19", base + 9000)
        _edge(self.roots["edge"], "edge_latest_500m_full_parent_20261118_1200_utc_000000aa", "2026-11-18", base - 90000)
        for name in ["fingrowth_20261102T155616Z", "fingrowth_20261102T174029Z", "finvalue_20261102T174036Z",
                     "fingrowth_20261102T174051Z", "finvalue_20261102T174058Z"]:
            _fin(self.roots["finproj"], "02_11_2026", name)

    def tearDown(self):
        self._tmp.cleanup()

    def _run(self, apply: bool, **kw):
        from data_analysis_scripts.flow_runs_prune import prune_flow_runs

        pack = self.logs / "pack.json"
        pack.write_text(json.dumps({"sources": {"mtp_dir": str(self.roots["mtp"] / "market_timing_policy_20261119_1300_utc_00000000")}}),
                        encoding="utf-8")
        return prune_flow_runs(3, apply, roots=self.roots, logs_dir=self.logs, pack_json=pack,
                               today=date(2026, 11, 23), verbose=False, recent_seconds=0, **kw)

    def test_plan_keeps_reader_picks_and_kinds(self):
        rep = self._run(False)
        edge = rep["flows"]["edge"]["per_day"][0]
        self.assertEqual(edge["keep"]["edge_latest_500m_full_parent_20261119_1200_utc_000000ff"], "latest_mtime")
        self.assertEqual(len(edge["keep"]), 3)
        mtp = rep["flows"]["mtp"]["per_day"][0]
        self.assertEqual(mtp["keep"]["market_timing_policy_20261119_1300_utc_00000000"], "briefing_pack")
        self.assertIn("market_timing_policy_20261119_1700_utc_00000004", mtp["keep"])
        fin = rep["flows"]["finproj"]["per_day"][0]
        kinds = {k.split("_")[0] for k in fin["keep"]}
        self.assertEqual(kinds, {"fingrowth", "finvalue"})
        self.assertEqual(sorted(fin["drop"]), ["fingrowth_20261102T174029Z"])  # 155616Z is the day's first run
        # dry run removed nothing
        self.assertEqual(len(list(self.roots["edge"].iterdir())), 7)

    def test_apply_validates_and_logs(self):
        from data_analysis_scripts.flow_runs_prune import LOG_NAME

        dry = self._run(False)
        rep = self._run(True)
        for flow in ("edge", "mtp", "finproj"):
            self.assertEqual(rep["flows"][flow]["failed"], [], flow)
            self.assertEqual(rep["flows"][flow]["bytes_dropped"], dry["flows"][flow]["bytes_dropped"])
        self.assertEqual(len(list(self.roots["edge"].iterdir())), 4)  # 3 for 19 Nov + 18 Nov
        self.assertEqual(len(list((self.roots["finproj"] / "02_11_2026").iterdir())), 4)
        self.assertEqual(len((self.logs / LOG_NAME).read_text(encoding="utf-8").splitlines()), 3)

    def test_keep_backup_then_drop(self):
        from data_analysis_scripts.flow_runs_prune import BACKUP_DIR_NAME, drop_backups

        rep = self._run(True, keep_backup=True)
        self.assertEqual(rep["flows"]["mtp"]["failed"], [])
        self.assertTrue((self.roots["mtp"] / BACKUP_DIR_NAME).is_dir())
        self.assertGreater(drop_backups(self.roots, printer=lambda s: None), 0)
        self.assertFalse((self.roots["mtp"] / BACKUP_DIR_NAME).exists())

    def test_validator_catches_changed_kept_file(self):
        from data_analysis_scripts import flow_runs_prune as fp

        root = self.roots["mtp"]
        groups, _, _ = fp.plan_flow("mtp", root, 3, today=date(2026, 11, 23), pack_sources=[], recent_seconds=0)
        drops = [r for g in groups for r in g.drop]
        runs = [r for g in groups for r in g.runs]
        before = {"flow": "mtp", "dropped": [r.run_id for r in drops],
                  "kept": [r.run_id for r in runs if r not in drops],
                  "picks": fp.reader_picks("mtp", root, runs),
                  "files": fp.snapshot_files(root, {r.path for r in drops})}
        import shutil

        for r in drops[:-1]:
            shutil.rmtree(r.path)
        kept = root / before["kept"][0] / "action_policy_recommendations.csv"
        kept.write_text("changed\n", encoding="utf-8")
        bad = {f["check"] for f in fp.failed(fp.validate_flow(before, root))}
        self.assertIn("dropped runs are gone", bad)
        self.assertIn("kept files unchanged (size, mtime)", bad)

    def test_days_limited_apply_with_a_newer_day_passes_the_reader_check(self):
        # 18 Dec 2026: the month-by-month runner passes ``days``; the before-snapshot named the month's newest run
        # "latest" while the check after removal saw a newer day's run, a false "readers resolve the same runs" failure
        _mtp(self.roots["mtp"], "market_timing_policy_20261121_1500_utc_000000bb", "2026-11-21", "2026-11-21T15:00:00+00:00")
        rep = self._run(True, days={date(2026, 11, 19)})
        self.assertEqual(rep["flows"]["mtp"]["failed"], [])
        self.assertTrue((self.roots["mtp"] / "market_timing_policy_20261121_1500_utc_000000bb").is_dir())

    def test_days_filter_limits_the_plan(self):
        from data_analysis_scripts import flow_runs_prune as fp

        groups, _, _ = fp.plan_flow("edge", self.roots["edge"], 3, today=date(2026, 11, 23), pack_sources=[],
                                    recent_seconds=0, days={date(2026, 11, 18)})
        self.assertEqual([g.day for g in groups], [date(2026, 11, 18)])
        self.assertEqual(groups[0].drop, [])


class OpenHoursOrderTests(unittest.TestCase):
    # 19 Nov 2026 (EST, UTC-5): 13:00Z premarket, 15:00-17:00Z cash, 21:00Z / 21:30Z after-hours
    STAMPS = ["1300", "1500", "1600", "1700", "2100", "2130"]

    def _runs(self):
        from data_analysis_scripts.flow_runs_prune import FlowRun

        return [FlowRun("mtp", Path(f"market_timing_policy_20261119_{s}_utc_{i:08x}"), date(2026, 11, 19), "mtp",
                        datetime(2026, 11, 19, int(s[:2]), int(s[2:])), 0.0) for i, s in enumerate(self.STAMPS)]

    def test_open_hours_first_after_protected(self):
        from data_analysis_scripts.flow_runs_prune import choose_runs

        runs = self._runs()
        protected = {runs[-1].run_id: "latest"}
        chosen = choose_runs(runs, 3, protected)
        self.assertEqual(chosen, {runs[-1].run_id: "latest", runs[3].run_id: "open_hours", runs[2].run_id: "open_hours",
                                  runs[0].run_id: "first_of_day"})
        old = choose_runs(runs, 3, protected, prefer_open=False, keep_ends=False)
        self.assertEqual(set(old), {runs[-1].run_id, runs[4].run_id, runs[3].run_id})

    def test_newest_of_kind_prefers_open_run(self):
        from data_analysis_scripts.flow_runs_prune import choose_runs

        runs = self._runs()
        chosen = choose_runs(runs, 3, {})
        self.assertEqual(chosen, {runs[3].run_id: "open_mtp", runs[2].run_id: "open_hours", runs[1].run_id: "open_hours",
                                  runs[-1].run_id: "last_of_day", runs[0].run_id: "first_of_day"})
        self.assertEqual(choose_runs(runs, 3, {}, prefer_open=False)[runs[-1].run_id], "newest_mtp")


def _pack(root: Path, stamp: str, label: str | None = "19_11_2026", db: bool = True) -> Path:
    run = root / f"briefing_pack_{stamp}_utc_{abs(hash(stamp)) % 16**8:08x}"
    run.mkdir(parents=True)
    if label is not None:
        (run / "briefing_pack.json").write_text(json.dumps({"sources": {"all_fields_day_label": label}}), encoding="utf-8")
    if db:
        (run / "briefing_pack.duckdb").write_bytes(b"x" * 1000)
    return run


class PackFlowTests(unittest.TestCase):
    """Briefing packs: at most 3 per all-fields day, every pack a reader reopens kept."""

    def setUp(self):
        from data_analysis_scripts import flow_runs_prune as fp

        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name)
        self.root = base / "runs"
        self.p = {s: _pack(self.root, s) for s in ["20261119_0945", "20261119_1525", "20261119_1552", "20261119_1728",
                                                    "20261119_2114", "20261119_2136"]}
        self.p["20261120_0010"] = _pack(self.root, "20261120_0010")  # after midnight UTC, still the 19 Nov scan
        self.p["20261120_1500"] = _pack(self.root, "20261120_1500", "20_11_2026")
        self.broken = _pack(self.root, "20261119_1000", label=None)  # a compile that did not finish
        (self.root / "refresh_20261119_2136_utc").mkdir()
        (self.root / "refresh_20261119_2136_utc" / "refresh.json").write_text("{}", encoding="utf-8")
        canvases, priors = base / "canvases", base / "priors"
        (canvases / "20261119" / "1728_update").mkdir(parents=True)
        (canvases / "20261119" / "judgment.json").write_text(
            json.dumps({"pack": self.p["20261119_2136"].name, "reviewed_pack": self.p["20261119_2136"].name}), encoding="utf-8")
        # a run folder's judgment copy: its page is rendered; nothing reopens the pack it names
        (canvases / "20261119" / "1728_update" / "judgment.json").write_text(
            json.dumps({"reviewed_pack": self.p["20261119_1728"].name}), encoding="utf-8")
        priors.mkdir()
        (priors / "20261119_operator_actions.json").write_text(
            json.dumps({"scan_day": "2026-11-19", "pack": f"logs/x/{self.p['20261119_1525'].name}/briefing_pack.json"}),
            encoding="utf-8")
        self._refs = dict(fp.PACK_REF_ROOTS)
        fp.PACK_REF_ROOTS.update({"canvases": canvases, "priors": priors})
        self.pack_json = base / "pack.json"
        self.pack_json.write_text("{}", encoding="utf-8")
        self.logs = base

    def tearDown(self):
        from data_analysis_scripts import flow_runs_prune as fp

        fp.PACK_REF_ROOTS.update(self._refs)
        self._tmp.cleanup()

    def test_day_from_label_and_reader_picks(self):
        from data_analysis_scripts.flow_runs_prune import discover_runs, pack_reader_picks

        runs, unreadable = discover_runs("packs", self.root)
        self.assertEqual([p.name for p in unreadable], [self.broken.name])
        days = {r.run_id: r.day for r in runs}
        self.assertEqual(days[self.p["20261120_0010"].name], date(2026, 11, 19))
        self.assertEqual(days[self.p["20261120_1500"].name], date(2026, 11, 20))
        picks = pack_reader_picks(self.root, runs)
        self.assertEqual(picks[self.p["20261120_1500"].name], "latest_pack")
        self.assertEqual(picks[self.p["20261120_0010"].name], "signal_lab_day")
        self.assertEqual(picks[self.p["20261119_2136"].name], "decision_review_day")
        self.assertEqual(picks[self.p["20261119_1525"].name], "priors")
        self.assertNotIn(self.p["20261119_1728"].name, picks)

    def test_apply_keeps_three_per_day_and_the_rest_of_the_folder(self):
        from data_analysis_scripts.flow_runs_prune import prune_flow_runs

        rep = prune_flow_runs(3, True, flows=["packs"], roots={"packs": self.root}, logs_dir=self.logs,
                              pack_json=self.pack_json, today=date(2026, 11, 23), verbose=False, recent_seconds=0)
        s = rep["flows"]["packs"]
        self.assertEqual(s["failed"], [])
        kept = {self.p[k].name for k in ("20261120_0010", "20261119_2136", "20261119_1525", "20261119_0945")}
        self.assertEqual(set(s["per_day"][0]["keep"]), kept)
        self.assertEqual(s["runs_dropped"], 3)
        for k in ("20261119_1552", "20261119_1728", "20261119_2114"):
            self.assertFalse(self.p[k].exists(), k)
        for path in list(self.p[k] for k in ("20261120_1500",)) + [self.broken, self.root / "refresh_20261119_2136_utc"]:
            self.assertTrue(path.exists(), path)
        again = prune_flow_runs(3, False, flows=["packs"], roots={"packs": self.root}, logs_dir=self.logs,
                                pack_json=self.pack_json, today=date(2026, 11, 23), verbose=False, recent_seconds=0)
        self.assertEqual(again["flows"]["packs"]["runs_dropped"], 0)

    def test_packs_are_opt_in(self):
        from data_analysis_scripts.flow_runs_prune import DEFAULT_FLOWS, FLOW_NAMES, prune_flow_runs

        self.assertIn("packs", FLOW_NAMES)
        self.assertNotIn("packs", DEFAULT_FLOWS)
        rep = prune_flow_runs(3, True, roots={"packs": self.root}, logs_dir=self.logs, pack_json=self.pack_json,
                              today=date(2026, 11, 23), verbose=False, recent_seconds=0)
        self.assertNotIn("packs", rep["flows"])
        self.assertTrue(all(p.exists() for p in self.p.values()))

    def test_today_is_left_alone(self):
        from data_analysis_scripts.flow_runs_prune import plan_flow

        groups, _, _ = plan_flow("packs", self.root, 3, today=date(2026, 11, 19), pack_sources=[], recent_seconds=0)
        self.assertEqual({g.day: g.skipped for g in groups}[date(2026, 11, 19)], "today or later")


if __name__ == "__main__":
    unittest.main()
