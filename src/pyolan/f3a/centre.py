"""Centre marks for F3A centre figures (the numbered catalogue groups).

Scoring gives a centring deduction only where a figure marks what must be centred in the
box: a ``schemas.positioning.MBTags.CENTRE`` marker between two elements (the start of the
element after it) or a ``centred`` element (its middle; the builder centres an element made
of several pieces, such as a loop with a roll at its top, at the middle of its path). Each
mark is charged separately by its angle from the centre line (Tuning, ``centre``), so every
mark must lie on the figure's axis of symmetry, or the figure is downgraded however well it
is placed.

The marks are found from the figure's template, built by the F3A builder, so that one rule
serves every family:

- Snaps are measured as rolls (``_as_roll``), as the template flies a snap straight.
- The candidates are each boundary between two figure elements and the middle of each
  figure element (half its path length).
- The axis is the middle of the figure's extent along the box, from its first turn to its
  last: the entry and exit lines, and the rolls and lines flown before the first loop and
  after the last one (a knife-edge entry), are left out.
- A candidate is on the axis when it is within ``TOLERANCE`` of it at both template sizes in
  ``SIZES``. A point that is on the axis at one size only is a coincidence of that size
  (for example the middles of the crossing lines of a figure 9).
- Figure elements that lie along the axis (a vertical line, a stall turn) form a run, and
  each run is marked once, at its middle: the stall turn of a stall turn, not the lines
  either side of it.
- Every other figure element whose middle is on the axis is centred (a loop at its apex,
  the roll on the top line of a top hat, both rolls at the crossing of a Cuban eight).
- The first and last boundaries on the axis are marked, unless they bound a run along the
  axis: the start and end of a loop or a humpty, but not the rolls on the entry and exit
  lines of a knife-edge loop, and not the start of a top hat, which is beside the axis.

Families whose axis is not the middle of their extent keep a rule of their own (``RULES``):
the spin (19) marks its start, the double Immelmann (21) its middle line and the figure N
(26) its 45 degree line. A figure that has no point on its axis is marked at its middle
element (``_middle``); ``test_f3a_centre`` lists the catalogue entries that do.
Lettered groups (turnarounds and end figures) are not marked.
"""

from __future__ import annotations

import functools
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import schemas.positioning as p
from schemas import aresti as a

PEs = list[a.PE]
# (element indices to centre, indices of the boundaries to mark: i is the boundary before element i)
Marks = tuple[list[int], list[int]]

TOLERANCE = 3.0  # metres from the axis
STRAIGHT = {"line", "roll"}  # figure element kinds that fly straight
# Scale factors for the builder's size parameters: the defaults, and loops smaller than the lines
SIZES: tuple[dict[str, float], ...] = ({}, {"loop_radius": 0.6, "line_length": 1.3})


