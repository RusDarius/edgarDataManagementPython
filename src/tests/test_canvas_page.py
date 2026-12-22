import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


class TestCanvasPage(unittest.TestCase):
    def _spec(self, **overrides):
        spec = {
            "name": "unit-20261022",
            "tabs": [
                {
                    "label": "Plan",
                    "blocks": [
                        {
                            "type": "table",
                            "title": "Actions",
                            "headers": ["Symbol", "Action", "rr", "zz_unknown"],
                            "rows": [["MU", "TRIM", 1.23456, "x"], ["SNDK", "ODD_CODE", 2, "y"]],
                        }
                    ],
                }
            ],
            "ledger": {"auto": True},
        }
        spec.update(overrides)
        return spec

    def test_auto_ledger_pulls_standing_meanings_and_warns_on_gaps(self):
        from generic_utils.canvas_page import build_page

        page = build_page(self._spec(), base_dir=Path("."))
        keys = {row[0] for group in page["ledger"] for row in group["rows"]}
        self.assertIn("rr", keys)
        self.assertIn("TRIM", keys)
        joined = " ".join(page["warnings"])
        self.assertIn("zz_unknown", joined)
        self.assertIn("ODD_CODE", joined)
        # Bare tickers in a free-text column are not coded values.
        self.assertNotIn("'MU'", joined)
        self.assertEqual(page["tabs"][0]["blocks"][0]["rows"][0][2], "1.23")

    def test_page_ledger_entry_overrides_standard(self):
        from generic_utils.canvas_page import build_page

        spec = self._spec(ledger={"auto": True, "entries": [{"group": "Page", "rows": [["rr", "Page meaning."]]}]})
        page = build_page(spec, base_dir=Path("."))
        rr_rows = [row for group in page["ledger"] for row in group["rows"] if row[0] == "rr"]
        self.assertEqual(rr_rows, [["rr", "Page meaning."]])

    def test_mesh_cells_are_explained_by_their_letters(self):
        from generic_utils.canvas_page import build_page

        spec = self._spec(tabs=[{"label": "Base", "blocks": [
            {"type": "table", "headers": ["Symbol", "Mesh"], "rows": [["MU", "FCPD"], ["SNDK", "-"]]}]}])
        page = build_page(spec, base_dir=Path("."))
        self.assertEqual([w for w in page["warnings"] if "FCPD" in w or "letter" in w], [])
        keys = {row[0] for group in page["ledger"] for row in group["rows"]}
        self.assertTrue({"F", "C", "P", "D"} <= keys)

    def test_a_second_ledger_tab_is_rejected(self):
        from generic_utils.canvas_page import build_page

        spec = self._spec(tabs=[{"label": "Ledger", "blocks": []}])
        with self.assertRaises(ValueError):
            build_page(spec, base_dir=Path("."))

    def test_csv_source_where_sort_limit_extra_and_tone(self):
        from generic_utils.canvas_page import build_page

        with TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "radar.csv"
            csv_path.write_text(
                "symbol,left,rr\nNASDAQ:MU,40,2.5\nNASDAQ:SNDK,10,9.0\nNYSE:FSLR,30,3.5\nNYSE:JD,50,\n",
                encoding="utf-8",
            )
            spec = self._spec(
                tabs=[
                    {
                        "label": "Radar",
                        "blocks": [
                            {
                                "type": "table",
                                "source": {"csv": "radar.csv"},
                                "where": "left>=25",
                                "sort": "-rr",
                                "limit": 2,
                                "columns": ["symbol", "left", "rr"],
                                "extra": {"NYSE:FSLR": {"Course": "NEW"}},
                                "extra_columns": ["Course"],
                                "tone_field": "Course",
                                "tone_map": {"NEW": "good"},
                            }
                        ],
                    }
                ]
            )
            page = build_page(spec, base_dir=Path(tmp))
        table = page["tabs"][0]["blocks"][0]
        self.assertEqual([r[0] for r in table["rows"]], ["NYSE:FSLR", "NASDAQ:MU"])
        self.assertEqual(table["headers"], ["symbol", "left", "rr", "Course"])
        self.assertEqual(table["rows"][0][3], "NEW")
        self.assertEqual(table["tones"], ["good", None])
        self.assertEqual(table["spec"]["n_loaded"], 4)
        self.assertEqual(table["spec"]["where"][0]["field"], "left")

    def test_write_page_writes_html_with_one_ledger_and_index(self):
        from generic_utils.canvas_page import write_page

        with TemporaryDirectory() as tmp:
            spec_path = Path(tmp) / "unit-20261022.json"
            spec_path.write_text(json.dumps(self._spec()), encoding="utf-8")
            payload = write_page(spec_path)
            html_text = Path(payload["html"]).read_text(encoding="utf-8")
            self.assertTrue(Path(payload["index"]).exists())
        self.assertEqual(payload["tabs"], ["Plan", "Ledger"])
        self.assertEqual(html_text.count('id="ledger"'), 1)
        self.assertIn("<title>unit-20261022</title>", html_text)

    def test_grid_headers_carry_the_resize_edge(self):
        from generic_utils.canvas_page import build_page, render_html

        doc = render_html(build_page(self._spec(), base_dir=Path(".")))
        # the page script adds one resize edge per header, hides a column dragged past its left edge, keeps widths
        for marker in ("className='rz'", "function widths(t)", "function endResize()", "setHidden(t,r.th,true)",
                       "w:Object.fromEntries(t._w)", "tr.hdr th .rz{"):
            self.assertIn(marker, doc)

    def test_grid_script_reads_placeholders_as_empty_and_locks_columns(self):
        from generic_utils.canvas_page import TABLE_HOWTO, build_page, render_html

        doc = render_html(build_page(self._spec(), base_dir=Path(".")))
        # "—" (the empty-cell placeholder) must not count as text when a column is typed, sorted, summarised or
        # filtered: a numeric column with gaps keeps Heat and Stats (16 Dec 2026: val_vs_ind with 9 of 22 empty)
        for marker in ("NIL=s=>!s||s==='—'", "if(NIL(s))continue;", "rk=(s,v)=>v!==null?0:NIL(s)?2:1",
                       ".filter(s=>!NIL(s))"):
            self.assertIn(marker, doc)
        # right-click column menu with locks kept in the saved layout, a locked header never drags
        for marker in ("addEventListener('contextmenu'", "function colMenu(t,th,x,y)", "function pin(t)",
                       "lock:(t._lock||[]).map(c=>c._key)", "(t._lock||[]).includes(th))return;", ".cmenu{", "th.lk::before"):
            self.assertIn(marker, doc)
        self.assertIn("Column menu / lock", [row[0] for row in TABLE_HOWTO])

    def test_upgrade_page_assets_swaps_only_style_and_script(self):
        import os

        from generic_utils import canvas_page as cp

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            current = cp.render_html(cp.build_page(self._spec(), base_dir=Path(".")))
            old = current.replace(cp._JS, "/*old script*/").replace(cp._CSS, "/*old style*/")
            day = root / "20261020" / "0900_full"
            day.mkdir(parents=True)
            (day / "unit-20261020.html").write_text(old, encoding="utf-8")
            (day / "fresh-20261020.html").write_text(current, encoding="utf-8")
            (day / "nogrid-20261020.html").write_text('<body data-page="x"><style></style><script></script></body></html>',
                                                       encoding="utf-8")
            (root / "index.html").write_text(old, encoding="utf-8")
            os.utime(day / "unit-20261020.html", (1_700_000_000, 1_700_000_000))

            dry = cp.upgrade_page_assets(root, apply=False)
            self.assertEqual(dry["counts"], {"upgraded": 1, "current": 1, "skipped": 1})
            self.assertEqual((day / "unit-20261020.html").read_text(encoding="utf-8"), old)

            rep = cp.upgrade_page_assets(root)
            self.assertEqual(rep["upgraded"], ["20261020/0900_full/unit-20261020.html"])
            self.assertEqual(rep["skipped"][0]["reason"], "no grid")
            new = (day / "unit-20261020.html").read_text(encoding="utf-8")
            self.assertEqual(new, current)  # tables and text untouched, assets current
            self.assertEqual(int((day / "unit-20261020.html").stat().st_mtime), 1_700_000_000)  # index order kept
            self.assertEqual((root / "index.html").read_text(encoding="utf-8"), old)
            self.assertFalse(list(root.rglob("*.tmp")))
            self.assertEqual(cp.upgrade_page_assets(root)["counts"]["upgraded"], 0)  # idempotent


if __name__ == "__main__":
    unittest.main()
