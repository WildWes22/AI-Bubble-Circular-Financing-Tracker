# Interactive Network Visualization

[`tools/build_visual.py`](../tools/build_visual.py) generates a **self-contained, zero-CDN, offline-ready** interactive SVG network explorer (`visual/index.html`) directly from the checked-in CSV record (`data/*.csv`) and `raw/manifest.tsv`.

Generated HTML is intentionally **not committed to Git**—it is built deterministically locally and rebuilt automatically from `main` by [`.github/workflows/pages.yml`](../.github/workflows/pages.yml) on GitHub Pages deployment, keeping pull request diffs clean and preventing build-artifact drift whenever `data/*.csv` updates.

## Features & Visual Grammar

- **Two interactive views:**
  - **Whole Network:** Deterministic force-directed layout with curved multi-edges (supporting multiple parallel ties between a company pair), zoom/pan, node dragging, and one-click circular-pair spotlight chips.
  - **Company Focus:** Double-click any node or pick a company from the dropdown to center it in a radial orbit showing all incoming/outgoing ties and circular pair memberships.
- **Domain-accurate marks:**
  - Filled circles = tracked companies (sized by **tie count**, never by cross-kind dollar sums per `rules/amounts.md`).
  - Hollow circles = outside counterparties; squares = SPV / lessor vehicles connected via bridge lines to both deal parties.
  - Outer circular rings: **solid** for `:strict` pairs, **dotted** for `:broad` pairs (and distinct muted styling for `:unverified` active pairs, with strict leading per `rules/circular.md`).
  - 7 independently toggleable flow layers (`equity`, `debt`, `guarantees`, `purchases` covering `T4`/`P1`/`P2`/`P3`, `warrants`, `prepayments`, `sale_leaseback`), dashed lines for `talks`/`mou`/`announced`, and hatched overlays + legend count for `verified=false`.
  - Timeline snapshot slider (`Snapshot as of`) and search filter.
- **Original-source provenance inspector:** Clicking any tie opens its verbatim typed amounts (`kind`, `as_of`, `value_text`, plus collapsible superseded rows), audit events from `data/events.csv`, raw file SHA-256 prefix, and **direct clickable links to the original web source** (SEC EDGAR filings and official company releases) resolved from `raw/manifest.tsv`.

## Building & Viewing Locally

```bash
# Build self-contained visual/index.html from data/*.csv and raw/manifest.tsv
python3 tools/build_visual.py

# Open directly in any browser (no web server or internet connection required)
open visual/index.html

# Re-render from data/ and raw/manifest.tsv and verify visual/index.html is deterministic
python3 tools/build_visual.py --check
```

## GitHub Pages Deployment

[`.github/workflows/pages.yml`](../.github/workflows/pages.yml) builds `_site/index.html` from `main` with `--commit "${GITHUB_SHA}"` and publishes it to GitHub Pages whenever `ENABLE_PAGES_DEPLOY == 'true'` and a merge modifies `data/**`, `raw/manifest.tsv`, `tools/build_visual.py`, `visual/**`, or `.github/workflows/pages.yml` (manual deploys via **Actions → Deploy interactive visual (GitHub Pages) → Run workflow** are always available).
