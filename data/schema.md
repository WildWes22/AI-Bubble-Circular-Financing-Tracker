# Data Schema

One UTF-8 CSV per table under `data/`, with a header row, comma-separated, fields quoted where needed. Multi-value lists inside a field are separated by `;`. An unknown date is the literal `unknown`; an unknown numeric value is empty, never `0` (a disclosed zero is written explicitly as `0` alongside its verbatim `value_text`).

Every factual row rests on a primary source document logged in `raw/manifest.tsv` with its original web URL and SHA-256 digest. `tools/verify.py` enforces all schema, foreign-key, manifest, and circularity rules listed at the bottom of this document.

## `entities.csv`

One row per party: a tracked company, an outside counterparty, a special-purpose vehicle, or a lessor.

| Column | Type | Meaning |
|---|---|---|
| `entity_id` | id | Short lowercase slug, e.g. `nvidia`, `nscale`, `north-star-spv` |
| `name` | text | Legal or common name as used in filings |
| `kind` | enum | `public`, `private`, `spv`, `lessor` |
| `ticker` | text | Exchange ticker, or empty |
| `cik` | text | SEC filer number, no leading zeros, or empty |
| `tracked` | bool | `true` for active tracked companies in `data/companies.csv`; `false` for outside counterparties and `considered`-only companies not actively tracked |
| `list_membership` | list | Coverage lists: `basket`, `borrowers`, `capex`, `considered` |
| `parent_id` | entity_id | Optional top-level parent entity when primary filings confirm subsidiary/affiliate consolidation |
| `notes` | text | |

## `relationships.csv`

One row per directional financing or purchase tie. Purchase and hosting commitments (`P1`, `P2`, `P3`) are recorded as ties so `tools/circular.py` can detect bidirectional financing-and-purchase loops and 3-hop chains deterministically.

| Column | Type | Meaning |
|---|---|---|
| `tie_id` | id | `T` + four digits, assigned in order, never reused |
| `giver_id` | entity_id | Party providing funds, credit support, or payment |
| `receiver_id` | entity_id | Party receiving funds, credit support, or payment |
| `intermediary_ids` | list | SPVs, lessors, or intermediary entities in the chain |
| `flow_type` | enum | `T1` equity stake, `T1r` reverse equity, `T2` loan or note purchase, `T3` guarantee or backstop, `T4` capacity buyback, `T5` warrants, `T6` prepayment, `T7` chip-backed lending, `T8` sale-leaseback, `P1` hardware purchase or lease, `P2` cloud or compute capacity purchase, `P3` hosting or colocation lease |
| `direction` | text | Plain-language direction note when flow type alone is insufficient |
| `bought` | text | Asset, hardware, or capacity purchased or leased, in the filing's words |
| `overlap_group` | text | Shared key grouping related measures of one deal or vehicle; `unreconciled:<topic>` when two disclosures cannot be distinguished |
| `status` | enum | `talks`, `mou`, `announced`, `committed`, `signed`, `closed`, `drawn`, `paused_reported`, `ended`, `superseded`, `contradicted`, `unsupported`, `unreconciled` |
| `deal_verb` | text | Primary filing's verb (announced, committed, signed, priced, closed, drawn) |
| `press_verb` | text | Press reporting verb, kept separate from filing wording |
| `signed_date` | date | |
| `closed_date` | date | |
| `first_recorded` | date | Date the row entered the record |
| `last_primary_read` | date | Most recent primary filing review date for this row |
| `source_class` | enum | Highest-precedence source class: `filing`, `filing-derived`, `company_release`, `press` |
| `verified` | bool | `true` once re-read and verified against a primary source file |
| `funds_class` | enum | Fixed by `flow_type` (`rules/ties.md` section 3; enforced by `tools/verify.py`): `core` = `T1`, `T2`, `T6`, `T7`; `contingent` = `T3`, `T5`, `T1r`; `purchase` = `P1`, `P2`, `P3`; `other` = `T4`, `T8` |
| `circular_pair_id` | text | Computed exclusively by `tools/circular.py`: `CP-<a>-<b>:strict`, `CP-<a>-<b>:broad`, or `CP-<a>-<b>:unverified` per `rules/circular.md` |
| `notes` | text | |

