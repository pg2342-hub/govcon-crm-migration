"""Agents for the eval: rules baseline, live Claude, and a replay of a recorded Claude run."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from golive_gate import Response  # noqa: E402

from migrate.ref import load_ref  # noqa: E402
from migrate.resolve import ClaudeResolver, RulesResolver  # noqa: E402

_ref = load_ref()


def _dispatch(resolver, inp):
    if inp["kind"] == "agency":
        return resolver.agency(inp["record"])
    if inp["kind"] == "pair":
        return resolver.same(inp["a"], inp["b"])
    return resolver.link(inp["opportunity"])


_rules = RulesResolver(_ref)


def rules_agent(inp):
    return _dispatch(_rules, inp)


_claude = None


def claude_agent(inp):
    global _claude
    if _claude is None:
        _claude = ClaudeResolver(_ref)
    before = _claude.cost
    out = _dispatch(_claude, inp)
    return Response(out, _claude.cost - before)


_replay: dict[str, list] = {}


def _load_replay():
    import yaml

    inputs = {c["id"]: c["input"] for c in yaml.safe_load(open(ROOT / "eval" / "cases.yml"))["cases"]}
    data = json.load(open(ROOT / "eval" / "recorded" / "claude" / "results.json"))
    for case in data["cases"]:
        key = json.dumps(inputs[case["id"]], sort_keys=True)
        _replay[key] = [(r["output"], r["cost_usd"]) for r in sorted(case["runs"], key=lambda r: r["run"])]


def recorded_claude(inp):
    """Replays the outputs of the last live Claude run, so CI grades them without an API key."""
    if not _replay:
        _load_replay()
    output, cost = _replay[json.dumps(inp, sort_keys=True)].pop(0)
    return Response(output, cost)
