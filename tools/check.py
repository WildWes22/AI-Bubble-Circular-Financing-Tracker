#!/usr/bin/env python3
"""Deterministic schema, provenance, and integrity checker.

Every pull request must pass this before merge.
Validations: data/schema.md ("Rules Enforced by tools/check.py").

Usage:  python3 tools/check.py [--root <repo root>] [--manifest-only]
Exit 0 when clean; exit 1 with one line per failure otherwise.
Standard library only. Reads files; never writes or alters anything.

With --manifest-only (for lightweight public checkouts that omit archived
raw/ files), every evidence/holders raw_path and raw_sha256 is still verified
against raw/manifest.tsv, and any raw file present on disk is still hash- and
quote-verified; omitted raw files do not fail disk-existence checks.
"""
import argparse
import csv
import hashlib
import html
import os
import re
import sys

ID_PATTERNS = {
    "entities": ("entity_id", re.compile(r"^[a-z0-9][a-z0-9-]*$")),
    "relationships": ("tie_id", re.compile(r"^T\d{4}$")),
    "amounts": ("amount_id", re.compile(r"^A\d{4}$")),
    "evidence": ("evidence_id", re.compile(r"^E\d{4}$")),
    "events": ("event_id", re.compile(r"^V\d{5}$")),
    "pause_watch": ("claim_id", re.compile(r"^C\d{4}$")),
    "vehicles": ("vehicle_id", re.compile(r"^X\d{4}$")),
    "holders": ("holder_id", re.compile(r"^H\d{5}$")),
}

HEADERS = {
    "entities": "entity_id,name,kind,ticker,cik,tracked,list_membership,notes",
    "relationships": "tie_id,giver_id,receiver_id,intermediary_ids,flow_type,direction,bought,overlap_group,status,deal_verb,press_verb,signed_date,closed_date,first_recorded,last_primary_read,source_class,verified,funds_class,circular_pair_id,anthropic_coi,notes",
    "amounts": "amount_id,tie_id,label,currency,value,value_text,kind,as_of,status,superseded_by,is_computed,formula,inputs,cap_basis,current_covered,collateral_held,conditions,draw_period_end,shares,strike,price_source,price_as_of,fx_rate,fx_source,fx_as_of,notes",
    "evidence": "evidence_id,tie_id,amount_id,source_doc,accession_or_url,raw_path,raw_sha256,source_class,published,as_of,recorded,status,origin_group,quote,date_text,verified,notes",
    "events": "event_id,tie_id,amount_id,event_date,recorded_date,field_changed,old,new,evidence_id,note",
    "pause_watch": "claim_id,claim_text,stance,reported_by,origin_group,status,published,as_of,evidence_id,search_trail,affects",
    "vehicles": "vehicle_id,program_id,issuer_name,issuer_cik,finances_entity_id,tie_ids,kind,notes",
    "holders": "holder_id,vehicle_id,holder_name,holder_cik,form,accession,report_date,instrument,instrument_kind,par_text,value_text,pct_net_assets_text,coupon_text,maturity_text,identifier,raw_path,raw_sha256,source_class,published,as_of,recorded,status,superseded_by,quote,verified,notes",
}
# Headers also accepted while a column is being introduced (under two-pass reference grading, a schema header
# change is graded by main's reference checker, so the checker accepts the old header until the data carries the new one).
OPTIONAL_HEADERS = {
    "evidence": ("evidence_id,tie_id,amount_id,source_doc,accession_or_url,raw_path,raw_sha256,source_class,published,as_of,recorded,status,origin_group,quote,verified,notes",),
}

