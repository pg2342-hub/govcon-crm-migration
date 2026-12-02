"""Read DoD R-1 budget exhibits (RDT&E programs) into one row per program element.

The R-1 is a printed table: blank cells are simply missing, so the numbers on a row cannot
be assigned to columns by their order. This parser places each number under the column
whose header sits above it. `naive_rows` shows what reading by order gets wrong.

Input is a list of pages, each a list of words [x0, x1, top, text] in PDF points measured
from the top of the page: pdfplumber's extract_words in CI, pdf.js in the test fixture.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

PE_RE = re.compile(r"^\d{7}[A-Z]{1,2}$")
NUM_RE = re.compile(r"^\(?-?[\d,]+\)?$")
COLUMNS = ["fy2025_actuals", "fy2026_enacted", "fy2026_pl_119_21", "fy2026_total",
           "fy2027_discretionary", "fy2027_mandatory", "fy2027_total"]
HEADER_WORDS = {"Actuals", "Enacted", "Spend", "Plan", "Total", "Request"}


@dataclass
class R1Line:
    pe: str
    title: str
    appropriation: str
    budget_activity: str
    page: int
    fy2025_actuals: int | None = None
    fy2026_enacted: int | None = None
    fy2026_pl_119_21: int | None = None
    fy2026_total: int | None = None
    fy2027_discretionary: int | None = None
    fy2027_mandatory: int | None = None
    fy2027_total: int | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def _num(text: str) -> int:
    neg = text.startswith("(") or text.startswith("-")
    value = int(re.sub(r"[^\d]", "", text))
    return -value if neg else value


def _column_centers(words: list) -> list[float] | None:
    """Centers of the seven dollar columns, from the bottom header row ('Actuals' ... 'Total')."""
    anchor = next((w for w in words if w[3] == "Actuals"), None)
    if anchor is None:
        return None
    row = sorted((w for w in words if abs(w[2] - anchor[2]) < 1.5 and w[3] in HEADER_WORDS
                  and w[0] >= anchor[0] - 1), key=lambda w: w[0])
    groups: list[list] = []
    for w in row:
        if groups and w[0] - groups[-1][-1][1] < 8:
            groups[-1].append(w)
        else:
            groups.append([w])
    centers = [(g[0][0] + g[-1][1]) / 2 for g in groups]
    return centers if len(centers) == len(COLUMNS) else None


def _appropriation(words: list) -> str:
    label = next((w for w in words if w[3] == "Appropriation:"), None)
    if label is None:
        return ""
    same = sorted((w for w in words if abs(w[2] - label[2]) < 1.5 and w[0] > label[0]), key=lambda w: w[0])
    return " ".join(w[3] for w in same)


def parse_page(page_no: int, words: list) -> list[R1Line]:
    centers = _column_centers(words)
    if centers is None:
        return []
    approp = _appropriation(words)
    pes = sorted((w for w in words if PE_RE.match(w[3]) and w[0] < 95), key=lambda w: w[2])
    lines = []
    for i, pe in enumerate(pes):
        y = pe[2]
        next_y = pes[i + 1][2] if i + 1 < len(pes) else y + 40
        title = [w for w in words if 95 <= w[0] < 290 and y - 3 <= w[2] < next_y - 3]
        title.sort(key=lambda w: (round(w[2]), w[0]))
        ba = next((w[3] for w in words if 285 <= w[0] < 312 and abs(w[2] - y) < 2), "")
        line = R1Line(pe=pe[3], title=" ".join(w[3] for w in title), appropriation=approp,
                      budget_activity=ba, page=page_no)
        for w in words:
            if w[0] > 340 and abs(w[2] - y) < 2 and NUM_RE.match(w[3]):
                cx = (w[0] + w[1]) / 2
                col = min(range(len(centers)), key=lambda k: abs(centers[k] + 12 - cx))
                setattr(line, COLUMNS[col], _num(w[3]))
        lines.append(line)
    return lines


def parse(pages: list[dict]) -> list[R1Line]:
    out: list[R1Line] = []
    for p in pages:
        out.extend(parse_page(p["page"], p["words"]))
    return out


def naive_rows(pages: list[dict]) -> list[R1Line]:
    """Baseline: read each row's numbers left to right and fill the columns in order."""
    out = []
    for p in pages:
        for line in parse_page(p["page"], p["words"]):
            nums = [getattr(line, c) for c in COLUMNS if getattr(line, c) is not None]
            fresh = R1Line(pe=line.pe, title=line.title, appropriation=line.appropriation,
                           budget_activity=line.budget_activity, page=line.page)
            for col, value in zip(COLUMNS, nums, strict=False):
                setattr(fresh, col, value)
            out.append(fresh)
    return out


def words_from_pdf(path: str) -> list[dict]:
    """Extract positioned words with pdfplumber (used in CI where the PDF is downloaded)."""
    import pdfplumber

    pages = []
    with pdfplumber.open(path) as pdf:
        for i, page in enumerate(pdf.pages, start=1):
            words = page.extract_words(keep_blank_chars=False, use_text_flow=False)
            pages.append({"page": i, "width": page.width, "height": page.height,
                          "words": [[round(w["x0"], 1), round(w["x1"], 1), round(w["top"], 1), w["text"]]
                                    for w in words]})
    return pages
