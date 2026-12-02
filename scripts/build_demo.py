"""Build docs/index.html from the run outputs.

Reads results/runs/<resolver>/{health,staging}.json and eval/recorded/<agent>/results.json,
so a new live run rebuilds the page with the same design.

    python scripts/build_demo.py && python scripts/demo_chrome.py docs/index.html --repo govcon-crm-migration
"""

from __future__ import annotations

import csv
import json
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = "govcon-crm-migration"
STATES = [("rules", "Rules only"), ("claude", "Rules plus Claude")]
CRIT = {"no_wrong_office", "no_wrong_merge", "no_unsupported_link"}
GROUPS = {"ag": "Office mapping", "dd": "Duplicates", "bl": "Budget links"}


def e(x) -> str:
    return escape("" if x is None else str(x))


def usd(v) -> str:
    if v is None:
        return "blank"
    if v >= 1e6:
        return f"${v / 1e6:,.1f}M"
    if v >= 1e3:
        return f"${v / 1e3:,.0f}K"
    return f"${v:,.0f}"


def thousands(v) -> str:
    """R-1 figures are in thousands of dollars."""
    return "" if v is None else f"${v / 1000:,.1f}M"


def load_run(kind: str) -> dict | None:
    d = ROOT / "results" / "runs" / kind
    if not (d / "health.json").exists():
        return None
    with open(d / "exceptions.csv", newline="") as f:
        exc = list(csv.DictReader(f))
    return {"health": json.load(open(d / "health.json")), "staged": json.load(open(d / "staging.json")), "exc": exc}


def load_eval(kind: str) -> dict | None:
    p = ROOT / "eval" / "recorded" / kind / "results.json"
    return json.load(open(p)) if p.exists() else None


# ------------------------------------------------------------------ gate card

def case_state(case: dict) -> str:
    runs = case["runs"]
    if any(set(r["failed_checks"]) & CRIT for r in runs):
        return "crit"
    return "pass" if all(r["passed"] for r in runs) else "fail"


def gate_row(kind: str, label: str, sub: str, ev: dict) -> str:
    cells = []
    for c in ev["cases"]:
        st = case_state(c)
        word = {"pass": "passed", "fail": "failed", "crit": "failed with a critical error"}[st]
        cells.append(f'<a class="cell {st}" href="#case-{c["id"]}" data-case="{c["id"]}" '
                     f'aria-label="{e(label)} case {c["id"]} {word}"></a>')
    runs = ev["summary"]["by_run"]
    worst = min(r["passed"] for r in runs)
    crit = max(r["critical"] for r in runs)
    total = runs[0]["total"]
    nruns = len(runs)
    go = ev["decision"] == "go"
    score_note = f"of {total}{f', worst of {nruns} runs' if nruns > 1 else ''}"
    crit_note = f"{crit} critical" if crit else "no critical errors"
    runs_note = f"{nruns} runs" if nruns > 1 else "1 run"
    return (
        f'<div class="vrow"><div class="vwho"><b>{e(label)}</b><span>{e(sub)}, {runs_note}</span></div>'
        f'<div class="strip" role="group" aria-label="{e(label)}: every case">{"".join(cells)}</div>'
        f'<div class="vscore"><b>{worst}</b><span>{score_note}<br>{crit_note}</span></div>'
        f'<span class="gate {"go" if go else "nogo"}">{"GO" if go else "NO-GO"}</span></div>'
    )


# ------------------------------------------------------------------ per-state panels

