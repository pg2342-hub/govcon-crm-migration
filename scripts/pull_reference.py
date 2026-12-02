"""Download the FY2027 R-1 (RDT&E programs) from the DoD Comptroller and parse it into data/ref/r1_fy2027.json.

Runs in CI. Fails if the full parse disagrees with the hand-checked lines in the test fixture,
so a layout change in next year's PDF stops the build instead of shifting dollars between years.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from migrate import r1  # noqa: E402

URL = "https://comptroller.war.gov/Portals/45/Documents/defbudget/FY2027/FY2027_r1.pdf"
OUT = ROOT / "data" / "ref" / "r1_fy2027.json"


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        pdf = Path(tmp) / "r1.pdf"
        r = requests.get(URL, timeout=120, headers={"User-Agent": "govcon-crm-migration (public demo)"})
        r.raise_for_status()
        pdf.write_bytes(r.content)
        lines = r1.parse(r1.words_from_pdf(str(pdf)))

    full = {line.pe: line.to_dict() for line in lines}
    golden = r1.parse(json.load(open(ROOT / "tests" / "fixtures" / "r1_fy2027_subset.json"))["pages"])
    bad = []
    for g in golden:
        got = full.get(g.pe)
        for col in r1.COLUMNS:
            if got is None or got[col] != getattr(g, col):
                bad.append(f"{g.pe} {col}: expected {getattr(g, col)}, got {None if got is None else got[col]}")
    if bad:
        raise SystemExit("R-1 parse disagrees with the checked subset:\n" + "\n".join(bad))

    OUT.write_text(json.dumps({"source": URL, "lines": list(full.values())}, indent=1))
    print(f"R-1: {len(full)} program elements, {len(golden)} checked against the subset")


if __name__ == "__main__":
    main()
