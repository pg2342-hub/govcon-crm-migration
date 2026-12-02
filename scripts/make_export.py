"""Write the synthetic commercial-CRM export in data/export/.

Kestrel Point Systems is a made-up counter-drone company. Its CRM grew the way most
young defense startups' CRMs grow: account names typed by whoever met the customer,
duplicates, stages from a commercial sales template, amounts in four formats, and the
program it is chasing written only in the notes. Government offices and the companies
named here are real public entities; every record, person and email is invented.

Run: python scripts/make_export.py
"""

from __future__ import annotations

import csv
import random
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "data" / "export"
rng = random.Random(20261202)

# (account id, name as typed in the CRM, type, city, notes)
GOV_ACCOUNTS = [
    ("A001", "Army RCCTO", "Customer", "Redstone Arsenal", "Rapid capabilities office, HPM and C-sUAS prototypes"),
    ("A002", "Army Rapid Capabilities & Critical Tech Office", "Customer", "Huntsville", "same people as RCCTO? check"),
    ("A003", "ONR", "Customer", "Arlington", "Code 35, directed energy"),
    ("A004", "Office of Naval Research - Arlington", "Customer", "Arlington", "ONR main office"),
    ("A005", "Marine Corps Systems Command (MCSC)", "Customer", "Quantico", "PM GBAD, LAAD counter-drone"),
    ("A006", "AFRL Directed Energy (Kirtland)", "Prospect", "Albuquerque", "directed energy directorate; contracting office not confirmed yet"),
    ("A007", "AFRL/RI Rome NY", "Prospect", "Rome", "information directorate, C2 integration"),
    ("A008", "SOCOM HQ", "Prospect", "Tampa", "SOF AT&L, met at SOF Week"),
    ("A009", "MDA", "Prospect", "Huntsville", "Golden Dome interest"),
    ("A010", "DARPA", "Prospect", "Arlington", "TTO program manager"),
    ("A011", "DIU", "Customer", "Mountain View", "CSO for counter-UAS, Replicator 2"),
    ("A012", "ARL Adelphi (ACC-APG)", "Prospect", "Adelphi", "Army Research Lab, contracts through ACC-APG Adelphi"),
    ("A013", "PEO Missiles & Space", "Customer", "Redstone Arsenal", "PEO M&S contracting office"),
    ("A014", "CBP Air and Marine Ops", "Prospect", "Washington", "border counter-drone"),
    ("A015", "NAVAIR Pax River", "Prospect", "Patuxent River", "PMA-263 small UAS"),
    ("A016", "Space Development Agency", "Prospect", "Washington", "not core, tracking layer"),
    ("A017", "NSWC Dahlgren", "Customer", "Dahlgren", "directed energy test range"),
    ("A018", "Marine Corps Sys Cmd", "Customer", "Quantico", "dup of MCSC?"),
    ("A019", "AFRL PZL", "Customer", "Wright-Patterson AFB", "contracting for AFRL directorates"),
    ("A020", "USCG", "Prospect", "Washington", "cutter self-defense"),
]

# Real companies as partners/competitors (public vendors; not customers of the build)
COMPANY_ACCOUNTS = [
    ("A101", "Lockheed Martin Corp", "Partner", "Bethesda", "prime on two Army bids"),
    ("A102", "Lockheed Martin Missiles and Fire Control", "Partner", "Grand Prairie", "MFC business unit, separate team"),
    ("A103", "L3Harris", "Partner", "Melbourne", "radar teaming"),
    ("A104", "L3 Harris Technologies Inc.", "Partner", "Melbourne", "NDA signed 3/2026"),
    ("A105", "Anduril", "Competitor", "Costa Mesa", "Lattice C2"),
    ("A106", "Anduril Industries", "Competitor", "Costa Mesa", "competitor on DIU CSO"),
    ("A107", "Raytheon", "Partner", "Arlington", "Coyote interceptor pairing"),
    ("A108", "RTX Corporation", "Partner", "Arlington", "parent company of Raytheon"),
    ("A109", "SAIC", "Partner", "Reston", "integration partner"),
    ("A110", "Leidos", "Partner", "Reston", "systems integration, Navy"),
    ("A111", "Northrop Grumman", "Partner", "Falls Church", "FAAD C2 integration"),
    ("A112", "BAE Systems Inc", "Partner", "Falls Church", "APKWS"),
    ("A113", "General Dynamics Land Systems", "Partner", "Sterling Heights", "vehicle integration"),
    ("A114", "Booz Allen Hamilton", "Partner", "McLean", "SETA at RCCTO"),
    ("A115", "Kratos Defense", "Partner", "San Diego", "targets for testing"),
    ("A116", "AeroVironment", "Competitor", "Arlington", "Switchblade"),
    ("A117", "Leidos Inc.", "Partner", "Reston", "duplicate?"),
    ("A118", "Northrop", "Partner", "Falls Church", ""),
]

STAGES = ["Prospecting", "Qualification", "Needs Analysis", "Value Proposition", "Proposal/Price Quote",
          "Negotiation/Review", "Closed Won", "Closed Lost"]
VEHICLES = ["OTA", "Other Transaction (OT)", "SBIR Ph II", "SBIR Phase I", "IDIQ task order", "BAA", "CSO",
            "Direct to Phase II", "GSA", "", "TBD", "sole source"]
AMOUNT_FORMATS = [lambda v: f"${v / 1e6:.1f}M", lambda v: str(int(v)), lambda v: f"{v / 1e6:.2f} mil",
                  lambda v: f"${int(v):,}"]
DATE_FORMATS = [lambda y, m, d: f"{m}/{d}/{y}", lambda y, m, d: f"{y}-{m:02d}-{d:02d}",
                lambda y, m, d: f"{d:02d}-{['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][m-1]}-{y}"]

