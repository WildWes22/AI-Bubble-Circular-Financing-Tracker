#!/usr/bin/env python3
"""Deterministic half of CONTRIBUTING.md item 8 and QC check 16: when a pull request changes a registered set,
its description must state the whole resulting set, every element verbatim.

Usage:
  python3 tools/check_description.py --base <sha> --body-file <file>      # as CI runs it on a pull request
  python3 tools/check_description.py --base origin/main --body-file pr.md  # by hand
  python3 tools/check_description.py --list                                # print the registered sets on HEAD

What it does: for each registered set (below), read its value from the base commit and from the working tree.
If the two differ, every element of the new value must be stated whole in the description (in backticks, as a
list item, or as a word; a substring of a longer element does not count, see tokens()); each missing element is
printed and the exit status is 1. Sets that did not change are not required in the body.
Dict-valued sets are checked by their keys. The "what each element is for" half of item 8 is prose and is the
reviewer's (QC check 16).

Registry: file -> {set name: how to read it}. Python constants are read from the source with `ast`, never by
importing the module; the workflow's crons are read with the YAML parser. Add a line here when a new set is
created (that is itself a change to this file's registry, which this script does not check: the reviewer does).
Standard library plus PyYAML (already used by the repository's checks). Writes nothing.
"""
import argparse
import ast
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (file, set name, kind): kind "const" reads a top-level assignment NAME = <literal> with ast; "crons" reads
# on.schedule[*].cron from a workflow file.
REGISTRY = [
    (".github/workflows/collect.yml", "collect.yml crons", "crons"),
    (".github/workflows/press.yml", "press.yml crons", "crons"),
    (".github/workflows/holders.yml", "holders.yml crons", "crons"),
    ("tools/fetch_holders.py", "HOLDER_FORMS", "const"),
    ("tools/collect.py", "FORMS", "const"),
    ("tools/collect.py", "SKIP_EXACT", "const"),
    ("tools/collect.py", "SKIP_EXT", "const"),
    ("tools/collect.py", "KNOWN_EXT", "const"),
    ("tools/holdings.py", "KINDS", "const"),
    ("tools/holdings.py", "ALIASES", "const"),
    ("tools/holdings.py", "EXCLUDE", "const"),
    ("tools/holdings.py", "PREFERRED_MARKS", "const"),
    ("tools/check.py", "ENUMS", "const"),
    ("tools/check.py", "FUNDS_CLASS_OF", "const"),
    ("tools/circular.py", "ACTIVE", "const"),
]


def read_const(source, name):
    """Value of the top-level assignment `name = <literal>` in Python source, or None if absent."""
    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            try:
                return ast.literal_eval(node.value)
            except ValueError:
                return None
    return None


def read_crons(source):
    import yaml
    doc = yaml.safe_load(source)
    on = doc.get("on") if doc.get("on") is not None else doc.get(True)
    sched = (on or {}).get("schedule") or []
    return [s["cron"] for s in sched if "cron" in s]


def elements(value):
    """The strings a description must contain for a set value. Dicts: keys. ENUMS-style dict of sets: the
    union of the inner values (the keys are column names, not set members)."""
    if value is None:
        return []
    if isinstance(value, dict):
        out = []
        for k, v in value.items():
            if isinstance(v, (set, frozenset, list, tuple)):
                out.extend(str(x) for x in v)
            else:
                out.append(k if isinstance(k, str) else " ".join(map(str, k)))
        return sorted(set(out))
    return sorted(str(x) for x in value)


def file_at(ref, path):
    try:
        return subprocess.run(["git", "show", f"{ref}:{path}"], cwd=ROOT, capture_output=True, text=True,
                              check=True).stdout
    except subprocess.CalledProcessError:
        return None


def file_now(path):
    p = os.path.join(ROOT, path)
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        return f.read()


def read_set(source, name, kind):
    if source is None:
        return None
    return read_crons(source) if kind == "crons" else read_const(source, name)


QUOTES = "\"'\u201c\u201d\u2018\u2019`"


def norm(text):
    return " ".join(text.split())


def tokens(body):
    """The whole elements a description states. An element counts as stated only when it appears whole: as a
    backticked span, or as a run of whole words inside an item between commas, semicolons, newlines, parentheses
    or the word "and" (so "Added SCHEDULE 13D" states `SCHEDULE 13D`). Substrings of a word never count: `S-1MEF` does not state `S-1`, `10-K/A` does not state
    `10-K`. Whitespace inside an element is normalised on both sides, so `30  21 * * 1-5` states `30 21 * * 1-5`."""
    import re
    out = set()
    for span in re.findall(r"`([^`]+)`", body):
        out.add(norm(span))
    plain = re.sub(r"`[^`]+`", " , ", body)
    for item in re.split(r"[,;\n()\[\]]| and ", plain):
        item = norm(item).strip(QUOTES + " .:").strip()
        if item:
            words = [w.strip(QUOTES + ".:;,") for w in item.split(" ")]
            words = [w for w in words if w]
            # every contiguous span of whole words: "Added SCHEDULE 13D" states "SCHEDULE 13D" and "13D", never "13"
            for i in range(len(words)):
                for j in range(i + 1, len(words) + 1):
                    out.add(" ".join(words[i:j]))
    return out


def stated(element, toks):
    return norm(element) in toks


def check(base, body):
    """Return a list of (file, set name, missing elements) for changed sets whose elements are not all stated
    whole in body (see tokens())."""
    toks = tokens(body)
    problems = []
    for path, name, kind in REGISTRY:
        before = read_set(file_at(base, path), name, kind)
        after = read_set(file_now(path), name, kind)
        if after is None or elements(before) == elements(after):
            continue
        missing = [e for e in elements(after) if not stated(e, toks)]
        if missing:
            problems.append((path, name, missing))
    return problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", help="base commit or ref to compare the sets against")
    ap.add_argument("--body-file", help="file holding the pull request description")
    ap.add_argument("--list", action="store_true", help="print the registered sets as read from the working tree")
    args = ap.parse_args()
    if args.list:
        for path, name, kind in REGISTRY:
            val = read_set(file_now(path), name, kind)
            print(f"{path} :: {name}: {len(elements(val))} element(s)")
        return 0
    if not args.base or not args.body_file:
        ap.error("--base and --body-file are required (or --list)")
    with open(args.body_file, encoding="utf-8", errors="replace") as f:
        body = f.read()
    problems = check(args.base, body)
    if not problems:
        print("check_description: every changed set is stated in full in the description")
        return 0
    for path, name, missing in problems:
        print(f"{path} :: {name} changed, and the description does not state these {len(missing)} element(s): "
              + ", ".join(repr(m) for m in missing))
    print("check_description: FAIL (CONTRIBUTING.md item 8: state the whole resulting set)")
    return 1


if __name__ == "__main__":
    sys.exit(main())
