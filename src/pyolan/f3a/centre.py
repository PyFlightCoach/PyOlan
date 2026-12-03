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

- The template is built at sizes that let every line hold its rolls (``sizes.fit_sizes``),
  so that it closes as its expressions intend. Snaps are measured as rolls (``_as_roll``),
  as the template flies a snap straight.
- The candidates are each boundary between two figure elements and the middle of each
  figure element (half its path length).
- The axis is the middle of the figure's extent along the box, from its first turn to its
  last: the entry and exit lines, and the rolls and lines flown before the first loop and
  after the last one (a knife-edge entry), are left out.
- A candidate is on the axis when it is within ``TOLERANCE`` of it at both template sizes in
  ``SIZES``. A point that is on the axis at one size only is a coincidence of that size
  (for example the middles of the crossing lines of a figure 9).
- Figure elements that lie along the axis (a vertical line, a stall turn) form a run, and
  each run is marked once, at its start: the start of the line up into a stall turn (some
  drift with the wind is allowed in the turn), and the start of each vertical of a double
  key or a half clover.
- A plain loop whose top or bottom is on the axis away from its middle (the 7/8 loops of a
  vertical eight entered from the middle) is split there into two loops
  (``_split_at_apexes``), so that the point is a boundary.
- Every boundary on the axis is marked, except inside or at the end of a run: the start and
  end of a loop or a humpty, each crossing of a vertical eight, but not the rolls on the
  entry and exit lines of a knife-edge loop, and not the start of a top hat, which is
  beside the axis.
- Every other figure element whose middle is on the axis is centred (a loop at its apex,
  the roll on the top line of a top hat, both rolls at the crossing of a Cuban eight),
  except a turn that starts or ends a figure entered beside its axis (the eighth loops of
  a middle entry hourglass).

The spin (19) keeps a rule of its own (``RULES``): it marks its start. The double Immelmann
(21) and the figure N (26) have no point that should be on the centre line, so the whole
figure is centred instead (``CENTRE_PAIR``, review 2026-12-01): two elements are marked
``centre_pair`` and scoring centres the midpoint of their middles. They are the outermost
element on each side of the axis among those flown vertically at their middle
(``_pair``): the two half loops of a double Immelmann (their vertical points), and the two
uprights of an N (not its entry and exit quarter loops, which reach further out). Where an
upright is flown up and then down, the first is taken. Any other figure that has no point
on its axis is marked at its middle element (``_middle``); ``test_f3a_centre`` lists the
catalogue entries that do.
Lettered groups (turnarounds and end figures) are not marked.
"""

from __future__ import annotations

import functools
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
import schemas.positioning as p
from schemas import aresti as a

from .sizes import builder as load_builder
from .sizes import fit_sizes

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


def _start_only(pes: PEs) -> Marks:
    return [], [0]


RULES: dict[str, Callable[[PEs], Marks]] = {
    "19": _start_only,  # the spin: the vertical line is the axis, P27 marks the spin's start
}
# Figures whose middle is not a point on their path: the double Immelmann (its middle line
# moves with the roll rate and the line length) and the figure N. The whole figure is
# centred, at the midpoint of a centre pair (review 2026-12-01, see ``_pair``).
CENTRE_PAIR = frozenset({"21", "26"})
VERTICAL = 0.1  # |dx/ds| at an element's middle below which it is flown vertically there


@dataclass(frozen=True)
class Geometry:
    """Positions along the box of a figure's template, relative to the middle of its extent."""

    bounds: np.ndarray  # x at each boundary: before element 0 ... after the last element
    middles: np.ndarray  # x at the middle of each element's path
    spans: np.ndarray  # the largest distance of each element's path from the axis
    # for each element, the tops and bottoms inside a loop: (fraction of its path, x)
    apexes: tuple[tuple[tuple[float, float], ...], ...] = ()
    # |dx/ds| at the middle of each element's path: 0 where it is flown vertically there,
    # nan for an element with no path (a stall turn)
    slopes: np.ndarray = field(default_factory=lambda: np.array([]))


