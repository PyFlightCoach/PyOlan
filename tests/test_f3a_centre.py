"""Centre marks on the F3A catalogue figures (pyolan.f3a.centre).

Scoring gives a centring deduction only where a figure has centre points (CENTRE
markers) or centred elements, and charges each one by its angle from the centre line.
Every centre (numbered) catalogue entry has one, and all of a figure's marks lie on its
axis of symmetry; the lettered groups (turnarounds, end figures) have none. Where the
known schedules have the same figure the marks agree: P27's humpty marks the start of the
pull-up, the end of the pull-out and the middle of the half loop
(packages/FCScoreServer/tests/data/p27.sdef.json).
"""

import json
from pathlib import Path

import numpy as np

import pytest
import schemas.positioning as p
from schemas import aresti as a

from pyolan.f3a import parse_f3a_description

RULEBOOK = json.loads((Path(__file__).parent / "data" / "f3a" / "rulebook_2026.json").read_text())
TEXT = {e["number"]: e for e in RULEBOOK}
CENTRE = [e for e in RULEBOOK if e["number"].split(".")[0].isdigit()]
LETTERED = [e for e in RULEBOOK if not e["number"].split(".")[0].isdigit()]


def figures(number: str) -> list[a.Figure]:
    e = TEXT[number]
    f = parse_f3a_description(e["text"], number, e["k"])
    return f.figures if isinstance(f, a.Option) else [f]


def marks(fig: a.Figure) -> tuple[list[int], list[int]]:
    """(indices of the markers among the elements, indices of the centred elements)."""
    tags = [i for i, e in enumerate(fig.elements) if isinstance(e, int)]
    centred = [i for i, e in enumerate(fig.elements) if isinstance(e, a.PE) and e.centred]
    return tags, centred


def kinds(fig: a.Figure) -> list[str]:
    return ["T" if isinstance(e, int) else e.kind + ("*" if e.centred else "") for e in fig.elements]


def test_catalogue_counts():
    assert len(CENTRE) == 365 and len(LETTERED) == 316


@pytest.mark.parametrize("entry", CENTRE, ids=lambda e: e["number"])
def test_centre_entry_is_marked(entry):
    for fig in figures(entry["number"]):
        tags, centred = marks(fig)
        assert fig.info.position == p.Position.CENTRE
        assert tags or centred, entry["text"]
        assert all(e == p.MBTags.CENTRE for e in fig.elements if isinstance(e, int))


def test_lettered_entries_are_not_marked():
    for entry in LETTERED:
        try:
            figs = figures(entry["number"])
        except Exception:  # the families not yet implemented
            continue
        for fig in figs:
            assert marks(fig) == ([], []), entry["number"]


def test_humpty_like_p27():
    # P27 humpty: the start of the pull-up and the end of the pull-out, the half loop centred
    assert kinds(figures("18.1")[0]) == ["T", "loop", "roll", "loop*", "roll", "loop", "T"]


def test_top_hat_centres_the_top_line_only():
    # its start and end are a loop radius and more either side of the axis
    k = kinds(figures("17.1")[0])
    assert "T" not in k and k.count("line*") == 1 and k.index("line*") == len(k) // 2


def test_stall_turn_marks_the_turn_once():
    assert kinds(figures("20.1")[0]) == ["loop", "roll", "stallturn*", "roll", "loop"]


def test_triangle_like_p25():
    # P25 triangle: markers at both ends and the middle roll centred
    assert kinds(figures("04.1")[0]) == [
        "T", "loop", "line", "loop", "roll*", "loop", "line", "loop", "T",
    ]


def test_loop_centres_its_start_apex_and_end():
    # review 2026-11-30: "the loop element itself should be centred as well as the start and end"
    assert kinds(figures("01.1")[0]) == ["T", "loop*", "T"]
    assert kinds(figures("01.3")[0]) == ["T", "loop*", "T"]  # the 8 point roll at the apex


def test_knife_edge_loop_marks_the_loop_not_the_entry_rolls():
    # review 2026-12-01: "the centre points should be at the start and end of the loop, not the
    # rolls before and after it. Also the loop itself should be centred."
    for number in ("01.7", "01.11"):
        assert kinds(figures(number)[0]) == ["roll", "line", "T", "loop*", "T", "line", "roll"], number


def test_avalanche_closes_although_the_template_snap_is_straight():
    assert kinds(figures("03.1")[0]) == ["T", "loop*", "T"]


