#!/usr/bin/env python3
"""Build the self-contained interactive network visualization (visual/index.html).

Reads the checked-in CSV record under data/ plus source URLs from raw/manifest.tsv,
computes a deterministic dataset fingerprint, and writes a single offline-ready
visual/index.html with zero external runtime or CDN dependencies.

Usage:
  python3 tools/build_visual.py                 # generate visual/index.html
  python3 tools/build_visual.py --check         # exit 0 iff visual/index.html matches fresh build
  python3 tools/build_visual.py --root <dir> --out <path> [--commit <sha>]

Standard library only. Never modifies data/ or raw/.
"""
from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_ROOT = os.path.dirname(HERE)

# Distinct flow-type layers for interactive filtering.
LAYERS = [
    {"id": "equity", "label": "Equity", "codes": ["T1", "T1r"], "color": "#10b981"},
    {"id": "debt", "label": "Debt & Notes", "codes": ["T2", "T7"], "color": "#38bdf8"},
    {"id": "guarantees", "label": "Guarantees & Backstops", "codes": ["T3"], "color": "#f59e0b"},
    {"id": "purchases", "label": "Capacity & Purchases", "codes": ["T4", "P1", "P2", "P3"], "color": "#a855f7"},
    {"id": "warrants", "label": "Warrants", "codes": ["T5"], "color": "#ec4899"},
    {"id": "prepayments", "label": "Prepayments", "codes": ["T6"], "color": "#14b8a6"},
    {"id": "sale_leaseback", "label": "Sale-Leaseback", "codes": ["T8"], "color": "#fb7185"},
]

FLOW_LABELS = {
    "T1": "T1 — Equity stake",
    "T1r": "T1r — Reverse equity",
    "T2": "T2 — Loan or note purchase",
    "T3": "T3 — Guarantee or backstop",
    "T4": "T4 — Capacity buyback",
    "T5": "T5 — Warrants",
    "T6": "T6 — Prepayment",
    "T7": "T7 — Chip-backed lending",
    "T8": "T8 — Sale-leaseback",
    "P1": "P1 — Hardware purchase or lease",
    "P2": "P2 — Cloud or compute capacity purchase",
    "P3": "P3 — Hosting or colocation lease",
}

FLOW_ACTIONS = {
    "T1": "{giver} invests equity in {receiver}",
    "T1r": "{giver} issues stock to {receiver} (reverse equity)",
    "T2": "{giver} lends or provides notes to {receiver}",
    "T3": "{giver} guarantees or backstops {receiver}",
    "T4": "{giver} commits to buy back capacity from {receiver}",
    "T5": "{giver} grants warrants to {receiver}",
    "T6": "{giver} prepays {receiver}",
    "T7": "{giver} provides chip-backed lending to {receiver}",
    "T8": "{giver} enters sale-leaseback with {receiver}",
    "P1": "{giver} buys or leases hardware from {receiver}",
    "P2": "{giver} buys cloud or compute capacity from {receiver}",
    "P3": "{giver} leases hosting or colocation from {receiver}",
}

FLOW_ACTIONS_PLURAL = {
    "T1": "{giver} invest equity in {receiver}",
    "T1r": "{giver} issue stock to {receiver} (reverse equity)",
    "T2": "{giver} lend or provide notes to {receiver}",
    "T3": "{giver} guarantee or backstop {receiver}",
    "T4": "{giver} commit to buy back capacity from {receiver}",
    "T5": "{giver} grant warrants to {receiver}",
    "T6": "{giver} prepay {receiver}",
    "T7": "{giver} provide chip-backed lending to {receiver}",
    "T8": "{giver} enter sale-leaseback with {receiver}",
    "P1": "{giver} buy or lease hardware from {receiver}",
    "P2": "{giver} buy cloud or compute capacity from {receiver}",
    "P3": "{giver} lease hosting or colocation from {receiver}",
}

_PLURAL_ENTITY_IDS = {"unnamed-ai-clouds", "unnamed-customers"}
_UNEXECUTED_PREFIX = {
    "talks": "Reported talks: ",
    "mou": "Non-binding MoU: ",
    "announced": "Announced: ",
}

KIND_LABELS = {
    "cap": "Maximum / cap",
    "facility_available": "Credit facility",
    "committed": "Committed amount",
    "drawn_outstanding": "Drawn / outstanding",
    "contract_value": "Contract value",
    "target_mou": "Target (non-binding MoU)",
    "placement_at_assumed_price": "Placement (assumed price)",
    "cost": "Stated cost",
    "mark": "Market mark",
    "notional_at_strike": "Notional at strike",
    "intrinsic": "Intrinsic value",
    "filer_fair_value": "Filer fair value",
    "escrow": "Escrow / collateral",
    "other": "Disclosed figure",
}

STATUS_LABELS = {
    "closed": "Closed",
    "signed": "Signed",
    "committed": "Committed",
    "drawn": "Drawn",
    "announced": "Announced",
    "mou": "MoU (non-binding)",
    "talks": "Reported talks",
    "ended": "Ended",
    "paused_reported": "Pause reported",
    "superseded": "Superseded",
    "contradicted": "Contradicted",
    "unsupported": "Unsupported",
    "unreconciled": "Unreconciled",
}

_MONETARY_SYMBOLS = {
    "USD": ("$", ""),
    "USD_per_month": ("$", " / mo"),
    "USD_per_year": ("$", " / yr"),
    "GBP": ("£", ""),
    "EUR": ("€", ""),
}


def _compact_num(val: float) -> str:
    av = abs(val)
    if av >= 1e9:
        s = f"{val / 1e9:.2f}".rstrip("0").rstrip(".")
        return f"{s}B"
    if av >= 1e6:
        s = f"{val / 1e6:.2f}".rstrip("0").rstrip(".")
        return f"{s}M"
    if av >= 1e3:
        s = f"{val / 1e3:.1f}".rstrip("0").rstrip(".")
        return f"{s}K"
    return f"{val:g}"


def format_amount_headline(
    value_str: str,
    unit: str,
    currency: str = "",
    shares_str: str = "",
    strike_str: str = "",
) -> str:
    """Format numeric value + unit (or warrant shares + strike) into a compact headline."""
    raw = (value_str or "").strip()
    u = (unit or "").strip()
    if raw:
        try:
            val = float(raw)
        except ValueError:
            val = None
        if val is not None:
            if u in _MONETARY_SYMBOLS:
                sym, suffix = _MONETARY_SYMBOLS[u]
                return f"{sym}{_compact_num(val)}{suffix}"
            if u == "GPUs":
                return f"{int(round(val)):,} GPUs"
            if u in ("GW", "MW"):
                return f"{val:g} {u}"
            if u == "shares":
                if abs(val) >= 1e6:
                    return f"{_compact_num(val)} shares"
                return f"{int(round(val)):,} shares"
            if u == "percent":
                return f"{val:g}%"
            if currency:
                return f"{currency} {_compact_num(val)}"
            return _compact_num(val)
    sh = (shares_str or "").strip()
    if u == "shares" and sh:
        try:
            sh_val = float(sh)
        except ValueError:
            sh_val = None
        if sh_val is not None:
            sh_txt = f"{_compact_num(sh_val)} shares" if abs(sh_val) >= 1e6 else f"{int(round(sh_val)):,} shares"
            st = (strike_str or "").strip()
            if st:
                try:
                    st_val = float(st)
                    st_fmt = f"${st_val:,.2f}".rstrip("0").rstrip(".") if st_val >= 1 else f"${st_val:g}"
                    return f"{sh_txt} @ {st_fmt}"
                except ValueError:
                    pass
            return sh_txt
    return ""


_MULTI_PARTY_AGG_RE = re.compile(
    r"\bnot\s+\w+\s+alone\b|\bcornerstone investors aggregate\b",
    re.IGNORECASE,
)
_PRIMARY_KINDS = {
    "committed", "contract_value", "cap", "facility_available",
    "cost", "drawn_outstanding", "filer_fair_value", "target_mou",
    "placement_at_assumed_price",
}


def pick_headline_amount(flow_type: str, amounts: list) -> dict | None:
    """Pick the most representative current amount row for tooltips and summary cards."""
    cur = [a for a in amounts if a.get("status") == "current"]
    if not cur:
        return None

    def score(a):
        kind = a.get("kind", "")
        unit = a.get("unit", "")
        not_escrow = 0 if kind == "escrow" else 1
        meta_txt = f"{a.get('label', '')} {a.get('cap_basis', '')}"
        not_multi_agg = 0 if _MULTI_PARTY_AGG_RE.search(meta_txt) else 1
        if kind in _PRIMARY_KINDS:
            kind_rank = 3
        elif flow_type == "T5" and unit == "shares":
            kind_rank = 2
        elif kind == "escrow":
            kind_rank = 0
        else:
            kind_rank = 1
        is_money_or_warrant = 1 if (unit in _MONETARY_SYMBOLS or (flow_type == "T5" and unit == "shares")) else 0
        has_val = 1 if a.get("formatted_value") else 0
        try:
            num_val = float(a.get("value") or 0) if unit in _MONETARY_SYMBOLS else 0.0
        except ValueError:
            num_val = 0.0
        return (not_escrow, not_multi_agg, kind_rank, is_money_or_warrant, has_val, num_val)

    return max(cur, key=score)

CIRCULAR_TIERS = ("strict", "broad", "unverified")

# Concise canvas labels for graph readability; full verbatim legal names remain in
# data/entities.csv and are shown in node tooltips and the entity inspector.
DISPLAY_NAMES = {
    "amd": "AMD",
    "cerebras": "Cerebras",
    "chronoscale": "ChronoScale",
    "el-paso-venture": "El Paso Venture",
    "fluidstack": "Fluidstack",
    "fluidstack-usa-ii": "Fluidstack USA II",
    "fs-cs-1": "Abernathy JV",
    "hyperion-spv": "Hyperion SPV",
    "lambda": "Lambda",
    "marvell": "Marvell",
    "meta": "Meta",
    "nebius": "Nebius",
    "north-star-spv": "North Star SPV",
    "nvidia": "NVIDIA",
    "penguin-solutions": "Penguin Solutions",
    "sb-energy": "SB Energy",
    "softbank": "SoftBank",
    "spacex": "SpaceX",
    "unnamed-ai-clouds": "Unnamed AI Clouds",
    "unnamed-customers": "Unnamed Customers",
    "unnamed-ecosystem": "Unnamed Ecosystem",
    "unnamed-supplier": "Unnamed Supplier",
    "valor-equity-partners": "Valor Equity Partners",
}

_ACRONYMS = {"ai", "amd", "gpu", "hpc", "ii", "iii", "iren", "jv", "llc", "lp", "sb", "spv", "tsmc", "usa"}
_LEGAL_SUFFIX_RE = re.compile(
    r"(?:,?\s+(?:Inc\.?|Corp\.?|Corporation|LLC|L\.P\.|Ltd\.?|Holdings|Group))+$",
    re.IGNORECASE,
)


