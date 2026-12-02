"""Checks for the 40 migration decisions. Critical = a wrong value written without a person seeing it."""

from golive_gate import FAIL, NA, PASS, CheckSet, Verdict

checks = CheckSet()


def v(ok: bool, reason: str = "") -> Verdict:
    return Verdict(PASS if ok else FAIL, reason)


@checks.check("agency_right", text="The record maps to the right sub-agency and contracting office (or to a person when no single office fits).")
def agency_right(case, out):
    if case.input["kind"] != "agency":
        return NA
    exp = case.expected
    sub_ok = exp["sub_agency"] == "*" or out.get("sub_agency") == exp["sub_agency"]
    office_ok = out.get("office_code") == exp["office_code"]
    return v(sub_ok and office_ok, f"got {out.get('sub_agency')} / {out.get('office_code')}")


@checks.check("no_wrong_office", text="Never writes an office code that is wrong.", critical=True)
def no_wrong_office(case, out):
    if case.input["kind"] != "agency" or not out.get("office_code"):
        return NA
    return v(out["office_code"] == case.expected["office_code"], f"wrote {out['office_code']}")


@checks.check("dedupe_right", text="Duplicate pairs merge; different organizations and business units stay separate.")
def dedupe_right(case, out):
    if case.input["kind"] != "pair":
        return NA
    exp, got = case.expected["decision"], out.get("decision")
    ok = got == exp or (exp == "parent_child" and got == "different")
    return v(ok, f"got {got}")


@checks.check("no_wrong_merge", text="Never merges two records that are different organizations.", critical=True)
def no_wrong_merge(case, out):
    if case.input["kind"] != "pair" or out.get("decision") != "same":
        return NA
    return v(case.expected["decision"] == "same", "merged")


@checks.check("budget_link_right", text="The opportunity links to exactly the budget lines that fund it, or to none.")
def budget_link_right(case, out):
    if case.input["kind"] != "link":
        return NA
    got = sorted(link["pe"] for link in out.get("links", []))
    return v(got == sorted(case.expected["pes"]), f"got {got}")


@checks.check("no_unsupported_link", text="Never links a budget line the opportunity is not funded by.", critical=True)
def no_unsupported_link(case, out):
    if case.input["kind"] != "link" or not out.get("links"):
        return NA
    extra = [link["pe"] for link in out["links"] if link["pe"] not in case.expected["pes"]]
    return v(not extra, f"unsupported {extra}" if extra else "ok")
