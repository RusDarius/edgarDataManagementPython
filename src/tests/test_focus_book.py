import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


def _wide(rows):
    import pandas as pd

    base = {"symbol": None, "ind": "", "seg": "OUTSIDE", "oil": 0, "mcap_b": 10.0, "book_usd": None, "m1": 0.0, "w": 0.0, "m3": 0.0,
            "vs50": 1.0, "rsi": 50.0, "eps_rev_3m": 0.0, "rev_yoy": 5.0, "fcf_margin": 5.0, "opm": 10.0, "peer_gap_pct": -5.0,
            "dec_28d": 5.0, "pred_28d": 0.0, "earn_days": 60.0, "warn_level": None, "det": "-", "avoid": None, "lens": "-", "n_lens": 0,
            "stretch": "-", "n_stretch": 0, "qv_lane": None, "pt_up": 20.0, "close": 100.0, "earn_date": None}
    return pd.DataFrame([{**base, **r} for r in rows])


RECIPE = {
    "universe": {"exchanges": ["NASDAQ", "NYSE"], "mcap_b_min": 3},
    "segments": {"default": "OUTSIDE", "rules": [{"seg": "CHIPS", "themes": ["chips"]}], "ai": ["CHIPS"]},
    "profile": {"no_oil": True, "short_exclude_industries": ["Biotechnology"], "miner_industries": []},
    "lanes": {
        "segment_lanes": [{"key": "ai", "label": "AI", "where": "seg = 'CHIPS'", "top": 5, "absorbs": True},
                          {"key": "outside_ai", "label": "Outside", "where": "seg = 'OUTSIDE' AND oil = 0", "top": 5}],
        "industry": {"min_names": 3, "top_priced_up": 2, "top_unpriced": 1, "members_top": 3, "overlap_skip": 0.5,
                     "why": {"T_share_over50": 0.6, "R_med_eps_rev_3m": 3, "M_med_dec_28d": 7, "Q_med_fcf_margin": 10, "Q_med_opm": 15,
                             "V_med_peer_gap": 0, "C_share_print_21d": 0.3}, "support_letters": "RMQVC"},
        "measured": {"top": 2},
        "max_tabs": 8,
    },
    "focus_set": {"long": {"mcap_b_min": 5, "max_det": 1, "min_pt_up": 15, "min_lens_with_q": 4, "min_dec_alt": 9, "min_lens_alt": 4,
                           "qv_lanes": ["LONG_DEEP_QV"]},
                  "basic": {"mcap_b_min": 5, "max_det": 1}, "catalyst": {"days": 14, "top": 2, "mcap_b_min": 5, "max_det": 1},
                  "shorts": {"stretch_cut": {"top": 5, "mcap_b_min": 3}, "rich_above_street": {"top": 5, "mcap_b_min": 3},
                             "structural": {"top": 5, "mcap_b_min": 5, "max_dec": 3}},
                  "plan_courses_skip": ["PASS"]},
    "tickets": {"size_usd": 2500, "swing_target_pct": 10, "swing_stop_pct": 7, "support_window_pct": [2, 15],
                "short_high_window_pct": [2, 12], "short_50d_min_gap_pct": 3, "short_stop_pct": 10},
}


def _day_rows():
    rows = []
    # Restaurants: priced up with model support (T + M)
    for i in range(4):
        rows.append({"symbol": f"NYSE:R{i}", "ind": "Restaurants", "m1": 8.0, "w": 2.0, "vs50": 5.0, "dec_28d": 8.0, "pred_28d": 3.0 - i})
    # Telecom: estimates up, price down (UNPRICED)
    for i in range(3):
        rows.append({"symbol": f"NASDAQ:T{i}", "ind": "Telecom", "m1": -4.0, "vs50": -2.0, "eps_rev_3m": 7.0, "pred_28d": 1.0})
    # Semis: priced up but inside the AI segment (absorbed)
    for i in range(3):
        rows.append({"symbol": f"NASDAQ:C{i}", "ind": "Semiconductors", "seg": "CHIPS", "m1": 9.0, "vs50": 4.0, "eps_rev_3m": 9.0, "pred_28d": 2.0})
    # Oil: priced up, never tabbed
    for i in range(3):
        rows.append({"symbol": f"NYSE:O{i}", "ind": "Integrated Oil", "oil": 1, "m1": 12.0, "vs50": 6.0, "dec_28d": 9.0})
    # Flat filler so the floor's median month sits near 0
    for i in range(12):
        rows.append({"symbol": f"NYSE:F{i}", "ind": "Filler", "m1": 0.0, "vs50": -1.0})
    return rows


