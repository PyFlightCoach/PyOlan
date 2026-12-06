"""The Aresti unknown generator (pyolan.aresti_unknown): IAC, CIVA and IMAC."""

from __future__ import annotations

import re

import pytest

from pyolan.aresti_unknown import PRESETS, InfeasibleError, Settings, generate_unknown, presets
from pyolan.aresti_unknown.figures import build, fill_extent, slot_fills, variants
from pyolan.aresti_unknown.generate import LINKERS
from pyolan.direction import DirectionState
from pyolan.openaero_rules import CheckFigure, load_ruleset

# a few classes cover the code paths; every preset is generated once in
# test_every_preset_generates
CASES = [("IAC", "Advanced"), ("CIVA", "Advanced"), ("IMAC", "Sportsman")]


def _gen(rules, category, seed=1, **kw):
    return generate_unknown(Settings(rules=rules, category=category, seed=seed, **kw))


def _check_figures(g):
    state = DirectionState()
    return [CheckFigure.from_direction(state.figure(f.olan), additional=f.additional) for f in g.figures]


@pytest.mark.parametrize("rules,category", list(PRESETS))
def test_every_preset_generates(rules, category):
    g = _gen(rules, category)
    s = Settings(rules=rules, category=category).resolved()
    assert g.count == s.count
    if s.k_min is not None:
        assert s.k_min <= g.total_k <= s.k_max
    assert load_ruleset(*s.section).check(_check_figures(g), g.olan) == []


@pytest.mark.parametrize("rules,category", CASES)
def test_same_seed_same_sequence(rules, category):
    assert _gen(rules, category, 5).olan == _gen(rules, category, 5).olan
    assert _gen(rules, category, 5).olan != _gen(rules, category, 6).olan


@pytest.mark.parametrize("rules,category", CASES)
def test_figures_link_and_stay_on_the_main_axis(rules, category):
    g = _gen(rules, category, 2)
    state = DirectionState()
    run = 0
    for f in g.figures:
        d = state.figure(f.olan)
        assert d.entry_conflict is None, f.olan
        assert d.exit_direction % 180 == 0, f.olan  # no cross-box exit
        run = 0 if f.reverses else run + 1
        assert run <= 2, g.olan
    assert g.figures[0].entry == "upright"


def test_civa_additionals_and_letters():
    g = _gen("CIVA", "Unlimited", 3)
    adds = [f for f in g.figures if f.additional]
    assert 1 <= len(adds) <= 2
    assert all(f.letter == "L" and f.olan in LINKERS[0] + LINKERS[180] for f in adds)
    letters = [f.letter for f in g.figures if not f.additional]
    assert letters == list("ABCDEFGHIJ")
    assert '"@L"' in g.olan and '"@A"' in g.olan
    assert g.additional_k == 24


def test_iac_intermediate_has_one_element_per_roll_position():
    for seed in (1, 2, 3):
        g = _gen("IAC", "Intermediate", seed)
        assert not any(re.search(r"[,;]", f.olan) for f in g.figures), g.olan


def test_iac_advanced_unlinked_rolls_only_on_horizontal_lines():
    for seed in (1, 2, 3):
        g = _gen("IAC", "Advanced", seed)
        for f in g.figures:
            line = DirectionState().figure(f.olan).check_line
            for pos in line.split(" ")[1:]:
                parts = re.split(r"[,;]", pos)
                if len(parts) > 1:
                    assert all(re.match(r"^9\.([1-8]\.3|(9|10)\.(3|8))\.", p) for p in parts), f.olan


def test_settings_change_the_sequence():
    g = _gen("IMAC", "Advanced", 4, count=7, k_min=200, k_max=240)
    assert g.count == 7 and 200 <= g.total_k <= 240
    g = _gen("IAC", "Advanced", 4, exclude_families=("6", "8.6"))
    assert not any(f.aresti[0].startswith(("6.", "8.6.")) for f in g.figures)
    g = _gen("IMAC", "Unlimited", 4, snaps=False)
    assert not any(a.startswith(("9.9.", "9.10.")) for f in g.figures for a in f.aresti)


def test_infeasible_settings_raise():
    with pytest.raises(InfeasibleError, match="at least K"):
        _gen("IAC", "Advanced", 1, k_min=5, k_max=10)
    with pytest.raises(InfeasibleError, match="cannot reach"):
        _gen("IMAC", "Advanced", 1, k_min=500, k_max=600, figure_k_max=20)
    with pytest.raises(InfeasibleError, match="found in"):
        _gen("IAC", "Advanced", 1, k_min=60, k_max=62, max_seconds=1.0)


def test_unknown_class_raises():
    with pytest.raises(ValueError):
        Settings(rules="IAC", category="Primary").resolved()
    assert presets()["IMAC"] == ["Sportsman", "Intermediate", "Advanced", "Unlimited", "Invitational"]


def test_slot_fills_follow_the_position_kind():
    assert all(fill_extent(f) % 360 == 0 for f in slot_fills("_"))
    assert all(fill_extent(f) % 360 == 180 for f in slot_fills("^"))
    assert slot_fills("~") == [""]
    assert any(f.endswith("s") for f in slot_fills("$")) and not any(f.endswith("s") for f in slot_fills("&"))
    assert all(len(re.split(r"[,;]", f)) == 1 for f in slot_fills("&", max_elements=1) if f)


def test_build_refuses_what_openaero_reads_otherwise():
    hammer = next(v for v in variants() if v.pattern == "+&h&+")
    assert build(hammer, ("4", "4")).olan == "4h4"
    assert build(hammer, ("4", "4")).k == 25
    loop = next(v for v in variants() if v.pattern == "+o_+")
    assert build(loop, ("2",)) is None  # a half roll on a full roll position is corrected
