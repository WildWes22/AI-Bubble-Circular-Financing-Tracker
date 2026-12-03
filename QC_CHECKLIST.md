# Independent QC Checklist

Verification protocol applied by an independent reviewer on every pull request before approval or merge.

The QC reviewer audits repository files directly—never external chat transcripts—so every check below is settleable from the diff and checkout alone.

## Every Pull Request

| # | Check | Pass when |
|---|---|---|
| 1 | The description is a claims list | Every numbered line is a statement about the files that can be settled by opening them |
| 1a | The premise claim | A pull request that closes a gap, fills something missing, or fixes something wrong states the gap on `main` as claim 1 (`CONTRIBUTING.md`, "The premise claim"). If the premise is false, the pull request is rejected immediately. |
| 2 | Each claim | Reviewer opens the files named and verifies each claim true or false. One false claim fails the pull request. |
| 3 | `tools/check.py` | Runs on the branch and exits 0 (using `--manifest-only` on lightweight public checkouts without archived `raw/` files) |
| 4 | `raw/` untouched | No file under `raw/` other than `raw/manifest.tsv` is modified or deleted. `raw/manifest.tsv` may change only by appended lines; every new raw file has a matching SHA-256 and byte count. |
| 5 | Protected files untouched | No alteration of immutable historical records or archived source files. |
| 6 | Branch naming | Clean feature or automated branch (never committing directly to `main`). |

## Pull Requests That Change `data/`

| # | Check | Pass when |
|---|---|---|
| 7 | Evidence coverage | Every new or changed row in `relationships.csv` or `amounts.csv` has at least one `evidence.csv` row |
| 8 | Manifest & SHA-256 integrity | Every `evidence.csv` row names a `raw_path` under `raw/` with a `raw_sha256` matching `raw/manifest.tsv` (and the file on disk when present) |
| 9 | Verbatim figures | Every amount has `kind` and `value_text`, and `value_text` is found verbatim in the raw file named by one of its evidence rows (whitespace differences allowed; digit, word, or sign differences are not) |
| 10 | Three dates | Every new or changed evidence row has `published`, `as_of`, `recorded`, each an ISO date (`YYYY-MM-DD`) or the literal `unknown` |
| 11 | No cross-kind sum | No amount with `is_computed=true` has inputs of more than one `kind`, unless its `formula` is a ratio |
| 12 | No summarising-tool figure | No evidence row has `source_class` outside the allowed set; no `raw_path` points outside `raw/` |
| 13 | `circular_pair_id` is script-set | `python3 tools/circular.py --check` exits 0 on the branch: the stored column equals what `rules/circular.md` computes |
| 14 | Status history | Every changed value in an existing row has a matching `events.csv` row (old, new, evidence), and every amount with `status=superseded` has an `events.csv` row referencing that `amount_id` (`tools/check.py` enforces this) |
| 17 | Holders rows | Every new or changed `holders.csv` row names a `vehicle_id` in `vehicles.csv`, a `raw_path` under the holder's own CIK with matching SHA-256 and manifest entry, `source_class` in `{filing, filing-derived}`, the three dates, and verbatim text columns found in the raw file; prior rows for the same holder, vehicle, and instrument are marked `superseded` with `superseded_by`. Every new `vehicles.csv` row names a `kind=spv` program in `data/companies.csv` and an issuer name appearing in a primary filing. |

## Pull Requests That Change `rules/`, `tools/`, `.github/workflows/`, `docs/`, or This File

| # | Check | Pass when |
|---|---|---|
| 15 | Explicit rationale | The PR context documents why the rule, threshold, workflow, runbook, or checker change is required and preserves compatibility with `main`'s reference graders. |
| 16 | Whole set stated | When the pull request changes any registered set (schedules, form lists, skip-lists, enums, classifier kinds/aliases), `python3 tools/check_description.py --base <base sha> --body-file <description>` exits 0 (every element of every changed registered set appears verbatim in the description), and the reviewer verifies the stated purpose for each element. |

## Verdict

- All applicable checks pass: a review stating "PASS" and listing the checks run.
- Any check fails: a "changes requested" review naming the check number, the file, and the line.
