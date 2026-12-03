# Data Schema

One UTF-8 CSV per table under `data/`, with a header row, comma-separated, fields quoted where needed. Multi-value lists inside a field are separated by `;`. An unknown date is the literal `unknown`; an unknown numeric value is empty, never `0` (a disclosed zero is written explicitly as `0` alongside its verbatim `value_text`).

Every factual row rests on a raw source file logged in `raw/manifest.tsv` and cited by an `evidence` or `holders` row. `tools/check.py` enforces all schema and integrity rules listed at the bottom of this document.

## `entities.csv`

One row per party: a tracked company, an outside counterparty, a special-purpose vehicle, or a lessor.

| Column | Type | Meaning |
|---|---|---|
| `entity_id` | id | Short lowercase slug, e.g. `nvidia`, `nscale`, `north-star-spv` |
| `name` | text | Legal or common name as used in filings |
| `kind` | enum | `public`, `private`, `spv`, `lessor` |
| `ticker` | text | Exchange ticker, or empty |
| `cik` | text | SEC filer number, no leading zeros, or empty |
| `tracked` | bool | `true` if on `data/companies.csv` (filings collected); `false` for an outside counterparty added as a node |
| `list_membership` | list | Coverage lists: `basket`, `borrowers`, `capex`, `considered` |
| `notes` | text | |

## `relationships.csv`

One row per directional financing or purchase tie. Purchase commitments (`P1`, `P2`) are recorded as ties so `tools/circular.py` can detect bidirectional financing-and-purchase loops deterministically.

| Column | Type | Meaning |
|---|---|---|
| `tie_id` | id | `T` + four digits, assigned in order, never reused |
| `giver_id` | entity_id | Party providing funds, credit support, or payment |
| `receiver_id` | entity_id | Party receiving funds, credit support, or payment |
| `intermediary_ids` | list | SPVs, lessors, or intermediary entities in the chain |
| `flow_type` | enum | `T1` equity stake, `T1r` reverse equity, `T2` loan or note purchase, `T3` guarantee or backstop, `T4` capacity buyback, `T5` warrants, `T6` prepayment, `T7` chip-backed lending, `T8` sale-leaseback, `P1` hardware purchase or lease, `P2` cloud or compute capacity purchase |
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
| `funds_class` | enum | Fixed by `flow_type` (`rules/ties.md` section 3; enforced by `tools/check.py`): `core` = `T1`, `T2`, `T6`, `T7`; `o1_open` = `T3`, `T5`, `T1r`; `purchase` = `P1`, `P2`; `other` = `T4`, `T8` |
| `circular_pair_id` | text | Computed exclusively by `tools/circular.py`: `CP-<a>-<b>:strict` or `CP-<a>-<b>:broad` per `rules/circular.md` |
| `anthropic_coi` | bool | `true` where Anthropic is a party (explicit disclosure flag) |
| `notes` | text | |

## `amounts.csv`

One or more typed amounts per tie. Incompatible `kind`s are never summed (`rules/amounts.md`).

| Column | Type | Meaning |
|---|---|---|
| `amount_id` | id | `A` + four digits |
| `tie_id` | tie_id | |
| `label` | text | e.g. `NPA facility`, `guarantee cap`, `escrow held` |
| `currency` | text | ISO currency code |
| `value` | decimal | Numeric amount in base currency units (not millions), or empty |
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
| `date_text` | text | Verbatim phrase in the raw file establishing `as_of` (e.g. `periodOfReport` for 13F tables). Verified against the raw file when populated. |
| `verified` | bool | `true` once the quote is verified verbatim in the raw file |
| `notes` | text | |

## `events.csv`

Append-only status and supersession history. Every modification or supersession of an existing row in `relationships.csv` or `amounts.csv` appends an event row rather than overwriting history.

| Column | Type | Meaning |
|---|---|---|
| `event_id` | id | `V` + five digits |
| `tie_id` | tie_id | |
| `amount_id` | amount_id | Empty if the change is at tie level |
| `event_date` | date or `unknown` | Date the event occurred |
| `recorded_date` | date | Date recorded in the repository |
| `field_changed` | text | |
| `old` | text | |
| `new` | text | |
| `evidence_id` | evidence_id | |
| `note` | text | |

## `pause_watch.csv`

Tracks press claims that a financing or compute tie was paused, reduced, or terminated. Claims here never overwrite `relationships.csv` without primary-filing corroboration.

| Column | Type | Meaning |
|---|---|---|
| `claim_id` | id | `C` + four digits |
| `claim_text` | text | |
| `stance` | enum | `pullback`, `continues`, `ended`, `no_indication`, `rejected` |
| `reported_by` | text | |
| `origin_group` | text | |
| `status` | enum | Same values as `evidence.status` |
| `published` | date or `unknown` | |
| `as_of` | date or `unknown` | |
| `evidence_id` | evidence_id | Saved source file |
| `search_trail` | text | Query, outlet, date window, hit count |
| `affects` | list | `tie_id`s |

## `financials.csv`

Reserved table for tracked companies' period revenue, funding raised, and total debt extracted from official XBRL `companyfacts` (`filing-derived`). Never summed with tie amounts.

| Column | Type | Meaning |
|---|---|---|
| `fin_id` | id | `F` + five digits |
| `entity_id` | entity_id | |
| `measure` | enum | `revenue`, `total_funding_raised`, `total_debt` |
| `period_start` | date | |
| `period_end` | date | |
| `value` | decimal | Base currency units |
| `currency` | text | |
| `value_text` | text | Verbatim figure and XBRL tag |
| `xbrl_tag` | text | Source XBRL tag |
| `evidence_id` | evidence_id | Raw companyfacts or filing file |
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

## Rules Enforced by `tools/check.py`

1. Every ID is unique and matches its pattern; every foreign key resolves.
2. Every `relationships` and non-computed `amounts` row has at least one `evidence` row.
3. Every `evidence` row has `source_doc`, `source_class`, the three dates (date or `unknown`), a `raw_path` under `raw/`, and a `raw_sha256` equal to its manifest line (and to disk bytes when present).
4. Every amount has `kind` and `value_text`; a computed amount has `formula` and `inputs`; non-ratio computed amounts never mix `kind`s.
5. A single evidence row cannot carry status `corroborated`; corroboration requires two distinct `origin_group`s.
6. `circular_pair_id` matches what `tools/circular.py` computes from `data/relationships.csv`.
7. Rows with status `ended` or `superseded` remain in the table; every superseded amount has `superseded_by` and a matching `events.csv` row.
8. No file under `raw/` differs from `raw/manifest.tsv`, and no untracked file exists under `raw/`.
9. Every `vehicles` row references a `kind=spv` `program_id` and a `finances_entity_id` in `data/companies.csv`, valid `tie_ids`, and a non-empty `issuer_name`; every `holders` row references a valid `vehicle_id`.
10. Every `holders` row has `holder_name`, `form`, `accession`, `instrument`, at least one of `par_text`/`value_text`, the three dates, `source_class` in `{filing, filing-derived}`, valid `raw_path` and `raw_sha256`, and (when `verified=true` and raw file is present) verbatim matches for all populated text columns.
11. At most one `current` `holders` row per `(vehicle_id, holder, instrument, identifier)`; every `superseded` row points to a valid `superseded_by` row.
