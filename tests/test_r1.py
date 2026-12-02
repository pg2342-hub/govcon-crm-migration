import json
from pathlib import Path

from migrate import r1

PAGES = json.load(open(Path(__file__).parent / "fixtures" / "r1_fy2027_subset.json"))["pages"]


def by_pe(lines):
    return {line.pe: line for line in lines}


def test_reads_every_line_in_the_subset():
    lines = by_pe(r1.parse(PAGES))
    assert {"0603135A", "0605052A", "0603635M", "0603925N"} <= set(lines)


def test_blank_cells_stay_blank():
    """A row with an empty FY2025 cell must not shift its numbers left."""
    naive = by_pe(r1.naive_rows(PAGES))
    placed = by_pe(r1.parse(PAGES))
    shifted = [pe for pe in placed if naive[pe].fy2025_actuals != placed[pe].fy2025_actuals]
    assert shifted, "the subset should contain at least one row the naive reader gets wrong"
    for pe in shifted:
        assert placed[pe].fy2027_total is not None


def test_titles_and_appropriation():
    lines = by_pe(r1.parse(PAGES))
    assert lines["0605052A"].title.startswith("Indirect Fire Protection Capability Inc 2")
    assert lines["0605052A"].appropriation
