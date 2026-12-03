#!/usr/bin/env python3
"""Propose data/holders.csv rows from holders' filings saved under raw/ (rules/sources.md section 8).

The parser reads filings saved by tools/fetch_holders.py and appends candidate rows to a runtime staging file
(staging/holders_candidates.tsv). It never writes to data/: a reviewer or builder session verifies each candidate
against the raw file before entering rows.

What it reads:
  - an N-PORT-P primary_doc.xml: every invstOrSec whose name or title matches a vehicle phrase (from
    data/vehicles.csv issuer names and staging/vehicle_search.tsv phrases, compared after normalising case,
    punctuation and the abbreviations filers use, HLDGS for HOLDINGS and the like). The candidate carries the
    element text exactly as written: balance (par), valUSD (value), pctVal, annualizedRt, maturityDt, the
    LoanX or CUSIP identifier, and the report date and series name from the header.
  - a 10-Q, 10-K or N-CSR HTML document: every place the phrase appears, with 300 characters of rendered text
    around it as the quote. Par, value, coupon and maturity are left empty: schedules of investments differ
    too much between filers to read by script without inventing a figure, so the session reads the line.

Usage:
  python3 tools/parse_holders.py raw/2005563/000141036826056341 [more folders]   # the folders to read
  python3 tools/parse_holders.py --run runs/holders_20261121T050000Z.md            # every folder a run saved
Writes only staging/holders_candidates.tsv (appending candidates not already listed). Standard library only.
"""
import argparse
import csv
import hashlib
import html
import os
import re
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "raw")
VEHICLES = os.path.join(ROOT, "data", "vehicles.csv")
SEARCH = os.path.join(ROOT, "staging", "vehicle_search.tsv")
CANDIDATES = os.path.join(ROOT, "staging", "holders_candidates.tsv")
COLUMNS = ["raw_path", "raw_sha256", "form", "holder_cik", "accession", "holder_name", "report_date", "instrument",
           "instrument_kind_guess", "par_text", "value_text", "pct_net_assets_text", "coupon_text", "maturity_text",
           "identifier", "quote", "matched_phrase", "vehicle_id", "note"]
ABBREVIATIONS = {"HLDGS": "HOLDINGS", "HLDG": "HOLDING", "CORP": "CORPORATION", "CO": "COMPANY", "INTL": "INTERNATIONAL",
                 "INFRASTR": "INFRASTRUCTURE", "LTD": "LIMITED", "INC": "INCORPORATED", "LP": "L P", "L.P.": "L P",
                 "LLC": "L L C", "L.L.C.": "L L C"}


def normalise(s):
    """Upper case, punctuation to spaces, filers' abbreviations expanded, single spaces."""
    s = s.upper()
    s = re.sub(r"[^A-Z0-9.]+", " ", s)
    words = []
    for w in s.split():
        w2 = ABBREVIATIONS.get(w) or ABBREVIATIONS.get(w.rstrip("."))
        words.append(w2 if w2 else w.rstrip("."))
    return " ".join(" ".join(words).split())


