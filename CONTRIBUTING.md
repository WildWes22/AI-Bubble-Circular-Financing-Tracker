# Contributing & Pull Request Standard

Applies to every pull request in this repository.

## Branches & Commits

- `main` is the canonical verified record. Nothing is committed to it directly.
- Work branches use descriptive lowercase prefixes such as `release/<snapshot>`, `feat/<short-description>`, `fix/<short-description>`, or `docs/<short-description>`.
- Each commit message states clearly what changed in the files in one summary line, followed by detail if needed.

## Pull Request Descriptions

Every pull request description states a short summary of what changed and lists the verification checks run against the diff:

- `python3 tools/verify.py`
- `python3 tools/circular.py --check --chains`
- `python3 rules/tests/run_known_cases.py`
- `python3 tools/build_visual.py && python3 tools/build_visual.py --check`
- `python3 -m pytest -q tools/tests`

## Data & Verification Standards

1. **Primary-source provenance:** Every factual figure traces to a source document pinned in `raw/manifest.tsv` with its original web URL, HTTP status, byte size, and SHA-256 hash.
2. **Verbatim wording:** `value_text` (amounts) and `quote` (evidence) preserve the primary source's rendered characters unrounded.
3. **Three distinct dates:** Every evidence row records `published`, `as_of`, and `recorded` separately (using `unknown` where undisclosed, never guessing).
4. **No cross-kind sums:** Incompatible amount `kind`s and incompatible `unit`s are never summed (`rules/amounts.md`).
5. **Event-sourced history:** Material updates append a new row (marking prior figures `superseded` with `superseded_by`) and an audit row in `data/events.csv` rather than overwriting history.
6. **Green CI:** Every pull request must pass `tools/verify.py`, `tools/circular.py --check --chains`, `rules/tests/run_known_cases.py`, `tools/build_visual.py` + `--check`, and `pytest tools/tests` (including cross-layer contract tests).
