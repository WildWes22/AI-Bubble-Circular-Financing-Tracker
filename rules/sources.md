# Rule: Sources & Provenance

Defines source precedence, raw-file provenance, date discipline, press-archival fallback, and institutional vehicle-holder filing rules.

## 1. Source Classes

| `source_class` | Definition | Examples |
|---|---|---|
| `filing` | Primary SEC or exchange filing or exhibit fetched raw | 8-K, 10-Q, 10-K, S-1, S-1/A, 424B4, 6-K, 13D/13G, 13F-HR, NPORT-P, DEF 14A |
| `filing-derived` | Official structured data derived directly from primary filings | XBRL `companyfacts` JSON, official filing tables |
| `company_release` | Company's own published statement outside a filing, archived raw | Press release, investor-relations page, on-record remarks |
| `press` | Third-party reporting, archived raw | Wire service, financial newspaper, trade outlet |

A relationship row's `source_class` reflects its highest-precedence evidence row. Upgrading a `press` row to `filing` once a primary filing arrives appends an audit row to `data/events.csv`.

## 2. Primary Filings Are Ground Truth

Where an SEC filing and any secondary source describe the same tie or figure differently, **the filing governs**. The secondary disclosure stays recorded in `evidence.csv` marked `contradicted` or `unsupported` per `rules/reconciliation.md`; it is never silently deleted.

Filing precedence is a conflict-resolution rule, not a bar on initial entry: press-sourced rows may enter when no filing yet exists (`source_class=press`) and are upgraded once the primary filing is archived.

## 3. Raw Files, Zero Summarizers, and Verbatim Quotes

- Every factual figure rests on an unaltered primary source file logged in `raw/manifest.tsv` with its URL, HTTP status, byte size, SHA-256 hash, and UTC fetch timestamp.
- **No summarization tools:** Nothing produced by an LLM or third-party summarization tool enters `data/`. Search tools may be used only to discover candidate URLs; the source document must be fetched raw and read directly.
- **Rendered characters rule:** `value_text` and `quote` carry the filing's rendered characters as a human reader sees them. HTML tags and character entities (`&#8217;`, `&nbsp;`, `&amp;`) are encoding rather than wording. `tools/check.py` (`quote_in_file`) strips HTML tags, decodes entities one-way, and collapses whitespace—any differing digit, word, sign, or quote character still fails verification.
- **Press fetching and Wayback fallback:** `tools/fetch_press.py` fetches specific article URLs queued in `staging/press_queue.tsv` (preferring company releases or newswires over third-party outlets, never site homepages) and records final URLs after redirects. When a live page returns HTTP 401/403/429, a bot-challenge page, a paywall, or a near-empty shell, the fetcher queries the Wayback Machine for the closest original snapshot (`id_`) and records capture metadata in a `.meta.json` sidecar. Archive copies rank below live fetches and are superseded if a later live fetch succeeds.

## 4. Three Separate Dates

Every evidence row records three distinct dates, never collapsed into one:

- `published`: when the filing or article was published.
- `as_of`: the effective date the figure describes (period end, agreement date, trade date).
- `recorded`: when the row entered this repository.

Where the source does not specify `published` or `as_of`, use the literal `unknown`. Never guess.

## 5. Precedence Hierarchy

1. Latest-vintage primary filing or exhibit for the same measure and `as_of` (e.g., 424B4 final prospectus over S-1/A; 8-K/A over 8-K).
2. Latest official company release on the same measure.
3. Earlier primary filing versions (preserved as `superseded`).
4. Credible news outlet quoting a document it reviewed directly.
5. Anonymous-source reporting.
6. Relays, social posts, and secondary charts (leads only—never supply a figure).

A newer press article never supersedes an older primary filing; it enters `pause_watch.csv` or an evidence row marked `unsupported`.

## 6. Evidence Status

| `status` | Meaning |
|---|---|
| `verified` | Primary source states it and the verbatim quote matches the raw file |
| `corroborated` | Supported by at least two evidence rows with distinct `origin_group` values |
| `single` | One credible outlet, or multiple outlets sharing one root source |
| `relay` | Secondary summary, chart, or untraced syndication |
| `unconfirmed` | Not verified in any readable source |
| `contradicted` | Contradicted by a higher-precedence or equal-tier source |

Syndicated copies sharing one wire origin share a single `origin_group` and count once.

## 7. Press Leads

Search results are pointers only. Pages must be fetched raw and logged in `raw/manifest.tsv` before any data row cites them. Unverified leads may open a `pause_watch.csv` claim (`status=unconfirmed`) but never create or alter a relationship row.

## 8. Institutional Holders of SPV Paper

The credit-holder extension tracks off-balance-sheet financing vehicles (`kind=spv` in `data/companies.csv`), their legal issuing entities (`data/vehicles.csv`), and institutional investors holding their debt or equity (`data/holders.csv`).

- Holder filings (`NPORT-P`, `10-Q`, `10-K`, `N-CSR` schedules of investments) are re-fetched directly from SEC EDGAR into `raw/` under the holder's own CIK and logged in `raw/manifest.tsv`. External copies are leads, not evidence.
- Holder filings provide evidence exclusively for `data/holders.csv`; they never alter `relationships.csv`, `amounts.csv`, or `entities.csv`, and institutional holders do not become tracked companies in `data/companies.csv`.
- Direct bank facilities lent to a tracked company are the company's own debt rather than an SPV vehicle and stay out of `vehicles.csv`/`holders.csv`.
- Every text column preserves exact filing characters without scaling or summing. Conflicting disclosures across two holders for the same instrument both stand with the discrepancy noted in `notes`.
- The latest report for a `(vehicle_id, holder, instrument, identifier)` is `current`; prior reports transition to `superseded` with `superseded_by` pointing forward. `tools/parse_holders.py` proposes candidates into staging only and never writes to `data/`.
