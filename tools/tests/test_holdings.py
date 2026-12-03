#!/usr/bin/env python3
"""Tests for tools/holdings.py (the 13F holdings reader). Run: python3 tools/tests/test_holdings.py

Exit 0 when every test passes; the failing assertions are printed otherwise. Standard library only.
Three groups:
  1. the name matcher, on EDGAR spellings of tracked companies and on look-alikes that must NOT match;
  2. the parser, on the real NVIDIA 13F-HR already in raw/ (expected values copied from its
     information_table.xml) and on a small synthetic pre-2023 table in a temporary folder;
  3. the command line: refusals, --tracked, --csv, and that a run changes nothing under raw/ or data/.
"""
import csv
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
TOOL = os.path.join(ROOT, "tools", "holdings.py")
sys.path.insert(0, os.path.join(ROOT, "tools"))
import holdings  # noqa: E402
import render_13f_examples as render  # noqa: E402

NVDA_13F = os.path.join(ROOT, "raw", "1045810", "000104581026000084")

# EDGAR spellings seen in 13F tables, and the entity_id each must resolve to ("" = must not match).
MATCH_CASES = {
    "COREWEAVE INC": "coreweave",
    "NEBIUS GROUP N.V.": "nebius",
    "SPACE EXPLORATION TECHN CORP": "spacex",
    "NVIDIA CORP": "nvidia",
    "NVIDIA CORPORATION": "nvidia",
    "ADVANCED MICRO DEVICES": "amd",
    "META PLATFORMS INC": "meta",
    "ALPHABET INC": "alphabet",
    "AMAZON COM INC": "amazon",
    "MICROSOFT CORP": "microsoft",
    "ORACLE CORP": "oracle",
    "ARM HOLDINGS PLC": "arm",
    "ASML HOLDING N V": "asml",
    "DELL TECHNOLOGIES INC": "dell",
    "MICRON TECHNOLOGY INC": "micron",
    "TAIWAN SEMICONDUCTOR MFG LTD": "tsmc",
    "SK HYNIX INC": "sk-hynix",
    "SUPER MICRO COMPUTER INC": "super-micro",
    "APPLIED MATLS INC": "applied-materials",
    "KLA CORP": "kla",
    "IREN LTD": "iren",
    "EATON CORP PLC": "eaton",
    "VERTIV HOLDINGS CO": "vertiv",
    "DIGITAL REALTY TRUST INC": "digital-realty",
    "CORE SCIENTIFIC INC": "core-scientific",
    "CIPHER MINING INC": "cipher",
    "SOFTBANK GROUP CORP": "softbank",
    "DIGITAL RLTY TR INC": "digital-realty",     # EDGAR abbreviation (Vanguard 13F)
    "CIPHER DIGITAL INC": "cipher",              # Cipher Mining renamed (BlackRock 13F)
    # must not match
    "INTEL CORP": "",
    "COHERENT CORP": "",
    "META MATERIALS INC": "",       # starts with "meta" but is not Meta Platforms
    "CORE CIVIC INC": "",           # starts with "core" but is not Core Scientific
    "ARMSTRONG WORLD INDS INC": "", # starts with "arm" as letters, not as a word
    "DELLA CORP": "",
    "APPLIED OPTOELECTRONICS INC": "",
    "DIGITAL TURBINE INC": "",
    "SUPER LEAGUE ENTERPRISE INC": "",
    "HYPERION DEFI INC": "",         # the Hyperion SPV is kind=spv and cannot be a 13F issuer
    "EATON VANCE TAX MANAGED BUY WRITE": "",   # a fund family, not Eaton Corp
    "EATON VANCE CORP": "",
    "OPENAI INC": "",                # kind=private: not matched even by its own name
    "ANTHROPIC INC": "",             # kind=private (listing pending) until companies.csv says public
}

