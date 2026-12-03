#!/usr/bin/env python3
"""Write the claims list for a holders-fetch pull request (used by .github/workflows/holders.yml).
Usage: python3 tools/holders_pr_body.py <run record path>"""
import csv
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
record = sys.argv[1] if len(sys.argv) > 1 else "(none)"
saved = []
if os.path.exists(os.path.join(ROOT, record)):
    for line in open(os.path.join(ROOT, record), encoding="utf-8"):
        if line.startswith("| ") and not line.startswith("| phrase") and not line.startswith("|---"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) == 8:
                saved.append(cells)
cands = []
c = os.path.join(ROOT, "staging", "holders_candidates.tsv")
if os.path.exists(c):
    with open(c, newline="", encoding="utf-8") as f:
        cands = list(csv.DictReader(f, delimiter="\t"))
def li(rs, f):
    return "\n".join(f(r) for r in rs) or "- (none)"
print(f"""Automated holders fetch (rules/sources.md section 8): EDGAR full-text search for configured vehicle phrases, search pages saved under `raw/efts/`, matching filings saved under `raw/<filer cik>/<accession>/`, and candidate positions proposed in staging by `tools/parse_holders.py` for review. Run record: `{record}`. Nothing under `data/` changes in this pull request.

Filings saved this run (phrase, program, filer CIK, accession, form, filed, filer, files):
{li(saved, lambda r: "- " + " | ".join(r))}

Candidate rows now in `staging/holders_candidates.tsv`: {len(cands)} in all.

## Claims

1. Every file added under `raw/` in this pull request has exactly one new line in `raw/manifest.tsv` whose `sha256` and `bytes` equal the file's actual SHA-256 and byte count; `raw/manifest.tsv` changes only by lines appended at its end.
2. No file that was already under `raw/` on the base branch is modified or deleted, except `raw/manifest.tsv`, which changes only by lines appended at its end; every line it had on the base is byte-identical and in place.
3. Every filing document added under `raw/<cik>/<accession>/` is listed in the run record's table with the phrase that found it, and its folder also holds that filing's `index.json`; every search page added under `raw/efts/<date>/` is named in the run record beside the phrase and hit count it returned.
4. Every row added to `staging/holders_candidates.tsv` names a `raw_path` added by this pull request or already on the base, with a `raw_sha256` equal to that file's SHA-256, and its `quote` is found in that file by `tools/check.py`'s `quote_in_file`.
5. `python3 tools/check.py` exits 0 on this branch.
6. No file under `data/`, `rules/`, `tools/`, `docs/` or `updates/` is changed; under `staging/` only `holders_candidates.tsv` changes, and only by appended rows.

Fetched with the repository's SEC User-Agent, one request a second, bodies saved unaltered.""")
