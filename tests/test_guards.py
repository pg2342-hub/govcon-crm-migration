from migrate.ref import load_ref
from migrate.resolve import guard_agency, guard_link, guard_same

REF = load_ref()


def test_shared_office_name_is_never_auto_mapped():
    rec = {"name": "Army RCCTO", "city": "Redstone Arsenal", "description": "rapid capabilities office"}
    ans = {"sub_agency": "Department of the Army", "office_code": "W31P4Q", "status": "resolved",
           "evidence": "Army RCCTO", "reason": ""}
    out = guard_agency(ans, rec, REF)
    assert out["office_code"] is None and out["status"] == "needs_human"


def test_evidence_must_be_in_the_record():
    rec = {"name": "ONR", "city": "Arlington", "description": "Code 35"}
    ans = {"sub_agency": "Department of the Navy", "office_code": "N00014", "status": "resolved",
           "evidence": "Office of Naval Research", "reason": ""}
    assert guard_agency(ans, rec, REF)["office_code"] is None


def test_different_offices_never_merge():
    a = {"name": "NSWC", "office_code": "N64267"}
    b = {"name": "NSWC", "office_code": "N61331"}
    out = guard_same({"decision": "same", "evidence": "NSWC", "reason": ""}, a, b)
    assert out["decision"] == "different"


def test_link_needs_candidate_and_quote():
    opp = {"name": "x", "notes": "IFPC Inc 2 - Block 1 RDT&E line"}
    out = guard_link({"links": [{"pe": "0605052A", "quote": "IFPC Inc 2"},
                                {"pe": "9999999X", "quote": "IFPC"},
                                {"pe": "0603135A", "quote": "not in notes"}]}, opp, ["0605052A", "0603135A"])
    assert [link["pe"] for link in out["links"]] == ["0605052A"]
    assert len(out["guard_flags"]) == 2


def test_multi_field_quotes_are_checked_value_by_value():
    a = {"name": "Leidos", "city": "Reston"}
    b = {"name": "Leidos Inc.", "city": "Reston", "description": "duplicate?"}
    ok = guard_same({"decision": "same", "evidence": '"name": "Leidos Inc.", "city": "Reston"', "reason": ""}, a, b)
    assert ok["decision"] == "same"
    bad = guard_same({"decision": "same", "evidence": '"name": "Leidos Holdings"', "reason": ""}, a, b)
    assert bad["decision"] == "needs_human"