ENUMS = {
    ("entities", "kind"): {"public", "private", "spv", "lessor"},
    ("relationships", "flow_type"): {"T1", "T1r", "T2", "T3", "T4", "T5", "T6", "T7", "T8", "P1", "P2"},
    ("relationships", "status"): {"talks", "mou", "announced", "committed", "signed", "closed", "drawn",
                                  "paused_reported", "ended", "superseded", "contradicted", "unsupported", "unreconciled"},
    ("relationships", "source_class"): {"filing", "filing-derived", "company_release", "press"},
    ("relationships", "funds_class"): {"core", "o1_open", "purchase", "other"},
    ("amounts", "kind"): {"cap", "facility_available", "committed", "drawn_outstanding", "contract_value", "target_mou",
                          "placement_at_assumed_price", "cost", "mark", "notional_at_strike", "intrinsic",
                          "filer_fair_value", "escrow", "other"},
    ("amounts", "status"): {"current", "superseded", "ended", "contradicted", "unsupported", "unreconciled"},
    ("evidence", "source_class"): {"filing", "filing-derived", "company_release", "press"},
    ("evidence", "status"): {"verified", "corroborated", "single", "relay", "unconfirmed", "contradicted"},
    ("pause_watch", "stance"): {"pullback", "continues", "ended", "no_indication", "rejected"},
    ("pause_watch", "status"): {"verified", "corroborated", "single", "relay", "unconfirmed", "contradicted"},
    ("vehicles", "kind"): {"issuer", "fund", "topco", "venture"},
    ("holders", "instrument_kind"): {"loan", "note", "equity", "other"},
    ("holders", "source_class"): {"filing", "filing-derived"},
    ("holders", "status"): {"current", "superseded", "contradicted", "unreconciled"},
}

FUNDS_CLASS_OF = {"T1": "core", "T2": "core", "T6": "core", "T7": "core", "T3": "o1_open", "T5": "o1_open", "T1r": "o1_open",
                  "P1": "purchase", "P2": "purchase", "T4": "other", "T8": "other"}  # rules/ties.md section 3

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DATE_OR_UNKNOWN = {"evidence": ["published", "as_of"], "events": ["event_date"], "pause_watch": ["published", "as_of"],
                   "holders": ["published"]}
DATE_REQUIRED = {"evidence": ["recorded"], "events": ["recorded_date"], "relationships": ["first_recorded"],
                 "holders": ["report_date", "as_of", "recorded"]}
DATE_OPTIONAL = {"relationships": ["signed_date", "closed_date", "last_primary_read"],
                 "amounts": ["as_of", "draw_period_end", "price_as_of", "fx_as_of"]}
BOOLS = {"entities": ["tracked"], "relationships": ["verified", "anthropic_coi"], "amounts": ["is_computed"],
         "evidence": ["verified"], "holders": ["verified"]}


