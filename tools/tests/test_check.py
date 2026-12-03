#!/usr/bin/env python3
"""Tests for tools/check.py helpers. Run: python3 tools/tests/test_check.py"""
import hashlib
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import check  # noqa: E402

BROADCOM_8K = os.path.join(ROOT, "raw", "1730168", "000119312526434271", "d148323d8k.htm")


class TestQuoteInFile(unittest.TestCase):
    def write(self, body):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "f.htm")
        with open(p, "w", encoding="utf-8") as f:
            f.write(body)
        return p

    def test_whitespace_and_tags(self):
        p = self.write("<p>The   Company\n agreed <b>to</b> pay $43 billion.</p>")
        self.assertTrue(check.quote_in_file("The Company agreed to pay $43 billion.", p))
        self.assertFalse(check.quote_in_file("The Company agreed to pay $44 billion.", p))   # a digit differs
        self.assertFalse(check.quote_in_file("The Company agreed to pay $43 million.", p))   # a word differs

    def test_html_entities_are_decoded(self):
        p = self.write("The Company&#8217;s liability is approximately $43&nbsp;billion &#8212; undiscounted &amp; capped.")
        self.assertTrue(check.quote_in_file("The Company’s liability is approximately $43 billion — undiscounted & capped.", p))
        self.assertFalse(check.quote_in_file("The Company's liability is approximately $43 billion", p))  # straight apostrophe is a different character

    def test_real_filing_curly_apostrophe(self):
        if not os.path.exists(BROADCOM_8K):
            self.skipTest("Broadcom 8-K not in raw/")
        q = ("The Company’s maximum potential liability under the Backstop upon the deployment of the AI racks, "
             "on an undiscounted basis, is approximately $43 billion.")
        self.assertTrue(check.quote_in_file(q, BROADCOM_8K))
        self.assertFalse(check.quote_in_file(q.replace("$43", "$34"), BROADCOM_8K))


