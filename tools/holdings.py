#!/usr/bin/env python3
"""Read every 13F-HR information table under raw/ and list the holdings, marking those whose issuer is a
tracked company (data/companies.csv). A tracked company appearing in another tracked company's 13F is a
stake candidate for relationships.csv (flow type T1, giver = filer, receiver = issuer); this tool is the reading
list for that, not the row. Every holding in every table is printed, matched or not, so nothing is hidden
by the matcher; `--tracked` narrows the output to matches once the full list has been seen.

Usage:
  python3 tools/holdings.py                     # every 13F information table under raw/
  python3 tools/holdings.py raw/<cik>/<acc>/    # one filing folder
  python3 tools/holdings.py --tracked           # only holdings in tracked companies
  python3 tools/holdings.py --csv FILE          # also write the rows to FILE (outside raw/ and data/)

Columns (TSV to stdout): filer_entity, filer_cik, accession, period, form, issuer, class, cusip, value_usd,
shares, share_type, put_call, other_manager, class_kind, issuer_entity (empty when no tracked company matches), raw_path.
class_kind is one of stake, bond, preferred, option, warrant, right (see classify()); only a `stake` row in a tracked
issuer is a candidate T1 row. --positions sums the rows of one filer, issuer, class and CUSIP (one position can appear
once per other manager) and prints the row count summed.
put_call is the table's putCall (CALL or PUT; empty for a stock position); other_manager is its otherManager
number(s), so a position reported once per manager can be seen for what it is and summed before a row is written.
Only companies with kind=public in data/companies.csv are matched: a private company or an SPV cannot be a 13F
issuer, and their names collide with listed look-alikes (Hyperion DeFi is not the Hyperion SPV).
Values are as filed: in whole dollars for reports from 2023 on (the SEC dropped the thousands convention
in January 2023); earlier tables are in thousands and are marked `(thousands)` in share_type.
Standard library only; reads raw/ and data/companies.csv; writes nothing unless --csv names a file.
"""
import argparse
import csv
import os
import re
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "raw")
COMPANIES = os.path.join(ROOT, "data", "companies.csv")

# Words dropped from both sides before names are compared. Legal-form and generic words only.
SUFFIXES = {"corp", "corporation", "inc", "incorporated", "co", "company", "ltd", "limited", "plc", "llc",
            "lp", "holdings", "holding", "hldgs", "hldg", "group", "grp", "nv", "n", "v", "sa", "ag", "se",
            "adr", "ads", "new", "cl", "class", "com", "common", "stock", "shs", "ordinary", "shares"}
# Issuer names that cannot be matched from the company name alone. Each maps the start of the
# issuer name as 13F filers write it to an entity_id in data/companies.csv.
ALIASES = {"taiwan semiconductor": "tsmc", "space exploration": "spacex", "applied matls": "applied-materials",
           "digital rlty": "digital-realty",      # EDGAR's abbreviation of Digital Realty Trust
           "cipher digital": "cipher"}            # Cipher Mining renamed itself Cipher Digital (CUSIP 17253J106)
# Issuer names that must never match, although a company name is their prefix.
EXCLUDE = {"eaton vance"}                         # Eaton Vance funds are not Eaton Corp


# What a table row is, from its class, share type and put/call. The worked cases behind these
# rules are tools/tests/fixtures/13f_cases.xml and 13f_class_cases.csv (real rows from public SEC 13F-HR
# tables); tools/tests/test_holdings.py holds each to its expected kind, and
# docs/builder_instruction.md carries a block rendered from the same files by tools/render_13f_examples.py.
KINDS = ("stake", "bond", "preferred", "option", "warrant", "right")
PREFERRED_MARKS = ("PFD", "DEP SHS", "DEP CONV", "DEP CUM")


def classify(title_of_class, share_type, put_call):
    """Return one of KINDS. Checked in this order, first match wins."""
    cls = " ".join((title_of_class or "").upper().split())
    words = cls.split()
    if (share_type or "").strip().upper() == "PRN":
        return "bond"                       # principal amount: a note or bond, whatever the class says
    if (put_call or "").strip().upper() in ("CALL", "PUT") or cls == "OPTIONS":
        return "option"
    if cls.startswith("*W") or "WARRANT" in words or "WARRANTS" in words:
        return "warrant"                    # 13F tables write warrants as "*W EXP <date>"
    if cls.startswith("RIGHT"):
        return "right"
    if "PFD" in words or any(m in cls for m in PREFERRED_MARKS[1:]):
        return "preferred"                  # includes depositary preferreds and "SP ADR PFD A"
    return "stake"                          # common equity: COM, CAP STK, ADR/ADS, UNIT classes, ETF classes


def positions(rows, header):
    """Group rows by filer, issuer, class and CUSIP; sum shares and values; count the table rows summed.
    One 13F table can list one position once per other manager (BlackRock: 23 rows of Alphabet class C)."""
    ix = {h: i for i, h in enumerate(header)}
    out = {}
    for r in rows:
        key = (r[ix["filer_entity"]], r[ix["filer_cik"]], r[ix["accession"]], r[ix["issuer"]], r[ix["class"]], r[ix["cusip"]])
        p = out.setdefault(key, {"rows": 0, "value": 0, "shares": 0, "class_kind": r[ix["class_kind"]],
                                 "issuer_entity": r[ix["issuer_entity"]], "share_type": r[ix["share_type"]]})
        p["rows"] += 1
        p["value"] += int(r[ix["value_usd"]] or 0)
        p["shares"] += int(r[ix["shares"]] or 0)
    return out


