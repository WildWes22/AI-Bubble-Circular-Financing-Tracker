# Circular Rule Known-Case Regression Fixture

Documents the 10 domain edge cases tested by `python3 rules/tests/run_known_cases.py` against `rules/tests/known_cases_fixture.csv`.

## Scope

This fixture is a **logic regression test** for `rules/circular.md` and `tools/circular.py`. It lives outside `data/` and is separate from the live SEC-verified dataset; it ensures changes to `tools/circular.py` never regress on core boundary conditions (strict vs. broad, active status floor, same-direction flows, non-reciprocal lending, and multi-customer concentration).

## Expected Cases (10/10)

| # | Pair | Expected Tier | Rule Boundary Tested |
|---|---|---|---|
| 1 | **Nscale ↔ NVIDIA** | `strict` | Direct funding (convertible notes `T2` + equity `T1`) paired with hardware purchase (`P1`); guarantee (`T3`) also joins under broad |
| 2 | **Cerebras ↔ OpenAI** | `None` | Same-direction double flow: OpenAI lends to Cerebras AND buys from Cerebras—money runs one way twice (not a reciprocal loop) |
| 3 | **Amazon ↔ Anthropic** | `broad` | Core funding (convertible notes `T2`) paired with cloud capacity purchase (`P2`, broad-only) |
| 4 | **Microsoft ↔ Nscale** | `None` | Purchase-only customer concentration (`P2`) with no reciprocal funding leg |
| 5 | **Anthropic ↔ Nscale** | `None` | Purchase-only customer concentration (`P2`) with no reciprocal funding leg |
| 6 | **OpenAI ↔ SoftBank** | `None` | Bank-funded investment with no reciprocal purchase from SoftBank |
| 7 | **NVIDIA ↔ OpenAI** | `strict` | Committed equity stake (`T1`) + lease guarantee (`T3`) paired with active hardware/compute leg (`P1`) |
| 8 | **CoreWeave ↔ NVIDIA** | `strict` | Equity placement (`T1`) paired with GPU purchase (`P1`); capacity buyback (`T4`) stays outside the circular rule |
| 9 | **Anthropic ↔ NVIDIA** | `None` | Both legs at `announced` status—below the `committed` status floor |
| 10 | **Meta ↔ NVIDIA** | `None` | Purchase leg is non-binding intent only—below the `committed` status floor |