def _middle(pes: PEs) -> Marks:
    """The middle element of an odd number of elements, the middle boundary of an even number."""
    n = len(pes)
    return ([n // 2], []) if n % 2 else ([], [n // 2])


def _after_loop(nth: int) -> Callable[[PEs], Marks]:
    """The element after the nth loop (the 45 degree line of a figure N)."""

    def middle(pes: PEs) -> Marks:
        loops = [i for i, pe in enumerate(pes) if pe.kind == "loop"]
        if len(loops) >= nth and loops[nth - 1] + 1 < len(pes):
            return [loops[nth - 1] + 1], []
        return _middle(pes)

    return middle


def _start_only(pes: PEs) -> Marks:
    return [], [0]


RULES: dict[str, Callable[[PEs], Marks]] = {
    "19": _start_only,  # the spin: the vertical line is the axis, P27 marks the spin's start
    "21": _middle,  # double Immelmann: the middle line, as P25
    "26": _after_loop(2),  # figure N: the 45 degree line
}


@dataclass(frozen=True)
class Geometry:
    """Positions along the box of a figure's template, relative to the middle of its extent."""

    bounds: np.ndarray  # x at each boundary: before element 0 ... after the last element
    middles: np.ndarray  # x at the middle of each element's path
    spans: np.ndarray  # the largest distance of each element's path from the axis


def _as_roll(pe: a.PE) -> a.PE:
    """The element with its snaps flown as rolls.

    The template flies a snap as a straight piece longer than the roll it stands for, so a
    loop with a snap at its top (an avalanche) does not close: its start and end fall either
    side of the axis. A judge expects it to close, so the marks are chosen as for a roll.
    """
    types = pe.kwargs.get("rolltypes")
    if not isinstance(types, str) or "s" not in types:
        return pe
    return pe.model_copy(update=dict(kwargs=pe.kwargs | {"rolltypes": "roll" if types == "snap" else types.replace("s", "r")}))


@functools.cache
def _builder():
    from tuning.builders import load_builder

    return load_builder("f3a")


def _geometry(fig: a.Figure, scale: dict[str, float]) -> Geometry:
    builder = _builder()
    pes = [_as_roll(pe).model_copy(update=dict(centred=False)) for pe in fig.elements if not isinstance(pe, int)]
    tagged: list[a.PE | int] = [x for pe in pes for x in (p.MBTags.CENTRE, pe)] + [p.MBTags.CENTRE]
    sizes = {k: builder.mps.data[k].defaul * f for k, f in scale.items() if k in builder.mps.data}
    mdef = builder._create_mdef(fig.model_copy(update=dict(elements=tagged, ndmps=fig.ndmps | sizes)))
    cps = mdef.info.centre_points  # the first builder element of each figure element, then the end
    names = list(mdef.eds.data)
    templates = mdef.create().create_template(mdef.guess_itrans(170, p.Heading.LTOR))
    xs, paths = [], []
    for start, stop in zip(cps[:-1], cps[1:]):
        pos = np.concatenate([templates[n].pos.data for n in names[start:stop]])
        xs.append(pos[:, 0])
        paths.append(np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(pos, axis=0), axis=1))]))
    # the lines and rolls before the first turn and after the last (a knife-edge entry) are not
    # part of the shape; a figure that is only lines and rolls is all shape
    turns = [i for i, pe in enumerate(pes) if pe.kind not in STRAIGHT] or range(len(pes))
    core = np.concatenate(xs[turns[0] : turns[-1] + 1])
    axis = (core.min() + core.max()) / 2
    return Geometry(
        bounds=np.array([x[0] for x in xs] + [xs[-1][-1]]) - axis,
        middles=np.array([np.interp(path[-1] / 2, path, x) for x, path in zip(xs, paths)]) - axis,
        spans=np.array([np.abs(x - axis).max() for x in xs]),
    )


def _on_axis(fig: a.Figure) -> Marks:
    """The marks on the figure's axis of symmetry (see the module docstring)."""
    shapes = [_geometry(fig, scale) for scale in SIZES]
    bounds = np.all([np.abs(s.bounds) <= TOLERANCE for s in shapes], axis=0)
    middles = np.all([np.abs(s.middles) <= TOLERANCE for s in shapes], axis=0)
    along = np.all([s.spans <= TOLERANCE for s in shapes], axis=0)

    centred: list[int] = []
    marked: list[int] = []
    i = 0
    while i < len(along):  # one mark for each run along the axis, at its middle
        if not along[i]:
            i += 1
            continue
        j = i
        while j + 1 < len(along) and along[j + 1]:
            j += 1
        mid = (i + j + 1) / 2  # in elements: the run's middle element or boundary
        if mid == int(mid):
            marked.append(int(mid))
        else:
            centred.append(int(mid))
        i = j + 1

    centred += [i for i, on in enumerate(middles) if on and not along[i]]
    beside_run = {i for i, on in enumerate(along) if on} | {i + 1 for i, on in enumerate(along) if on}
    ends = [i for i, on in enumerate(bounds) if on and i not in beside_run]
    if ends:
        marked += sorted({ends[0], ends[-1]})
    return sorted(set(centred)), sorted(set(marked))


@functools.lru_cache(maxsize=4096)
def _marks(fig_json: str, group: str) -> Marks:
    fig = a.Figure.model_validate_json(fig_json)
    pes = [pe for pe in fig.elements if not isinstance(pe, int)]
    if group in RULES:
        return RULES[group](pes)
    centred, marked = _on_axis(fig)
    return (centred, marked) if centred or marked else _middle(pes)


def centre_marks(fig: a.Figure, group: str | None) -> a.Figure:
    """The figure with the centre marks of a centre figure (none for a lettered group)."""
    pes = [pe for pe in fig.elements if not isinstance(pe, int)]
    if group is None or not group.isdigit() or not pes:
        return fig
    centred, bounds = _marks(fig.model_copy(update=dict(elements=pes)).model_dump_json(), group.zfill(2))
    out: list[a.PE | int] = []
    for i, pe in enumerate(pes):
        if i in bounds:
            out.append(p.MBTags.CENTRE)
        out.append(a.centred(pe) if i in centred else pe)
    if len(pes) in bounds:
        out.append(p.MBTags.CENTRE)
    return fig.model_copy(update=dict(elements=out))