def _as_roll(pe: a.PE) -> a.PE:
    """The element with its snaps flown as rolls.

    The template flies a snap as a straight piece longer than the roll it stands for, so a
    loop with a snap at its top (an avalanche) does not close: its start and end fall either
    side of the axis. A judge expects it to close, so the marks are chosen as for a roll.
    """
    types = pe.kwargs.get("rolltypes")
    # "roll" and "spin" are words, not letters; "s" and "n" are the snap letters
    if not isinstance(types, str) or types in ("roll", "spin") or not ({"s", "n"} & set(types)):
        return pe
    as_rolls = "roll" if types == "snap" else types.replace("s", "r").replace("n", "r")
    return pe.model_copy(update=dict(kwargs=pe.kwargs | {"rolltypes": as_rolls}))


def _geometry(fig: a.Figure, scale: dict[str, float]) -> Geometry:
    builder = load_builder()
    pes = [
        _as_roll(pe).model_copy(update=dict(centred=False, centre_pair=False))
        for pe in fig.elements
        if not isinstance(pe, int)
    ]
    tagged: list[a.PE | int] = [x for pe in pes for x in (p.MBTags.CENTRE, pe)] + [p.MBTags.CENTRE]
    sizes = {
        k: float(fig.ndmps.get(k, builder.mps.data[k].defaul)) * f for k, f in scale.items() if k in builder.mps.data
    }
    unmarked = fig.model_copy(update=dict(elements=pes))
    sizes |= fit_sizes(unmarked, sizes)  # the lines hold their rolls at this size too
    mdef = builder._create_mdef(fig.model_copy(update=dict(elements=tagged, ndmps=fig.ndmps | sizes)))
    cps = mdef.info.centre_points  # the first builder element of each figure element, then the end
    names = list(mdef.eds.data)
    templates = mdef.create().create_template(mdef.guess_itrans(170, p.Heading.LTOR))
    xs, zs, paths = [], [], []
    for start, stop in zip(cps[:-1], cps[1:]):
        pos = np.concatenate([templates[n].pos.data for n in names[start:stop]])
        xs.append(pos[:, 0])
        zs.append(pos[:, 2])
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
        apexes=tuple(
            _apexes(x - axis, z, path) if pe.kind == "loop" else () for pe, x, z, path in zip(pes, xs, zs, paths)
        ),
        slopes=np.array([_slope(x, path) for x, path in zip(xs, paths)]),
    )


def _slope(x: np.ndarray, path: np.ndarray) -> float:
    """|dx/ds| at the middle of an element's path, nan if it has no path."""
    if len(path) < 2 or path[-1] <= 0:
        return float("nan")
    keep = np.concatenate([[True], np.diff(path) > 0])  # drop samples that do not move
    x, path = x[keep], path[keep]
    if len(path) < 2:
        return float("nan")
    return float(abs(np.interp(path[-1] / 2, path, np.gradient(x, path))))


def _apexes(x: np.ndarray, z: np.ndarray, path: np.ndarray) -> tuple[tuple[float, float], ...]:
    """The tops and bottoms of a loop inside it (not at its ends): (fraction of its path, x)."""
    dz = np.diff(z)
    turns = [j for j in range(1, len(dz)) if dz[j - 1] * dz[j] < 0]
    out = [(float(path[j] / path[-1]), float(x[j])) for j in turns]
    return tuple((f, xj) for f, xj in out if 0.02 < f < 0.98)


@functools.lru_cache(maxsize=4096)
def _shapes(fig_json: str) -> tuple[Geometry, ...]:
    fig = a.Figure.model_validate_json(fig_json)
    return tuple(_geometry(fig, scale) for scale in SIZES)


QUARTER = np.pi / 4  # a loop is split at a whole number of eighths of a turn
SPLIT_KWARGS = {"rolls", "rollangle", "rollposition", "rolltypes"}  # a loop with a roll is not split