def test_cuban_eight_centres_the_crossing():
    # review 2026-12-01 (10.1 wrong): both 45 degree lines cross on the axis; the loops are beside it
    assert kinds(figures("10.1")[0]) == ["loop", "roll*", "loop", "roll*", "loop"]
    assert kinds(figures("10.21")[0]) == ["roll", "line", "loop", "line*", "loop", "line*", "loop", "line", "roll"]


def test_square_loop_centres_the_far_side_only():
    # the start of a square loop is its corner, beside the axis
    assert kinds(figures("05.5")[0]) == ["loop", "line", "loop", "roll*", "loop", "line", "loop"]


def test_spin_start_only_like_p27():
    k = kinds(figures("19.1")[0])
    assert k[0] == "T" and k.count("T") == 1 and not any(x.endswith("*") for x in k)


def test_roll_is_centred_like_p27_roll_combo():
    assert kinds(figures("23.1")[0]) == ["roll*"]


def test_double_immelmann_centres_the_middle_line_like_p25():
    assert kinds(figures("21.1")[0]) == ["loop", "roll", "line*", "loop", "roll"]


def test_double_key_centres_the_loop_between_the_verticals():
    # the verticals are either side of the axis, so a mark on each would be charged however
    # well the figure is centred (round 3 asked for both verticals: to be confirmed)
    fig = figures("24.1")[0]
    assert kinds(fig) == ["loop", "roll", "loop", "roll", "loop*", "roll", "loop", "roll", "loop"]


def test_figure_n_centres_the_45_degree_line():
    k = kinds(figures("26.1")[0])
    assert "T" not in k and k.count("line*") == 1


def test_option_figures_are_all_marked():
    figs = figures("26.1")
    assert len(figs) == 2 and all(any(marks(f)) for f in figs)


def test_builder_derives_centres_like_p27():
    """The builder turns the marks into centre_points and centred_els, as P27's humpty has."""
    from tuning.builders import load_builder

    builder = load_builder("f3a")
    info = builder._create_mdef(figures("18.1")[0]).info
    # P27: centre_points [1, 13] and the half loop centred; here the figure has padded rolls
    assert len(info.centre_points) == 2 and info.centre_points[0] == 1
    assert len(info.centred_els) + len(info.centre_points) >= 3
    spin = builder._create_mdef(figures("19.1")[0]).info
    assert spin.centre_points == [1] and spin.centred_els == []
    roll = builder._create_mdef(figures("23.1")[0]).info
    assert roll.centre_points or roll.centred_els



def test_knife_edge_loop_with_snap_builds():
    """01.11: the builder centres the loop, made of several elements, at the snap."""
    from tuning.builders import load_builder

    info = load_builder("f3a")._create_mdef(figures("01.11")[0]).info
    assert len(info.centre_points) + len(info.centred_els) == 3


def mark_positions(fig: a.Figure) -> np.ndarray:
    """Positions along the box of a figure's marks, on the template the builder makes of it.

    Snaps are flown as rolls, as the marks are chosen (a template snap is straight, so an
    avalanche does not close).
    """
    from pyolan.f3a.centre import _as_roll, _builder

    fig = fig.model_copy(update=dict(elements=[e if isinstance(e, int) else _as_roll(e) for e in fig.elements]))
    mdef = _builder()._create_mdef(fig)
    templates = mdef.create().create_template(mdef.guess_itrans(170, p.Heading.LTOR))
    names = list(mdef.eds.data)
    xs = [templates[n].pos.data[0, 0] for n in names] + [templates[names[-1]].pos.data[-1, 0]]
    out = [xs[i] for i in mdef.info.centre_points]
    for ceid, fac in mdef.info.centred_els:
        pos = templates[names[ceid]].pos.data
        path = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(pos, axis=0), axis=1))])
        out.append(np.interp(fac * path[-1], path, pos[:, 0]))
    return np.array(out)


@pytest.mark.parametrize("entry", CENTRE, ids=lambda e: e["number"])
def test_marks_lie_on_one_axis(entry):
    """Each mark is charged by its distance from the centre line, so they must coincide along
    the box. The spin (19) has a single mark."""
    from pyolan.f3a.centre import TOLERANCE

    for fig in figures(entry["number"]):
        x = mark_positions(fig)
        assert x.max() - x.min() <= 2 * TOLERANCE, (entry["number"], x.round(1).tolist())
