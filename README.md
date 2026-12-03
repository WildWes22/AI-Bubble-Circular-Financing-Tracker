# AI Circular Financing Tracker

[![CI](https://github.com/WildWes22/AI-Bubble-Circular-Financing-Tracker/actions/workflows/ci.yml/badge.svg)](https://github.com/WildWes22/AI-Bubble-Circular-Financing-Tracker/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![Zero Runtime Dependencies](https://img.shields.io/badge/runtime%20deps-stdlib%20only-brightgreen.svg)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

An **SEC-filing data pipeline and multi-agent governance architecture** that ingests primary disclosures, maps reciprocal financing-and-compute relationships across 45 AI infrastructure companies, and enforces cryptographic source provenance with zero runtime Python dependencies.

> **Standalone factual record:** Where Party A funds Party B and Party B buys hardware or compute capacity from Party A, deterministic graph rules classify the pair as circular (`strict` or `broad`). The repository emits structured, citation-backed CSV records—no composite scores or editorial ratings.

---

## Why This Project Exists

Large-scale AI infrastructure buildouts frequently involve **vendor financing, equity-for-compute commitments, convertible note facilities, lease backstops, and off-balance-sheet SPV debt**. Maintaining an accurate record is both a **financial-data provenance problem** and a **reliable agentic-systems problem**:

- **Data integrity challenge:** Secondary coverage routinely conflates authorized credit caps, undrawn facilities, multi-year cloud purchase commitments, and equity placements. Accurate tracking requires going directly to primary SEC filings (10-K, 10-Q, 8-K, S-1, 424B4, 13F-HR, NPORT-P), preserving verbatim filing language, and never summing incompatible amount `kind`s.
- **Agentic engineering challenge:** Running unattended LLM extraction and remediation sessions against a structured financial record introduces concrete failure modes—paraphrased or invented figures, prompt injection via scraped documents, prompt-code drift, silent configuration edits, and an agent weakening validation scripts to force green CI.

This repository addresses both problems with deterministic Python validators, SHA-256 raw-file manifests, CI-tested prompt synchronization, and two-pass reference CI.

---

## Verified Dataset Snapshot

All figures below come directly from the checked-in CSV tables (`data/`). Running `tools/check.py --manifest-only` and `tools/circular.py --check` validates schema, foreign keys, manifest SHA-256 hashes, circular-pair classification, and verbatim quotes against the bundled NVIDIA 13F-HR XML files (`E0110`, `E0113`, `E0118`); archived SEC HTML and third-party press bodies omitted from this lightweight checkout are pinned by their `raw/manifest.tsv` SHA-256 hashes.

| Metric | Count | Source Table |
|---|---|---|
| Tracked AI infrastructure companies & SPV programs | **45** | `data/companies.csv` |
| Entities in `data/entities.csv` (22 direct endpoints of active ties; 5 in talks/MoU/announced or intermediary roles) | **27** | `data/entities.csv` |
| Recorded financing, backstop, lease & compute ties | **55** (`T0001`–`T0055`) | `data/relationships.csv` |
| Typed amount records | **99** (72 current, 27 superseded) | `data/amounts.csv` |
| Citation-backed evidence rows | **121** (`E0001`–`E0121`) | `data/evidence.csv` |
| Append-only supersession & change audit events | **67** (`V00001`–`V00067`) | `data/events.csv` |
| SHA-256 source manifest entries | **44** | `raw/manifest.tsv` |
| Circular financing pairs detected | **5** (**2 strict**, **3 broad**) | `tools/circular.py --check` |

### Detected Circular Financing Pairs (Strict First)

Per [rules/circular.md](rules/circular.md), circular pairs are computed deterministically at two tiers: **strict** (`core` financing `T1`/`T2`/`T6`/`T7` paired with direct hardware/chip purchase `P1`) and **broad** (adds cloud/compute purchase `P2` and contingent support `o1_open` such as guarantees and warrants).

| Pair & Tier | Financing Leg (`A → B`) | Purchase / Compute Leg (`B → A`) | Primary Filing Provenance |
|---|---|---|---|
| **AMD ↔ Anthropic** `strict` | `T0006` (`T1`, `committed`): **$2.5B** AMD portion of $26.0B Class N concurrent private placement (`A0066`)<br>`T0047` (`T1`, `facility_available`): up to **$5.0B** milestone equity commitment (`A0065`) | `T0046` (`P1`, `other`): expected aggregate expenditures **to exceed $20.0B** over agreement term if initial capacity procured in full (`A0064`) | Anthropic `424B4` (`0001628280-26-074944`), `S-1/A No. 3` (`0001628280-26-074338`) |
| **Anthropic ↔ Broadcom** `strict` | `T0001` (`T2`, `facility_available`): up to **$42.0B** convertible promissory note facility (`A0001`)<br>`T0002` (`T3`, `cap`): approx. **$43B** undiscounted AI rack backstop maximum liability (`A0002`)<br>`T0007` (`T1`, `committed`): participant in **$26.0B** aggregate Class N concurrent placement (`A0007`) | `T0024` (`P1`, `contract_value`): approx. **$161.2B** finance-lease rent excluding interest (`A0024`) | Broadcom `8-K` (`0001193125-26-434271`), Anthropic `S-1` (`0001628280-26-067168`), `S-1/A No. 3` (`0001628280-26-074338`) |
| **Alphabet ↔ Anthropic** `broad` | `T0005` (`T2`, `facility_available`): **$20,000M** ($20.0B) Google 2026 NPA facility (`A0005`; reduced to $10.0B on closing of the concurrent placement per `A0067`)<br>`T0008` (`T1`, `committed`): **$10.0B** Google purchase in Class N concurrent placement (`A0067`) | `T0043` (`P2`, `contract_value`): committed spend of at least approx. **$121.3B** (Apr 2026–Jul 2033, `A0058`); plus **$125.0B–$150.0B** estimated additional TPU compute payments (`other`, `A0059`) | Anthropic `424B4` (`0001628280-26-074944`), `S-1/A No. 3` (`0001628280-26-074338`) |
| **Amazon ↔ Anthropic** `broad` | `T0003` (`T2`, `drawn_outstanding`): approx. **$6.2B** principal outstanding on 2023/2024 NPAs (`A0003`)<br>`T0004` (`T2`, `facility_available`): **$15,000M** ($15.0B) Amazon 2026 NPA facility (`A0004`) | `T0044` (`P2`, `contract_value`): committed spend of at least **$110.0B** (May 2026–Apr 2036, `A0060`) | Anthropic `424B4` (`0001628280-26-074944`), `S-1/A No. 1` (`0001628280-26-068676`), `S-1/A No. 3` (`0001628280-26-074338`) |
| **Anthropic ↔ Microsoft** `broad` | `T0010` (`T1`, `committed`): participant in **$26.0B** aggregate Class N concurrent placement (`A0010`) | `T0039` (`P2`, `contract_value`): committed spend of **at least $47.2B and up to $49.2B** (Nov 2026–Jun 2033, `A0057`) | Anthropic `424B4` (`0001628280-26-074944`), `S-1/A No. 3` (`0001628280-26-074338`) |

> **Data Integrity Rule ([rules/amounts.md](rules/amounts.md)):** Amounts are strictly typed across 14 defined `kind` values (including `facility_available`, `committed`, `drawn_outstanding`, `cap`, `contract_value`, `filer_fair_value`, `cost`, `other`, and 6 additional kinds in [rules/amounts.md](rules/amounts.md)) and are **never summed across incompatible kinds**. `tools/check.py` rejects computed amounts that combine mixed kinds unless they form a ratio.

---

## Agentic Systems Engineering Patterns Implemented

This repository implements five defensive engineering patterns for autonomous data pipelines (detailed in [ARCHITECTURE.md](ARCHITECTURE.md)):

1. **Two-Pass Reference CI & Canary Proofs (`ADR-04`)**
   - Once baseline checkers are on `main`, [.github/workflows/ci.yml](.github/workflows/ci.yml) grades every pull request twice: first with the PR's own checkers, then by overlaying **`origin/main`'s reference copies** of `check_description.py`, `check.py`, `circular.py`, and `rules/tests/` onto the checkout so a data PR cannot loosen Python checkers to pass broken rows. Edits to `.github/workflows/ci.yml` itself are listed in [.github/CODEOWNERS](.github/CODEOWNERS), designed to be enforced via GitHub branch protection requiring code-owner review on `main`.
   - [tools/tests/test_canaries.py](tools/tests/test_canaries.py) (`TestLoosenedCheckerIsCaughtByReference`) constructs a loosened copy of `check.py` with SHA-256 verification disabled, proves it lets a tampered hash through, and proves the reference checker catches it.

2. **CI-Tested Prompt & Runbook Synchronization (`ADR-06`)**
   - Few-shot 13F security classification examples inside the unattended builder runbook ([docs/builder_instruction.md](docs/builder_instruction.md)) are generated from real SEC EDGAR XML fixtures ([tools/tests/fixtures/13f_cases.xml](tools/tests/fixtures/13f_cases.xml), [13f_class_cases.csv](tools/tests/fixtures/13f_class_cases.csv)) via [tools/render_13f_examples.py](tools/render_13f_examples.py).
   - [tools/tests/test_holdings.py](tools/tests/test_holdings.py) asserts in CI that every classifier kind is covered by fixtures, documented in the runbook, and matches the rendered output byte-for-byte.

3. **Deterministic PR Description Set-Audit (`ADR-05`)**
   - [tools/check_description.py](tools/check_description.py) uses Python `ast` (never importing untrusted PR code) and PyYAML to inspect **15 registered configuration sets** across workflows and tools (cron schedules, SEC form lists, skip-lists, enums, classifier kinds).
   - Whenever a PR modifies any registered set, CI fails unless every element of the resulting set is stated verbatim as a whole token in the PR body—rejecting substring matches (e.g., `S-1MEF` does not satisfy `S-1`).

4. **Multi-Agent Separation of Duties & Bounded HITL Escalation (`ADR-08`)**
   - **Ingestion Workflows** (`.github/workflows/{collect,press,holders}.yml`) fetch raw primary documents into append-only `raw/` without summarizing.
   - **Unattended Builder Agent** ([docs/builder_instruction.md](docs/builder_instruction.md)) processes at most 25 raw filing folders per run and opens PRs with verifiable Claims Lists ([CONTRIBUTING.md](CONTRIBUTING.md)).
   - **Independent QC & Second-Check Reviewers** audit every claim against the diff and [QC_CHECKLIST.md](QC_CHECKLIST.md) under [MERGE_RULES.md](MERGE_RULES.md).
   - **Label-Driven Auto-Fix & Human Escalation Runbook** ([docs/fix_instruction.md](docs/fix_instruction.md)) restricts automated remediation to verified mechanical fixes (`auto-fix`) and stops cleanly on judgment calls, reviewer conflicts, or protected paths by posting structured evidence and escalating (`needs-maintainer`).

5. **Cryptographic Provenance & Event-Sourced History (`ADR-01`, `ADR-07`)**
   - Every fetched source is logged in append-only `raw/manifest.tsv` with URL, HTTP status, byte size, SHA-256 hash, and UTC timestamp.
   - `tools/check.py` enforces foreign-key integrity, verbatim HTML-entity-decoded quote verification (`quote_in_file`) on present raw files, manifest SHA-256 equality, and mandatory `data/events.csv` audit rows whenever an amount is superseded.

---

## System Architecture

### 1. Data Ingestion & Verification Pipeline

```mermaid
flowchart LR
    classDef outside fill:#f4f4f5,stroke:#71717a,color:#18181b
    classDef auto fill:#e0f2fe,stroke:#0284c7,color:#0c4a6e
    classDef record fill:#dcfce7,stroke:#16a34a,color:#14532d
    classDef human fill:#fef3c7,stroke:#d97706,color:#78350f

    EDGAR["SEC EDGAR\nSubmissions, filings,\n13F & NPORT-P search"]:::outside
    PRESS["Company Releases &\nPress Sources"]:::outside

    COL["collect.yml\ntools/collect.py\nTracked filers"]:::auto
    HOL["holders.yml\nfetch_holders.py +\nparse_holders.py"]:::auto
    PRS["press.yml\nfetch_press.py +\nWayback fallback"]:::auto

    RAW["raw/\nImmutable source files +\nappend-only manifest.tsv"]:::record
    STG["staging/\nQueues & candidate\npositions"]:::record

    BLD["Bounded Builder Agent\ndocs/builder_instruction.md\n<= 25 filing folders / run"]:::auto
    CHK["Deterministic Validators\ntools/check.py\ntools/circular.py\nrules/tests/"]:::auto

    DATA["data/\nentities, relationships, amounts,\nevidence, events, vehicles, holders"]:::record
    STD["Maintainer & Governance\nrules/ · tools/ · docs/\nCODEOWNERS protected"]:::human

    EDGAR --> COL
    EDGAR --> HOL
    PRESS --> PRS
    COL --> RAW
    HOL --> RAW
    HOL --> STG
    PRS --> RAW
    PRS --> STG
    RAW --> BLD
    STG --> BLD
    BLD --> CHK
    CHK -->|"exit 0 only"| DATA
    STD -.->|"enforces schema & rules"| CHK
```

### 2. Multi-Agent Governance & Reference-Graded Merge Gate

```mermaid
flowchart LR
    classDef auto fill:#e0f2fe,stroke:#0284c7,color:#0c4a6e
    classDef gate fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
    classDef fix fill:#f3e8ff,stroke:#9333ea,color:#581c87
    classDef human fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef record fill:#dcfce7,stroke:#16a34a,color:#14532d

    PR["Pull Request\nVerifiable Claims List\n(CONTRIBUTING.md)"]:::auto
    CI["Two-Pass CI\nPass 1: PR checkers + pytest\nPass 2: origin/main reference\ncheckers + set-audit"]:::gate
    QC["Independent QC Review\nQC_CHECKLIST.md\nClaim-by-claim audit"]:::gate
    FIX["Auto-Fix Agent\ndocs/fix_instruction.md\nauto-fix: mechanical only"]:::fix
    ESC["Human Escalation\nneeds-maintainer label +\nevidence comment"]:::human
    GATE["Human Merge Gate\nMERGE_RULES.md +\nCODEOWNERS"]:::human
    MAIN["main\nVerified Record &\nReference Checkers"]:::record

    PR --> CI
    CI -->|"green"| QC
    QC -->|"mechanical defect\n(auto-fix)"| FIX
    FIX -->|"verified push"| PR
    FIX -->|"judgment call /\nprotected path"| ESC
    QC -->|"PASS"| GATE
    ESC -->|"human decision"| GATE
    GATE -->|"merge"| MAIN
    MAIN -.->|"Pass 2 grading"| CI
```

---

## Local Quickstart & Verification

The core pipeline and validators use **Python 3.10+ standard library only**. `pytest` and `pyyaml` are needed only for running the test suite and YAML cron-audit script.

```bash
# 1. Clone and install dev/test dependencies
git clone https://github.com/WildWes22/AI-Bubble-Circular-Financing-Tracker.git
cd AI-Bubble-Circular-Financing-Tracker
python3 -m pip install -e ".[dev]"

# 2. Validate relational schema, foreign keys, manifest SHA-256s, and present raw files
python3 tools/check.py --manifest-only

# 3. Recompute and verify strict + broad circular financing pairs
python3 tools/circular.py --check

# 4. Run domain known-case regression suite (10/10 expectations)
python3 rules/tests/run_known_cases.py

# 5. Run unit, prompt-sync, and reference-grading canary tests
python3 -m pytest -q tools/tests

# 6. Inspect all 15 AST/YAML-audited configuration sets
python3 tools/check_description.py --list

# 7. Parse the bundled real SEC EDGAR 13F-HR XML fixture (NVIDIA Q3 2026)
python3 tools/holdings.py raw/1045810/000104581026000084 --tracked
```

### Lightweight Public Checkouts (`--manifest-only`) vs. Full Archive Mode

- **Default (`python3 tools/check.py`)**: Requires every file listed in `raw/manifest.tsv` to exist on disk and verifies SHA-256, byte count, and verbatim quote/date presence for every row. This strict default is unchanged so all canary tests (`tools/tests/test_canaries.py`) run unmodified.
- **Manifest-Only (`python3 tools/check.py --manifest-only`)**: Designed for lightweight public checkouts that omit bulky archived SEC HTML and third-party press files while retaining `raw/manifest.tsv` and the NVIDIA 13F-HR XML fixture. In this mode, `check.py` still enforces manifest membership, `evidence.raw_sha256 == manifest.sha256`, zero untracked files under `raw/`, and full SHA-256/byte/quote checks on every raw file present on disk, while skipping disk-existence and quote checks for omitted archived files.

### Running Scheduled Ingestion on a Fork

Scheduled workflows (`collect.yml`, `holders.yml`, `press.yml`) are **gated off by default on forks** so cloned repos do not fail red without SEC credentials. To enable collection on your own fork:

1. Add a **repository Actions variable** `SEC_USER_AGENT` (`Settings → Secrets and variables → Actions → Variables`) formatted per SEC EDGAR fair-access guidelines (e.g., `YourAppName research project (contact: you@example.com)` — note `tools/collect.py` checks for `contact:`).
2. Either trigger any workflow manually via **Actions → Run workflow (`workflow_dispatch`)**, or set repository variable `ENABLE_SCHEDULED_COLLECTION=true` to activate the weekday cron schedule.

---

## Repository Map

| Path | Purpose |
|---|---|
| `data/` | Normalized CSV relational record (`companies`, `entities`, `relationships`, `amounts`, `evidence`, `events`, `vehicles`, `holders`, `financials`, `pause_watch`) and `schema.md`. |
| `rules/` | Domain specifications (`ties.md`, `circular.md`, `amounts.md`, `sources.md`, `reconciliation.md`) and `rules/tests/` known-case regression suite. |
| `tools/` | Stdlib-only Python ingestion, parsing, classification, and validation scripts (`check.py`, `circular.py`, `check_description.py`, `holdings.py`, `render_13f_examples.py`, `collect.py`, `fetch_holders.py`, `parse_holders.py`, `fetch_press.py`). |
| `tools/tests/` | Unit tests, 13F XML/CSV fixtures, prompt-sync assertions, and reference-grading canary proofs (`test_canaries.py`). |
| `raw/` | Append-only SHA-256 provenance manifest (`manifest.tsv`) and bundled public-domain SEC EDGAR NVIDIA 13F-HR XML fixture (`1045810/000104581026000084/`). |
| `staging/` | Press ingestion queue (`press_queue.tsv`). |
| `docs/` | Unattended agent runbooks: [builder_instruction.md](docs/builder_instruction.md) (CI-synced 13F examples) and [fix_instruction.md](docs/fix_instruction.md) (`auto-fix` / `needs-maintainer` protocol). |
| `.github/` | Two-pass `ci.yml`, fork-safe ingestion workflows (`collect.yml`, `holders.yml`, `press.yml`), and `CODEOWNERS`. |
| `ARCHITECTURE.md` | Architecture Decision Records (`ADR-01`–`ADR-09`), agentic threat model, and design trade-offs. |
| `CONTRIBUTING.md`, `QC_CHECKLIST.md`, `MERGE_RULES.md` | Pull request Claims List standard, independent QC checklist, and merge governance policy. |

---

## License & Author

Licensed under the [MIT License](LICENSE). Built and maintained by Wesley Stevens ([@WildWes22](https://github.com/WildWes22)).