class Checker:
    def __init__(self, root, manifest_only=False):
        self.root = root
        self.manifest_only = manifest_only
        self.failures = []
        self.tables = {}

    def fail(self, msg):
        self.failures.append(msg)

    def path(self, *parts):
        return os.path.join(self.root, *parts)

    # ---- loading ---------------------------------------------------------
    def load(self):
        for name, header in HEADERS.items():
            p = self.path("data", name + ".csv")
            if not os.path.exists(p):
                self.fail(f"data/{name}.csv: missing")
                self.tables[name] = []
                continue
            with open(p, newline="", encoding="utf-8") as f:
                rows = list(csv.reader(f))
            if not rows or ",".join(rows[0]) not in (header, *OPTIONAL_HEADERS.get(name, ())):
                self.fail(f"data/{name}.csv: header does not match data/schema.md")
                self.tables[name] = []
                continue
            cols = rows[0]
            out = []
            for i, r in enumerate(rows[1:], start=2):
                if len(r) != len(cols):
                    self.fail(f"data/{name}.csv line {i}: {len(r)} fields, header has {len(cols)}")
                    continue
                out.append(dict(zip(cols, r)))
            self.tables[name] = out

    # ---- generic field checks ------------------------------------------
    def check_ids(self):
        for name, (col, pat) in ID_PATTERNS.items():
            seen = set()
            for r in self.tables[name]:
                v = r[col]
                if not pat.match(v):
                    self.fail(f"{name}: {col} '{v}' does not match its pattern")
                if v in seen:
                    self.fail(f"{name}: duplicate {col} '{v}'")
                seen.add(v)

    def check_enums(self):
        for (name, col), allowed in ENUMS.items():
            for r in self.tables[name]:
                if r[col] not in allowed:
                    self.fail(f"{name} {self.rid(name, r)}: {col} '{r[col]}' not in {sorted(allowed)}")

    def check_dates_and_bools(self):
        for name, cols in DATE_OR_UNKNOWN.items():
            for r in self.tables[name]:
                for c in cols:
                    if r[c] != "unknown" and not DATE_RE.match(r[c]):
                        self.fail(f"{name} {self.rid(name, r)}: {c} must be YYYY-MM-DD or 'unknown', got '{r[c]}'")
        for name, cols in DATE_REQUIRED.items():
            for r in self.tables[name]:
                for c in cols:
                    if not DATE_RE.match(r[c]):
                        self.fail(f"{name} {self.rid(name, r)}: {c} must be YYYY-MM-DD, got '{r[c]}'")
        for name, cols in DATE_OPTIONAL.items():
            for r in self.tables[name]:
                for c in cols:
                    if r[c] and r[c] != "unknown" and not DATE_RE.match(r[c]):
                        self.fail(f"{name} {self.rid(name, r)}: {c} must be YYYY-MM-DD, 'unknown' or empty, got '{r[c]}'")
        for name, cols in BOOLS.items():
            for r in self.tables[name]:
                for c in cols:
                    if r[c] not in ("true", "false"):
                        self.fail(f"{name} {self.rid(name, r)}: {c} must be true or false, got '{r[c]}'")

    def rid(self, name, r):
        return r[ID_PATTERNS[name][0]]

    # ---- foreign keys ----------------------------------------------------
    def check_keys(self):
        ents = {r["entity_id"] for r in self.tables["entities"]}
        ties = {r["tie_id"] for r in self.tables["relationships"]}
        amts = {r["amount_id"] for r in self.tables["amounts"]}
        evs = {r["evidence_id"] for r in self.tables["evidence"]}
        for r in self.tables["relationships"]:
            for c in ("giver_id", "receiver_id"):
                if r[c] not in ents:
                    self.fail(f"relationships {r['tie_id']}: {c} '{r[c]}' not in entities")
            for e in filter(None, r["intermediary_ids"].split(";")):
                if e not in ents:
                    self.fail(f"relationships {r['tie_id']}: intermediary '{e}' not in entities")
            if r["giver_id"] == r["receiver_id"]:
                self.fail(f"relationships {r['tie_id']}: giver and receiver are the same party")
        for r in self.tables["amounts"]:
            if r["tie_id"] not in ties:
                self.fail(f"amounts {r['amount_id']}: tie_id '{r['tie_id']}' not in relationships")
            if r["superseded_by"] and r["superseded_by"] not in amts:
                self.fail(f"amounts {r['amount_id']}: superseded_by '{r['superseded_by']}' not in amounts")
            for a in filter(None, r["inputs"].split(";")):
                if a not in amts:
                    self.fail(f"amounts {r['amount_id']}: input '{a}' not in amounts")
        for r in self.tables["evidence"]:
            if r["tie_id"] not in ties:
                self.fail(f"evidence {r['evidence_id']}: tie_id '{r['tie_id']}' not in relationships")
            if r["amount_id"] and r["amount_id"] not in amts:
                self.fail(f"evidence {r['evidence_id']}: amount_id '{r['amount_id']}' not in amounts")
        for r in self.tables["events"]:
            if r["tie_id"] not in ties:
                self.fail(f"events {r['event_id']}: tie_id '{r['tie_id']}' not in relationships")
            if r["amount_id"] and r["amount_id"] not in amts:
                self.fail(f"events {r['event_id']}: amount_id '{r['amount_id']}' not in amounts")
            if r["evidence_id"] and r["evidence_id"] not in evs:
                self.fail(f"events {r['event_id']}: evidence_id '{r['evidence_id']}' not in evidence")
        for r in self.tables["pause_watch"]:
            if r["evidence_id"] and r["evidence_id"] not in evs:
                self.fail(f"pause_watch {r['claim_id']}: evidence_id '{r['evidence_id']}' not in evidence")
            for t in filter(None, r["affects"].split(";")):
                if t not in ties:
                    self.fail(f"pause_watch {r['claim_id']}: affects '{t}' not in relationships")

    # ---- substantive rules -----------------------------------------------
    def check_funds_class(self):
        for r in self.tables["relationships"]:
            want = FUNDS_CLASS_OF.get(r["flow_type"])
            if want and r["funds_class"] != want:
                self.fail(f"relationships {r['tie_id']}: flow_type {r['flow_type']} requires funds_class '{want}', got '{r['funds_class']}' (rules/ties.md 3)")

    def check_evidence_coverage(self):
        ev_by_tie = {}
        ev_by_amt = {}
        for r in self.tables["evidence"]:
            ev_by_tie.setdefault(r["tie_id"], []).append(r)
            if r["amount_id"]:
                ev_by_amt.setdefault(r["amount_id"], []).append(r)
        for r in self.tables["relationships"]:
            if r["tie_id"] not in ev_by_tie:
                self.fail(f"relationships {r['tie_id']}: no evidence row")
        for r in self.tables["amounts"]:
            if r["amount_id"] not in ev_by_amt and r["is_computed"] != "true":
                self.fail(f"amounts {r['amount_id']}: no evidence row (rule 2)")

    def check_amounts(self):
        kind_of = {r["amount_id"]: r["kind"] for r in self.tables["amounts"]}
        event_amounts = {e["amount_id"] for e in self.tables["events"] if e["amount_id"]}
        for r in self.tables["amounts"]:
            if not r["kind"] or not r["value_text"]:
                self.fail(f"amounts {r['amount_id']}: kind and value_text are required (rule 4)")
            if r["is_computed"] == "true":
                if not r["formula"] or not r["inputs"]:
                    self.fail(f"amounts {r['amount_id']}: computed amount needs formula and inputs (rule 4)")
                kinds = {kind_of.get(a) for a in filter(None, r["inputs"].split(";"))}
                if len(kinds) > 1 and "/" not in r["formula"] and "÷" not in r["formula"]:
                    self.fail(f"amounts {r['amount_id']}: computed from mixed kinds {sorted(k for k in kinds if k)} and not a ratio (rule 4)")
            if r["status"] == "superseded" and not r["superseded_by"]:
                self.fail(f"amounts {r['amount_id']}: superseded without superseded_by")
            if r["status"] == "superseded" and r["amount_id"] not in event_amounts:
                self.fail(f"amounts {r['amount_id']}: superseded but no events.csv row has this amount_id (rules/amounts.md 5)")
            if r["value"]:
                try:
                    float(r["value"])
                except ValueError:
                    self.fail(f"amounts {r['amount_id']}: value '{r['value']}' is not a number")

    def check_raw_reference(self, label, rp, sha, manifest, rule):
        """Shared by evidence and holders rows: raw_path under raw/, file present, hash equal to the file and
        to its manifest line. In manifest_only mode, verifies manifest membership and hash equality even when
        the archived raw file is omitted locally, and still verifies disk hash/quotes for files that are present.
        Returns the full path when the file exists, else None."""
        if not rp.startswith("raw/") or ".." in rp:
            self.fail(f"{label}: raw_path '{rp}' is not under raw/ ({rule})")
            return None
        rel = rp[len("raw/"):]
        full = self.path(rp)
        if not os.path.isfile(full):
            if self.manifest_only:
                if rel not in manifest:
                    self.fail(f"{label}: '{rp}' has no line in raw/manifest.tsv ({rule})")
                elif sha.lower() != manifest[rel]["sha256"].lower():
                    self.fail(f"{label}: raw_sha256 does not match manifest for '{rp}' ({rule})")
                return None
            self.fail(f"{label}: raw file '{rp}' does not exist ({rule})")
            return None
        actual = sha256_of(full)
        if sha.lower() != actual:
            self.fail(f"{label}: raw_sha256 does not match file '{rp}' ({rule})")
        if rel not in manifest:
            self.fail(f"{label}: '{rp}' has no line in raw/manifest.tsv ({rule})")
        elif manifest[rel]["sha256"].lower() != actual:
            self.fail(f"{label}: manifest sha256 for '{rp}' does not match the file ({rule})")
        return full

    def check_evidence_rows(self):
        manifest = self.load_manifest()
        for r in self.tables["evidence"]:
            eid = r["evidence_id"]
            if not r["source_doc"]:
                self.fail(f"evidence {eid}: source_doc is required (rule 3)")
            full = self.check_raw_reference(f"evidence {eid}", r["raw_path"], r["raw_sha256"], manifest, "rule 3")
            if full is None:
                continue
            if r["verified"] == "true" and r["quote"]:
                if not quote_in_file(r["quote"], full):
                    self.fail(f"evidence {eid}: verified=true but quote not found in '{r['raw_path']}'")
            if r.get("date_text") and not quote_in_file(r["date_text"], full):
                self.fail(f"evidence {eid}: date_text not found in '{r['raw_path']}' (rule 3)")
            if r["status"] == "corroborated":
                self.fail(f"evidence {eid}: a single evidence row cannot be 'corroborated'; corroboration is two origin groups (rule 5)")

    # ---- vehicles and holders (data/schema.md rules 9 to 11; rules/sources.md section 8) ------------------
    def load_companies(self):
        p = self.path("data", "companies.csv")
        if not os.path.exists(p):
            self.fail("data/companies.csv: missing")
            return {}
        with open(p, newline="", encoding="utf-8") as f:
            return {r["entity_id"]: r for r in csv.DictReader(f)}

    def check_vehicles(self):
        companies = self.load_companies()
        ties = {r["tie_id"] for r in self.tables["relationships"]}
        for r in self.tables["vehicles"]:
            vid = r["vehicle_id"]
            prog = companies.get(r["program_id"])
            if prog is None:
                self.fail(f"vehicles {vid}: program_id '{r['program_id']}' not in data/companies.csv (rule 9)")
            elif prog.get("kind") != "spv":
                self.fail(f"vehicles {vid}: program_id '{r['program_id']}' is not kind spv in data/companies.csv (rule 9)")
            if r["finances_entity_id"] not in companies:
                self.fail(f"vehicles {vid}: finances_entity_id '{r['finances_entity_id']}' not in data/companies.csv (rule 9)")
            if not r["issuer_name"]:
                self.fail(f"vehicles {vid}: issuer_name is required (rule 9)")
            if r["issuer_cik"] and not r["issuer_cik"].isdigit():
                self.fail(f"vehicles {vid}: issuer_cik '{r['issuer_cik']}' must be digits or empty (rule 9)")
            for t in filter(None, r["tie_ids"].split(";")):
                if t not in ties:
                    self.fail(f"vehicles {vid}: tie_id '{t}' not in relationships (rule 9)")

    def check_holders(self):
        manifest = self.load_manifest()
        vehicles = {r["vehicle_id"] for r in self.tables["vehicles"]}
        ids = {r["holder_id"] for r in self.tables["holders"]}
        current = {}
        for r in self.tables["holders"]:
            hid = r["holder_id"]
            if r["vehicle_id"] not in vehicles:
                self.fail(f"holders {hid}: vehicle_id '{r['vehicle_id']}' not in vehicles (rule 9)")
            for c in ("holder_name", "form", "accession", "instrument"):
                if not r[c]:
                    self.fail(f"holders {hid}: {c} is required (rule 10)")
            if r["holder_cik"] and not r["holder_cik"].isdigit():
                self.fail(f"holders {hid}: holder_cik '{r['holder_cik']}' must be digits or empty (rule 10)")
            if not r["par_text"] and not r["value_text"]:
                self.fail(f"holders {hid}: par_text or value_text is required (rule 10)")
            full = self.check_raw_reference(f"holders {hid}", r["raw_path"], r["raw_sha256"], manifest, "rule 10")
            if full is not None and r["verified"] == "true":
                for c in ("par_text", "value_text", "pct_net_assets_text", "coupon_text", "maturity_text", "quote"):
                    if r[c] and not quote_in_file(r[c], full):
                        self.fail(f"holders {hid}: verified=true but {c} not found in '{r['raw_path']}' (rule 10)")
            if r["status"] == "superseded":
                if not r["superseded_by"]:
                    self.fail(f"holders {hid}: superseded without superseded_by (rule 11)")
                elif r["superseded_by"] not in ids:
                    self.fail(f"holders {hid}: superseded_by '{r['superseded_by']}' not in holders (rule 11)")
            elif r["superseded_by"]:
                self.fail(f"holders {hid}: superseded_by set but status is '{r['status']}' (rule 11)")
            if r["status"] == "current":
                key = (r["vehicle_id"], r["holder_cik"] or r["holder_name"], r["instrument"], r["identifier"])
                if key in current:
                    self.fail(f"holders {hid}: second current row for {key[1]} / {key[2]} on {key[0]} (first is {current[key]}) (rule 11)")
                current[key] = hid

    def check_circular_column(self):
        """Rule 6: circular_pair_id must equal what tools/circular.py computes."""
        sys.path.insert(0, os.path.join(self.root, "tools"))
        try:
            import circular
        except ImportError:
            self.fail("tools/circular.py not found; cannot verify circular_pair_id (rule 6)")
            return
        labels, _ = circular.compute(self.tables["relationships"])
        for r in self.tables["relationships"]:
            want = labels.get(r["tie_id"], "")
            if r["circular_pair_id"] != want:
                self.fail(f"relationships {r['tie_id']}: circular_pair_id '{r['circular_pair_id']}' differs from the rule's result '{want}' (rule 6)")

    # ---- raw/ integrity ----------------------------------------------------
    def load_manifest(self):
        p = self.path("raw", "manifest.tsv")
        out = {}
        if not os.path.exists(p):
            self.fail("raw/manifest.tsv: missing")
            return out
        with open(p, encoding="utf-8") as f:
            rows = list(csv.reader(f, delimiter="\t"))
        if not rows or rows[0] != ["file", "address", "http_status", "bytes", "sha256", "fetched_utc"]:
            self.fail("raw/manifest.tsv: header must be file, address, http_status, bytes, sha256, fetched_utc")
            return out
        for i, r in enumerate(rows[1:], start=2):
            if len(r) != 6:
                self.fail(f"raw/manifest.tsv line {i}: {len(r)} fields, expected 6")
                continue
            d = dict(zip(rows[0], r))
            if d["file"] in out:
                self.fail(f"raw/manifest.tsv line {i}: duplicate file '{d['file']}'")
            out[d["file"]] = d
        return out

    def check_raw(self):
        manifest = self.load_manifest()
        for rel, d in manifest.items():
            full = self.path("raw", rel)
            if not os.path.isfile(full):
                if not self.manifest_only:
                    self.fail(f"raw/manifest.tsv: '{rel}' listed but not present")
                continue
            if sha256_of(full) != d["sha256"].lower():
                self.fail(f"raw/{rel}: sha256 differs from manifest (rule 8: raw file altered?)")
            if str(os.path.getsize(full)) != d["bytes"]:
                self.fail(f"raw/{rel}: byte count differs from manifest (rule 8)")
        rawdir = self.path("raw")
        if not os.path.isdir(rawdir):
            return
        for dirpath, _, files in os.walk(rawdir):
            for fn in files:
                rel = os.path.relpath(os.path.join(dirpath, fn), rawdir)
                if rel == "manifest.tsv":  # the manifest cannot list itself; nothing else is exempt
                    continue
                if rel not in manifest:
                    self.fail(f"raw/{rel}: present but not in raw/manifest.tsv (rule 8)")

    # ---- run ---------------------------------------------------------------
    def run(self):
        self.load()
        if any(f.endswith("missing") or "header" in f for f in self.failures):
            return self.failures
        self.check_ids()
        self.check_enums()
        self.check_dates_and_bools()
        self.check_keys()
        self.check_funds_class()
        self.check_evidence_coverage()
        self.check_amounts()
        self.check_evidence_rows()
        self.check_circular_column()
        self.check_vehicles()
        self.check_holders()
        self.check_raw()
        return self.failures


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def quote_in_file(quote, path):
    """Whitespace-insensitive substring search against the file's rendered text. Digits, words and signs must
    match exactly. HTML tags are dropped and HTML character entities decoded (filings write an apostrophe
    as &#8217; and a dash as &#8212;), because the entity is encoding, not wording: the filing's words are the
    rendered characters."""
    norm = lambda s: re.sub(r"\s+", " ", s.replace("\xa0", " ")).strip()
    q = norm(quote)
    with open(path, "rb") as f:
        text = f.read().decode("utf-8", errors="replace")
    text = re.sub(r"<[^>]+>", " ", text)          # drop HTML tags
    text = html.unescape(text)                    # &#8217; -> ', &nbsp; -> non-breaking space, &amp; -> &
    return q in norm(text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ap.add_argument("--manifest-only", action="store_true",
                    help="Verify evidence/holders hashes against raw/manifest.tsv without requiring omitted raw/ files on disk")
    args = ap.parse_args()
    failures = Checker(args.root, manifest_only=args.manifest_only).run()
    if failures:
        for f in failures:
            print("FAIL:", f)
        print(f"{len(failures)} failure(s)")
        sys.exit(1)
    print("check.py: clean")
    sys.exit(0)


if __name__ == "__main__":
    main()
