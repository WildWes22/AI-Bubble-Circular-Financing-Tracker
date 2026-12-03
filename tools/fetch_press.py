#!/usr/bin/env python3
"""Fetch the press pages queued in staging/press_queue.tsv and save them raw under raw/press/.

Rules (rules/sources.md section 3):
  - a queue row names one specific article address; a site front page is refused (status needs_url);
  - the page is saved byte for byte, with the final address after redirects in the manifest and in a .meta.json
    beside it, which also records the requested address, the status, the time and whether the copy is live or
    an archive snapshot;
  - a 401, 403, 429 or other non-200, a challenge page ("Just a moment", "Enable JavaScript and cookies", "Access
    Denied", a captcha), a paywall marker or a near-empty page is a failed fetch of the live page;
  - after a failed live fetch the Wayback Machine is tried: the closest snapshot is fetched in its original form
    (the `id_` address) and saved marked archive=true with the capture timestamp; an archive copy ranks below the
    live page (rules/sources.md) and the queue row says which it got;
  - a fetch counts for a candidate only if that candidate's quote is in the saved page: each expected quote is
    checked with tools/check.py's quote_in_file and the result recorded in the queue row (quotes_found);
  - a row whose live and archive fetches both failed stays `failed:<reason>` with the address recorded for
    manual follow-up; nothing in this script invents a page.

Usage:
  python3 tools/fetch_press.py                 # fetch every row with status pending
  python3 tools/fetch_press.py --only Q0003    # one row
  python3 tools/fetch_press.py --dry-run       # report what would be fetched; write nothing
Exit 2 if PRESS_USER_AGENT and SEC_USER_AGENT are both unset. Writes: files under raw/press/<date>/, lines
appended to raw/manifest.tsv, the queue file's status columns, and a run record runs/press_<stamp>.md.
"""
import argparse
import csv
import datetime as dt
import gzip
import hashlib
import html
import io
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from check import quote_in_file  # noqa: E402

RAW = os.path.join(ROOT, "raw")
PRESS = os.path.join(RAW, "press")
MANIFEST = os.path.join(RAW, "manifest.tsv")
QUEUE = os.path.join(ROOT, "staging", "press_queue.tsv")
RUNS = os.path.join(ROOT, "runs")
QUEUE_COLUMNS = ["queue_id", "url", "for_candidates", "expect_quotes", "added", "added_by", "status",
                 "saved_path", "final_url", "fetched_utc", "archive_timestamp", "quotes_found", "note"]
PAUSE = 2.0
CHALLENGE_MARKERS = ("just a moment", "enable javascript and cookies", "access denied", "captcha",
                     "verify you are human", "are you a robot", "attention required", "request blocked")
PAYWALL_MARKERS = ("subscribe to continue reading", "subscribe to read", "to continue reading, subscribe",
                   "this article is for subscribers", "sign in to continue reading")
MIN_TEXT_CHARS = 1500


def now_utc():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def text_of(body):
    t = body.decode("utf-8", errors="replace")
    t = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", t, flags=re.S | re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    return " ".join(html.unescape(t).split())


def classify(status, body):
    """None when the page is usable; otherwise the failure reason."""
    if status != 200:
        return f"HTTP {status}" if status else "no response"
    t = text_of(body)
    low = t.lower()
    if any(m in low for m in CHALLENGE_MARKERS) and len(t) < 6000:
        return "challenge page"
    if any(m in low for m in PAYWALL_MARKERS):
        return "paywall"
    if len(t) < MIN_TEXT_CHARS:
        return f"near-empty page ({len(t)} characters of text)"
    return None


def is_front_page(url):
    p = urllib.parse.urlsplit(url)
    return p.path in ("", "/") and not p.query


def wayback_lookup(url, get):
    """Closest Wayback snapshot (timestamp, archive address in original form), or (None, None)."""
    api = "https://archive.org/wayback/available?url=" + urllib.parse.quote(url, safe="")
    status, body, _ = get(api)
    if status != 200:
        return None, None
    try:
        snap = json.loads(body.decode("utf-8", errors="replace")).get("archived_snapshots", {}).get("closest")
    except ValueError:
        return None, None
    if not snap or not snap.get("available"):
        return None, None
    ts = snap["timestamp"]
    return ts, f"https://web.archive.org/web/{ts}id_/{url}"


class Fetcher:
    def __init__(self, user_agent, log):
        self.ua, self.log, self.last = user_agent, log, 0.0
        self.count = 0

    def get(self, url):
        """(status, body bytes, final url after redirects)."""
        import time
        wait = PAUSE - (time.monotonic() - self.last)
        if wait > 0:
            time.sleep(wait)
        req = urllib.request.Request(url, headers={"User-Agent": self.ua, "Accept-Encoding": "gzip, deflate",
                                                   "Accept": "text/html,application/xhtml+xml,*/*;q=0.8"})
        self.last = time.monotonic()
        self.count += 1
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                body = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    body = gzip.GzipFile(fileobj=io.BytesIO(body)).read()
                return r.status, body, r.geturl()
        except urllib.error.HTTPError as e:
            return e.code, b"", url
        except Exception as e:  # network failure
            self.log(f"ERROR {url}: {e}")
            return 0, b"", url


