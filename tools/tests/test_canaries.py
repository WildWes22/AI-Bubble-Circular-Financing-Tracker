#!/usr/bin/env python3
"""Canaries: deliberately broken records that the checkers must reject.

Two purposes. First, each canary pins one rule: if a later edit to tools/check.py, tools/circular.py or
tools/check_description.py lets a canary through, this file goes red, so a loosened checker cannot pass quietly.
Second, `TestLoosenedCheckerIsCaughtByReference` is the proof of the grading rule in .github/workflows/ci.yml:
it builds a loosened copy of the checker (the hash comparison removed), shows that the loosened copy passes a bad
row, and shows that the reference checker, the one CI takes from main, still fails it.

Run: python3 tools/tests/test_canaries.py
"""
import importlib.util
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
TOOLS = os.path.join(ROOT, "tools")
sys.path.insert(0, TOOLS)
import check  # noqa: E402
import circular  # noqa: E402
import check_description as cd  # noqa: E402

RAW_BODY = "<p>The Company recorded debt of $ 2,181 million and $ 10,716 million within Debt and finance leases.</p>"


def repo(**over):
    """A minimal record in a temp dir: one entity pair, one tie, one amount, one evidence row on one raw file,
    all valid; `over` replaces whole rows (lists of field values) by table name."""
    root = tempfile.mkdtemp()
    os.makedirs(os.path.join(root, "data"))
    os.makedirs(os.path.join(root, "raw", "1181412", "0001"))
    rawfile = os.path.join(root, "raw", "1181412", "0001", "doc.htm")
    with open(rawfile, "w", encoding="utf-8") as f:
        f.write(RAW_BODY)
    sha = check.sha256_of(rawfile)
    size = os.path.getsize(rawfile)
    with open(os.path.join(root, "raw", "manifest.tsv"), "w", encoding="utf-8") as f:
        f.write("file\taddress\thttp_status\tbytes\tsha256\tfetched_utc\n")
        f.write(f"1181412/0001/doc.htm\thttps://x\t200\t{size}\t{sha}\t2026-11-21T00:00:00Z\n")
    cols = {name: hdr.split(",") for name, hdr in check.HEADERS.items()}

    def row(table, **vals):
        return [vals.get(c, "") for c in cols[table]]

    rows = {
        "entities": [row("entities", entity_id="spacex", name="SpaceX", kind="public", tracked="true"),
                     row("entities", entity_id="valor", name="Valor", kind="private", tracked="false")],
        "relationships": [row("relationships", tie_id="T0001", giver_id="valor", receiver_id="spacex", flow_type="T8",
                              status="signed", first_recorded="2026-11-21", source_class="filing", verified="true",
                              funds_class="other", anthropic_coi="false")],
        "amounts": [row("amounts", amount_id="A0001", tie_id="T0001", label="debt", currency="USD",
                        value_text="$ 2,181 million and $ 10,716 million", kind="drawn_outstanding", as_of="2026-09-30",
                        status="current", is_computed="false")],
        "evidence": [row("evidence", evidence_id="E0001", tie_id="T0001", amount_id="A0001", source_doc="10-Q",
                         accession_or_url="0001", raw_path="raw/1181412/0001/doc.htm", raw_sha256=sha, source_class="filing",
                         published="2026-10-22", as_of="2026-09-30", recorded="2026-11-21", status="verified",
                         origin_group="10-Q", quote="recorded debt of $ 2,181 million", verified="true")],
    }
    rows.update(over)
    for name, hdr in check.HEADERS.items():
        with open(os.path.join(root, "data", name + ".csv"), "w", encoding="utf-8", newline="") as f:
            f.write(hdr + "\n")
            for r in rows.get(name, []):
                f.write(",".join('"' + v.replace('"', '""') + '"' if ("," in v or '"' in v) else v for v in r) + "\n")
    with open(os.path.join(root, "data", "companies.csv"), "w", encoding="utf-8") as f:
        f.write("entity_id,name,ticker,cik,cik_source,list_membership,category,kind,notes\nspacex,SpaceX,SPCX,1181412,,basket,Company,public,\n")
    return root, sha, row


class TestCleanRepoPasses(unittest.TestCase):
    def test_the_fixture_itself_is_clean(self):
        root, _, _ = repo()
        self.assertEqual(check.Checker(root).run(), [])


