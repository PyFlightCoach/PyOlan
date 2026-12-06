"""The USG restriction: draw only what both our feasible set and the official USG generator allow.

The USG generator (f3a-usg.fai.org) gives every catalogue figure one state: the entry and exit
height (and attitude) of the figure as drawn in the USG group drawings, and it joins figures only
where the exit state equals the next entry state (read from its trial output and the FAI generator
sample, ``docs/investigations/f3a-unknown-import/``). Where it states NA (the rolling circles and
reverse knife-edge flight) any height is allowed. The index lists every height pair the layout can fly
a figure with, which is more than the drawing shows (a vertical eight "from top" can be flown from
the middle), so a figure the USG would only start at the top was also drawn starting in the middle.

``restrict_to_usg`` keeps, of each variant's height pairs, those the USG allows: the intersection of
the two sets. A figure whose drawn pair is not among ours (or is awkward for the layout while
``avoid_awkward`` is on) is then left out altogether. The states are data
(``pyolan/data/f3a_usg_states.json``, built by ``scripts/build_usg_states.py``), the restriction is the
``usg_only`` setting, and an index with no states attached (a synthetic one) is not restricted.
"""

from __future__ import annotations

from dataclasses import replace

from .index import FigureIndex, IndexFigure, Pair


def allowed(pair: Pair, state: tuple[str, str] | None) -> bool:
    """Whether the USG allows a figure with this drawn ``state`` (``None``: NA, any) to fly ``pair``."""
    return state is None or (pair.entry, pair.exit) == tuple(state)


def restrict_figure(figure: IndexFigure, state: tuple[str, str] | None) -> IndexFigure:
    variants = tuple(
        replace(variant, pairs=tuple(pair for pair in variant.pairs if allowed(pair, state)))
        for variant in figure.variants
    )
    return replace(figure, variants=variants)


def restrict_to_usg(index: FigureIndex) -> FigureIndex:
    """The index with each figure's height pairs cut to the USG generator's states.

    A figure the states do not list is dropped (the USG does not offer it); an index with no
    states is returned as it is.
    """
    if index.usg is None:
        return index
    figures = tuple(
        restrict_figure(figure, index.usg[figure.number]) for figure in index.figures if figure.number in index.usg
    )
    return replace(index, figures=figures)