def funnel_svg(h: dict) -> str:
    f = h["funnel"]
    w, x0, bar_h, gap = 600, 190, 30, 14
    scale = (w - x0 - 70) / f["exported"]
    rows = [("Exported", f["exported"], "var(--ink-2)"), ("After merging duplicates", f["after_dedupe"], "var(--ink-2)"),
            ("Ready", f["ready"], "var(--green)"), ("Review", f["review"], "var(--green-wash)"),
            ("Exception", f["exception"], "var(--ink)")]
    parts, y = [], 8
    for name, n, color in rows:
        bw = max(n * scale, 2)
        stroke = ' stroke="var(--green)" stroke-width="1.5"' if name == "Review" else ""
        parts.append(f'<text x="{x0 - 12}" y="{y + 20}" text-anchor="end" class="fl">{e(name)}</text>'
                     f'<rect x="{x0}" y="{y}" width="{bw:.1f}" height="{bar_h}" rx="5" fill="{color}"{stroke}/>'
                     f'<text x="{x0 + bw + 8:.1f}" y="{y + 20}" class="fn">{n}</text>')
        y += bar_h + gap
        if name == "After merging duplicates":
            y += 10
    return (f'<svg class="funnel" viewBox="0 0 {w} {y}" role="img" aria-label="Records from export to staging: '
            f'{f["exported"]} exported, {f["after_dedupe"]} after merging, {f["ready"]} ready, {f["review"]} review, '
            f'{f["exception"]} exception">{"".join(parts)}</svg>')


def summary_bar(h: dict) -> str:
    f = h["funnel"]
    tot = f["ready"] + f["review"] + f["exception"]
    segs = "".join(f'<span class="sb {k}" style="flex:{f[k]}" title="{f[k]} {k}"></span>' for k in ("ready", "review", "exception") if f[k])
    cost = h.get("model_cost_usd") or 0
    calls = h.get("model_calls") or 0
    model = f"${cost:,.2f} for {calls} model calls" if calls else "no model calls"
    return (
        f'<div class="sum"><div class="sumbar" aria-hidden="true">{segs}</div><div class="sumk">'
        f'<div><b>{f["ready"]}</b><span><i class="k ready"></i>ready, owner approves in bulk</span></div>'
        f'<div><b>{f["review"]}</b><span><i class="k review"></i>review, a person glances at it</span></div>'
        f'<div><b>{f["exception"]}</b><span><i class="k exception"></i>exception, a person decides</span></div>'
        f'<div><b>{h["merged"]}</b><span>duplicates merged, {h["parent_links"]} kept as parent and unit</span></div>'
        f'</div><p class="sumnote">{tot} staged records from {f["exported"]} exported. Model cost: {model}.</p></div>'
    )


def exceptions_board(kind: str, run: dict) -> str:
    by: dict[str, list] = {}
    for x in run["exc"]:
        by.setdefault(x["type"], []).append(x)
    tiles, details = [], []
    for i, (t, items) in enumerate(sorted(by.items(), key=lambda kv: -len(kv[1]))):
        tid = f"{kind}-x{i}"
        tiles.append(f'<button type="button" class="tile" aria-expanded="{"true" if i == 0 else "false"}" aria-controls="{tid}">'
                     f'<b>{len(items)}</b><span>{e(t)}</span></button>')
        rows = "".join(f'<tr><td class="n">{e(x["record"])}</td><td>{e(x["detail"])}</td></tr>' for x in items)
        details.append(f'<div class="xd" id="{tid}"{"" if i == 0 else " hidden"}><table class="t"><thead><tr><th>Record</th>'
                       f'<th>What a person sees</th></tr></thead><tbody>{rows}</tbody></table></div>')
    return f'<div class="tiles">{"".join(tiles)}</div>{"".join(details)}'


def offices_table(run: dict, labels: dict, offices: dict) -> str:
    rows = []
    for o in run["staged"]["organizations"]:
        if o["kind"] != "gov_office":
            continue
        lab = labels["agency"].get(o["id"], {})
        code = o.get("office_code")
        if code:
            office = offices.get(code, {})
            got = f'<span class="code">{e(code)}</span> {e(office.get("name", ""))}'
        else:
            got = '<span class="muted">to a person</span>'
        if lab:
            sub_ok = lab.get("sub_agency") in ("*", o.get("sub_agency"))
            if code and code != lab.get("office_code"):
                verdict = '<span class="v bad crit">Wrong office</span>'
            elif not sub_ok:
                verdict = '<span class="v bad">Wrong agency</span>'
            elif code == lab.get("office_code"):
                verdict = '<span class="v ok">Right</span>'
            else:
                verdict = '<span class="v bad">Missed</span>'
        else:
            verdict = ""
        flags = ", ".join(o.get("guard_flags") or [])
        merged = o.get("merged_from")
        name = e(o["crm_name"]) + (f'<div class="ch">merged {e(", ".join(merged))}</div>' if merged else "")
        rows.append(f'<tr><td class="n">{e(o["id"])}</td><td>{name}</td><td>{e(o.get("sub_agency") or "not identified")}</td>'
                    f'<td>{got}{f"<div class=ch>guard: {e(flags)}</div>" if flags else ""}</td><td>{verdict}</td></tr>')
    return ('<div class="scroll"><table class="t"><thead><tr><th>ID</th><th>CRM name</th><th>Sub-agency</th>'
            f'<th>Contracting office</th><th>Label</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>')


