"""Figure names: descriptive long names of about three words, one-word short names."""
import pytest

from pyolan.figure_parser import OlanFig, turn_names
from pyolan.primitives import olan_figs

# four words where a shorter name would lose the distinction from its sibling
FOUR_WORDS = {"Reverse Lay Down Humpty", "Reverse Loop B Exit", "Reverse Push Z Humpty"}
# short names that end in a digit as a name: the uniqueness suffix would read as part of it
DIGIT_ENDINGS = {"v8", "S8"}


def test_long_names_are_about_three_words():
    for code, fig in olan_figs.items():
        assert fig.name == fig.name.strip() and fig.name[0].isupper() or fig.name[0].isdigit(), code
        assert len(fig.name.split()) <= 3 or fig.name in FOUR_WORDS, (code, fig.name)


def test_short_names_are_one_token():
    for code, fig in olan_figs.items():
        assert fig.short_name and not any(c.isspace() for c in fig.short_name), code
        assert not fig.short_name[-1].isdigit() or fig.short_name in DIGIT_ENDINGS, (code, fig.short_name)


def test_each_name_has_one_short_name_and_the_reverse():
    shorts, longs = {}, {}
    for code, fig in olan_figs.items():
        shorts.setdefault(fig.name, set()).add(fig.short_name)
        longs.setdefault(fig.short_name, set()).add(fig.name)
    assert {n: s for n, s in shorts.items() if len(s) > 1} == {}
    assert {s: n for s, n in longs.items() if len(n) > 1} == {}


@pytest.mark.parametrize(
    "turn, rolled, name, short",
    [
        (0.25, False, "90° Turn", "90turn"),
        (0.25, True, "90° Rolling Turn", "90rturn"),
        (0.5, False, "Half Circle", "180turn"),
        (0.5, True, "Half Rolling Circle", "180rturn"),
        (0.75, False, "3/4 Circle", "270turn"),
        (0.75, True, "3/4 Rolling Circle", "270rturn"),
        (1, False, "Circle", "360turn"),
        (1, True, "Rolling Circle", "360rturn"),
    ],
)
def test_turn_names(turn, rolled, name, short):
    assert turn_names(turn, rolled) == {"name": name, "short_name": short}


@pytest.mark.parametrize(
    "code, name, short",
    [
        ("j", "90° Turn", "90turn"),
        ("2j", "Half Circle", "180turn"),
        ("--1j1--", "90° Rolling Turn", "90rturn"),
        ("--3j3-", "3/4 Rolling Circle", "270rturn"),
        ("-4joi2-", "Rolling Circle", "360rturn"),
        ("2jo1", "Half Rolling Circle", "180rturn"),
    ],
)
def test_turns_are_named_for_the_amount_and_rolls(code, name, short):
    fig = OlanFig.take([code])[0]
    assert (fig.fig.name, fig.fig.short_name) == (name, short)


@pytest.mark.parametrize(
    "code, name, short",
    [
        ("h", "Hammerhead", "hammer"),
        ("o", "Loop", "loop"),
        ("o1", "Rolling Loop", "rloop"),
        ("-o5if;3-", "Rolling Loop", "rloop"),
        ("iv````6s....", "Spin", "spin"),
        ("6s", "Spin", "spin"),
        ("iv34", "Vertical Line", "vline"),
        ("rq", "Reverse Q Loop", "rQloop"),
        ("q", "Q Loop", "Qloop"),
    ],
)
def test_figure_names(code, name, short):
    fig = OlanFig.take([code])[0]
    assert (fig.fig.name, fig.fig.short_name) == (name, short)
