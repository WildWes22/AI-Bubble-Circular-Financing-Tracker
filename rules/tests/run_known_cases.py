#!/usr/bin/env python3
"""Known-case regression test for rules/circular.md and tools/circular.py.

Runs tools/circular.py on rules/tests/known_cases_fixture.csv and compares the
detected circular pairs and 3-hop circular chains against 21 expected boundary
cases (15 pairs + 6 chains). Exit 0 when every expectation holds.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import circular  # noqa: E402

# (a, b) -> expected strength, or None when the rule should find no pair.
EXPECTED = {
    ("nscale", "nvidia"): "strict",             # Core notes/equity + hardware purchase (P1)
    ("cerebras", "openai"): None,               # Same-direction double flow: money runs one way twice
    ("amazon", "anthropic"): "broad",           # Core notes drawn + cloud capacity purchase (P2 -> broad)
    ("microsoft", "nscale"): None,              # Customer concentration only; no reciprocal funding leg
    ("anthropic", "nscale"): None,              # Customer concentration only; no reciprocal funding leg
    ("openai", "softbank"): None,               # Investment with no reciprocal purchase
    ("nvidia", "openai"): "strict",             # Committed equity + guarantee + active P1 leg
    ("coreweave", "nvidia"): "strict",          # Equity placement + GPU purchase (T4 buyback excluded)
    ("anthropic", "nvidia"): None,              # Both legs at announced status, below committed floor
    ("meta", "nvidia"): None,                   # Purchase leg is non-binding intent only
    ("applied-digital", "coreweave"): "broad",  # Warrants (T5) + hosting lease (P3): broad, never strict
    ("two-a", "two-b"): "strict",               # Constituent strict pair inside a 3-hop chain
    ("two-b", "two-c"): "broad",                # Constituent broad pair inside a 3-hop chain
    ("unv-a", "unv-b"): "unverified",           # Verified funding + unverified purchase leg -> :unverified
    ("unv-f", "unv-g"): "unverified",           # Both legs verified=false -> :unverified
}

# Circular chains (rules/circular.md 2.8): parties in alphabetical order -> strength, or None.
EXPECTED_CHAINS = {
    ("chain-a", "chain-b", "chain-c"): "strict",  # Verified 3-cycle with core funding and P1 purchase
    ("open-a", "open-b", "open-c"): None,         # Path does not close back to start
    ("floor-a", "floor-b", "floor-c"): None,      # One leg below committed status floor
    ("two-a", "two-b", "two-c"): "broad",         # 3-cycle closing through a warrant leg
    ("trade-a", "trade-b", "trade-c"): None,      # Three purchases and zero funding legs (trade circle)
    ("unv-c", "unv-d", "unv-e"): "unverified",    # 3-cycle closing through a verified=false leg
}


def main():
    _, rows = circular.load(os.path.join(HERE, "known_cases_fixture.csv"))
    _, found = circular.compute(rows)
    got = {pair: strength for pair, strength, _ in found}
    failures = 0
    for pair, want in sorted(EXPECTED.items()):
        have = got.get(pair)
        ok = have == want
        failures += 0 if ok else 1
        print(f"{'PASS' if ok else 'FAIL'}  {pair[0]} <-> {pair[1]}: expected {want}, got {have}")
    extra = set(got) - set(EXPECTED)
    for pair in sorted(extra):
        failures += 1
        print(f"FAIL  unexpected pair {pair[0]} <-> {pair[1]}: {got[pair]}")
    chains = {parties: strength for parties, strength, _ in circular.compute_chains(rows)}
    for parties, want in sorted(EXPECTED_CHAINS.items()):
        have = chains.get(parties)
        ok = have == want
        failures += 0 if ok else 1
        print(f"{'PASS' if ok else 'FAIL'}  chain {'-'.join(parties)}: expected {want}, got {have}")
    extra_chains = set(chains) - set(EXPECTED_CHAINS)
    for parties in sorted(extra_chains):
        failures += 1
        print(f"FAIL  unexpected chain {'-'.join(parties)}: {chains[parties]}")
    n = len(EXPECTED) + len(EXPECTED_CHAINS)
    print(f"{n - failures}/{n} expectations hold; {len(extra) + len(extra_chains)} unexpected")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