def budget_table(run: dict, labels: dict) -> str:
    want = {k: set(v) for k, v in labels["links"].items()}
    rows = []
    for o in run["staged"]["opportunities"]:
        if o["id"] not in want:
            continue
        got = {b["pe"] for b in o["budget_lines"]}
        right = got == want[o["id"]]
        unsupported = got - want[o["id"]]
        verdict = '<span class="v ok">Right</span>' if right else (
            '<span class="v bad crit">Unsupported line</span>' if unsupported else '<span class="v bad">Missed</span>')
        if o["budget_lines"]:
            lines = "".join(
                f'<div class="bl"><span class="code">{e(b["pe"])}</span> {e(b["title"])}'
                f'<div class="ch">FY25 actual {thousands(b["fy2025_actuals"]) or "none"}, FY26 {thousands(b["fy2026_total"]) or "none"}, '
                f'FY27 request <b>{thousands(b["fy2027_total"]) or "none"}</b>. R-1 page {e(b["page"])}</div>'
                f'<div class="q">&ldquo;{e(b["quote"])}&rdquo;</div></div>' for b in o["budget_lines"])
        else:
            lines = '<span class="muted">no line</span>'
        rows.append(f'<tr><td class="n">{e(o["id"])}</td><td>{e(o["title"])}<div class="ch">{usd(o["value_usd"])}</div></td>'
                    f'<td>{lines}</td><td>{verdict}</td></tr>')
    return ('<div class="scroll"><table class="t"><thead><tr><th>ID</th><th>Opportunity</th><th>Budget line, figures from the R-1</th>'
            f'<th>Label</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>')


def partners_table(run: dict) -> str:
    rows = []
    for o in run["staged"]["organizations"]:
        if o["kind"] != "company":
            continue
        u = o.get("usaspending")
        if not u:
            rows.append(f'<tr><td>{e(o["crm_name"])}</td><td colspan="3" class="muted">not enriched in this run</td></tr>')
            continue
        if u.get("status") != "resolved":
            cands = ", ".join(u.get("candidates") or [])
            rows.append(f'<tr><td>{e(o["crm_name"])}</td><td class="muted">to a person</td><td colspan="2">{e(u.get("reason"))}'
                        f'{f"<div class=ch>{e(cands)}</div>" if cands else ""}</td></tr>')
            continue
        dc = u.get("dod_contracts") or {}
        top = (dc.get("top_awards") or [{}])[0]
        top_s = f'{usd(top.get("amount"))}, {e(top.get("sub_agency"))}' if top else ""
        merged = o.get("merged_from")
        name = e(o["crm_name"]) + (f'<div class="ch">merged {e(", ".join(merged))}</div>' if merged else "")
        rows.append(f'<tr><td>{name}</td><td><span class="code">{e(u["uei"])}</span><div class="ch">{e(u["recipient_name"])}</div></td>'
                    f'<td class="num">{dc.get("awards_found", 0)}{"+" if dc.get("awards_found") == 100 else ""}</td><td>{top_s}</td></tr>')
    return ('<div class="scroll"><table class="t"><thead><tr><th>CRM name</th><th>UEI, USAspending name</th>'
            f'<th>DoD contracts</th><th>Largest</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>')


