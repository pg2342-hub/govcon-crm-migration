"""Run the whole migration: export in, staged federal records + exceptions queue + health numbers out.

Nothing is written to a live CRM. Every record lands in a staging file with a status:
ready (rules or a guarded model decision, owner approves in bulk), review (a model made a
change a person should glance at), or exception (a person must decide).

    python -m migrate.pipeline --resolver rules            # offline, no key
    python -m migrate.pipeline --resolver claude --enrich  # live, in CI
"""

from __future__ import annotations

import argparse
import csv
import itertools
import json
from collections import Counter
from pathlib import Path

from rapidfuzz import fuzz

from . import rules
from .export import agency_input, is_gov, link_input, load, pair_input
from .ref import ROOT, load_ref, r1_lines
from .resolve import make


def candidate_pairs(data: dict) -> list[tuple[str, str]]:
    pairs = []
    accts = list(data["accounts"].values())
    for a, b in itertools.combinations(accts, 2):
        if is_gov(a) != is_gov(b):
            continue
        na, nb = rules.norm(a["name"]), rules.norm(b["name"])
        # compare with spaces removed too, so "L3Harris" meets "L3 Harris Technologies"
        s = max(fuzz.token_set_ratio(na, nb), fuzz.partial_ratio(na.replace(" ", ""), nb.replace(" ", "")))
        acronym = any(w.isupper() and len(w) >= 3 and w in b["name"] + " " + b["description"] for w in a["name"].split())
        if s >= 60 or acronym:
            pairs.append((a["id"], b["id"]))
    by_email: dict[str, list[str]] = {}
    for c in data["contacts"].values():
        by_email.setdefault(c["email"].lower(), []).append(c["id"])
    for ids in by_email.values():
        pairs += list(itertools.combinations(ids, 2))
    return pairs


