#!/usr/bin/env python3
"""Unit and canary tests for tools/verify.py. Run: python3 -m pytest -q tools/tests/test_verify.py"""
import hashlib
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import verify  # noqa: E402


def make_clean_repo():
    root = tempfile.mkdtemp()
    os.makedirs(os.path.join(root, "data"))
    os.makedirs(os.path.join(root, "raw", "100", "0001"))
    os.makedirs(os.path.join(root, "tools"))
    shutil.copy2(os.path.join(ROOT, "tools", "circular.py"), os.path.join(root, "tools", "circular.py"))

    raw_body = b"<html><body>Facility up to $1.0 billion as of June 1, 2026.</body></html>"
    raw_sha = hashlib.sha256(raw_body).hexdigest()
    raw_file = os.path.join(root, "raw", "100", "0001", "doc.htm")
    with open(raw_file, "wb") as f:
        f.write(raw_body)

    with open(os.path.join(root, "raw", "manifest.tsv"), "w", encoding="utf-8") as f:
        f.write("file\taddress\thttp_status\tbytes\tsha256\tfetched_utc\n")
        f.write(f"100/0001/doc.htm\thttps://www.sec.gov/Archives/edgar/data/100/0001/doc.htm\t200\t{len(raw_body)}\t{raw_sha}\t2026-11-01T00:00:00Z\n")
        f.write("200/0002/omitted.htm\thttps://www.sec.gov/Archives/edgar/data/200/0002/omitted.htm\t200\t99\t" + ("a" * 64) + "\t2026-11-01T00:00:00Z\n")

    with open(os.path.join(root, "data", "companies.csv"), "w", encoding="utf-8") as f:
        f.write(verify.HEADERS["companies"] + "\n")
        f.write("alpha,Alpha Corp,ALPH,100,,basket,Chips,public,\n")
        f.write("beta,Beta AI,,,,basket,Lab,private,\n")

    with open(os.path.join(root, "data", "entities.csv"), "w", encoding="utf-8") as f:
        f.write(verify.HEADERS["entities"] + "\n")
        f.write("alpha,Alpha Corp,public,ALPH,100,true,basket,,\n")
        f.write("beta,Beta AI,private,,,true,basket,,\n")

    with open(os.path.join(root, "data", "relationships.csv"), "w", encoding="utf-8") as f:
        f.write(verify.HEADERS["relationships"] + "\n")
        f.write("T0001,alpha,beta,,T2,,,,signed,,,2026-06-01,,2026-11-01,,filing,true,core,CP-alpha-beta:strict,\n")
        f.write("T0002,beta,alpha,,P1,,GPUs,,signed,,,2026-06-01,,2026-11-01,,filing,true,purchase,CP-alpha-beta:strict,\n")

    with open(os.path.join(root, "data", "amounts.csv"), "w", encoding="utf-8") as f:
        f.write(verify.HEADERS["amounts"] + "\n")
        f.write("A0001,T0001,facility,USD,USD,1000000000,up to $1.0 billion,facility_available,2026-06-01,current,,false,,,,,,,,,,,,,,,\n")

    with open(os.path.join(root, "data", "evidence.csv"), "w", encoding="utf-8") as f:
        f.write(verify.HEADERS["evidence"] + "\n")
        f.write(f'E0001,T0001,A0001,Alpha 8-K,0001,raw/100/0001/doc.htm,{raw_sha},filing,2026-06-02,2026-06-01,2026-11-01,verified,8-K,up to $1.0 billion,"June 1, 2026",true,\n')
        f.write(f"E0002,T0002,,Beta 8-K,0002,raw/200/0002/omitted.htm,{'a' * 64},filing,2026-06-02,2026-06-01,2026-11-01,verified,8-K,GPU purchase,,true,\n")

    for tbl in ("events", "vehicles", "holders", "financials"):
        with open(os.path.join(root, "data", tbl + ".csv"), "w", encoding="utf-8") as f:
            f.write(verify.HEADERS[tbl] + "\n")

    return root


class TestVerify(unittest.TestCase):
    def setUp(self):
        self.tmp = make_clean_repo()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_clean_repo_passes_with_omitted_and_present_raw_files(self):
        self.assertEqual(verify.Verifier(self.tmp).run(), [])

    def test_catches_tampered_manifest_sha256(self):
        p = os.path.join(self.tmp, "data", "evidence.csv")
        txt = open(p, encoding="utf-8").read().replace("a" * 64, "b" * 64)
        open(p, "w", encoding="utf-8").write(txt)
        fails = verify.Verifier(self.tmp).run()
        self.assertTrue(any("raw_sha256" in f for f in fails), fails)

    def test_catches_bad_quote_on_present_raw_file(self):
        p = os.path.join(self.tmp, "data", "evidence.csv")
        txt = open(p, encoding="utf-8").read().replace("up to $1.0 billion", "up to $9.9 billion")
        open(p, "w", encoding="utf-8").write(txt)
        fails = verify.Verifier(self.tmp).run()
        self.assertTrue(any("quote not found" in f for f in fails), fails)

    def test_catches_untracked_raw_file(self):
        with open(os.path.join(self.tmp, "raw", "stray.txt"), "w", encoding="utf-8") as f:
            f.write("unexpected")
        fails = verify.Verifier(self.tmp).run()
        self.assertTrue(any("not in raw/manifest.tsv" in f for f in fails), fails)

    def test_catches_superseded_amount_without_event_row(self):
        p = os.path.join(self.tmp, "data", "amounts.csv")
        with open(p, "a", encoding="utf-8") as f:
            f.write("A0002,T0001,older,USD,USD,500000000,$500M,facility_available,2026-05-01,superseded,A0001,false,,,,,,,,,,,,,,,\n")
        fails = verify.Verifier(self.tmp).run()
        self.assertTrue(any("no events.csv row" in f for f in fails), fails)

    def test_catches_non_monetary_unit_with_currency(self):
        p = os.path.join(self.tmp, "data", "amounts.csv")
        txt = open(p, encoding="utf-8").read().replace(",USD,USD,", ",USD,GW,")
        open(p, "w", encoding="utf-8").write(txt)
        fails = verify.Verifier(self.tmp).run()
        self.assertTrue(any("non-monetary unit" in f for f in fails), fails)

    def test_catches_parent_cycle(self):
        p = os.path.join(self.tmp, "data", "entities.csv")
        with open(p, "w", encoding="utf-8") as f:
            f.write(verify.HEADERS["entities"] + "\n")
            f.write("alpha,Alpha Corp,public,ALPH,100,true,basket,beta,\n")
            f.write("beta,Beta AI,private,,,true,basket,alpha,\n")
        fails = verify.Verifier(self.tmp).run()
        self.assertTrue(any("parent_id chain loops" in f for f in fails), fails)

    def test_live_repo_is_clean(self):
        if not os.path.exists(os.path.join(ROOT, "data", "relationships.csv")):
            self.skipTest("data/relationships.csv not present")
        self.assertEqual(verify.Verifier(ROOT).run(), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
