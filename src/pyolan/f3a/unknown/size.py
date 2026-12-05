"""Size matching in the chain: which figure may follow which (plan decisions D11 and D18).

Rule 1 of Annex 5G.2 asks that the size of a manoeuvre match the exit of the one before: wide as in a
horizontal eight, narrow as in a stall turn. The chain carries a **size block** beside the level
attitude and height, so a figure's exit state says how much room the next figure has, and a figure
accepts only the blocks it can fly after. Three rules fill the blocks:

``off``
    one block (0): nothing is checked.
``fit`` (default, D18)
    the blocks are positions along the box, ``step`` metres apart. The figure's exit offers a
    position, and the next figure accepts the positions it can start from, both read from the layout's
    own model (``Fit``: FlightAnalysis ``layout.reach``, the extent each figure can reach at each height
    pair with the sizes the layout allows). After a centre figure the offer is how far past the box
    centre its exit must be (rounded up); a turnaround accepts a centre figure whose exit is at or
    before the furthest its approach can start (``approach``). After a turnaround the offer is how far
    toward the end of the box it can leave (rounded down); a centre figure accepts it if the offer is at
    or beyond the room its own approach needs (``-approach``). Positions are rounded the cautious way, so
    a pair the table accepts fits, and the table itself is necessary but not sufficient, see the plan.
``extent`` (the first reading of D11, kept for comparison)
    a figure's block is its template extent along the travel axis rounded up to ``step``; two joined
    figures fit when half the extent of each, together, is at most ``join_space``.
"""

from __future__ import annotations

import math
from typing import NamedTuple

from .index import START, STATES, FigureIndex, IndexFigure, size_class, sizes_fit, state_of
from .rules import Settings

# Positions along the box a join is measured over, metres from the centre line. A box at the 160 m
# plane is 277 m either side of the centre; a figure's offer lies within a few tens of metres of it.
LOW, HIGH = -330.0, 330.0
FIT_STEP = 20.0
EXTENT_STEP = 50.0


class Edge(NamedTuple):
    """A figure's way through the chain: it may enter in any size block ``lo..hi`` of the ``base`` state and leaves in ``leave``."""

    base: int  # enter state of the attitude and height, size block 0 (START: the free start)
    lo: int
    hi: int
    leave: int
    awkward: bool

    def enters(self) -> slice:
        """The enter states as a slice of the state axis (one per accepted size block)."""
        return slice(self.base + self.lo * STATES, self.base + self.hi * STATES + 1, STATES)

    def accepts(self, state: int) -> bool:
        block, base = divmod(state, STATES)
        return base == self.base % STATES and self.lo <= block <= self.hi


def step_of(settings: Settings) -> float:
    if settings.size_step is not None:
        return settings.size_step
    return FIT_STEP if settings.size_rule == "fit" else EXTENT_STEP


def rule_of(settings: Settings) -> str:
    """``off``, ``fit`` or ``extent``."""
    return settings.size_rule if settings.size_match else "off"


def block_count(index: FigureIndex, settings: Settings) -> int:
    """Number of size blocks the chain states have: 1 for no size matching."""
    rule = rule_of(settings)
    if rule == "off":
        return 1
    step = step_of(settings)
    if rule == "fit":
        return int(round((HIGH - LOW) / step)) + 1
    return 1 + max((size_class(v.extent, step) for f in index.figures for v in f.variants), default=1)


def _block(value: float, step: float, blocks: int, up: bool) -> int:
    """The block whose position is at or above (``up``) or at or below ``value``, clamped to the grid."""
    position = (value - LOW) / step
    block = math.ceil(position - 1e-9) if up else math.floor(position + 1e-9)
    return min(max(block, 0), blocks - 1)


def edges(figure: IndexFigure, settings: Settings, blocks: int) -> frozenset[Edge]:
    """Every way the figure can stand in the chain: its variants and height pairs under the size rule.

    A pair reachable both cleanly and awkwardly counts as clean (the table stores one flag per edge,
    and ``candidates`` drops an awkward duplicate).
    """
    rule, step = rule_of(settings), step_of(settings)
    found: dict[tuple[int, int, int, int], bool] = {}
    for variant in figure.variants:
        own = size_class(variant.extent, step) if rule == "extent" else 0
        for pair in variant.pairs:
            awkward = pair.awkward
            if rule == "fit" and figure.fit is not None:
                fit = figure.fit.get(pair.entry + pair.exit)
                if fit is not None:
                    awkward = awkward or fit.awkward
            if settings.avoid_awkward and awkward:
                continue
            base = state_of(variant.entry, pair.entry, 0)
            if rule == "off":
                lo, hi, leave = 0, 0, state_of(variant.exit, pair.exit, 0)
            elif rule == "extent":
                fits = [c for c in range(1, blocks) if sizes_fit(c, own, step, settings.join_space)]
                if not fits:
                    continue
                lo, hi, leave = fits[0], fits[-1], state_of(variant.exit, pair.exit, own)
            else:
                span = _fit_span(figure, pair.entry + pair.exit, awkward, settings, step, blocks)
                if span is None:
                    continue
                lo, hi, offer = span
                leave = state_of(variant.exit, pair.exit, offer)
            key = (base, lo, hi, leave)
            found[key] = found.get(key, True) and awkward
    return frozenset(Edge(*key, awkward) for key, awkward in found.items())


def _fit_span(figure: IndexFigure, code: str, awkward: bool, settings: Settings, step: float,
              blocks: int) -> tuple[int, int, int] | None:
    """(first block accepted, last block accepted, block offered) of a figure at a height pair, or ``None``.

    A figure with no reach data at all (a synthetic or older index) has no constraint: it accepts every
    block and offers the neutral one. In an index with data, a pair the layout cannot reach at all (the
    figure laid out alone, wide limits included) is left out, awkward or not, so a figure with no pair
    at all (L.7 to L.10, M.7 to M.10 at the time of writing) is never drawn.
    ``size_margin`` is room kept in each join, on the side that accepts.
    """
    centre = figure.kind == "centre"
    neutral = (0, blocks - 1, 0 if centre else blocks - 1)
    if figure.fit is None:
        return neutral
    fit = figure.fit.get(code)
    if fit is None:
        return None
    margin = settings.size_margin
    if centre:  # accepts a turnaround's offer at or beyond -approach; offers its exit position, rounded up
        need = -fit.approach + margin
        lo = _block(need, step, blocks, up=True)
        if LOW + lo * step < need - 1e-9:
            return None
        return lo, blocks - 1, _block(fit.exit, step, blocks, up=True)
    limit = fit.approach - margin  # a turnaround accepts a centre figure's offer at or before this
    hi = _block(limit, step, blocks, up=False)
    if LOW + hi * step > limit + 1e-9:
        return None
    return 0, hi, _block(fit.exit, step, blocks, up=False)


def first_edges(found: frozenset[Edge]) -> frozenset[Edge]:
    """The same figures as the first of the chain: the entry is free, whatever it was matched to."""
    return frozenset(Edge(START, 0, 0, edge.leave, edge.awkward) for edge in found)
