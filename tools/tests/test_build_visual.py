#!/usr/bin/env python3
"""Tests for tools/build_visual.py. Run: python3 -m pytest -q tools/tests/test_build_visual.py"""
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import build_visual as bv  # noqa: E402
import circular  # noqa: E402


def make_mini_repo():
    """Minimal self-contained repo covering strict, broad (with P3), unverified, SPV intermediary, and web URLs."""
    root = tempfile.mkdtemp()
    os.makedirs(os.path.join(root, "data"))
    os.makedirs(os.path.join(root, "raw"))

    with open(os.path.join(root, "data", "companies.csv"), "w", encoding="utf-8") as f:
        f.write("entity_id,name,ticker,cik,cik_source,list_membership,category,kind,notes\n")
        f.write("alpha,Alpha Corp,ALPH,100,,basket,Chips,public,\n")
        f.write("beta,Beta AI,,,,basket,Lab,private,\n")
        f.write("gamma,Gamma Host,GAMM,200,,basket,Hosting,public,\n")
        f.write("delta,Delta Cloud,,,,basket,Cloud,private,\n")

    with open(os.path.join(root, "data", "entities.csv"), "w", encoding="utf-8") as f:
        f.write("entity_id,name,kind,ticker,cik,tracked,list_membership,notes\n")
        f.write("alpha,Alpha Corp,public,ALPH,100,true,basket,\n")
        f.write("beta,Beta AI,private,,,true,basket,\n")
        f.write("gamma,Gamma Host,public,GAMM,200,true,basket,\n")
        f.write("delta,Delta Cloud,private,,,true,basket,\n")
        f.write("veh-spv,Vehicle SPV,spv,,,false,,\n")

    with open(os.path.join(root, "data", "relationships.csv"), "w", encoding="utf-8") as f:
        f.write("tie_id,giver_id,receiver_id,intermediary_ids,flow_type,direction,bought,overlap_group,status,deal_verb,press_verb,signed_date,closed_date,first_recorded,last_primary_read,source_class,verified,funds_class,circular_pair_id,notes\n")
        f.write("T0001,alpha,beta,veh-spv,T2,out,,,signed,agreed,,2026-06-01,,2026-11-01,,filing,true,core,CP-alpha-beta:strict,\n")
        f.write("T0002,beta,alpha,,P1,out,GPUs,,signed,committed,,2026-06-15,,2026-11-01,,filing,true,purchase,CP-alpha-beta:strict,\n")
        f.write("T0003,gamma,beta,,T5,out,,,committed,agreed,,2026-07-01,,2026-11-01,,filing,true,contingent,CP-beta-gamma:broad,\n")
        f.write("T0004,beta,gamma,,P3,out,colocation,,signed,committed,,2026-07-10,,2026-11-01,,filing,true,purchase,CP-beta-gamma:broad,\n")
        f.write("T0005,delta,alpha,,T1,out,,,signed,agreed,,2026-08-01,,2026-11-01,,filing,true,core,CP-alpha-delta:unverified,\n")
        f.write("T0006,alpha,delta,,P2,out,cloud,,signed,agreed,,2026-08-02,,2026-11-01,,company_release,false,purchase,CP-alpha-delta:unverified,\n")

    with open(os.path.join(root, "data", "amounts.csv"), "w", encoding="utf-8") as f:
        f.write("amount_id,tie_id,label,currency,unit,value,value_text,kind,as_of,status,superseded_by,is_computed,formula,inputs,cap_basis,current_covered,collateral_held,conditions,draw_period_end,shares,strike,price_source,price_as_of,fx_rate,fx_source,fx_as_of,notes\n")
        f.write("A0001,T0001,note facility,USD,USD,1000000000,up to $1.0 billion,facility_available,2026-06-01,current,,false,,,,,,,,,,,,,,,\n")
        f.write("A0002,T0002,chip order,USD,USD,2000000000,$2.0 billion,contract_value,2026-06-15,current,,false,,,,,,,,,,,,,,,\n")

    with open(os.path.join(root, "data", "evidence.csv"), "w", encoding="utf-8") as f:
        f.write("evidence_id,tie_id,amount_id,source_doc,accession_or_url,raw_path,raw_sha256,source_class,published,as_of,recorded,status,origin_group,quote,date_text,verified,notes\n")
        f.write("E0001,T0001,A0001,Alpha 8-K,0001,raw/100/0001/doc.htm,abcd1234,filing,2026-06-02,2026-06-01,2026-11-01,verified,8-K,up to $1.0 billion,,true,\n")

    with open(os.path.join(root, "data", "events.csv"), "w", encoding="utf-8") as f:
        f.write("event_id,tie_id,amount_id,event_date,recorded_date,field_changed,old,new,evidence_id,note\n")

    with open(os.path.join(root, "raw", "manifest.tsv"), "w", encoding="utf-8") as f:
        f.write("file\taddress\thttp_status\tbytes\tsha256\tfetched_utc\n")
        f.write("100/0001/doc.htm\thttps://www.sec.gov/Archives/edgar/data/100/0001/doc.htm\t200\t42\tabcd1234\t2026-11-01T00:00:00Z\n")

    return root


