#!/usr/bin/env python3
"""Offline dataset, schema, manifest, and provenance verifier for the public record.

Validates:
  - CSV headers, primary ID patterns & uniqueness, enum values, dates, and booleans
  - Foreign keys across entities, relationships, amounts, evidence, events, vehicles,
    holders, financials, and (when present) concentrations and pause_watch
  - Substantive rules: funds_class mapping, evidence coverage, typed/unit amounts &
    computed formula recomputation, superseded-amount audit rows, parent_id acyclicity,
    and circular_pair_id parity with tools/circular.py
  - Manifest & bundled raw provenance: every referenced raw_path exists in raw/manifest.tsv
    with matching raw_sha256, every file present under raw/ matches its manifest SHA-256
    and byte size with zero untracked files, and verbatim quotes/date_text match on every
    raw file present on disk (including the bundled NVIDIA 13F-HR XML files).

Usage:
  python3 tools/verify.py [--root <repo root>]

Exit 0 when clean; exit 1 with one line per failure otherwise.
Standard library only. Strictly read-only.
"""
import argparse
import csv
import hashlib
import html
import math
import os
import re
import sys

ID_PATTERNS = {
    "entities": ("entity_id", re.compile(r"^[a-z0-9][a-z0-9-]*$")),
    "relationships": ("tie_id", re.compile(r"^T\d{4}$")),
    "amounts": ("amount_id", re.compile(r"^A\d{4}$")),
    "evidence": ("evidence_id", re.compile(r"^E\d{4}$")),
    "events": ("event_id", re.compile(r"^V\d{5}$")),
    "vehicles": ("vehicle_id", re.compile(r"^X\d{4}$")),
    "holders": ("holder_id", re.compile(r"^H\d{5}$")),
    "concentrations": ("conc_id", re.compile(r"^K\d{4}$")),
    "pause_watch": ("claim_id", re.compile(r"^C\d{4}$")),
}

HEADERS = {
    "companies": "entity_id,name,ticker,cik,cik_source,list_membership,category,kind,notes",
    "entities": "entity_id,name,kind,ticker,cik,tracked,list_membership,parent_id,notes",
    "relationships": "tie_id,giver_id,receiver_id,intermediary_ids,flow_type,direction,bought,overlap_group,status,deal_verb,press_verb,signed_date,closed_date,first_recorded,last_primary_read,source_class,verified,funds_class,circular_pair_id,notes",
    "amounts": "amount_id,tie_id,label,currency,unit,value,value_text,kind,as_of,status,superseded_by,is_computed,formula,inputs,cap_basis,current_covered,collateral_held,conditions,draw_period_end,shares,strike,price_source,price_as_of,fx_rate,fx_source,fx_as_of,notes",
    "evidence": "evidence_id,tie_id,amount_id,source_doc,accession_or_url,raw_path,raw_sha256,source_class,published,as_of,recorded,status,origin_group,quote,date_text,verified,notes",
    "events": "event_id,tie_id,amount_id,event_date,recorded_date,field_changed,old,new,evidence_id,note",
    "vehicles": "vehicle_id,program_id,issuer_name,issuer_cik,finances_entity_id,tie_ids,kind,notes",
    "holders": "holder_id,vehicle_id,holder_name,holder_cik,form,accession,report_date,instrument,instrument_kind,par_text,value_text,pct_net_assets_text,coupon_text,maturity_text,identifier,raw_path,raw_sha256,source_class,published,as_of,recorded,status,superseded_by,quote,verified,notes",
    "financials": "fin_id,entity_id,measure,period_start,period_end,value,currency,value_text,xbrl_tag,form,published,accession,raw_path,raw_sha256,notes",
    "concentrations": "conc_id,filer_id,counterparty_id,counterparty_label,role,measure,share_pct,share_text,period_start,period_end,form,accession,raw_path,raw_sha256,source_class,published,as_of,recorded,status,superseded_by,quote,date_text,verified,notes",
    "pause_watch": "claim_id,claim_text,stance,reported_by,origin_group,status,published,as_of,evidence_id,search_trail,affects",
}

