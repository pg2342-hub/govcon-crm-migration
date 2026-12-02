import json

from migrate.pipeline import run


def test_rules_run_end_to_end(tmp_path):
    h = run("rules", False, tmp_path)
    f = h["funnel"]
    assert f["exported"] == 280
    assert f["ready"] + f["review"] + f["exception"] == f["after_dedupe"]
    types = dict(h["exceptions_by_type"])
    assert types["amount unreadable"] >= 1 and types["email malformed"] >= 1
    staged = json.load(open(tmp_path / "staging.json"))
    assert all(o["stage"] for o in staged["opportunities"])
    assert (tmp_path / "exceptions.csv").exists()
