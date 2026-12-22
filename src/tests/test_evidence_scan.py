from __future__ import annotations

import math
import tempfile
import unittest
from datetime import date
from pathlib import Path

DAY = date(2026, 12, 16)


def _db(path: Path, tables: dict[str, tuple[str, list[tuple]]]) -> None:
    import duckdb

    path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(path))
    for name, (ddl, rows) in tables.items():
        con.execute(f"CREATE TABLE {name} ({ddl})")
        if rows:
            con.executemany(f"INSERT INTO {name} VALUES ({', '.join('?' * len(rows[0]))})", rows)
    con.close()


def _fixture(root: Path) -> tuple[Path, Path]:
    pack = root / "runs" / "briefing_pack_20261216_2002_utc_test"
    names = [f"NYSE:N{i}" for i in range(10)]
    # N0 has the best gross margin and the lowest accruals; N1 the same quality but no second evidence group; N9 the worst
    feats = []
    for i, s in enumerate(names):
        feats.append((DAY, s, "NYSE", 5e9, 100.0, math.log(1e6 if s == "NYSE:N9" else 5e8), "Test", 80.0 - 5 * i, -10.0 + 2 * i, -10.0 + 2 * i, 10.0 - i))
    store = root / "store.duckdb"
    _db(store, {
        "features": ("as_of DATE, symbol VARCHAR, exchange VARCHAR, mcap DOUBLE, close DOUBLE, dollar_vol DOUBLE, ind VARCHAR, gm DOUBLE, sloan DOUBLE, "
                     "sloan_fy DOUBLE, fcf_g DOUBLE", feats),
        "series": ("symbol VARCHAR, as_of DATE, split_flag INTEGER, spike_flag INTEGER, split_seq INTEGER", [("NYSE:N2", DAY, 1, 0, 1)]),
    })
    fs_ddl = ("feature VARCHAR, horizon VARCHAR, verdict VARCHAR, direction VARCHAR, family VARCHAR, label VARCHAR, ic_mean DOUBLE, ic_ind DOUBLE, "
              "ic_t_nw DOUBLE, ic_h1 DOUBLE, ic_h2 DOUBLE, ic_recent DOUBLE, ic_up_mkt DOUBLE, ic_down_mkt DOUBLE, last VARCHAR")
    _db(pack / "signal_lab" / "signal_lab.duckdb", {
        "factor_summary": (fs_ddl, [
            ("gm", "28d", "CONSISTENT", "higher", "quality", "gross margin", 0.06, 0.03, 2.9, 0.05, 0.07, 0.04, 0.06, 0.06, "2026-11-18"),
            ("sloan", "28d", "CONSISTENT", "lower", "quality", "accruals ttm", -0.04, -0.03, -5.8, -0.03, -0.05, -0.02, -0.04, -0.04, "2026-11-18"),
            ("sloan_fy", "28d", "CONSISTENT", "lower", "quality", "accruals fy", -0.03, -0.02, -6.0, -0.03, -0.04, -0.03, -0.03, -0.03, "2026-11-18"),
            ("fcf_g", "28d", "CONSISTENT", "higher", "growth", "FCF growth", 0.05, -0.01, 3.0, 0.04, 0.05, 0.01, 0.03, 0.07, "2026-11-18"),
        ]),
        "market": ("as_of DATE, mkt_regime DOUBLE", [(DAY, -5.0)]),
    })
    _db(pack / "board" / "board.duckdb", {
        "names": ("symbol VARCHAR, ind VARCHAR, close DOUBLE, in_book BOOLEAN, book_usd DOUBLE, dec_28d DOUBLE, first_target DOUBLE, kill_px DOUBLE, "
                  "beta DOUBLE, analysts DOUBLE, pack_lists VARCHAR, earn_days DOUBLE",
                  [("NYSE:N0", "Test", 100.0, True, 5000.0, 10.0, 110.0, 90.0, 0.5, 10.0, "radar50", None),
                   ("NYSE:N1", "Test", 100.0, False, None, 5.0, None, None, 1.2, 2.0, None, 2.0)]),
    })
    _db(pack / "lane_book" / "lane_book.duckdb", {
        "names": ("symbol VARCHAR, lanes VARCHAR, avoid VARCHAR, ai BOOLEAN", [("NYSE:N0", "quality_cash,bad_lane", None, False),
                                                                             ("NYSE:N1", "quality_cash", None, False)]),
        "lanes": ("lane VARCHAR, split VARCHAR, xs_7 DOUBLE, t_7 DOUBLE, xs_7_h1 DOUBLE, xs_7_h2 DOUBLE, xs_28 DOUBLE, t_28 DOUBLE, xs_28_h1 DOUBLE, xs_28_h2 DOUBLE",
                  [("quality_cash", "all", 0.4, 2.5, 0.3, 0.5, 2.0, 3.0, 1.0, 2.0), ("bad_lane", "all", -0.2, -0.5, -0.1, -0.3, -1.0, -1.0, -0.5, -1.5)]),
    })
    _db(pack / "call_audit" / "call_audit.duckdb", {
        "discovery": ("source VARCHAR, tag VARCHAR, n_entries INTEGER, fx_7_mean DOUBLE, t_7 DOUBLE, fx_28_mean DOUBLE, t_28 DOUBLE",
                      [("pack_list", "radar50", 1200, -0.7, -1.0, -4.2, -1.3)]),
        "calib_decile": ("era VARCHAR, decile DOUBLE, n INTEGER, fx_28_mean DOUBLE", [("all", 10.0, 2700, -1.15)]),
    })
    _db(pack / "alpha_model" / "alpha_model.duckdb", {"state": ("horizon VARCHAR, state VARCHAR, ic_mean DOUBLE", [("28d", "DEGRADED", 0.03)])})
    _db(pack / "deterioration" / "deterioration.duckdb", {
        "names": ("symbol VARCHAR, cnt_cell VARCHAR, cnt_fx_28d_mean DOUBLE, cnt_fx_28d_t DOUBLE", [("NYSE:N0", "dd 20-35 | 0", 2.0, 2.5)]),
    })
    return pack, store