OPTIONAL_HEADERS = {
    "entities": ("entity_id,name,kind,ticker,cik,tracked,list_membership,notes",),
}

OPTIONAL_TABLES = {"concentrations", "pause_watch"}

ENUMS = {
    ("entities", "kind"): {"public", "private", "spv", "lessor"},
    ("relationships", "flow_type"): {"T1", "T1r", "T2", "T3", "T4", "T5", "T6", "T7", "T8", "P1", "P2", "P3"},
    ("relationships", "status"): {
        "talks", "mou", "announced", "committed", "signed", "closed", "drawn",
        "paused_reported", "ended", "superseded", "contradicted", "unsupported", "unreconciled",
    },
    ("relationships", "source_class"): {"filing", "filing-derived", "company_release", "press"},
    ("relationships", "funds_class"): {"core", "contingent", "purchase", "other"},
    ("amounts", "unit"): {
        "USD", "USD_per_month", "USD_per_year", "GBP", "EUR",
        "GW", "MW", "GPUs", "shares", "percent", "none",
    },
    ("amounts", "kind"): {
        "cap", "facility_available", "committed", "drawn_outstanding", "contract_value", "target_mou",
        "placement_at_assumed_price", "cost", "mark", "notional_at_strike", "intrinsic",
        "filer_fair_value", "escrow", "other",
    },
    ("amounts", "status"): {"current", "superseded", "ended", "contradicted", "unsupported", "unreconciled"},
    ("evidence", "source_class"): {"filing", "filing-derived", "company_release", "press"},
    ("evidence", "status"): {"verified", "corroborated", "single", "relay", "unconfirmed", "contradicted"},
    ("pause_watch", "stance"): {"pullback", "continues", "ended", "no_indication", "rejected"},
    ("pause_watch", "status"): {"verified", "corroborated", "single", "relay", "unconfirmed", "contradicted"},
    ("vehicles", "kind"): {"issuer", "fund", "topco", "venture"},
    ("holders", "instrument_kind"): {"loan", "note", "equity", "other"},
    ("holders", "source_class"): {"filing", "filing-derived"},
    ("holders", "status"): {"current", "superseded", "contradicted", "unreconciled"},
    ("concentrations", "role"): {"customer", "supplier"},
    ("concentrations", "measure"): {"revenue", "accounts_receivable", "purchases", "backlog_rpo", "other"},
    ("concentrations", "source_class"): {"filing", "filing-derived"},
    ("concentrations", "status"): {"current", "superseded", "contradicted", "unreconciled"},
}

FUNDS_CLASS_OF = {
    "T1": "core", "T2": "core", "T6": "core", "T7": "core",
    "T3": "contingent", "T5": "contingent", "T1r": "contingent",
    "P1": "purchase", "P2": "purchase", "P3": "purchase",
    "T4": "other", "T8": "other",
}

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DATE_OR_UNKNOWN = {
    "evidence": ["published", "as_of"],
    "events": ["event_date"],
    "pause_watch": ["published", "as_of"],
    "holders": ["published"],
    "concentrations": ["published"],
}
DATE_REQUIRED = {
    "evidence": ["recorded"],
    "events": ["recorded_date"],
    "relationships": ["first_recorded"],
    "holders": ["report_date", "as_of", "recorded"],
    "concentrations": ["period_end", "as_of", "recorded"],
}
DATE_OPTIONAL = {
    "relationships": ["signed_date", "closed_date", "last_primary_read"],
    "amounts": ["as_of", "draw_period_end", "price_as_of", "fx_as_of"],
    "concentrations": ["period_start"],
}
BOOLS = {
    "entities": ["tracked"],
    "relationships": ["verified"],
    "amounts": ["is_computed"],
    "evidence": ["verified"],
    "holders": ["verified"],
    "concentrations": ["verified"],
}

