#!/usr/bin/env python3
"""Apply the circular rule (rules/circular.md) to a relationships table.

Usage:
  python3 tools/circular.py                 # print the pairs found in data/relationships.csv
  python3 tools/circular.py --write         # also write circular_pair_id into data/relationships.csv
  python3 tools/circular.py --check         # exit 1 if the stored column differs from the computed one
  python3 tools/circular.py --file F.csv    # run on another table (used by the known-case tests)

The rule: A funds B and B buys from A.
Mechanics (rules/circular.md section 2):
  funding leg   = tie giver->receiver with funds_class 'core' (strict) or 'core'/'o1_open' (broad)
  purchase leg  = tie receiver->giver with flow_type 'P1' (strict) or 'P1'/'P2' (broad)
  status floor  = committed, signed, closed, drawn
  label         = CP-<a>-<b>:strict or CP-<a>-<b>:broad, a<b by entity_id, on every tie forming the pair
Standard library only. --write is the only mode that changes a file.
"""
import argparse
import csv
import os
import sys

ACTIVE = {"committed", "signed", "closed", "drawn"}
FUND_STRICT = {"core"}
FUND_BROAD = {"core", "o1_open"}
BUY_STRICT = {"P1"}
BUY_BROAD = {"P1", "P2"}


def load(path):
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    with open(path, newline="", encoding="utf-8") as f:
        header = next(csv.reader(f))
    return header, rows


def compute(rows):
    """Return {tie_id: label} for every tie that forms a pair, plus the list of pairs."""
    active = [r for r in rows if r["status"] in ACTIVE]

    def legs(fund_set, buy_set):
        fund, buy = {}, {}
        for r in active:
            key = (r["giver_id"], r["receiver_id"])
            if r["funds_class"] in fund_set and r["flow_type"] not in ("P1", "P2"):
                fund.setdefault(key, []).append(r["tie_id"])
            if r["funds_class"] == "purchase" and r["flow_type"] in buy_set:
                buy.setdefault(key, []).append(r["tie_id"])
        pairs = {}
        for (a, b), f_ties in fund.items():
            b_ties = buy.get((b, a))
            if b_ties:
                pair = tuple(sorted((a, b)))
                pairs.setdefault(pair, set()).update(f_ties + b_ties)
        return pairs

    broad = legs(FUND_BROAD, BUY_BROAD)
    strict = legs(FUND_STRICT, BUY_STRICT)
    labels = {}
    found = []
    for pair, ties in broad.items():
        strength = "strict" if pair in strict else "broad"
        label = f"CP-{pair[0]}-{pair[1]}:{strength}"
        found.append((pair, strength, sorted(ties)))
        for t in ties:
            labels[t] = label
    return labels, sorted(found)


def main():
    ap = argparse.ArgumentParser()
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap.add_argument("--file", default=os.path.join(root, "data", "relationships.csv"))
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    header, rows = load(args.file)
    labels, found = compute(rows)

    for pair, strength, ties in found:
        print(f"{pair[0]} <-> {pair[1]}: {strength}  ties {', '.join(ties)}")
    if not found:
        print("no circular pairs")

    if args.check:
        bad = [(r["tie_id"], r["circular_pair_id"], labels.get(r["tie_id"], ""))
               for r in rows if r["circular_pair_id"] != labels.get(r["tie_id"], "")]
        if bad:
            for t, stored, computed in bad:
                print(f"MISMATCH {t}: stored '{stored}', computed '{computed}'")
            sys.exit(1)
        print("circular_pair_id matches the rule")

    if args.write:
        for r in rows:
            r["circular_pair_id"] = labels.get(r["tie_id"], "")
        with open(args.file, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=header, lineterminator="\n")   # LF, like every file in the repo
            w.writeheader()
            w.writerows(rows)
        print(f"wrote {args.file}")


if __name__ == "__main__":
    main()
