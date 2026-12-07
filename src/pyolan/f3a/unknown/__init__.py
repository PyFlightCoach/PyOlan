"""F3A unknown schedule generator (FAI sporting code Annex 5G.2) with settings for easier unknowns.

    from pyolan.f3a.unknown import Settings, generate_unknown

    unknown = generate_unknown(Settings(), seed=7)      # the FAI preset
    unknown.numbers                                      # catalogue numbers, in flying order

The core needs no server and no database: it runs on the packaged figure index
(``pyolan/data/f3a_unknown_index.json``, built by ``scripts/build_unknown_index.py``). The same
settings and seed give the same unknown for the same index and generator version.
"""

from .build import catalogue_from_rows, load_catalogue, load_packaged_catalogue, sequence_from_numbers
from .generate import (
    GENERATOR_VERSION,
    GeneratedFigure,
    GeneratedUnknown,
    UnknownGenerator,
    generate_unknown,
    redraw_seeds,
)
from .index import Fit, FigureIndex, IndexFigure, Pair, Variant, load_index
from .rules import FAMILIES, Settings, fai_2026, scaled, target_k
from .search import InfeasibleError, explain, reachable_k

__all__ = [
    "catalogue_from_rows",
    "load_catalogue",
    "load_packaged_catalogue",
    "sequence_from_numbers",
    "FAMILIES",
    "GENERATOR_VERSION",
    "FigureIndex",
    "Fit",
    "GeneratedFigure",
    "GeneratedUnknown",
    "IndexFigure",
    "InfeasibleError",
    "Pair",
    "Settings",
    "UnknownGenerator",
    "Variant",
    "explain",
    "fai_2026",
    "generate_unknown",
    "load_index",
    "reachable_k",
    "redraw_seeds",
    "scaled",
    "target_k",
]
