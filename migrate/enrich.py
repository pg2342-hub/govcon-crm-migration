"""Enrichment from USAspending.gov (public, no key): UEI and recent DoD contract awards per company."""

from __future__ import annotations

import time

import requests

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


GENERIC = {"holding", "holdings", "company", "technologies", "industries", "group", "international",
           "incorporated", "ltd", "lp", "plc"}
DOMINANCE = 5  # the largest same-name parent must hold 5x the contract dollars of the next one


def _core(name: str) -> str:
    return " ".join(w for w in norm(name).split() if w not in GENERIC)


def pick_recipient(name: str, results: list[dict]) -> dict:
    """Choose one parent UEI for a CRM company name, or say why a person has to.

    A recipient matches only if its name equals the CRM name once legal and generic words are
    removed (so "SAIC" never matches "APOGEE-SAIC CAPABILITIES INTEGRATOR"). Large companies have
    several parent records under the same name; one is taken only when it clearly dominates.
    """
    core = _core(name)
    same = [r for r in results if r.get("recipient_level") == "P" and r.get("uei") and _core(r.get("name", "")) == core]
    if not same:
        near = [r.get("name") for r in results if r.get("recipient_level") == "P"][:3]
        return {"status": "needs_human", "reason": "no recipient with this name", "candidates": near}
    same.sort(key=lambda r: -max(r.get("amount") or 0, 0))
    top = same[0]
    if len(same) > 1:
        a, b = max(top.get("amount") or 0, 0), max(same[1].get("amount") or 0, 0)
        if a < DOMINANCE * b or a == 0:
            return {"status": "needs_human", "reason": f"{len(same)} parent recipients share this name",
                    "candidates": [f"{r['name']} ({r['uei']})" for r in same[:3]]}
    return {"status": "resolved", "uei": top["uei"], "recipient_name": top["name"], "same_name_parents": len(same)}


def find_recipient(name: str) -> dict:
    res = _post("/recipient/", {"keyword": name, "limit": 50, "award_type": "contracts",
                                "sort": "amount", "order": "desc"}).get("results", [])
    return pick_recipient(name, res)


def dod_awards(uei: str, start: str = "2023-10-01", end: str = "2026-09-30") -> dict:
    body = {
        "filters": {
            "recipient_search_text": [uei],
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
        found["dod_contracts"] = dod_awards(found["uei"])
    return found
