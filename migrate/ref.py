"""Reference data: USAspending offices and the R-1 budget lines (full file if CI pulled it, else the test subset)."""

from __future__ import annotations

import json
from pathlib import Path

from . import r1
from .resolve import Ref

ROOT = Path(__file__).resolve().parent.parent
FULL_R1 = ROOT / "data" / "ref" / "r1_fy2027.json"
SUBSET_R1 = ROOT / "tests" / "fixtures" / "r1_fy2027_subset.json"


def r1_lines() -> tuple[list[dict], str]:
    if FULL_R1.exists():
        return json.load(open(FULL_R1))["lines"], "full"
    pages = json.load(open(SUBSET_R1))["pages"]
    return [line.to_dict() for line in r1.parse(pages)], "subset"


def load_ref() -> Ref:
    lines, _ = r1_lines()
    return Ref.load(str(ROOT / "data" / "ref" / "offices.json"), lines)
