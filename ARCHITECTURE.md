# Architecture & Design Decisions

This document explains the system architecture, provenance model, and core design decisions (`ADR-01`–`ADR-06`) behind **AI Circular Financing Tracker**.

---

## 1. End-to-End Architecture

Upstream SEC EDGAR filings (`10-K`, `10-Q`, `8-K`, `S-1`, `424B4`, `6-K`, `13D`/`13G`, `13F-HR`, `NPORT-P`) and primary company disclosures are archived raw with cryptographic SHA-256 digests, extracted into normalized relational CSV tables with verbatim source quotes, verified deterministically, and rendered into a zero-CDN interactive network explorer deployed to GitHub Pages.

```mermaid
flowchart LR
    classDef outside fill:#f4f4f5,stroke:#71717a,color:#18181b
    classDef pipe fill:#e0f2fe,stroke:#0284c7,color:#0c4a6e
    classDef record fill:#dcfce7,stroke:#16a34a,color:#14532d
    classDef out fill:#fef3c7,stroke:#d97706,color:#78350f

    EDGAR["Primary Sources\nSEC EDGAR Filings &\nOfficial Company Releases"]:::outside
    ARC["Upstream Archival & Extraction\nRaw byte capture + SHA-256 manifest\nVerbatim quote & iXBRL extraction"]:::pipe
    DATA["Verified Relational Record\ndata/*.csv + raw/manifest.tsv\n+ bundled NVIDIA 13F XML"]:::record
    VAL["Deterministic Verification\ntools/verify.py · tools/circular.py\nrules/tests/ · test_contracts.py"]:::pipe
    VIS["Interactive Network Visual\ntools/build_visual.py\nZero-CDN SVG + Web Source Links"]:::out
    PAGES["GitHub Pages\nLive Portfolio Explorer"]:::out

    EDGAR --> ARC --> DATA --> VAL
    DATA --> VIS --> PAGES
```

This public showcase repository distributes the **complete verified dataset, domain rules, executable known-case proofs, graph circularity engine, offline verifier, and interactive visualizer** — omitting the multi-gigabyte raw SEC HTML archive and copyrighted third-party press HTML while preserving every document's exact original web URL and SHA-256 hash in `raw/manifest.tsv` (plus two public-domain NVIDIA Q3 2026 13F-HR XML files under `raw/` for on-disk byte and quote verification).

---

## 2. Core Architecture Decision Records (ADRs)

### ADR-01: Primary-Filing Ground Truth & Cryptographic Provenance
- **Context:** Secondary financial commentary routinely conflates authorized credit caps, undrawn facilities, multi-year cloud spend commitments, and equity placements, or paraphrases critical qualifiers ("up to", "excluding interest", "undiscounted").
- **Decision:** Every factual row cites a source document recorded in append-only `raw/manifest.tsv` with its original source URL (`address`), HTTP status, byte size, SHA-256 hash, and UTC fetch timestamp. Primary SEC filings always govern over company releases or press coverage (`rules/sources.md`), press-sourced rows are explicitly labeled `source_class=press` and kept `verified=false`, and `value_text`/`quote` preserve verbatim rendered filing characters.
- **Verification:** `tools/verify.py` verifies manifest membership, `raw_sha256 == manifest.sha256` across all citation tables, zero untracked files under `raw/`, and full byte/SHA-256/verbatim-quote verification on every raw file present on disk (including the bundled NVIDIA 13F-HR XML fixture).

### ADR-02: Multi-Tier Circularity & 3-Hop Chain Classification
- **Context:** Reciprocal AI financing spans direct equity/debt paired with chip purchases, cloud/hosting commitments paired with warrants or backstops, and multi-party 3-hop loops (`A → B → C → A`). A single binary flag either hides structural loops or conflates contingent backstops with direct cash-for-hardware cycles.
- **Decision:** `tools/circular.py` deterministically computes both 2-hop circular pairs (`CP-<a>-<b>:<tier>`) and 3-hop circular chains (`CC-<a>-<b>-<c>:<tier>`) across three explicit tiers (`rules/circular.md`):
  - **`:strict`**: Verified `core` financing (`T1`, `T2`, `T6`, `T7`) paired with verified direct hardware purchase (`P1`), both at or above the active status floor (`committed`, `signed`, `closed`, `drawn`).
  - **`:broad`**: Extends financing to contingent/non-cash support (`T3` guarantees/backstops, `T5` warrants, `T1r` reverse equity) and extends purchases to cloud capacity (`P2`) and hosting/colocation leases (`P3`), still requiring `verified=true` on closing legs.
  - **`:unverified`**: Active pairs or 3-hop cycles that close solely through one or more `verified=false` (company release or press) legs — tracked transparently without inflating verified `:strict` or `:broad` counts.
