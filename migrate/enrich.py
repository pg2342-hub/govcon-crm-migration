"""Enrichment from USAspending.gov (public, no key): UEI and recent DoD contract awards per company."""

from __future__ import annotations

import time

import requests
from rapidfuzz import fuzz

from .rules import norm

API = "https://api.usaspending.gov/api/v2"
HEADERS = {"User-Agent": "govcon-crm-migration (public demo)", "Content-Type": "application/json"}


def _post(path: str, body: dict, tries: int = 3) -> dict:
    for attempt in range(tries):
        r = requests.post(f"{API}{path}", json=body, headers=HEADERS, timeout=60)
        if r.status_code == 200:
            return r.json()
        if r.status_code < 500 and r.status_code != 429:
            break
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"USAspending {path} returned {r.status_code}: {r.text[:300]}")
    return {}


def find_recipient(name: str) -> dict:
    """Best parent-level UEI for a company name, or a reason it needs a person.

    The autocomplete endpoint no longer returns UEIs, so this uses the recipient search and keeps
    only parent records (recipient_level P); child records are individual business units.
    """
    res = _post("/recipient/", {"keyword": name, "limit": 50, "award_type": "contracts",
                                "sort": "amount", "order": "desc"}).get("results", [])
    parents = [r for r in res if r.get("recipient_level") == "P" and r.get("uei")]
    scored = sorted(((fuzz.token_set_ratio(norm(name), norm(r.get("name", ""))), r) for r in parents),
                    key=lambda x: (-x[0], -(x[1].get("amount") or 0)))
    if not scored or scored[0][0] < 90:
        return {"status": "needs_human", "reason": "no close name match",
                "candidates": [r.get("name") for _, r in scored[:3]]}
    top_score, top = scored[0]
    rivals = [r for s, r in scored[1:] if s == top_score and r.get("uei") != top.get("uei")]
    if rivals:
        return {"status": "needs_human", "reason": f"{len(rivals) + 1} parent recipients tie on name",
                "candidates": [top.get("name")] + [r.get("name") for r in rivals[:2]]}
    return {"status": "resolved", "uei": top["uei"], "recipient_name": top.get("name"), "match_score": top_score}


def dod_awards(recipient: str, start: str = "2023-10-01", end: str = "2026-09-30") -> dict:
    body = {
        "filters": {
            "recipient_search_text": [recipient],
            "award_type_codes": ["A", "B", "C", "D"],
            "agencies": [{"type": "awarding", "tier": "toptier", "name": "Department of Defense"}],
            "time_period": [{"start_date": start, "end_date": end}],
        },
        "fields": ["Award ID", "Award Amount", "Awarding Sub Agency", "Start Date", "Description"],
        "limit": 100, "page": 1, "sort": "Award Amount", "order": "desc",
    }
    rows = _post("/search/spending_by_award/", body).get("results", [])
    return {
        "awards_found": len(rows),
        "top_awards": [{"piid": r["Award ID"], "amount": r["Award Amount"], "sub_agency": r["Awarding Sub Agency"],
                        "start": r["Start Date"], "description": (r.get("Description") or "")[:90]} for r in rows[:3]],
        "sum_top_100_usd": round(sum(r["Award Amount"] or 0 for r in rows), 2),
        "window": f"{start} to {end}",
    }


def enrich_company(name: str) -> dict:
    found = find_recipient(name)
    if found["status"] == "resolved":
        found["dod_contracts"] = dod_awards(found["recipient_name"])
    return found
