"""Build eval/cases.yml from the export and eval/labels.json (40 decisions)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from migrate.export import agency_input, link_input, load, pair_input  # noqa: E402


def main() -> None:
    data = load(ROOT / "data" / "export")
    labels = json.load(open(ROOT / "eval" / "labels.json"))
    every = {**data["accounts"], **data["contacts"]}
    cases = []
    for i, (aid, lab) in enumerate(labels["agency"].items(), 1):
        acct = data["accounts"][aid]
        cases.append({"id": f"ag{i:02d}", "group": "agency", "title": f"{aid} {acct['name']}",
                      "input": {"kind": "agency", "record": agency_input(acct)},
                      "expected": {"sub_agency": lab["sub_agency"], "office_code": lab["office_code"]}})
    for i, p in enumerate(labels["pairs"], 1):
        a, b = every[p["a"]], every[p["b"]]
        cases.append({"id": f"dd{i:02d}", "group": "dedupe", "title": f"{a['name']} / {b['name']}",
                      "input": {"kind": "pair", "a": pair_input(a), "b": pair_input(b)},
                      "expected": {"decision": p["label"]}})
    for i, (oid, pes) in enumerate(labels["links"].items(), 1):
        opp = data["opportunities"][oid]
        cases.append({"id": f"bl{i:02d}", "group": "budget_link", "title": f"{oid} {opp['name']}",
                      "input": {"kind": "link", "opportunity": link_input(opp)},
                      "expected": {"pes": pes}})
    (ROOT / "eval" / "cases.yml").write_text(yaml.safe_dump({"cases": cases}, sort_keys=False, width=200))
    print(f"{len(cases)} cases")


if __name__ == "__main__":
    main()
