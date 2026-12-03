#!/usr/bin/env python3
"""SEC EDGAR filing collector.

For every tracked company with an SEC filer number (data/companies.csv):
  1. fetch its submissions index  https://data.sec.gov/submissions/CIK##########.json
  2. find accession numbers not yet under raw/<cik>/ (form types and date window below)
  3. for each new filing fetch its folder index  https://www.sec.gov/Archives/edgar/data/<cik>/<acc>/index.json
     and every file it lists except known noise (see SKIP_* below), saved byte-for-byte under raw/<cik>/<acc>/
  4. append one manifest line per file: file, address, http_status, bytes, sha256, fetched_utc
  5. write a run record under runs/, even when nothing is new

Companies with a ticker but no cik are resolved from https://www.sec.gov/files/company_tickers.json
(saved raw too) and the resolution is written to the run record; data/companies.csv is not edited
by this script (that is a pull request of its own).

Provenance rules: descriptive User-Agent from the environment, never invented; one request a
second; raw bytes saved, never parsed and re-serialised; nothing under raw/ ever overwritten.

Usage:
  SEC_USER_AGENT="AI Circular Financing Tracker research project (contact: you@example.com)" \
  python3 tools/collect.py [--only nvidia,nscale] [--since 2025-01-01] [--max-filings N] [--dry-run]

Exit 0 on a completed run (even with per-file failures, which are in the run record); exit 2 if the
User-Agent is missing; exit 3 if the SEC could not be reached at all.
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
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "raw")
RUNS = os.path.join(ROOT, "runs")
MANIFEST = os.path.join(RAW, "manifest.tsv")
COMPANIES = os.path.join(ROOT, "data", "companies.csv")

# Form types where financing, debt, equity-stake, and compute commitments appear.
# Stake forms: EDGAR has named these "SCHEDULE 13D" / "SCHEDULE 13G" (and "/A") since December 2024; the older
# "SC 13D" / "SC 13G" names are kept so backfills to 2023 still match. 13F-HR (quarterly holdings) stays in
# so supplier equity stakes in tracked issuers surface automatically. Debt-offering forms (FWP, 424B variants),
# shelf forms (S-3, S-3ASR), IPO forms (S-1MEF, 8-A12B, CERT), and delisting notices (25-NSE) are included.
# Note: none of the 45 filers in data/companies.csv is a bank; if a bank is ever added, 424B2 needs a per-company cap.
FORMS = {"8-K", "8-K/A", "10-Q", "10-Q/A", "10-K", "10-K/A", "S-1", "S-1/A", "S-1MEF", "S-3", "S-3ASR",
         "424B1", "424B2", "424B3", "424B4", "424B5", "424B7", "424B8", "FWP", "8-A12B", "CERT", "25-NSE",
         "6-K", "20-F", "20-F/A", "F-1", "F-1/A", "DEF 14A",
         "SCHEDULE 13D", "SCHEDULE 13D/A", "SCHEDULE 13G", "SCHEDULE 13G/A",
         "SC 13D", "SC 13D/A", "SC 13G", "SC 13G/A", "13F-HR", "13F-HR/A"}
# Every 8-K and 8-K/A is fetched (item pre-filters risk dropping material financing disclosures across items
# such as 1.02, 2.01, 2.04, 2.05, 2.06, 3.01, 4.02, 5.02). Each 8-K's items are logged in the run record.
DEFAULT_SINCE = "2025-01-01"   # standing ties first; pass --since 2023-01-01 for historical backfill.

# Files in a filing folder that carry no primary disclosure content: skip only these and keep all other files
# so unforeseen document formats are preserved. The folder's index.json is always saved.
SKIP_EXACT = {"report.css", "Show.js", "FilingSummary.xml", "MetaLinks.json"}
SKIP_EXT = {".css", ".js", ".jpg", ".jpeg", ".gif", ".png", ".svg", ".zip"}
SKIP_RE = re.compile(r"^(R\d+\.htm|\d{10}-\d{2}-\d{6}(\.txt|-index\.html|-index-headers\.html|-xbrl\.zip))$")
KNOWN_EXT = {".htm", ".html", ".xml", ".xsd", ".xlsx", ".pdf", ".json", ".txt", ".zip", ".css", ".js",
             ".jpg", ".jpeg", ".gif", ".png", ".svg", ".paper", ".doc", ".docx"}


def skip_reason(name):
    """Return why a filing-folder file is skipped, or None to keep it."""
    low = name.lower()
    if name in SKIP_EXACT:
        return "viewer file"
    if SKIP_RE.match(name):
        return "full-submission duplicate or SEC viewer page"
    ext = os.path.splitext(low)[1]
    if ext in SKIP_EXT:
        return f"{ext} file"
    return None
PAUSE = 1.0                    # seconds between requests (SEC limit is 10/s; the project uses 1/s)


class Fetcher:
    def __init__(self, user_agent, log):
        self.ua = user_agent
        self.log = log
        self.last = 0.0
        self.count = 0

    def get(self, url):
        wait = PAUSE - (time.monotonic() - self.last)
        if wait > 0:
            time.sleep(wait)
        req = urllib.request.Request(url, headers={
            "User-Agent": self.ua,
            "Accept-Encoding": "gzip, deflate",
            "Host": url.split("/")[2],
        })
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


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def now_utc():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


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
    """Save under raw/ only if not already there. Returns True if written."""
    if rel in seen:
        return False
    path = os.path.join(RAW, rel)
    if os.path.exists(path):
        return False
    if dry:
        return True
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(body)
    manifest_append(rel, url, status, body)
    seen.add(rel)
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="comma-separated entity_ids")
    ap.add_argument("--since", default=DEFAULT_SINCE, help="earliest filing date, YYYY-MM-DD")
    ap.add_argument("--max-filings", type=int, default=0, help="per company; 0 = no limit")
    ap.add_argument("--dry-run", action="store_true", help="fetch indexes only; write nothing under raw/")
    args = ap.parse_args()

    ua = os.environ.get("SEC_USER_AGENT", "").strip()
    started = now_utc()
    os.makedirs(RUNS, exist_ok=True)
    record_path = os.path.join(RUNS, f"collect_{started.replace(':', '').replace('-', '')}.md")
    lines = [f"# Collector run {started}", "", f"- since: {args.since}", f"- only: {args.only or 'all'}",
             f"- dry run: {args.dry_run}", ""]

    def log(msg):
        lines.append(f"- {msg}")
        print(msg, flush=True)

    if not ua or "contact:" not in ua:
        log("ABORTED: SEC_USER_AGENT is not set (needs the form 'AI Circular Financing Tracker research project (contact: you@example.com)')")
        write_record(record_path, lines, started)
        sys.exit(2)

    f = Fetcher(ua, log)
    seen = load_manifest()

    with open(COMPANIES, newline="", encoding="utf-8") as fh:
        companies = list(csv.DictReader(fh))
    if args.only:
        wanted = set(args.only.split(","))
        companies = [c for c in companies if c["entity_id"] in wanted]

    # Resolve missing CIKs by exact ticker from company_tickers.json (saved raw).
    need = [c for c in companies if not c["cik"] and c["ticker"]]
    if need:
        url = "https://www.sec.gov/files/company_tickers.json"
        local = os.path.join(RAW, "sec", "company_tickers.json")
        if os.path.isfile(local):
            # Already saved by an earlier run (raw files are immutable). Read it rather than fetch it again: the
            # workflow now runs this script once per company, so a fetch here would repeat for each one.
            with open(local, "rb") as fh:
                body = fh.read()
            status = 200
            log("company_tickers.json: using the copy already in raw/sec/")
        else:
            status, body = f.get(url)
        if status == 200:
            save("sec/company_tickers.json", url, status, body, seen, args.dry_run)
            table = {v["ticker"].upper(): str(v["cik_str"]) for v in json.loads(body).values()}
            for c in need:
                cik = table.get(c["ticker"].upper())
                if cik:
                    c["cik"] = cik
                    log(f"RESOLVED {c['entity_id']}: ticker {c['ticker']} -> CIK {cik} (company_tickers.json; not written to companies.csv)")
                else:
                    log(f"UNRESOLVED {c['entity_id']}: ticker {c['ticker']} not in company_tickers.json")
        else:
            log(f"company_tickers.json: HTTP {status}; {len(need)} companies left unresolved")
            if status == 0:
                write_record(record_path, lines, started)
                sys.exit(3)

    totals = {"companies": 0, "filings_new": 0, "files_new": 0, "files_failed": 0}
    for c in companies:
        if not c["cik"]:
            log(f"SKIP {c['entity_id']}: no CIK")
            continue
        cik = c["cik"].lstrip("0")
        totals["companies"] += 1
        sub_url = f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json"
        status, body = f.get(sub_url)
        if status != 200:
            log(f"{c['entity_id']}: submissions HTTP {status}")
            if status == 0 and f.count <= 2:
                write_record(record_path, lines, started)
                sys.exit(3)
            continue
        save(f"{cik}/submissions_{started[:10]}.json", sub_url, status, body, seen, args.dry_run)
        sub = json.loads(body)
        recent = sub.get("filings", {}).get("recent", {})
        accs = recent.get("accessionNumber", [])
        forms = recent.get("form", [])
        dates = recent.get("filingDate", [])
        items_list = recent.get("items", [""] * len(accs))
        new = []
        for acc, form, date, items in zip(accs, forms, dates, items_list):
            if form not in FORMS or date < args.since:
                continue
            folder = acc.replace("-", "")
            if os.path.isdir(os.path.join(RAW, cik, folder)):
                continue
            new.append((acc, form, date, folder, items.strip()))
        if args.max_filings:
            new = new[: args.max_filings]
        log(f"{c['entity_id']} (CIK {cik}): {len(new)} new filing(s) of {len(accs)} listed")
        for acc, form, date, folder, items in new:
            if form in ("8-K", "8-K/A"):
                log(f"  {acc} {form} {date} items: {items or '(none listed)'}")
            idx_url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{folder}/index.json"
            status, body = f.get(idx_url)
            if status != 200:
                log(f"  {acc} {form} {date}: index HTTP {status}")
                totals["files_failed"] += 1
                continue
            save(f"{cik}/{folder}/index.json", idx_url, status, body, seen, args.dry_run)
            totals["filings_new"] += 1
            items = json.loads(body).get("directory", {}).get("item", [])
            ok = fail = 0
            skipped = []
            for it in items:
                name = it.get("name")
                if not name or it.get("type") == "dir":
                    continue
                why = skip_reason(name)
                if why:
                    skipped.append(f"{name} ({why})")
                    continue
                ext = os.path.splitext(name.lower())[1]
                if ext not in KNOWN_EXT:
                    log(f"  {acc} {name}: unfamiliar extension '{ext}', kept; check it")
                furl = f"https://www.sec.gov/Archives/edgar/data/{cik}/{folder}/{name}"
                st, b = f.get(furl)
                if st == 200:
                    if save(f"{cik}/{folder}/{name}", furl, st, b, seen, args.dry_run):
                        ok += 1
                else:
                    fail += 1
                    log(f"  {acc} {name}: HTTP {st}")
            totals["files_new"] += ok
            totals["files_failed"] += fail
            log(f"  {acc} {form} {date}: {ok} file(s) saved, {fail} failed, {len(skipped)} skipped")
            for sk in skipped:
                log(f"    skipped {sk}")

    lines += ["", f"- requests: {f.count}", f"- companies fetched: {totals['companies']}",
              f"- new filings: {totals['filings_new']}", f"- new files: {totals['files_new']}",
              f"- failed files: {totals['files_failed']}"]
    write_record(record_path, lines, started)
    print(f"run record: {os.path.relpath(record_path, ROOT)}")


def write_record(path, lines, started):
    lines.append(f"- finished: {now_utc()}")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