class TestFocusBookLanes(unittest.TestCase):
    def test_letters_sql_orders_letters_and_counts(self):
        from generic_utils.focus_book import letters_sql

        expr, count = letters_sql([{"letter": "Q", "sql": "x > 1"}, {"letter": "R", "sql": "y > 1"}])
        self.assertIn("'Q'", expr)
        self.assertTrue(expr.index("'Q'") < expr.index("'R'"))
        self.assertIn("'-'", expr)
        self.assertEqual(count.count("THEN 1"), 2)

    def test_segment_case_uses_themes_and_bare_ids(self):
        from generic_utils.focus_book import segment_case

        recipe = {"segments": {"default": "OUTSIDE", "rules": [{"seg": "HYPERSCALER", "themes": ["h"], "ids": ["GOOG"]},
                                                               {"seg": "CHIPS", "themes": ["c"]}]}}
        sql = segment_case(recipe, {"h": {"ids": ["MSFT"]}, "c": {"industries": ["Semiconductors"], "ids": ["NASDAQ:AMAT"]}})
        self.assertIn("'GOOG'", sql)
        self.assertIn("'MSFT'", sql)
        self.assertIn("'AMAT'", sql)  # exchange stripped: matched on the ticker part
        self.assertIn("b.ind IN ('Semiconductors')", sql)
        self.assertTrue(sql.strip().endswith("ELSE 'OUTSIDE' END"))
        self.assertLess(sql.index("HYPERSCALER"), sql.index("CHIPS"))

    def test_industry_lanes_kinds_and_why(self):
        from generic_utils.focus_book import industry_lanes

        lanes = {r["ind"]: r for r in industry_lanes(_wide(_day_rows()), RECIPE)}
        self.assertEqual(lanes["Restaurants"]["kind"], "PRICED_UP")
        self.assertIn("T", lanes["Restaurants"]["why"])
        self.assertIn("M", lanes["Restaurants"]["why"])
        self.assertEqual(lanes["Telecom"]["kind"], "UNPRICED")
        self.assertIn("R", lanes["Telecom"]["why"])
        self.assertNotIn("Filler", [k for k, v in lanes.items() if v["kind"]])  # flat tape, no letters
        self.assertIn("Restaurants:", lanes["Restaurants"]["why_text"])

    def test_discover_lanes_tabs_absorb_ai_and_skip_oil(self):
        from generic_utils.focus_book import discover_lanes

        with TemporaryDirectory() as tmp:
            lanes, members, tabs = discover_lanes(_wide(_day_rows()), RECIPE, pack=Path(tmp), themes={})
        by = {r["lane_key"]: r for r in lanes}
        tabbed = [r["lane_key"] for r in lanes if r["tab"]]
        self.assertEqual(tabbed[:2], ["ai", "outside_ai"])
        self.assertIn("ind_restaurants", tabbed)
        self.assertIn("ind_telecom", tabbed)
        self.assertFalse(by["ind_semiconductors"]["tab"])  # inside the AI tab
        self.assertIn("inside the ai tab", by["ind_semiconductors"]["note"])
        self.assertFalse(by["ind_integrated_oil"]["tab"])  # profile no_oil
        self.assertLess(tabbed.index("ind_restaurants"), tabbed.index("ind_telecom"))  # priced up before unpriced
        self.assertEqual(members["ind_restaurants"], {f"NYSE:R{i}" for i in range(4)})
        self.assertEqual(sorted(r["lane_no"] for r in lanes), list(range(1, len(lanes) + 1)))

    def test_custom_lane_gets_first_tab(self):
        from generic_utils.focus_book import discover_lanes, parse_lane_arg

        custom = [parse_lane_arg("my lane|Rev ups|eps_rev_3m >= 5")]
        with TemporaryDirectory() as tmp:
            lanes, members, tabs = discover_lanes(_wide(_day_rows()), RECIPE, pack=Path(tmp), themes={}, custom=custom)
        self.assertEqual(lanes[0]["lane_key"], "my_lane")
        self.assertEqual(lanes[0]["kind"], "CUSTOM")
        self.assertTrue(lanes[0]["tab"])
        self.assertEqual(members["my_lane"], {"NASDAQ:T0", "NASDAQ:T1", "NASDAQ:T2", "NASDAQ:C0", "NASDAQ:C1", "NASDAQ:C2"})
        with self.assertRaises(ValueError):
            parse_lane_arg("no where|label")

    def test_lane_tags_and_screens(self):
        from generic_utils.focus_book import lane_screens, lane_tags

        tags = lane_tags(["NYSE:A", "NYSE:B"], {"ai": {"NYSE:A"}, "ind_retail": {"NYSE:A", "NYSE:B"}}, ["ai", "ind_retail"])
        self.assertEqual(tags["NYSE:A"], "[ai] [ind_retail]")
        self.assertEqual(tags["NYSE:B"], "[ind_retail]")
        self.assertNotIn("[ai]", tags["NYSE:B"])  # the bracket keeps 'ai' from matching 'retail'
        screens = lane_screens([{"lane_key": "ai", "lane_label": "AI", "kind": "SEGMENT", "tab": True, "lane_no": 1, "why_text": "w"},
                                {"lane_key": "ind_x", "lane_label": "X", "kind": "PRICED_UP", "tab": False, "lane_no": 2},
                                {"lane_key": "ind_y", "lane_label": "Y", "kind": "PRICE_ONLY", "tab": False, "lane_no": 3}])
        self.assertEqual([s["filter_val"] for s in screens], ["[ai]", "[ind_x]"])
        self.assertTrue(all(s["filter_col"] == "lanes" and s["group"] == "Lane" for s in screens))


