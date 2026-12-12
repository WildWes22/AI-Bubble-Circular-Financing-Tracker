#!/usr/bin/env python3
"""Cross-layer contract tests enforced in CI.

Three grouped contracts:
  1. Import Closure (ast): every .py file under tools/ and tools/tests/ resolves all
     non-stdlib imports within this repository.
  2. Schema Parity: every CSV present under data/ has a header matching tools/verify.py.
  3. Visual & Web-Source Integrity: tools/build_visual.py covers every flow_type and
     circular_pair_id suffix in data/relationships.csv, built visual HTML contains zero
     local ../raw/ links, and 100% of raw_path references resolve to http(s):// URLs in
     raw/manifest.tsv.
"""
import ast
import csv
import importlib.util
import os
import pathlib
import sys
import sysconfig
import unittest

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import build_visual as bv  # noqa: E402
import circular  # noqa: E402
import verify  # noqa: E402


def _is_stdlib_module(name: str) -> bool:
    stdlib_names = getattr(sys, "stdlib_module_names", None)
    if stdlib_names is not None:
        return name in stdlib_names
    if name in sys.builtin_module_names or name == "__future__":
        return True
    spec = importlib.util.find_spec(name)
    if spec is None or spec.origin is None:
        return False
    if spec.origin in ("built-in", "frozen"):
        return True
    stdlib_dir = os.path.realpath(sysconfig.get_paths().get("stdlib", ""))
    origin = os.path.realpath(spec.origin)
    return bool(stdlib_dir) and origin.startswith(stdlib_dir) and "site-packages" not in origin


class TestCrossLayerContracts(unittest.TestCase):
    def test_contract_1_import_closure(self):
        local_modules = {p.stem for p in (ROOT / "tools").glob("*.py")}
        local_modules |= {p.stem for p in (ROOT / "tools" / "tests").glob("*.py")}

        missing = []
        for py in sorted(list((ROOT / "tools").glob("*.py")) + list((ROOT / "tools" / "tests").glob("*.py"))):
            tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        if top != "pytest" and top not in local_modules and not _is_stdlib_module(top):
                            missing.append((py.relative_to(ROOT).as_posix(), top))
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    top = node.module.split(".")[0]
                    if top != "pytest" and top not in local_modules and not _is_stdlib_module(top):
                        missing.append((py.relative_to(ROOT).as_posix(), top))
        self.assertEqual(missing, [], f"Unresolved non-stdlib imports: {missing}")

    def test_contract_2_schema_parity(self):
        data_dir = ROOT / "data"
        if not data_dir.is_dir():
            self.skipTest("data/ directory not present")
        for csv_path in sorted(data_dir.glob("*.csv")):
            name = csv_path.stem
            self.assertIn(name, verify.HEADERS, f"data/{csv_path.name} missing from verify.HEADERS")
            with csv_path.open(newline="", encoding="utf-8") as f:
                header = ",".join(next(csv.reader(f)))
            allowed = (verify.HEADERS[name], *verify.OPTIONAL_HEADERS.get(name, ()))
            self.assertIn(header, allowed, f"data/{csv_path.name} header mismatch against verify.HEADERS")

    def test_contract_3_visual_enum_and_web_source_integrity(self):
        rels_path = ROOT / "data" / "relationships.csv"
        if not rels_path.is_file():
            self.skipTest("data/relationships.csv not present")
        with rels_path.open(newline="", encoding="utf-8") as f:
            rels = list(csv.DictReader(f))

        # Every flow_type defined in verify.py and present in relationships.csv is covered by build_visual.py.
        verify_flows = verify.ENUMS[("relationships", "flow_type")]
        live_flows = {r["flow_type"] for r in rels}
        self.assertTrue(verify_flows <= set(bv.FLOW_LABELS), f"Missing FLOW_LABELS: {verify_flows - set(bv.FLOW_LABELS)}")
        self.assertTrue(verify_flows <= set(bv.LAYER_BY_FLOW), f"Missing LAYER_BY_FLOW: {verify_flows - set(bv.LAYER_BY_FLOW)}")
        self.assertTrue(live_flows <= set(bv.FLOW_LABELS), f"Uncovered live flow_types: {live_flows - set(bv.FLOW_LABELS)}")
        self.assertTrue((circular.BUY_STRICT | circular.BUY_BROAD) <= verify_flows)

        # Every circular_pair_id suffix in live data is explicitly handled by build_visual.CIRCULAR_TIERS.
        live_suffixes = {r["circular_pair_id"].split(":")[-1] for r in rels if ":" in r["circular_pair_id"]}
        self.assertTrue(
            live_suffixes <= set(bv.CIRCULAR_TIERS),
            f"Uncovered circular_pair_id suffixes: {live_suffixes - set(bv.CIRCULAR_TIERS)}",
        )

        # Rendered visual HTML must never link to local ../raw/ files.
        rendered = bv.render_html(str(ROOT))
        self.assertNotIn("../raw/", rendered, "Rendered visual contains forbidden local ../raw/ link")

        # 100% of raw_path references across data/ CSVs resolve to http(s):// URLs in raw/manifest.tsv.
        manifest = {}
        with (ROOT / "raw" / "manifest.tsv").open(newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                manifest[r["file"]] = r
        bad_urls = []
        for tbl in ("evidence.csv", "holders.csv", "financials.csv", "concentrations.csv"):
            p = ROOT / "data" / tbl
            if not p.is_file():
                continue
            with p.open(newline="", encoding="utf-8") as f:
                for idx, r in enumerate(csv.DictReader(f), 2):
                    rp = r.get("raw_path", "")
                    if not rp:
                        continue
                    rel = rp[4:] if rp.startswith("raw/") else rp
                    addr = manifest.get(rel, {}).get("address", "")
                    if not addr.startswith(("http://", "https://")):
                        bad_urls.append((tbl, idx, rp, addr))
        self.assertEqual(bad_urls, [], f"Non-HTTP or missing manifest URLs: {bad_urls[:5]}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