def cases_table(evs: dict) -> str:
    base = evs.get("claude") or evs.get("rules")
    rows = []
    for c in base["cases"]:
        cells = []
        for kind, _label in STATES:
            ev = evs.get(kind)
            if not ev:
                continue
            cc = next(x for x in ev["cases"] if x["id"] == c["id"])
            st = case_state(cc)
            fails = sorted({f for r in cc["runs"] for f in r["failed_checks"]})
            reasons = sorted({r["verdicts"][f]["reason"] for r in cc["runs"] for f in r["failed_checks"] if r["verdicts"][f]["reason"]})
            if st == "pass":
                cells.append('<td class="v ok">Pass</td>')
            else:
                cls = "v bad crit" if st == "crit" else "v bad"
                cells.append(f'<td class="{cls}">{e(", ".join(f.replace("_", " ") for f in fails))}'
                             f'<div class="why">{e("; ".join(reasons))}</div></td>')
        rows.append(f'<tr id="case-{c["id"]}" data-tier="{c["id"][:2]}"><td class="n">{e(c["id"])}</td>'
                    f'<td class="tx">{e(c["title"])}</td>{"".join(cells)}</tr>')
    heads = "".join(f"<th>{e(label)}</th>" for kind, label in STATES if evs.get(kind))
    counts = {g: sum(1 for c in base["cases"] if c["id"].startswith(g)) for g in GROUPS}
    seg = ('<div class="seg" role="radiogroup" aria-label="Show cases"><button type="button" role="radio" aria-checked="true" '
           f'data-t="all">All&nbsp; <span>{len(base["cases"])}</span></button>'
           + "".join(f'<button type="button" role="radio" aria-checked="false" data-t="{g}">{n}&nbsp; <span>{counts[g]}</span></button>'
                     for g, n in GROUPS.items()) + "</div>")
    return (f'{seg}<div class="scroll"><table class="t" id="cases"><thead><tr><th>Case</th><th>Record</th>{heads}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>')


CSS = (ROOT / "scripts" / "demo_base.css").read_text() + """
.stateseg{margin:44px 0 0}
.statepanel[hidden]{display:none}
.vnote{margin:0;padding:14px 24px;border-top:1px solid var(--rule);font-size:15px;color:var(--ink-2)}
.verdict .strip{grid-template-columns:repeat(20,minmax(0,1fr))}
.sum{border:1px solid var(--rule);border-radius:16px;background:#f7f7f5;padding:20px 24px}
.sumbar{display:flex;gap:3px;height:16px;border-radius:6px;overflow:hidden}
.sb.ready{background:var(--green)}.sb.review{background:var(--green-wash);box-shadow:inset 0 0 0 1.5px var(--green)}.sb.exception{background:var(--ink)}
.sumk{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:16px;margin-top:16px}
.sumk b{display:block;font:300 34px/1 var(--serif);font-variant-numeric:tabular-nums}
.sumk span{display:block;color:var(--ink-2);font-size:14px;line-height:1.35;margin-top:6px}
.k{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:6px;vertical-align:0}
.k.ready{background:var(--green)}.k.review{background:var(--green-wash);box-shadow:inset 0 0 0 1.5px var(--green)}.k.exception{background:var(--ink)}
.sumnote{margin:14px 0 0;color:var(--ink-2);font-size:14px}
.funnel{width:100%;max-width:640px;height:auto;display:block;margin:8px 0 0}
.funnel .fl{font:400 13px var(--sans);fill:var(--ink-2)}
.funnel .fn{font:400 14px var(--mono);fill:var(--ink);font-variant-numeric:tabular-nums}
.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px;margin:0 0 14px}
.tile{display:flex;flex-direction:column;align-items:flex-start;text-align:left;border:1px solid var(--rule);border-radius:14px;background:#f7f7f5;padding:14px 16px;cursor:pointer;color:var(--ink);font:inherit}
.tile b{display:block;font:300 30px/1 var(--serif)}
.tile span{display:block;font-size:14px;color:var(--ink-2);margin-top:6px}
.tile[aria-expanded=true]{background:var(--ink);color:var(--paper);border-color:var(--ink)}
.tile[aria-expanded=true] span{color:rgb(244 242 236/.8)}
.code{font:400 13px var(--mono)}
.muted{color:var(--ink-2)}
.q{font-size:13px;color:var(--ink-2);margin-top:4px;font-style:italic}
.bl+.bl{margin-top:10px}
.num{font-variant-numeric:tabular-nums}
.scroll{overflow-x:auto}
@media (max-width:640px){.sumk{grid-template-columns:repeat(2,minmax(0,1fr))}.sum{padding:18px}}
"""


