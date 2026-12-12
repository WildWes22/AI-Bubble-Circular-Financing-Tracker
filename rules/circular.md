# Rule: Circular Financing Classification

Defines the deterministic rule computed by `tools/circular.py` and verified by `tools/verify.py` and `rules/tests/run_known_cases.py`.

## 1. Core Definition

**Where Party A funds Party B and Party B buys from Party A, the pair `(A, B)` is labeled circular.**

Formally, a pair of entities `(A, B)` is circular when `data/relationships.csv` simultaneously holds at least one active tie where A funds B and at least one active tie where B purchases hardware, compute capacity, or data-center hosting from A.

## 2. Classification Mechanics

### 2.1 Ties Counting as "A funds B"

A tie from A to B with `funds_class` of:

- `core` (`T1` equity stake, `T2` loan/note purchase, `T6` prepayment, `T7` chip-backed lending): counts in both strict and broad tiers.
- `contingent` (`T3` guarantee/backstop, `T5` warrants, `T1r` reverse equity): contingent or non-cash-at-signing support; counts in the **broad** tier only.

### 2.2 Ties Counting as "B buys from A"

A tie from B to A with `funds_class=purchase`:

- `P1` hardware purchase or lease: counts in both **strict** and **broad** tiers.
- `P2` cloud or compute capacity purchase: counts in the **broad** tier only.
- `P3` hosting or colocation lease: counts in the **broad** tier only.

`T4` (capacity buyback, where A buys B's capacity) does not count as B buying from A—money flows in the same direction twice.

### 2.3 Active Status Floor

Both legs must have `status` at or above `committed`: one of `committed`, `signed`, `closed`, or `drawn`. Ties in `talks`, `mou`, or `announced` do not form a circular pair. If a leg transitions to `ended`, it no longer forms an active pair, while historical rows remain in the table.

### 2.4 Three Tiers, Verified Strict Leading

`tools/circular.py` evaluates circularity across three explicit tiers:

| `circular_pair_id` suffix | Funding leg | Purchase leg | Verification requirement |
|---|---|---|---|
| `:strict` | `core` only | `P1` only | `verified=true` on at least one closing leg on each side |
| `:broad` | `core` or `contingent` | `P1`, `P2`, or `P3` | `verified=true` on at least one closing leg on each side |
| `:unverified` | `core` or `contingent` | `P1`, `P2`, or `P3` | Active cycle closes solely through at least one `verified=false` leg |

Every verified `:strict` pair is also broad; when both apply, `:strict` is assigned. Active pairs lacking `verified=true` on either closing side receive `:unverified` and are counted separately from verified `:strict` and `:broad` headlines until primary filings confirm the unverified leg. Reports list counts side by side—**strict first, broad beside it**.

### 2.5 Script-Computed Only

`tools/circular.py` reads `data/relationships.csv` (rolling up any subsidiary whose `parent_id` is set in `data/entities.csv`), identifies every qualifying `(A, B)` pair, and writes `circular_pair_id` as `CP-<A>-<B>:<strict|broad|unverified>` (with `<A>` and `<B>` sorted alphabetically by `entity_id`) on every active participating tie. `tools/verify.py` recomputes the rule on every run and fails if any row differs.

### 2.6 Financing Through an Intermediary or Affiliate

When A's funding or credit support reaches B through an SPV or lessor recorded in `intermediary_ids` (e.g., a backstop of an SPV leasing racks to B), the tie runs from A to B with the intermediary recorded; the circular pair is still `(A, B)`. Where primary filings establish a subsidiary/parent relationship recorded in `entities.parent_id`, ties roll up to the top-level parent (intra-group ties between a parent and its own subsidiary are ignored).

### 2.7 Non-Circular Cases

- **Open three-party path:** A funds B and B buys from C without C closing back to A is not circular.
- **Bank-funded equity without reciprocal purchases:** A borrows from banks to invest in B, and B does not buy from A—not circular.
- **Same-direction flows:** A funds B and A also buys B's capacity (`T4`), or A lends to B and A buys from B—money runs one way twice; not circular.
- **Pure trade circle:** Three purchases `A → B → C → A` with zero funding legs—not circular financing.

### 2.8 Three-Hop Circular Chains (`CC-…`)

`tools/circular.py --chains` also detects directed 3-cycles across three distinct parties `A → B → C → A` where every leg is an active funding or purchase leg and the cycle contains at least one funding leg and at least one purchase leg. Chains are labeled `CC-<a>-<b>-<c>:<strict|broad|unverified>` (parties sorted alphabetically) using the same tier and verification rules as pairs, computed dynamically and reported alongside pairs—never added to pair counts.