def read_queue():
    if not os.path.exists(QUEUE):
        return []
    with open(QUEUE, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def write_queue(rows):
    with open(QUEUE, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=QUEUE_COLUMNS, delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def manifest_append(rel, address, status, body):
    new = not os.path.exists(MANIFEST)
    with open(MANIFEST, "a", encoding="utf-8") as f:
        if new:
            f.write("file\taddress\thttp_status\tbytes\tsha256\tfetched_utc\n")
        f.write(f"{rel}\t{address}\t{status}\t{len(body)}\t{sha256(body)}\t{now_utc()}\n")


def ext_for(final_url, body):
    path = urllib.parse.urlsplit(final_url).path.lower()
    for e in (".pdf", ".htm", ".html", ".txt", ".json", ".xml"):
        if path.endswith(e):
            return e
    return ".pdf" if body[:5] == b"%PDF-" else ".html"


def save_page(row, body, final_url, status, archive_ts, dry, log):
    day = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    host = urllib.parse.urlsplit(final_url if not archive_ts else row["url"]).netloc.replace("www.", "")
    rel = f"press/{day}/{row['queue_id']}_{host}{ext_for(final_url, body)}"
    meta_rel = f"press/{day}/{row['queue_id']}_{host}.meta.json"
    path, meta_path = os.path.join(RAW, rel), os.path.join(RAW, meta_rel)
    if os.path.exists(path):
        log(f"  already saved: {rel}")
        return rel
    if dry:
        log(f"  would save {rel} ({len(body)} bytes)")
        return rel
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(body)
    manifest_append(rel, final_url, status, body)
    meta = {"queue_id": row["queue_id"], "requested_url": row["url"], "final_url": final_url, "http_status": status,
            "fetched_utc": now_utc(), "archive": bool(archive_ts), "archive_timestamp": archive_ts or "",
            "bytes": len(body), "sha256": sha256(body)}
    mb = (json.dumps(meta, indent=1, sort_keys=True) + "\n").encode("utf-8")
    with open(meta_path, "wb") as f:
        f.write(mb)
    manifest_append(meta_rel, "generated by tools/fetch_press.py", 0, mb)
    return rel


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="queue_id to fetch")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    ua = os.environ.get("PRESS_USER_AGENT") or os.environ.get("SEC_USER_AGENT")
    if not ua:
        print("PRESS_USER_AGENT (or SEC_USER_AGENT) is not set; refusing to fetch without a descriptive User-Agent.",
              file=sys.stderr)
        return 2
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = []

    def log(msg):
        print(msg)
        lines.append(msg)

    fetcher = Fetcher(ua, log)
    rows = read_queue()
    todo = [r for r in rows if r["status"] == "pending" and (not args.only or r["queue_id"] == args.only)]
    log(f"# Press fetch run {stamp}\n\n- user agent set: yes\n- queue rows pending: {len(todo)}\n")
    saved = failed = archived = 0
    for row in todo:
        log(f"## {row['queue_id']} {row['url']}")
        if is_front_page(row["url"]):
            row["status"] = "needs_url"
            row["note"] = (row["note"] + " Site front page, not an article; a specific address is needed.").strip()
            log("  refused: site front page")
            continue
        status, body, final = fetcher.get(row["url"])
        reason = classify(status, body)
        archive_ts = None
        if reason:
            log(f"  live fetch failed: {reason}; trying the Wayback Machine")
            archive_ts, arch_url = wayback_lookup(row["url"], fetcher.get)
            if arch_url:
                a_status, a_body, a_final = fetcher.get(arch_url)
                a_reason = classify(a_status, a_body)
                if a_reason:
                    log(f"  archive fetch failed too: {a_reason}")
                    row["status"] = f"failed:{reason}; archive:{a_reason}"
                    failed += 1
                    continue
                status, body, final = a_status, a_body, arch_url
                log(f"  archive snapshot {archive_ts} fetched")
            else:
                log("  no archive snapshot available")
                row["status"] = f"failed:{reason}; archive:none"
                failed += 1
                continue
        rel = save_page(row, body, final, status, archive_ts, args.dry_run, log)
        found = []
        if not args.dry_run:
            full = os.path.join(RAW, rel)
            for q in [x.strip() for x in row["expect_quotes"].split("||") if x.strip()]:
                ok = quote_in_file(q, full)
                found.append("yes" if ok else "no")
                log(f"  quote {'found' if ok else 'NOT found'}: {q[:70]!r}")
        row["saved_path"] = "raw/" + rel
        row["final_url"] = final
        row["fetched_utc"] = now_utc()
        row["archive_timestamp"] = archive_ts or ""
        row["quotes_found"] = "|".join(found)
        row["status"] = "fetched_archive" if archive_ts else "fetched"
        saved += 1
        archived += 1 if archive_ts else 0
    log(f"\n- requests: {fetcher.count}\n- saved: {saved} (archive copies: {archived})\n- failed: {failed}\n"
        f"- needs_url: {sum(1 for r in rows if r['status'] == 'needs_url')}\n")
    if not args.dry_run:
        write_queue(rows)
        os.makedirs(RUNS, exist_ok=True)
        with open(os.path.join(RUNS, f"press_{stamp}.md"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
