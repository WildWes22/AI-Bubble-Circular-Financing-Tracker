# Rule: Ties & Flow-Type Taxonomy

Defines which financial and commercial commitments enter `data/relationships.csv`, how directional flow types are coded, and how each flow type maps to `funds_class`.

## 1. Scope of Entry

A tie is a directional flow of value—or a binding or announced commitment to one—between two named parties where at least one party is a tracked company in `data/companies.csv`.

- Every financing tie among tracked companies enters, regardless of direction. When a tracked company transacts with an outside counterparty, the counterparty is added to `data/entities.csv` with `tracked=false`.
- Commercial purchase and hosting commitments (`P1` hardware, `P2` cloud/compute capacity, `P3` hosting/colocation lease) are recorded as ties so `tools/circular.py` can detect reciprocal financing-and-purchase pairs and 3-hop chains deterministically.
- A company's ordinary bank borrowing or capital markets debt with no tracked counterparty on the other side is not a tie (though relevant debt context may be noted in `notes` on a related tie).
- **Non-attribution boundary:** Customer/supplier revenue concentrations (recorded separately when disclosed), OEM-routed hardware purchases lacking a direct bilateral clause, and lease-deployment covenants lacking a bilateral purchase contract stay out of `data/relationships.csv`; unstated counterparties are never guessed.

## 2. Flow Types

Direction is always **who gives value to whom** (`giver_id → receiver_id`):

| Code | Flow type | Definition | Giver → receiver |
|---|---|---|---|
| `T1` | Equity stake | Giver invests equity in receiver, including IPO anchor or concurrent private placements | investor → issuer |
| `T1r` | Reverse equity | Giver issues its own stock to receiver for non-cash consideration | issuer → recipient |
| `T2` | Loan or note purchase | Giver lends or commits to purchase notes (convertible or non-convertible) | lender → borrower |
| `T3` | Guarantee or backstop | Giver guarantees or backstops receiver's lease, debt, or residual value | guarantor → beneficiary |
| `T4` | Capacity buyback | Giver commits to purchase or rent unsold compute capacity from receiver | capacity buyer → capacity seller |
| `T5` | Warrants | Giver grants warrants over its own shares to receiver | warrant issuer → holder |
| `T6` | Prepayment | Giver pays receiver in advance of hardware or service delivery | payer → supplier |
| `T7` | Chip-backed lending | Debt secured by AI chips, often via an SPV, where giver is the lender (pure residual-value/lease support without lending is `T3`) | lender → borrower |
| `T8` | Sale-leaseback | Giver acquires an asset and leases it back to receiver | buyer-lessor → seller-tenant |
| `P1` | Hardware purchase or lease | Receiver supplies hardware (chips, racks, systems) to giver, who pays or commits to pay | buyer → supplier |
| `P2` | Cloud or compute capacity purchase | Receiver supplies cloud/compute capacity as a service; giver pays or commits to pay | buyer → supplier |
| `P3` | Hosting or colocation lease | Receiver supplies powered data-center shell/hosting capacity; giver pays or commits to pay | tenant → host |

For `P1`, `P2`, and `P3`, the giver is the party paying cash and the receiver is the supplier/host—keeping `giver → receiver` consistent across every flow type.

## 3. Funds Class Mapping

Every tie carries `funds_class` derived deterministically from `flow_type` and enforced by `tools/verify.py`:

| `funds_class` | Flow types | Role in Circular Rule (`rules/circular.md`) |
|---|---|---|
| `core` | `T1`, `T2`, `T6`, `T7` | Direct funding/notes; qualifies as funding in both `:strict` and `:broad` tiers |
| `contingent` | `T3`, `T5`, `T1r` | Contingent or non-cash-at-signing support; qualifies as funding in `:broad` tier only |
| `purchase` | `P1`, `P2`, `P3` | Purchase/hosting leg (`P1` qualifies for `:strict` and `:broad`; `P2` and `P3` qualify for `:broad`) |
| `other` | `T4`, `T8` | Recorded on the graph for visibility; excluded from circular detection |

## 4. One Tie, One Row

- Multiple sources describing the same tie attach as multiple `evidence.csv` rows referencing one `tie_id`.
- A multi-instrument deal (e.g., an equity stake plus a lease backstop) is split into separate rows by `flow_type`, linked by a shared `overlap_group`.
- Material changes over time never overwrite prior figures: append a new `amounts.csv` row (marking the old one `superseded` with `superseded_by`) and an `events.csv` row.
- Ended ties remain in the table with `status=ended`.

## 5. Minimum Requirements for Entry

Per `data/schema.md` and `CONTRIBUTING.md`: both endpoints exist in `data/entities.csv`; valid `flow_type`, `funds_class`, and `status`; at least one `evidence.csv` row citing a manifest-verified raw path and SHA-256; all three dates (`published`, `as_of`, `recorded`); and truthful `source_class` and `verified` flags.
