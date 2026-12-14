import unittest


_INDEX = """Description:           Master Index of EDGAR Dissemination Feed by Form Type
Form Type   Company Name                                                  CIK         Date Filed  File Name
---------------------------------------------------------------------------------------------------------------------------------------------
4                ACME CORP                                                     100         2026-03-30  edgar/data/100/0000000100-26-000001.txt
4                ACME CORP                                                     100         2026-04-20  edgar/data/100/0000000100-26-000009.txt
8-K              ACME CORP                                                     100         2026-04-02  edgar/data/100/0000000100-26-000002.txt
SCHEDULE 13D     ACME CORP                                                     100         2026-03-15  edgar/data/100/0000000999-26-000003.txt
424B2            BIG BANK                                                      200         2026-04-02  edgar/data/200/0000000200-26-000004.txt
8-K              OTC THING                                                     300         2026-04-02  edgar/data/300/0000000300-26-000005.txt
"""

_FORM4 = """<SEC-DOCUMENT>
<XML>
<?xml version="1.0"?>
<ownershipDocument>
  <issuer><issuerCik>0000000100</issuerCik></issuer>
  <reportingOwner>
    <reportingOwnerId><rptOwnerCik>0000000777</rptOwnerCik></reportingOwnerId>
    <reportingOwnerRelationship><isOfficer>1</isOfficer><officerTitle>CEO</officerTitle></reportingOwnerRelationship>
  </reportingOwner>
  <aff10b5One>0</aff10b5One>
  <nonDerivativeTable>
    <nonDerivativeTransaction>
      <transactionDate><value>2026-04-17</value></transactionDate>
      <transactionCoding><transactionCode>P</transactionCode></transactionCoding>
      <transactionAmounts><transactionShares><value>1000</value></transactionShares>
        <transactionPricePerShare><value>50</value></transactionPricePerShare>
        <transactionAcquiredDisposedCode><value>A</value></transactionAcquiredDisposedCode></transactionAmounts>
    </nonDerivativeTransaction>
    <nonDerivativeTransaction>
      <transactionDate><value>2026-04-17</value></transactionDate>
      <transactionCoding><transactionCode>M</transactionCode></transactionCoding>
      <transactionAmounts><transactionShares><value>5</value></transactionShares></transactionAmounts>
    </nonDerivativeTransaction>
  </nonDerivativeTable>
</ownershipDocument>
</XML>
</SEC-DOCUMENT>"""


def _zip(files):
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, rows in files.items():
            z.writestr(name, "\n".join("\t".join(r) for r in rows) + "\n")
    return buf.getvalue()


def _insider_zip():
    return _zip({
        "SUBMISSION.tsv": [["ACCESSION_NUMBER", "FILING_DATE", "DOCUMENT_TYPE", "ISSUERCIK", "AFF10B5ONE"],
                           ["0000000100-26-000001", "30-MAR-2026", "4", "0000000100", "0"],
                           ["0000000100-26-000007", "31-MAR-2026", "4", "0000000100", "1"]],
        "REPORTINGOWNER.tsv": [["ACCESSION_NUMBER", "RPTOWNERCIK", "RPTOWNER_RELATIONSHIP", "RPTOWNER_TITLE"],
                               ["0000000100-26-000001", "0000000555", "Director,Officer", "CFO"],
                               ["0000000100-26-000007", "0000000556", "Officer", "COO"]],
        "NONDERIV_TRANS.tsv": [["ACCESSION_NUMBER", "TRANS_DATE", "TRANS_CODE", "TRANS_SHARES", "TRANS_PRICEPERSHARE", "TRANS_ACQUIRED_DISP_CD"],
                               ["0000000100-26-000001", "30-MAR-2026", "P", "2000", "50", "A"],
                               ["0000000100-26-000007", "02-APR-2026", "S", "1000", "60", "D"],
                               ["0000000100-26-000007", "02-APR-2026", "A", "10", "0", "A"]],
    })


