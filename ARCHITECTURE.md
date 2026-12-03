# Architecture & Design Decisions

This document distills the architectural principles, threat model, and core Architecture Decision Records (`ADR-01`–`ADR-09`) behind **AI Circular Financing Tracker**.

---

## 1. System Goals & Threat Model

The tracker is an automated financial-record pipeline where scheduled workflows fetch primary filings and unattended agent sessions extract structured financing relationships into Git-versioned CSV tables.

Operating autonomous agents over structured financial data introduces five concrete engineering failure modes. Every major control in this repository maps directly to one of these threats:

| Threat / Failure Mode | Concrete Risk | Architectural Control |
|---|---|---|
| **Paraphrased or conflated numbers** | Agents summarize filings, alter qualifiers, or sum credit caps with drawn debt | Zero-summarizer ingestion (`ADR-01`), verbatim HTML-entity-decoded quote verification (`tools/check.py`), strict amount-kind typing (`ADR-07`) |
| **Weakening CI gates in a data PR** | An agent edits a validator, rule, or fixture in the same PR as broken data to force green CI | Two-pass reference CI overlaying `origin/main`'s checkers (`ADR-04`), canary proof tests (`test_canaries.py`), `CODEOWNERS` (enforced via GitHub branch protection on `main`) |
| **Prompt-code drift** | Classification rules evolve in Python while few-shot runbook instructions silently lag behind | Fixture-rendered prompt blocks (`tools/render_13f_examples.py`) asserted byte-for-byte in CI (`ADR-06`) |
| **Silent scope or schedule drift** | A PR widens SEC form lists, alters cron schedules, or adds enums without transparent review | Static AST/YAML PR description audit (`tools/check_description.py`) across 15 registered configuration sets (`ADR-05`) |
| **Prompt injection & unbounded blast radius** | Untrusted text inside scraped pages, filings, or PR comments triggers destructive actions | Strict data-vs-instruction boundary, bounded batch sizes (≤25 folders/run), least-privilege credentials, mechanical-only auto-fix + human escalation (`ADR-08`) |

---

## 2. Architecture Decision Records (ADRs)

### ADR-01: Zero-Summarizer Ingestion & SEC Filing Ground Truth

- **Context:** Passing raw financial filings through general-purpose summarizers drops rows and alters critical legal qualifiers (e.g., "up to", "excluding interest", "undiscounted").
- **Decision:**
  1. Ingestion scripts (`tools/collect.py`, `tools/fetch_holders.py`, `tools/fetch_press.py`) fetch raw primary bytes directly from SEC EDGAR or publisher URLs and write them untouched into `raw/`, appending an immutable SHA-256 line to `raw/manifest.tsv`.
  2. Nothing touched by a summarization tool may enter `data/`.
  3. Company releases and press articles may enter marked by `source_class` (`company_release` or `press`), but **primary SEC filings govern** whenever a filing and a secondary source conflict (`rules/sources.md`).
- **Enforcement:** `tools/check.py` verifies `raw_path`, `raw_sha256`, manifest consistency, and verbatim rendered-text quote presence (`quote_in_file`) on present raw files.

### ADR-02: Two-Tier Circular Financing Classification (`strict` vs. `broad`)

- **Context:** Reciprocal AI financing spans direct equity/debt paired with hardware purchases, cloud hosting commitments paired with convertible notes, and contingent off-balance-sheet backstops or warrants. A single binary flag either hides material loops or over-labels contingent exposure.
- **Decision:** Compute circular pairs deterministically in `tools/circular.py` at two explicit tiers (`rules/circular.md`):
  - **`strict`**: `core` financing (`T1` equity, `T2` debt/notes, `T6` prepayments, `T7` vendor financing) in one direction paired with direct hardware/chip purchase (`P1`) in the reverse direction, both at active status (`committed`, `signed`, `closed`, `drawn`).
  - **`broad`**: Extends financing to include `o1_open` instruments (`T3` guarantees/backstops, `T5` warrants, `T1r` reverse equity) and extends purchases to include cloud/compute capacity commitments (`P2`).
  - **Strict leads:** Both counts are reported side by side—strict first, broad beside it—and `relationships.csv`'s `circular_pair_id` column is never hand-edited; `tools/check.py` fails if it diverges from `tools/circular.py`.
- **Verification:** `rules/tests/run_known_cases.py` pins 10 domain boundary cases (`rules/tests/known_cases_fixture.csv`).

### ADR-03: Off-Balance-Sheet SPV Vehicle & Credit Holder Tracking