# Opportunities whose notes name the program they chase (these feed the budget-line eval)
KEYED_OPPS = [
    ("O001", "HPM pod prototype follow-on", "A001", "Negotiation/Review", 14_500_000,
     "Follow-on to the IFPC Inc 2 high power microwave prototypes. Funding sits in the IFPC Inc 2 - Block 1 RDT&E line."),
    ("O002", "C-sUAS advanced tech demo", "A001", "Proposal/Price Quote", 6_200_000,
     "Army counter small UAS advanced technology line (6.3). Demo at Yuma, spring."),
    ("O003", "LAAD vehicle-mounted HPM", "A005", "Qualification", 9_800_000,
     "PM GBAD. Marine Corps ground combat and support system RDT&E per the PM's slide."),
    ("O004", "ONR DE&EW S&T", "A003", "Needs Analysis", 3_100_000,
     "Directed energy and electric weapon systems, Navy 6.4 line, Code 35 sponsor."),
    ("O005", "Sustainment and spares FY27", "A013", "Prospecting", 1_200_000,
     "O&M funded spares and field service for fielded units. No RDT&E money involved."),
    ("O006", "Competitive intel: THAAD radar", "A009", "Prospecting", 0,
     "Not our opportunity. Tracking a competitor's THAAD radar work for teaming only."),
    ("O007", "Launched effects counter-swarm", "A013", "Qualification", 4_400_000,
     "Army unmanned aerial systems launched effects advanced technology development, counter-swarm payload."),
    ("O008", "Non-lethal effects test support", "A005", "Needs Analysis", 750_000,
     "Joint non-lethal weapons testing, Marine Corps line. HPM counts as non-lethal for this office."),
]


def write(name: str, header: list[str], rows: list[list]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / name, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def main() -> None:
    accounts = [[a, n, t, c, notes] for a, n, t, c, notes in GOV_ACCOUNTS + COMPANY_ACCOUNTS]
    write("accounts.csv", ["Account ID", "Account Name", "Type", "Billing City", "Description"], accounts)

    opps = []
    for oid, name, acct, stage, amount, notes in KEYED_OPPS:
        y, m, d = 2027, rng.randint(1, 9), rng.randint(1, 28)
        opps.append([oid, name, acct, stage, rng.choice(AMOUNT_FORMATS)(amount) if amount else "",
                     rng.choice(DATE_FORMATS)(y, m, d), rng.choice(VEHICLES), notes])
    gov_ids = [a[0] for a in GOV_ACCOUNTS]
    topics = ["counter-drone sensor fusion", "HPM effects testing", "vehicle integration study", "C2 interface",
              "base defense pilot", "training and fielding", "SBIR topic response", "range time", "swarm defeat demo",
              "EW integration", "site survey", "follow-on production estimate"]
    for i in range(9, 141):
        y = rng.choice([2025, 2026, 2026, 2027])
        m, d = rng.randint(1, 12), rng.randint(1, 28)
        amount = rng.choice([150_000, 250_000, 750_000, 1_100_000, 1_800_000, 2_500_000, 4_000_000])
        stage = rng.choice(STAGES)
        row = [f"O{i:03d}", f"{rng.choice(topics).capitalize()} {i}", rng.choice(gov_ids), stage,
               rng.choice(AMOUNT_FORMATS)(amount), rng.choice(DATE_FORMATS)(y, m, d), rng.choice(VEHICLES), ""]
        if i % 17 == 0:
            row[4] = "see notes"  # unparseable amount
        if i % 23 == 0:
            row[2] = "A999"  # account that does not exist
        if i % 29 == 0:
            row[5] = ""  # missing close date
        opps.append(row)
    write("opportunities.csv", ["Opportunity ID", "Opportunity Name", "Account ID", "Stage", "Amount",
                                "Close Date", "Contract Vehicle", "Notes"], opps)

    first = ["Jordan", "Casey", "Morgan", "Taylor", "Riley", "Avery", "Quinn", "Drew", "Jamie", "Reese",
             "Parker", "Rowan", "Hayden", "Sawyer", "Emerson", "Logan"]
    last = ["Alvarez", "Brooks", "Chen", "Dawson", "Ellis", "Foster", "Grant", "Hughes", "Ito", "Jensen",
            "Kim", "Lopez", "Mercer", "Nash", "Ortiz", "Patel"]
    titles = ["Contracting Officer", "Program Manager", "Deputy PM", "Chief Engineer", "Capture Manager",
              "BD Director", "Test Director", "Contract Specialist", "Branch Chief", "Lt Col, PM"]
    contacts = []
    for i in range(1, 101):
        fn, ln = rng.choice(first), rng.choice(last)
        acct = rng.choice([a[0] for a in GOV_ACCOUNTS + COMPANY_ACCOUNTS])
        email = f"{fn.lower()}.{ln.lower()}@example.{'mil' if acct < 'A100' else 'com'}"
        if i % 19 == 0:
            email = email.replace("@", " at ")  # malformed
        contacts.append([f"C{i:03d}", f"{fn} {ln}", rng.choice(titles), acct, email])
    # a planted duplicate person with a rank prefix and initial
    contacts.append(["C101", "Maj. J. Alvarez", "Program Manager", "A001", "jordan.alvarez@example.mil"])
    contacts.append(["C102", "Jordan Alvarez", "PM, HPM", "A002", "jordan.alvarez@example.mil"])
    write("contacts.csv", ["Contact ID", "Full Name", "Title", "Account ID", "Email"], contacts)
    print(f"accounts {len(accounts)}, opportunities {len(opps)}, contacts {len(contacts)}")


if __name__ == "__main__":
    main()