class TestOutsideFlow(unittest.TestCase):
    def test_parsers(self):
        from datetime import date

        from generic_utils.outside_flow import (insider_links, parse_form4_xml, parse_form_index, parse_insider_zip,
                                                parse_short_volume, quarters, ticker_key)

        rows = list(parse_form_index(_INDEX))
        self.assertEqual(len(rows), 6)
        self.assertEqual(rows[3][:4], ("SCHEDULE 13D", "ACME CORP", 100, date(2026, 3, 15)))
        self.assertEqual(quarters(date(2025, 11, 5), date(2026, 4, 1)), [(2025, 4), (2026, 1), (2026, 2)])
        self.assertEqual((ticker_key("brk-b"), ticker_key("BF/B"), ticker_key("BRK.B")), ("BRK.B", "BF.B", "BRK.B"))
        links = insider_links('<a href="/files/x/2026q3_form345.zip">q3</a> <a href="https://www.sec.gov/y/2025q4_form345.zip">')
        self.assertEqual(links, {"2026q3": "https://www.sec.gov/files/x/2026q3_form345.zip",
                                 "2025q4": "https://www.sec.gov/y/2025q4_form345.zip"})
        tx = parse_insider_zip(_insider_zip())
        self.assertEqual(len(tx), 2)  # the A (grant) row is not an open-market trade
        buy = [r for r in tx if r[4] == "P"][0]
        self.assertEqual((buy[1], buy[2], buy[7], buy[10], buy[11], buy[14]), (100, date(2026, 3, 30), 100000.0, True, True, False))
        self.assertTrue([r for r in tx if r[4] == "S"][0][14])  # the 10b5-1 flag travels with the sale
        xml = parse_form4_xml(_FORM4, "acc", date(2026, 4, 20))
        self.assertEqual(len(xml), 1)
        self.assertEqual((xml[0][1], xml[0][4], xml[0][7], xml[0][9], xml[0][10]), (100, "P", 50000.0, "0000000777", True))
        from generic_utils.outside_flow import title_tone

        words = {"up": ["beats", "raises"], "down": ["probe", "short seller"]}
        self.assertEqual(title_tone("ACME beats estimates, raises guidance", words), 2)
        self.assertEqual(title_tone("Short seller report; SEC probe", words), -2)
        self.assertEqual(title_tone("Beatsy unrelated", words), 0)  # whole words only
        sv = parse_short_volume("Date|Symbol|ShortVolume|ShortExemptVolume|TotalVolume|Market\n"
                                "20260401|ACME|40|0|100|Q\n20260401|ACMEpA|1|0|2|Q\n20260401|BF/B|5|0|10|N\n")
        self.assertEqual([r[1] for r in sv], ["ACME", "BF.B"])

    def test_update_builds_point_in_time_features(self):
        import gzip
        import json
        from datetime import date, timedelta
        from pathlib import Path
        from tempfile import TemporaryDirectory

        import duckdb

        from generic_utils.outside_flow import load_recipe, update

        with TemporaryDirectory() as tmp:
            store = Path(tmp) / "store.duckdb"
            con = duckdb.connect(str(store))
            con.execute("CREATE TABLE panel (as_of DATE, symbol VARCHAR, mcap DOUBLE)")
            days = [date(2026, 4, 1) + timedelta(days=i) for i in range(25)]
            for d in days:
                con.execute("INSERT INTO panel VALUES (?, 'NYSE:ACME', 1e9), (?, 'NASDAQ:NOPE', 1e9)", [d, d])
            con.close()
            recipe = load_recipe()
            recipe["path"] = str(Path(tmp) / "outside.duckdb")
            recipe["first_day"] = "2026-01-01"
            recipe["insider"]["first_quarter"] = "2026q1"
            recipe["short_volume"]["first_day"] = "2026-04-01"
            recipe["short_volume"]["min_z_days"] = 3
            recipe["short_volume"]["z_days"] = 5
            calls = []

            def fetch(url):
                calls.append(url)
                if url.endswith("company_tickers_exchange.json"):
                    return json.dumps({"fields": ["cik", "name", "ticker", "exchange"],
                                       "data": [[100, "ACME", "ACME", "NYSE"], [300, "OTC", "OTCX", "OTC"]]}).encode()
                if "full-index/2026/QTR2" in url:
                    return gzip.compress(_INDEX.encode())
                if "full-index/2026/QTR1" in url:
                    return gzip.compress(_INDEX.split("\n4 ")[0].encode())  # header only: a quarter with no filings
                if "full-index" in url:
                    return None
                if url.endswith("insider-transactions-data-sets"):
                    return b'<a href="/files/x/2026q1_form345.zip">'
                if url.endswith("2026q1_form345.zip"):
                    return _insider_zip()
                if url.endswith("0000000100-26-000009.txt"):
                    return _FORM4.encode()
                if "news-headlines" in url:
                    return json.dumps({"items": [
                        {"id": "h1", "published": 1776556800, "provider": "x", "title": "ACME beats estimates, raises guidance",
                         "relatedSymbols": [{"symbol": "NYSE:ACME"}]}]}).encode()  # 2026-04-19 00:00 UTC
                if "CNMSshvol" in url:
                    day = url.rsplit("CNMSshvol", 1)[1][:8]
                    short = {"20260415": 70, "20260402": 50}.get(day, 40)
                    return f"Date|Symbol|ShortVolume|ShortExemptVolume|TotalVolume|Market\n{day}|ACME|{short}|0|100|N\n".encode()
                return None

            out = update(recipe, fetch=fetch, today=date(2026, 4, 25), form4=True, panel_store=store)
            con = duckdb.connect(recipe["path"], read_only=True)
            try:
                f = {str(r[0]): r[1:] for r in con.execute(
                    "SELECT as_of, f8k_7, sc13d_new_90, f4_30, ins_buyers_30, ins_buy_bp_30, ins_sell_bp_30, ins_sell_noplan_bp_30, svr_5, svr_z, "
                    "news_n_1, news_tone_1 "
                    "FROM features WHERE symbol = 'NYSE:ACME' ORDER BY as_of").fetchall()}
                nope = con.execute("SELECT count(cik), count(f8k_7) FROM features WHERE symbol = 'NASDAQ:NOPE'").fetchone()
                n_filings = con.execute("SELECT count(*) FROM filings").fetchone()[0]
            finally:
                con.close()
        self.assertEqual(out["features"]["ids_mapped"], 1)
        self.assertEqual(n_filings, 4)  # 424B2 is no family; the OTC filer is not listed
        self.assertEqual(nope, (0, 0))  # unmapped: NULL, not zero
        self.assertEqual(f["2026-04-02"][0], 0)  # the 8-K filed on 2 Apr counts from the next store day
        self.assertEqual(f["2026-04-03"][0], 1)
        self.assertEqual(f["2026-04-03"][1], 1)  # 13D of 15 Mar inside 90 days
        self.assertEqual(f["2026-04-03"][2], 1)  # one Form 4 before
        # Insider: P filed 30 Mar (data set, $100k on $1B = 1 bp) and S filed 31 Mar (10b5-1, $60k); the Form 4 of
        # 20 Apr (read from its document, past the data set's quarter end) is another $50k buy by another owner.
        self.assertEqual((f["2026-04-01"][3], f["2026-04-01"][4], f["2026-04-01"][5], f["2026-04-01"][6]), (1, 1.0, 0.6, 0.0))
        self.assertEqual(f["2026-04-21"][3], 2)
        self.assertAlmostEqual(f["2026-04-21"][4], 1.5)
        self.assertIsNone(f["2026-04-23"][3])  # insider coverage ends with the newest indexed filing day (20 Apr)
        self.assertAlmostEqual(f["2026-04-16"][7], (4 * 40 + 70) / 500)  # the 5 trading days before 16 Apr
        self.assertIsNotNone(f["2026-04-16"][8])
        self.assertTrue(any("CNMSshvol20260424" in c for c in calls))
        self.assertEqual(f["2026-04-20"][9:11], (1, 2))  # the 19 Apr headline, the next store day, tone +2
        self.assertEqual(f["2026-04-21"][9:11], (0, 0))  # out of the 1-day window
        self.assertEqual(f["2026-04-19"][9:11], (None, None))  # before the stream was first read: not covered


if __name__ == "__main__":
    unittest.main()
