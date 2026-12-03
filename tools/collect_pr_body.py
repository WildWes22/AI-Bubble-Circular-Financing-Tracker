#!/usr/bin/env python3
"""Write the claims list for a collector pull request (used by .github/workflows/collect.yml).
Usage: python3 tools/collect_pr_body.py <new file count> <failed companies or ""> <run record path>...
One run record per company fetched: the workflow runs the collector once per company and commits after each."""
import sys
n, failed = sys.argv[1], sys.argv[2].strip()
records = sys.argv[3:]
rec_list = "\n".join(f"- `{r}`" for r in records) or "- (none)"
failed_line = (f"\n\nCompanies whose collector run exited non-zero (SEC unreachable or an index fetch failed; their "
               f"filings are retried next run): {failed}." if failed else "")
print(f"""Automated collector run, one collector invocation per company, each committed and pushed as it
finished. Run records, one per company:
{rec_list}{failed_line}

## Claims

1. Every file added under `raw/` in this pull request has exactly one new line in `raw/manifest.tsv`, and that line's `sha256` and `bytes` equal the file's actual SHA-256 and byte count.
2. No file that was already under `raw/` on the base branch is modified or deleted, except `raw/manifest.tsv`, which changes only by lines appended at its end; every line it had on the base is byte-identical and in place.
3. Every new file under `raw/<cik>/<accession>/` other than that folder's own `index.json` is named in that `index.json`, and every `http_status` in the new manifest lines is 200.
4. Each run record listed above exists and names the company it fetched; summed over the records, "new filings", "new files" and "failed files" are consistent with the diff, and the number of new lines in `raw/manifest.tsv` is {n} (the records' "new files", plus one `index.json` per new filing, plus one submissions file per company fetched whose submissions file for today was not already on the base, plus `sec/company_tickers.json` if it was fetched for the first time).
5. `python3 tools/check.py` exits 0 on this branch.
6. No file under `data/`, `rules/`, `tools/`, `docs/` or `updates/` is changed.
7. Every commit on this branch adds files under `raw/` and `runs/` only; there is one commit per company that had new files.

Fetched with the repository's `SEC_USER_AGENT`, one request a second, bodies saved unaltered.""")