def _split_at_apexes(fig: a.Figure) -> a.Figure:
    """The figure with each plain loop split where its top or bottom is on the axis.

    A centred element is centred at its middle. Where the top or bottom of a loop is on the
    axis somewhere else (a vertical eight entered from the middle flies a 7/8 loop), the loop
    is flown as two loops that meet there, so that the boundary between them can be marked.
    """
    shapes = _shapes(fig.model_dump_json())
    pes = [pe for pe in fig.elements if not isinstance(pe, int)]
    out: list[a.PE] = []
    for k, pe in enumerate(pes):
        angle = pe.args[0] if pe.kind == "loop" and pe.args else None
        if not isinstance(angle, int | float) or SPLIT_KWARGS & set(pe.kwargs):
            out.append(pe)
            continue
        cuts = []
        for f0, x0 in shapes[0].apexes[k]:
            other = [x1 for f1, x1 in shapes[1].apexes[k] if abs(f1 - f0) < 0.05]
            if abs(f0 - 0.5) < 0.05 or abs(x0) > TOLERANCE or not other or abs(other[0]) > TOLERANCE:
                continue  # its middle (the element is centred), or beside the axis
            cut = round(f0 * abs(angle) / QUARTER) * QUARTER
            if 0 < cut < abs(angle):
                cuts.append(cut)
        done = 0.0
        for cut in sorted(set(cuts)) + [abs(angle)]:
            out.append(pe.model_copy(update=dict(args=[float(np.sign(angle) * (cut - done)), *pe.args[1:]])))
            done = cut
    return fig.model_copy(update=dict(elements=out))


def _on_axis(fig: a.Figure) -> Marks:
    """The marks on the figure's axis of symmetry (see the module docstring)."""
    shapes = _shapes(fig.model_dump_json())
    bounds = np.all([np.abs(s.bounds) <= TOLERANCE for s in shapes], axis=0)
    middles = np.all([np.abs(s.middles) <= TOLERANCE for s in shapes], axis=0)
    along = np.all([s.spans <= TOLERANCE for s in shapes], axis=0)
    turning = [pe.kind not in STRAIGHT for pe in fig.elements if not isinstance(pe, int)]

    centred: list[int] = []
    marked: list[int] = []
    runs = []  # (first, last) element of each run along the axis
    i = 0
    while i < len(along):
        if not along[i]:
            i += 1
            continue
        j = i
        while j + 1 < len(along) and along[j + 1]:
            j += 1
        runs.append((i, j))
        i = j + 1
    # a run is marked at its start: the start of the line up into a stall turn, not the
    # stall turn, where some drift with the wind is allowed
    marked += [first for first, _ in runs]
    inside_run = {k for first, last in runs for k in range(first + 1, last + 2)}
    marked += [k for k, on in enumerate(bounds) if on and k not in inside_run]

    n = len(along)  # bounds has n + 1 entries
    for k, on in enumerate(middles):
        if not on or along[k]:
            continue
        if turning[k] and ((k == 0 and not bounds[0]) or (k == n - 1 and not bounds[n])):
            continue  # the entry or exit turn of a figure entered beside its axis (13.7)
        centred.append(k)
    return sorted(set(centred)), sorted(set(marked))


def _pair(fig: a.Figure) -> tuple[int, int] | None:
    """The centre pair of a figure with no point on its axis (see the module docstring): on
    each side of the axis, the outermost element that is vertical at its middle, the first
    of those within TOLERANCE of the outermost. None unless both sides have one."""
    shape = _shapes(fig.model_dump_json())[0]
    vertical = np.nan_to_num(shape.slopes, nan=np.inf) < VERTICAL
    ends = []
    for side in (-1, 1):
        candidates = [k for k in np.flatnonzero(vertical) if side * shape.middles[k] > TOLERANCE]
        if not candidates:
            return None
        outermost = max(side * shape.middles[k] for k in candidates)
        ends.append(next(int(k) for k in candidates if side * shape.middles[k] >= outermost - TOLERANCE))
    return min(ends), max(ends)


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
    unmarked = fig.model_copy(update=dict(elements=pes))
    if group.zfill(2) in CENTRE_PAIR:
        pair = _pair(unmarked)
        if pair is None:
            raise ValueError(f"no centre pair found for figure group {group}")
        return fig.model_copy(update=dict(elements=[a.centre_pair(pe) if i in pair else pe for i, pe in enumerate(pes)]))
    if group.zfill(2) not in RULES:
        unmarked = _split_at_apexes(unmarked)
        pes = [pe for pe in unmarked.elements if not isinstance(pe, int)]
    centred, bounds = _marks(unmarked.model_dump_json(), group.zfill(2))
    out: list[a.PE | int] = []
    for i, pe in enumerate(pes):
        if i in bounds:
            out.append(p.MBTags.CENTRE)
        out.append(a.centred(pe) if i in centred else pe)
    if len(pes) in bounds:
        out.append(p.MBTags.CENTRE)
    return fig.model_copy(update=dict(elements=out))
