#!/usr/bin/env python3
"""First-pass sentence extractor: list every sentence in a filing that names a counterparty beside an
obligation keyword. Output is a reading list for a reviewer or builder session, not a record row.

Usage:
  python3 tools/extract_sentences.py raw/<cik>/<accession>/            # one filing folder
  python3 tools/extract_sentences.py --since-manifest-line N           # every folder whose files were
                                                                        # added at or after manifest line N
Writes TSV to stdout: file, sentence_no, counterparties, keywords, sentence; notes about folders with no
.htm go to stderr. Folders must be under raw/. Standard library only; reads raw/ and data/; writes no file.
"""
import argparse
import csv
import html
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "raw")

KEYWORDS = ["guarantee", "guaranty", "guaranties", "backstop", "residual value", "warrant", "escrow",
            "convertible", "promissory note", "note purchase", "loan", "credit facility", "term loan",
            "lease", "sale-leaseback", "prepayment", "prepaid", "purchase commitment", "purchase obligation",
            "equity investment", "private placement", "securities purchase agreement", "stock purchase",
            "indicated an interest", "severally and not jointly", "collateral", "letter of credit",
            "variable interest entity", "related party", "related person", "capacity", "take-or-pay",
            "memorandum of understanding", "substantial doubt", "going concern"]


def counterparty_names():
    names = {}
    for fn in ("companies.csv", "entities.csv"):
        p = os.path.join(ROOT, "data", fn)
        if not os.path.exists(p):
            continue
        with open(p, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                nm = r["name"].split("(")[0].strip()
                short = nm.split(",")[0].strip()
                for n in {nm, short}:
                    if len(n) >= 3:
                        names[n] = r["entity_id"]
    # common short forms the filings use
    names.update({"NVIDIA": "nvidia", "Nvidia": "nvidia", "Google": "alphabet", "Alphabet": "alphabet",
                  "AWS": "amazon", "Amazon": "amazon", "Microsoft": "microsoft", "Azure": "microsoft",
                  "Meta": "meta", "Oracle": "oracle", "OpenAI": "openai", "Anthropic": "anthropic",
                  "CoreWeave": "coreweave", "Nscale": "nscale", "Broadcom": "broadcom", "AMD": "amd",
                  "SoftBank": "softbank", "xAI": "spacex", "SpaceX": "spacex", "Blue Owl": "crusoe-blue-owl",
                  "Crusoe": "crusoe-blue-owl", "Blackstone": "blackstone", "Apollo": "apollo",
                  "BlackRock": "blackrock", "Vantage": "stargate-jacquard", "Valor": "valor-compute",
                  "Fluidstack": "fluidstack", "TeraWulf": "terawulf", "Cipher": "cipher", "Lambda": "lambda",
                  "Cerebras": "cerebras", "Nebius": "nebius", "IREN": "iren", "Applied Digital": "applied-digital"})
    return names


def text_of(path):
    with open(path, "rb") as f:
        raw = f.read().decode("utf-8", errors="replace")
    raw = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw)
    raw = re.sub(r"(?i)</(p|div|tr|li|h\d|td)>", ". ", raw)
    raw = re.sub(r"<[^>]+>", " ", raw)
    raw = html.unescape(raw).replace("\xa0", " ")
    return re.sub(r"\s+", " ", raw)


def sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.;])\s+(?=[A-Z(\"'$])", text) if len(s.strip()) > 40]


def main_document(folder):
    best, size = None, -1
    for fn in os.listdir(folder):
        if fn.lower().endswith((".htm", ".html")) and not re.match(r"^R\d+\.htm$", fn):
            s = os.path.getsize(os.path.join(folder, fn))
            if s > size:
                best, size = fn, s
    return best


def folders_since(line_no):
    out = set()
    with open(os.path.join(RAW, "manifest.tsv"), encoding="utf-8") as f:
        for i, line in enumerate(f, start=1):
            if i <= max(line_no, 1):
                continue
            rel = line.split("\t")[0]
            parts = rel.split("/")
            if len(parts) >= 3 and parts[0] != "press":
                out.add(os.path.join(RAW, parts[0], parts[1]))
    return sorted(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folders", nargs="*")
    ap.add_argument("--since-manifest-line", type=int)
    args = ap.parse_args()
    folders = [os.path.abspath(os.path.join(ROOT, f) if not os.path.isabs(f) else f) for f in args.folders]
    outside = [f for f in folders if not f.startswith(os.path.abspath(RAW) + os.sep)]
    if outside:
        ap.error("folders must be under raw/: " + ", ".join(outside))
    if args.since_manifest_line is not None:
        folders += folders_since(args.since_manifest_line)
    if not folders:
        ap.error("give a filing folder or --since-manifest-line")

    names = counterparty_names()
    name_re = re.compile(r"\b(" + "|".join(sorted(map(re.escape, names), key=len, reverse=True)) + r")\b")
    kw_re = re.compile("|".join(re.escape(k) for k in KEYWORDS), re.I)

    w = csv.writer(sys.stdout, delimiter="\t")
    w.writerow(["file", "sentence_no", "counterparties", "keywords", "sentence"])
    for folder in folders:
        doc = main_document(folder)
        if not doc:
            print(f"# no .htm in {folder}", file=sys.stderr)
            continue
        path = os.path.join(folder, doc)
        rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
        for i, s in enumerate(sentences(text_of(path)), start=1):
            cps = sorted({names[m] for m in name_re.findall(s)})
            kws = sorted({k.lower() for k in kw_re.findall(s)})
            if cps and kws:
                w.writerow([rel, i, ";".join(cps), ";".join(kws), s[:600]])


if __name__ == "__main__":
    main()
