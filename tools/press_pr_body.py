#!/usr/bin/env python3
"""Write the claims list for a press-fetch pull request (used by .github/workflows/press.yml).
Usage: python3 tools/press_pr_body.py <run record path>"""
import csv
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
record = sys.argv[1] if len(sys.argv) > 1 else "(none)"
rows = []
q = os.path.join(ROOT, "staging", "press_queue.tsv")
if os.path.exists(q):
    with open(q, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
fetched = [r for r in rows if r["status"].startswith("fetched")]
failed = [r for r in rows if r["status"].startswith("failed")]
needs = [r for r in rows if r["status"] == "needs_url"]
def li(rs, f):
    return "\n".join(f(r) for r in rs) or "- (none)"
print(f"""Automated press fetch: the pages queued in `staging/press_queue.tsv`, saved raw under `raw/press/` with the Wayback Machine as fallback for pages that refuse access (rules/sources.md section 3). Run record: `{record}`.

Queue after this run. Fetched (live or archive):
{li(fetched, lambda r: f"- {r['queue_id']} `{r['url']}` -> `{r['saved_path']}` ({r['status']}{', snapshot ' + r['archive_timestamp'] if r['archive_timestamp'] else ''}); quotes found: {r['quotes_found'] or 'n/a'}")}

Failed live and archive (recorded for manual follow-up):
{li(failed, lambda r: f"- {r['queue_id']} `{r['url']}`: {r['status']}")}

Needs a specific article address (site front page refused):
{li(needs, lambda r: f"- {r['queue_id']} `{r['url']}` for {r['for_candidates']}")}

## Claims

1. Every file added under `raw/press/` in this pull request has exactly one new line in `raw/manifest.tsv` whose `sha256` and `bytes` equal the file's actual SHA-256 and byte count; `raw/manifest.tsv` changes only by lines appended at its end.
2. No file that was already under `raw/` on the base branch is modified or deleted, except `raw/manifest.tsv`, which changes only by lines appended at its end; every line it had on the base is byte-identical and in place.
3. For every saved page there is a `.meta.json` beside it naming the requested address, the final address after redirects, the HTTP status, the fetch time, whether it is an archive snapshot and, if so, the snapshot timestamp; the manifest line's address is the final address (or the archive address for a snapshot).
4. Every queue row whose status became `fetched` or `fetched_archive` in this run names its saved file in `saved_path` and lists, in `quotes_found`, `yes` or `no` for each expected quote in order, as `tools/check.py`'s `quote_in_file` finds it in the saved file.
5. Every queue row whose live and archive fetches failed has status `failed:<reason>; archive:<reason>` and no saved file; every row whose address is a site front page has status `needs_url` and no fetch was attempted for it.
6. `python3 tools/check.py` exits 0 on this branch.
7. No file under `data/`, `rules/`, `tools/`, `docs/` or `updates/` is changed; under `staging/` only `press_queue.tsv` changes, and only in its status, saved_path, final_url, fetched_utc, archive_timestamp, quotes_found and note columns.

Fetched with the repository's descriptive User-Agent, one request every two seconds, bodies saved unaltered.""")
