from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

COLS = ["exchange", "name", "description", "country", "type", "industry", "sector", "market_cap_basic", "close", "SMA50",
        "SMA200", "price_52_week_high", "price_target_1y", "Perf.1M", "Perf.3M", "change", "ATRP"]


def _names(day: int) -> list[tuple]:
    """(exchange, name, desc, country, type, industry, mcap, close, m1). Europe software rises 10% between the first two
    checkpoints, autos are flat, XETR:SPL splits 2:1 (close halves, market cap does not)."""
    up = 1.1 if day >= 6 else 1.0
    split = 0.5 if day >= 6 else 1.0
    rows = []
    for i in range(4):
        rows.append(("NYSE", f"USW{i}", f"US Soft {i} Inc", "United States", "stock", "Software", 10e9, 100.0, 3.0))
        rows.append(("XETR", f"EUS{i}", f"Euro Soft {i} AG", "Germany", "stock", "Software", 10e9, 100.0 * up, 8.0))
    for i in range(3):
        rows.append(("EURONEXT", f"EUA{i}", f"Euro Auto {i} SA", "France", "stock", "Autos", 10e9, 50.0, 2.0))
    rows.append(("XETR", "SPL", "Split Auto AG", "Germany", "stock", "Autos", 10e9, 50.0 * split, 2.0))
    rows.append(("NYSE", "EUS0Y", "Euro Soft 0 SE", "Germany", "dr", "Software", 10e9, 30.0, 8.0))   # the US line of XETR:EUS0
    rows.append(("OTC", "FORX", "Foreign Line Ltd", "Japan", "stock", "Software", 10e9, 5.0, 1.0))    # excluded venue
    rows.append(("ZZX", "ODD", "Odd Exchange Co", "Nowhere", "stock", "Software", 10e9, 5.0, 1.0))    # not mapped -> other
    rows.append(("XETR", "TINY", "Tiny AG", "Germany", "stock", "Software", 1e8, 5.0, 50.0))          # under the floor
    return rows


def _make_root(root: Path, days: int = 11) -> list[Path]:
    import duckdb

    paths = []
    for d in range(1, days + 1):
        folder = root / f"{d:02d}_12_2026"
        folder.mkdir(parents=True)
        path = folder / f"tradingview_all_fields_{d:02d}_12_2026.duckdb"
        con = duckdb.connect(str(path))
        con.execute("CREATE TABLE run_metadata (run_id VARCHAR, created_at_utc TIMESTAMP)")
        con.execute("INSERT INTO run_metadata VALUES (?, ?)", [f"run_{d:02d}", f"2026-12-{d:02d} 20:00:00"])
        con.execute("CREATE TABLE all_fields_rows (run_id VARCHAR, " + ", ".join(f'"{c}" VARCHAR' for c in COLS) + ")")
        for ex, nm, desc, country, typ, ind, mcap, close, m1 in _names(d):
            con.execute("INSERT INTO all_fields_rows VALUES (" + ", ".join("?" * (len(COLS) + 1)) + ")",
                        [f"run_{d:02d}", ex, nm, desc, country, typ, ind, "Technology" if ind == "Software" else "Consumer",
                         str(mcap), str(close), str(close * 0.95), str(close * 0.9), str(close * 1.2), str(close * 1.3), str(m1),
                         str(m1 * 2), "0.5", "2.0"])
        con.close()
        paths.append(path)
    return paths


def _recipe() -> dict:
    from generic_utils.region_radar import load_recipe

    rec = load_recipe()
    rec["cell_min_names"] = 3
    rec["history"] = {"step_files": 5, "horizons_files": [5], "prev_files": 5, "path_points": 3, "split_guard_pp": 30, "clip_pct": 60}
    rec["record"] = {"signals": ["xs_m1"], "quantiles": 2, "min_cells_per_date": 2}
    return rec


class RegionMapTest(unittest.TestCase):
    def test_maps_excluded_unmapped_and_names(self) -> None:
        from generic_utils.region_radar import exchange_maps, norm_company, region_of

        maps = exchange_maps(_recipe())
        self.assertEqual(region_of("xetr", maps), "europe")
        self.assertEqual(region_of("OTC", maps), "(excluded)")
        self.assertEqual(region_of("ZZX", maps), "other")
        self.assertEqual(norm_company("Taiwan Semiconductor Manufacturing Co., Ltd."),
                         norm_company("Taiwan Semiconductor Manufacturing Company Ltd."))
        self.assertEqual(norm_company("Novo Nordisk A/S Class B"), norm_company("Novo Nordisk A/S"))
        self.assertNotEqual(norm_company("Taiwan Semiconductor Co., Ltd."), norm_company("Taiwan Semiconductor Manufacturing Co."))


