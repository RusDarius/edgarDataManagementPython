import unittest


class TestFieldSubstitutes(unittest.TestCase):
    SUBS = {"dead_a": ("live_a", "live_a2"), "dead_b": ("live_b",)}

    def test_chain_and_request_columns(self):
        from generic_utils.field_substitutes import chain, substitute_columns

        self.assertEqual(chain("dead_a", self.SUBS), ["dead_a", "live_a", "live_a2"])
        self.assertEqual(chain("other", self.SUBS), ["other"])
        # only what the request lacks, in order, once
        self.assertEqual(substitute_columns(["close", "dead_a", "live_a2", "dead_b", "dead_a"], self.SUBS), ["live_a", "live_b"])

    def test_fill_rows_keeps_the_original_first(self):
        from generic_utils.field_substitutes import describe, fill_rows

        rows = [
            {"dead_a": None, "live_a": 1.5, "live_a2": 9.0, "dead_b": 2.0, "live_b": 7.0},   # dead_b filled: kept
            {"dead_a": "", "live_a": float("nan"), "live_a2": 3.0},                         # second substitute
            {"dead_a": 0.0, "live_a": 4.0},                                                   # a real zero is a value
            {"live_b": None},                                                                 # nothing to fill from
        ]
        counts = fill_rows(rows, self.SUBS)
        self.assertEqual([r.get("dead_a") for r in rows], [1.5, 3.0, 0.0, None])
        self.assertEqual(rows[0]["dead_b"], 2.0)
        self.assertNotIn("dead_b", rows[3])
        self.assertEqual(counts, {"dead_a <- live_a": 1, "dead_a <- live_a2": 1})
        self.assertEqual(describe(counts), "field substitutes: dead_a <- live_a 1, dead_a <- live_a2 1")
        self.assertEqual(describe({}), "")

    def test_coalesce_sql_uses_present_columns_only(self):
        from generic_utils.field_substitutes import coalesce_sql

        self.assertEqual(coalesce_sql("dead_a", {"dead_a", "live_a2"}, subs=self.SUBS),
                         'COALESCE(TRY_CAST("dead_a" AS DOUBLE), TRY_CAST("live_a2" AS DOUBLE))')
        self.assertEqual(coalesce_sql("dead_a", {"live_a"}, prefix="r.", subs=self.SUBS), 'TRY_CAST(r."live_a" AS DOUBLE)')
        self.assertEqual(coalesce_sql("dead_a", set(), subs=self.SUBS), "CAST(NULL AS DOUBLE)")
        self.assertEqual(coalesce_sql("dead_b", {"dead_b", "live_b"}, cast=None, subs=self.SUBS), 'COALESCE("dead_b", "live_b")')

    def test_shipped_recipe(self):
        from generic_utils.field_substitutes import load_substitutes

        subs = load_substitutes()
        self.assertEqual(subs["ex_dividend_date_upcoming"], ("dividend_ex_date_upcoming",))
        self.assertEqual(subs["price_earnings_forward_fy"][0], "price_earnings_fwd")
        for dead, cols in subs.items():
            self.assertTrue(cols, dead)
            self.assertNotIn(dead, cols)

    def test_safety_lens_reads_through_substitutes(self):
        from edge_research_tools.safety_highlights import _derived_safety_selects

        sel = _derived_safety_selects({"cash_ratio", "cash_n_short_term_invest_to_total_current_liabilities_fq", "buyback_yield",
                                        "dividends_yield_current", "cash_n_short_term_invest_fy", "short_term_debt_fy"})
        self.assertIn('COALESCE(TRY_CAST(r."cash_ratio" AS DOUBLE), TRY_CAST(r."cash_n_short_term_invest_to_total_current_liabilities_fq"',
                      sel["cash_ratio"])
        self.assertIn("NULLIF(", sel["short_term_cash_coverage"])
        self.assertIn('r."buyback_yield"', sel["shareholder_yield"])

        import duckdb

        con = duckdb.connect()
        con.execute("CREATE TABLE r AS SELECT * FROM (VALUES ('2.0', '1.5', '1.0', '0.5', '4.0', '0'), (NULL, NULL, NULL, NULL, NULL, NULL)) "
                    "t(cash_n_short_term_invest_to_total_current_liabilities_fq, buyback_yield, dividends_yield_current, cash_ratio, "
                    "cash_n_short_term_invest_fy, short_term_debt_fy)")
        got = con.execute(f"SELECT {sel['cash_ratio']}, {sel['short_term_cash_coverage']}, {sel['shareholder_yield']} FROM r").fetchall()
        con.close()
        self.assertEqual(got[0], (0.5, None, 2.5))   # original cash_ratio wins; zero debt -> empty; 1.5 + 1.0
        self.assertEqual(got[1], (None, None, None))


if __name__ == "__main__":
    unittest.main()
