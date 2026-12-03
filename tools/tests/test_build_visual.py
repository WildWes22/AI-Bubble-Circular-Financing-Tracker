#!/usr/bin/env python3
"""Tests for tools/build_visual.py. Run: python3 tools/tests/test_build_visual.py"""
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


def make_mini_repo():
    """Minimal self-contained repo with one strict pair, one broad pair, one SPV intermediary, and manifest URLs."""
    root = tempfile.mkdtemp()
    os.makedirs(os.path.join(root, "data"))
    os.makedirs(os.path.join(root, "raw"))

    with open(os.path.join(root, "data", "companies.csv"), "w", encoding="utf-8") as f:
        f.write("entity_id,name,ticker,cik,cik_source,list_membership,category,kind,notes\n")
        f.write("alpha,Alpha Corp,ALPH,100,,basket,Chips,public,\n")
        f.write("beta,Beta AI,,,,basket,Lab,private,\n")
        f.write("gamma,Gamma Cloud,GAMM,200,,basket,Cloud,public,\n")

    with open(os.path.join(root, "data", "entities.csv"), "w", encoding="utf-8") as f:
        f.write("entity_id,name,kind,ticker,cik,tracked,list_membership,notes\n")
        f.write("alpha,Alpha Corp,public,ALPH,100,true,basket,\n")
        f.write("beta,Beta AI,private,,,true,basket,\n")
        f.write("gamma,Gamma Cloud,public,GAMM,200,true,basket,\n")
        f.write("veh-spv,Vehicle SPV,spv,,,false,,\n")

    with open(os.path.join(root, "data", "relationships.csv"), "w", encoding="utf-8") as f:
        f.write("tie_id,giver_id,receiver_id,intermediary_ids,flow_type,direction,bought,overlap_group,status,deal_verb,press_verb,signed_date,closed_date,first_recorded,last_primary_read,source_class,verified,funds_class,circular_pair_id,anthropic_coi,notes\n")
        f.write("T0001,alpha,beta,veh-spv,T2,out,, ,signed,agreed,,2026-06-01,,2026-11-01,,filing,true,core,CP-alpha-beta:strict,false,\n")
        f.write("T0002,beta,alpha,,P1,out,GPUs,,signed,committed,,2026-06-15,,2026-11-01,,filing,true,purchase,CP-alpha-beta:strict,false,\n")
        f.write("T0003,gamma,beta,,T1,out,,,committed,agreed,,2026-07-01,,2026-11-01,,filing,false,core,CP-beta-gamma:broad,true,\n")
        f.write("T0004,beta,gamma,,P2,out,cloud,,signed,committed,,2026-07-10,,2026-11-01,,filing,true,purchase,CP-beta-gamma:broad,true,\n")

    with open(os.path.join(root, "data", "amounts.csv"), "w", encoding="utf-8") as f:
        f.write("amount_id,tie_id,label,currency,value,value_text,kind,as_of,status,superseded_by,is_computed,formula,inputs,cap_basis,current_covered,collateral_held,conditions,draw_period_end,shares,strike,price_source,price_as_of,fx_rate,fx_source,fx_as_of,notes\n")
        f.write("A0001,T0001,note facility,USD,1000000000,up to $1.0 billion,facility_available,2026-06-01,current,,false,,,,,,,,,,,,,,,\n")
        f.write("A0002,T0002,chip order,USD,2000000000,$2.0 billion,contract_value,2026-06-15,current,,false,,,,,,,,,,,,,,,\n")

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

    def test_payload_structure_strict_first_and_provenance(self):
        payload = bv.build_payload(self.tmp)
        meta = payload["meta"]
        self.assertEqual(meta["entity_count"], 4)
        self.assertEqual(meta["tie_count"], 4)
        self.assertEqual(meta["strict_pair_count"], 1)
        self.assertEqual(meta["broad_pair_count"], 1)
        self.assertEqual(meta["verified_ties"], 3)
        self.assertEqual(meta["unverified_ties"], 1)

        # Strict leads before broad (rules/circular.md).
        self.assertEqual([p["tier"] for p in payload["circular_pairs"]], ["strict", "broad"])

        # Intermediary SPV gets tie_count incremented so it stays connected & sized.
        nodes = {n["id"]: n for n in payload["nodes"]}
        self.assertEqual(nodes["veh-spv"]["kind"], "spv")
        self.assertEqual(nodes["veh-spv"]["tie_count"], 1)
        self.assertEqual(nodes["alpha"]["circular_ring"], "strict")
        self.assertEqual(nodes["beta"]["circular_ring"], "strict")  # strict leads when node is in both
        self.assertEqual(nodes["gamma"]["circular_ring"], "broad")

        # Provenance URL resolves from raw/manifest.tsv.
        edges = {e["tie_id"]: e for e in payload["edges"]}
        self.assertEqual(
            edges["T0001"]["evidence"][0]["source_url"],
            "https://www.sec.gov/Archives/edgar/data/100/0001/doc.htm",
        )
        self.assertEqual(edges["T0001"]["intermediary_ids"], ["veh-spv"])
        self.assertTrue(edges["T0003"]["anthropic_coi"])

    def test_rendered_html_is_offline_self_contained_and_deterministic(self):
        html1 = bv.render_html(self.tmp)
        html2 = bv.render_html(self.tmp)
        self.assertEqual(html1, html2)
        # No external script or stylesheet CDNs.
        self.assertNotIn("<script src=", html1)
        self.assertNotIn("<link rel=\"stylesheet\"", html1)
        embedded = extract_embedded_json(html1)
        self.assertEqual(embedded["meta"]["tie_count"], 4)

    def test_cli_write_and_check_detects_drift(self):
        out = os.path.join(self.tmp, "visual", "index.html")
        tool = os.path.join(ROOT, "tools", "build_visual.py")
        r = subprocess.run([sys.executable, tool, "--root", self.tmp, "--out", out], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.isfile(out))

        r_ok = subprocess.run([sys.executable, tool, "--root", self.tmp, "--out", out, "--check"], capture_output=True, text=True)
        self.assertEqual(r_ok.returncode, 0, r_ok.stderr)

        with open(out, "a", encoding="utf-8") as f:
            f.write("\n<!-- drifted -->\n")
        r_bad = subprocess.run([sys.executable, tool, "--root", self.tmp, "--out", out, "--check"], capture_output=True, text=True)
        self.assertEqual(r_bad.returncode, 1)