class TestVehiclesAndHolders(unittest.TestCase):
    """Rules 9 to 11 of data/schema.md on a minimal repo built in a temp dir."""

    RAW_BODY = ("<invstOrSec><name>VCI ASSET HOLDINGS 2 LLC</name><balance>10500000.00000000</balance>"
                "<valUSD>10867500.00000000</valUSD><pctVal>1.302461835883</pctVal>"
                "<maturityDt>2031-02-18</maturityDt></invstOrSec>")
    SHA = hashlib.sha256(RAW_BODY.encode("utf-8")).hexdigest()

    def make_root(self, vehicles_rows, holders_rows):
        root = tempfile.mkdtemp()
        os.makedirs(os.path.join(root, "data"))
        os.makedirs(os.path.join(root, "raw", "999", "0001"))
        rawfile = os.path.join(root, "raw", "999", "0001", "primary_doc.xml")
        with open(rawfile, "w", encoding="utf-8") as f:
            f.write(self.RAW_BODY)
        sha = check.sha256_of(rawfile)
        size = os.path.getsize(rawfile)
        with open(os.path.join(root, "raw", "manifest.tsv"), "w", encoding="utf-8") as f:
            f.write("file\taddress\thttp_status\tbytes\tsha256\tfetched_utc\n")
            f.write(f"999/0001/primary_doc.xml\thttps://x\t200\t{size}\t{sha}\t2026-11-21T00:00:00Z\n")
        for name, header in check.HEADERS.items():
            rows = {"vehicles": vehicles_rows, "holders": holders_rows}.get(name, [])
            with open(os.path.join(root, "data", name + ".csv"), "w", encoding="utf-8", newline="") as f:
                f.write(header + "\n")
                for r in rows:
                    f.write(",".join(r) + "\n")
        with open(os.path.join(root, "data", "companies.csv"), "w", encoding="utf-8") as f:
            f.write("entity_id,name,ticker,cik,cik_source,list_membership,category,kind,notes\n")
            f.write("spacex,SpaceX,SPCX,1181412,,basket,Company,public,\n")
            f.write("valor-compute,Valor Compute Infrastructure,,,,borrowers,Special-purpose vehicle,spv,\n")
        return root, sha

    VEHICLE = ["X0001", "valor-compute", "VCI Asset Holdings 2 LLC", "", "spacex", "", "issuer", ""]

    def holder(self, hid, sha, **over):
        r = {"holder_id": hid, "vehicle_id": "X0001", "holder_name": "SPDR SSGA IG Public & Private Credit ETF",
             "holder_cik": "1516212", "form": "NPORT-P", "accession": "0001752724-26-000001", "report_date": "2026-07-31",
             "instrument": "VCI Asset Holdings 2 LLC Fixed Term Loan", "instrument_kind": "loan",
             "par_text": "10500000.00000000", "value_text": "10867500.00000000", "pct_net_assets_text": "1.302461835883",
             "coupon_text": "", "maturity_text": "2031-02-18", "identifier": "LX284984",
             "raw_path": "raw/999/0001/primary_doc.xml", "raw_sha256": sha, "source_class": "filing",
             "published": "2026-09-29", "as_of": "2026-07-31", "recorded": "2026-11-21", "status": "current",
             "superseded_by": "", "quote": "VCI ASSET HOLDINGS 2 LLC", "verified": "true", "notes": ""}
        r.update(over)
        cols = check.HEADERS["holders"].split(",")
        return [r[c] for c in cols]

    def test_clean_row_passes(self):
        root, sha = self.make_root([self.VEHICLE], [self.holder("H00001", self.SHA)])
        self.assertEqual(check.Checker(root).run(), [])

    def test_vehicle_program_must_be_spv_in_companies(self):
        root, sha = self.make_root([["X0001", "spacex", "VCI Asset Holdings 2 LLC", "", "spacex", "", "issuer", ""]], [])
        self.assertTrue(any("not kind spv" in f for f in check.Checker(root).run()))
        root, sha = self.make_root([["X0001", "nobody", "VCI Asset Holdings 2 LLC", "", "spacex", "", "issuer", ""]], [])
        self.assertTrue(any("not in data/companies.csv" in f for f in check.Checker(root).run()))

    def test_holder_needs_known_vehicle(self):
        root, sha = self.make_root([self.VEHICLE], [self.holder("H00001", self.SHA, vehicle_id="X0002")])
        self.assertTrue(any("vehicle_id 'X0002' not in vehicles" in f for f in check.Checker(root).run()))

    def test_verified_texts_must_be_in_file(self):
        root, sha = self.make_root([self.VEHICLE], [self.holder("H00001", self.SHA, par_text="10500001.00000000")])
        self.assertTrue(any("par_text not found" in f for f in check.Checker(root).run()))
        root, sha = self.make_root([self.VEHICLE], [self.holder("H00001", self.SHA, par_text="10500001.00000000", verified="false")])
        self.assertEqual(check.Checker(root).run(), [])

    def test_hash_must_match(self):
        root, sha = self.make_root([self.VEHICLE], [self.holder("H00001", self.SHA, raw_sha256="0" * 64)])
        self.assertTrue(any("raw_sha256 does not match" in f for f in check.Checker(root).run()))

    def test_one_current_row_per_holder_instrument(self):
        root, sha = self.make_root([self.VEHICLE], [self.holder("H00001", self.SHA), self.holder("H00002", self.SHA, report_date="2026-08-31", as_of="2026-08-31")])
        self.assertTrue(any("second current row" in f for f in check.Checker(root).run()))
        root, sha = self.make_root([self.VEHICLE], [self.holder("H00001", self.SHA, status="superseded", superseded_by="H00002"),
                                                    self.holder("H00002", self.SHA, report_date="2026-08-31", as_of="2026-08-31")])
        self.assertEqual(check.Checker(root).run(), [])

    def test_superseded_needs_pointer(self):
        root, sha = self.make_root([self.VEHICLE], [self.holder("H00001", self.SHA, status="superseded")])
        self.assertTrue(any("superseded without superseded_by" in f for f in check.Checker(root).run()))

    def test_source_class_filing_only(self):
        root, sha = self.make_root([self.VEHICLE], [self.holder("H00001", self.SHA, source_class="press")])
        self.assertTrue(any("source_class 'press' not in" in f for f in check.Checker(root).run()))


