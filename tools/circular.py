#!/usr/bin/env python3
"""Apply the circular financing rule (rules/circular.md) to a relationships table.

Usage:
  python3 tools/circular.py                 # print the pairs found in data/relationships.csv
  python3 tools/circular.py --write         # also write circular_pair_id into data/relationships.csv
  python3 tools/circular.py --check         # exit 1 if the stored column differs from the computed one
  python3 tools/circular.py --file F.csv    # run on another table (used by the known-case tests)
  python3 tools/circular.py --chains        # also print 3-hop circular chains (rules/circular.md 2.8)

Rule: A funds B and B buys from A.
Mechanics (rules/circular.md section 2):
  funding leg   = tie giver->receiver with funds_class 'core' (strict) or 'core'/'contingent' (broad)
  purchase leg  = tie receiver->giver with flow_type 'P1' (strict) or 'P1'/'P2'/'P3' (broad)
  status floor  = committed, signed, closed, drawn
  verification  = :strict and :broad require verified=true on at least one funding leg and at least one purchase leg
                  closing the pair; an active pair lacking verified=true on either side is labelled :unverified
  label         = CP-<a>-<b>:strict, CP-<a>-<b>:broad or CP-<a>-<b>:unverified, a<b by entity_id
Chains (rules/circular.md 2.8): three distinct parties whose money legs close a cycle A->B->C->A, each leg a
  funding leg (giver funds receiver) or a purchase leg (giver buys from receiver), at least one of each, every leg
  at the status floor; :strict or :broad when a verified=true cycle closes under those sets, :unverified when the
  cycle closes only through at least one verified=false leg. Label CC-<a>-<b>-<c>:strict|broad|unverified, parties in
  alphabetical order. Computed and printed, never stored in a column; never added to the pair counts.
Standard library only. --write is the only mode that changes a file.
"""
import argparse
import csv
import os
import sys

ACTIVE = {"committed", "signed", "closed", "drawn"}
FUND_STRICT = {"core"}
FUND_BROAD = {"core", "contingent"}
BUY_STRICT = {"P1"}
BUY_BROAD = {"P1", "P2", "P3"}  # P3 hosting or colocation lease: broad only


def load(path):
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    with open(path, newline="", encoding="utf-8") as f:
        header = next(csv.reader(f))
    return header, rows


def parents_of(entities):
    """{entity_id: top-level parent} from data/entities.csv's parent_id column, where set. An entity
    without a parent maps to itself; a loop stops at the first repeat (tools/verify.py rejects loops)."""
    direct = {}
    for r in entities or []:
        p = (r.get("parent_id") or "").strip()
        if p:
            direct[r["entity_id"]] = p
    top = {}
    for e in direct:
        seen, cur = [e], direct[e]
        while cur in direct and cur not in seen:
            seen.append(cur)
            cur = direct[cur]
        top[e] = cur
    return top


def load_entities(path):
    if not os.path.isfile(path):
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def party(r, side, parents):
    """The party a tie's giver or receiver counts as: its top-level parent where entities.csv states one."""
    e = r[side]
    return parents.get(e, e) if parents else e


def is_verified(r):
    """True unless the row explicitly carries verified='false' (synthetic unit-test dicts may omit the column)."""
    return str(r.get("verified", "true")).strip().lower() != "false"


def compute(rows, parents=None):
    """Return {tie_id: label} for every tie that forms a pair, plus the list of pairs. `parents` maps a
    subsidiary to the parent it is matched as; empty or None means every entity is its own party.
    :strict and :broad require verified=true on both legs; active pairs lacking verified=true on either side
    receive :unverified."""
    active = [r for r in rows if r["status"] in ACTIVE]
    parents = parents or {}

    def legs(fund_set, buy_set, verified_only=False):
        fund, buy = {}, {}
        for r in active:
            if verified_only and not is_verified(r):
                continue
            key = (party(r, "giver_id", parents), party(r, "receiver_id", parents))
            if key[0] == key[1]:
                continue  # a subsidiary and its parent are one party: no tie with itself
            if r["funds_class"] in fund_set and r["flow_type"] not in BUY_BROAD:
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

    all_broad = legs(FUND_BROAD, BUY_BROAD, verified_only=False)
    ver_broad = legs(FUND_BROAD, BUY_BROAD, verified_only=True)
    ver_strict = legs(FUND_STRICT, BUY_STRICT, verified_only=True)
    labels = {}
    found = []
    for pair, ties in all_broad.items():
        if pair in ver_strict:
            strength = "strict"
        elif pair in ver_broad:
            strength = "broad"
        else:
            strength = "unverified"
        label = f"CP-{pair[0]}-{pair[1]}:{strength}"
        found.append((pair, strength, sorted(ties)))
        for t in ties:
            labels[t] = label
    return labels, sorted(found)


