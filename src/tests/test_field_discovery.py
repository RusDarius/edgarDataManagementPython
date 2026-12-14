import csv
import tempfile
import unittest
from pathlib import Path


def _fake_fetch(calls):
    """A TradingView stand-in: two listed markets, a universe per group, field values per symbol."""
    listed = {"america": ["close", "live_f", "dead_f", "new_f", "new_empty", "rare_f", "premarket_change", "etf_only"],
              "global": ["close", "live_f", "went_f"]}
    values = {
        "NYSE:A1": {"close": 10.0, "live_f": 1.0, "new_f": 5.0, "Value.Traded": 3.0},
        "NYSE:A2": {"close": 11.0, "live_f": None, "new_f": 6.0},
        "NYSE:B1": {"close": 12.0, "live_f": 2.0, "new_f": None},
        "AMEX:E1": {"close": 50.0, "etf_only": 7.0},
    }

    def fetch(method, url, payload):
        calls.append((method, url, dict(payload or {})))
        if url.endswith("/metainfo"):
            market = url.split("/")[-2]
            return {"fields": [{"n": n, "t": "number"} for n in listed[market]]}
        if "symbols" in (payload or {}):
            cols = payload["columns"]
            return {"data": [{"s": s, "d": [values.get(s, {}).get(c) for c in cols]} for s in payload["symbols"]["tickers"]]}
        if "screener-etf" in url:
            return {"data": [{"s": "AMEX:E1", "d": ["E1", "bonds", 9e9]}]}
        return {"data": [{"s": "NYSE:A1", "d": ["A1", "Banks", 9e10]}, {"s": "NYSE:A2", "d": ["A2", "Banks", 8e10]},
                         {"s": "NYSE:A3", "d": ["A3", "Banks", 7e10]}, {"s": "NYSE:B1", "d": ["B1", "Chips", 6e10]},
                         {"s": "NYSE:N1", "d": ["N1", None, 5e10]}]}

    return fetch