def format_display_name(entity_id: str, raw_name: str) -> str:
    """Return a concise canvas label while preserving verbatim raw_name separately."""
    if entity_id in DISPLAY_NAMES:
        return DISPLAY_NAMES[entity_id]
    text = (raw_name or entity_id).strip()
    if text == entity_id and "-" in text:
        return " ".join(w.upper() if w.lower() in _ACRONYMS else w.capitalize() for w in text.split("-"))
    cleaned = re.sub(r"\s*\([^)]*\)", "", text).strip()
    cleaned = _LEGAL_SUFFIX_RE.sub("", cleaned).strip(" ,")
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned or text

LAYER_BY_FLOW = {code: layer["id"] for layer in LAYERS for code in layer["codes"]}

DATA_FILES = [
    "data/companies.csv",
    "data/entities.csv",
    "data/relationships.csv",
    "data/amounts.csv",
    "data/evidence.csv",
    "data/events.csv",
    "raw/manifest.tsv",
]


def read_csv(path, delimiter=","):
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter=delimiter))


def compute_fingerprint(root):
    """Deterministic SHA-256 fingerprint over the sorted input data + manifest files."""
    h = hashlib.sha256()
    for rel in DATA_FILES:
        full = os.path.join(root, rel)
        h.update(rel.encode("utf-8") + b"\x00")
        if os.path.exists(full):
            with open(full, "rb") as f:
                h.update(f.read())
        h.update(b"\x00")
    return h.hexdigest()


def effective_date(rel, tie_amounts, tie_evidence):
    """Earliest verifiable date for timeline snapshot filtering (ISO YYYY-MM-DD)."""
    candidates = []
    for k in ("signed_date", "closed_date"):
        v = rel.get(k, "")
        if v and v != "unknown" and len(v) == 10:
            candidates.append(v)
    if candidates:
        return min(candidates)
    for ev in tie_evidence:
        v = ev.get("published", "")
        if v and v != "unknown" and len(v) == 10:
            candidates.append(v)
    if candidates:
        return min(candidates)
    for amt in tie_amounts:
        v = amt.get("as_of", "")
        if v and v != "unknown" and len(v) == 10:
            candidates.append(v)
    if candidates:
        return min(candidates)
    return rel.get("first_recorded", "")


