# Interactive Network Visualization

[`tools/build_visual.py`](../tools/build_visual.py) generates a **self-contained, zero-CDN, offline-ready** interactive SVG network explorer (`visual/index.html`) directly from the checked-in CSV record (`data/*.csv`) and `raw/manifest.tsv`.

Generated HTML is intentionally **not committed to Git**—it is built deterministically in <100 ms locally and rebuilt automatically from `main` by [`.github/workflows/pages.yml`](../.github/workflows/pages.yml) on GitHub Pages deployment, keeping pull request diffs clean and preventing build-artifact drift whenever `data/*.csv` updates.

## Features & Visual Grammar

- **Two interactive views:**
  - **Whole Network:** Deterministic force-directed layout with curved multi-edges (supporting up to 5 parallel ties between a company pair), zoom/pan, node dragging, and one-click circular-pair spotlight chips.
  - **Company Focus:** Double-click any node or pick a company from the dropdown to center it in a radial orbit showing all incoming/outgoing ties and circular pair memberships.
- **Domain-accurate marks:**
  - Filled circles = tracked companies (sized by **tie count**, never by cross-kind dollar sums per `rules/amounts.md`).
  - Hollow circles = outside counterparties; squares = SPV / lessor vehicles (`north-star-spv` connected via bridge lines to both deal parties).
  - Outer circular rings: **solid** for `:strict` pairs, **dotted** for `:broad` pairs (strict leads per `rules/circular.md`).
  - 7 independently toggleable flow layers (`equity`, `debt`, `guarantees`, `purchases`, `warrants`, `prepayments`, `sale_leaseback`), dashed lines for `talks`/`mou`/`announced`, and hatched overlays + legend count for `verified=false`.
  - Timeline snapshot slider (`Snapshot as of`) and search filter.
- **Primary-source provenance inspector:** Clicking any tie opens its verbatim typed amounts (`kind`, `as_of`, `value_text`, plus collapsible superseded rows), `anthropic_coi` flag when set, audit events from `data/events.csv`, raw file SHA-256 prefix, and direct clickable primary-source URLs (SEC EDGAR filings and archived company releases/press links) from `raw/manifest.tsv`.

## Building & Viewing Locally

```bash
# Build self-contained visual/index.html from data/*.csv and raw/manifest.tsv
python3 tools/build_visual.py

# Open directly in any browser (no web server or internet connection required)
open visual/index.html

# Re-render from data/ and raw/manifest.tsv and verify visual/index.html is byte-identical
python3 tools/build_visual.py --check
```

## GitHub Pages Deployment

[`.github/workflows/pages.yml`](../.github/workflows/pages.yml) builds `_site/index.html` from `main` and publishes it to GitHub Pages. To avoid failures on forks or private repos where Pages is not enabled, push-triggered deploys are gated behind repository variable `ENABLE_PAGES_DEPLOY=true` (manual deploys via **Actions → Deploy interactive visual (GitHub Pages) → Run workflow** are always available).
