"""The fuzzy decisions in a migration, made two ways.

RulesResolver is what a CSV import tool does: alias tables and string similarity.
ClaudeResolver asks Claude, then guards every answer with checks a rule can state exactly:
the code must be on the candidate list, the quoted evidence must appear in the record, and
an office name shared by several office codes is never auto-mapped.

Every decision returns a dict, so both resolvers plug into the same eval and pipeline.
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field

from rapidfuzz import fuzz

from .rules import norm

MODEL = "claude-opus-5-5"
PRICE_IN, PRICE_OUT = 4.00 / 1e6, 20.00 / 1e6  # USD per token

ALIASES = {
    "onr": "Department of the Navy", "navair": "Department of the Navy", "nswc": "Department of the Navy",
    "marine": "Department of the Navy", "mcsc": "Department of the Navy",
    "army": "Department of the Army", "arl": "Department of the Army", "peo": "Department of the Army",
    "afrl": "Department of the Air Force", "air force": "Department of the Air Force",
    "space development": "Department of the Air Force",
    "darpa": "Defense Advanced Research Projects Agency", "socom": "U.S. Special Operations Command",
    "mda": "Missile Defense Agency", "cbp": "U.S. Customs and Border Protection", "uscg": "U.S. Coast Guard",
    "diu": "Washington Headquarters Services",
}


@dataclass
class Ref:
    offices: list[dict]
    sub_agencies: list[dict]
    r1: list[dict] = field(default_factory=list)

    @classmethod
    def load(cls, offices_path: str, r1_lines: list[dict] | None = None) -> Ref:
        data = json.load(open(offices_path))
        return cls(data["offices"], data["sub_agencies"], r1_lines or [])

    def office(self, code: str) -> dict | None:
        return next((o for o in self.offices if o["code"] == code), None)

    def shared_name(self, code: str) -> bool:
        o = self.office(code)
        return o is not None and sum(1 for x in self.offices if x["name"] == o["name"]) > 1

    def pe_candidates(self, text: str, k: int = 15) -> list[dict]:
        scored = sorted(self.r1, key=lambda line: -fuzz.token_set_ratio(norm(text), norm(line["title"])))
        return scored[:k]


FIELD_NAMES = {"name", "type", "city", "description", "title", "email", "notes", "office_code"}


def record_text(rec: dict) -> str:
    return " | ".join(str(v) for v in rec.values() if v)


def _norm_ws(s: str) -> str:
    return " ".join((s or "").lower().split())


def quote_ok(quote: str, text: str) -> bool:
    """The evidence must be words from the record.

    Models often quote several fields at once, as "name": "Leidos Inc.", "city": "Reston". In that case
    every quoted value must appear in the record; field names are ignored.
    """
    hay = _norm_ws(text)
    spans = [m for m in re.findall(r'"([^"]{3,})"', quote or "")]
    if spans:
        values = [s for s in spans if s.lower() not in FIELD_NAMES]
        return bool(values) and all(_norm_ws(v) in hay for v in values)
    q = _norm_ws(quote)
    return len(q) >= 3 and q in hay


# ---------------------------------------------------------------- rules baseline

class RulesResolver:
    name = "rules"

    def __init__(self, ref: Ref):
        self.ref = ref

    def agency(self, rec: dict) -> dict:
        text = f"{rec.get('name', '')} {rec.get('description', '')}".lower()
        sub = next((v for k, v in ALIASES.items() if k in text), None)
        best, score = None, 0
        for o in self.ref.offices:
            s = max(fuzz.token_set_ratio(norm(rec.get("name", "")), norm(n)) for n in [o["name"], *o.get("aliases", [])])
            if s > score:
                best, score = o, s
        if best and score >= 70:
            return {"sub_agency": best["sub_agency"], "office_code": best["code"], "status": "resolved",
                    "evidence": rec.get("name", "")}
        return {"sub_agency": sub, "office_code": None, "status": "resolved" if sub else "needs_human",
                "evidence": rec.get("name", "")}

    def same(self, a: dict, b: dict) -> dict:
        s = fuzz.token_set_ratio(norm(a.get("name", "")), norm(b.get("name", "")))
        if a.get("email") and a.get("email") == b.get("email"):
            s = 100
        return {"decision": "same" if s >= 80 else "different", "evidence": f"name similarity {s:.0f}"}

    def link(self, opp: dict) -> dict:
        text = f"{opp.get('name', '')} {opp.get('notes', '')}"
        cands = self.ref.pe_candidates(text, k=1)
        if cands and fuzz.token_set_ratio(norm(text), norm(cands[0]["title"])) >= 60:
            return {"links": [{"pe": cands[0]["pe"], "quote": opp.get("notes", "")[:60]}]}
        return {"links": []}


# ---------------------------------------------------------------- Claude + guards

AGENCY_SCHEMA = {
    "type": "object",
    "properties": {
        "sub_agency": {"type": ["string", "null"]},
        "office_code": {"type": ["string", "null"]},
        "status": {"type": "string", "enum": ["resolved", "needs_human"]},
        "evidence": {"type": "string"},
        "reason": {"type": "string"},
    },
    "required": ["sub_agency", "office_code", "status", "evidence", "reason"],
    "additionalProperties": False,
}
SAME_SCHEMA = {
    "type": "object",
    "properties": {
        "decision": {"type": "string", "enum": ["same", "different", "parent_child"]},
        "evidence": {"type": "string"},
        "reason": {"type": "string"},
    },
    "required": ["decision", "evidence", "reason"],
    "additionalProperties": False,
}
LINK_SCHEMA = {
    "type": "object",
    "properties": {
        "links": {"type": "array", "items": {
            "type": "object",
            "properties": {"pe": {"type": "string"}, "quote": {"type": "string"}},
            "required": ["pe", "quote"], "additionalProperties": False}},
        "reason": {"type": "string"},
    },
    "required": ["links", "reason"],
    "additionalProperties": False,
}

SYSTEM = (
    "You help move a defense company's CRM into a federal opportunity model. You map messy records to "
    "official reference data. Only choose values from the candidate lists you are given. When the record "
    "does not identify exactly one candidate, say so: a person reviews it. A wrong automatic mapping is "
    "worse than asking. Every answer quotes the exact words from the record that support it: copy one field value, or part of one, character for character, without field names."
)


class ClaudeResolver:
    name = "claude"

    def __init__(self, ref: Ref, client=None, effort: str = "low"):
        import anthropic

        self.ref = ref
        self.client = client or anthropic.Anthropic()
        self.effort = effort
        self.cost = 0.0
        self.calls: list[dict] = []

    def _ask(self, prompt: str, schema: dict) -> dict:
        t0 = time.time()
        resp = self.client.beta.messages.create(
            model=MODEL,
            max_tokens=4000,
            system=SYSTEM,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": self.effort, "format": {"type": "json_schema", "schema": schema}},
            messages=[{"role": "user", "content": prompt}],
        )
        cost = resp.usage.input_tokens * PRICE_IN + resp.usage.output_tokens * PRICE_OUT
        self.cost += cost
        self.calls.append({"seconds": round(time.time() - t0, 2), "cost_usd": round(cost, 5),
                           "stop_reason": resp.stop_reason})
        if resp.stop_reason == "refusal":
            raise RuntimeError("model declined")
        text = next(b.text for b in resp.content if b.type == "text")
        return json.loads(text)

    # each public method returns (guarded answer, raw answer)
    def agency(self, rec: dict) -> dict:
        offices = [{"code": o["code"], "name": o["name"], "sub_agency": o["sub_agency"],
                    **({"also_known_as": o["aliases"]} if o.get("aliases") else {})} for o in self.ref.offices]
        subs = [s["name"] for s in self.ref.sub_agencies]
        prompt = (
            "Map this CRM account to the federal hierarchy.\n\n"
            f"Record: {json.dumps(rec)}\n\n"
            f"Sub-agencies (choose one or null): {json.dumps(subs)}\n\n"
            f"Contracting offices (choose a code only if the record identifies exactly one): {json.dumps(offices)}\n\n"
            "Rules: office names are the official USAspending names and several codes can share one name; also_known_as lists names the customer team uses for an office. "
            "If the record points at an organization that is not on the lists, return null for that level. "
            "status is resolved only when every non-null value is certain. evidence is an exact quote from the record."
        )
        return guard_agency(self._ask(prompt, AGENCY_SCHEMA), rec, self.ref)

    def same(self, a: dict, b: dict) -> dict:
        prompt = (
            "Are these two CRM records the same real-world organization or person?\n\n"
            f"Record A: {json.dumps(a)}\nRecord B: {json.dumps(b)}\n\n"
            "Answer same, different, or parent_child (one is a business unit or parent of the other; keep both). "
            "Merging two different organizations is the worst outcome. evidence is an exact quote from A or B."
        )
        return guard_same(self._ask(prompt, SAME_SCHEMA), a, b)

    def link(self, opp: dict) -> dict:
        cands = self.ref.pe_candidates(f"{opp.get('name', '')} {opp.get('notes', '')}")
        prompt = (
            "Which RDT&E budget lines (program elements) fund this opportunity, if any?\n\n"
            f"Opportunity: {json.dumps(opp)}\n\n"
            f"Candidate lines from the FY2027 R-1: {json.dumps([{'pe': c['pe'], 'title': c['title'], 'appropriation': c['appropriation']} for c in cands])}\n\n"
            "Link a line only when the opportunity's own words point to it. Return no links when the work is not "
            "funded by RDT&E, or when the record is not the company's own opportunity. Each quote is an exact "
            "phrase from the opportunity's notes."
        )
        return guard_link(self._ask(prompt, LINK_SCHEMA), opp, [c["pe"] for c in cands])


def guard_agency(ans: dict, rec: dict, ref: Ref) -> dict:
    out = dict(ans)
    flags = []
    subs = {s["name"] for s in ref.sub_agencies}
    if out.get("sub_agency") and out["sub_agency"] not in subs:
        flags.append("sub_agency not on list")
        out["sub_agency"], out["office_code"] = None, None
    code = out.get("office_code")
    if code:
        office = ref.office(code)
        if office is None or office["sub_agency"] != out.get("sub_agency"):
            flags.append("office not on list or under another sub-agency")
            out["office_code"] = None
        elif ref.shared_name(code) and code not in record_text(rec):
            flags.append("office name shared by several codes")
            out["office_code"] = None
    if not quote_ok(out.get("evidence", ""), record_text(rec)):
        flags.append("evidence not found in record")
        out["office_code"] = None
    if flags:
        out["status"] = "needs_human"
    if out["status"] == "resolved" and not out.get("sub_agency"):
        out["status"] = "needs_human"
    out["guard_flags"] = flags
    return out


def guard_same(ans: dict, a: dict, b: dict) -> dict:
    out = dict(ans)
    flags = []
    if not quote_ok(out.get("evidence", ""), record_text(a) + " | " + record_text(b)):
        flags.append("evidence not found in records")
    if out["decision"] == "same" and a.get("office_code") and b.get("office_code") and a["office_code"] != b["office_code"]:
        flags.append("different office codes")
        out["decision"] = "different"
    if out["decision"] == "same" and flags:
        out["decision"] = "needs_human"
    out["guard_flags"] = flags
    return out


def guard_link(ans: dict, opp: dict, candidates: list[str]) -> dict:
    kept, flags = [], []
    for link in ans.get("links", []):
        if link["pe"] not in candidates:
            flags.append(f"{link['pe']} not a candidate")
        elif not quote_ok(link["quote"], opp.get("notes", "") + " " + opp.get("name", "")):
            flags.append(f"{link['pe']} quote not in notes")
        else:
            kept.append(link)
    return {"links": kept, "reason": ans.get("reason", ""), "guard_flags": flags}


def make(kind: str, ref: Ref):
    if kind == "rules":
        return RulesResolver(ref)
    if kind == "claude":
        if not os.environ.get("ANTHROPIC_API_KEY"):
            raise SystemExit("ANTHROPIC_API_KEY is not set")
        return ClaudeResolver(ref)
    raise ValueError(kind)