def page() -> str:
    labels = json.load(open(ROOT / "eval" / "labels.json"))
    offices = {o["code"]: o for o in json.load(open(ROOT / "data" / "ref" / "offices.json"))["offices"]}
    runs = {k: load_run(k) for k, _ in STATES}
    evs = {k: load_eval(k) for k, _ in STATES}
    states = [(k, label) for k, label in STATES if runs[k]]
    default = states[-1][0]
    r1_kind = runs[default]["health"]["r1"]

    gate = "".join(gate_row(k, label, sub, evs[k]) for (k, label), sub in
                   zip(STATES, ["Alias tables and string similarity", "Guarded answers, low effort"], strict=True) if evs.get(k))
    ncases = len((evs.get("claude") or evs["rules"])["cases"])
    note = ""
    ce = evs.get("claude")
    if ce:
        fails = [(c["id"], r["output"]) for c in ce["cases"] for r in c["runs"] if not r["passed"]]
        safe = all((o.get("office_code") is None) if cid.startswith("ag") else (o.get("decision") != "same")
                   if cid.startswith("dd") else not o.get("links") for cid, o in fails)
        answers = sum(len(c["runs"]) for c in ce["cases"])
        if fails and safe and not any(r["critical"] for r in ce["summary"]["by_run"]):
            note = (f'<p class="vnote">Claude wrote no wrong office, merge or budget line in {answers} graded answers. '
                    f'Each of its {len(fails)} misses across three runs either sent the record to a person or kept two records apart, '
                    'so the gate holds the run for review instead of letting it through.</p>')

    seg = ('<div class="seg stateseg" role="radiogroup" aria-label="Which migration run">'
           + "".join(f'<button type="button" role="radio" aria-checked="{"true" if k == default else "false"}" data-state="{k}">{e(label)}</button>'
                     for k, label in states) + "</div>")
    panels = []
    for k, _label in states:
        run = runs[k]
        h = run["health"]
        cov = h["coverage"]
        panels.append(f"""
<div class="statepanel" data-state="{k}"{"" if k == default else " hidden"}>
{summary_bar(h)}
<div class="layout"><div class="content">
  <h2 id="funnel-{k}">From export to staging</h2>
  <p class="point">Nothing is written to a live CRM. Every record lands in staging with a status, and only <b>ready</b> records go across without a person looking.</p>
  {funnel_svg(h)}
  <h2 id="exceptions-{k}">What a person has to decide</h2>
  <p class="note">Select a tile to see its records.</p>
  {exceptions_board(k, run)}
  <h2 id="offices-{k}">Government accounts to contracting offices</h2>
  <p class="note">{cov["gov_offices_mapped"]} of {cov["gov_offices_total"]} offices mapped. An office name shared by several USAspending codes is never mapped automatically; it goes to a person.</p>
  {offices_table(run, labels, offices)}
  <h2 id="budget-{k}">Deals to RDT&amp;E budget lines</h2>
  <p class="note">The eight deals whose notes name a program. A line is linked only with a quote from the deal's own notes; the dollar figures come from the FY2027 R-1, never from the model.</p>
  {budget_table(run, labels)}
  <h2 id="partners-{k}">Partners and competitors on USAspending</h2>
  <p class="note">{cov["companies_with_uei"]} of {cov["companies_total"]} companies matched to one UEI. A name that ties across several recipients goes to a person. Contracts are DoD awards since October 2023.</p>
  {partners_table(run)}
</div>
<aside class="side" aria-label="About this build">
  <nav aria-label="On this page"><a href="#funnel-{k}">From export to staging</a><a href="#exceptions-{k}">What a person decides</a><a href="#offices-{k}">Contracting offices</a><a href="#budget-{k}">Budget lines</a><a href="#partners-{k}">Partners on USAspending</a><a href="#gate">Every gate case</a></nav>
  <div><h3>Data</h3><p>The CRM export is synthetic: an invented counter-drone company with {h["funnel"]["exported"]} records, every person and email made up. Offices, UEIs and contract awards come from USAspending.gov. Budget lines come from the FY2027 R-1 published by the DoD Comptroller ({"full exhibit" if r1_kind == "full" else "hand-checked subset"}).</p></div>
  <div><h3>Run it yourself</h3><p>Python 3.12. The rules run needs no key.</p><pre>pip install -r requirements.txt
python -m migrate.pipeline --resolver rules</pre></div>
  <div><a class="pill" href="https://github.com/pg2342-hub/{REPO}">Code on GitHub</a></div>
</aside></div>
</div>""")

    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>CRM to federal migration</title>