class TestCanaries(unittest.TestCase):
    """Each case must fail under the checker; the asserted text names the rule it pins."""

    def failures(self, **over):
        root, sha, row = repo()
        if over:
            root, sha, row = repo(**{k: v(sha, row) for k, v in over.items()})
        return check.Checker(root).run()

    def test_wrong_hash_rule_3(self):
        f = self.failures(evidence=lambda sha, row: [row("evidence", evidence_id="E0001", tie_id="T0001", amount_id="A0001", source_doc="10-Q",
                                                         accession_or_url="0001", raw_path="raw/1181412/0001/doc.htm", raw_sha256="0" * 64,
                                                         source_class="filing", published="2026-10-22", as_of="2026-09-30", recorded="2026-11-21",
                                                         status="verified", origin_group="10-Q", quote="recorded debt", verified="true")])
        self.assertTrue(any("raw_sha256 does not match" in x for x in f), f)

    def test_quote_not_in_file(self):
        f = self.failures(evidence=lambda sha, row: [row("evidence", evidence_id="E0001", tie_id="T0001", amount_id="A0001", source_doc="10-Q",
                                                         accession_or_url="0001", raw_path="raw/1181412/0001/doc.htm", raw_sha256=sha,
                                                         source_class="filing", published="2026-10-22", as_of="2026-09-30", recorded="2026-11-21",
                                                         status="verified", origin_group="10-Q", quote="recorded debt of $ 2,182 million", verified="true")])
        self.assertTrue(any("quote not found" in x for x in f), f)

    def test_date_text_not_in_file(self):
        f = self.failures(evidence=lambda sha, row: [row("evidence", evidence_id="E0001", tie_id="T0001", amount_id="A0001", source_doc="10-Q",
                                                         accession_or_url="0001", raw_path="raw/1181412/0001/doc.htm", raw_sha256=sha,
                                                         source_class="filing", published="2026-10-22", as_of="2026-09-30", recorded="2026-11-21",
                                                         status="verified", origin_group="10-Q", quote="recorded debt",
                                                         date_text="as of December 31, 2026", verified="true")])
        self.assertTrue(any("date_text not found" in x for x in f), f)

    def test_raw_path_outside_raw_rule_3(self):
        f = self.failures(evidence=lambda sha, row: [row("evidence", evidence_id="E0001", tie_id="T0001", amount_id="A0001", source_doc="10-Q",
                                                         accession_or_url="0001", raw_path="staging/doc.htm", raw_sha256=sha, source_class="filing",
                                                         published="2026-10-22", as_of="2026-09-30", recorded="2026-11-21", status="verified",
                                                         origin_group="10-Q", quote="recorded debt", verified="false")])
        self.assertTrue(any("is not under raw/" in x for x in f), f)

    def test_amount_without_evidence_rule_2(self):
        f = self.failures(evidence=lambda sha, row: [row("evidence", evidence_id="E0001", tie_id="T0001", amount_id="", source_doc="10-Q",
                                                         accession_or_url="0001", raw_path="raw/1181412/0001/doc.htm", raw_sha256=sha,
                                                         source_class="filing", published="2026-10-22", as_of="2026-09-30", recorded="2026-11-21",
                                                         status="verified", origin_group="10-Q", quote="recorded debt", verified="true")])
        self.assertTrue(any("no evidence row (rule 2)" in x for x in f), f)

    def test_amount_without_kind_rule_4(self):
        f = self.failures(amounts=lambda sha, row: [row("amounts", amount_id="A0001", tie_id="T0001", label="debt", currency="USD",
                                                        value_text="$ 2,181 million", kind="", as_of="2026-09-30", status="current", is_computed="false")])
        self.assertTrue(any("kind and value_text are required" in x for x in f), f)

    def test_superseded_without_pointer(self):
        f = self.failures(amounts=lambda sha, row: [row("amounts", amount_id="A0001", tie_id="T0001", label="debt", currency="USD",
                                                        value_text="$ 2,181 million", kind="drawn_outstanding", as_of="2026-09-30",
                                                        status="superseded", is_computed="false")])
        self.assertTrue(any("superseded without superseded_by" in x for x in f), f)

    def test_superseded_without_event_row(self):
        f = self.failures(amounts=lambda sha, row: [row("amounts", amount_id="A0001", tie_id="T0001", label="debt", currency="USD",
                                                        value_text="$ 2,181 million", kind="drawn_outstanding", as_of="2026-09-30",
                                                        status="superseded", superseded_by="A0002", is_computed="false"),
                                                    row("amounts", amount_id="A0002", tie_id="T0001", label="debt", currency="USD",
                                                        value_text="$ 2,300 million", kind="drawn_outstanding", as_of="2026-12-31",
                                                        status="current", is_computed="false")])
        self.assertTrue(any("superseded but no events.csv row" in x for x in f), f)
        self.assertFalse(any("superseded without superseded_by" in x for x in f), f)

    def test_funds_class_must_follow_flow_type(self):
        f = self.failures(relationships=lambda sha, row: [row("relationships", tie_id="T0001", giver_id="valor", receiver_id="spacex", flow_type="T8",
                                                              status="signed", first_recorded="2026-11-21", source_class="filing", verified="true",
                                                              funds_class="core", anthropic_coi="false")])
        self.assertTrue(any("requires funds_class 'other'" in x for x in f), f)

    def test_hand_set_circular_pair_rule_6(self):
        f = self.failures(relationships=lambda sha, row: [row("relationships", tie_id="T0001", giver_id="valor", receiver_id="spacex", flow_type="T8",
                                                              status="signed", first_recorded="2026-11-21", source_class="filing", verified="true",
                                                              funds_class="other", circular_pair_id="CP-spacex-valor:strict", anthropic_coi="false")])
        self.assertTrue(any("differs from the rule's result" in x for x in f), f)

    def test_altered_raw_file_rule_8(self):
        root, sha, row = repo()
        with open(os.path.join(root, "raw", "1181412", "0001", "doc.htm"), "a", encoding="utf-8") as fh:
            fh.write(" ")
        f = check.Checker(root).run()
        self.assertTrue(any("rule 8" in x for x in f), f)


