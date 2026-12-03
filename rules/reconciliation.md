# Rule: Reconciling Figures That Disagree

Governs how overlapping or conflicting disclosures across filings, company releases, and press reports are grouped, labeled, and superseded without losing auditability.

## 1. Identify the Measure First

Before comparing two figures, name exactly what each measures: instrument, obligor, counterparty, vehicle, and amount `kind` (`facility_available`, `cap`, `contract_value`, `drawn_outstanding`, etc.). Two figures measuring different things do not conflict.

## 2. Assigning `overlap_group`

1. **Same vehicle, same measure, newer date:** Share one `overlap_group` and version via `superseded_by`.
2. **Same vehicle, different measure (e.g., facility vs. guarantee cap vs. headline deal size):** Share one `overlap_group` with distinct `kind`s; never sum across kinds.
3. **Uncertain whether two disclosures describe the same vehicle:** Place both under `unreconciled:<topic>` with `status=unreconciled`. Display both; never sum.
4. **Standalone figure:** Leave `overlap_group` empty; never zero out an unknown value to force reconciliation.

## 3. Reconciliation Status Labels

| Case | Label | Action |
|---|---|---|
| Newer filing supersedes an earlier draft of the same document (e.g., S-1 → S-1/A → 424B4) | `superseded` with `superseded_by` | Keep both rows + append `events.csv` row |
| Newer primary filing reflects an economic change (cap amended, facility drawn) | `superseded` with `superseded_by` + `events.csv` row | Keep both rows |
| Agreement terminated, expired, or repaid | `ended` | Row stays in table |
| Two same-tier, same-measure, same-as-of filings disagree | `contradicted` | Flag explicitly in PR context for maintainer review |
| Press figure differs from primary filing | Verify measure first; if same measure & `as_of`, mark press evidence `contradicted`—primary filing governs | Keep both rows |
| Press claims a cut/pause absent from filings | `unsupported` | Record in `pause_watch.csv`; re-check next filing |
| Cannot determine from available filings | `unreconciled` | Document the pending filing or event required to resolve |

## 4. Worked Examples

- **Broadcom and Anthropic:** The $42.0bn convertible-note facility (Anthropic S-1/A) and the approximately $43bn undiscounted backstop cap (Broadcom 8-K) are two distinct instruments and `kind`s (`facility_available` vs. `cap`): both are recorded, never summed.
- **NVIDIA:** A disclosed guarantee cap stands as filed. Uncorroborated press claims that a cap was cut or paused enter `pause_watch.csv` as `unsupported` until a subsequent primary filing confirms any change.

## 5. Same-Tier Filing Conflicts

When two primary filings of equal tier report different values for the same measure and `as_of` date, the later-published filing is marked `current`, the earlier one `contradicted`, and the discrepancy is flagged explicitly in the pull request description for maintainer judgment.