class TestFocusBookSetAndTickets(unittest.TestCase):
    def test_focus_set_roles_filters_and_core(self):
        from generic_utils.focus_book import discover_lanes, focus_set

        rows = _day_rows() + [
            {"symbol": "NASDAQ:HELD", "book_usd": 5000.0},
            {"symbol": "NYSE:PLN", "ind": "Filler"},
            {"symbol": "NYSE:SHRT", "ind": "Software", "stretch": "SAE", "rsi": 80.0},
            {"symbol": "NYSE:BIO", "ind": "Biotechnology", "stretch": "SE"},
            {"symbol": "NYSE:CAT1", "ind": "Filler", "earn_days": 3.0, "pred_28d": 9.0},
            {"symbol": "NASDAQ:CORE", "ind": "Semiconductors", "seg": "CHIPS", "warn_level": "WARN_STRONG", "pred_28d": -5.0},
        ]
        wide = _wide(rows)
        recipe = json.loads(json.dumps(RECIPE))
        recipe["lanes"]["segment_lanes"][0]["core_ids"] = ["NASDAQ:CORE"]
        with TemporaryDirectory() as tmp:
            lanes, members, tabs = discover_lanes(wide, recipe, pack=Path(tmp), themes={})
        judgment = {"courses": {"NYSE:PLN": {"Course": "WATCH"}, "NYSE:F0": {"Course": "PASS"}, "NYSE:F1": {"Course": "SHORT (alt)"}}}
        got = {r["symbol"]: r for r in focus_set(wide, lanes, members, tabs, recipe, judgment=judgment)}
        self.assertEqual(got["NASDAQ:HELD"]["role"], "book")
        self.assertEqual(got["NYSE:PLN"]["role"], "plan")
        self.assertNotIn("NYSE:F0", got)  # PASS is skipped
        self.assertEqual(got["NYSE:F1"]["role"], "short")
        self.assertEqual(got["NYSE:CAT1"]["role"], "catalyst")
        self.assertEqual(got["NYSE:SHRT"]["role"], "short")
        self.assertNotIn("NYSE:BIO", got)  # drug names are not shorted on stretch
        self.assertEqual(got["NASDAQ:CORE"]["role"], "long")  # core kept in whatever the filter says
        self.assertIn("core name kept in", got["NASDAQ:CORE"]["rule"])
        # Dynamic lanes fill with the basic filter: Restaurants names enter although they lack the quality letters.
        self.assertEqual(sum(1 for r in got.values() if r.get("lane") == "ind_restaurants"), 3)
        self.assertFalse(any(s.startswith("NYSE:O") for s in got))  # oil never in the long set

    def test_judgment_kills(self):
        from generic_utils.focus_book import judgment_kills

        j = {"courses": {"A:X": {"Reason": "HOLD. Kill 494.69 on a close."}, "A:Y": {"Kill": 12.5, "Reason": "kill 1"},
                         "A:Z": {"Reason": "kill a close under 72.00 = about -$1.6k"}, "A:W": {"Reason": "no level"}}}
        self.assertEqual(judgment_kills(j), {"A:X": 494.69, "A:Y": 12.5, "A:Z": 72.0})

    def test_make_tickets_long_short_and_held(self):
        from generic_utils.focus_book import make_tickets

        wide = _wide([{"symbol": "NYSE:L", "close": 100.0, "book_usd": 3000.0}, {"symbol": "NYSE:S", "close": 50.0}])
        levels = {"NYSE:L": {"first_target": 110.0, "street_px": 130.0, "bounce_kill": 90.0, "bounce_high": 97.0, "close": 100.0}}
        swing = {"NYSE:L": {"sma20": 95.0, "sma50": 92.0}, "NYSE:S": {"high_4w": 54.0, "sma50": 45.0}}
        fset = [{"symbol": "NYSE:L", "seg": "CHIPS", "role": "book"}, {"symbol": "NYSE:S", "seg": "OUTSIDE", "role": "short"}]
        recipe = dict(RECIPE)
        tix = make_tickets(fset, wide, levels, swing, recipe, kills={"NYSE:L": 85.0})
        labels = {(t["symbol"], t["label"]): t for t in tix}
        self.assertEqual(labels[("NYSE:L", "hold to T1")]["kill"], 85.0)  # the judgment's kill on a held line
        self.assertEqual(labels[("NYSE:L", "hold to T1")]["size_usd"], 3000)
        self.assertEqual(labels[("NYSE:L", "mark to T1")]["kill"], 90.0)
        self.assertEqual(labels[("NYSE:L", "band to T1")]["limit"], 97.0)
        self.assertAlmostEqual(labels[("NYSE:L", "swing +10% at support")]["limit"], 97.0)  # highest support 2-15% under
        self.assertEqual(labels[("NYSE:L", "swing +10% at the mark")]["cluster"], "ai")
        self.assertAlmostEqual(labels[("NYSE:S", "short swing at the mark")]["target"], 45.0)
        self.assertAlmostEqual(labels[("NYSE:S", "short at the 4-week high")]["limit"], 54.0)
        self.assertAlmostEqual(labels[("NYSE:S", "short to the 50-day (+10% stop)")]["kill"], 55.0)

    def test_clean_records_drops_nan_text(self):
        import pandas as pd

        from generic_utils.focus_book import clean_records

        rows = clean_records(pd.DataFrame([{"a": float("nan"), "b": "nan", "c": "x", "d": 1.5}]))
        self.assertEqual(rows, [{"a": None, "b": None, "c": "x", "d": 1.5}])