- **Verification:** `rules/tests/run_known_cases.py` proves `21/21` boundary cases (`15` pair rules + `6` 3-hop chain rules), and `tools/circular.py --check` guarantees `data/relationships.csv`'s stored `circular_pair_id` column matches computed output verbatim.

### ADR-03: Typed & Unit-Aware Amounts (No Cross-Kind or Cross-Unit Sums)
- **Context:** Commitments appear across incompatible economic measures (cumulative dollars, monthly run-rates, gigawatts, megawatts, GPU counts, share counts) and incompatible commitment kinds (`cap`, `facility_available`, `committed`, `drawn_outstanding`, `contract_value`, `filer_fair_value`, `cost`, `escrow`, etc.).
- **Decision:** Every row in `data/amounts.csv` carries both a typed `kind` (`14` values) and an explicit `unit` (`USD`, `USD_per_month`, `USD_per_year`, `GBP`, `EUR`, `GW`, `MW`, `GPUs`, `shares`, `percent`, `none`). `tools/verify.py` enforces currency-to-unit parity, empty numeric `value` on `unit=none`, formula recomputation on `is_computed=true` rows, and rejects any non-ratio computed amount mixing distinct `kind`s or `unit`s (`rules/amounts.md`).

### ADR-04: Append-Only Event-Sourced Supersession History
- **Context:** Financing figures evolve from initial S-1 drafts through S-1/A amendments, 424B4 final prospectuses, and quarterly 10-Q drawdowns. Overwriting cells destroys auditability.
- **Decision:** Prior amounts remain in `data/amounts.csv` marked `status=superseded` with `superseded_by` pointing forward, paired with an immutable audit row in `data/events.csv`. `tools/verify.py` fails if any superseded amount lacks a corresponding `events.csv` row.

### ADR-05: Off-Balance-Sheet SPV Vehicles, Credit Holders & Period Financials
- **Context:** Major AI cluster financings frequently route through special-purpose vehicles (`kind=spv` in `data/companies.csv`) whose notes or loans are held by institutional credit funds, ETFs, and BDCs, while evaluating circularity scale requires company-level revenue, debt, and funding baselines.
- **Decision:** Legal SPV issuers live in `data/vehicles.csv`, institutional holdings from SEC `NPORT-P`/`10-Q`/`10-K`/`N-CSR` schedules live in `data/holders.csv`, and Inline XBRL period financials (`revenue`, `total_debt`, `total_funding_raised`) live in `data/financials.csv` — kept strictly separate from bilateral tie amounts and validated by `tools/verify.py`.

### ADR-06: Offline Self-Contained Visualization & Cross-Layer Contract Tests
- **Context:** Hosted graph viewers often depend on third-party CDNs or break silently when dataset schemas add a new `flow_type` or column.
- **Decision:**
  1. `tools/build_visual.py` generates a single self-contained, zero-CDN HTML/SVG explorer directly from `data/*.csv` and `raw/manifest.tsv`, resolving every citation link to its **original web URL** (SEC EDGAR or primary release) and deploying automatically via `.github/workflows/pages.yml`.
  2. `tools/tests/test_contracts.py` runs in CI on every PR to enforce three cross-layer contracts: **AST import closure** across `tools/` and `tools/tests/`, **CSV header parity** against `tools/verify.py`, and **visual/web-source integrity** (every `flow_type` and `circular_pair_id` suffix covered by `build_visual.py`, zero local `../raw/` links in generated HTML, and 100% `http(s)://` URL resolution in `raw/manifest.tsv`).

---

## 3. Deliberate Trade-Offs & Non-Goals

- **Flat CSVs + Python Standard Library over a Database/ORM:** Storing the record as normalized, schema-checked CSVs makes every cell change cleanly diffable in Git, keeps offline cloning lightweight, and declares zero third-party runtime dependencies (`pyproject.toml`).
- **Standalone Factual Record, No Composite Score:** The repository stops at verified directional ties, typed amounts, and deterministic circular pair/chain detection so analysts can inspect raw primary disclosures without opaque weighting assumptions.