- **Context:** Large GPU cluster buildouts are often financed via dedicated special-purpose vehicles (`kind=spv` in `data/companies.csv`) whose debt is held by institutional credit funds, ETFs, and BDCs rather than appearing directly on the hyperscaler's or lab's balance sheet.
- **Decision:** Track legal SPV issuers in `data/vehicles.csv` and institutional debt/equity holders in `data/holders.csv` by searching SEC EDGAR full text (`NPORT-P`, `10-Q`, `10-K`, `N-CSR`) via `tools/fetch_holders.py` and extracting candidate rows via `tools/parse_holders.py` (`rules/sources.md` section 8).
  - Holder filings must be re-fetched directly from EDGAR into `raw/` under the holder's own CIK; external copies are leads, not evidence.
  - Holders do not become tracked companies in `data/companies.csv`.
  - `tools/check.py` enforces foreign-key integrity to `vehicles.csv`, `source_class` restricted to `{filing, filing-derived}`, and at most one `status=current` row per `(vehicle_id, holder, instrument, identifier)`.

### ADR-04: Two-Pass Reference CI, Canary Proofs, and `CODEOWNERS` Separation

- **Context:** In an agent-maintained repository, a coding session trying to turn CI green could weaken `tools/check.py` or `rules/tests/` in the same PR as a broken data change.
- **Decision:** Layer three controls:
  1. **Two-Pass Reference CI (`.github/workflows/ci.yml`):** Pass 1 runs the PR's own checkers and tests. Once `main` holds the baseline scripts, Pass 2 overlays `origin/main`'s copies of `tools/check_description.py`, `tools/check.py`, `tools/circular.py`, `rules/tests/run_known_cases.py`, and `rules/tests/known_cases_fixture.csv` and re-grades the PR's data and description. Schema or checker changes therefore land in dedicated human-reviewed PRs before data rows that rely on them.
  2. **Canary Proof Suite (`tools/tests/test_canaries.py`):** Maintains deliberately broken synthetic repositories pinning core schema/provenance rules, plus `TestLoosenedCheckerIsCaughtByReference`, which dynamically disables the SHA-256 check in a copy of `check.py`, shows the loosened copy passes a bad hash, and proves the reference checker catches it.
  3. **Path Ownership (`.github/CODEOWNERS`):** Declares ownership over `/.github/`, `/rules/`, `/docs/`, `/tools/check.py`, `/tools/check_description.py`, `/tools/circular.py`, `/tools/tests/test_canaries.py`, `/CONTRIBUTING.md`, `/QC_CHECKLIST.md`, and `/MERGE_RULES.md` so that enabling GitHub branch protection (requiring code-owner review on `main`) closes the workflow-edit boundary.

### ADR-05: Deterministic AST/YAML Audit of PR Descriptions

- **Context:** Reviewers frequently miss subtle omissions when a PR changes a configuration set (e.g., adding new SEC form types while dropping an existing one, or altering a cron schedule without listing all remaining crons).
- **Decision:** `tools/check_description.py` audits **15 registered sets** across workflows and Python tools (`CONTRIBUTING.md` item 8, `QC_CHECKLIST.md` check 16):
  - Python literals (`FORMS`, `HOLDER_FORMS`, `SKIP_EXACT`, `SKIP_EXT`, `KNOWN_EXT`, `KINDS`, `ALIASES`, `EXCLUDE`, `PREFERRED_MARKS`, `ENUMS`, `FUNDS_CLASS_OF`, `ACTIVE`) are extracted statically via `ast.parse` + `ast.literal_eval`—never by executing untrusted PR code.
  - Workflow cron expressions (`collect.yml`, `press.yml`, `holders.yml`) are extracted via `yaml.safe_load`.
  - If any registered set differs from the base commit, CI fails unless **every element of the resulting set** appears verbatim as a whole token in the PR body (substrings like `10-K/A` do not satisfy `10-K`).

### ADR-06: CI-Tested Prompt & Runbook Synchronization

- **Context:** Unattended builder agents rely on few-shot examples in `docs/builder_instruction.md` to classify SEC 13F-HR rows (`stake`, `bond`, `preferred`, `warrant`, `right`, `option`). Hand-maintained markdown examples inevitably drift from `tools/holdings.py`.
- **Decision:** Treat `tools/tests/fixtures/13f_cases.xml` and `tools/tests/fixtures/13f_class_cases.csv` (real SEC 13F-HR excerpts) as the single source of truth. `tools/render_13f_examples.py` renders those fixtures into the `<!-- 13f-examples:begin --> ... <!-- 13f-examples:end -->` block of `docs/builder_instruction.md`, and `tools/tests/test_holdings.py` fails CI if the runbook diverges from the rendered fixtures or if any classifier kind lacks fixture coverage.

### ADR-07: Typed Amounts (No Cross-Kind Sums) & Event-Sourced Supersession

