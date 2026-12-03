#!/usr/bin/env python3
"""Fetch SEC filings of institutional holders of SPV vehicle paper (rules/sources.md section 8).

For each search phrase configured via --phrase or an optional staging/vehicle_search.tsv (the name of a vehicle entity as filings spell it, e.g.
"VCI Asset Holdings"), this script asks EDGAR's full-text search for filings of the forms N-PORT-P, 10-Q, 10-K
and N-CSR that contain the phrase, saves each search page it reads under raw/efts/<date>/ (the search result is
evidence of what was and was not found), and fetches the filing documents the hits name into raw/<filer cik>/
<accession>/ with manifest lines, exactly as the collector saves tracked companies' filings. The filer is usually
not a tracked company; its filing enters raw/ as evidence for data/holders.csv rows and for nothing else.

What is fetched per hit: the filing's index.json and the document the hit names (for an N-PORT-P that is
primary_doc.xml; for a 10-Q, 10-K or N-CSR the primary document). Nothing is parsed here and nothing under data/
or staging/ is written: tools/parse_holders.py proposes rows from the saved files, and a builder session enters
them after reading the file.

Usage:
  python3 tools/fetch_holders.py                      # every phrase, newest filings first, up to --max filings
  python3 tools/fetch_holders.py --phrase "VCI Asset Holdings"
  python3 tools/fetch_holders.py --since 2025-01-01 --max 25
  python3 tools/fetch_holders.py --dry-run             # search and list; save nothing
Exit 2 if SEC_USER_AGENT is unset. Writes: files under raw/efts/<date>/ and raw/<cik>/<accession>/, lines
appended to raw/manifest.tsv, and a run record runs/holders_<stamp>.md naming every filing saved and the phrase
that found it.
"""
import argparse
import csv
import datetime as dt
import gzip
import hashlib
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "raw")
MANIFEST = os.path.join(RAW, "manifest.tsv")
RUNS = os.path.join(ROOT, "runs")
SEARCH = os.path.join(ROOT, "staging", "vehicle_search.tsv")
SEARCH_COLUMNS = ["program_id", "phrase", "added", "added_by", "note"]
HOLDER_FORMS = ("NPORT-P", "10-Q", "10-K", "N-CSR")   # the filings in which a holder reports a position
EFTS = "https://efts.sec.gov/LATEST/search-index"
PAGE = 100                       # hits per search page, the API's maximum
PAUSE = 1.0                      # seconds between requests (the project's SEC rate, as in tools/collect.py)
DEFAULT_SINCE = "2025-01-01"


def now_utc():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


class Fetcher:
    def __init__(self, user_agent, log):
        self.ua, self.log, self.last, self.count = user_agent, log, 0.0, 0

    def get(self, url, accept="*/*"):
        wait = PAUSE - (time.monotonic() - self.last)
        if wait > 0:
            time.sleep(wait)
        req = urllib.request.Request(url, headers={"User-Agent": self.ua, "Accept-Encoding": "gzip, deflate",
                                                   "Accept": accept, "Host": url.split("/")[2]})
        self.last = time.monotonic()
        self.count += 1
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                body = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    body = gzip.GzipFile(fileobj=io.BytesIO(body)).read()
                return r.status, body
        except urllib.error.HTTPError as e:
            return e.code, b""
        except Exception as e:  # network failure
            self.log(f"ERROR {url}: {e}")
            return 0, b""


def load_manifest():
    seen = set()
    if os.path.exists(MANIFEST):
        with open(MANIFEST, encoding="utf-8") as f:
            next(f, None)
            for line in f:
                seen.add(line.split("\t")[0])
    return seen


def manifest_append(rel, url, status, body):
    with open(MANIFEST, "a", encoding="utf-8", newline="") as f:
        f.write("\t".join([rel, url, str(status), str(len(body)), sha256(body), now_utc()]) + "\n")