## `amounts.csv`

One or more typed, unit-tagged amounts per tie. Incompatible `kind`s and incompatible `unit`s are never summed (`rules/amounts.md`).

| Column | Type | Meaning |
|---|---|---|
| `amount_id` | id | `A` + four digits |
| `tie_id` | tie_id | |
| `label` | text | e.g. `NPA facility`, `guarantee cap`, `escrow held` |
| `currency` | text | ISO currency code (required for monetary units; empty for non-monetary units) |
| `unit` | enum | `USD`, `USD_per_month`, `USD_per_year`, `GBP`, `EUR`, `GW`, `MW`, `GPUs`, `shares`, `percent`, `none` |
| `value` | decimal | Numeric amount in base unit (not millions), or empty (required empty when `unit=none`) |
| `value_text` | text | Source's exact wording, unrounded, preserving qualifiers like "approximately" or "up to" |
| `kind` | enum | `cap`, `facility_available`, `committed`, `drawn_outstanding`, `contract_value`, `target_mou`, `placement_at_assumed_price`, `cost`, `mark`, `notional_at_strike`, `intrinsic`, `filer_fair_value`, `escrow`, `other` |
| `as_of` | date | Effective date described by the figure |
| `status` | enum | `current`, `superseded`, `ended`, `contradicted`, `unsupported`, `unreconciled` |
| `superseded_by` | amount_id | Required when `status=superseded` |
| `is_computed` | bool | |
| `formula` | text | Required when `is_computed=true` |
| `inputs` | list | `amount_id`s, required when `is_computed=true` |
| `cap_basis` | text | e.g. "at full deployment, undiscounted" |
| `current_covered` | text | |
| `collateral_held` | text | |
| `conditions` | text | |
| `draw_period_end` | date | |
| `shares` | decimal | |
| `strike` | decimal | |
| `price_source` | text | |
| `price_as_of` | date | |
| `fx_rate` | decimal | |
| `fx_source` | text | |
| `fx_as_of` | date | |
| `notes` | text | |

## `evidence.csv`

One row per source document per tie or amount claim.

| Column | Type | Meaning |
|---|---|---|
| `evidence_id` | id | `E` + four digits |
| `tie_id` | tie_id | |
| `amount_id` | amount_id | Empty if the evidence supports the tie rather than a single figure |
| `source_doc` | text | Document title and version, e.g. `Nscale S-1/A No. 1` |
| `accession_or_url` | text | SEC accession number or publisher URL |
| `raw_path` | path | Path under `raw/` |
| `raw_sha256` | hex | Must match `raw/manifest.tsv` (and disk bytes when present) |
| `source_class` | enum | `filing`, `filing-derived`, `company_release`, `press` |
| `published` | date or `unknown` | Publication or filing date |
| `as_of` | date or `unknown` | Effective date described by the disclosure |
| `recorded` | date | Date recorded in this dataset |
| `status` | enum | `verified`, `corroborated`, `single`, `relay`, `unconfirmed`, `contradicted` |
| `origin_group` | text | Root source; syndicated copies sharing one root share one `origin_group` |
| `quote` | text | Short verbatim excerpt from the source file |
| `date_text` | text | Verbatim phrase in the raw file establishing `as_of` (e.g. `periodOfReport` for 13F tables). Verified against the raw file when populated and present on disk. |
| `verified` | bool | `true` once the quote is verified verbatim in the raw file |
| `notes` | text | |

## `events.csv`

Append-only status and supersession history. Every modification or supersession of an existing row in `relationships.csv` or `amounts.csv` appends an event row rather than overwriting history.