SYNTHETIC_TABLE = """<?xml version="1.0" encoding="UTF-8"?>
<informationTable xmlns="http://www.sec.gov/edgar/document/thirteenf/informationtable">
<infoTable><nameOfIssuer>COREWEAVE INC</nameOfIssuer><titleOfClass>COM CL A</titleOfClass><cusip>21873S108</cusip>
<value>1234</value><shrsOrPrnAmt><sshPrnamt>100</sshPrnamt><sshPrnamtType>SH</sshPrnamtType></shrsOrPrnAmt>
<investmentDiscretion>SOLE</investmentDiscretion><votingAuthority><Sole>100</Sole><Shared>0</Shared><None>0</None></votingAuthority></infoTable>
<infoTable><nameOfIssuer>INTEL CORP</nameOfIssuer><titleOfClass>COM</titleOfClass><cusip>458140100</cusip>
<value>99</value><shrsOrPrnAmt><sshPrnamt>7</sshPrnamt><sshPrnamtType>PRN</sshPrnamtType></shrsOrPrnAmt>
<investmentDiscretion>SOLE</investmentDiscretion><votingAuthority><Sole>7</Sole><Shared>0</Shared><None>0</None></votingAuthority></infoTable>
<infoTable><nameOfIssuer>NVIDIA CORP</nameOfIssuer><titleOfClass>COM</titleOfClass><cusip>67066G104</cusip>
<value>500</value><shrsOrPrnAmt><sshPrnamt>10</sshPrnamt><sshPrnamtType>SH</sshPrnamtType></shrsOrPrnAmt><putCall>CALL</putCall>
<investmentDiscretion>DFND</investmentDiscretion><otherManager>12</otherManager><votingAuthority><Sole>0</Sole><Shared>10</Shared><None>0</None></votingAuthority></infoTable>
</informationTable>
"""
SYNTHETIC_PRIMARY = """<?xml version="1.0" encoding="UTF-8"?>
<edgarSubmission xmlns="http://www.sec.gov/edgar/thirteenffiler"><headerData><submissionType>13F-HR/A</submissionType>
<filerInfo><periodOfReport>12-31-2022</periodOfReport></filerInfo></headerData></edgarSubmission>
"""


def tree_hashes(*dirs):
    out = {}
    for d in dirs:
        for dp, _, fns in os.walk(d):
            for fn in fns:
                p = os.path.join(dp, fn)
                with open(p, "rb") as f:
                    out[p] = hashlib.sha256(f.read()).hexdigest()
    return out


def run(*args):
    return subprocess.run([sys.executable, TOOL, *args], cwd=ROOT, capture_output=True, text=True)


