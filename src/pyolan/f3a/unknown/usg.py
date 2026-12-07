"""The USG restriction: draw only what both our feasible set and the official USG generator allow.

The USG generator (f3a-usg.fai.org) gives every catalogue figure one state: the entry and exit
height (and attitude) of the figure as drawn in the USG group drawings, and it joins figures only
where the exit state equals the next entry state (read from its trial output and the FAI generator
sample, ``docs/investigations/f3a-unknown-import/``). Where it states NA (the rolling circles and
reverse knife-edge flight) any height is allowed. The index lists every height pair the layout can fly
a figure with, which is more than the drawing shows (a vertical eight "from top" can be flown from
the middle), so a figure the USG would only start at the top was also drawn starting in the middle.

``restrict_to_usg`` keeps, of each variant's height pairs, those the USG allows: the intersection of
the two sets. Given the generator's settings it also lets a figure whose USG pair cannot be drawn
(not among ours, awkward for the layout while ``avoid_awkward`` is on, or leaving no room in the
box) fall back to the pairs the layout can fly alone (feedback 2026-12-08, decision 3): the USG pair
is preferred whenever it is clean, so groups F, D and C and the like are drawable. Without settings
the intersection is strict and such a figure is left out altogether. A figure with a pair the
layout cannot fly at all (``fit`` has no entry for it: 30.1, F.3, K.17 and the like, plus L.7-L.10
and M.7-M.10, which have no pair) does not fall back; it is drawn at its USG pair or not at all
(decision 7). The states are data
(``pyolan/data/f3a_usg_states.json``, built by ``scripts/build_usg_states.py``), the restriction is the
``usg_only`` setting, and an index with no states attached (a synthetic one) is not restricted.
"""

from __future__ import annotations

from dataclasses import replace

from .index import FigureIndex, IndexFigure, Pair
from .rules import Settings
from .size import block_count, edges


def allowed(pair: Pair, state: tuple[str, str] | None) -> bool:
    """Whether the USG allows a figure with this drawn ``state`` (``None``: NA, any) to fly ``pair``."""
    return state is None or (pair.entry, pair.exit) == tuple(state)


def restrict_figure(figure: IndexFigure, state: tuple[str, str] | None) -> IndexFigure:
    variants = tuple(
        replace(variant, pairs=tuple(pair for pair in variant.pairs if allowed(pair, state)))
        for variant in figure.variants
    )
    return replace(figure, variants=variants)


def can_fall_back(figure: IndexFigure) -> bool:
    """Whether the layout can fly every pair the index lists for the figure (reach data for each).

    A figure with a pair that has no reach (the layout cannot fly it, even alone) stays on its USG
    pair, as does one with no pair at all. A figure with no reach data at all (a synthetic index) can.
    """
    pairs = {pair.entry + pair.exit for variant in figure.variants for pair in variant.pairs}
    return bool(pairs) and (figure.fit is None or all(code in figure.fit for code in pairs))


def restrict_to_usg(index: FigureIndex, settings: Settings | None = None) -> FigureIndex:
    """The index with each figure's height pairs cut to the USG generator's states.

    A figure the states do not list is dropped (the USG does not offer it); an index with no
    states is returned as it is. With ``settings``, a figure that has no way to stand in a chain at
    its USG pair keeps the pairs the layout can fly instead (``can_fall_back``); the USG pair wins
    wherever it works.
    """
    if index.usg is None:
        return index
    blocks = block_count(index, settings) if settings is not None else 0
    figures = []
    for figure in index.figures:
        if figure.number not in index.usg:
            continue
        cut = restrict_figure(figure, index.usg[figure.number])
        if settings is not None and not edges(cut, settings, blocks) and can_fall_back(figure):
            cut = figure
        figures.append(cut)
    return replace(index, figures=tuple(figures))