| Column | Type | Meaning |
|---|---|---|
| `event_id` | id | `V` + five digits (stable append-only identifiers, never reused) |
| `tie_id` | tie_id | |
| `amount_id` | amount_id | Empty if the change is at tie level |
| `event_date` | date or `unknown` | Date the event occurred |
| `recorded_date` | date | Date recorded in the repository |
| `field_changed` | text | |
| `old` | text | |
| `new` | text | |
| `evidence_id` | evidence_id | |
| `note` | text | |

## `financials.csv`

Tracked companies' consolidated period revenue, total debt, and total funding raised extracted deterministically from periodic SEC Inline XBRL filings (`10-K`, `10-Q`, `20-F`, `40-F`). Never summed with tie amounts.

| Column | Type | Meaning |
|---|---|---|
| `fin_id` | id | `F` + five digits |
| `entity_id` | entity_id | Company slug in `data/companies.csv` |
| `measure` | enum | `revenue`, `total_debt`, `total_funding_raised` |
| `period_start` | date | Start of reporting period (equal to `period_end` for instant `total_debt`) |
| `period_end` | date | End of reporting period or balance sheet date |
| `value` | decimal | Base currency units |
| `currency` | text | 3-letter ISO currency code |
| `value_text` | text | Verbatim figure text as filed |
| `xbrl_tag` | text | Source XBRL tag(s) (`;`-separated when aggregated) |
| `form` | text | SEC form type (`10-K`, `10-Q`, `20-F`, `40-F`, or `/A`) |
| `published` | date | Filing date |
| `accession` | text | SEC accession number with dashes |
| `raw_path` | path | Path under `raw/` |
| `raw_sha256` | hex | Must match `raw/manifest.tsv` |
| `notes` | text | |

## `vehicles.csv`

One row per legal entity issuing debt or equity for a financing vehicle (`kind=spv` program in `data/companies.csv`), such as note-issuing LLCs, owning funds, holding companies, or joint ventures.

| Column | Type | Meaning |
|---|---|---|
| `vehicle_id` | id | `X` + four digits, assigned in order, never reused |
| `program_id` | entity_id | `kind=spv` row in `data/companies.csv` |
| `issuer_name` | text | Legal issuer name as written in primary filings |
| `issuer_cik` | text | SEC filer number, no leading zeros, or empty |
| `finances_entity_id` | entity_id | Tracked company (`data/companies.csv`) financed by this vehicle |
| `tie_ids` | list | `relationships.csv` rows financed by this vehicle |
| `kind` | enum | `issuer`, `fund`, `topco`, `venture` |
| `notes` | text | |

## `holders.csv`

Institutional holders of vehicle debt or equity, extracted from the holders' own SEC filings (`NPORT-P`, `10-Q`, `10-K`, `N-CSR`). Text columns preserve exact filing characters without scaling or summing.

| Column | Type | Meaning |
|---|---|---|
| `holder_id` | id | `H` + five digits |
| `vehicle_id` | vehicle_id | |
| `holder_name` | text | Filer/series name as reported |
| `holder_cik` | text | Filer CIK, no leading zeros, or empty |
| `form` | text | `NPORT-P`, `10-Q`, `10-K`, `N-CSR` |
| `accession` | text | Accession number with dashes |
| `report_date` | date | Reporting period end date |
| `instrument` | text | Filing title for the holding |
| `instrument_kind` | enum | `loan`, `note`, `equity`, `other` |
| `par_text` | text | Verbatim par/principal text, or empty |
| `value_text` | text | Verbatim fair value text, or empty (at least one of `par_text`/`value_text` required) |
| `pct_net_assets_text` | text | Verbatim percent of net assets, or empty |
| `coupon_text` | text | Verbatim coupon rate, or empty |
| `maturity_text` | text | Verbatim maturity date, or empty |
| `identifier` | text | LoanX ID, CUSIP, or other filing identifier |
| `raw_path` | path | Path under `raw/` |
| `raw_sha256` | hex | Must match `raw/manifest.tsv` (and file bytes when present) |
| `source_class` | enum | `filing` or `filing-derived` only |
| `published` | date or `unknown` | Filing date |
| `as_of` | date | Same as `report_date` |
| `recorded` | date | |
| `status` | enum | `current`, `superseded`, `contradicted`, `unreconciled` |
| `superseded_by` | holder_id | Required when `superseded`; empty otherwise |
| `quote` | text | Verbatim excerpt placing the position in the raw file |
| `verified` | bool | `true` once every populated text column is verified verbatim in the raw file |
| `notes` | text | Fixed/floating rate, fair-value level, cross-filer differences, footnotes |