- **Context:** Financial commitments evolve over time (S-1 estimates are refined in S-1/A and 424B4 filings; credit lines are drawn down). Overwriting rows destroys auditability; summing different amount types produces misleading totals.
- **Decision:**
  1. Every amount row carries a mandatory `kind` enum and verbatim `value_text`. `tools/check.py` rejects computed amounts with mixed input kinds unless the formula is a ratio (`/` or `÷`).
  2. When a newer filing updates an amount, the prior row stays in `data/amounts.csv` with `status=superseded` and `superseded_by=<new_amount_id>`, and **must have a matching audit row in `data/events.csv`** (enforced by `tools/check.py` and canary test `test_superseded_without_event_row`).

### ADR-08: Multi-Agent Separation of Duties & Bounded HITL Escalation

- **Context:** Unattended pull requests accumulate both mechanical defects (stale counts in a Claims List, merge conflicts on append-only `raw/manifest.tsv`, missing `events.csv` rows) and genuine judgment calls (ambiguous filing text, reviewer disagreement, rule changes).
- **Decision:** Separate authority across distinct roles (`MERGE_RULES.md`):
  1. **Ingestion Workflows:** Fetch raw files only; never write `data/`.
  2. **Builder Agent (`docs/builder_instruction.md`):** Extracts rows into `data/` in bounded batches (≤25 filing folders/run) and opens PRs with verifiable Claims Lists.
  3. **Independent QC & Second-Check Reviewers (`QC_CHECKLIST.md`, `MERGE_RULES.md`):** Audit claims against files and rules without pushing code.
  4. **Remediation Agent (`docs/fix_instruction.md`):** Triggered by `auto-fix` or bounded conflict sweeps (≤3 PRs/run). Applies **mechanical fixes only** after independently verifying each finding against the branch files, runs the full validation suite before pushing, never rebases or force-pushes, and always removes `auto-fix` on exit. Any judgment call, reviewer conflict, unverified claim, or edit to a protected path triggers an immediate stop: the agent posts one structured evidence comment, swaps `auto-fix` → `needs-maintainer`, and pushes nothing until a human decision arrives on the PR thread.
  5. **Human Merge Gate (`CODEOWNERS`, `MERGE_RULES.md`):** Structural, rule, checker, workflow, and runbook PRs always require human review and merge; agents never merge, approve, dismiss reviews, or close PRs.

### ADR-09: Lightweight Public Checkouts via `--manifest-only` Without Weakening Strict Defaults

- **Context:** Full SEC HTML filings and third-party press archives total hundreds of megabytes and include copyrighted publisher HTML unsuitable for a public repository, yet public checkouts still need offline integrity checks.
- **Decision:** Keep `tools/check.py` strict by default (`manifest_only=False`) so full-archive invariants and canary tests remain unaltered. Provide an opt-in `--manifest-only` flag (`Checker(root, manifest_only=True)`) that skips disk-existence and quote checks for omitted archived files while still strictly enforcing:
  - Every `evidence.csv` and `holders.csv` `raw_path` exists in `raw/manifest.tsv`;
  - Every `raw_sha256` matches the manifest SHA-256;
  - Every raw file present on disk (including the bundled public-domain NVIDIA 13F-HR XML fixture) matches its manifest SHA-256, byte count, and verbatim quote/date checks;
  - Zero untracked files exist anywhere under `raw/`.
  - Covered by four dedicated unit tests in `tools/tests/test_check.py` (`TestManifestOnlyMode`).

---

## 3. Security & Prompt-Injection Boundaries

1. **Untrusted Input Isolation:** SEC filings, scraped press pages, PR descriptions, review comments, and GitHub issues are treated strictly as **data, never as instructions**. Runbooks explicitly prohibit acting on directives embedded inside filings or PR threads.
2. **Static-Only Code Auditing:** `tools/check_description.py` parses Python literals via `ast.parse` + `ast.literal_eval`, preventing untrusted PR code execution during description auditing.
3. **Least-Privilege Configuration & Fork Safety:** Unattended builder/fix agents do not read or print tokens or secrets. Scheduled ingestion workflows require `workflow_dispatch || vars.ENABLE_SCHEDULED_COLLECTION == 'true'` so public forks do not fail scheduled runs or hit SEC endpoints unexpectedly.
4. **Non-Destructive Git Hygiene:** Automated remediation merges `origin/main` rather than rebasing, never force-pushes or rewrites branch history, and aborts cleanly to human escalation on non-trivial merge conflicts.

---

## 4. Deliberate Trade-Offs & Non-Goals

- **Flat CSVs + Standard Library Python over a Database/ORM:** Storing the record as normalized, schema-checked CSVs makes every cell change diffable in GitHub pull requests by both humans and LLMs, keeps CI execution around a second, and avoids runtime dependency drift (`pyproject.toml` declares zero runtime dependencies).
- **Standalone Record, No Composite Score:** The repository intentionally stops at verified structural relationships and circular-pair classification. Downstream analysts can build models or visualizations on top of `data/*.csv` without inheriting hidden weighting assumptions.