FORMULA_TOKEN = re.compile(r"\s*(A\d{4}(?:\.[a-z_]+)?|\d+(?:\.\d+)?|[()+\-*/×÷−])")
MONETARY_UNITS = {"USD": "USD", "USD_per_month": "USD", "USD_per_year": "USD", "GBP": "GBP", "EUR": "EUR"}
COMPUTED_COLUMNS = {"shares", "strike"}

FIN_ID_RE = re.compile(r"^F\d{5}$")
FIN_MEASURES = {"revenue", "total_debt", "total_funding_raised"}
FIN_DURATION_MEASURES = {"revenue", "total_funding_raised"}
FIN_CUR_RE = re.compile(r"^[A-Z]{3}$")


def evaluate_formula(formula, rows, columns):
    """Recompute a computed amount's formula from its input rows."""
    pos = 0
    tokens = []
    text = formula.strip()
    while pos < len(text):
        m = FORMULA_TOKEN.match(text, pos)
        if not m:
            return None
        tokens.append(m.group(1))
        pos = m.end()
    tokens = [{"×": "*", "÷": "/", "−": "-"}.get(t, t) for t in tokens]

    def operand(tok):
        if tok[0] == "A":
            rid, _, col = tok.partition(".")
            if rid not in rows:
                return None
            if col and col not in columns:
                return None
            raw = rows[rid].get(col or "value")
            try:
                return float(raw)
            except (TypeError, ValueError):
                return None
        return float(tok)

    def parse_expr(i):
        val, i = parse_term(i)
        while val is not None and i < len(tokens) and tokens[i] in "+-":
            op = tokens[i]
            rhs, i = parse_term(i + 1)
            if rhs is None:
                return None, i
            val = val + rhs if op == "+" else val - rhs
        return val, i

    def parse_term(i):
        val, i = parse_atom(i)
        while val is not None and i < len(tokens) and tokens[i] in "*/":
            op = tokens[i]
            rhs, i = parse_atom(i + 1)
            if rhs is None or (op == "/" and rhs == 0):
                return None, i
            val = val * rhs if op == "*" else val / rhs
        return val, i

    def parse_atom(i):
        if i >= len(tokens):
            return None, i
        if tokens[i] == "(":
            val, i = parse_expr(i + 1)
            if val is None or i >= len(tokens) or tokens[i] != ")":
                return None, i
            return val, i + 1
        if tokens[i] in "+-*/()":
            return None, i
        return operand(tokens[i]), i + 1

    val, i = parse_expr(0)
    return val if (val is not None and i == len(tokens)) else None


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def quote_in_file(quote, path):
    """Whitespace-insensitive substring search against rendered text (HTML tags stripped, entities decoded)."""
    norm = lambda s: re.sub(r"\s+", " ", s.replace("\xa0", " ")).strip()
    q = norm(quote)
    with open(path, "rb") as f:
        text = f.read().decode("utf-8", errors="replace")
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return q in norm(text)


