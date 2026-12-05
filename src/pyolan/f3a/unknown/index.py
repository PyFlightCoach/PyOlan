"""The F3A unknown generator's figure index.

One ``IndexFigure`` per catalogue figure, read from the packaged ``pyolan/data/f3a_unknown_index.json``
(written by ``scripts/build_unknown_index.py``). It holds measurements, not rulebook words: the K,
the group, whether the figure is a centre figure or a turnaround, tags read from the catalogue
words, and for each variant (an Option's figures; most entries have one) the entry and exit
attitude, the (entry, exit) height pairs our layout can fly it with, the template's duration at
the builder's default sizes and its extent along the travel axis.

The heights are what the layout derived for the figure, not what the rulebook words state
(plan decision D6). A pair marked awkward needs the wider layout limits or leaves the box.
Any index can be passed to the generator, so tests use small synthetic ones.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from importlib.resources import files

ATTITUDES = ("U", "I")
HEIGHTS = ("B", "M", "T")  # bottom, middle, top
START = 6  # chain state before the first figure: any entry


def state_of(attitude: str, height: str) -> int:
    """The chain state (level attitude, height) as 0-5; 6 is the free start."""
    return ATTITUDES.index(attitude) * 3 + HEIGHTS.index(height)


def state_name(state: int) -> str:
    return "any" if state == START else f"{ATTITUDES[state // 3]}{HEIGHTS[state % 3]}"


@dataclass(frozen=True)
class Pair:
    """One (entry height, exit height) a variant can be flown with."""

    entry: str
    exit: str
    awkward: bool = False

    @staticmethod
    def parse(code: str) -> "Pair":
        return Pair(code[0], code[1], code.endswith("!"))


@dataclass(frozen=True)
class Variant:
    entry: str  # level attitude at entry, "U" or "I"
    exit: str
    pairs: tuple[Pair, ...]
    duration: float  # seconds, template at default sizes
    extent: float  # metres along the travel axis, template at default sizes

    @property
    def usable(self) -> bool:
        return bool(self.pairs)


@dataclass(frozen=True)
class IndexFigure:
    number: str
    group: str
    kind: str  # "centre" or "turnaround"
    k: int
    tags: frozenset[str]
    variants: tuple[Variant, ...]

    @property
    def duration(self) -> float:
        """Duration of the first variant, the one the layout starts from."""
        return self.variants[0].duration


@dataclass(frozen=True)
class FigureIndex:
    version: int
    edition: str
    heights_source: str
    figures: tuple[IndexFigure, ...]

    def __post_init__(self):
        numbers = [figure.number for figure in self.figures]
        if len(set(numbers)) != len(numbers):
            raise ValueError("an index lists each figure number once")

    def by_number(self) -> dict[str, IndexFigure]:
        return {figure.number: figure for figure in self.figures}

    @staticmethod
    def from_dict(data: dict) -> "FigureIndex":
        figures = tuple(
            IndexFigure(
                number=row["number"],
                group=row["group"],
                kind=row["kind"],
                k=row["k"],
                tags=frozenset(row["tags"]),
                variants=tuple(
                    Variant(
                        entry=v["entry"],
                        exit=v["exit"],
                        pairs=tuple(Pair.parse(code) for code in v["pairs"]),
                        duration=v["duration"],
                        extent=v["extent"],
                    )
                    for v in row["variants"]
                ),
            )
            for row in data["figures"]
        )
        return FigureIndex(data["version"], data["edition"], data["heights_source"], figures)


@lru_cache(maxsize=1)
def load_index() -> FigureIndex:
    """The packaged index of the 2026 catalogue."""
    text = files("pyolan.data").joinpath("f3a_unknown_index.json").read_text()
    return FigureIndex.from_dict(json.loads(text))