class TestManifestOnlyMode(unittest.TestCase):
    """Verify --manifest-only keeps manifest SHA-256 and present-file checks strict while allowing omitted raw/ files."""

    def make_root(self, *, remove_raw=True, evidence_sha=None, tamper_present_raw=False, omit_manifest_row=False):
        root = tempfile.mkdtemp()
        os.makedirs(os.path.join(root, "data"))
        os.makedirs(os.path.join(root, "raw", "999", "0001"))
        rawfile = os.path.join(root, "raw", "999", "0001", "doc.htm")
        body = "<p>Agreement commitment of $10 billion.</p>"
        with open(rawfile, "w", encoding="utf-8") as f:
            f.write(body)
        sha = check.sha256_of(rawfile)
        size = os.path.getsize(rawfile)
        with open(os.path.join(root, "raw", "manifest.tsv"), "w", encoding="utf-8") as f:
            f.write("file\taddress\thttp_status\tbytes\tsha256\tfetched_utc\n")
            if not omit_manifest_row:
                f.write(f"999/0001/doc.htm\thttps://www.sec.gov/Archives/edgar/data/999/0001/doc.htm\t200\t{size}\t{sha}\t2026-11-21T00:00:00Z\n")
        if remove_raw:
            os.remove(rawfile)
        elif tamper_present_raw:
            with open(rawfile, "w", encoding="utf-8") as f:
                f.write("<p>Tampered content.</p>")
        cols = {name: hdr.split(",") for name, hdr in check.HEADERS.items()}

        def row(table, **vals):
            return [vals.get(c, "") for c in cols[table]]

        rows = {
            "entities": [
                row("entities", entity_id="alpha", name="Alpha", kind="public", tracked="true"),
                row("entities", entity_id="beta", name="Beta", kind="public", tracked="true"),
            ],
            "relationships": [
                row("relationships", tie_id="T0001", giver_id="alpha", receiver_id="beta", flow_type="T1",
                    status="signed", first_recorded="2026-11-21", source_class="filing", verified="true",
                    funds_class="core", anthropic_coi="false"),
            ],
            "amounts": [
                row("amounts", amount_id="A0001", tie_id="T0001", label="investment", currency="USD",
                    value_text="$10 billion", kind="committed", as_of="2026-09-30", status="current",
                    is_computed="false"),
            ],
            "evidence": [
                row("evidence", evidence_id="E0001", tie_id="T0001", amount_id="A0001", source_doc="8-K",
                    accession_or_url="0001", raw_path="raw/999/0001/doc.htm", raw_sha256=evidence_sha or sha,
                    source_class="filing", published="2026-10-01", as_of="2026-09-30", recorded="2026-11-21",
                    status="verified", origin_group="8-K", quote="commitment of $10 billion", verified="true"),
            ],
        }
        for name, header in check.HEADERS.items():
            with open(os.path.join(root, "data", name + ".csv"), "w", encoding="utf-8", newline="") as f:
                f.write(header + "\n")
                for r in rows.get(name, []):
                    f.write(",".join(r) + "\n")
        with open(os.path.join(root, "data", "companies.csv"), "w", encoding="utf-8") as f:
            f.write("entity_id,name,ticker,cik,cik_source,list_membership,category,kind,notes\n")
        return root

    def test_missing_raw_fails_strict_but_passes_manifest_only(self):
        root = self.make_root(remove_raw=True)
        self.assertTrue(any("does not exist" in f for f in check.Checker(root).run()))
        self.assertEqual(check.Checker(root, manifest_only=True).run(), [])

    def test_manifest_only_still_catches_sha_mismatch(self):
        root = self.make_root(remove_raw=True, evidence_sha="0" * 64)
        self.assertTrue(any("raw_sha256 does not match manifest" in f for f in check.Checker(root, manifest_only=True).run()))

    def test_manifest_only_still_catches_missing_manifest_line(self):
        root = self.make_root(remove_raw=True, omit_manifest_row=True)
        self.assertTrue(any("has no line in raw/manifest.tsv" in f for f in check.Checker(root, manifest_only=True).run()))

    def test_manifest_only_still_catches_tampered_present_file(self):
        root = self.make_root(remove_raw=False, tamper_present_raw=True)
        failures = check.Checker(root, manifest_only=True).run()
        self.assertTrue(any("does not match file" in f or "sha256 differs from manifest" in f for f in failures))


if __name__ == "__main__":
    unittest.main(verbosity=2)