class Verifier:
    def __init__(self, root):
        self.root = root
        self.failures = []
        self.tables = {}
        self._manifest = None

    def fail(self, msg):
        self.failures.append(msg)

    def path(self, *parts):
        return os.path.join(self.root, *parts)

    def load(self):
        for name, header in HEADERS.items():
            p = self.path("data", name + ".csv")
            if not os.path.exists(p):
                if name in OPTIONAL_TABLES:
                    self.tables[name] = []
                    continue
                self.fail(f"data/{name}.csv: missing")
                self.tables[name] = []
                continue
            with open(p, newline="", encoding="utf-8") as f:
                rows = list(csv.reader(f))
            allowed_headers = (header, *OPTIONAL_HEADERS.get(name, ()))
            if not rows or ",".join(rows[0]) not in allowed_headers:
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

    def load_manifest(self):
        if self._manifest is not None:
            return self._manifest
        p = self.path("raw", "manifest.tsv")
        out = {}
        if not os.path.exists(p):
            self.fail("raw/manifest.tsv: missing")
            self._manifest = out
            return out
        with open(p, encoding="utf-8") as f:
            rows = list(csv.reader(f, delimiter="\t"))
        if not rows or rows[0] != ["file", "address", "http_status", "bytes", "sha256", "fetched_utc"]:
            self.fail("raw/manifest.tsv: header must be file, address, http_status, bytes, sha256, fetched_utc")
            self._manifest = out
            return out
        for i, r in enumerate(rows[1:], start=2):
            if len(r) != 6:
                self.fail(f"raw/manifest.tsv line {i}: {len(r)} fields, expected 6")
                continue
            d = dict(zip(rows[0], r))
            if d["file"] in out:
                self.fail(f"raw/manifest.tsv line {i}: duplicate file '{d['file']}'")
            out[d["file"]] = d
        self._manifest = out
        return out

    def rid(self, name, r):
        return r[ID_PATTERNS[name][0]]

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
                if col in r and r[col] not in allowed:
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

    def check_funds_class(self):
        for r in self.tables["relationships"]:
            want = FUNDS_CLASS_OF.get(r["flow_type"])
            if want and r["funds_class"] != want:
                self.fail(
                    f"relationships {r['tie_id']}: flow_type {r['flow_type']} requires funds_class '{want}', got '{r['funds_class']}'"
                )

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
                self.fail(f"amounts {r['amount_id']}: no evidence row")

    def check_computed(self, r, by_id, ev_amounts):
        a = r["amount_id"]
        if not r["formula"] or not r["inputs"]:
            self.fail(f"amounts {a}: computed amount needs formula and inputs")
            return
        inputs = [x.strip() for x in r["inputs"].split(";") if x.strip()]
        if not inputs or len(set(inputs)) != len(inputs):
            self.fail(f"amounts {a}: invalid or duplicate inputs '{r['inputs']}'")
            return
        rows = {}
        for i in inputs:
            src = by_id.get(i)
            if src is None:
                self.fail(f"amounts {a}: input {i} is not an amount")
            elif src["is_computed"] == "true":
                self.fail(f"amounts {a}: input {i} is itself computed")
            elif i not in ev_amounts:
                self.fail(f"amounts {a}: input {i} has no evidence row")
            else:
                rows[i] = src
        if len(rows) != len(inputs):
            return
        kinds = {src["kind"] for src in rows.values()}
        ratio = "/" in r["formula"] or "÷" in r["formula"]
        if len(kinds) > 1 and not ratio:
            self.fail(f"amounts {a}: computed from mixed kinds {sorted(kinds)} and not a ratio")
        units = {src["unit"] for src in rows.values() if src.get("unit")}
        if len(units) > 1 and not ratio:
            self.fail(f"amounts {a}: computed from mixed units {sorted(units)} and not a ratio")
        not_current = sorted(i for i, src in rows.items() if src["status"] != "current")
        if r["status"] == "current" and not_current:
            self.fail(f"amounts {a}: current but input(s) {not_current} are not")
        got = evaluate_formula(r["formula"], rows, COMPUTED_COLUMNS)
        if got is None:
            self.fail(f"amounts {a}: formula {r['formula']!r} cannot be recomputed from inputs")
        else:
            try:
                want = float(r["value"])
            except ValueError:
                want = float("nan")
            if not math.isfinite(want) or not math.isfinite(got):
                self.fail(f"amounts {a}: computed value/result must be finite")
            elif abs(got - want) > 1.0:
                self.fail(f"amounts {a}: value {r['value']} differs from formula result {got:.2f}")
        if "=" not in r["value_text"]:
            self.fail(f"amounts {a}: computed value_text must contain '='")
        if a in ev_amounts:
            self.fail(f"amounts {a}: computed amount must not have its own evidence row")

    def check_amounts(self):
        by_id = {r["amount_id"]: r for r in self.tables["amounts"]}
        ev_amounts = {e["amount_id"] for e in self.tables["evidence"] if e["amount_id"]}
        event_amounts = {e["amount_id"] for e in self.tables["events"] if e["amount_id"]}
        for r in self.tables["amounts"]:
            aid = r["amount_id"]
            if not r["kind"] or not r["value_text"]:
                self.fail(f"amounts {aid}: kind and value_text are required")
            u = r.get("unit", "")
            if u in MONETARY_UNITS and r["currency"] != MONETARY_UNITS[u]:
                self.fail(f"amounts {aid}: unit '{u}' requires currency '{MONETARY_UNITS[u]}', got '{r['currency']}'")
            elif u not in MONETARY_UNITS and u in ENUMS[("amounts", "unit")] and r["currency"] != "":
                self.fail(f"amounts {aid}: non-monetary unit '{u}' requires empty currency, got '{r['currency']}'")
            if u == "none" and r["value"] != "":
                self.fail(f"amounts {aid}: unit 'none' requires empty value, got '{r['value']}'")
            if r["is_computed"] == "true":
                self.check_computed(r, by_id, ev_amounts)
            elif r["formula"] or r["inputs"]:
                self.fail(f"amounts {aid}: formula or inputs on a non-computed row")
            if r["status"] == "superseded":
                if not r["superseded_by"]:
                    self.fail(f"amounts {aid}: superseded without superseded_by")
                if aid not in event_amounts:
                    self.fail(f"amounts {aid}: superseded but no events.csv row has this amount_id")
            if r["value"]:
                try:
                    float(r["value"])
                except ValueError:
                    self.fail(f"amounts {aid}: value '{r['value']}' is not a number")

    def check_raw_reference(self, label, rp, sha, manifest):
        """Verify raw_path under raw/, manifest membership, raw_sha256 == manifest.sha256,
        and (if the file is present on disk, e.g. bundled NVIDIA 13F XMLs) byte/SHA-256 equality."""
        if not rp.startswith("raw/") or ".." in rp:
            self.fail(f"{label}: raw_path '{rp}' is not under raw/")
            return None
        rel = rp[len("raw/"):]
        if rel not in manifest:
            self.fail(f"{label}: '{rp}' has no line in raw/manifest.tsv")
            return None
        m_sha = manifest[rel]["sha256"].lower()
        if sha.lower() != m_sha:
            self.fail(f"{label}: raw_sha256 does not match raw/manifest.tsv for '{rp}'")
        full = self.path(rp)
        if os.path.isfile(full):
            actual = sha256_of(full)
            if actual != m_sha:
                self.fail(f"{label}: on-disk sha256 for '{rp}' differs from manifest")
            if str(os.path.getsize(full)) != manifest[rel]["bytes"]:
                self.fail(f"{label}: on-disk byte count for '{rp}' differs from manifest")
            return full
        return None

    def check_evidence_rows(self):
        manifest = self.load_manifest()
        for r in self.tables["evidence"]:
            eid = r["evidence_id"]
            if not r["source_doc"]:
                self.fail(f"evidence {eid}: source_doc is required")
            full = self.check_raw_reference(f"evidence {eid}", r["raw_path"], r["raw_sha256"], manifest)
            if full is not None:
                if r["verified"] == "true" and r["quote"] and not quote_in_file(r["quote"], full):
                    self.fail(f"evidence {eid}: verified=true but quote not found in '{r['raw_path']}'")
                if r.get("date_text") and not quote_in_file(r["date_text"], full):
                    self.fail(f"evidence {eid}: date_text not found in '{r['raw_path']}'")
            if r["status"] == "corroborated":
                self.fail(f"evidence {eid}: a single evidence row cannot be 'corroborated'")

    def check_vehicles(self):
        companies = {r["entity_id"]: r for r in self.tables["companies"]}
        ties = {r["tie_id"] for r in self.tables["relationships"]}
        for r in self.tables["vehicles"]:
            vid = r["vehicle_id"]
            prog = companies.get(r["program_id"])
            if prog is None:
                self.fail(f"vehicles {vid}: program_id '{r['program_id']}' not in data/companies.csv")
            elif prog.get("kind") != "spv":
                self.fail(f"vehicles {vid}: program_id '{r['program_id']}' is not kind spv")
            if r["finances_entity_id"] not in companies:
                self.fail(f"vehicles {vid}: finances_entity_id '{r['finances_entity_id']}' not in data/companies.csv")
            if not r["issuer_name"]:
                self.fail(f"vehicles {vid}: issuer_name is required")
            if r["issuer_cik"] and not r["issuer_cik"].isdigit():
                self.fail(f"vehicles {vid}: issuer_cik '{r['issuer_cik']}' must be digits or empty")
            for t in filter(None, r["tie_ids"].split(";")):
                if t not in ties:
                    self.fail(f"vehicles {vid}: tie_id '{t}' not in relationships")

    def check_holders(self):
        manifest = self.load_manifest()
        vehicles = {r["vehicle_id"] for r in self.tables["vehicles"]}
        ids = {r["holder_id"] for r in self.tables["holders"]}
        current = {}
        for r in self.tables["holders"]:
            hid = r["holder_id"]
            if r["vehicle_id"] not in vehicles:
                self.fail(f"holders {hid}: vehicle_id '{r['vehicle_id']}' not in vehicles")
            for c in ("holder_name", "form", "accession", "instrument"):
                if not r[c]:
                    self.fail(f"holders {hid}: {c} is required")
            if r["holder_cik"] and not r["holder_cik"].isdigit():
                self.fail(f"holders {hid}: holder_cik '{r['holder_cik']}' must be digits or empty")
            if not r["par_text"] and not r["value_text"]:
                self.fail(f"holders {hid}: par_text or value_text is required")
            full = self.check_raw_reference(f"holders {hid}", r["raw_path"], r["raw_sha256"], manifest)
            if full is not None and r["verified"] == "true":
                for c in ("par_text", "value_text", "pct_net_assets_text", "coupon_text", "maturity_text", "quote"):
                    if r[c] and not quote_in_file(r[c], full):
                        self.fail(f"holders {hid}: verified=true but {c} not found in '{r['raw_path']}'")
            if r["status"] == "superseded":
                if not r["superseded_by"]:
                    self.fail(f"holders {hid}: superseded without superseded_by")
                elif r["superseded_by"] not in ids:
                    self.fail(f"holders {hid}: superseded_by '{r['superseded_by']}' not in holders")
            elif r["superseded_by"]:
                self.fail(f"holders {hid}: superseded_by set but status is '{r['status']}'")
            if r["status"] == "current":
                key = (r["vehicle_id"], r["holder_cik"] or r["holder_name"], r["instrument"], r["identifier"])
                if key in current:
                    self.fail(f"holders {hid}: second current row for {key[1]} / {key[2]} on {key[0]}")
                current[key] = hid

    def check_financials(self):
        comp_ids = {r["entity_id"] for r in self.tables["companies"]}
        manifest = self.load_manifest()
        seen_ids = set()
        seen_keys = set()
        for r in self.tables["financials"]:
            fid = r["fin_id"]
            if not FIN_ID_RE.match(fid):
                self.fail(f"financials: fin_id '{fid}' does not match F#####")
            if fid in seen_ids:
                self.fail(f"financials: duplicate fin_id '{fid}'")
            seen_ids.add(fid)
            if comp_ids and r["entity_id"] not in comp_ids:
                self.fail(f"financials {fid}: entity_id '{r['entity_id']}' not in data/companies.csv")
            m = r["measure"]
            if m not in FIN_MEASURES:
                self.fail(f"financials {fid}: measure '{m}' not in {sorted(FIN_MEASURES)}")
            ps, pe = r["period_start"], r["period_end"]
            for dc in ("period_start", "period_end", "published"):
                if not DATE_RE.match(r[dc]):
                    self.fail(f"financials {fid}: {dc} '{r[dc]}' is not YYYY-MM-DD")
            if DATE_RE.match(ps) and DATE_RE.match(pe):
                if m in FIN_DURATION_MEASURES and ps >= pe:
                    self.fail(f"financials {fid}: duration measure '{m}' requires period_start < period_end")
                if m == "total_debt" and ps != pe:
                    self.fail(f"financials {fid}: instant measure 'total_debt' requires period_start == period_end")
            key = (r["entity_id"], m, ps, pe)
            if key in seen_keys:
                self.fail(f"financials {fid}: duplicate (entity_id, measure, period_start, period_end) {key}")
            seen_keys.add(key)
            try:
                val = float(r["value"])
                if not math.isfinite(val):
                    self.fail(f"financials {fid}: non-finite value '{r['value']}'")
            except (TypeError, ValueError):
                self.fail(f"financials {fid}: value '{r['value']}' is not a number")
            if not FIN_CUR_RE.match(r["currency"]):
                self.fail(f"financials {fid}: currency '{r['currency']}' is not a 3-letter ISO code")
            for col in ("value_text", "xbrl_tag", "form", "accession"):
                if not r[col].strip():
                    self.fail(f"financials {fid}: {col} is empty")
            self.check_raw_reference(f"financials {fid}", r["raw_path"], r["raw_sha256"], manifest)

    def check_concentrations(self):
        if not self.tables["concentrations"]:
            return
        manifest = self.load_manifest()
        ents = {r["entity_id"] for r in self.tables["entities"]}
        ids = {r["conc_id"] for r in self.tables["concentrations"]}
        current = {}
        for r in self.tables["concentrations"]:
            cid = r["conc_id"]
            if r["filer_id"] not in ents:
                self.fail(f"concentrations {cid}: filer_id '{r['filer_id']}' not in entities")
            if r["counterparty_id"]:
                if r["counterparty_id"] not in ents:
                    self.fail(f"concentrations {cid}: counterparty_id '{r['counterparty_id']}' not in entities")
                elif r["counterparty_id"] == r["filer_id"]:
                    self.fail(f"concentrations {cid}: filer_id and counterparty_id are the same party")
            for c in ("counterparty_label", "form", "accession", "share_text", "quote"):
                if not r[c]:
                    self.fail(f"concentrations {cid}: {c} is required")
            if DATE_RE.match(r["period_end"]) and DATE_RE.match(r["as_of"]) and r["as_of"] != r["period_end"]:
                self.fail(f"concentrations {cid}: as_of '{r['as_of']}' must equal period_end '{r['period_end']}'")
            if DATE_RE.match(r["period_start"]) and DATE_RE.match(r["period_end"]) and r["period_start"] > r["period_end"]:
                self.fail(f"concentrations {cid}: period_start '{r['period_start']}' is after period_end '{r['period_end']}'")
            if r["share_pct"]:
                try:
                    pct = float(r["share_pct"])
                except ValueError:
                    pct = float("nan")
                if not math.isfinite(pct) or pct < 0.0 or pct > 100.0:
                    self.fail(f"concentrations {cid}: share_pct '{r['share_pct']}' must be in [0, 100] or empty")
            full = self.check_raw_reference(f"concentrations {cid}", r["raw_path"], r["raw_sha256"], manifest)
            if full is not None:
                if r["verified"] == "true":
                    for c in ("counterparty_label", "share_text", "quote"):
                        if r[c] and not quote_in_file(r[c], full):
                            self.fail(f"concentrations {cid}: verified=true but {c} not found in '{r['raw_path']}'")
                if r["date_text"] and not quote_in_file(r["date_text"], full):
                    self.fail(f"concentrations {cid}: date_text not found in '{r['raw_path']}'")
            if r["status"] == "superseded":
                if not r["superseded_by"]:
                    self.fail(f"concentrations {cid}: superseded without superseded_by")
                elif r["superseded_by"] == cid or r["superseded_by"] not in ids:
                    self.fail(f"concentrations {cid}: invalid superseded_by '{r['superseded_by']}'")
            elif r["superseded_by"]:
                self.fail(f"concentrations {cid}: superseded_by set but status is '{r['status']}'")
            if r["status"] == "current":
                key = (r["filer_id"], r["counterparty_id"] or r["counterparty_label"], r["role"], r["measure"], r["period_start"], r["period_end"])
                if key in current:
                    self.fail(f"concentrations {cid}: duplicate current row for {key[1]} on {r['filer_id']}")
                current[key] = cid

    def check_parents(self):
        ents = {r["entity_id"]: r for r in self.tables["entities"]}
        for r in self.tables["entities"]:
            p = (r.get("parent_id") or "").strip()
            if not p:
                continue
            if p == r["entity_id"]:
                self.fail(f"entities {r['entity_id']}: parent_id is itself")
            elif p not in ents:
                self.fail(f"entities {r['entity_id']}: parent_id {p!r} is not an entity")
            else:
                seen, cur = {r["entity_id"]}, p
                while cur:
                    if cur in seen:
                        self.fail(f"entities {r['entity_id']}: parent_id chain loops through {cur!r}")
                        break
                    seen.add(cur)
                    cur = (ents.get(cur, {}).get("parent_id") or "").strip()

    def check_circular_column(self):
        sys.path.insert(0, os.path.join(self.root, "tools"))
        try:
            import circular
        except ImportError:
            self.fail("tools/circular.py not found; cannot verify circular_pair_id")
            return
        parents = circular.parents_of(self.tables["entities"])
        labels, _ = circular.compute(self.tables["relationships"], parents)
        for r in self.tables["relationships"]:
            want = labels.get(r["tie_id"], "")
            if r["circular_pair_id"] != want:
                self.fail(f"relationships {r['tie_id']}: circular_pair_id '{r['circular_pair_id']}' != computed '{want}'")

    def check_raw_disk(self):
        """Verify every file physically present under raw/ matches manifest.tsv and zero untracked files exist."""
        manifest = self.load_manifest()
        rawdir = self.path("raw")
        if not os.path.isdir(rawdir):
            self.fail("raw/: directory missing")
            return
        for dirpath, _, files in os.walk(rawdir):
            for fn in files:
                rel = os.path.relpath(os.path.join(dirpath, fn), rawdir)
                if rel == "manifest.tsv":
                    continue
                if rel not in manifest:
                    self.fail(f"raw/{rel}: present on disk but not in raw/manifest.tsv")
                    continue
                full = os.path.join(dirpath, fn)
                if sha256_of(full) != manifest[rel]["sha256"].lower():
                    self.fail(f"raw/{rel}: on-disk sha256 differs from manifest")
                if str(os.path.getsize(full)) != manifest[rel]["bytes"]:
                    self.fail(f"raw/{rel}: on-disk byte count differs from manifest")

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
        self.check_financials()
        self.check_concentrations()
        self.check_parents()
        self.check_raw_disk()
        return self.failures


def main():
    ap = argparse.ArgumentParser(description="Offline relational dataset and provenance verifier.")
    ap.add_argument("--root", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    args = ap.parse_args()
    failures = Verifier(args.root).run()
    if failures:
        for f in failures:
            print("FAIL:", f)
        print(f"{len(failures)} failure(s)")
        sys.exit(1)
    print("verify.py: clean")
    sys.exit(0)


if __name__ == "__main__":
    main()