class TestFieldDiscovery(unittest.TestCase):
    def _recipe(self, tmp: Path) -> dict:
        stock_csv, etf_csv = tmp / "stock.csv", tmp / "etf.csv"
        for path, names in ((stock_csv, ["close", "live_f", "dead_f", "rare_f", "premarket_change", "went_f", "gone_f", "Value.Traded", "etf_only"]),
                            (etf_csv, ["close", "etf_only"])):
            with path.open("w", encoding="utf-8-sig", newline="") as fh:
                w = csv.writer(fh, quoting=csv.QUOTE_ALL)
                w.writerow(["Name", "Display name", "Type", "explanation", "model_use"])
                for n in names:
                    w.writerow([n, n, "number", "", ""])
        group = {"name": "g", "url": "https://x/america/scan?label-product=screener-stock", "markets": ["america"], "filter": [],
                 "group_by": "industry", "sort_by": "market_cap_basic", "per_group": 2, "range": 10}
        return {"metainfo_markets": ["america", "global"], "metainfo_url": "https://x/{market}/metainfo", "chunk_size": 3,
                "dead_expected_hits": 1, "name_candidates": 3, "period_tokens": ["fq"], "synonyms": {},
                "kinds": {"stock": {"catalog_csv": str(stock_csv), "probe_url": "https://x/global/scan", "groups": [group]},
                          "etf": {"catalog_csv": str(etf_csv), "probe_url": "https://x/global/scan?label-product=screener-etf",
                                  "groups": [dict(group, name="e", url="https://x/america/scan?label-product=screener-etf", group_by="focus",
                                                  sort_by="aum")]}}}

    def test_status_probe_groups_and_augment(self):
        from unittest import mock

        from generic_utils import field_discovery as fd

        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            recipe = self._recipe(tmp)
            calls: list = []
            fake_fills = [{"day": "2026-11-28", "run": "full_x", "phase": "cash", "fills": {"rare_f": 0.01, "went_f": 0.9, "live_f": 0.8}}]
            with mock.patch("generic_utils.data_health.full_run_fills", return_value=fake_fills), \
                    mock.patch("generic_utils.data_health.ingest_history", return_value={}), \
                    mock.patch("generic_utils.session_marks.us_phase", return_value="cash"):
                payload = fd.discover(recipe, fetch=_fake_fetch(calls), out_root=tmp / "runs")
            st = {(r["kind"], r["field"]): r for r in payload["fields"]}
            # the universe request picks 2 per industry, skips a name with no industry
            self.assertEqual([n["symbol"] for n in payload["names"] if n["kind"] == "stock"], ["NYSE:A1", "NYSE:A2", "NYSE:B1"])
            self.assertEqual(st[("stock", "live_f")]["status"], "LIVE")
            self.assertEqual(st[("stock", "live_f")]["probe_filled"], 2)
            self.assertEqual(st[("stock", "live_f")]["groups_filled"], 2)
            self.assertEqual(st[("stock", "new_f")]["status"], "NEW_LIVE")
            self.assertEqual(st[("stock", "new_empty")]["status"], "NEW_EMPTY")
            self.assertEqual(st[("stock", "dead_f")]["status"], "DEAD")
            self.assertEqual(st[("stock", "rare_f")]["status"], "RARE")        # 1% x 3 names: no hit expected
            self.assertEqual(st[("stock", "went_f")]["status"], "WENT_DEAD")   # 90% x 3 names: hits expected, none came
            self.assertEqual(st[("stock", "premarket_change")]["status"], "SESSION")
            self.assertEqual(st[("stock", "Value.Traded")]["status"], "UNLISTED_LIVE")
            self.assertEqual(st[("stock", "gone_f")]["status"], "GONE")
            self.assertEqual(st[("stock", "etf_only")]["status"], "OTHER_KIND")  # empty on stocks, filled on the ETF probe
            self.assertEqual(st[("etf", "etf_only")]["status"], "LIVE")
            # probes ask chunk_size fields at a time
            probe_calls = [c for c in calls if "symbols" in c[2]]
            self.assertTrue(all(len(c[2]["columns"]) <= 3 for c in probe_calls))
            out = tmp / "runs" / "one"
            fd.write_field_discovery(payload, out)
            self.assertTrue((out / "highlights.log").is_file())
            # augment appends only NEW_LIVE fields, after a backup, and keeps every old row
            added = fd.augment(payload, recipe)
            self.assertEqual([(a["kind"], a["added"]) for a in added], [("stock", 1)])
            rows = list(csv.DictReader(open(recipe["kinds"]["stock"]["catalog_csv"], encoding="utf-8-sig")))
            self.assertEqual([r["Name"] for r in rows][-2:], ["etf_only", "new_f"])
            self.assertEqual(len(rows), 10)
            self.assertTrue(Path(added[0]["backup"]).is_file())
            self.assertEqual(fd.augment(payload, recipe), [{"kind": "stock", "catalog": recipe["kinds"]["stock"]["catalog_csv"].replace("\\", "/"),
                                                            "added": 0}])
            # a second run diffs the field list against the first
            calls2: list = []
            with mock.patch("generic_utils.session_marks.us_phase", return_value="cash"):
                again = fd.discover(recipe, fetch=_fake_fetch(calls2), with_history=False, out_root=tmp / "runs")
            self.assertEqual(again["spec"]["previous_run"], "one")
            self.assertEqual(again["list_diff"], [])

    def test_name_candidates_are_leads(self):
        from generic_utils.field_discovery import name_candidates

        recipe = {"period_tokens": ["fq", "fy", "upcoming"], "synonyms": {"fwd": "forward"}, "name_candidates": 2}
        got = name_candidates("price_earnings_forward_fy", ["price_earnings_fwd", "price_book_fwd", "close", "RSI|1W"], recipe)
        self.assertEqual(got[0]["candidate"], "price_earnings_fwd")
        self.assertEqual(got[0]["jaccard"], 1.0)
        self.assertEqual(len(got), 2)


if __name__ == "__main__":
    unittest.main()
