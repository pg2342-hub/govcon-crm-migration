# govcon-crm-migration

[![ci](https://github.com/pg2342-hub/govcon-crm-migration/actions/workflows/ci.yml/badge.svg)](https://github.com/pg2342-hub/govcon-crm-migration/actions/workflows/ci.yml)

**Demo:** https://pranavgudise.dev/govcon-crm-migration/

A defense startup's CRM grows the way most young CRMs grow. Account names are typed by whoever met the customer, the same office shows up three ways, stages come from a commercial sales template, and the program a deal chases lives only in the notes. Moving that into a federal opportunity model is mostly fuzzy calls: which contracting office is "Army RCCTO", are "L3Harris" and "L3 Harris Technologies Inc." the same company, which RDT&E budget line funds "the IFPC Inc 2 HPM follow-on".

This repo makes those calls with Claude, puts a rule-checkable guard on every answer, and only lets the run go live when a labeled eval says so. Nothing is written to a live CRM. Every record lands in staging as **ready** (owner approves in bulk), **review** (a model changed it, glance at it), or **exception** (a person decides).

## What it does

| Step | Source | How |
|---|---|---|
| Government accounts to sub-agency and contracting office | USAspending.gov office list | Claude picks from the candidate list; guard rejects codes not on the list, evidence not in the record, and office names shared by several codes |
| Duplicate accounts and contacts | the export | Claude answers same, different, or parent/child; guard never merges two records with different office codes |
| Opportunity to RDT&E budget line | FY2027 R-1 (DoD Comptroller PDF) | Claude links a program element only with a quote from the deal's own notes; budget figures come from the R-1, never from the model |
| Partner and competitor UEIs, recent DoD awards | USAspending.gov API | name match with a tie check; ties go to a person |
| Stages, vehicles, amounts, dates, emails | the export | plain rules |

The Comptroller site refuses automated downloads of the R-1 PDF, so the budget lines in this repo come from a hand-checked subset of its pages. `scripts/pull_reference.py` parses a copy saved by hand and refuses to write anything that disagrees with that subset.

The R-1 parser places each number under the column header above it. Reading a row left to right fails on blank cells, and `migrate/r1.py` keeps that naive reader as a baseline so the test shows the difference. In CI the full PDF parse must agree with a hand-checked subset before anything uses it.

## The gate

`eval/` holds 40 labeled cases (20 office mappings, 12 duplicate pairs, 8 budget links) run through [golive-gate](https://pypi.org/project/golive-gate/). Wrong office, wrong merge, or an unsupported budget link is a critical failure, and one critical failure is a NO-GO.

Latest live run (Claude at low effort, three runs, about $1.22 for all 120 graded answers):

| | Worst run | Critical errors | Budget links | Gate |
|---|---|---|---|---|
| Rules only (alias tables and string similarity, what a CSV import tool does) | 25 of 40 | 4 | 6 of 8 | NO-GO |
| Rules plus Claude, guarded | 38 of 40 | 0 | 7 of 8 | NO-GO |

Claude scored 39, 38 and 39 of 40 and never wrote a wrong office, merge or budget line; the guards never had to override one of its answers. It kept ONR's Code 35 as a unit of ONR rather than merging it (the label says merge), and on one run it declined to link deal O004 because the deal is titled S&T while its notes call the line 6.4, which the record does not settle. The gate requires every budget link on every run, so it says NO-GO; the labels and the bar were not changed.

Reference data note: USAspending lists Marine Corps Systems Command's contracting office (M67854) only as "COMMANDER". `data/ref/offices.json` records the names a customer team actually uses for it, and both resolvers read them. Before that was added, both resolvers missed it and the rules baseline wrote NAVAIR's code instead.

The full migration with Claude costs about $0.66 for 280 records and 88 model calls.

### What the live runs caught

- The first run scored 34 of 40 because the evidence check rejected correct merges: Claude quoted several fields at once (`"name": "Leidos Inc.", "city": "Reston"`). The check now verifies each quoted value against the record.
- USAspending's recipient autocomplete stopped returning UEIs, and the obvious fuzzy match sent "SAIC" to "Apogee-SAIC Capabilities Integrator". UEIs now come from the recipient search, a name must match exactly once legal words are removed, and when several parent records share a name one is taken only if it holds five times the contract dollars of the next (`tests/test_enrich.py` runs on a saved snapshot).

## Run it

```bash
pip install -r requirements.txt
python scripts/make_export.py                               # regenerate the synthetic export
python -m migrate.pipeline --resolver rules                  # offline, no key
cd eval && golive run golive.yml --agent agents:rules_agent  # rules baseline through the gate
```

With `ANTHROPIC_API_KEY` set, `--resolver claude --enrich` runs the full migration and `golive run golive.yml` runs the Claude gate three times. The `live run` workflow does both in CI, and `ci` replays the recorded Claude outputs so the gate is checked on every push without a key.

## Data

The CRM export is synthetic: a made-up counter-drone company, Kestrel Point Systems. Every record, person and email in it is invented. The government offices and companies it names are real public entities, and the office codes, budget lines and award data come from public government sources.
