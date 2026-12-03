# Pull Request Standard

Applies to every pull request in this repository.

## Branches

- `main` is the canonical record. Nothing is committed to it directly.
- Work branches use descriptive lowercase prefixes such as `feat/<short-description>`, `fix/<short-description>`, `docs/<short-description>`, or `automated/<run-type>-<timestamp>`.
- One branch per pull request; branches are deleted after merge.

## Commits

- Each commit message states clearly what changed in the files in one summary line, followed by detail if needed.

## The Description: A Verifiable Claims List

The pull request description contains a numbered list of claims. Each claim is a falsifiable statement about the files in the pull request that a reviewer can settle by opening the diff and checkout alone. Before the list, a short context paragraph may explain the scope and motivation for the change.

Good claims:

- "`data/schema.md` defines every column in `data/relationships.csv`'s header, and no column in the header is undefined."
- "Row `T0014` in `data/relationships.csv` names raw file `raw/2130357/000162828026074338/anthropicpbc-sx1ax3.htm`, and that file's SHA-256 matches its line in `raw/manifest.tsv`."
- "`tools/check.py --manifest-only` exits 0 on this branch."
- "No file under `raw/` is changed or deleted by this pull request."

Bad claims (not settleable from the files):

- "The rows are correct."
- "This is ready."

**The premise claim.** A pull request that closes a gap, fills something missing, or fixes a bug states the gap as its first numbered claim about `main` as it stands before the change, in a form a reviewer can verify directly (for example: "On `main`, `tools/check.py` accepts a `holders.csv` row whose `raw_sha256` does not match the manifest"). If the premise is false, the pull request is rejected immediately. Additive ingestion runs (collector, press, holders, and extraction updates) state no premise beyond naming the new files.

## What Every Pull Request Must Contain

1. A verifiable claims list, as above.
2. For every new or changed row in `data/`: the raw source file cited in `evidence.csv` with its SHA-256 matching `raw/manifest.tsv`.
3. For every figure: the primary source's verbatim words in `value_text` (amounts) or `quote` (evidence), unrounded.
4. All three dates on every evidence row (`published`, `as_of`, `recorded`), using the literal `unknown` where the source does not state one.
5. A clean run of `tools/check.py` (or `tools/check.py --manifest-only` on lightweight checkouts omitting archived `raw/` files).
6. No edits or deletions of already-merged files under `raw/`.
7. For any change to rules, thresholds, ingestion workflows, checkers, runbooks, or checklists: an explicit rationale in the PR context explaining why the change is needed and how it preserves compatibility with `main`'s reference graders.
8. For any change that adds to, removes from, or alters a registered configuration set (workflow cron schedules, SEC form lists, skip-lists, enums, classifier kinds/aliases, active statuses): the **entire resulting set** stated verbatim in the description along with the purpose of each member, enforced deterministically by `tools/check_description.py`.
9. Two-pass reference grading: CI runs the checking scripts twice—first the pull request's own copies, then `origin/main`'s reference copies of `tools/check.py`, `tools/circular.py`, `tools/check_description.py`, and `rules/tests/`. Both passes must exit 0. Changes to checkers, rules, runbooks, checklists, and workflows are governed by `.github/CODEOWNERS`.

## What a Pull Request Must Not Do

- Alter an existing raw provenance file or immutable historical record.
- Weaken a checker, rule, or fixture in order to make a failing check pass.
- Sum amounts of incompatible `kind`s (`rules/amounts.md`).
- Enter a figure produced by an LLM or third-party summarization tool instead of reading the primary filing directly.