def build_payload(root, commit=""):
    """Build the JSON-serializable graph payload strictly from checked-in CSVs and raw/manifest.tsv."""
    required = [
        os.path.join(root, "data", "entities.csv"),
        os.path.join(root, "data", "relationships.csv"),
    ]
    missing = [os.path.relpath(p, root) for p in required if not os.path.exists(p)]
    if missing:
        raise FileNotFoundError(f"missing required dataset file(s): {', '.join(missing)}")

    companies_rows = read_csv(os.path.join(root, "data", "companies.csv"))
    entities_rows = read_csv(os.path.join(root, "data", "entities.csv"))
    rels_rows = read_csv(os.path.join(root, "data", "relationships.csv"))
    amts_rows = read_csv(os.path.join(root, "data", "amounts.csv"))
    evs_rows = read_csv(os.path.join(root, "data", "evidence.csv"))
    events_rows = read_csv(os.path.join(root, "data", "events.csv"))
    manifest_rows = read_csv(os.path.join(root, "raw", "manifest.tsv"), delimiter="\t")

    manifest_by_file = {r["file"]: r for r in manifest_rows}
    company_by_id = {r["entity_id"]: r for r in companies_rows}

    amts_by_tie = collections.defaultdict(list)
    for a in amts_rows:
        unit = a.get("unit", "")
        value = a.get("value", "")
        shares = a.get("shares", "")
        strike = a.get("strike", "")
        kind = a["kind"]
        amts_by_tie[a["tie_id"]].append({
            "amount_id": a["amount_id"],
            "label": a["label"],
            "currency": a["currency"],
            "unit": unit,
            "value": value,
            "shares": shares,
            "strike": strike,
            "cap_basis": a.get("cap_basis", ""),
            "formatted_value": format_amount_headline(value, unit, a["currency"], shares, strike),
            "value_text": a["value_text"],
            "kind": kind,
            "kind_label": KIND_LABELS.get(kind, kind.replace("_", " ")),
            "as_of": a["as_of"],
            "status": a["status"],
            "superseded_by": a["superseded_by"],
            "is_computed": a["is_computed"] == "true",
            "formula": a["formula"],
            "notes": a["notes"],
        })

    evs_by_tie = collections.defaultdict(list)
    for e in evs_rows:
        rp = e["raw_path"]
        rel = rp[len("raw/"):] if rp.startswith("raw/") else rp
        mrow = manifest_by_file.get(rel, {})
        source_url = mrow.get("address", "")
        if not source_url and e["accession_or_url"].startswith(("http://", "https://")):
            source_url = e["accession_or_url"]
        evs_by_tie[e["tie_id"]].append({
            "evidence_id": e["evidence_id"],
            "amount_id": e["amount_id"],
            "source_doc": e["source_doc"],
            "accession_or_url": e["accession_or_url"],
            "raw_path": rp,
            "raw_sha256": e["raw_sha256"],
            "source_url": source_url,
            "source_class": e["source_class"],
            "published": e["published"],
            "as_of": e["as_of"],
            "recorded": e["recorded"],
            "status": e["status"],
            "quote": e["quote"],
            "date_text": e.get("date_text", ""),
            "verified": e["verified"] == "true",
        })

    events_by_tie = collections.defaultdict(list)
    for ev in events_rows:
        events_by_tie[ev["tie_id"]].append({
            "event_id": ev["event_id"],
            "amount_id": ev["amount_id"],
            "event_date": ev["event_date"],
            "recorded_date": ev["recorded_date"],
            "field_changed": ev["field_changed"],
            "old": ev["old"],
            "new": ev["new"],
            "note": ev["note"],
        })

    entity_display_names = {
        e["entity_id"]: format_display_name(e["entity_id"], e["name"])
        for e in entities_rows
    }

    # Compute circular pair metadata directly from circular_pair_id column (verified by tools/circular.py).
    pair_map = {}
    node_circular = collections.defaultdict(lambda: {"strict": set(), "broad": set(), "unverified": set()})
    tie_degree = collections.Counter()
    out_degree = collections.Counter()
    in_degree = collections.Counter()

    edges = []
    for r in rels_rows:
        tid = r["tie_id"]
        giver = r["giver_id"]
        receiver = r["receiver_id"]
        intermediaries = [x for x in r["intermediary_ids"].split(";") if x]
        tie_degree[giver] += 1
        tie_degree[receiver] += 1
        out_degree[giver] += 1
        in_degree[receiver] += 1
        for mid in intermediaries:
            tie_degree[mid] += 1

        cpid = r["circular_pair_id"]
        cp_tier = ""
        if cpid:
            if cpid.endswith(":strict"):
                cp_tier = "strict"
            elif cpid.endswith(":broad"):
                cp_tier = "broad"
            elif cpid.endswith(":unverified"):
                cp_tier = "unverified"
            if cpid not in pair_map:
                pair_map[cpid] = {
                    "id": cpid,
                    "tier": cp_tier,
                    "entities": sorted({giver, receiver}),
                    "tie_ids": [],
                }
            pair_map[cpid]["tie_ids"].append(tid)
            if cp_tier:
                node_circular[giver][cp_tier].add(cpid)
                node_circular[receiver][cp_tier].add(cpid)

        tie_amts = amts_by_tie[tid]
        tie_evs = evs_by_tie[tid]
        eff_date = effective_date(r, tie_amts, tie_evs)
        g_disp = entity_display_names.get(giver, giver)
        r_disp = entity_display_names.get(receiver, receiver)
        ft = r["flow_type"]
        action_map = FLOW_ACTIONS_PLURAL if giver in _PLURAL_ENTITY_IDS else FLOW_ACTIONS
        action_tmpl = action_map.get(ft, "{giver} → {receiver}")
        prefix = _UNEXECUTED_PREFIX.get(r["status"], "")
        plain_summary = prefix + action_tmpl.format(giver=g_disp, receiver=r_disp)
        headline_amt = pick_headline_amount(ft, tie_amts)

        edges.append({
            "tie_id": tid,
            "giver_id": giver,
            "receiver_id": receiver,
            "intermediary_ids": intermediaries,
            "flow_type": ft,
            "flow_label": FLOW_LABELS.get(ft, ft),
            "plain_summary": plain_summary,
            "layer": LAYER_BY_FLOW.get(ft, "equity"),
            "bought": r["bought"],
            "status": r["status"],
            "status_label": STATUS_LABELS.get(r["status"], r["status"]),
            "deal_verb": r["deal_verb"],
            "press_verb": r["press_verb"],
            "signed_date": r["signed_date"],
            "closed_date": r["closed_date"],
            "first_recorded": r["first_recorded"],
            "last_primary_read": r["last_primary_read"],
            "effective_date": eff_date,
            "source_class": r["source_class"],
            "verified": r["verified"] == "true",
            "funds_class": r["funds_class"],
            "circular_pair_id": cpid,
            "circular_tier": cp_tier,
            "notes": r["notes"],
            "headline_amount": headline_amt,
            "amounts": tie_amts,
            "evidence": tie_evs,
            "events": events_by_tie[tid],
        })

    # Order circular pairs strict-first (rules/circular.md), then broad, then unverified, then alphabetically.
    tier_order = {"strict": 0, "broad": 1, "unverified": 2}
    circular_pairs = sorted(
        pair_map.values(),
        key=lambda p: (tier_order.get(p["tier"], 3), p["id"]),
    )

    nodes = []
    for e in entities_rows:
        eid = e["entity_id"]
        dname = entity_display_names[eid]
        comp = company_by_id.get(eid, {})
        strict_pairs = sorted(node_circular[eid]["strict"])
        broad_pairs = sorted(node_circular[eid]["broad"])
        unverified_pairs = sorted(node_circular[eid]["unverified"])
        ring = "strict" if strict_pairs else ("broad" if broad_pairs else ("unverified" if unverified_pairs else ""))
        nodes.append({
            "id": eid,
            "name": e["name"],
            "display_name": dname,
            "kind": e["kind"],
            "ticker": e["ticker"],
            "cik": e["cik"],
            "tracked": e["tracked"] == "true",
            "category": comp.get("category", ""),
            "list_membership": e["list_membership"],
            "notes": e["notes"],
            "tie_count": tie_degree[eid],
            "out_count": out_degree[eid],
            "in_count": in_degree[eid],
            "strict_pairs": strict_pairs,
            "broad_pairs": broad_pairs,
            "unverified_pairs": unverified_pairs,
            "circular_ring": ring,
        })

    # Attach display names to circular pairs for quick-focus chips.
    for p in circular_pairs:
        p["entity_names"] = [entity_display_names.get(eid, eid) for eid in p["entities"]]
        p["label"] = " ↔ ".join(p["entity_names"])

    dates = sorted({e["effective_date"] for e in edges if e["effective_date"]})
    verified_ties = sum(1 for e in edges if e["verified"])
    unverified_ties = len(edges) - verified_ties
    strict_count = sum(1 for p in circular_pairs if p["tier"] == "strict")
    broad_count = sum(1 for p in circular_pairs if p["tier"] == "broad")
    unverified_pair_count = sum(1 for p in circular_pairs if p["tier"] == "unverified")

    return {
        "meta": {
            "fingerprint": compute_fingerprint(root),
            "commit": commit,
            "tracked_companies_total": len(companies_rows),
            "entity_count": len(nodes),
            "tie_count": len(edges),
            "verified_ties": verified_ties,
            "unverified_ties": unverified_ties,
            "amount_count": len(amts_rows),
            "evidence_count": len(evs_rows),
            "event_count": len(events_rows),
            "strict_pair_count": strict_count,
            "broad_pair_count": broad_count,
            "unverified_pair_count": unverified_pair_count,
            "dates": dates,
        },
        "layers": LAYERS,
        "circular_pairs": circular_pairs,
        "nodes": nodes,
        "edges": edges,
    }


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>AI Circular Financing Network</title>
<style>
  :root {
    --bg: #070d19;
    --panel: #0f172a;
    --card: #131f36;
    --card-hover: #1a2946;
    --border: #1f2e4d;
    --border-strong: #334770;
    --text: #e2e8f0;
    --muted: #94a3b8;
    --dim: #64748b;
    --accent: #38bdf8;
    --strict: #f43f5e;
    --broad: #f59e0b;
    --ok: #10b981;
    --warn: #f59e0b;
  }
  * { box-sizing: border-box; }
  html, body {
    margin: 0; padding: 0; height: 100%; overflow: hidden;
    background: var(--bg); color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, Roboto, Helvetica, Arial, sans-serif;
    font-size: 13px; line-height: 1.45;
  }
  .app {
    display: grid;
    grid-template-rows: auto 1fr;
    height: 100vh;
    width: 100vw;
  }
  header {
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
    gap: 10px 16px;
    padding: 10px 16px;
    background: var(--panel);
    border-bottom: 1px solid var(--border);
    z-index: 20;
  }
  .brand { display: flex; align-items: center; gap: 12px; }
  .brand h1 { margin: 0; font-size: 15px; font-weight: 700; letter-spacing: -0.01em; color: #f8fafc; }
  .brand .sub { font-size: 11px; color: var(--muted); font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
  .kpis { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
  .pill {
    display: inline-flex; align-items: center; gap: 5px;
    padding: 3px 8px; border-radius: 999px;
    background: var(--card); border: 1px solid var(--border);
    font-size: 11px; font-weight: 600; color: var(--text); white-space: nowrap;
  }
  .pill.strict { border-color: rgba(244,63,94,0.5); color: #fda4af; background: rgba(244,63,94,0.12); }
  .pill.broad { border-color: rgba(245,158,11,0.5); color: #fcd34d; background: rgba(245,158,11,0.12); }
  .pill.muted { color: var(--muted); font-weight: 500; }

  .toolbar { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .seg {
    display: inline-flex; background: var(--bg); border: 1px solid var(--border);
    border-radius: 7px; padding: 2px;
  }
  .seg button {
    border: 0; background: transparent; color: var(--muted);
    padding: 4px 10px; border-radius: 5px; cursor: pointer; font-size: 12px; font-weight: 600;
  }
  .seg button.active { background: #1e293b; color: #f8fafc; }
  select, input[type="search"] {
    background: var(--bg); color: var(--text); border: 1px solid var(--border);
    border-radius: 6px; padding: 5px 8px; font-size: 12px; outline: none;
  }
  select:focus, input[type="search"]:focus { border-color: var(--accent); }
  .btn {
    background: var(--card); color: var(--text); border: 1px solid var(--border);
    border-radius: 6px; padding: 5px 9px; font-size: 12px; font-weight: 600; cursor: pointer;
  }
  .btn:hover { background: var(--card-hover); border-color: var(--border-strong); }

  .workspace {
    display: grid;
    grid-template-columns: 272px 1fr 370px;
    min-height: 0;
    height: 100%;
  }
  aside.left, aside.right {
    background: var(--panel);
    overflow-y: auto;
    padding: 12px 14px;
    min-height: 0;
  }
  aside.left { border-right: 1px solid var(--border); }
  aside.right { border-left: 1px solid var(--border); }

  .section { margin-bottom: 14px; padding-bottom: 12px; border-bottom: 1px solid var(--border); }
  .section:last-child { border-bottom: 0; margin-bottom: 0; }
  .sec-head {
    display: flex; align-items: center; justify-content: space-between;
    margin-bottom: 8px;
  }
  .sec-title {
    font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.06em;
    color: var(--muted);
  }
  .link-btn {
    background: none; border: 0; color: var(--accent); cursor: pointer; font-size: 11px; padding: 0;
  }
  .link-btn:hover { text-decoration: underline; }

  .layer-item {
    display: flex; align-items: center; justify-content: space-between;
    padding: 4px 6px; border-radius: 5px; cursor: pointer; user-select: none;
  }
  .layer-item:hover { background: rgba(255,255,255,0.03); }
  .layer-left { display: flex; align-items: center; gap: 8px; }
  .swatch { width: 10px; height: 10px; border-radius: 3px; flex-shrink: 0; }
  .layer-codes { font-size: 10px; color: var(--dim); font-family: ui-monospace, monospace; }
  .layer-count { font-size: 11px; color: var(--muted); font-family: ui-monospace, monospace; }

  .filter-row { display: flex; flex-direction: column; gap: 6px; }
  .filter-row label { font-size: 11px; color: var(--muted); display: flex; justify-content: space-between; }
  input[type="range"] { width: 100%; accent-color: var(--accent); }

  .legend { display: flex; flex-direction: column; gap: 6px; font-size: 11px; color: var(--muted); }
  .leg-row { display: flex; align-items: center; gap: 8px; }
  .leg-icon { width: 24px; height: 14px; flex-shrink: 0; }
  .integrity-note {
    font-size: 11px; color: var(--muted); background: rgba(56,189,248,0.07);
    border: 1px solid rgba(56,189,248,0.25); border-radius: 6px; padding: 8px 9px;
  }

  main.stage {
    position: relative;
    background: radial-gradient(circle at 50% 45%, #0f1b33 0%, #070d19 72%);
    overflow: hidden;
    min-width: 0;
  }
  svg#graph { width: 100%; height: 100%; display: block; cursor: grab; }
  svg#graph:active { cursor: grabbing; }
  .canvas-controls {
    position: absolute; bottom: 14px; left: 14px; display: flex; gap: 6px; z-index: 10;
  }
  .pair-bar {
    position: absolute; top: 10px; left: 12px; right: 12px;
    display: flex; flex-wrap: wrap; gap: 6px; pointer-events: none; z-index: 10;
  }
  .pair-chip {
    pointer-events: auto;
    display: inline-flex; align-items: center; gap: 5px;
    padding: 4px 9px; border-radius: 999px; font-size: 11px; font-weight: 600;
    cursor: pointer; border: 1px solid var(--border-strong);
    background: rgba(15, 23, 42, 0.88); color: var(--text); backdrop-filter: blur(6px);
  }
  .pair-chip:hover { background: var(--card-hover); }
  .pair-chip.active { border-color: var(--accent); box-shadow: 0 0 0 1px var(--accent); }
  .pair-dot { width: 7px; height: 7px; border-radius: 50%; }
  .pair-dot.strict { background: var(--strict); }
  .pair-dot.broad { background: var(--broad); }
  .pair-dot.unverified { background: #94a3b8; }

  .tooltip {
    position: absolute; pointer-events: none; z-index: 30;
    max-width: 340px; padding: 10px 12px; border-radius: 8px;
    background: rgba(9, 15, 29, 0.97); border: 1px solid var(--border-strong);
    box-shadow: 0 10px 28px rgba(0,0,0,0.55);
    font-size: 12px; display: none;
  }
  .tooltip .tt-title { font-weight: 700; color: #f8fafc; margin-bottom: 3px; display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
  .tooltip .tt-dot { width: 8px; height: 8px; border-radius: 50%; flex: 0 0 auto; display: inline-block; }
  .tooltip .tt-summary { font-size: 12px; color: #e2e8f0; margin-bottom: 3px; }
  .tooltip .tt-meta { font-size: 11px; color: var(--muted); }
  .tooltip .tt-amt { margin-top: 6px; padding-top: 6px; border-top: 1px solid rgba(148,163,184,0.18); font-size: 11.5px; color: #cbd5e1; }
  .tooltip .tt-val { font-size: 14px; font-weight: 700; color: #f8fafc; }
  .tooltip .tt-cta { margin-top: 6px; font-size: 10.5px; color: var(--dim); }

  .card {
    background: var(--card); border: 1px solid var(--border);
    border-radius: 8px; padding: 10px 11px; margin-bottom: 9px;
  }
  .card.clickable { cursor: pointer; }
  .card.clickable:hover { background: var(--card-hover); border-color: var(--border-strong); }
  .badges { display: flex; flex-wrap: wrap; gap: 5px; margin: 6px 0; }
  .badge {
    display: inline-flex; align-items: center; padding: 2px 7px; border-radius: 4px;
    font-size: 10px; font-weight: 700; letter-spacing: 0.02em; text-transform: uppercase;
    background: #1e293b; color: #cbd5e1; border: 1px solid var(--border-strong);
  }
  .badge.strict { background: rgba(244,63,94,0.16); color: #fda4af; border-color: rgba(244,63,94,0.45); }
  .badge.broad { background: rgba(245,158,11,0.16); color: #fcd34d; border-color: rgba(245,158,11,0.45); }
  .badge.unverified { background: rgba(148,163,184,0.16); color: #cbd5e1; border-color: rgba(148,163,184,0.45); }
  .badge.ok { background: rgba(16,185,129,0.15); color: #6ee7b7; border-color: rgba(16,185,129,0.4); }
  .badge.warn { background: rgba(245,158,11,0.14); color: #fde68a; border-color: rgba(245,158,11,0.35); }
  .badge.kind { background: rgba(56,189,248,0.14); color: #7dd3fc; border-color: rgba(56,189,248,0.35); text-transform: none; font-family: ui-monospace, monospace; }

  .kv { display: grid; grid-template-columns: 108px 1fr; gap: 4px 8px; font-size: 12px; margin: 6px 0; }
  .kv .k { color: var(--muted); }
  .kv .v { color: var(--text); word-break: break-word; }
  .quote {
    margin: 6px 0; padding: 6px 8px; border-left: 2px solid var(--accent);
    background: rgba(15,23,42,0.7); color: #cbd5e1; font-size: 11px; font-style: italic;
  }
  .mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 11px; }
  a.src-link {
    display: inline-flex; align-items: center; gap: 4px;
    color: var(--accent); text-decoration: none; font-weight: 600; font-size: 11px;
  }
  a.src-link:hover { text-decoration: underline; }
  .entity-link {
    background: rgba(56,189,248,0.12); color: #bae6fd; border: 1px solid rgba(56,189,248,0.3);
    border-radius: 4px; padding: 1px 6px; font-size: 12px; font-weight: 600; cursor: pointer;
  }
  .entity-link:hover { background: rgba(56,189,248,0.22); }
  details { margin-top: 6px; }
  summary { cursor: pointer; color: var(--muted); font-size: 11px; font-weight: 600; }

  .node-label {
    fill: #e2e8f0; font-size: 11px; font-weight: 600; pointer-events: none;
    text-shadow: 0 1px 4px #020617, 0 0 8px #020617;
  }
  .edge-hit { fill: none; stroke: transparent; stroke-width: 14; cursor: pointer; }
  .edge-line { fill: none; pointer-events: none; transition: opacity 0.15s; }
  .edge-hatch { fill: none; pointer-events: none; stroke-dasharray: 2, 5; opacity: 0.7; }
  .bridge-line { fill: none; stroke: #64748b; stroke-width: 1.2; stroke-dasharray: 3, 3; opacity: 0.55; pointer-events: none; }

  @media (max-width: 1120px) {
    .workspace { grid-template-columns: 230px 1fr 310px; }
  }
  @media (max-width: 860px) {
    html, body { overflow: auto; }
    .app { height: auto; min-height: 100vh; }
    .workspace { grid-template-columns: 1fr; grid-template-rows: auto 560px auto; }
    aside.left, aside.right { border: 0; border-bottom: 1px solid var(--border); }
  }
</style>
</head>
<body>
<div class="app">
  <header>
    <div class="brand">
      <div>
        <h1>AI Circular Financing Network</h1>
        <div class="sub" id="record-meta"></div>
      </div>
    </div>
    <div class="kpis" id="kpi-pills"></div>
    <div class="toolbar">
      <div class="seg" role="group" aria-label="View mode">
        <button id="mode-whole" class="active" type="button">Whole Network</button>
        <button id="mode-focus" type="button">Company Focus</button>
      </div>
      <select id="company-select" aria-label="Focus company"></select>
      <input id="search-input" type="search" placeholder="Search company or tie ID..." aria-label="Search" />
      <button id="reset-btn" class="btn" type="button">Reset</button>
    </div>
  </header>

  <div class="workspace">
    <aside class="left">
      <div class="section">
        <div class="sec-head">
          <span class="sec-title">Flow Layers</span>
          <span>
            <button class="link-btn" id="layers-all" type="button">All</button>
            ·
            <button class="link-btn" id="layers-none" type="button">None</button>
          </span>
        </div>
        <div id="layer-list"></div>
      </div>

      <div class="section">
        <div class="sec-head"><span class="sec-title">Filters</span></div>
        <div class="filter-row">
          <label for="circular-filter">Circular scope</label>
          <select id="circular-filter">
            <option value="all">All ties</option>
            <option value="circular">Circular pairs only (strict + broad)</option>
            <option value="strict">Strict circular pairs only</option>
          </select>

          <label for="verified-filter">Verification status</label>
          <select id="verified-filter">
            <option value="all">All (verified &amp; unverified)</option>
            <option value="verified">Verified only</option>
            <option value="unverified">Unverified only</option>
          </select>

          <label for="date-slider">
            <span>Snapshot as of</span>
            <span class="mono" id="date-label">Latest</span>
          </label>
          <input id="date-slider" type="range" min="0" max="0" value="0" />
        </div>
      </div>

      <div class="section">
        <div class="sec-head"><span class="sec-title">Visual Legend</span></div>
        <div class="legend">
          <div class="leg-row">
            <svg class="leg-icon" viewBox="0 0 24 14"><circle cx="12" cy="7" r="5" fill="#38bdf8" stroke="#e2e8f0" stroke-width="1.2"/></svg>
            <span>Tracked company (sized by tie count)</span>
          </div>
          <div class="leg-row">
            <svg class="leg-icon" viewBox="0 0 24 14"><circle cx="12" cy="7" r="5" fill="#070d19" stroke="#94a3b8" stroke-width="1.8"/></svg>
            <span>Outside counterparty</span>
          </div>
          <div class="leg-row">
            <svg class="leg-icon" viewBox="0 0 24 14"><rect x="7" y="2" width="10" height="10" rx="1.5" fill="#1e293b" stroke="#f59e0b" stroke-width="1.6"/></svg>
            <span>SPV / lessor vehicle</span>
          </div>
          <div class="leg-row">
            <svg class="leg-icon" viewBox="0 0 24 14"><circle cx="12" cy="7" r="6" fill="none" stroke="#f43f5e" stroke-width="1.8"/><circle cx="12" cy="7" r="3" fill="#38bdf8"/></svg>
            <span>Solid ring: <strong>:strict</strong> circular pair</span>
          </div>
          <div class="leg-row">
            <svg class="leg-icon" viewBox="0 0 24 14"><circle cx="12" cy="7" r="6" fill="none" stroke="#f59e0b" stroke-width="1.8" stroke-dasharray="2.5,2"/><circle cx="12" cy="7" r="3" fill="#38bdf8"/></svg>
            <span>Dotted ring: <strong>:broad</strong> circular pair</span>
          </div>
          <div class="leg-row">
            <svg class="leg-icon" viewBox="0 0 24 14"><line x1="2" y1="7" x2="22" y2="7" stroke="#94a3b8" stroke-width="2" stroke-dasharray="5,3"/></svg>
            <span>Dashed: talks / MoU / announced</span>
          </div>
          <div class="leg-row">
            <svg class="leg-icon" viewBox="0 0 24 14"><line x1="2" y1="7" x2="22" y2="7" stroke="#94a3b8" stroke-width="2"/><line x1="2" y1="7" x2="22" y2="7" stroke="#070d19" stroke-width="2" stroke-dasharray="2,4"/></svg>
            <span id="unverified-legend">Hatched: unverified row</span>
          </div>
        </div>
      </div>

      <div class="integrity-note">
        <strong>Domain Integrity (rules/amounts.md):</strong>
        Node sizes reflect tie counts only—incompatible amount <code>kind</code>s (credit caps, drawn debt, equity, cloud commitments) are never summed. Click any edge to inspect verbatim filing text and primary source links.
      </div>
    </aside>

    <main class="stage">
      <div class="pair-bar" id="pair-bar"></div>
      <svg id="graph" role="img" aria-label="Interactive AI Circular Financing Network Graph">
        <defs id="svg-defs"></defs>
        <g id="viewport">
          <g id="bridges-layer"></g>
          <g id="edges-layer"></g>
          <g id="nodes-layer"></g>
          <g id="labels-layer"></g>
        </g>
      </svg>
      <div class="canvas-controls">
        <button class="btn" id="zoom-in" type="button" title="Zoom in">+</button>
        <button class="btn" id="zoom-out" type="button" title="Zoom out">−</button>
        <button class="btn" id="zoom-fit" type="button" title="Fit graph to view">Fit</button>
      </div>
      <div class="tooltip" id="tooltip"></div>
    </main>

    <aside class="right" id="inspector"></aside>
  </div>
</div>

<script id="graph-data" type="application/json">__GRAPH_JSON__</script>
<script>
(function() {
  "use strict";
  const DATA = JSON.parse(document.getElementById("graph-data").textContent);
  const LAYER_COLOR = Object.fromEntries(DATA.layers.map(l => [l.id, l.color]));
  const NODE_BY_ID = Object.fromEntries(DATA.nodes.map(n => [n.id, n]));
  const EDGE_BY_ID = Object.fromEntries(DATA.edges.map(e => [e.tie_id, e]));

  const state = {
    mode: "whole", // "whole" | "focus"
    focusEntity: "anthropic",
    activePairId: null,
    selectedType: null, // "node" | "edge" | null
    selectedId: null,
    enabledLayers: new Set(DATA.layers.map(l => l.id)),
    circularFilter: "all",
    verifiedFilter: "all",
    dateIndex: DATA.meta.dates.length, // length == "Latest (All)"
    search: "",
    transform: { x: 0, y: 0, k: 1 },
    positions: {},
  };

  // Seeded PRNG (mulberry32) so layout is 100% deterministic.
  function mulberry32(seed) {
    let a = seed >>> 0;
    return function() {
      a |= 0; a = (a + 0x6D2B79F5) | 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function escapeHtml(s) {
    return String(s ?? "").replace(/[&<>"']/g, c => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;"
    }[c]));
  }

  function nodeRadius(n) {
    if (n.kind === "spv" || n.kind === "lessor") return 11;
    return Math.min(24, 8 + Math.sqrt(Math.max(1, n.tie_count)) * 3.8);
  }

  // Compute deterministic force-directed layout for whole network.
  function computeWholeLayout() {
    const rand = mulberry32(42026);
    const W = 1000, H = 720, cx = W / 2, cy = H / 2;
    const pos = {};
    const vel = {};
    const sortedNodes = [...DATA.nodes].sort((a, b) => b.tie_count - a.tie_count || a.id.localeCompare(b.id));
    sortedNodes.forEach((n, i) => {
      const angle = (i / sortedNodes.length) * Math.PI * 2;
      const ring = i === 0 ? 18 : (n.circular_ring ? 155 : 275 + (i % 3) * 42);
      pos[n.id] = { x: cx + Math.cos(angle) * ring + (rand() - 0.5) * 16, y: cy + Math.sin(angle) * ring + (rand() - 0.5) * 16 };
      vel[n.id] = { x: 0, y: 0 };
    });

    // Build undirected unique links including intermediary bridges.
    const linkPairs = [];
    const seen = new Set();
    const addLink = (a, b, dist, strength) => {
      if (!pos[a] || !pos[b] || a === b) return;
      const k = a < b ? a + "|" + b : b + "|" + a;
      if (seen.has(k)) return;
      seen.add(k);
      linkPairs.push({ a, b, dist, strength });
    };
    DATA.edges.forEach(e => {
      const dist = e.circular_pair_id ? 170 : 210;
      addLink(e.giver_id, e.receiver_id, dist, e.circular_pair_id ? 0.045 : 0.025);
      e.intermediary_ids.forEach(m => {
        addLink(e.giver_id, m, 115, 0.05);
        addLink(m, e.receiver_id, 115, 0.05);
      });
    });

    const ids = sortedNodes.map(n => n.id);
    for (let iter = 0; iter < 320; iter++) {
      // Repulsion
      for (let i = 0; i < ids.length; i++) {
        for (let j = i + 1; j < ids.length; j++) {
          const a = pos[ids[i]], b = pos[ids[j]];
          let dx = b.x - a.x, dy = b.y - a.y;
          let d2 = dx * dx + dy * dy + 0.01;
          const d = Math.sqrt(d2);
          const minSep = nodeRadius(NODE_BY_ID[ids[i]]) + nodeRadius(NODE_BY_ID[ids[j]]) + 68;
          const force = (16500 / d2) + (d < minSep ? (minSep - d) * 0.45 : 0);
          const fx = (dx / d) * force, fy = (dy / d) * force;
          vel[ids[i]].x -= fx; vel[ids[i]].y -= fy;
          vel[ids[j]].x += fx; vel[ids[j]].y += fy;
        }
      }
      // Springs
      for (const l of linkPairs) {
        const a = pos[l.a], b = pos[l.b];
        const dx = b.x - a.x, dy = b.y - a.y;
        const d = Math.sqrt(dx * dx + dy * dy) || 1;
        const f = (d - l.dist) * l.strength;
        const fx = (dx / d) * f, fy = (dy / d) * f;
        vel[l.a].x += fx; vel[l.a].y += fy;
        vel[l.b].x -= fx; vel[l.b].y -= fy;
      }
      // Gentle center gravity
      for (const id of ids) {
        vel[id].x += (cx - pos[id].x) * 0.008;
        vel[id].y += (cy - pos[id].y) * 0.008;
        vel[id].x *= 0.82; vel[id].y *= 0.82;
        pos[id].x += vel[id].x; pos[id].y += vel[id].y;
      }
    }
    return pos;
  }

  function computeFocusLayout(centerId, visibleEdges) {
    const cx = 500, cy = 360;
    const pos = {};
    pos[centerId] = { x: cx, y: cy };
    const neighbors = new Set();
    visibleEdges.forEach(e => {
      if (e.giver_id === centerId) neighbors.add(e.receiver_id);
      if (e.receiver_id === centerId) neighbors.add(e.giver_id);
      if (e.giver_id === centerId || e.receiver_id === centerId) {
        e.intermediary_ids.forEach(m => neighbors.add(m));
      } else if (e.intermediary_ids.includes(centerId)) {
        neighbors.add(e.giver_id); neighbors.add(e.receiver_id);
      }
    });
    const list = [...neighbors].sort((a, b) => {
      const na = NODE_BY_ID[a], nb = NODE_BY_ID[b];
      const ra = na.circular_ring === "strict" ? 0 : na.circular_ring === "broad" ? 1 : 2;
      const rb = nb.circular_ring === "strict" ? 0 : nb.circular_ring === "broad" ? 1 : 2;
      return ra - rb || nb.tie_count - na.tie_count || a.localeCompare(b);
    });
    const R = Math.max(210, Math.min(290, 140 + list.length * 14));
    list.forEach((id, i) => {
      const angle = -Math.PI / 2 + (i / Math.max(1, list.length)) * Math.PI * 2;
      pos[id] = { x: cx + Math.cos(angle) * R, y: cy + Math.sin(angle) * R };
    });
    return pos;
  }

  const wholePositions = computeWholeLayout();
  state.positions = Object.fromEntries(Object.entries(wholePositions).map(([k, v]) => [k, { ...v }]));

  function getFilteredEdges() {
    const maxDate = state.dateIndex < DATA.meta.dates.length ? DATA.meta.dates[state.dateIndex] : null;
    const q = state.search.trim().toLowerCase();
    return DATA.edges.filter(e => {
      if (!state.enabledLayers.has(e.layer)) return false;
      if (state.circularFilter === "circular" && !e.circular_pair_id) return false;
      if (state.circularFilter === "strict" && e.circular_tier !== "strict") return false;
      if (state.verifiedFilter === "verified" && !e.verified) return false;
      if (state.verifiedFilter === "unverified" && e.verified) return false;
      if (maxDate && e.effective_date && e.effective_date > maxDate) return false;
      if (state.mode === "focus") {
        const f = state.focusEntity;
        if (e.giver_id !== f && e.receiver_id !== f && !e.intermediary_ids.includes(f)) return false;
      }
      if (q) {
        const gn = NODE_BY_ID[e.giver_id];
        const rn = NODE_BY_ID[e.receiver_id];
        const g = ((gn?.display_name || "") + " " + (gn?.name || "")).toLowerCase();
        const r = ((rn?.display_name || "") + " " + (rn?.name || "")).toLowerCase();
        const hit = e.tie_id.toLowerCase().includes(q) || g.includes(q) || r.includes(q) ||
                    e.giver_id.includes(q) || e.receiver_id.includes(q) ||
                    e.flow_type.toLowerCase().includes(q);
        if (!hit) return false;
      }
      return true;
    });
  }

  function getVisibleNodes(edges) {
    if (state.mode === "focus") {
      const ids = new Set([state.focusEntity]);
      edges.forEach(e => {
        ids.add(e.giver_id); ids.add(e.receiver_id);
        e.intermediary_ids.forEach(m => ids.add(m));
      });
      return DATA.nodes.filter(n => ids.has(n.id));
    }
    const q = state.search.trim().toLowerCase();
    if (!q && state.circularFilter === "all" && state.verifiedFilter === "all" && state.dateIndex >= DATA.meta.dates.length) {
      return DATA.nodes;
    }
    const ids = new Set();
    edges.forEach(e => {
      ids.add(e.giver_id); ids.add(e.receiver_id);
      e.intermediary_ids.forEach(m => ids.add(m));
    });
    if (q) {
      DATA.nodes.forEach(n => {
        if (n.display_name.toLowerCase().includes(q) || n.name.toLowerCase().includes(q) || n.id.includes(q) || (n.ticker && n.ticker.toLowerCase().includes(q))) {
          ids.add(n.id);
        }
      });
    }
    return DATA.nodes.filter(n => ids.has(n.id));
  }

  // SVG setup
  const svg = document.getElementById("graph");
  const defs = document.getElementById("svg-defs");
  const viewport = document.getElementById("viewport");
  const bridgesLayer = document.getElementById("bridges-layer");
  const edgesLayer = document.getElementById("edges-layer");
  const nodesLayer = document.getElementById("nodes-layer");
  const labelsLayer = document.getElementById("labels-layer");
  const tooltip = document.getElementById("tooltip");

  function el(tag, attrs = {}) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
    return node;
  }

  function buildArrowMarkers() {
    defs.innerHTML = "";
    const addMarker = (id, color) => {
      const m = el("marker", {
        id, viewBox: "0 -5 10 10", refX: 8.5, refY: 0,
        markerWidth: 6.5, markerHeight: 6.5, orient: "auto", markerUnits: "userSpaceOnUse"
      });
      m.appendChild(el("path", { d: "M0,-4.2L9,0L0,4.2Z", fill: color }));
      defs.appendChild(m);
    };
    DATA.layers.forEach(l => addMarker("arrow-" + l.id, l.color));
    addMarker("arrow-muted", "#64748b");
  }

  function applyTransform() {
    const { x, y, k } = state.transform;
    viewport.setAttribute("transform", `translate(${x.toFixed(2)},${y.toFixed(2)}) scale(${k.toFixed(4)})`);
  }

  function fitToView(visibleNodes) {
    const rect = svg.getBoundingClientRect();
    if (!rect.width || !rect.height || !visibleNodes.length) return;
    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
    visibleNodes.forEach(n => {
      const p = state.positions[n.id];
      if (!p) return;
      minX = Math.min(minX, p.x - 45); maxX = Math.max(maxX, p.x + 45);
      minY = Math.min(minY, p.y - 45); maxY = Math.max(maxY, p.y + 45);
    });
    const padTop = 54, pad = 34;
    const w = Math.max(120, maxX - minX);
    const h = Math.max(120, maxY - minY);
    const k = Math.min(1.65, Math.min((rect.width - pad * 2) / w, (rect.height - padTop - pad) / h));
    state.transform.k = k;
    state.transform.x = (rect.width - w * k) / 2 - minX * k;
    state.transform.y = padTop + (rect.height - padTop - pad - h * k) / 2 - minY * k;
    applyTransform();
  }

  function edgePath(e, idxInGroup, groupLen) {
    const p1 = state.positions[e.giver_id];
    const p2 = state.positions[e.receiver_id];
    if (!p1 || !p2) return "";
    const dx = p2.x - p1.x, dy = p2.y - p1.y;
    const dist = Math.sqrt(dx * dx + dy * dy) || 1;
    const ux = dx / dist, uy = dy / dist;
    const r1 = nodeRadius(NODE_BY_ID[e.giver_id]) + 4;
    const r2 = nodeRadius(NODE_BY_ID[e.receiver_id]) + 8;
    const sx = p1.x + ux * r1, sy = p1.y + uy * r1;
    const ex = p2.x - ux * r2, ey = p2.y - uy * r2;

    // Offset parallel edges along consistent pair normal so opposite directions never collide.
    const flip = e.giver_id < e.receiver_id ? 1 : -1;
    const nx = -uy * flip, ny = ux * flip;
    const centered = idxInGroup - (groupLen - 1) / 2;
    const curve = groupLen === 1 ? 14 * flip : centered * 32;
    const mx = (sx + ex) / 2 + nx * curve;
    const my = (sy + ey) / 2 + ny * curve;
    return `M${sx.toFixed(1)},${sy.toFixed(1)} Q${mx.toFixed(1)},${my.toFixed(1)} ${ex.toFixed(1)},${ey.toFixed(1)}`;
  }

  function showTooltip(evt, html) {
    tooltip.innerHTML = html;
    tooltip.style.display = "block";
    const stageRect = svg.parentElement.getBoundingClientRect();
    const x = Math.min(stageRect.width - 335, Math.max(10, evt.clientX - stageRect.left + 14));
    const y = Math.min(stageRect.height - 140, Math.max(10, evt.clientY - stageRect.top + 14));
    tooltip.style.left = x + "px";
    tooltip.style.top = y + "px";
  }

  function hideTooltip() { tooltip.style.display = "none"; }

  function renderGraph(refit = false) {
    const edges = getFilteredEdges();
    const nodes = getVisibleNodes(edges);
    if (state.mode === "focus") {
      state.positions = computeFocusLayout(state.focusEntity, edges);
    }

    bridgesLayer.innerHTML = "";
    edgesLayer.innerHTML = "";
    nodesLayer.innerHTML = "";
    labelsLayer.innerHTML = "";

    const activePairTies = state.activePairId
      ? new Set((DATA.circular_pairs.find(p => p.id === state.activePairId) || { tie_ids: [] }).tie_ids)
      : null;
    const activePairNodes = state.activePairId
      ? new Set((DATA.circular_pairs.find(p => p.id === state.activePairId) || { entities: [] }).entities)
      : null;

    // Group edges by unordered endpoint pair for curved multi-edges.
    const groups = new Map();
    edges.forEach(e => {
      const k = e.giver_id < e.receiver_id ? e.giver_id + "|" + e.receiver_id : e.receiver_id + "|" + e.giver_id;
      if (!groups.has(k)) groups.set(k, []);
      groups.get(k).push(e);
    });

    // Intermediary vehicle bridges (SPVs/lessors joined to each party).
    edges.forEach(e => {
      e.intermediary_ids.forEach(mid => {
        const pg = state.positions[e.giver_id], pm = state.positions[mid], pr = state.positions[e.receiver_id];
        if (!pg || !pm || !pr) return;
        bridgesLayer.appendChild(el("line", { x1: pg.x, y1: pg.y, x2: pm.x, y2: pm.y, class: "bridge-line" }));
        bridgesLayer.appendChild(el("line", { x1: pm.x, y1: pm.y, x2: pr.x, y2: pr.y, class: "bridge-line" }));
      });
    });

    // Render edges.
    for (const grp of groups.values()) {
      grp.forEach((e, idx) => {
        const d = edgePath(e, idx, grp.length);
        const isGrey = e.status === "ended" || e.status === "superseded";
        const isDashed = e.status === "talks" || e.status === "mou" || e.status === "announced";
        const color = isGrey ? "#64748b" : LAYER_COLOR[e.layer];
        const marker = isGrey ? "url(#arrow-muted)" : `url(#arrow-${e.layer})`;
        const isSelected = state.selectedType === "edge" && state.selectedId === e.tie_id;
        const isPairFocus = activePairTies ? activePairTies.has(e.tie_id) : true;
        const baseWidth = e.circular_pair_id ? 3.2 : 1.75;
        const strokeWidth = isSelected ? baseWidth + 2 : baseWidth;
        const opacity = activePairTies ? (isPairFocus ? 0.96 : 0.14) : (isSelected ? 1 : 0.82);

        const lineAttrs = {
          d, class: "edge-line", stroke: color, "stroke-width": strokeWidth,
          "marker-end": marker, opacity
        };
        if (isDashed) lineAttrs["stroke-dasharray"] = "6,4";
        edgesLayer.appendChild(el("path", lineAttrs));

        // Hatch overlay for verified=false rows.
        if (!e.verified) {
          edgesLayer.appendChild(el("path", {
            d, class: "edge-hatch", stroke: "#070d19", "stroke-width": Math.max(1.5, strokeWidth * 0.7),
            opacity: opacity * 0.85
          }));
        }

        const hit = el("path", { d, class: "edge-hit" });
        hit.addEventListener("mousemove", evt => {
          const curAmts = e.amounts.filter(a => a.status === "current");
          const h = e.headline_amount;
          let amtLine = "";
          if (h) {
            const extra = curAmts.length > 1 ? ` <span style="color:var(--muted);">+${curAmts.length - 1} more</span>` : "";
            const asOf = h.as_of && h.as_of !== "unknown" ? ` · as of ${escapeHtml(h.as_of)}` : "";
            const cleanLbl = h.label.length > 78 ? h.label.slice(0, 77) + "…" : h.label;
            if (h.formatted_value) {
              amtLine = `<div class="tt-amt"><span class="tt-val">${escapeHtml(h.formatted_value)}</span> <span style="color:#7dd3fc;">${escapeHtml(h.kind_label)}</span>${extra}<div class="tt-meta" style="margin-top:2px;">${escapeHtml(cleanLbl)}${asOf}</div></div>`;
            } else {
              amtLine = `<div class="tt-amt"><strong style="color:#7dd3fc;">${escapeHtml(h.kind_label)}</strong>${extra}<div class="tt-meta" style="margin-top:2px;">${escapeHtml(cleanLbl)}${asOf}</div></div>`;
            }
          }
          const circTag = e.circular_tier ? ` · <strong style="color:${e.circular_tier === "strict" ? "#fda4af" : "#fcd34d"}">${escapeHtml(e.circular_tier.toUpperCase())} circular</strong>` : "";
          const ctaText = (e.source_class === "filing" || e.source_class === "filing-derived")
            ? "Click line for verbatim filing quote &amp; original source link"
            : (e.source_class === "press"
              ? "Click line for verbatim press quote &amp; source link"
              : "Click line for verbatim release quote &amp; source link");
          showTooltip(evt, `
            <div class="tt-title"><span class="tt-dot" style="background:${color}"></span><span>${escapeHtml(NODE_BY_ID[e.giver_id].display_name)} → ${escapeHtml(NODE_BY_ID[e.receiver_id].display_name)}</span><span class="mono" style="color:var(--dim); font-weight:500; font-size:10.5px;">${escapeHtml(e.tie_id)}</span></div>
            <div class="tt-summary">${escapeHtml(e.plain_summary)}</div>
            <div class="tt-meta">${escapeHtml(e.status_label)} · ${e.verified ? "Verified" : "Unverified"}${circTag}</div>
            ${amtLine}
            <div class="tt-cta">${ctaText}</div>
          `);
        });
        hit.addEventListener("mouseleave", hideTooltip);
        hit.addEventListener("click", evt => {
          evt.stopPropagation();
          state.selectedType = "edge";
          state.selectedId = e.tie_id;
          renderGraph(false);
          renderInspector();
        });
        edgesLayer.appendChild(hit);
      });
    }

    // Render nodes.
    nodes.forEach(n => {
      const p = state.positions[n.id];
      if (!p) return;
      const r = nodeRadius(n);
      const isSelected = state.selectedType === "node" && state.selectedId === n.id;
      const dimmed = activePairNodes && !activePairNodes.has(n.id);
      const g = el("g", {
        transform: `translate(${p.x.toFixed(1)},${p.y.toFixed(1)})`,
        style: `cursor:pointer; opacity:${dimmed ? 0.22 : 1};`
      });

      // Outer circular-pair ring (solid for strict, dotted for broad, muted dashed for unverified).
      if (n.circular_ring) {
        const ringColor = n.circular_ring === "strict" ? "#f43f5e" : (n.circular_ring === "broad" ? "#f59e0b" : "#94a3b8");
        const ringAttrs = {
          cx: 0, cy: 0, r: r + 5.5, fill: "none",
          stroke: ringColor,
          "stroke-width": isSelected ? 3 : 2.2
        };
        if (n.circular_ring === "broad") ringAttrs["stroke-dasharray"] = "3.5,3";
        else if (n.circular_ring === "unverified") ringAttrs["stroke-dasharray"] = "2,3";
        g.appendChild(el("circle", ringAttrs));
      }

      if (isSelected) {
        g.appendChild(el("circle", { cx: 0, cy: 0, r: r + 9.5, fill: "none", stroke: "#38bdf8", "stroke-width": 1.8, opacity: 0.9 }));
      }

      // Node shape: square for SPV/lessor, filled circle for tracked, hollow circle for outside counterparty.
      if (n.kind === "spv" || n.kind === "lessor") {
        g.appendChild(el("rect", {
          x: -r, y: -r, width: r * 2, height: r * 2, rx: 3,
          fill: "#1e293b", stroke: "#f59e0b", "stroke-width": 2
        }));
      } else if (n.tracked) {
        g.appendChild(el("circle", {
          cx: 0, cy: 0, r,
          fill: n.kind === "private" ? "#0ea5e9" : "#38bdf8",
          "fill-opacity": 0.9,
          stroke: "#f8fafc", "stroke-width": 1.5
        }));
      } else {
        g.appendChild(el("circle", {
          cx: 0, cy: 0, r,
          fill: "#070d19", stroke: "#94a3b8", "stroke-width": 2.2
        }));
      }

      // Drag & click handling
      let dragged = false;
      g.addEventListener("mousedown", evt => {
        if (evt.button !== 0) return;
        evt.stopPropagation();
        dragged = false;
        const startX = evt.clientX, startY = evt.clientY;
        const origX = p.x, origY = p.y;
        const onMove = mv => {
          const dx = (mv.clientX - startX) / state.transform.k;
          const dy = (mv.clientY - startY) / state.transform.k;
          if (Math.abs(dx) > 3 || Math.abs(dy) > 3) dragged = true;
          if (dragged) {
            state.positions[n.id] = { x: origX + dx, y: origY + dy };
            if (state.mode === "whole") wholePositions[n.id] = { x: origX + dx, y: origY + dy };
            renderGraph(false);
          }
        };
        const onUp = () => {
          window.removeEventListener("mousemove", onMove);
          window.removeEventListener("mouseup", onUp);
        };
        window.addEventListener("mousemove", onMove);
        window.addEventListener("mouseup", onUp);
      });

      g.addEventListener("mousemove", evt => {
        const legalSub = n.name !== n.display_name ? `<div class="tt-meta">${escapeHtml(n.name)}</div>` : "";
        showTooltip(evt, `
          <div class="tt-title">${escapeHtml(n.display_name)} ${n.ticker ? `<span class="mono">(${escapeHtml(n.ticker)})</span>` : ""}</div>
          ${legalSub}
          <div class="tt-meta">${n.tracked ? "Tracked" : "Counterparty"} · ${escapeHtml(n.kind)} · <strong>${n.tie_count}</strong> ties (${n.out_count} out, ${n.in_count} in)</div>
          <div class="tt-meta">Click to inspect · Double-click to focus</div>
        `);
      });
      g.addEventListener("mouseleave", hideTooltip);
      g.addEventListener("click", evt => {
        evt.stopPropagation();
        if (dragged) return;
        state.selectedType = "node";
        state.selectedId = n.id;
        renderGraph(false);
        renderInspector();
      });
      g.addEventListener("dblclick", evt => {
        evt.stopPropagation();
        focusCompany(n.id);
      });

      nodesLayer.appendChild(g);

      const lbl = el("text", {
        x: p.x.toFixed(1),
        y: (p.y + r + 15).toFixed(1),
        "text-anchor": "middle",
        class: "node-label",
        opacity: dimmed ? 0.25 : 0.95
      });
      lbl.textContent = n.display_name;
      labelsLayer.appendChild(lbl);
    });

    if (refit) fitToView(nodes);
  }

  function renderInspector() {
    const panel = document.getElementById("inspector");
    if (state.selectedType === "edge" && EDGE_BY_ID[state.selectedId]) {
      const e = EDGE_BY_ID[state.selectedId];
      const giver = NODE_BY_ID[e.giver_id];
      const receiver = NODE_BY_ID[e.receiver_id];
      const curAmounts = e.amounts.filter(a => a.status === "current");
      const oldAmounts = e.amounts.filter(a => a.status !== "current");

      const amountHtml = curAmounts.map(a => `
        <div class="card">
          <div class="badges" style="margin-top:0">
            <span class="badge kind">${escapeHtml(a.kind_label)}</span>
            <span class="badge">${escapeHtml(a.amount_id)}</span>
            ${a.as_of && a.as_of !== "unknown" ? `<span class="badge">as of ${escapeHtml(a.as_of)}</span>` : ""}
          </div>
          ${a.formatted_value ? `<div style="font-size:15px; font-weight:700; color:#f8fafc; margin-bottom:2px;">${escapeHtml(a.formatted_value)}</div>` : ""}
          <div style="font-weight:600; color:#e2e8f0; margin-bottom:3px; font-size:12px;">${escapeHtml(a.label)}</div>
          <div class="quote" style="margin-top:4px;">“${escapeHtml(a.value_text)}”</div>
          ${a.notes ? `<div style="margin-top:5px; font-size:11px; color:var(--muted);">${escapeHtml(a.notes)}</div>` : ""}
        </div>
      `).join("") || `<div class="card" style="color:var(--muted);">No current amount rows.</div>`;

      const oldAmountHtml = oldAmounts.length ? `
        <details>
          <summary>Superseded / historical amounts (${oldAmounts.length})</summary>
          <div style="margin-top:6px;">
            ${oldAmounts.map(a => `
              <div class="card" style="opacity:0.8;">
                <div class="badges" style="margin-top:0">
                  <span class="badge kind">${escapeHtml(a.kind_label)}</span>
                  <span class="badge">${escapeHtml(a.amount_id)} · ${escapeHtml(a.status)}</span>
                  ${a.superseded_by ? `<span class="badge">→ ${escapeHtml(a.superseded_by)}</span>` : ""}
                </div>
                ${a.formatted_value ? `<div style="font-weight:700; color:#f8fafc;">${escapeHtml(a.formatted_value)}</div>` : ""}
                <div style="font-size:12px;">${escapeHtml(a.label)}: ${escapeHtml(a.value_text)}</div>
              </div>
            `).join("")}
          </div>
        </details>
      ` : "";

      const evHtml = e.evidence.map(ev => `
        <div class="card">
          <div class="badges" style="margin-top:0">
            <span class="badge">${escapeHtml(ev.evidence_id)}</span>
            <span class="badge">${escapeHtml(ev.source_class)}</span>
            <span class="badge ${ev.verified ? "ok" : "warn"}">${ev.verified ? "verified" : "unverified"}</span>
            ${ev.published ? `<span class="badge">${escapeHtml(ev.published)}</span>` : ""}
          </div>
          <div style="font-weight:600; color:#f8fafc;">${escapeHtml(ev.source_doc)}</div>
          ${ev.quote ? `<div class="quote">“${escapeHtml(ev.quote)}”</div>` : ""}
          <div class="mono" style="color:var(--dim); margin-top:4px;">${escapeHtml(ev.raw_path)} · sha256:${escapeHtml((ev.raw_sha256 || "").slice(0, 12))}</div>
          ${ev.source_url ? `<div style="margin-top:5px;"><a class="src-link" href="${escapeHtml(ev.source_url)}" target="_blank" rel="noopener noreferrer">${ev.source_class === "press" ? "Open press source ↗" : "Open primary source ↗"}</a></div>` : ""}
        </div>
      `).join("");

      const eventsHtml = e.events.length ? `
        <details>
          <summary>Audit trail events (${e.events.length})</summary>
          <div style="margin-top:6px;">
            ${e.events.map(ev => `
              <div class="card">
                <div class="mono" style="color:var(--muted);">${escapeHtml(ev.event_id)} · ${escapeHtml(ev.event_date)} · ${escapeHtml(ev.field_changed)}</div>
                <div style="font-size:11px; margin-top:3px;">${escapeHtml(ev.old || "—")} → <strong>${escapeHtml(ev.new || "—")}</strong></div>
                ${ev.note ? `<div style="font-size:11px; color:var(--muted); margin-top:2px;">${escapeHtml(ev.note)}</div>` : ""}
              </div>
            `).join("")}
          </div>
        </details>
      ` : "";

      panel.innerHTML = `
        <div class="sec-head">
          <span class="sec-title">Tie Inspector · ${escapeHtml(e.tie_id)}</span>
          <button class="link-btn" id="clear-sel" type="button">Overview</button>
        </div>
        <div style="display:flex; align-items:center; flex-wrap:wrap; gap:6px; margin-bottom:6px;">
          <button class="entity-link" data-entity="${escapeHtml(giver.id)}" type="button">${escapeHtml(giver.display_name)}</button>
          <span style="color:var(--muted); font-weight:700;">→</span>
          <button class="entity-link" data-entity="${escapeHtml(receiver.id)}" type="button">${escapeHtml(receiver.display_name)}</button>
        </div>
        <div style="font-size:12px; color:#cbd5e1; margin-bottom:6px;">${escapeHtml(e.plain_summary)}</div>
        <div class="badges">
          <span class="badge" style="border-color:${LAYER_COLOR[e.layer]}; color:${LAYER_COLOR[e.layer]}">${escapeHtml(e.flow_type)}</span>
          <span class="badge">${escapeHtml(e.status_label)}</span>
          <span class="badge ${e.verified ? "ok" : "warn"}">${e.verified ? "verified" : "unverified"}</span>
          ${e.circular_tier ? `<span class="badge ${e.circular_tier}">${escapeHtml(e.circular_pair_id)}</span>` : ""}
        </div>
        <div class="kv">
          <span class="k">Flow type</span><span class="v">${escapeHtml(e.flow_label)}</span>
          <span class="k">Funds class</span><span class="v mono">${escapeHtml(e.funds_class)}</span>
          ${e.intermediary_ids.length ? `<span class="k">Intermediary</span><span class="v">${e.intermediary_ids.map(id => `<button class="entity-link" data-entity="${escapeHtml(id)}" type="button">${escapeHtml(NODE_BY_ID[id]?.display_name || id)}</button>`).join(" ")}</span>` : ""}
          ${e.bought ? `<span class="k">Bought / asset</span><span class="v">${escapeHtml(e.bought)}</span>` : ""}
          ${e.deal_verb ? `<span class="k">Deal verb</span><span class="v">${escapeHtml(e.deal_verb)}</span>` : ""}
          <span class="k">Dates</span><span class="v mono">signed: ${escapeHtml(e.signed_date || "—")} · closed: ${escapeHtml(e.closed_date || "—")} · recorded: ${escapeHtml(e.first_recorded)}</span>
          ${e.notes ? `<span class="k">Notes</span><span class="v">${escapeHtml(e.notes)}</span>` : ""}
        </div>
        <div class="sec-head" style="margin-top:12px;"><span class="sec-title">Current Amounts (${curAmounts.length})</span></div>
        ${amountHtml}
        ${oldAmountHtml}
        <div class="sec-head" style="margin-top:12px;"><span class="sec-title">Evidence &amp; Provenance (${e.evidence.length})</span></div>
        ${evHtml}
        ${eventsHtml}
      `;
    } else if (state.selectedType === "node" && NODE_BY_ID[state.selectedId]) {
      const n = NODE_BY_ID[state.selectedId];
      const connected = DATA.edges.filter(e => e.giver_id === n.id || e.receiver_id === n.id || e.intermediary_ids.includes(n.id));
      const tiesHtml = connected.map(e => {
        const dir = e.giver_id === n.id ? `→ ${NODE_BY_ID[e.receiver_id].display_name}` :
                    e.receiver_id === n.id ? `← ${NODE_BY_ID[e.giver_id].display_name}` :
                    `via ${NODE_BY_ID[e.giver_id].display_name} → ${NODE_BY_ID[e.receiver_id].display_name}`;
        const cur = e.headline_amount;
        const summaryText = cur
          ? (cur.formatted_value ? `${cur.formatted_value} — ${cur.label}` : cur.label)
          : e.plain_summary;
        return `
          <div class="card clickable" data-tie="${escapeHtml(e.tie_id)}">
            <div style="display:flex; justify-content:space-between; align-items:center; gap:6px;">
              <strong style="color:#f8fafc;">${escapeHtml(dir)}</strong>
              <span class="badge" style="border-color:${LAYER_COLOR[e.layer]}; color:${LAYER_COLOR[e.layer]}">${escapeHtml(e.flow_type)}</span>
            </div>
            <div class="badges">
              <span class="badge">${escapeHtml(e.status_label)}</span>
              ${e.circular_tier ? `<span class="badge ${e.circular_tier}">${escapeHtml(e.circular_tier)}</span>` : ""}
              ${cur ? `<span class="badge kind">${escapeHtml(cur.kind_label)}</span>` : ""}
            </div>
            <div style="font-size:11px; color:var(--muted);">${escapeHtml(summaryText.slice(0, 120))}${summaryText.length > 120 ? "…" : ""}</div>
          </div>
        `;
      }).join("");

      panel.innerHTML = `
        <div class="sec-head">
          <span class="sec-title">Entity Inspector</span>
          <button class="link-btn" id="clear-sel" type="button">Overview</button>
        </div>
        <h2 style="margin:0 0 4px 0; font-size:16px; color:#f8fafc;">${escapeHtml(n.display_name)}</h2>
        <div class="badges">
          <span class="badge">${escapeHtml(n.kind)}</span>
          <span class="badge ${n.tracked ? "ok" : ""}">${n.tracked ? "tracked" : "counterparty"}</span>
          ${n.ticker ? `<span class="badge">${escapeHtml(n.ticker)}</span>` : ""}
          ${n.cik ? `<span class="badge">CIK ${escapeHtml(n.cik)}</span>` : ""}
          ${n.strict_pairs.length ? `<span class="badge strict">${n.strict_pairs.length} strict pair(s)</span>` : ""}
          ${n.broad_pairs.length ? `<span class="badge broad">${n.broad_pairs.length} broad pair(s)</span>` : ""}
        </div>
        <div style="margin:8px 0 10px 0; display:flex; gap:6px;">
          <button class="btn" id="btn-focus-this" type="button">Center in Company Focus</button>
        </div>
        <div class="kv">
          ${n.name !== n.display_name ? `<span class="k">Filing name</span><span class="v">${escapeHtml(n.name)}</span>` : ""}
          <span class="k">Entity ID</span><span class="v mono">${escapeHtml(n.id)}</span>
          <span class="k">Ties</span><span class="v"><strong>${n.tie_count}</strong> total (${n.out_count} outgoing, ${n.in_count} incoming)</span>
          ${n.category ? `<span class="k">Category</span><span class="v">${escapeHtml(n.category)}</span>` : ""}
          ${n.notes ? `<span class="k">Notes</span><span class="v">${escapeHtml(n.notes)}</span>` : ""}
        </div>
        <div class="sec-head" style="margin-top:12px;"><span class="sec-title">Connected Ties (${connected.length})</span></div>
        ${tiesHtml}
      `;
      document.getElementById("btn-focus-this").addEventListener("click", () => focusCompany(n.id));
    } else {
      // Overview: circular pairs directory (strict first per rules/circular.md).
      const pairsHtml = DATA.circular_pairs.map(p => `
        <div class="card clickable" data-pair="${escapeHtml(p.id)}" style="${state.activePairId === p.id ? "border-color:var(--accent);" : ""}">
          <div style="display:flex; justify-content:space-between; align-items:center; gap:6px;">
            <strong style="color:#f8fafc;">${escapeHtml(p.label)}</strong>
            <span class="badge ${p.tier}">${escapeHtml(p.tier)}</span>
          </div>
          <div class="mono" style="color:var(--muted); margin-top:4px;">${p.tie_ids.map(escapeHtml).join(", ")}</div>
        </div>
      `).join("");

      panel.innerHTML = `
        <div class="sec-head"><span class="sec-title">Circular Pairs (Strict First)</span></div>
        <p style="margin:0 0 10px 0; color:var(--muted); font-size:12px;">
          Click a circular pair to spotlight its bidirectional ties on the graph, or click any edge/node to inspect typed amounts and primary source citations.
        </p>
        ${pairsHtml}
        <div class="sec-head" style="margin-top:14px;"><span class="sec-title">Record Summary</span></div>
        <div class="kv">
          <span class="k">Tracked firms</span><span class="v">${DATA.meta.tracked_companies_total} (in companies.csv)</span>
          <span class="k">Graph entities</span><span class="v">${DATA.meta.entity_count}</span>
          <span class="k">Ties</span><span class="v">${DATA.meta.tie_count} (${DATA.meta.verified_ties} verified, ${DATA.meta.unverified_ties} unverified)</span>
          <span class="k">Amounts</span><span class="v">${DATA.meta.amount_count} typed rows</span>
          <span class="k">Evidence</span><span class="v">${DATA.meta.evidence_count} filing/source citations</span>
          <span class="k">Audit events</span><span class="v">${DATA.meta.event_count} rows in events.csv</span>
        </div>
      `;
    }

    const clearBtn = document.getElementById("clear-sel");
    if (clearBtn) {
      clearBtn.addEventListener("click", () => {
        state.selectedType = null; state.selectedId = null;
        renderGraph(false); renderInspector();
      });
    }
    panel.querySelectorAll("[data-entity]").forEach(btn => {
      btn.addEventListener("click", () => {
        state.selectedType = "node"; state.selectedId = btn.dataset.entity;
        renderGraph(false); renderInspector();
      });
    });
    panel.querySelectorAll("[data-tie]").forEach(card => {
      card.addEventListener("click", () => {
        state.selectedType = "edge"; state.selectedId = card.dataset.tie;
        renderGraph(false); renderInspector();
      });
    });
    panel.querySelectorAll("[data-pair]").forEach(card => {
      card.addEventListener("click", () => togglePairHighlight(card.dataset.pair));
    });
  }

  function togglePairHighlight(pairId) {
    state.activePairId = state.activePairId === pairId ? null : pairId;
    renderPairBar();
    renderGraph(false);
    renderInspector();
  }

  function focusCompany(entityId) {
    state.mode = "focus";
    state.focusEntity = entityId;
    state.selectedType = "node";
    state.selectedId = entityId;
    state.activePairId = null;
    document.getElementById("mode-whole").classList.remove("active");
    document.getElementById("mode-focus").classList.add("active");
    document.getElementById("company-select").value = entityId;
    renderPairBar();
    renderGraph(true);
    renderInspector();
  }

  function renderPairBar() {
    const bar = document.getElementById("pair-bar");
    bar.innerHTML = DATA.circular_pairs.map(p => `
      <button class="pair-chip ${state.activePairId === p.id ? "active" : ""}" data-pair="${escapeHtml(p.id)}" type="button">
        <span class="pair-dot ${p.tier}"></span>
        <span>${escapeHtml(p.label)}</span>
        <span class="mono" style="color:var(--muted);">${escapeHtml(p.tier)}</span>
      </button>
    `).join("");
    bar.querySelectorAll(".pair-chip").forEach(btn => {
      btn.addEventListener("click", () => togglePairHighlight(btn.dataset.pair));
    });
  }

  function initChrome() {
    document.getElementById("record-meta").textContent =
      `record sha256:${DATA.meta.fingerprint.slice(0, 12)}` + (DATA.meta.commit ? ` · commit ${DATA.meta.commit.slice(0, 8)}` : "");

    document.getElementById("kpi-pills").innerHTML = `
      <span class="pill strict">${DATA.meta.strict_pair_count} Strict Circular</span>
      <span class="pill broad">${DATA.meta.broad_pair_count} Broad Circular</span>
      <span class="pill">${DATA.meta.tie_count} Ties</span>
      <span class="pill">${DATA.meta.entity_count} Entities</span>
      <span class="pill muted">${DATA.meta.evidence_count} Citations</span>
    `;

    document.getElementById("unverified-legend").textContent =
      `Hatched: unverified (${DATA.meta.unverified_ties} of ${DATA.meta.tie_count} ties)`;

    // Layer toggles
    const countsByLayer = {};
    DATA.edges.forEach(e => { countsByLayer[e.layer] = (countsByLayer[e.layer] || 0) + 1; });
    const layerList = document.getElementById("layer-list");
    layerList.innerHTML = DATA.layers.map(l => `
      <label class="layer-item">
        <span class="layer-left">
          <input type="checkbox" data-layer="${l.id}" checked />
          <span class="swatch" style="background:${l.color}"></span>
          <span>${escapeHtml(l.label)} <span class="layer-codes">${l.codes.join(", ")}</span></span>
        </span>
        <span class="layer-count">${countsByLayer[l.id] || 0}</span>
      </label>
    `).join("");
    layerList.querySelectorAll("input[type=checkbox]").forEach(cb => {
      cb.addEventListener("change", () => {
        if (cb.checked) state.enabledLayers.add(cb.dataset.layer);
        else state.enabledLayers.delete(cb.dataset.layer);
        renderGraph(false);
      });
    });

    document.getElementById("layers-all").addEventListener("click", () => {
      DATA.layers.forEach(l => state.enabledLayers.add(l.id));
      layerList.querySelectorAll("input").forEach(cb => cb.checked = true);
      renderGraph(false);
    });
    document.getElementById("layers-none").addEventListener("click", () => {
      state.enabledLayers.clear();
      layerList.querySelectorAll("input").forEach(cb => cb.checked = false);
      renderGraph(false);
    });

    // Company focus dropdown
    const sel = document.getElementById("company-select");
    const sorted = [...DATA.nodes].sort((a, b) => b.tie_count - a.tie_count || a.display_name.localeCompare(b.display_name));
    sel.innerHTML = sorted.map(n => `<option value="${escapeHtml(n.id)}">${escapeHtml(n.display_name)} (${n.tie_count})</option>`).join("");
    if (NODE_BY_ID[state.focusEntity]) sel.value = state.focusEntity;
    else if (sorted.length) state.focusEntity = sorted[0].id;
    sel.addEventListener("change", () => focusCompany(sel.value));

    // Mode toggle
    document.getElementById("mode-whole").addEventListener("click", () => {
      state.mode = "whole";
      state.positions = Object.fromEntries(Object.entries(wholePositions).map(([k, v]) => [k, { ...v }]));
      document.getElementById("mode-whole").classList.add("active");
      document.getElementById("mode-focus").classList.remove("active");
      renderGraph(true);
    });
    document.getElementById("mode-focus").addEventListener("click", () => focusCompany(sel.value));

    // Filters
    document.getElementById("circular-filter").addEventListener("change", evt => {
      state.circularFilter = evt.target.value;
      renderGraph(false);
    });
    document.getElementById("verified-filter").addEventListener("change", evt => {
      state.verifiedFilter = evt.target.value;
      renderGraph(false);
    });
    document.getElementById("search-input").addEventListener("input", evt => {
      state.search = evt.target.value;
      renderGraph(false);
    });

    // Date slider
    const slider = document.getElementById("date-slider");
    const dateLabel = document.getElementById("date-label");
    slider.max = String(DATA.meta.dates.length);
    slider.value = String(DATA.meta.dates.length);
    slider.addEventListener("input", () => {
      state.dateIndex = Number(slider.value);
      dateLabel.textContent = state.dateIndex >= DATA.meta.dates.length ? "Latest (All)" : DATA.meta.dates[state.dateIndex];
      renderGraph(false);
    });

    // Reset button
    document.getElementById("reset-btn").addEventListener("click", () => {
      state.mode = "whole";
      state.activePairId = null;
      state.selectedType = null;
      state.selectedId = null;
      state.circularFilter = "all";
      state.verifiedFilter = "all";
      state.dateIndex = DATA.meta.dates.length;
      state.search = "";
      DATA.layers.forEach(l => state.enabledLayers.add(l.id));
      state.positions = Object.fromEntries(Object.entries(wholePositions).map(([k, v]) => [k, { ...v }]));
      document.getElementById("mode-whole").classList.add("active");
      document.getElementById("mode-focus").classList.remove("active");
      document.getElementById("circular-filter").value = "all";
      document.getElementById("verified-filter").value = "all";
      document.getElementById("search-input").value = "";
      slider.value = String(DATA.meta.dates.length);
      dateLabel.textContent = "Latest (All)";
      layerList.querySelectorAll("input").forEach(cb => cb.checked = true);
      renderPairBar();
      renderGraph(true);
      renderInspector();
    });

    // Zoom & pan
    let panning = false, panStart = null;
    svg.addEventListener("mousedown", evt => {
      if (evt.button !== 0) return;
      panning = true;
      panStart = { x: evt.clientX - state.transform.x, y: evt.clientY - state.transform.y };
    });
    window.addEventListener("mousemove", evt => {
      if (!panning) return;
      state.transform.x = evt.clientX - panStart.x;
      state.transform.y = evt.clientY - panStart.y;
      applyTransform();
    });
    window.addEventListener("mouseup", () => { panning = false; });
    svg.addEventListener("click", () => {
      if (state.selectedId) {
        state.selectedType = null; state.selectedId = null;
        renderGraph(false); renderInspector();
      }
    });
    svg.addEventListener("wheel", evt => {
      evt.preventDefault();
      const rect = svg.getBoundingClientRect();
      const mx = evt.clientX - rect.left, my = evt.clientY - rect.top;
      const factor = evt.deltaY < 0 ? 1.12 : 0.89;
      const newK = Math.min(3.5, Math.max(0.35, state.transform.k * factor));
      state.transform.x = mx - (mx - state.transform.x) * (newK / state.transform.k);
      state.transform.y = my - (my - state.transform.y) * (newK / state.transform.k);
      state.transform.k = newK;
      applyTransform();
    }, { passive: false });

    const zoomBy = f => {
      const rect = svg.getBoundingClientRect();
      const cx = rect.width / 2, cy = rect.height / 2;
      const newK = Math.min(3.5, Math.max(0.35, state.transform.k * f));
      state.transform.x = cx - (cx - state.transform.x) * (newK / state.transform.k);
      state.transform.y = cy - (cy - state.transform.y) * (newK / state.transform.k);
      state.transform.k = newK;
      applyTransform();
    };
    document.getElementById("zoom-in").addEventListener("click", () => zoomBy(1.2));
    document.getElementById("zoom-out").addEventListener("click", () => zoomBy(0.83));
    document.getElementById("zoom-fit").addEventListener("click", () => fitToView(getVisibleNodes(getFilteredEdges())));
    window.addEventListener("resize", () => fitToView(getVisibleNodes(getFilteredEdges())));
  }

  buildArrowMarkers();
  initChrome();
  renderPairBar();
  renderGraph(true);
  renderInspector();
})();
</script>
</body>
</html>
"""


def render_html(root, commit=""):
    payload = build_payload(root, commit=commit)
    # Escape closing script tags defensively inside embedded JSON.
    raw_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return HTML_TEMPLATE.replace("__GRAPH_JSON__", raw_json)


def main():
    ap = argparse.ArgumentParser(description="Build self-contained interactive network visualization.")
    ap.add_argument("--root", default=DEFAULT_ROOT, help="Repository root containing data/ and raw/manifest.tsv")
    ap.add_argument("--out", default=None, help="Output HTML path (default: <root>/visual/index.html)")
    ap.add_argument("--commit", default="", help="Optional git commit SHA stamp (omitted for deterministic --check)")
    ap.add_argument("--check", action="store_true", help="Exit 0 iff existing output matches freshly built HTML")
    args = ap.parse_args()

    out_path = args.out or os.path.join(args.root, "visual", "index.html")
    try:
        rendered = render_html(args.root, commit=args.commit)
    except FileNotFoundError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1

    if args.check:
        if not os.path.exists(out_path):
            print(f"FAIL: {out_path} does not exist", file=sys.stderr)
            return 1
        with open(out_path, encoding="utf-8") as f:
            current = f.read()
        if current != rendered:
            print(f"FAIL: {out_path} is out of date; run python3 tools/build_visual.py", file=sys.stderr)
            return 1
        print("build_visual.py: visual/index.html is up to date")
        return 0

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(rendered)
    print(f"Wrote {out_path} ({len(rendered):,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