def run(resolver_kind: str, enrich: bool, out: Path, recorded_enrichment: Path | None = None) -> dict:
    data = load(ROOT / "data" / "export")
    ref = load_ref()
    resolver = make(resolver_kind, ref)
    raw_count = sum(len(v) for v in data.values())
    exceptions: list[dict] = []
    decisions = Counter()

    def exc(record_id: str, kind: str, detail: str):
        exceptions.append({"record": record_id, "type": kind, "detail": detail})

    # 1. government accounts -> sub-agency and contracting office
    orgs = {}
    for acct in data["accounts"].values():
        org = {"id": acct["id"], "crm_name": acct["name"], "kind": "gov_office" if is_gov(acct) else "company",
               "relationship": acct["type"], "status": "ready", "decided_by": "rule"}
        if is_gov(acct):
            ans = resolver.agency(agency_input(acct))
            org.update(sub_agency=ans.get("sub_agency"), office_code=ans.get("office_code"),
                       evidence=ans.get("evidence"), guard_flags=ans.get("guard_flags", []))
            org["decided_by"] = resolver.name
            decisions[f"agency:{resolver.name}"] += 1
            if not ans.get("sub_agency"):
                org["status"] = "exception"
                exc(acct["id"], "agency not identified", acct["name"])
            elif not ans.get("office_code"):
                org["status"] = "exception"
                exc(acct["id"], "office needs a person", f"{acct['name']}: {ans.get('sub_agency')}, office not certain")
            else:
                org["status"] = "review" if resolver.name == "claude" else "ready"
        orgs[acct["id"]] = org

    # 2. duplicates (accounts and contacts)
    every = {**data["accounts"], **data["contacts"]}
    merged_into: dict[str, str] = {}
    links_parent: list[tuple[str, str]] = []
    for a_id, b_id in candidate_pairs(data):
        a, b = dict(pair_input(every[a_id])), dict(pair_input(every[b_id]))
        for rec, rid in ((a, a_id), (b, b_id)):
            if rid in orgs and orgs[rid].get("office_code"):
                rec["office_code"] = orgs[rid]["office_code"]
        ans = resolver.same(a, b)
        decisions[f"pair:{resolver.name}"] += 1
        if ans["decision"] == "same":
            merged_into[b_id] = merged_into.get(a_id, a_id)
        elif ans["decision"] == "parent_child":
            links_parent.append((a_id, b_id))
        elif ans["decision"] == "needs_human":
            exc(b_id, "possible duplicate", f"{every[a_id]['name']} / {every[b_id]['name']}")
    for dup, keep in merged_into.items():
        if dup in orgs:
            orgs[keep].setdefault("merged_from", []).append(dup)
            orgs.pop(dup)

    # 3. company enrichment from USAspending
    enrichment = {}
    if enrich:
        from .enrich import enrich_company

        for org in orgs.values():
            if org["kind"] == "company":
                enrichment[org["id"]] = enrich_company(org["crm_name"])
        (out / "enrichment.json").write_text(json.dumps(enrichment, indent=1))
    elif recorded_enrichment and recorded_enrichment.exists():
        enrichment = json.load(open(recorded_enrichment))
    for oid, e in enrichment.items():
        if oid in orgs:
            orgs[oid]["usaspending"] = e
            if e.get("status") != "resolved":
                orgs[oid]["status"] = "exception"
                exc(oid, "UEI needs a person", f"{orgs[oid]['crm_name']}: {e.get('reason')}")
            else:
                orgs[oid]["uei"] = e["uei"]

    # 4. opportunities: rules for fields, model for budget lines
    r1_by_pe = {line["pe"]: line for line in ref.r1}
    opps = []
    for opp in data["opportunities"].values():
        acct = merged_into.get(opp["account_id"], opp["account_id"])
        rec = {"id": opp["id"], "title": opp["name"], "org_id": acct, "status": "ready",
               "stage": rules.map_stage(opp["stage"]), "value_usd": rules.parse_amount(opp["amount"]),
               "vehicle": rules.map_vehicle(opp["vehicle"]), "budget_lines": []}
        d = rules.parse_date(opp["close_date"])
        rec["close_date"] = d.isoformat() if d else None
        if acct not in orgs:
            rec["status"] = "exception"
            exc(opp["id"], "account missing", f"account {opp['account_id']} not in export")
        if rec["value_usd"] is None and opp["amount"]:
            rec["status"] = "exception"
            exc(opp["id"], "amount unreadable", opp["amount"])
        if rec["close_date"] is None:
            rec["status"] = "exception"
            exc(opp["id"], "close date missing", opp["close_date"] or "blank")
        if opp["notes"]:
            ans = resolver.link(link_input(opp))
            decisions[f"link:{resolver.name}"] += 1
            for link in ans.get("links", []):
                line = r1_by_pe.get(link["pe"], {})
                rec["budget_lines"].append({"pe": link["pe"], "title": line.get("title"), "quote": link["quote"],
                                            "fy2025_actuals": line.get("fy2025_actuals"),
                                            "fy2026_total": line.get("fy2026_total"),
                                            "fy2027_total": line.get("fy2027_total"), "page": line.get("page")})
            if rec["budget_lines"] and rec["status"] == "ready":
                rec["status"] = "review"
        opps.append(rec)

    # 5. contacts
    contacts = []
    for c in data["contacts"].values():
        if c["id"] in merged_into:
            continue
        rec = {"id": c["id"], "name": c["name"], "title": c["title"],
               "org_id": merged_into.get(c["account_id"], c["account_id"]), "email": c["email"], "status": "ready"}
        if not rules.valid_email(c["email"]):
            rec["status"] = "exception"
            exc(c["id"], "email malformed", c["email"])
        contacts.append(rec)

    staged = {"organizations": list(orgs.values()), "opportunities": opps, "contacts": contacts,
              "parent_links": links_parent}
    out.mkdir(parents=True, exist_ok=True)
    (out / "staging.json").write_text(json.dumps(staged, indent=1, default=str))
    with open(out / "exceptions.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["record", "type", "detail"])
        w.writeheader()
        w.writerows(exceptions)

    all_staged = staged["organizations"] + opps + contacts
    status = Counter(r["status"] for r in all_staged)
    _, r1_kind = r1_lines()
    health = {
        "resolver": resolver.name,
        "r1": r1_kind,
        "funnel": {"exported": raw_count, "after_dedupe": len(all_staged), "ready": status["ready"],
                   "review": status["review"], "exception": status["exception"]},
        "merged": len(merged_into),
        "parent_links": len(links_parent),
        "exceptions_by_type": Counter(e["type"] for e in exceptions).most_common(),
        "decisions": dict(decisions),
        "coverage": {
            "gov_offices_mapped": sum(1 for o in orgs.values() if o["kind"] == "gov_office" and o.get("office_code")),
            "gov_offices_total": sum(1 for o in orgs.values() if o["kind"] == "gov_office"),
            "companies_with_uei": sum(1 for o in orgs.values() if o.get("uei")),
            "companies_total": sum(1 for o in orgs.values() if o["kind"] == "company"),
            "opps_stage_mapped": sum(1 for o in opps if o["stage"]),
            "opps_vehicle_mapped": sum(1 for o in opps if o["vehicle"]),
            "opps_total": len(opps),
        },
        "budget_linked": [{"opp": o["id"], "title": o["title"], "value_usd": o["value_usd"], "lines": o["budget_lines"]}
                          for o in opps if o["budget_lines"]],
        "model_cost_usd": round(getattr(resolver, "cost", 0.0), 4),
        "model_calls": len(getattr(resolver, "calls", [])),
    }
    (out / "health.json").write_text(json.dumps(health, indent=1, default=str))
    return health


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--resolver", default="rules", choices=["rules", "claude"])
    ap.add_argument("--enrich", action="store_true", help="call USAspending (network)")
    ap.add_argument("--out", default="out")
    args = ap.parse_args()
    h = run(args.resolver, args.enrich, Path(args.out), ROOT / "data" / "live" / "enrichment.json")
    print(json.dumps(h["funnel"]), json.dumps(h["coverage"]))


if __name__ == "__main__":
    main()
