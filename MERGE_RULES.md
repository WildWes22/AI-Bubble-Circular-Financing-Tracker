# Merge & Governance Rules

Separation-of-duties policy governing how automated workflows, builder agents, independent QC reviewers, and human maintainers merge changes to `main`.

## Merge Authority

| Pull request scope | Merge authority | Required gates |
|---|---|---|
| **Data-only** (`data/*.csv`, `raw/`, `staging/`, `runs/`, `updates/`) | Maintainer (or automated Merge Bot once autonomous data-only merge is enabled) | Green `ci` (including `main`'s immutable graders), independent QC `PASS` on current head commit, and adversarial second-check `AGREE` |
| **Everything else** (`rules/`, `tools/`, `.github/`, `docs/`, `data/schema.md`, `data/companies.csv`, `CONTRIBUTING.md`, `QC_CHECKLIST.md`, `MERGE_RULES.md`) | Human maintainer only (`@WildWes22`) | Green `ci` + independent QC `PASS` + explicit human review |

The builder agent never approves or merges its own pull requests.

## Mechanical Data-Only Classification

A pull request qualifies as **data-only** if and only if every modified path falls under:

- `data/` (`relationships.csv`, `amounts.csv`, `evidence.csv`, `events.csv`, `entities.csv`, `financials.csv`, `vehicles.csv`, `holders.csv` — excluding `data/schema.md` and `data/companies.csv`)
- `raw/` (new files and appended lines in `raw/manifest.tsv` only; never edits/deletes)
- `staging/` (candidate queues maintained by ingestion workflows)
- `runs/` and `updates/` (append-only run/update logs)

Any change outside those paths — however small — requires human maintainer merge.

## Multi-Agent Review Gates

1. **Deterministic CI (`.github/workflows/ci.yml`):** Runs both the PR's checkers and `main`'s immutable copies (`tools/check.py`, `tools/circular.py`, `tools/check_description.py`, known-case tests, and `pytest` unit/canary tests).
2. **Independent Checklist QC (`QC_CHECKLIST.md`):** A separate reviewer agent audits every numbered claim in the PR description against the files and verifies source provenance.
3. **Adversarial Second Check:** On data-only PRs, a second independent reviewer without access to the checklist verdict assumes at least one row is wrong and audits judgment calls (primary-source alignment, event rows on value changes, circular-pair accuracy, flow-type taxonomy, and verbatim quotes). Any `DISAGREE` blocks approval until resolved and re-verified on a new commit.
4. **Commit-Pinned Approvals:** Any push after a `PASS` invalidates prior approvals so every gate re-runs against the exact head SHA being merged.
