from __future__ import annotations

import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

FIRST = date(2026, 11, 2)
DAYS = 50


def _series(points: dict[int, float], n: int = DAYS) -> list[float]:
    """Piecewise-linear closes through {day index: close}."""
    keys = sorted(points)
    out = []
    for i in range(n):
        lo = max([k for k in keys if k <= i], default=keys[0])
        hi = min([k for k in keys if k >= i], default=keys[-1])
        if hi == lo:
            out.append(points[lo])
        else:
            w = (i - lo) / (hi - lo)
            out.append(points[lo] + w * (points[hi] - points[lo]))
    return out


def _store(path: Path, closes: dict[str, list[float]], fwd28: dict[str, float]) -> None:
    import duckdb

    con = duckdb.connect(str(path))
    con.execute("CREATE TABLE panel (as_of DATE, symbol VARCHAR, close DOUBLE, mcap DOUBLE, ind VARCHAR)")
    con.execute("CREATE TABLE labels (symbol VARCHAR, as_of DATE, fwd_7d DOUBLE, fwd_14d DOUBLE, fwd_28d DOUBLE)")
    for sym, series in closes.items():
        for i, c in enumerate(series):
            d = FIRST + timedelta(days=i)
            con.execute("INSERT INTO panel VALUES (?, ?, ?, 5e9, 'Test')", [d, sym, c])
            f7 = (series[i + 7] / c - 1) * 100 if i + 7 < len(series) else None
            con.execute("INSERT INTO labels VALUES (?, ?, ?, ?, ?)", [sym, d, f7, 0.0, fwd28.get(sym, 0.0) if i == 0 else 0.0])
    con.close()


def _journal(path: Path, calls: list[tuple], snaps: list[tuple]) -> None:
    from generic_utils import journal as jr

    con = jr.connect(path, recipe=jr.load_recipe())
    for k, (day_i, sym, course, cls, sign, px, plan_px, text) in enumerate(calls):
        d = FIRST + timedelta(days=day_i)
        tid = f"t{k}" if text else None
        if text:
            con.execute("INSERT INTO texts VALUES (?, ?)", [tid, text])
        con.execute("INSERT INTO calls (session_id, day, ts, symbol, course, cls, sign, px, plan_px, text_id, source) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'judgment')",
                    [f"s{day_i}_{k}", d, datetime(d.year, d.month, d.day, 15, 0, k), sym, course, cls, sign, px, plan_px, tid])
    for day_i, sym, lists in snaps:
        d = FIRST + timedelta(days=day_i)
        con.execute("INSERT INTO snaps (day, symbol, session_id, ts, lists, close) VALUES (?, ?, ?, ?, ?, 1.0)",
                    [d, sym, f"s{day_i}", datetime(d.year, d.month, d.day, 15), lists])
    con.close()