def money_legs(rows, fund_set, buy_set, parents=None, verified_only=False):
    """Every active tie as a money edge giver->receiver: ('fund', tie) when it is a funding leg under fund_set,
    ('buy', tie) when it is a purchase leg under buy_set. Other ties are not edges. Parties are rolled up to
    their parent where `parents` says so. When verified_only is True, verified='false' rows are excluded."""
    edges = {}
    parents = parents or {}
    for r in rows:
        if r["status"] not in ACTIVE:
            continue
        if verified_only and not is_verified(r):
            continue
        key = (party(r, "giver_id", parents), party(r, "receiver_id", parents))
        if key[0] == key[1]:
            continue
        if r["funds_class"] in fund_set and r["flow_type"] not in BUY_BROAD:
            edges.setdefault(key, []).append(("fund", r["tie_id"]))
        elif r["funds_class"] == "purchase" and r["flow_type"] in buy_set:
            edges.setdefault(key, []).append(("buy", r["tie_id"]))
    return edges


def compute_chains(rows, parents=None):
    """Return the list of (parties, strength, ties) for every circular chain of length 3 (rules/circular.md 2.8).

    A chain is three distinct parties a, b, c with money edges a->b, b->c, c->a, at least one a funding leg and at
    least one a purchase leg. Strength is strict when a verified=true cycle closes under the strict sets, broad when
    a verified=true cycle closes under the broad sets, and unverified when the cycle closes only through at least
    one verified=false leg. Parties are reported in alphabetical order of entity_id; the cycle's direction is kept
    in `ties` order (the legs listed from the alphabetically first party round the cycle)."""

    def cycles(edges):
        """{sorted parties: ordered list of tie ids} over every directed 3-cycle; a triple closed in both
        directions keeps the legs of both, each cycle listed from the alphabetically first party round."""
        found = {}
        for (a, b), ab in edges.items():
            for (b2, c), bc in edges.items():
                if b2 != b or c in (a, b):
                    continue
                ca = edges.get((c, a))
                if not ca:
                    continue
                kinds = {k for k, _ in ab + bc + ca}
                if kinds != {"fund", "buy"}:
                    continue
                parties = tuple(sorted((a, b, c)))
                order = [a, b, c]
                i = order.index(parties[0])
                cyc = order[i:] + order[:i]
                legs = found.setdefault(parties, [])
                for x, y in zip(cyc, cyc[1:] + cyc[:1]):
                    for _, t in edges[(x, y)]:
                        if t not in legs:
                            legs.append(t)
        return found

    all_broad = cycles(money_legs(rows, FUND_BROAD, BUY_BROAD, parents, verified_only=False))
    ver_broad = cycles(money_legs(rows, FUND_BROAD, BUY_BROAD, parents, verified_only=True))
    ver_strict = cycles(money_legs(rows, FUND_STRICT, BUY_STRICT, parents, verified_only=True))
    out = []
    for parties, ties in all_broad.items():
        if parties in ver_strict:
            strength = "strict"
        elif parties in ver_broad:
            strength = "broad"
        else:
            strength = "unverified"
        out.append((parties, strength, ties))
    return sorted(out)


def chain_label(parties, strength):
    return f"CC-{parties[0]}-{parties[1]}-{parties[2]}:{strength}"


def main():
    ap = argparse.ArgumentParser()
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap.add_argument("--file", default=os.path.join(root, "data", "relationships.csv"))
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--chains", action="store_true", help="also print the circular chains (2.8)")
    ap.add_argument("--entities", default=None,
                    help="entities table whose parent_id column rolls subsidiaries up to their parent; "
                         "default data/entities.csv beside data/relationships.csv, none for another --file")
    args = ap.parse_args()

    header, rows = load(args.file)
    entities_path = args.entities
    if entities_path is None and os.path.abspath(args.file) == os.path.abspath(os.path.join(root, "data", "relationships.csv")):
        entities_path = os.path.join(root, "data", "entities.csv")
    parents = parents_of(load_entities(entities_path)) if entities_path else {}
    labels, found = compute(rows, parents)

    for pair, strength, ties in found:
        print(f"{pair[0]} <-> {pair[1]}: {strength}  ties {', '.join(ties)}")
    if not found:
        print("no circular pairs")
    if args.chains:
        chains = compute_chains(rows, parents)
        for parties, strength, ties in chains:
            print(f"{chain_label(parties, strength)}  ties {', '.join(ties)}")
        if not chains:
            print("no circular chains")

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
            w = csv.DictWriter(f, fieldnames=header, lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
        print(f"wrote {args.file}")


if __name__ == "__main__":
    main()