class RegionRadarTest(unittest.TestCase):
    def test_snapshot_history_record_and_coverage(self) -> None:
        from generic_utils.region_radar import build_region_radar, highlight_lines

        rec = _recipe()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "af"
            paths = _make_root(root)
            out = build_region_radar(paths[-1], recipe=rec, root=root)
            lines = highlight_lines(out, rec)

        spec = out["spec"]
        self.assertEqual(spec["run_id"], "run_11")
        self.assertEqual([p["as_of"] for p in spec["history"]["points"]], ["2026-12-01", "2026-12-06", "2026-12-11"])
        regions = {r["key"]: r for r in out["regions"] if r["level"] == "region"}
        self.assertEqual(regions["europe"]["n"], 8)                       # TINY under the floor, OTC excluded
        self.assertEqual(regions["us"]["n"], 4)                           # the receipt (type dr) is not a US stock
        self.assertEqual(regions["other"]["n"], 1)                        # the unmapped exchange is read, not dropped
        self.assertAlmostEqual(regions["europe"]["cw_m1"], 5.0)           # (4 x 8 + 4 x 2) / 8
        self.assertAlmostEqual(regions["europe"]["m1_vs_us"], 2.0)

        cells = {(c["region"], c["key"]): c for c in out["cells"]}
        soft = cells[("europe", "Software")]
        self.assertAlmostEqual(soft["xs_m1"], 3.0)
        self.assertAlmostEqual(soft["us_cw_m1"], 3.0)
        self.assertAlmostEqual(soft["vs_us_m1"], 5.0)
        self.assertAlmostEqual(soft["top_w"], 25.0)
        self.assertAlmostEqual(soft["xs_m1_prev"], 3.0)
        self.assertEqual(soft["d_xs_m1"], 0.0)

        names = {n["symbol"]: n for n in out["names"]}
        self.assertNotIn("NYSE:USW0", names)                              # the US is the pack's; names are non-US by default
        self.assertNotIn("OTC:FORX", names)
        self.assertEqual(names["XETR:EUS0"]["us_line"], "NYSE:EUS0Y")
        self.assertIsNone(names["XETR:EUS1"]["us_line"])
        self.assertIsNotNone(names["XETR:EUS0"]["kill_px"])
        self.assertAlmostEqual(names["XETR:EUS0"]["pt_up"], 30.0, places=1)

        rec_rows = [r for r in out["record"] if r["grp"] == "europe" and r["h"] == 5]
        q = {r["q"]: r for r in rec_rows}
        # first checkpoint: software +10% vs autos 0% (the split name dropped by the guard): region = 40 / 7
        self.assertAlmostEqual(q["2"]["date_mean_fx"], round((10 - 40 / 7) / 2, 2), places=2)
        self.assertAlmostEqual(q["1"]["date_mean_fx"], round((0 - 40 / 7) / 2, 2), places=2)
        self.assertGreater(q["Q2-Q1"]["date_mean_fx"], 0)
        dropped = {d["h"]: d for d in spec["history"]["dropped"]}
        self.assertEqual(dropped[5]["dropped"], 1)                        # XETR:SPL's split between the first two checkpoints

        cov = {r["region"]: r for r in out["coverage"]}
        self.assertEqual(cov["(excluded)"]["all_fields"], 1)
        self.assertEqual(cov["europe"]["all_fields"], 8)
        self.assertIsNone(cov["europe"]["prediction"])                    # no pack: the layer was not found
        self.assertEqual([u["exchange"] for u in spec["coverage"]["unmapped"]], ["ZZX"])
        self.assertTrue(any(line.startswith("Coverage") for line in lines))

    def test_no_history(self) -> None:
        from generic_utils.region_radar import build_region_radar

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "af"
            paths = _make_root(root, days=3)
            out = build_region_radar(paths[-1], recipe=_recipe(), root=root, history=False)
        self.assertEqual(out["record"], [])
        self.assertIsNone(out["cells"][0]["xs_m1_prev"])
        self.assertEqual(out["spec"]["history"]["n_points"], 0)


if __name__ == "__main__":
    unittest.main()