def extract_embedded_json(html_text):
    m = re.search(r'<script id="graph-data" type="application/json">(.*?)</script>', html_text, re.S)
    assert m is not None, "embedded graph-data script block missing"
    return json.loads(m.group(1).replace("<\\/", "</"))


class TestBuildVisual(unittest.TestCase):
    def setUp(self):
        self.tmp = make_mini_repo()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_payload_structure_p3_unverified_and_provenance(self):
        payload = bv.build_payload(self.tmp)
        meta = payload["meta"]
        self.assertEqual(meta["entity_count"], 5)
        self.assertEqual(meta["tie_count"], 6)
        self.assertEqual(meta["strict_pair_count"], 1)
        self.assertEqual(meta["broad_pair_count"], 1)
        self.assertEqual(meta["unverified_pair_count"], 1)

        # Strict leads before broad, then unverified.
        self.assertEqual([p["tier"] for p in payload["circular_pairs"]], ["strict", "broad", "unverified"])

        edges = {e["tie_id"]: e for e in payload["edges"]}
        # P3 must map to purchases layer (never silently fall back to equity).
        self.assertEqual(edges["T0004"]["layer"], "purchases")
        self.assertIn("Hosting", edges["T0004"]["flow_label"])
        self.assertEqual(edges["T0006"]["circular_tier"], "unverified")

        nodes = {n["id"]: n for n in payload["nodes"]}
        self.assertEqual(nodes["delta"]["circular_ring"], "unverified")
        self.assertEqual(nodes["alpha"]["circular_ring"], "strict")
        self.assertEqual(
            edges["T0001"]["evidence"][0]["source_url"],
            "https://www.sec.gov/Archives/edgar/data/100/0001/doc.htm",
        )

    def test_rendered_html_is_offline_self_contained_and_deterministic(self):
        html1 = bv.render_html(self.tmp)
        html2 = bv.render_html(self.tmp)
        self.assertEqual(html1, html2)
        self.assertNotIn("<script src=", html1)
        self.assertNotIn('<link rel="stylesheet"', html1)
        embedded = extract_embedded_json(html1)
        self.assertEqual(embedded["meta"]["tie_count"], 6)

    def test_cli_write_and_check_detects_drift(self):
        out = os.path.join(self.tmp, "visual", "index.html")
        tool = os.path.join(ROOT, "tools", "build_visual.py")
        r = subprocess.run([sys.executable, tool, "--root", self.tmp, "--out", out], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        r_ok = subprocess.run([sys.executable, tool, "--root", self.tmp, "--out", out, "--check"], capture_output=True, text=True)
        self.assertEqual(r_ok.returncode, 0, r_ok.stderr)
        with open(out, "a", encoding="utf-8") as f:
            f.write("\n<!-- drifted -->\n")
        r_bad = subprocess.run([sys.executable, tool, "--root", self.tmp, "--out", out, "--check"], capture_output=True, text=True)
        self.assertEqual(r_bad.returncode, 1)


class TestRepoVisualBuild(unittest.TestCase):
    """Dynamically verify the live repo build matches checked-in CSVs and resolves all source URLs."""

    def test_repo_build_matches_live_csvs_and_resolves_provenance(self):
        rels_path = os.path.join(ROOT, "data", "relationships.csv")
        if not os.path.exists(rels_path):
            self.skipTest("data/relationships.csv not present")
        with open(rels_path, newline="", encoding="utf-8") as f:
            rels = list(csv.DictReader(f))
        with open(os.path.join(ROOT, "data", "entities.csv"), newline="", encoding="utf-8") as f:
            ents = list(csv.DictReader(f))
        with open(os.path.join(ROOT, "data", "evidence.csv"), newline="", encoding="utf-8") as f:
            evs = list(csv.DictReader(f))

        _, found = circular.compute(rels, circular.parents_of(ents))
        want_strict = sum(1 for _, s, _ in found if s == "strict")
        want_broad = sum(1 for _, s, _ in found if s == "broad")
        want_unv = sum(1 for _, s, _ in found if s == "unverified")

        html1 = bv.render_html(ROOT)
        html2 = bv.render_html(ROOT)
        self.assertEqual(html1, html2, "render_html must be deterministic")
        self.assertNotIn("<script src=", html1)
        payload = extract_embedded_json(html1)
        meta = payload["meta"]
        self.assertEqual(meta["tie_count"], len(rels))
        self.assertEqual(meta["entity_count"], len(ents))
        self.assertEqual(meta["evidence_count"], len(evs))
        self.assertEqual(meta["strict_pair_count"], want_strict)
        self.assertEqual(meta["broad_pair_count"], want_broad)
        self.assertEqual(meta["unverified_pair_count"], want_unv)
        resolved = sum(1 for e in payload["edges"] for ev in e["evidence"] if ev["source_url"].startswith(("http://", "https://")))
        self.assertEqual(resolved, len(evs))
        # Every node carries a concise display_name without redundant parentheticals.
        for n in payload["nodes"]:
            self.assertTrue(n["display_name"], n["id"])
            self.assertNotIn("(", n["display_name"], f"redundant parens in display_name: {n}")
            self.assertLessEqual(len(n["display_name"]), 24, f"overlong display_name: {n}")

    def test_format_display_name_fallbacks(self):
        self.assertEqual(bv.format_display_name("spacex", "Space Exploration Technologies Corp. (SpaceX; xAI)"), "SpaceX")
        self.assertEqual(bv.format_display_name("acme-ai-spv", "acme-ai-spv"), "Acme AI SPV")
        self.assertEqual(bv.format_display_name("example", "Example Systems, Inc. (Example)"), "Example Systems")

    def test_format_amount_headline_and_plain_summary(self):
        self.assertEqual(bv.format_amount_headline("2920000000", "USD", "USD"), "$2.92B")
        self.assertEqual(bv.format_amount_headline("1250000000", "USD_per_month", "USD"), "$1.25B / mo")
        self.assertEqual(bv.format_amount_headline("325000", "GPUs", ""), "325,000 GPUs")
        self.assertEqual(bv.format_amount_headline("", "shares", "", "58970907", "206.58"), "58.97M shares @ $206.58")
        self.assertEqual(bv.format_amount_headline("", "shares", "", "2696678", "100.00"), "2.7M shares @ $100")
        self.assertEqual(bv.format_amount_headline("", "none", ""), "")
        # Every flow_type in FLOW_LABELS has singular and plural action templates.
        self.assertEqual(set(bv.FLOW_ACTIONS.keys()), set(bv.FLOW_LABELS.keys()))
        self.assertEqual(set(bv.FLOW_ACTIONS_PLURAL.keys()), set(bv.FLOW_LABELS.keys()))

        # Escrow must never beat a primary cap; party-specific stake beats multi-party aggregate; warrant shares beat kind=other asset.
        t3_pick = bv.pick_headline_amount("T3", [
            {"amount_id": "A0016", "status": "current", "kind": "cap", "unit": "USD", "value": "", "formatted_value": "", "label": "lease guarantee", "cap_basis": ""},
            {"amount_id": "A0111", "status": "current", "kind": "escrow", "unit": "USD", "value": "470000000", "formatted_value": "$470M", "label": "escrow", "cap_basis": ""},
        ])
        self.assertEqual(t3_pick["amount_id"], "A0016")

        t1_pick = bv.pick_headline_amount("T1", [
            {"amount_id": "A0138", "status": "current", "kind": "target_mou", "unit": "USD", "value": "5000000000", "formatted_value": "$5B", "label": "Cornerstone Investors aggregate", "cap_basis": "not NVIDIA alone"},
            {"amount_id": "A0139", "status": "current", "kind": "target_mou", "unit": "USD", "value": "3000000000", "formatted_value": "$3B", "label": "NVIDIA stated share", "cap_basis": "NVIDIA share"},
        ])
        self.assertEqual(t1_pick["amount_id"], "A0139")

        t5_pick = bv.pick_headline_amount("T5", [
            {"amount_id": "A0197", "status": "current", "kind": "other", "unit": "shares", "value": "", "formatted_value": "2.7M shares @ $100", "label": "AWS Warrant shares", "cap_basis": ""},
            {"amount_id": "A0208", "status": "current", "kind": "other", "unit": "USD", "value": "50000000", "formatted_value": "$50M", "label": "vested asset", "cap_basis": ""},
        ])
        self.assertEqual(t5_pick["amount_id"], "A0197")


if __name__ == "__main__":
    unittest.main(verbosity=2)