class EvidenceScanTests(unittest.TestCase):
    def test_classes_need_two_groups_and_records_decide_the_status(self):
        from generic_utils.evidence_scan import build_evidence_scan, load_recipe, write_evidence_scan

        with tempfile.TemporaryDirectory() as tmp:
            pack, store = _fixture(Path(tmp))
            recipe = load_recipe()
            recipe["baskets"]["root"] = str(Path(tmp) / "no_baskets")
            recipe["outside_flow"]["path"] = str(Path(tmp) / "no_flow.duckdb")
            recipe["profile"]["from"] = ""
            payload = build_evidence_scan(pack, recipe, store=store, floor=1e9, ids=["NYSE:N0"])
            names = {r["symbol"]: r for r in payload["names"]}
            n0, n1, n9 = names["NYSE:N0"], names["NYSE:N1"], names["NYSE:N9"]
            # N0: gm, sloan (ttm and fy count once), the quality_cash lane (cash quality) and the deterioration cell (state)
            self.assertEqual(n0["backed_up_mid"], 4)
            self.assertEqual(n0["groups_up_mid"], "cash_quality,state")
            self.assertEqual(n0["class_mid"], "BACKED_UP")
            # N1 has the same cash-quality reads but no second group: not a class
            self.assertEqual(n1["groups_up_mid"], "cash_quality")
            self.assertNotEqual(n1["class_mid"], "BACKED_UP")
            # a long lane whose own record is negative reads CONTRA; a decile in a DEGRADED state is untrusted
            self.assertIn("L:bad_lane", n0["contra"])
            self.assertEqual(n0["untrusted_n"], 1)
            reads = [r for r in payload["reads"] if r["symbol"] == "NYSE:N0" and r["horizon"] == "mid"]
            fcf = [r for r in reads if r["code"] == "fcf_g"]
            self.assertEqual(fcf[0]["status"], "IND_DRIVEN")          # the industry-neutral IC has the other sign
            lst = [r for r in reads if r["code"] == "list:radar50"]
            self.assertEqual((lst[0]["direction"], lst[0]["status"]), ("down", "WEAK"))   # our record of the list, t under 2
            # N9: the worst quality, backed down in one group only, and illiquid (log dollar volume of $1M)
            self.assertEqual(n9["backed_dn_mid"], 2)
            self.assertNotEqual(n9["class_mid"], "BACKED_DOWN")
            self.assertIn("ILLIQUID", n9["quality"])
            self.assertIn("SPLIT_RECENT", names["NYSE:N2"]["quality"])
            self.assertIn("THIN_ANALYSTS", n1["quality"])
            self.assertEqual((n0["up_t1_pct"], n0["risk_kill_pct"]), (10.0, 10.0))
            screens = {(s["screen"], s["symbol"]) for s in payload["screens"]}
            self.assertIn(("long_mid", "NYSE:N0"), screens)
            self.assertIn(("book", "NYSE:N0"), screens)
            out = write_evidence_scan(payload, Path(tmp) / "out", recipe)
            self.assertTrue(Path(out["duckdb"]).exists())
            self.assertIn("BACKED READS mid", Path(out["highlights"]).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
