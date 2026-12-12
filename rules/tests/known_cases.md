# Circular Rule Known-Case Regression Fixture

Documents the 21 domain edge cases (`15` pair cases and `6` three-hop chain cases) tested by `python3 rules/tests/run_known_cases.py` against `rules/tests/known_cases_fixture.csv`.

## Scope

This fixture is a **logic regression test** for `rules/circular.md` and `tools/circular.py`. It lives outside `data/` and is separate from the live SEC-verified dataset; it ensures changes to `tools/circular.py` never regress on core boundary conditions (strict vs. broad vs. unverified, active status floor, `P3` hosting leases, same-direction flows, non-reciprocal lending, customer concentration, and 3-hop cycles).

## Pair Expectations (15/15)

*Hypothetical fixture scenarios testing rule boundaries only; real company names appear here as illustrative test cases and expected tiers intentionally differ from the live `data/` snapshot.*

| # | Pair | Expected Tier | Rule Boundary Tested |
|---|---|---|---|
| 1 | **Nscale ↔ NVIDIA** | `strict` | Direct funding (convertible notes `T2` + equity `T1`) paired with hardware purchase (`P1`) |
| 2 | **Cerebras ↔ OpenAI** | `None` | Same-direction double flow: OpenAI lends to Cerebras AND buys from Cerebras—money runs one way twice |
| 3 | **Amazon ↔ Anthropic** | `broad` | Core funding (`T2`) paired with cloud capacity purchase (`P2`, broad-only) |
| 4 | **Microsoft ↔ Nscale** | `None` | Purchase-only customer concentration (`P2`) with no reciprocal funding leg |
| 5 | **Anthropic ↔ Nscale** | `None` | Purchase-only customer concentration (`P2`) with no reciprocal funding leg |
| 6 | **OpenAI ↔ SoftBank** | `None` | Bank-funded investment with no reciprocal purchase from SoftBank |
| 7 | **NVIDIA ↔ OpenAI** | `strict` | Committed equity stake (`T1`) + guarantee (`T3`) paired with active hardware leg (`P1`) |
| 8 | **CoreWeave ↔ NVIDIA** | `strict` | Equity placement (`T1`) paired with GPU purchase (`P1`); capacity buyback (`T4`) stays outside circular rule |
| 9 | **Anthropic ↔ NVIDIA** | `None` | Both legs at `announced` status—below the `committed` floor |
| 10 | **Meta ↔ NVIDIA** | `None` | Purchase leg is non-binding intent only—below the `committed` floor |
| 11 | **Applied Digital ↔ CoreWeave** | `broad` | Warrants (`T5`, contingent) + hosting/colocation lease (`P3`): broad, never strict |
| 12 | **two-a ↔ two-b** | `strict` | Pairs embedded inside a 3-hop chain still count as pairs |
| 13 | **two-b ↔ two-c** | `broad` | Broad pair embedded inside a 3-hop chain |
| 14 | **unv-a ↔ unv-b** | `unverified` | Verified funding leg + `verified=false` company-release purchase leg closes as `:unverified` |
| 15 | **unv-f ↔ unv-g** | `unverified` | Both closing legs `verified=false` closes as `:unverified` |

## Three-Hop Chain Expectations (6/6)

| # | Chain | Expected Tier | Rule Boundary Tested |
|---|---|---|---|
| 16 | **chain-a — chain-b — chain-c** | `strict` | Verified 3-cycle `A → B → C → A` with `core` funding and `P1` purchase |
| 17 | **open-a — open-b — open-c** | `None` | Open 3-party path that does not close back to `A` |
| 18 | **floor-a — floor-b — floor-c** | `None` | One leg at `announced` status—below active status floor |
| 19 | **two-a — two-b — two-c** | `broad` | 3-cycle closing through a warrant leg (`T5`); reported alongside its constituent pairs |
| 20 | **trade-a — trade-b — trade-c** | `None` | Three purchase legs with zero funding legs (trade circle, not circular financing) |
| 21 | **unv-c — unv-d — unv-e** | `unverified` | 3-cycle closing solely through a `verified=false` leg |
