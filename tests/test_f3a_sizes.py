"""Default sizes of F3A catalogue figures (pyolan.f3a.sizes.fit_sizes).

A figure's template closes as its expressions intend only while no line is stretched past
its nominal length to hold its rolls (the 20 m pads) and no other floor is taken. The
parser raises the figure's line_length or loop_radius until none is.
"""

import json
from pathlib import Path

import numpy as np
import pytest
import schemas.positioning as p
from schemas import aresti as a

from pyolan.f3a import parse_f3a_description
from pyolan.f3a.sizes import builder, fit_sizes

TEXT = {e["number"]: e for e in json.loads((Path(__file__).parent / "data" / "f3a" / "rulebook_2026.json").read_text())}


def figure(number: str) -> a.Figure:
    e = TEXT[number]
    f = parse_f3a_description(e["text"], number, e["k"])
    return f.figures[0] if isinstance(f, a.Option) else f


def height_change(fig: a.Figure) -> float:
    mdef = builder()._create_mdef(fig)
    tps = mdef.create().create_template(mdef.guess_itrans(170, p.Heading.LTOR))
    names = list(mdef.eds.data)
    return float(tps[names[-1]].pos.data[-1, 2] - tps[names[0]].pos.data[0, 2])


@pytest.mark.parametrize(
    "number, raised",
    [
        ("10.1", "loop_radius"),  # Cuban eight: the 2/4 point rolls need more than 2 loop radii
        ("04.3", "line_length"),  # triangle: the 2/2 point roll needs a longer base
        ("13.1", "line_length"),  # hourglass: the diagonals must be longer than a loop diameter
    ],
)
def test_sizes_are_raised_and_the_figure_closes(number, raised):
    fig = figure(number)
    assert raised in fig.ndmps
    assert height_change(fig) == pytest.approx(0, abs=0.5)
    assert fit_sizes(fig) == {}  # nothing left to raise


def test_figure_with_room_for_its_rolls_keeps_the_defaults():
    fig = figure("01.1")
    assert "line_length" not in fig.ndmps and "loop_radius" not in fig.ndmps


def test_fit_starts_from_the_given_sizes():
    # loops smaller than the default need no more room, a smaller line length does
    fig = figure("10.1").model_copy(update=dict(ndmps={}))
    assert fit_sizes(fig, {"loop_radius": 100.0}) == {}
    assert fit_sizes(fig, {"loop_radius": 30.0})["loop_radius"] == pytest.approx(fit_sizes(fig)["loop_radius"], abs=0.2)
    assert np.isfinite(fit_sizes(fig)["loop_radius"])