def save(rel, url, status, body, seen, dry):
    """Save under raw/ only if not already there. Returns True if written (or would be, in a dry run)."""
    if rel in seen or os.path.exists(os.path.join(RAW, rel)):
        return False
    if dry:
        return True
    path = os.path.join(RAW, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(body)
    manifest_append(rel, url, status, body)
    seen.add(rel)
    return True


def read_search_list():
    if not os.path.exists(SEARCH):
        return []
    with open(SEARCH, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    return [r for r in rows if r.get("phrase")]


def search_url(phrase, since, until, start):
    q = urllib.parse.urlencode({"q": f'"{phrase}"', "forms": ",".join(HOLDER_FORMS), "dateRange": "custom",
                                "startdt": since, "enddt": until, "from": start})
    return f"{EFTS}?{q}"


def parse_hits(body):
    """(total, [hit dicts]) from an EDGAR full-text search page. Each hit: adsh, cik, form, file_date,
    display_names, doc (the file name the hit points at)."""
    try:
        j = json.loads(body.decode("utf-8", errors="replace"))
    except ValueError:
        return 0, []
    hits = j.get("hits", {})
    total = (hits.get("total") or {}).get("value", 0)
    out = []
    for h in hits.get("hits", []):
        src = h.get("_source", {})
        hid = h.get("_id", "")
        adsh, _, doc = hid.partition(":")
        ciks = src.get("ciks") or []
        out.append({"adsh": adsh or src.get("adsh", ""), "cik": (ciks[0].lstrip("0") if ciks else ""),
                    "form": src.get("form", ""), "file_date": src.get("file_date", ""),
                    "display_names": src.get("display_names") or [], "doc": doc})
    return total, out


def filing_documents(index_body):
    names = []
    try:
        j = json.loads(index_body.decode("utf-8", errors="replace"))
        for item in j.get("directory", {}).get("item", []):
            names.append(item.get("name", ""))
    except ValueError:
        pass
    return names


def write_record(path, lines, started):
    lines.append("")
    lines.append(f"- finished: {now_utc()} (started {started})")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--phrase", help="one search phrase (default: every row of staging/vehicle_search.tsv)")
    ap.add_argument("--since", default=DEFAULT_SINCE, help="earliest filing date, YYYY-MM-DD")
    ap.add_argument("--max", type=int, default=25, help="filings to fetch in this run, all phrases together")
    ap.add_argument("--dry-run", action="store_true", help="search and list; write nothing")
    args = ap.parse_args()

    ua = os.environ.get("SEC_USER_AGENT", "").strip()
    started = now_utc()
    today = started[:10]
    os.makedirs(RUNS, exist_ok=True)
    record_path = os.path.join(RUNS, f"holders_{started.replace(':', '').replace('-', '')}.md")
    lines = [f"# Holders fetch {started}", "", f"- since: {args.since}", f"- max filings: {args.max}",
             f"- phrase: {args.phrase or 'all in staging/vehicle_search.tsv'}", f"- dry run: {args.dry_run}", ""]

    def log(msg):
        lines.append(f"- {msg}")
        print(msg, flush=True)

    if not ua or "contact:" not in ua:
        log("ABORTED: SEC_USER_AGENT is not set (needs the form 'AI Circular Financing Tracker research project (contact: you@example.com)')")
        write_record(record_path, lines, started)
        sys.exit(2)

    rows = read_search_list()
    if args.phrase:
        rows = [r for r in rows if r["phrase"] == args.phrase] or [{"program_id": "", "phrase": args.phrase}]
    if not rows:
        log("nothing to search: staging/vehicle_search.tsv has no phrase")
        write_record(record_path, lines, started)
        return

    f = Fetcher(ua, log)
    seen = load_manifest()
    fetched = []          # (phrase, program, cik, adsh, form, file_date, rel paths)
    skipped_known = 0
    budget = args.max

    for row in rows:
        phrase, program = row["phrase"], row.get("program_id", "")
        start = 0
        total = None
        while budget > 0:
            url = search_url(phrase, args.since, today, start)
            status, body = f.get(url, accept="application/json")
            if status != 200:
                log(f"search '{phrase}' from {start}: HTTP {status}; stopping this phrase")
                break
            rel = f"efts/{today}/{slug(phrase)}_from{start}.json"
            save(rel, url, status, body, seen, args.dry_run)
            total, hits = parse_hits(body)
            if start == 0:
                log(f"search '{phrase}' ({program or 'no program'}): {total} hit(s) since {args.since}; page saved as raw/{rel}")
            if not hits:
                break
            for h in hits:
                if budget <= 0:
                    break
                if not h["cik"] or not h["adsh"]:
                    continue
                acc = h["adsh"].replace("-", "")
                folder = f"{h['cik']}/{acc}"
                doc = h["doc"] if h["doc"] else ("primary_doc.xml" if h["form"].startswith("NPORT") else "")
                doc_rel = f"{folder}/{doc}" if doc else ""
                if doc_rel and (doc_rel in seen or os.path.exists(os.path.join(RAW, doc_rel))):
                    skipped_known += 1
                    continue
                base = f"https://www.sec.gov/Archives/edgar/data/{h['cik']}/{acc}/"
                st, idx = f.get(base + "index.json", accept="application/json")
                if st != 200:
                    log(f"{folder}: index.json HTTP {st}; skipped")
                    continue
                names = filing_documents(idx)
                if not doc:
                    doc = next((n for n in names if n.lower().endswith((".htm", ".html"))), "")
                    doc_rel = f"{folder}/{doc}" if doc else ""
                if not doc:
                    log(f"{folder}: no document named; skipped")
                    continue
                st2, body2 = f.get(base + doc)
                if st2 != 200 or not body2:
                    log(f"{folder}/{doc}: HTTP {st2}; skipped")
                    continue
                written = []
                if save(f"{folder}/index.json", base + "index.json", st, idx, seen, args.dry_run):
                    written.append(f"{folder}/index.json")
                if save(doc_rel, base + doc, st2, body2, seen, args.dry_run):
                    written.append(doc_rel)
                fetched.append((phrase, program, h["cik"], h["adsh"], h["form"], h["file_date"],
                                "; ".join(h["display_names"][:2]), written))
                budget -= 1
                log(f"saved raw/{doc_rel} ({h['form']} filed {h['file_date']} by {'; '.join(h['display_names'][:1])}) for '{phrase}'")
            start += PAGE
            if start >= (total or 0):
                break
        if budget <= 0:
            log(f"filing budget of {args.max} reached; later hits wait for the next run")
            break

    lines.append("")
    lines.append("## Filings saved this run")
    lines.append("")
    lines.append("| phrase | program | filer CIK | accession | form | filed | filer | files |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for ph, pr, cik, adsh, form, fd, names, written in fetched:
        lines.append(f"| {ph} | {pr} | {cik} | {adsh} | {form} | {fd} | {names} | {', '.join('raw/' + w for w in written) or '(already present)'} |")
    lines.append("")
    log(f"filings saved: {len(fetched)}; already in raw/: {skipped_known}; requests: {f.count}")
    write_record(record_path, lines, started)


if __name__ == "__main__":
    main()
