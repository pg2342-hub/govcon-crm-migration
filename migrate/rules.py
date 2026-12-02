"""Deterministic cleanup: the parts of a migration a rule can state exactly."""

from __future__ import annotations

import re
from datetime import date, datetime

# Commercial CRM stages -> federal capture stages
STAGE_MAP = {
    "prospecting": "Identify",
    "qualification": "Qualify",
    "needs analysis": "Shape",
    "value proposition": "Shape",
    "proposal/price quote": "Proposal",
    "negotiation/review": "Submitted",
    "closed won": "Awarded",
    "closed lost": "Lost",
}

VEHICLE_PATTERNS = [
    (r"\b(ota|other transaction|\bot\b|\(ot\))", "OTA"),
    (r"\bcso\b|commercial solutions opening", "CSO"),
    (r"direct to phase ii|d2p2", "SBIR Phase II"),
    (r"sbir\s*(ph(ase)?\.?\s*)?(ii|2)\b", "SBIR Phase II"),
    (r"sbir\s*(ph(ase)?\.?\s*)?(i|1)\b", "SBIR Phase I"),
    (r"\bidiq\b|task order", "IDIQ task order"),
    (r"\bbaa\b", "BAA"),
    (r"\bgsa\b", "GSA schedule"),
    (r"sole source", "Sole source"),
]

MONTHS = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", re.I)


def map_stage(raw: str) -> str | None:
    return STAGE_MAP.get((raw or "").strip().lower())


def map_vehicle(raw: str) -> str | None:
    text = (raw or "").strip().lower()
    if not text or text in {"tbd", "n/a"}:
        return None
    for pattern, label in VEHICLE_PATTERNS:
        if re.search(pattern, text):
            return label
    return None


def parse_amount(raw: str) -> float | None:
    """'$1.2M', '1200000', '1.20 mil', '$1,200,000' -> 1200000.0; anything else -> None."""
    text = (raw or "").strip().lower().replace(",", "").replace("$", "")
    if not text:
        return None
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(m|mil|million|k)?", text)
    if not m:
        return None
    value = float(m.group(1))
    unit = m.group(2)
    if unit in {"m", "mil", "million"}:
        value *= 1_000_000
    elif unit == "k":
        value *= 1_000
    return round(value, 2)


def parse_date(raw: str) -> date | None:
    text = (raw or "").strip()
    if not text:
        return None
    for fmt in ("%m/%d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    m = re.fullmatch(r"(\d{1,2})-([A-Za-z]{3})-(\d{4})", text)
    if m and m.group(2).lower() in MONTHS:
        return date(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1)))
    return None


def valid_email(raw: str) -> bool:
    return bool(EMAIL_RE.match((raw or "").strip()))


def norm(text: str) -> str:
    text = re.sub(r"[^a-z0-9 ]+", " ", (text or "").lower())
    text = re.sub(r"\b(inc|corp|corporation|co|llc|the|of|and|dept|department)\b", " ", text)
    return re.sub(r"\s+", " ", text).strip()
