"""Read the commercial-CRM export into plain records keyed by id."""

from __future__ import annotations

import csv
from pathlib import Path


def _rows(path: Path) -> list[dict]:
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def load(folder: str | Path) -> dict:
    folder = Path(folder)
    accounts = {r["Account ID"]: {"id": r["Account ID"], "name": r["Account Name"], "type": r["Type"],
                                  "city": r["Billing City"], "description": r["Description"]}
                for r in _rows(folder / "accounts.csv")}
    opps = {r["Opportunity ID"]: {"id": r["Opportunity ID"], "name": r["Opportunity Name"],
                                  "account_id": r["Account ID"], "stage": r["Stage"], "amount": r["Amount"],
                                  "close_date": r["Close Date"], "vehicle": r["Contract Vehicle"],
                                  "notes": r["Notes"]}
            for r in _rows(folder / "opportunities.csv")}
    contacts = {r["Contact ID"]: {"id": r["Contact ID"], "name": r["Full Name"], "title": r["Title"],
                                  "account_id": r["Account ID"], "email": r["Email"]}
                for r in _rows(folder / "contacts.csv")}
    return {"accounts": accounts, "opportunities": opps, "contacts": contacts}


def is_gov(account: dict) -> bool:
    return account["id"] < "A100"


def agency_input(account: dict) -> dict:
    return {"name": account["name"], "city": account["city"], "description": account["description"]}


def pair_input(rec: dict) -> dict:
    keep = ("name", "type", "city", "description", "title", "email")
    return {k: rec[k] for k in keep if rec.get(k)}


def link_input(opp: dict) -> dict:
    return {"name": opp["name"], "notes": opp["notes"]}
