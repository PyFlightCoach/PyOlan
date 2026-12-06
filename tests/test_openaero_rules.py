"""pyolan.openaero_rules against OpenAero's own rules worker.

tests/data/openaero/expected/rules.json.gz holds, for seeded random sequences
under each IAC, CIVA and IMAC unknown programme (and for generated unknowns),
what OpenAero's rules worker said: its alerts and each figure's check line and K
(tools/openaero/export.py rules). The port must give the same check lines and K,
flag the same figures and raise as many alerts. OpenAero's figure letter alerts
are not ported.
"""

from __future__ import annotations

import gzip
import json
import re
from functools import lru_cache
from pathlib import Path

import pytest

from pyolan.direction import DirectionState
from pyolan.openaero_rules import CheckFigure, available, load_ruleset

EXPECTED = Path(__file__).parent / "data" / "openaero" / "expected" / "rules.json.gz"
NOT_PORTED = ("figure letter", "Unused figure letter")


@lru_cache
def corpus() -> list[dict]:
    with gzip.open(EXPECTED) as fh:
        return json.load(fh)["cases"]


def _figures(text: str) -> list[CheckFigure]:
    """The figures of an OLAN text; a figure after the label "@L" is an additional."""
    state = DirectionState()
    out, additional = [], False
    for tok in text.split():
        if tok.startswith('"@'):
            additional = tok == '"@L"'
            continue
        out.append(CheckFigure.from_direction(state.figure(tok), additional=additional))
        additional = False
    return out


def _alert_figures(alert: str) -> set[int] | None:
    m = re.match(r"^\(([^)]*)\)", alert)
    if not m:
        return None
    out: set[int] = set()
    for part in m.group(1).split(","):
        if "..." in part:
            lo, hi = part.split("...")
            out |= set(range(int(lo), int(hi) + 1))
        elif part.strip():
            out.add(int(part))
    return out


def _case_id(case: dict) -> str:
    return f"{case['rules']}-{case['category']}-{case['program']}-{case['text'][:30]}"


@pytest.mark.parametrize("case", corpus(), ids=_case_id)
def test_rules_match_openaero(case):
    figs = _figures(case["text"])
    assert [f.check_line for f in figs] == [f["check"] for f in case["figures"]]
    assert [f.total_k for f in figs if not f.additional] == [
        f["k"] for f in case["figures"] if not f["additional"]
    ]
    rules = load_ruleset(case["rules"], case["category"], case["program"])
    ours = rules.check(figs, case["text"])
    theirs = [a for a in case["alerts"] if not any(n in a for n in NOT_PORTED)]
    assert len(ours) == len(theirs), ([str(a) for a in ours], theirs)
    their_figs = set().union(*(f for a in theirs if (f := _alert_figures(a)))) if theirs else set()
    our_figs = {n for a in ours for n in a.figures}
    assert our_figs == their_figs
    assert sum(1 for a in ours if not a.figures) == sum(1 for a in theirs if _alert_figures(a) is None)


def test_generated_cases_have_no_alerts():
    generated = [c for c in corpus() if c.get("generated")]
    assert len(generated) >= 10
    for case in generated:
        assert [a for a in case["alerts"] if not any(n in a for n in NOT_PORTED)] == [], case["text"]


def test_available_lists_unknown_programmes():
    progs = set(available())
    assert ("CIVA", "Unlimited", "Unknown1") in progs
    assert ("IMAC", "Sportsman", "Unknown") in progs
    assert ("IAC", "Advanced", "Unknown-Rulebook") in progs


def test_unknown_programme_raises():
    with pytest.raises(KeyError):
        load_ruleset("CIVA", "Unlimited", "Nonsense")


def test_iac_rulebook_sections_add_rule_24():
    adv = load_ruleset("IAC", "Advanced", "Unknown-Rulebook")
    assert adv.cat_groups["snap"].maxperfig == 1
    assert adv.cat_groups["spin"].max == 1
    assert adv.cat_groups["hor8"].max == 1
    assert (adv.cat_groups["snap"].min, adv.cat_groups["snap"].max) == (2, 3)  # OpenAero's
    unl = load_ruleset("IAC", "Unlimited", "Unknown-Rulebook")
    # CIVA's Unlimited section allows two flicks in a figure; the IAC line wins
    assert unl.cat_groups["snap"].maxperfig == 1
    assert unl.cat_groups["k"].max == 400
    assert unl.cat_groups["vsnap"].min == 1