class CallAuditTests(unittest.TestCase):
    def test_levels_from_text_keep_only_plausible_numbers(self):
        from generic_utils.call_audit import load_recipe, resolve_levels

        r = load_recipe()
        lv = resolve_levels({"family": "long", "cls": "buy", "px0": 100.0, "course": "NEW",
                             "reason": "Band 94-97.5, kill and cost-15, kill on a close under 88.2; target -3.7%; T1 121.4"}, r)
        self.assertEqual(lv["entry_hi"], 97.5)
        self.assertEqual(lv["entry_src"], "text")
        self.assertEqual(lv["kill"], 88.2)          # 'cost-15' is not a level
        self.assertEqual(lv["target"], 121.4)       # '-3.7%' is not a level
        plan = resolve_levels({"family": "long", "cls": "buy", "px0": 100.0, "plan_px": 96.0, "reason": "Band 94-97.5"}, r)
        self.assertEqual((plan["entry_hi"], plan["entry_src"]), (96.0, "plan"))
        hold = resolve_levels({"family": "long", "cls": "hold", "px0": 100.0, "reason": "Band 94-97.5; Kill 90"}, r)
        self.assertEqual(hold["entry_src"], "mark")  # a held line is owned at the mark
        self.assertEqual(hold["kill"], 90.0)
        above = resolve_levels({"family": "watch", "cls": "watch", "px0": 100.0, "s_band_lo": 110.0, "s_band_hi": 115.0}, r)
        self.assertEqual(above["entry_src"], "mark")  # a snapshot band over the mark is a reclaim band, not an entry
        short = resolve_levels({"family": "short", "cls": "short", "px0": 100.0, "course": "SHORT",
                                "reason": "stop on a close above 108.5; cover 90"}, r)
        self.assertEqual((short["kill"], short["target"]), (108.5, 90.0))

    def test_episodes_verdicts_discovery_and_movers(self):
        from generic_utils.call_audit import build_call_audit, load_recipe, write_call_audit

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            flat = {f"NYSE:F{i}": [50.0] * DAYS for i in range(7)}  # the median store name does not move
            closes = {
                "NASDAQ:AAA": _series({0: 100, 3: 94, 12: 120, 49: 118}),   # limit 95 fills on day 3, T1 115 closes later
                "NYSE:BBB": _series({0: 100, 10: 112, 49: 115}),            # band 90-95 never fills, runs 12%
                "NASDAQ:CCC": _series({0: 50, 20: 40, 49: 40}),             # passed, then falls 20%
                "NYSE:DDD": _series({0: 100, 5: 85, 30: 101, 49: 101}),     # held with Kill 90, kill closes, then recovers
                "NASDAQ:EEE": [30.0] * DAYS,
                "NASDAQ:ZZZ": _series({0: 20, 28: 40, 49: 40}),             # a big mover we never covered
                **flat,
            }
            store = root / "store.duckdb"
            _store(store, closes, {"NASDAQ:ZZZ": 100.0})
            jpath = root / "journal.duckdb"
            _journal(jpath, [
                (0, "NASDAQ:AAA", "NEW", "buy", 1, 100.0, 95.0, "Band 93-95, kill 85, T1 115"),
                (0, "NYSE:BBB", "NEW (queue)", "buy", 1, 100.0, None, "Band 90-95, kill 86"),
                (0, "NASDAQ:CCC", "PASS", "pass", -1, 50.0, None, None),
                (0, "NYSE:DDD", "HOLD", "hold", 1, 100.0, None, "Kill 90 on a close"),
                (0, "NASDAQ:EEE", "WATCH", "watch", 0, 30.0, None, None),
                (0, "NASDAQ:EEE", "NEW", "buy", 1, 30.0, None, None),
            ], [(0, "NASDAQ:AAA", "radar50"), (1, "NASDAQ:AAA", "radar50"), (1, "NYSE:BBB", "radar50"), (0, "NASDAQ:CCC", "short15")])
            recipe = load_recipe()
            recipe["since"] = FIRST.isoformat()
            recipe["missed"]["top"] = 3
            payload = build_call_audit(recipe, journal=jpath, store=store, runs_root=root / "no_packs", outside_flow=False)
            ep = {r["symbol"]: r for r in payload["episodes"] if r["verdict"] != "SUPERSEDED"}
            self.assertEqual(ep["NASDAQ:AAA"]["verdict"], "TARGET")
            self.assertEqual(ep["NASDAQ:AAA"]["fill_day"], FIRST + timedelta(days=3))
            self.assertEqual(ep["NASDAQ:AAA"]["entry_src"], "plan")
            self.assertEqual(ep["NYSE:BBB"]["verdict"], "RAN_AWAY")
            self.assertGreaterEqual(ep["NYSE:BBB"]["ran_pct"], 12.0)
            self.assertEqual(ep["NASDAQ:CCC"]["verdict"], "AVOIDED_LOSS")
            self.assertGreater(ep["NASDAQ:CCC"]["sfx_end"], 15)       # a pass on a falling name is right
            self.assertEqual(ep["NYSE:DDD"]["verdict"], "KILLED")
            self.assertTrue(ep["NYSE:DDD"]["whipsaw"])                 # back over the kill 28 days later
            sup = [r for r in payload["episodes"] if r["symbol"] == "NASDAQ:EEE" and r["family"] == "watch"]
            self.assertEqual(sup[0]["verdict"], "SUPERSEDED")
            self.assertAlmostEqual(ep["NASDAQ:AAA"]["bench_end"], 0.0, places=6)
            card = {(r["era"], r["family"]): r for r in payload["scorecard"]}
            self.assertEqual(card[("all", "all")]["n"], 5)            # the superseded watch is left out
            disc = {(r["source"], r["tag"]): r for r in payload["discovery"]}
            self.assertEqual(disc[("pack_list", "radar50")]["n_entries"], 2)  # AAA once (two days in a run), BBB once
            self.assertEqual(disc[("pack_list", "radar50")]["conv_long_share"], 1.0)
            up = [r for r in payload["missed"] if r["side"] == "up" and r["win"] == "28d"]
            self.assertEqual(up[0]["symbol"], "NASDAQ:ZZZ")
            self.assertEqual(up[0]["status"], "UNSEEN")
            self.assertTrue(any(r["area"] == "levels" for r in payload["adjust"]))
            out = write_call_audit(payload, root / "audit")
            self.assertTrue(Path(out["duckdb"]).exists())
            self.assertIn("SCORECARD", Path(out["highlights"]).read_text(encoding="utf-8"))
            self.assertIn("call audit daily", Path(out["daily"]).read_text(encoding="utf-8"))

    def test_dropped_courses_end_episodes_and_readds_reopen_them(self):
        import json

        import duckdb

        from generic_utils.call_audit import build_call_audit, daily_read, load_recipe

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            closes = {"NASDAQ:AAA": [40.0] * DAYS, "NYSE:BBB": [100.0] * DAYS, **{f"NYSE:F{i}": [50.0] * DAYS for i in range(5)}}
            store = root / "store.duckdb"
            _store(store, closes, {})
            jpath = root / "journal.duckdb"
            _journal(jpath, [
                (0, "NASDAQ:AAA", "WATCH", "watch", 0, 40.0, None, "Band 36-38, kill 34"),
                (0, "NYSE:BBB", "NEW", "buy", 1, 100.0, 95.0, "Band 93-95, kill 85"),
            ], [])
            # session judgments: AAA leaves the courses on days 2-3 (two coverage days in a row) and comes back on day 10
            # with the same course (the journal writes no call for it); day 3 is an old priors file with bare keys
            cover = {0: ["NASDAQ:AAA", "NYSE:BBB"], 2: ["NYSE:BBB"], 3: ["BBB"], 10: ["NASDAQ:AAA", "NYSE:BBB"], 11: ["NASDAQ:AAA", "NYSE:BBB"]}
            con = duckdb.connect(str(jpath))
            for i, names in cover.items():
                d = FIRST + timedelta(days=i)
                f = root / f"j{i}.json"
                key = "actions" if i == 3 else "courses"
                f.write_text(json.dumps({key: {n: {"Course": "x"} for n in names}}), encoding="utf-8")
                con.execute("INSERT INTO sessions (session_id, day, ts, kind, judgment) VALUES (?, ?, ?, 'judgment', ?)",
                            [f"s{i}", d, datetime(d.year, d.month, d.day, 21), f.as_posix()])
            con.close()
            recipe = load_recipe()
            recipe["since"] = FIRST.isoformat()
            payload = build_call_audit(recipe, journal=jpath, store=store, runs_root=root / "no_packs", outside_flow=False)
            aaa = sorted([r for r in payload["episodes"] if r["symbol"] == "NASDAQ:AAA"], key=lambda r: r["d_call"])
            self.assertEqual(len(aaa), 2)
            self.assertEqual((aaa[0]["end_kind"], aaa[0]["end_day"]), ("dropped", FIRST + timedelta(days=2)))
            self.assertFalse(aaa[0]["open"])
            self.assertTrue(aaa[1]["from_readd"])
            self.assertEqual(aaa[1]["d_call"], FIRST + timedelta(days=10))
            self.assertTrue(aaa[1]["open"])
            bbb = [r for r in payload["episodes"] if r["symbol"] == "NYSE:BBB"]
            self.assertEqual(len(bbb), 1)
            self.assertTrue(bbb[0]["open"])                              # the bare 'BBB' key on day 3 kept it covered
            self.assertEqual(payload["spec"]["n_calls"], 2)              # the re-add is not a journal call
            self.assertEqual(payload["spec"]["n_readd"], 1)
            text = daily_read(payload, recipe)
            self.assertIn("WAITING AT A LIMIT", text)
            self.assertIn("NYSE:BBB long NEW", text)                    # limit 95 under the call, never filled
            self.assertEqual(sum(1 for p in payload["pending"] if p["symbol"] == "NASDAQ:AAA"), 1)


if __name__ == "__main__":
    unittest.main()