class TestCircularCanary(unittest.TestCase):
    def test_one_way_money_is_not_a_pair(self):
        rows = [{"tie_id": "T1", "giver_id": "a", "receiver_id": "b", "flow_type": "T2", "funds_class": "core", "status": "signed"},
                {"tie_id": "T2", "giver_id": "a", "receiver_id": "b", "flow_type": "P1", "funds_class": "purchase", "status": "signed"}]
        labels, found = circular.compute(rows)
        self.assertEqual(found, [])
        rows[1]["giver_id"], rows[1]["receiver_id"] = "b", "a"
        labels, found = circular.compute(rows)
        self.assertEqual([s for _, s, _ in found], ["strict"])


class TestDescriptionCanary(unittest.TestCase):
    def test_a_missing_element_is_missing(self):
        toks = cd.tokens("The crons are `30 21 * * 1-5` and `15 3 * * 2-6`.")
        self.assertTrue(cd.stated("30 21 * * 1-5", toks))
        self.assertFalse(cd.stated("45 3 * * 2-6", toks))

    def test_a_substring_does_not_state_an_element(self):
        toks = cd.tokens("Forms: `S-1MEF`, `10-K/A`.")
        self.assertFalse(cd.stated("S-1", toks))
        self.assertFalse(cd.stated("10-K", toks))


class TestLoosenedCheckerIsCaughtByReference(unittest.TestCase):
    """The proof of the grading rule: a pull request that loosens the checker passes its own bad row; main's
    copy of the checker still fails it."""

    def loosened_checker(self):
        with open(os.path.join(TOOLS, "check.py"), encoding="utf-8") as fh:
            src = fh.read()
        hole = "        if sha.lower() != actual:\n"
        self.assertIn(hole, src, "the hash comparison this test removes is no longer where it expects; update the test")
        src = src.replace(hole, "        if False:  # loosened: hashes are no longer compared\n")
        d = tempfile.mkdtemp()
        p = os.path.join(d, "check_loosened.py")
        with open(p, "w", encoding="utf-8") as f:
            f.write(src)
        spec = importlib.util.spec_from_file_location("check_loosened", p)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_loosened_passes_bad_row_and_reference_fails_it(self):
        root, sha, row = repo()
        root, _, _ = repo(evidence=[row("evidence", evidence_id="E0001", tie_id="T0001", amount_id="A0001", source_doc="10-Q",
                                        accession_or_url="0001", raw_path="raw/1181412/0001/doc.htm", raw_sha256="0" * 64,
                                        source_class="filing", published="2026-10-22", as_of="2026-09-30", recorded="2026-11-21",
                                        status="verified", origin_group="10-Q", quote="recorded debt", verified="true")])
        loosened = self.loosened_checker()
        self.assertEqual([x for x in loosened.Checker(root).run() if "raw_sha256" in x], [],
                         "the loosened checker was expected to let the wrong hash through")
        reference = check.Checker(root).run()
        self.assertTrue(any("raw_sha256 does not match" in x for x in reference), reference)


if __name__ == "__main__":
    unittest.main(verbosity=2)