## Optional Tables

- **`concentrations.csv`** (`conc_id` `K####`): SEC-filed customer and supplier concentration shares (e.g., named or anonymized `"Customer A"` revenue or purchase percentages), kept distinct from bilateral commitments in `relationships.csv` and excluded from `tools/circular.py`. Added to `data/` once populated and validated by `tools/verify.py` when present.
- **`pause_watch.csv`** (`claim_id` `C####`): Press claims that a tie was paused, reduced, or terminated without altering `relationships.csv` absent primary-filing confirmation. Added to `data/` once populated and validated by `tools/verify.py` when present.

## Rules Enforced by `tools/verify.py`

1. Every ID is unique and matches its pattern; every foreign key resolves.
2. Every `relationships` and non-computed `amounts` row has at least one `evidence` row.
3. Every `evidence` row has `source_doc`, `source_class`, the three dates (date or `unknown`), a `raw_path` under `raw/`, and a `raw_sha256` matching `raw/manifest.tsv` (plus disk bytes and verbatim quote/date checks when the raw file is present on disk).
4. Every amount has `kind`, `unit`, and `value_text`; currency matches monetary vs. non-monetary `unit`; `unit=none` has empty `value`; computed amounts have valid `formula`/`inputs` recomputing `value` within 1.0 and never mix distinct `kind`s or `unit`s unless the formula is a ratio.
5. A single evidence row cannot carry status `corroborated`; corroboration requires two distinct `origin_group`s.
6. `circular_pair_id` matches what `tools/circular.py` computes from `data/relationships.csv` and `data/entities.csv`.
7. Rows with status `ended` or `superseded` remain in the table; every superseded amount has `superseded_by` and a matching `events.csv` row.
8. Every file present under `raw/` matches its `raw/manifest.tsv` SHA-256 and byte count, and no untracked file exists under `raw/`.
9. Every `vehicles` row references a `kind=spv` `program_id` and a `finances_entity_id` in `data/companies.csv`, valid `tie_ids`, and a non-empty `issuer_name`; every `holders` row references a valid `vehicle_id`.
10. Every `holders` row has `holder_name`, `form`, `accession`, `instrument`, at least one of `par_text`/`value_text`, the three dates, `source_class` in `{filing, filing-derived}`, valid `raw_path` and `raw_sha256` matching `raw/manifest.tsv`, at most one `current` row per `(vehicle_id, holder, instrument, identifier)`, and valid `superseded_by`.
11. Every `financials` row has a unique `F#####` ID, valid `entity_id`, valid `measure` and period ordering (`period_start < period_end` for duration measures; `period_start == period_end` for instant `total_debt`), unique `(entity_id, measure, period_start, period_end)`, finite `value`, 3-letter ISO `currency`, non-empty `xbrl_tag`/`form`/`accession`, and `raw_sha256` matching `raw/manifest.tsv`.
12. Every `entities.parent_id` (when set) references another entity without cycles.
13. When `data/concentrations.csv` or `data/pause_watch.csv` is present, all table-specific schema, FK, manifest, and uniqueness rules are enforced.