class TestRepoVisualBuild(unittest.TestCase):
    """When data/ is present in the checkout, verify the full repo build is deterministic and complete."""

    def test_repo_build_matches_record_and_resolves_provenance(self):
        rels_path = os.path.join(ROOT, "data", "relationships.csv")
        if not os.path.exists(rels_path):
            self.skipTest("data/relationships.csv not present on this branch yet")
        html1 = bv.render_html(ROOT)
        html2 = bv.render_html(ROOT)
        self.assertEqual(html1, html2, "render_html must be deterministic")
        self.assertNotIn("<script src=", html1)
        payload = extract_embedded_json(html1)
        meta = payload["meta"]
        self.assertEqual(meta["strict_pair_count"], 2)
        self.assertEqual(meta["broad_pair_count"], 3)
        self.assertEqual(meta["tie_count"], 55)
        self.assertEqual(meta["entity_count"], 27)
        self.assertEqual(meta["evidence_count"], 121)
        # Strict circular pairs lead before broad (rules/circular.md).
        self.assertEqual([p["tier"] for p in payload["circular_pairs"]], ["strict", "strict", "broad", "broad", "broad"])
        # Every evidence row resolves a primary source URL from raw/manifest.tsv.
        resolved = sum(1 for e in payload["edges"] for ev in e["evidence"] if ev["source_url"])
        self.assertEqual(resolved, 121)


if __name__ == "__main__":
    unittest.main(verbosity=2)