def norm(name):
    name = re.sub(r"\(.*?\)", " ", name)                 # drop parentheticals, e.g. "(NY-listed ADR)"
    toks = re.sub(r"[^a-z0-9 ]", " ", name.lower()).split()
    toks = [t for t in toks if t not in SUFFIXES]
    return " ".join(toks)


def load_companies():
    out = []
    with open(COMPANIES, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            out.append((r["entity_id"], norm(r["name"]), (r.get("cik") or "").strip(), (r.get("kind") or "").strip()))
    return out


def match_issuer(issuer, companies):
    n = norm(issuer)
    for prefix in EXCLUDE:
        if n == prefix or n.startswith(prefix + " "):
            return ""
    for prefix, eid in ALIASES.items():
        if n == prefix or n.startswith(prefix + " "):
            return eid
    for eid, cname, _, kind in companies:
        if not cname or kind != "public":
            continue
        if n == cname:
            return eid
        # Prefix match ("micron" for "micron technology") only for names long enough not to be a word
        # that starts other names; short names must match exactly.
        if len(cname) >= 4 and n.startswith(cname + " "):
            return eid
    return ""


def filer_of(cik, companies):
    for eid, _, c, _ in companies:
        if c and c.lstrip("0") == cik.lstrip("0"):
            return eid
    return ""


def strip_ns(tag):
    return tag.split("}", 1)[1] if "}" in tag else tag


def text(elem, path):
    for child in elem.iter():
        if strip_ns(child.tag) == path:
            return (child.text or "").strip()
    return ""


def in_thousands(period):
    """True when the report period is before 2023: 13F values were reported in thousands of dollars until the
    SEC's January 2023 change to whole dollars. period is MM-DD-YYYY as primary_doc.xml writes it."""
    year = period[-4:] if period else ""
    return year.isdigit() and int(year) < 2023


def read_primary(folder):
    p = os.path.join(folder, "primary_doc.xml")
    if not os.path.isfile(p):
        return "", "", ""
    root = ET.parse(p).getroot()
    return text(root, "submissionType"), text(root, "periodOfReport"), text(root, "name")


def info_tables(folder):
    for name in sorted(os.listdir(folder)):
        if not name.lower().endswith(".xml") or name == "primary_doc.xml":
            continue
        path = os.path.join(folder, name)
        try:
            root = ET.parse(path).getroot()
        except ET.ParseError:
            continue
        if strip_ns(root.tag) == "informationTable":
            yield path, root


def folders(args_paths):
    if args_paths:
        for p in args_paths:
            ap = os.path.abspath(p)
            if not ap.startswith(RAW + os.sep):
                sys.exit(f"refusing {p}: not under raw/")
            yield ap
        return
    for cik in sorted(os.listdir(RAW)):
        d = os.path.join(RAW, cik)
        if not os.path.isdir(d):
            continue
        for acc in sorted(os.listdir(d)):
            f = os.path.join(d, acc)
            if os.path.isdir(f):
                yield f


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("paths", nargs="*", help="filing folders under raw/ (default: all)")
    ap.add_argument("--tracked", action="store_true", help="print only holdings in tracked companies")
    ap.add_argument("--csv", help="also write the rows to this file")
    ap.add_argument("--positions", action="store_true",
                    help="print one line per position (filer, issuer, class, CUSIP) with rows summed, instead of rows")
    args = ap.parse_args()
    if args.csv:
        acsv = os.path.abspath(args.csv)
        for banned in (RAW, os.path.join(ROOT, "data")):
            if acsv.startswith(banned + os.sep):
                sys.exit(f"refusing to write under {os.path.relpath(banned, ROOT)}/")
    companies = load_companies()
    header = ["filer_entity", "filer_cik", "accession", "period", "form", "issuer", "class", "cusip",
              "value_usd", "shares", "share_type", "put_call", "other_manager", "class_kind", "issuer_entity", "raw_path"]
    rows = []
    tables = 0
    for folder in folders(args.paths):
        cik = os.path.basename(os.path.dirname(folder))
        acc = os.path.basename(folder)
        for path, root in info_tables(folder):
            tables += 1
            form, period, _ = read_primary(folder)
            thousands = in_thousands(period)
            for it in root:
                if strip_ns(it.tag) != "infoTable":
                    continue
                issuer = text(it, "nameOfIssuer")
                stype = text(it, "sshPrnamtType") + (" (thousands)" if thousands else "")
                cls, pc = text(it, "titleOfClass"), text(it, "putCall")
                rows.append([filer_of(cik, companies), cik, acc, period, form, issuer, cls,
                             text(it, "cusip"), text(it, "value"), text(it, "sshPrnamt"), stype,
                             pc, text(it, "otherManager"), classify(cls, text(it, "sshPrnamtType"), pc),
                             match_issuer(issuer, companies), os.path.relpath(path, ROOT)])
    TRACKED = header.index("issuer_entity")
    shown = [r for r in rows if r[TRACKED]] if args.tracked else rows
    w = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    if args.positions:
        pos = positions(shown, header)
        w.writerow(["filer_entity", "filer_cik", "accession", "issuer", "class", "cusip", "class_kind",
                    "issuer_entity", "table_rows", "value_usd", "shares", "share_type"])
        for key, p in pos.items():
            w.writerow(list(key) + [p["class_kind"], p["issuer_entity"], p["rows"], p["value"], p["shares"], p["share_type"]])
    else:
        w.writerow(header)
        w.writerows(shown)
    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8") as f:
            cw = csv.writer(f)
            cw.writerow(header)
            cw.writerows(shown)
    print(f"{tables} information table(s); {len(rows)} holding(s); {sum(1 for r in rows if r[TRACKED])} in tracked "
          f"companies", file=sys.stderr)


if __name__ == "__main__":
    main()
