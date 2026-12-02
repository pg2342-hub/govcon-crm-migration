import json
from pathlib import Path

from migrate.enrich import pick_recipient

SNAP = json.load(open(Path(__file__).parent / "fixtures" / "recipients_snapshot.json"))["results"]


def pick(name):
    return pick_recipient(name, SNAP[name])


def test_dominant_parent_is_taken():
    assert pick("Lockheed Martin Corp")["uei"] == "ZFN2JJXBLZT3"
    assert pick("RTX Corporation")["uei"] == "PPLZG8J3N9D4"
    assert pick("L3Harris")["uei"] == "SJULQDJ8NZU7"


def test_substring_names_never_match():
    out = pick("SAIC")
    assert out["status"] == "needs_human"


def test_close_parents_go_to_a_person():
    assert pick("Leidos")["status"] == "needs_human"
    assert pick("Raytheon")["status"] == "needs_human"


def test_business_unit_without_a_parent_record_goes_to_a_person():
    assert pick("Lockheed Martin Missiles and Fire Control")["status"] == "needs_human"
