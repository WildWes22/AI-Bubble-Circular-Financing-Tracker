# Rule: Circular Financing Classification

Defines the deterministic rule computed by `tools/circular.py` and verified by `tools/check.py` and `rules/tests/run_known_cases.py`.

## 1. Core Definition

**Where Party A funds Party B and Party B buys from Party A, the pair `(A, B)` is labeled circular.**

Formally, a pair of entities `(A, B)` is circular when `data/relationships.csv` simultaneously holds at least one active tie where A funds B and at least one active tie where B purchases hardware or compute capacity from A.

## 2. Classification Mechanics

### 2.1 Ties Counting as "A funds B"

A tie from A to B with `funds_class` of:

- `core` (`T1` equity stake, `T2` loan/note purchase, `T6` prepayment, `T7` chip-backed lending): counts in both strict and broad tiers.
- `o1_open` (`T3` guarantee/backstop, `T5` warrants, `T1r` reverse equity): contingent or non-cash-at-signing support; counts in the **broad** tier only.

### 2.2 Ties Counting as "B buys from A"

A tie from B to A with `funds_class=purchase`:

- `P1` hardware purchase or lease: counts in both **strict** and **broad** tiers.
- `P2` cloud or compute capacity purchase: counts in the **broad** tier only.

`T4` (capacity buyback, where A buys B's capacity) does not count as B buying from A—money flows in the same direction twice.

### 2.3 Active Status Floor

Both legs must have `status` at or above `committed`: one of `committed`, `signed`, `closed`, or `drawn`. Ties in `talks`, `mou`, or `announced` do not form a circular pair. If a leg transitions to `ended`, it no longer forms an active pair, while historical rows remain in the table.

### 2.4 Two Strengths, Strict First

`tools/circular.py` evaluates circularity at two explicit tiers:

| `circular_pair_id` suffix | Funding leg | Purchase leg |
|---|---|---|
| `:strict` | `core` only | `P1` only |
| `:broad` | `core` or `o1_open` | `P1` or `P2` |

Every `:strict` pair is also broad; when both tiers apply, the `:strict` label is assigned. Reports and visualizations list both counts side by side—**strict first, broad beside it**—keeping contingent guarantee exposure distinct from direct cash-for-hardware loops.

### 2.5 Script-Computed Only

`tools/circular.py` reads `data/relationships.csv`, identifies every qualifying `(A, B)` pair, and writes `circular_pair_id` as `CP-<A>-<B>:<strict|broad>` (with `<A>` and `<B>` sorted alphabetically by `entity_id`) on every active participating tie. `tools/check.py` recomputes the rule on every run and fails if any row differs.

### 2.6 Financing Through an Intermediary

When A's funding or credit support reaches B through an SPV or lessor recorded in `intermediary_ids` (e.g., a backstop of an SPV leasing racks to B), the tie runs from A to B with the intermediary recorded; the circular pair is still `(A, B)`.

### 2.7 Non-Circular Cases

- **Three-party chain:** A funds B and B buys from C (even if all three are tracked) is not a pair.
- **Bank-funded equity without reciprocal purchases:** A borrows from banks to invest in B, and B does not buy from A—not circular.
- **Same-direction flows:** A funds B and A also buys B's capacity (`T4`), or A lends to B and A buys from B—money runs one way twice; not circular.
