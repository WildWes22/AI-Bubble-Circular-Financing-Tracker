#!/usr/bin/env python3
"""Tests for tools/fetch_holders.py (search-page reading) and tools/parse_holders.py (candidate rows).
Run: python3 tools/tests/test_holders_tools.py"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import fetch_holders as fh  # noqa: E402
import parse_holders as ph  # noqa: E402
import check  # noqa: E402

NPORT = """<?xml version="1.0" encoding="UTF-8"?>
<edgarSubmission xmlns="http://www.sec.gov/edgar/nport" xmlns:com="http://www.sec.gov/edgar/common">
 <formData><genInfo><regName>SSGA ACTIVE TRUST</regName><regCik>0001516212</regCik>
  <seriesName>State Street IG Public &amp; Private Credit ETF</seriesName><repPdDate>2026-07-31</repPdDate></genInfo>
 <invstOrSecs>
  <invstOrSec><name>VCI ASSET HOLDINGS 2 LLC</name><title>VCI Asset Holdings 2 LLC Fixed Term Loan</title>
   <cusip>000000000</cusip><identifiers><other otherDesc="LoanX ID" value="LX284984"/></identifiers>
   <balance>10500000.00000000</balance><units>PA</units><valUSD>10867500.00000000</valUSD><pctVal>1.302461835883</pctVal>
   <assetCat>LON</assetCat><fairValLevel>2</fairValLevel>
   <debtSec><maturityDt>2031-02-18</maturityDt><couponKind>None</couponKind><annualizedRt>0.00000000</annualizedRt></debtSec>
  </invstOrSec>
  <invstOrSec><name>N/A</name><title>VCI ASSET HLDGS 3 LLC TERM LOAN (04/26) USD</title><cusip>000000000</cusip>
   <identifiers><other otherDesc="EXTERNAL IDENTIFIER" value="LX289647"/></identifiers>
   <balance>10000000.00000000</balance><units>PA</units><valUSD>10147000.00000000</valUSD><pctVal>0.623928150532</pctVal>
   <assetCat>LON</assetCat><debtSec><maturityDt>2033-04-01</maturityDt><couponKind>Floating</couponKind><annualizedRt>6.97050000</annualizedRt></debtSec>
  </invstOrSec>
  <invstOrSec><name>SOME OTHER ISSUER</name><title>Other Loan</title><balance>1</balance><valUSD>1</valUSD><pctVal>0.1</pctVal><assetCat>LON</assetCat></invstOrSec>
 </invstOrSecs></formData></edgarSubmission>"""

HTML = """<html><head><title>Apollo Debt Solutions BDC</title></head><body>
<p>Valor 2 VCI Asset Holdings 2 LLC First Lien Secured Debt - Term Loan 7.38 % 2/18/2031 187,532 185,854 190,214</p>
<p>Unrelated Co First Lien 5.00 % 1/1/2030 1,000</p></body></html>"""

EFTS = {"hits": {"total": {"value": 2, "relation": "eq"}, "hits": [
    {"_id": "0001410368-26-095859:primary_doc.xml", "_source": {"ciks": ["0001516212"], "form": "NPORT-P", "file_date": "2026-09-29",
                                                               "display_names": ["SSGA Active Trust  (CIK 0001516212)"], "adsh": "0001410368-26-095859"}},
    {"_id": "0001193125-26-449955:ck0001837532-20260930.htm", "_source": {"ciks": ["0001837532"], "form": "10-Q", "file_date": "2026-11-07",
                                                                         "display_names": ["Apollo Debt Solutions BDC  (CIK 0001837532)"], "adsh": "0001193125-26-449955"}}]}}


class TestNormalise(unittest.TestCase):
    def test_abbreviations_and_case(self):
        self.assertEqual(ph.normalise("VCI ASSET HLDGS 3 LLC"), ph.normalise("VCI Asset Holdings 3 L.L.C."))
        self.assertIn(ph.normalise("VCI Asset Holdings"), ph.normalise("VCI ASSET HLDGS 3 LLC TERM LOAN (04/26) USD"))
        self.assertNotIn(ph.normalise("VCI Asset Holdings"), ph.normalise("VCI Intermediate TopCo 2 LLC"))

    def test_phrase_regex_matches_abbreviated_text(self):
        rx = ph.phrase_regex("VCI Asset Holdings")
        self.assertTrue(rx.search("Valor VCI Asset Holdings 1 LLC First Lien"))
        self.assertTrue(rx.search("VCI ASSET HLDGS 3 LLC"))
        self.assertFalse(rx.search("VCI Intermediate TopCo 1 LLC"))


class TestParseNport(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.p = os.path.join(self.d, "primary_doc.xml")
        with open(self.p, "w", encoding="utf-8") as f:
            f.write(NPORT)
        self.phr = [("VCI Asset Holdings", "X0001")]

    def test_positions_are_read_as_written(self):
        rows = ph.parse_nport(self.p, self.phr, "raw/1516212/000141036826095859/primary_doc.xml", "abc", "1516212/000141036826095859")
        self.assertEqual(len(rows), 2)
        r = rows[0]
        self.assertEqual(r["holder_name"], "State Street IG Public & Private Credit ETF")
        self.assertEqual(r["holder_cik"], "1516212")
        self.assertEqual(r["accession"], "0001410368-26-095859")
        self.assertEqual(r["report_date"], "2026-07-31")
        self.assertEqual(r["par_text"], "10500000.00000000")
        self.assertEqual(r["value_text"], "10867500.00000000")
        self.assertEqual(r["pct_net_assets_text"], "1.302461835883")
        self.assertEqual(r["maturity_text"], "2031-02-18")
        self.assertEqual(r["identifier"], "LoanX ID LX284984")
        self.assertEqual(r["instrument_kind_guess"], "loan")
        self.assertEqual(r["vehicle_id"], "X0001")
        self.assertEqual(rows[1]["instrument"], "VCI ASSET HLDGS 3 LLC TERM LOAN (04/26) USD")
        self.assertEqual(rows[1]["coupon_text"], "6.97050000")

    def test_texts_verify_against_the_file(self):
        rows = ph.parse_nport(self.p, self.phr, "x", "abc", "1516212/000141036826095859")
        for r in rows:
            for c in ("par_text", "value_text", "pct_net_assets_text", "maturity_text", "quote"):
                if r[c]:
                    self.assertTrue(check.quote_in_file(r[c], self.p), (c, r[c]))


class TestParseHtml(unittest.TestCase):
    def test_quote_contains_phrase_and_verifies(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "ck0001837532-20260930.htm")
        with open(p, "w", encoding="utf-8") as f:
            f.write(HTML)
        rows = ph.parse_html(p, [("VCI Asset Holdings", "")], "raw/1837532/000119312526449955/ck0001837532-20260930.htm", "abc",
                             "1837532/000119312526449955", "10-Q")
        self.assertEqual(len(rows), 1)
        self.assertIn("VCI Asset Holdings 2 LLC First Lien Secured Debt", rows[0]["quote"])
        self.assertEqual(rows[0]["holder_name"], "Apollo Debt Solutions BDC")
        self.assertEqual(rows[0]["par_text"], "")   # schedules are read by the session, not the script
        self.assertTrue(check.quote_in_file(rows[0]["quote"], p))


class TestSearchPage(unittest.TestCase):
    def test_hits_are_read(self):
        total, hits = fh.parse_hits(json.dumps(EFTS).encode("utf-8"))
        self.assertEqual(total, 2)
        self.assertEqual(hits[0]["cik"], "1516212")
        self.assertEqual(hits[0]["adsh"], "0001410368-26-095859")
        self.assertEqual(hits[0]["doc"], "primary_doc.xml")
        self.assertEqual(hits[1]["doc"], "ck0001837532-20260930.htm")
        self.assertEqual(hits[1]["form"], "10-Q")

    def test_search_url_quotes_the_phrase_and_lists_the_forms(self):
        u = fh.search_url("VCI Asset Holdings", "2025-01-01", "2026-11-21", 100)
        self.assertIn("q=%22VCI+Asset+Holdings%22", u)
        self.assertIn("forms=NPORT-P%2C10-Q%2C10-K%2CN-CSR", u)
        self.assertIn("from=100", u)

    def test_bad_page_is_empty(self):
        self.assertEqual(fh.parse_hits(b"not json"), (0, []))


if __name__ == "__main__":
    unittest.main(verbosity=2)
