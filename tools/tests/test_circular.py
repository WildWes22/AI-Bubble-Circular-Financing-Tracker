#!/usr/bin/env python3
"""Unit tests for tools/circular.py: 2-hop pairs, 3-hop chains, :unverified, P3, and parent rollup."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import circular  # noqa: E402


def tie(tid, giver, receiver, flow_type, funds_class, status="signed", verified="true"):
    return {
        "tie_id": tid,
        "giver_id": giver,
        "receiver_id": receiver,
        "flow_type": flow_type,
        "funds_class": funds_class,
        "status": status,
        "verified": verified,
        "circular_pair_id": "",
    }


class TestCircularPairsAndChains(unittest.TestCase):
    def test_strict_broad_p3_and_unverified_pairs(self):
        rows = [
            tie("T0001", "a", "b", "T1", "core"),
            tie("T0002", "b", "a", "P1", "purchase"),
            tie("T0003", "c", "d", "T5", "contingent"),
            tie("T0004", "d", "c", "P3", "purchase"),
            tie("T0005", "e", "f", "T1", "core"),
            tie("T0006", "f", "e", "P1", "purchase", verified="false"),
        ]
        labels, found = circular.compute(rows)
        by_pair = {pair: strength for pair, strength, _ in found}
        self.assertEqual(by_pair[("a", "b")], "strict")
        self.assertEqual(by_pair[("c", "d")], "broad")
        self.assertEqual(by_pair[("e", "f")], "unverified")
        self.assertEqual(labels["T0004"], "CP-c-d:broad")
        self.assertEqual(labels["T0006"], "CP-e-f:unverified")

    def test_three_hop_chains_require_fund_and_buy(self):
        rows = [
            tie("T0001", "a", "b", "T2", "core"),
            tie("T0002", "b", "c", "P1", "purchase"),
            tie("T0003", "c", "a", "P1", "purchase"),
            # Pure trade circle (no funding leg) must not be detected.
            tie("T0004", "x", "y", "P1", "purchase"),
            tie("T0005", "y", "z", "P2", "purchase"),
            tie("T0006", "z", "x", "P3", "purchase"),
        ]
        chains = circular.compute_chains(rows)
        self.assertEqual(len(chains), 1)
        parties, strength, ties = chains[0]
        self.assertEqual(parties, ("a", "b", "c"))
        self.assertEqual(strength, "strict")
        self.assertEqual(ties, ["T0001", "T0002", "T0003"])
        self.assertEqual(circular.chain_label(parties, strength), "CC-a-b-c:strict")

    def test_parent_rollup_closes_pair_and_ignores_self_ties(self):
        entities = [
            {"entity_id": "parent", "parent_id": ""},
            {"entity_id": "sub", "parent_id": "parent"},
            {"entity_id": "other", "parent_id": ""},
        ]
        parents = circular.parents_of(entities)
        self.assertEqual(parents, {"sub": "parent"})
        rows = [
            tie("T0001", "parent", "other", "T1", "core"),
            tie("T0002", "other", "sub", "P1", "purchase"),
            tie("T0003", "parent", "sub", "T2", "core"),
            tie("T0004", "sub", "parent", "P1", "purchase"),
        ]
        labels, found = circular.compute(rows, parents)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0][0], ("other", "parent"))
        self.assertEqual(found[0][1], "strict")
        self.assertNotIn("T0003", labels)
        self.assertNotIn("T0004", labels)


if __name__ == "__main__":
    unittest.main(verbosity=2)
