#!/usr/bin/env python3
"""Known-case regression test for rules/circular.md and tools/circular.py.

Runs tools/circular.py on rules/tests/known_cases_fixture.csv and compares the
detected circular pairs against the 10 expected domain boundary cases below.
Exit 0 when every expectation holds.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import circular  # noqa: E402

# (a, b) -> expected strength, or None when the rule should find no pair.
EXPECTED = {
    ("nscale", "nvidia"): "strict",        # NVIDIA funds Nscale (notes, equity); Nscale buys NVIDIA chips (P1)
    ("cerebras", "openai"): None,          # OpenAI lends to Cerebras AND buys from Cerebras: money one way twice
    ("amazon", "anthropic"): "broad",      # Core notes drawn; purchase leg is cloud capacity (P2 -> broad)
    ("microsoft", "nscale"): None,         # Customer concentration only; no reciprocal funding leg
    ("anthropic", "nscale"): None,         # Customer concentration only; no reciprocal funding leg
    ("openai", "softbank"): None,          # SoftBank funds OpenAI; nobody buys from SoftBank
    ("nvidia", "openai"): "strict",        # Committed stake + guarantee; active P1 leg
    ("coreweave", "nvidia"): "strict",     # Equity placement + GPU purchase (T4 capacity buyback excluded)
    ("anthropic", "nvidia"): None,         # Both legs at announced status, below committed floor
    ("meta", "nvidia"): None,              # Purchase leg is intent only, below committed floor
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
    print(f"{len(EXPECTED) - failures}/{len(EXPECTED)} expectations hold; {len(extra)} unexpected")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