def phrases():
    """[(phrase, vehicle_id or '')] from data/vehicles.csv and staging/vehicle_search.tsv, longest first."""
    out = []
    if os.path.exists(VEHICLES):
        with open(VEHICLES, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r.get("issuer_name"):
                    out.append((r["issuer_name"], r["vehicle_id"]))
    if os.path.exists(SEARCH):
        with open(SEARCH, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                if r.get("phrase") and r["phrase"] not in [p for p, _ in out]:
                    out.append((r["phrase"], ""))
    return sorted(out, key=lambda x: -len(x[0]))


def match(text, phr):
    """The first (phrase, vehicle_id) whose normalised form is in the normalised text, or None."""
    n = normalise(text)
    for p, vid in phr:
        if normalise(p) in n:
            return p, vid
    return None


def strip_ns(tag):
    return tag.split("}", 1)[1] if "}" in tag else tag


def find(el, name):
    for e in el.iter():
        if strip_ns(e.tag) == name:
            return e
    return None


def text(el, name):
    e = find(el, name) if el is not None else None
    return (e.text or "").strip() if e is not None and e.text else ""


def kind_guess(sec):
    cat = text(sec, "assetCat")
    title = (text(sec, "title") + " " + text(sec, "name")).lower()
    if cat in ("LON",) or "loan" in title:
        return "loan"
    if cat in ("DBT",) or "note" in title or "bond" in title:
        return "note"
    if cat in ("EC", "EP") or "equity" in title or "membership" in title or "units" in title:
        return "equity"
    return "other"


def parse_nport(path, phr, rel, sha, folder):
    tree = ET.parse(path)
    root = tree.getroot()
    gen = find(root, "genInfo")
    reg_name = text(gen, "regName")
    series = text(gen, "seriesName")
    cik = text(gen, "regCik").lstrip("0")
    rep = text(gen, "repPdDate")
    acc = folder.split("/")[-1]
    acc = f"{acc[:10]}-{acc[10:12]}-{acc[12:]}" if len(acc) == 18 else acc
    out = []
    for sec in root.iter():
        if strip_ns(sec.tag) != "invstOrSec":
            continue
        name, title = text(sec, "name"), text(sec, "title")
        m = match(name + " " + title, phr)
        if not m:
            continue
        ident = ""
        cusip = text(sec, "cusip")
        for other in sec.iter():
            if strip_ns(other.tag) == "other" and other.get("value"):
                ident = f"{other.get('otherDesc', '')} {other.get('value')}".strip()
                break
        if not ident and cusip and set(cusip) != {"0"}:
            ident = f"CUSIP {cusip}"
        out.append({"raw_path": rel, "raw_sha256": sha, "form": "NPORT-P", "holder_cik": cik, "accession": acc,
                    "holder_name": series or reg_name, "report_date": rep, "instrument": title or name,
                    "instrument_kind_guess": kind_guess(sec), "par_text": text(sec, "balance"),
                    "value_text": text(sec, "valUSD"), "pct_net_assets_text": text(sec, "pctVal"),
                    "coupon_text": text(sec, "annualizedRt"), "maturity_text": text(sec, "maturityDt"),
                    "identifier": ident, "quote": name, "matched_phrase": m[0], "vehicle_id": m[1],
                    "note": "; ".join(x for x in [f"couponKind {text(sec, 'couponKind')}" if text(sec, "couponKind") else "",
                                                  f"fairValLevel {text(sec, 'fairValLevel')}" if text(sec, "fairValLevel") else "",
                                                  f"registrant {reg_name}" if series and reg_name else "",
                                                  f"units {text(sec, 'units')}" if text(sec, "units") else ""] if x)})
    return out


def rendered(path):
    t = open(path, encoding="utf-8", errors="replace").read()
    t = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", t, flags=re.S | re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    t = html.unescape(t).replace("\xa0", " ")
    return " ".join(t.split())


def registrant_of(path):
    raw = open(path, encoding="utf-8", errors="replace").read()
    m = re.search(r'name="dei:EntityRegistrantName"[^>]*>(.*?)<', raw, flags=re.S | re.I)
    if m:
        return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", m.group(1))).split())
    m = re.search(r"<title>(.*?)</title>", raw, flags=re.S | re.I)
    return " ".join(html.unescape(m.group(1)).split()) if m else ""


REVERSE = {}
for _a, _f in ABBREVIATIONS.items():
    REVERSE.setdefault(_f, []).append(_a)


def phrase_regex(p):
    """A regex matching the phrase in rendered text, each word also in the abbreviated forms filers use."""
    parts = []
    for w in p.split():
        forms = {w}
        full = ABBREVIATIONS.get(w.upper()) or w.upper()
        forms.add(full)
        for a in REVERSE.get(full, []):
            forms.add(a)
        parts.append("(?:" + "|".join(re.escape(x) for x in sorted(forms, key=len, reverse=True)) + ")\\.?")
    return re.compile(r"\s+".join(parts), flags=re.I)


def parse_html(path, phr, rel, sha, folder, form):
    t = rendered(path)
    cik = folder.split("/")[0]
    acc = folder.split("/")[-1]
    acc = f"{acc[:10]}-{acc[10:12]}-{acc[12:]}" if len(acc) == 18 else acc
    holder = registrant_of(path)
    out = []
    seen = set()
    for p, vid in phr:
        for m in phrase_regex(p).finditer(t):
            quote = t[max(0, m.start() - 120):m.end() + 180].strip()
            key = quote[:80]
            if key in seen:
                continue
            seen.add(key)
            out.append({"raw_path": rel, "raw_sha256": sha, "form": form, "holder_cik": cik, "accession": acc,
                        "holder_name": holder, "report_date": "", "instrument": "", "instrument_kind_guess": "",
                        "par_text": "", "value_text": "", "pct_net_assets_text": "", "coupon_text": "",
                        "maturity_text": "", "identifier": "", "quote": quote, "matched_phrase": p, "vehicle_id": vid,
                        "note": "schedule-of-investments line: read the table around the quote and fill par, value, coupon and maturity from it; report_date is the balance-sheet date"})
    return out


def folders_from_run(record):
    out = []
    for line in open(record, encoding="utf-8"):
        for m in re.finditer(r"raw/(\d+/\d{18})/", line):
            if m.group(1) not in out:
                out.append(m.group(1))
    return out


def existing_keys():
    keys = set()
    if os.path.exists(CANDIDATES):
        with open(CANDIDATES, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                keys.add((r["raw_path"], r["instrument"], r["identifier"], r["quote"][:80]))
    return keys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folders", nargs="*", help="raw/<cik>/<accession> folders")
    ap.add_argument("--run", help="a runs/holders_*.md record; read every folder it saved")
    args = ap.parse_args()
    folders = [f.replace("raw/", "").strip("/") for f in args.folders]
    if args.run:
        folders += folders_from_run(args.run)
    if not folders:
        print("nothing to read: name folders or --run a record")
        return
    phr = phrases()
    if not phr:
        print("no vehicle phrases: data/vehicles.csv and staging/vehicle_search.tsv are empty")
        return
    rows = []
    for folder in folders:
        full = os.path.join(RAW, folder)
        if not os.path.isdir(full):
            print(f"missing: raw/{folder}")
            continue
        for fn in sorted(os.listdir(full)):
            if fn == "index.json":
                continue
            path = os.path.join(full, fn)
            rel = f"raw/{folder}/{fn}"
            sha = hashlib.sha256(open(path, "rb").read()).hexdigest()
            if fn.lower().endswith(".xml"):
                try:
                    rows += parse_nport(path, phr, rel, sha, folder)
                except ET.ParseError as e:
                    print(f"{rel}: not parseable XML ({e})")
            elif fn.lower().endswith((".htm", ".html", ".txt")):
                form = "10-Q" if "10q" in fn.lower() or re.search(r"-\d{8}\.htm$", fn) else "10-K/N-CSR/other"
                rows += parse_html(path, phr, rel, sha, folder, form)
    known = existing_keys()
    new = [r for r in rows if (r["raw_path"], r["instrument"], r["identifier"], r["quote"][:80]) not in known]
    os.makedirs(os.path.dirname(CANDIDATES), exist_ok=True)
    write_header = not os.path.exists(CANDIDATES)
    with open(CANDIDATES, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, delimiter="\t", lineterminator="\n")
        if write_header:
            w.writeheader()
        for r in new:
            w.writerow(r)
    print(f"candidates found: {len(rows)}; new: {len(new)}; written to staging/holders_candidates.tsv")


if __name__ == "__main__":
    main()