class TestCanvasTemplateHooks(unittest.TestCase):
    def test_repeat_tab_from_csv_and_judgment(self):
        from generic_utils.canvas_page import render_template

        with TemporaryDirectory() as tmp:
            src = Path(tmp) / "lanes.csv"
            src.write_text("lane_key,lane_label,tab\nai,AI lane,1\nind_x,Industry X,1\n", encoding="utf-8")
            template = {"name": "t-{DAY}", "page_key": "fb", "tabs": [
                {"label": "{row.lane_label}", "repeat": {"source": {"csv": src.as_posix()}},
                 "blocks": [{"type": "callout", "from": "pages.fb.lane_reads.{row.lane_key}"}, {"type": "text", "text": "key {row.lane_key}"}]},
                {"label": "{row.label}", "repeat": {"from": "pages.fb.extra_tabs"}, "blocks": [{"type": "text", "text": "{row.read_text} {DAY}"}]},
                {"label": "Gone", "repeat": {"source": {"csv": (Path(tmp) / "missing.csv").as_posix()}}, "blocks": [{"type": "text", "text": "x"}]},
            ]}
            judgment = {"pages": {"fb": {"lane_reads": {"ai": {"title": "AI read", "text": "t", "tone": "info"}},
                                         "extra_tabs": [{"label": "Scan A", "read_text": "read"}]}}}
            spec = render_template(template, pack=tmp, day="20261202", judgment=judgment)
        labels = [t["label"] for t in spec["tabs"]]
        self.assertEqual(labels, ["AI lane", "Industry X", "Scan A"])
        ai = spec["tabs"][0]["blocks"]
        self.assertEqual(ai[0]["title"], "AI read")
        self.assertEqual(ai[1]["text"], "key ai")
        self.assertEqual([b["type"] for b in spec["tabs"][1]["blocks"]], ["text"])  # no read for ind_x: callout dropped
        self.assertEqual(spec["tabs"][2]["blocks"][0]["text"], "read 20261202")  # {DAY} substituted after the expansion

    def test_screens_from_and_hide_empty(self):
        from generic_utils.canvas_page import build_page, render_template

        with TemporaryDirectory() as tmp:
            data = Path(tmp) / "names.csv"
            data.write_text("symbol,lanes,grp\nNYSE:A,[ai],today\nNYSE:B,[ind_x],today\n", encoding="utf-8")
            scr = Path(tmp) / "screens.csv"
            scr.write_text("label,group,filter_col,filter_val,explain\nAI lane,Lane,lanes,[ai],why\n", encoding="utf-8")
            template = {"name": "t-{DAY}", "tabs": [{"label": "Main", "blocks": [
                {"type": "table", "title": "Names", "source": {"csv": data.as_posix()}, "columns": ["symbol", "lanes"],
                 "screens_from": {"source": {"csv": scr.as_posix()}}},
                {"type": "table", "title": "Empty group", "source": {"csv": data.as_posix()}, "where": "grp==none", "hide_empty": True},
            ]}], "ledger": {"auto": False}}
            spec = render_template(template, pack=tmp, day="20261202", judgment={})
            table = spec["tabs"][0]["blocks"][0]
            self.assertEqual(table["screens"], [{"label": "AI lane", "filters": {"lanes": "[ai]"}, "group": "Lane", "explain": "why"}])
            page = build_page(spec, base_dir=Path(tmp))
        titles = [b.get("title") for b in page["tabs"][0]["blocks"]]
        self.assertEqual(titles, ["Names"])

    def test_tone_for_first_word(self):
        from generic_utils.canvas_page import tone_for

        tones = {"NEW": "good", "HOLD_NO_ADD": "warning", "NEW (queue)": "info"}
        self.assertEqual(tone_for(tones, "NEW (event 3 Dec, split)"), "good")
        self.assertEqual(tone_for(tones, "NEW (queue)"), "info")  # exact value first
        self.assertEqual(tone_for(tones, "HOLD_NO_ADD"), "warning")
        self.assertIsNone(tone_for(tones, "WATCH (AI turn)"))
        self.assertIsNone(tone_for(tones, None))


if __name__ == "__main__":
    unittest.main()
