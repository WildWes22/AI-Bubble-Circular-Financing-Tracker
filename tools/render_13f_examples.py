#!/usr/bin/env python3
"""Render the 13F worked examples for docs/builder_instruction.md from the test fixtures, so the runbook,
the fixtures, and the classifier cannot drift apart.

Usage:
  python3 tools/render_13f_examples.py            # print the block
  python3 tools/render_13f_examples.py --check    # exit 1 if the block in docs/builder_instruction.md differs

Reads tools/tests/fixtures/13f_cases.xml (real rows, each preceded by a comment `expect=<kind> | <reason> | <source>`)
and tools/tests/fixtures/13f_class_cases.csv (classes seen in real tables for which the issuer or amounts were not
copied). Writes nothing; --check only compares. The block in the instruction sits between the two marker lines
below and is replaced by hand with this script's output whenever a fixture changes.
"""
import csv
import os
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import holdings  # noqa: E402

FIXTURE_XML = os.path.join(ROOT, "tools", "tests", "fixtures", "13f_cases.xml")
FIXTURE_CSV = os.path.join(ROOT, "tools", "tests", "fixtures", "13f_class_cases.csv")
INSTRUCTION = os.path.join(ROOT, "docs", "builder_instruction.md")
BEGIN = "<!-- 13f-examples:begin (rendered by tools/render_13f_examples.py; edit the fixtures, not this block) -->"
END = "<!-- 13f-examples:end -->"


def fixture_rows():
    """Yield (expect, reason, source, infoTable element) in file order. Comments are kept by the parser."""
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
    root = ET.parse(FIXTURE_XML, parser=parser).getroot()
    pending = None
    for node in root:
        if node.tag is ET.Comment:
            txt = (node.text or "").strip()
            if txt.startswith("expect="):
                parts = [p.strip() for p in txt.split("|")]
                pending = (parts[0][len("expect="):].strip(), parts[1] if len(parts) > 1 else "",
                           parts[2] if len(parts) > 2 else "")
        elif holdings.strip_ns(node.tag) == "infoTable":
            if pending is None:
                raise SystemExit(f"{FIXTURE_XML}: infoTable without an expect= comment before it")
            yield pending + (node,)
            pending = None


def class_cases():
    with open(FIXTURE_CSV, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def fmt_row(it):
    t = lambda k: holdings.text(it, k)  # noqa: E731
    parts = [f"`{t('nameOfIssuer')}`", f"`{t('titleOfClass')}`"]
    if t("cusip"):
        parts.append(f"CUSIP {t('cusip')}")
    if t("value"):
        parts.append(f"value {t('value')}")
    if t("sshPrnamt") or t("sshPrnamtType"):
        parts.append(f"{t('sshPrnamt')} `{t('sshPrnamtType')}`".strip())
    if t("putCall"):
        parts.append(f"putCall `{t('putCall')}`")
    if t("otherManager"):
        parts.append(f"otherManager {t('otherManager')}")
    return ", ".join(parts)


def render():
    lines = [BEGIN,
             "  - Worked examples, each a real 13F table row (`tools/tests/fixtures/13f_cases.xml`; the tests in "
             "`tools/tests/test_holdings.py` hold each to its kind; `class_kind` in `tools/holdings.py` gives the same answer):"]
    for expect, reason, source, it in fixture_rows():
        got = holdings.classify(holdings.text(it, "titleOfClass"), holdings.text(it, "sshPrnamtType"), holdings.text(it, "putCall"))
        mark = "" if got == expect else f" **(classifier says {got}: fixture and tool disagree)**"
        lines.append(f"    - {fmt_row(it)} → **{expect}**{mark}. {reason} ({source})")
    lines.append("  - Classes seen in real tables whose issuer or amounts were not copied (`tools/tests/fixtures/13f_class_cases.csv`):")
    for r in class_cases():
        got = holdings.classify(r["class"], r["share_type"], r["put_call"])
        mark = "" if got == r["expect"] else f" **(classifier says {got}: fixture and tool disagree)**"
        pc = f", putCall `{r['put_call']}`" if r["put_call"] else ""
        lines.append(f"    - `{r['class']}`, `{r['share_type']}`{pc} → **{r['expect']}**{mark}. {r['reason']} ({r['source']})")
    lines.append(END)
    return "\n".join(lines) + "\n"


def block_in_instruction():
    with open(INSTRUCTION, encoding="utf-8") as f:
        txt = f.read()
    if BEGIN not in txt or END not in txt:
        return None
    start = txt.index(BEGIN)
    end = txt.index(END, start) + len(END)
    return txt[start:end] + "\n"


if __name__ == "__main__":
    out = render()
    if "--check" in sys.argv[1:]:
        have = block_in_instruction()
        if have is None:
            print("docs/builder_instruction.md: markers not found", file=sys.stderr)
            sys.exit(1)
        if have != out:
            print("docs/builder_instruction.md: 13F examples block differs from the rendered fixtures", file=sys.stderr)
            sys.exit(1)
        print("13F examples block matches the fixtures")
    else:
        sys.stdout.write(out)
