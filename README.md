# AI Circular Financing Tracker

[![CI](https://github.com/WildWes22/AI-Bubble-Circular-Financing-Tracker/actions/workflows/ci.yml/badge.svg)](https://github.com/WildWes22/AI-Bubble-Circular-Financing-Tracker/actions/workflows/ci.yml)
[![Live Network Visual](https://img.shields.io/badge/interactive%20visual-GitHub%20Pages-0ea5e9)](https://wildwes22.github.io/AI-Bubble-Circular-Financing-Tracker/)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![Zero Runtime Dependencies](https://img.shields.io/badge/runtime%20deps-stdlib%20only-brightgreen.svg)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

A **deterministically verified relational dataset, circularity graph engine, and self-contained offline interactive visualization** mapping reciprocal financing-and-compute ties across major AI infrastructure companies directly from primary SEC EDGAR filings and official disclosures.

**[Explore the Live Interactive Network Map →](https://wildwes22.github.io/AI-Bubble-Circular-Financing-Tracker/)**

> **Standalone factual record:** Where Party A funds Party B and Party B buys hardware, cloud compute, or hosting capacity from Party A, deterministic graph rules classify the loop (`:strict`, `:broad`, or `:unverified`) alongside 3-hop circular chains (`A → B → C → A`). Every figure preserves verbatim primary-source wording with cryptographic SHA-256 provenance and direct links to the original web source—no composite scores or editorial ratings.

---

## Why This Project Exists

Large-scale AI infrastructure buildouts increasingly rely on **vendor financing, equity-for-compute commitments, convertible note facilities, hosting leases, lease backstops, and off-balance-sheet SPV debt**. Secondary coverage routinely conflates authorized credit caps, undrawn facilities, multi-year cloud spend commitments, and equity placements.

This project addresses that problem through three core components (detailed in [ARCHITECTURE.md](ARCHITECTURE.md)):

- **Primary-source provenance:** Every factual claim traces to an SEC filing (`10-K`, `10-Q`, `8-K`, `S-1`, `424B4`, `6-K`, `13D`/`13G`, `13F-HR`, `NPORT-P`) or official release pinned in `raw/manifest.tsv` with its original web URL and SHA-256 digest (press-sourced rows are explicitly labeled `source_class=press` and kept `verified=false`).
- **Typed, event-sourced financial schema:** Amounts are strictly typed across `14` `kind` values and `11` `unit` values (`rules/amounts.md`), never summed across incompatible kinds or units, with append-only supersession history in `data/events.csv`.
- **Deterministic graph analysis & cross-layer verification:** Stdlib-only Python scripts recompute 2-hop circular pairs and 3-hop circular chains (`tools/circular.py`), prove `21/21` domain edge cases (`rules/tests/run_known_cases.py`), verify schema/FK/manifest/quote integrity offline (`tools/verify.py`), and build a self-contained interactive SVG explorer (`tools/build_visual.py`).

---

<!-- snapshot:start -->
## Verified Dataset Snapshot

All counts below reflect the checked-in CSV tables (`data/`), whose integrity and circularity are verified by `tools/verify.py` and `tools/circular.py --check --chains`.

| Metric | Count | Source |
|---|---|---|
| Tracked AI infrastructure companies & SPV programs | **45** | `data/companies.csv` |
| Entities & counterparties (`tracked` + outside nodes/SPVs) | **42** | `data/entities.csv` |
| Directional financing, backstop, lease & compute ties | **106** (97 verified) | `data/relationships.csv` |
| Typed & unit-tagged amount records | **188** (152 current, 35 superseded, 1 ended) | `data/amounts.csv` |
| Citation-backed evidence rows | **276** | `data/evidence.csv` |
| Append-only supersession & change audit events | **264** | `data/events.csv` |
| Financing SPV issuers & institutional holder positions | **7** vehicles · **93** holder rows | `data/vehicles.csv`, `data/holders.csv` |
| Period financial baselines (iXBRL revenue, debt, funding) | **1188** | `data/financials.csv` |
| SHA-256 source manifest entries (100% original web URLs) | **353** | `raw/manifest.tsv` |
| Circular financing pairs (`CP-…`) | **13** (**2 strict**, **11 broad**) | `tools/circular.py --check` |
| Three-hop circular chains (`CC-…`) | **6** (**0 strict**, **6 broad**) | `tools/circular.py --chains` |

### Detected Circular Financing Pairs (Strict First)

Per [rules/circular.md](rules/circular.md), circular pairs are computed deterministically across **`:strict`** (`core` funding paired with direct hardware purchase `P1`), **`:broad`** (adds contingent support `T3`/`T5`/`T1r`, cloud compute `P2`, and hosting leases `P3`), and **`:unverified`** (active cycles closing through unverified legs).

| Pair | Tier | Participating Ties |
|---|---|---|
| **Advanced Micro Devices ↔ Anthropic** | `strict` | `T0006`, `T0046`, `T0047` |
| **Anthropic ↔ Broadcom** | `strict` | `T0001`, `T0002`, `T0007`, `T0024` |
| **Alphabet ↔ Anthropic** | `broad` | `T0005`, `T0008`, `T0043`, `T0067` |
| **Alphabet ↔ Crux AI** | `broad` | `T0085`, `T0086`, `T0087` |
| **Amazon ↔ Anthropic** | `broad` | `T0003`, `T0004`, `T0044` |
| **Amazon ↔ Cerebras Systems** | `broad` | `T0095`, `T0096` |
| **Amazon ↔ OpenAI** | `broad` | `T0026`, `T0069` |
| **Advanced Micro Devices ↔ Meta Platforms** | `broad` | `T0058`, `T0059` |
| **Advanced Micro Devices ↔ OpenAI** | `broad` | `T0056`, `T0057` |
| **Anthropic ↔ Microsoft** | `broad` | `T0010`, `T0039` |
| **Cerebras Systems ↔ OpenAI** | `broad` | `T0065`, `T0066` |
| **CoreWeave ↔ OpenAI** | `broad` | `T0070`, `T0071` |
| **Microsoft ↔ OpenAI** | `broad` | `T0083`, `T0084` |

### Detected Three-Hop Circular Chains (`A → B → C → A`)

Reported alongside 2-hop pairs per [rules/circular.md](rules/circular.md) section 2.8 and never added to pair counts.

| Chain | Tier | Participating Ties |
|---|---|---|
| **Alphabet** — **Anthropic** — **TeraWulf** | `broad` | `T0005`, `T0008`, `T0067`, `T0101`, `T0092` |
| **Alphabet** — **Cipher Digital** — **Fluidstack USA II Inc.** | `broad` | `T0109`, `T0111`, `T0068` |
| **Amazon** — **Cerebras Systems** — **OpenAI** | `broad` | `T0096`, `T0066`, `T0026`, `T0069`, `T0064`, `T0065`, `T0095` |
| **Advanced Micro Devices** — **Cerebras Systems** — **OpenAI** | `broad` | `T0062`, `T0066`, `T0057` |
| **Anthropic** — **Nscale** — **Nvidia** | `broad` | `T0025`, `T0017`, `T0011`, `T0032` |
| **Cerebras Systems** — **Microsoft** — **OpenAI** | `broad` | `T0066`, `T0084`, `T0098` |
<!-- snapshot:end -->

---

## Local Quickstart (100% Offline After `git clone`)

No SEC EDGAR downloads or third-party runtime packages are required—every dataset table, rule proof, verifier, and visualization runs offline out of the box on Python 3.10+.

```bash
# 1. Clone and install optional test runner (pytest)
git clone https://github.com/WildWes22/AI-Bubble-Circular-Financing-Tracker.git
cd AI-Bubble-Circular-Financing-Tracker
python3 -m pip install -e ".[dev]"

# 2. Verify relational schemas, foreign keys, manifest SHA-256s, and bundled NVIDIA 13F XML quotes
python3 tools/verify.py

# 3. Recompute and verify 2-hop circular pairs and 3-hop circular chains
python3 tools/circular.py --check --chains

# 4. Run the 21-case domain circularity regression proof suite
python3 rules/tests/run_known_cases.py

# 5. Build and open the self-contained interactive network explorer offline
python3 tools/build_visual.py
python3 tools/build_visual.py --check
open visual/index.html

# 6. Run unit and cross-layer contract tests
python3 -m pytest -q tools/tests
```

### Lightweight Checkout & Independent Source Verification

To keep `git clone` fast and avoid redistributing copyrighted third-party press HTML, only two public-domain SEC EDGAR NVIDIA Q3 2026 13F-HR XML files are bundled under `raw/`. Every omitted filing and release is pinned in `raw/manifest.tsv` with its exact **original web URL (`address`), byte size, and SHA-256 hash**, allowing anyone to inspect original filings directly in the browser (via clickable links in the interactive map) or independently re-verify any document's SHA-256 digest.

---

## Repository Map

| Path | Purpose |
|---|---|
| `data/` | Verified relational CSV record (`companies`, `entities`, `relationships`, `amounts`, `evidence`, `events`, `vehicles`, `holders`, `financials`), `schema.md`, and `companies.md`. |
| `rules/` | Domain methodology (`ties.md`, `circular.md`, `amounts.md`, `sources.md`, `reconciliation.md`) and the 21-case `rules/tests/` regression suite. |
| `tools/` | Stdlib-only verification, graph analysis, and visualization scripts (`verify.py`, `circular.py`, `build_visual.py`). |
| `tools/tests/` | Unit tests (`test_verify.py`, `test_circular.py`, `test_build_visual.py`) and cross-layer contract proofs (`test_contracts.py`). |
| `raw/` | Pruned SHA-256 source manifest (`manifest.tsv` with original web URLs) and bundled public-domain NVIDIA 13F-HR XML fixture (`1045810/000104581026000084/`). |
| `visual/` | Interactive visualization documentation (`visual/README.md`; `visual/index.html` is generated deterministically and deployed to GitHub Pages). |
| `.github/` | Verification and contract CI (`ci.yml`), GitHub Pages deployment (`pages.yml`, gated by `ENABLE_PAGES_DEPLOY` on `main` pushes or manual dispatch), and `CODEOWNERS`. |
| `ARCHITECTURE.md` | System architecture diagram, provenance design, and Architecture Decision Records (`ADR-01`–`ADR-06`). |

---

## License & Author

Licensed under the [MIT License](LICENSE). Built and maintained by Wesley Stevens ([@WildWes22](https://github.com/WildWes22)).