<meta name="description" content="Moves a defense startup's CRM export into a federal opportunity model. Rules alone fail the go-live gate; guarded Claude answers pass it.">
<style>{CSS}</style></head><body><main>
<div class="head">
<h1>CRM to federal migration</h1>
<p class="lead">Moves a defense startup's commercial CRM export into a federal model: each government account mapped to its contracting office, duplicates merged, and each deal tied to the RDT&amp;E budget line that funds it. Claude makes the fuzzy calls, a rule checks every answer, and a labeled eval decides whether the run goes live.</p>
</div>
<section class="verdict" aria-labelledby="verdict-h">
  <div class="vhead"><h2 id="verdict-h">Same {ncases} labeled decisions, same gate</h2><p>Gate: <b>no wrong office, merge or budget line; 38 of 40 right</b></p></div>
  {gate}
  {note}
  <div class="legend"><span><i class="pass"></i>Passed</span><span><i class="fail"></i>Failed</span><span><i class="crit"></i>Critical error</span><span>Each square is one decision. Select one to read it.</span></div>
</section>
{seg}
{"".join(panels)}
<section class="cases-sec"><h2 id="gate">Every gate case</h2>
<p class="note">Office mapping, duplicate pairs and budget links, each graded against a label. A case passes only if it passes in every run.</p>
{cases_table(evs)}</section>
</main>
<script>
const radios=(sel,fn)=>{{const bs=[...document.querySelectorAll(sel)];bs.forEach(b=>b.addEventListener('click',()=>{{bs.forEach(x=>x.setAttribute('aria-checked',String(x===b)));fn(b)}}))}};
radios('.stateseg button',b=>document.querySelectorAll('.statepanel').forEach(p=>p.hidden=p.dataset.state!==b.dataset.state));
radios('.cases-sec .seg button',b=>{{const t=b.dataset.t;document.querySelectorAll('#cases tbody tr').forEach(r=>r.hidden=!(t==='all'||r.dataset.tier===t))}});
document.querySelectorAll('.tiles').forEach(g=>{{const ts=[...g.querySelectorAll('.tile')];ts.forEach(t=>t.addEventListener('click',()=>{{ts.forEach(x=>{{const on=x===t;x.setAttribute('aria-expanded',String(on));document.getElementById(x.getAttribute('aria-controls')).hidden=!on}})}}))}});
document.querySelectorAll('.cell').forEach(c=>c.addEventListener('click',()=>{{document.querySelectorAll('#cases tr.lit').forEach(r=>r.classList.remove('lit'));document.querySelectorAll('#cases tbody tr').forEach(r=>r.hidden=false);const row=document.getElementById('case-'+c.dataset.case);row&&row.classList.add('lit')}}));
</script></body></html>
"""


def main() -> None:
    out = ROOT / "docs" / "index.html"
    out.parent.mkdir(exist_ok=True)
    out.write_text(page())
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
