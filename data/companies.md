# Tracked Companies

The tracked universe comprises the core AI infrastructure equity basket, major AI infrastructure borrowers, top hyperscaler/lab capex spenders, and a reference set of adjacent semiconductor and power/cooling firms. Outside counterparties are added to `data/entities.csv` with `tracked=false` when a tie reaches them and do not have their own filings collected.

## Coverage Breakdown

45 rows in `data/companies.csv`:

- **26 basket names:** 25 publicly listed constituents plus Anthropic (pending listing), across six infrastructure categories;
- **20 major borrowers:** 11 overlapping the equity basket, 1 (TeraWulf) also on the considered list, and 8 borrower-only rows (including financing SPVs);
- **7 top capex spenders:** Microsoft, Alphabet, Amazon, Meta, Oracle, CoreWeave, SpaceX (all in the equity basket);
- **10 considered-only adjacent supply-chain firms.**

## SEC Filer Numbers (`cik`)

Populated only from verified official sources named in `cik_source` (or looked up directly from SEC EDGAR's `company_tickers.json` by exact ticker via `tools/collect.py`, which archives the raw JSON file). Entities without SEC filings (private labs, SPVs, foreign-only issuers without US filings) remain blank and are observed through counterparties' filings.

## Columns

| Column | Meaning |
|---|---|
| `entity_id` | Slug matching `data/entities.csv` |
| `name` | Canonical company or SPV program name |
| `ticker` | Exchange ticker, or blank for private/unlisted entities |
| `cik` | SEC filer number, no leading zeros, or blank |
| `cik_source` | Source confirming the CIK |
| `list_membership` | Semicolon-separated list tags: `basket`, `borrowers`, `capex`, `considered` |
| `category` | Sector/infrastructure category |
| `kind` | `public`, `private`, or `spv` |
| `notes` | Coverage and listing context |