class TestMatcher(unittest.TestCase):
    def setUp(self):
        self.companies = holdings.load_companies()

    def test_norm(self):
        self.assertEqual(holdings.norm("ASML Holding (NY-listed ADR)"), "asml")
        self.assertEqual(holdings.norm("NEBIUS GROUP N.V."), "nebius")
        self.assertEqual(holdings.norm("Space Exploration Technologies (SpaceX)"), "space exploration technologies")
        self.assertEqual(holdings.norm("Meta Platforms"), "meta platforms")

    def test_spellings(self):
        for issuer, expected in MATCH_CASES.items():
            with self.subTest(issuer=issuer):
                self.assertEqual(holdings.match_issuer(issuer, self.companies), expected)

    def test_every_alias_is_needed(self):
        saved = dict(holdings.ALIASES)
        try:
            for prefix, eid in saved.items():
                holdings.ALIASES = {k: v for k, v in saved.items() if k != prefix}
                self.assertEqual(holdings.match_issuer(prefix.upper() + " CORP", self.companies), "",
                                 f"alias {prefix!r} is redundant: the name rules already match it")
            holdings.ALIASES = saved
            for prefix, eid in saved.items():
                self.assertEqual(holdings.match_issuer(prefix.upper() + " CORP", self.companies), eid)
        finally:
            holdings.ALIASES = saved

    def test_every_exclusion_is_needed(self):
        saved = set(holdings.EXCLUDE)
        try:
            for prefix in saved:
                holdings.EXCLUDE = saved - {prefix}
                self.assertNotEqual(holdings.match_issuer(prefix.upper() + " CORP", self.companies), "",
                                    f"exclusion {prefix!r} is redundant: nothing matches it anyway")
            holdings.EXCLUDE = saved
            for prefix in saved:
                self.assertEqual(holdings.match_issuer(prefix.upper() + " CORP", self.companies), "")
        finally:
            holdings.EXCLUDE = saved

    def test_only_public_companies_match(self):
        with open(holdings.COMPANIES, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r["kind"] != "public":
                    with self.subTest(entity=r["entity_id"], kind=r["kind"]):
                        self.assertEqual(holdings.match_issuer(r["name"].upper() + " INC", self.companies), "")

    def test_every_tracked_company_name_matches_itself(self):
        # Each company's own name, written as EDGAR would (upper case, "INC"), resolves to its entity_id.
        with open(holdings.COMPANIES, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r["kind"] == "public":   # listed companies are the ones that appear as 13F issuers
                    with self.subTest(entity=r["entity_id"]):
                        self.assertEqual(holdings.match_issuer(r["name"].upper() + " INC", self.companies),
                                         r["entity_id"])


class TestParserOnNvidia13F(unittest.TestCase):
    def test_primary_doc(self):
        form, period, name = holdings.read_primary(NVDA_13F)
        self.assertEqual((form, period, name), ("13F-HR", "09-30-2026", "NVIDIA CORP"))

    def test_table_found_once(self):
        tables = list(holdings.info_tables(NVDA_13F))
        self.assertEqual(len(tables), 1)
        self.assertTrue(tables[0][0].endswith("information_table.xml"))

    def test_rows(self):
        r = run(NVDA_13F)
        self.assertEqual(r.returncode, 0, r.stderr)
        rows = list(csv.DictReader(r.stdout.splitlines(), delimiter="\t"))
        self.assertEqual(len(rows), 8)
        by_issuer = {row["issuer"]: row for row in rows}
        self.assertEqual(set(by_issuer), {"COHERENT CORP", "COREWEAVE INC", "GENERATE BIOMEDICINES INC", "INTEL CORP",
                                          "NEBIUS GROUP N.V.", "NOKIA CORP", "SPACE EXPLORATION TECHN CORP",
                                          "SYNOPSYS INC"})
        cw = by_issuer["COREWEAVE INC"]
        self.assertEqual((cw["value_usd"], cw["shares"], cw["share_type"], cw["cusip"], cw["issuer_entity"]),
                         ("4113227313", "47213353", "SH", "21873S108", "coreweave"))
        self.assertEqual(list(rows[0].keys()), ["filer_entity", "filer_cik", "accession", "period", "form", "issuer",
                                                "class", "cusip", "value_usd", "shares", "share_type", "put_call",
                                                "other_manager", "class_kind", "issuer_entity", "raw_path"])
        for row in rows:   # NVIDIA holds common stock only
            self.assertEqual(row["class_kind"], "stake")
        for row in rows:   # NVIDIA's own table has no options and no other managers
            self.assertEqual((row["put_call"], row["other_manager"]), ("", ""))
        self.assertEqual((by_issuer["NEBIUS GROUP N.V."]["value_usd"], by_issuer["NEBIUS GROUP N.V."]["issuer_entity"]),
                         ("280809479", "nebius"))
        self.assertEqual((by_issuer["SPACE EXPLORATION TECHN CORP"]["value_usd"],
                          by_issuer["SPACE EXPLORATION TECHN CORP"]["shares"],
                          by_issuer["SPACE EXPLORATION TECHN CORP"]["issuer_entity"]),
                         ("19683145466", "130472925", "spacex"))
        for issuer in ("COHERENT CORP", "GENERATE BIOMEDICINES INC", "INTEL CORP", "NOKIA CORP", "SYNOPSYS INC"):
            self.assertEqual(by_issuer[issuer]["issuer_entity"], "")
        for row in rows:
            self.assertEqual((row["filer_entity"], row["filer_cik"], row["accession"], row["period"], row["form"]),
                             ("nvidia", "1045810", "000104581026000084", "09-30-2026", "13F-HR"))
            self.assertEqual(row["raw_path"], "raw/1045810/000104581026000084/information_table.xml")
        self.assertIn("1 information table(s); 8 holding(s); 3 in tracked companies", r.stderr)

    def test_tracked_flag(self):
        r = run(NVDA_13F, "--tracked")
        rows = list(csv.DictReader(r.stdout.splitlines(), delimiter="\t"))
        self.assertEqual([row["issuer_entity"] for row in rows], ["coreweave", "nebius", "spacex"])


class TestParserOnSyntheticTable(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.folder = os.path.join(self.tmp, "000000000023000001")
        os.makedirs(self.folder)
        with open(os.path.join(self.folder, "primary_doc.xml"), "w", encoding="utf-8") as f:
            f.write(SYNTHETIC_PRIMARY)
        with open(os.path.join(self.folder, "form13fInfoTable.xml"), "w", encoding="utf-8") as f:
            f.write(SYNTHETIC_TABLE)
        with open(os.path.join(self.folder, "other.xml"), "w", encoding="utf-8") as f:
            f.write("<root><notATable/></root>")
        with open(os.path.join(self.folder, "broken.xml"), "w", encoding="utf-8") as f:
            f.write("<informationTable><unclosed>")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_finds_table_by_root_not_by_name(self):
        tables = list(holdings.info_tables(self.folder))
        self.assertEqual([os.path.basename(p) for p, _ in tables], ["form13fInfoTable.xml"])

    def test_primary_amendment_and_period(self):
        form, period, _ = holdings.read_primary(self.folder)
        self.assertEqual((form, period), ("13F-HR/A", "12-31-2022"))

    def test_pre_2023_values_marked_thousands(self):
        _, root = next(holdings.info_tables(self.folder))
        _, period, _ = holdings.read_primary(self.folder)
        thousands = holdings.in_thousands(period)
        self.assertTrue(thousands)
        self.assertTrue(holdings.in_thousands("12-31-2022"))
        self.assertFalse(holdings.in_thousands("03-31-2023"))
        self.assertFalse(holdings.in_thousands("09-30-2026"))
        self.assertFalse(holdings.in_thousands(""))
        rows = [(holdings.text(it, "nameOfIssuer"), holdings.text(it, "value"), holdings.text(it, "sshPrnamt"),
                 holdings.text(it, "sshPrnamtType") + (" (thousands)" if thousands else ""))
                for it in root if holdings.strip_ns(it.tag) == "infoTable"]
        self.assertEqual(rows, [("COREWEAVE INC", "1234", "100", "SH (thousands)"),
                                ("INTEL CORP", "99", "7", "PRN (thousands)"),
                                ("NVIDIA CORP", "500", "10", "SH (thousands)")])

    def test_put_call_and_other_manager_read(self):
        _, root = next(holdings.info_tables(self.folder))
        its = [it for it in root if holdings.strip_ns(it.tag) == "infoTable"]
        self.assertEqual([(holdings.text(it, "putCall"), holdings.text(it, "otherManager")) for it in its],
                         [("", ""), ("", ""), ("CALL", "12")])


class TestClassifierFixtures(unittest.TestCase):
    """The worked cases: real rows in tools/tests/fixtures/13f_cases.xml and classes in 13f_class_cases.csv."""

    def test_every_fixture_row_classifies_as_expected(self):
        rows = list(render.fixture_rows())
        self.assertGreaterEqual(len(rows), 12)
        for expect, reason, source, it in rows:
            with self.subTest(issuer=holdings.text(it, "nameOfIssuer"), cls=holdings.text(it, "titleOfClass")):
                self.assertIn(expect, holdings.KINDS, "fixture expects a kind the tool does not emit")
                self.assertTrue(reason and source, "every fixture row needs a reason and a source")
                got = holdings.classify(holdings.text(it, "titleOfClass"), holdings.text(it, "sshPrnamtType"),
                                        holdings.text(it, "putCall"))
                self.assertEqual(got, expect)

    def test_every_class_case_classifies_as_expected(self):
        cases = render.class_cases()
        self.assertGreaterEqual(len(cases), 9)
        for r in cases:
            with self.subTest(cls=r["class"], put_call=r["put_call"]):
                self.assertIn(r["expect"], holdings.KINDS)
                self.assertEqual(holdings.classify(r["class"], r["share_type"], r["put_call"]), r["expect"])

    def test_fixture_covers_every_kind(self):
        kinds = {e for e, _, _, _ in render.fixture_rows()} | {r["expect"] for r in render.class_cases()}
        self.assertEqual(kinds, set(holdings.KINDS))

    def test_every_kind_named_in_instruction(self):
        with open(render.INSTRUCTION, encoding="utf-8") as f:
            txt = f.read()
        sec2 = txt[txt.index("## 2. Read the new raw files"):txt.index("## 3. Write rows")]
        for kind in holdings.KINDS:
            with self.subTest(kind=kind):
                self.assertIn(f"**{kind}**", sec2)

    def test_instruction_block_matches_rendered_fixtures(self):
        self.assertEqual(render.block_in_instruction(), render.render())

    def test_classify_edge_cases(self):
        c = holdings.classify
        self.assertEqual(c("COM", "SH", ""), "stake")
        self.assertEqual(c("COM", "SH", "CALL"), "option")
        self.assertEqual(c("COM", "SH", "PUT"), "option")
        self.assertEqual(c("OPTIONS", "SH", ""), "option")
        self.assertEqual(c("NOTE 1.000% 1/0", "PRN", ""), "bond")
        self.assertEqual(c("*W EXP 01/01/203", "SH", ""), "warrant")
        self.assertEqual(c("WARRANTS", "SH", ""), "warrant")
        self.assertEqual(c("RIGHT 99/99/9999", "SH", ""), "right")
        self.assertEqual(c("SP ADR PFD A", "SH", ""), "preferred")
        self.assertEqual(c("7.25% DEP SHS A", "SH", ""), "preferred")
        for cls in ("GROWTH ETF", "NASDAQ 100 EQ WT", "TRS FLT RT BD", "ARTIFICIAL ETF", "COM UNIT", "UNIT SER 1",
                    "SPONSORED ADS", "CAP STK CL C", "SPON ADR NEW", "AMER REG 1 CERT"):
            with self.subTest(cls=cls):
                self.assertEqual(c(cls, "SH", ""), "stake")

    def test_positions_sum_the_alphabet_class_c_rows(self):
        header = ["filer_entity", "filer_cik", "accession", "period", "form", "issuer", "class", "cusip", "value_usd",
                  "shares", "share_type", "put_call", "other_manager", "class_kind", "issuer_entity", "raw_path"]
        rows = []
        for expect, _, _, it in render.fixture_rows():
            t = lambda k: holdings.text(it, k)  # noqa: E731
            rows.append(["blackrock", "2012383", "000201238326003985", "09-30-2026", "13F-HR", t("nameOfIssuer"),
                         t("titleOfClass"), t("cusip"), t("value"), t("sshPrnamt"), t("sshPrnamtType"), t("putCall"),
                         t("otherManager"), expect, holdings.match_issuer(t("nameOfIssuer"), holdings.load_companies()), "x"])
        pos = holdings.positions(rows, header)
        key = ("blackrock", "2012383", "000201238326003985", "ALPHABET INC", "CAP STK CL C", "02079K107")
        self.assertEqual((pos[key]["rows"], pos[key]["value"], pos[key]["shares"]),
                         (3, 4042813996 + 8223760 + 46612482372, 11864806 + 24135 + 136797800))
        self.assertEqual(pos[key]["issuer_entity"], "alphabet")
        self.assertEqual(sum(p["rows"] for p in pos.values()), len(rows))


class TestCommandLine(unittest.TestCase):
    def test_refuses_path_outside_raw(self):
        r = run(os.path.join(ROOT, "data"))
        self.assertEqual(r.returncode, 1)
        self.assertIn("not under raw/", r.stderr)

    def test_refuses_csv_under_raw_or_data(self):
        for bad in ("raw/x.csv", "data/x.csv", "data/../raw/x.csv"):
            with self.subTest(path=bad):
                r = run(NVDA_13F, "--csv", bad)
                self.assertEqual(r.returncode, 1)
                self.assertIn("refusing to write under", r.stderr)
                self.assertFalse(os.path.exists(os.path.join(ROOT, bad)))

    def test_csv_matches_stdout(self):
        tmp = tempfile.mkdtemp()
        try:
            out = os.path.join(tmp, "h.csv")
            r = run(NVDA_13F, "--csv", out)
            self.assertEqual(r.returncode, 0, r.stderr)
            stdout_rows = list(csv.reader(r.stdout.splitlines(), delimiter="\t"))
            with open(out, newline="", encoding="utf-8") as f:
                file_rows = list(csv.reader(f))
            self.assertEqual(stdout_rows, file_rows)
            self.assertEqual(len(file_rows), 9)   # header + 8
        finally:
            shutil.rmtree(tmp)

    def test_full_run_changes_nothing(self):
        before = tree_hashes(os.path.join(ROOT, "raw"), os.path.join(ROOT, "data"))
        r = run()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(tree_hashes(os.path.join(ROOT, "raw"), os.path.join(ROOT, "data")), before)
        rows = list(csv.DictReader(r.stdout.splitlines(), delimiter="\t"))
        self.assertGreaterEqual(len(rows), 8)   # at least the NVIDIA table; more once other 13Fs land


if __name__ == "__main__":
    unittest.main(verbosity=2)
