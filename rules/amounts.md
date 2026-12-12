# Rule: Amounts

Governs how monetary figures, capacity commitments, caps, facilities, equity stakes, warrants, and contract commitments are typed, unit-tagged, formatted, computed, and versioned in `data/amounts.csv`.

## 1. Kinds, Kept Apart

Every amount has a `kind`. **Amounts of different kinds are never added together**—in the CSV record, in summaries, or in visualizations.

| `kind` | Meaning | Example |
|---|---|---|
| `cap` | Maximum potential liability or support; never expected cash | NVIDIA Ohio guaranties "cumulatively capped at $105 billion" |
| `facility_available` | Credit or equity line available to draw, subject to conditions | Amazon 2026 NPA "$15.0 billion" |
| `committed` | Signed obligation to fund | $26.0bn concurrent placement, "agreed, severally and not jointly" |
| `drawn_outstanding` | Principal actually drawn/outstanding at a date (empty if undisclosed, never `0`) | Amazon notes $6,203m at 30 Sep 2026 |
| `contract_value` | Value of a purchase, lease, or service contract | Broadcom finance-lease rent "approximately $161.2 billion excluding interest" |
| `target_mou` | Target figure in a non-binding MoU or framework | "more than $500 billion of third-party capital over time" |
| `placement_at_assumed_price` | Pre-IPO equity placement valued at an assumed price; replaced at pricing | $26.0bn at the IPO midpoint |
| `cost` | Stated consideration paid for an equity stake | CoreWeave private placement "aggregate gross proceeds of $2.0 billion" |
| `mark` | Shares held × official close on a stated date (computed) | |
| `notional_at_strike` | Warrant shares × exercise price (computed) | |
| `intrinsic` | `max(0, price - strike) * shares` (computed only with both inputs sourced) | |
| `filer_fair_value` | Filer's own disclosed fair value | Marvell's $8.1 billion warrant grant-date fair value (`A0172`) |
| `escrow` | Collateral or escrow held against a guarantee | Nscale's $470.0m escrow as NVIDIA's recourse |
| `other` | Other disclosed measure; `label` describes it | |

## 2. Explicit Units & Verbatim Filing Wording

Every amount row carries a `unit` from the fixed set `USD`, `USD_per_month`, `USD_per_year`, `GBP`, `EUR`, `GW`, `MW`, `GPUs`, `shares`, `percent`, or `none`:

- Monetary units (`USD`, `USD_per_month`, `USD_per_year`, `GBP`, `EUR`) require matching ISO `currency`.
- Non-monetary units (`GW`, `MW`, `GPUs`, `shares`, `percent`, `none`) require empty `currency`.
- Qualitative or undisclosed figures use `unit=none` with empty `value`.

`value_text` holds the primary source's exact wording, unrounded, preserving qualifiers such as "approximately" and "up to". `value` holds the numeric figure in base units (not millions), or empty where the source states a range or non-point figure.

## 3. Rules by Instrument

- **Cap:** Record the cap and `cap_basis` (e.g., "at full deployment, undiscounted"). A cap is not cash outlay.
- **Facility:** Record available capacity, `conditions`, and `draw_period_end`. Drawn balance is a separate `drawn_outstanding` amount; "$ —" in a filing is a disclosed zero (`value=0`, `value_text="$ —"`); an undisclosed draw stays empty.
- **Guarantee:** Record cap, `current_covered` (typically `unknown`), and any collateral as a separate `escrow` row. Never net collateral against cap unless the filing states the net.
- **Equity stake:** Record `cost` and `mark` separately. A mark requires a sourced share count and an official market close. Pre-IPO placements use `placement_at_assumed_price`.
- **Warrants:** Record `shares`, `strike`, expiry, and vesting; compute `notional_at_strike` when both are sourced and `intrinsic` only with an official price; otherwise use `filer_fair_value`. No option-pricing model unless volatility, rate, and term are each sourced.
- **Convertible notes:** Record principal, rate, and conversion terms as filed in `value_text` and `conditions`. Do not model the embedded conversion option separately.
- **FX:** Preserve original `currency` and quoted figure. Convert to USD only with a sourced rate (`fx_rate`, `fx_source`, `fx_as_of`).

## 4. Computed Figures

Computed rows set `is_computed=true`, `formula`, and `inputs` (semicolon-separated `amount_id`s). A computed amount inherits the lowest evidence status of its inputs. `tools/verify.py` recomputes `formula` from its inputs and rejects any non-ratio computed amount whose inputs mix distinct `kind`s or distinct `unit`s.

## 5. Versioning & Supersession

When a newer filing updates an existing measure, create a new `amounts.csv` row, mark the prior row `status=superseded` with `superseded_by=<new_amount_id>`, and append a corresponding audit row in `data/events.csv`. History is never overwritten.
