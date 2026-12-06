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
import math
from dataclasses import dataclass, field, replace
from functools import lru_cache
from importlib.resources import files

ATTITUDES = ("U", "I")
HEIGHTS = ("B", "M", "T")  # bottom, middle, top
START = 6  # chain state before the first figure: any entry
STATES = 7  # level attitude and height (0-5) plus the free start; one block of states per size class


def state_of(attitude: str, height: str, size: int = 0) -> int:
    """The chain state (level attitude, height) as 0-5, plus ``STATES`` per size class (plan D11).

    6 is the free start. Size 0 is the whole chain when size matching is off.
    """
    return size * STATES + ATTITUDES.index(attitude) * 3 + HEIGHTS.index(height)


def split_state(state: int) -> tuple[str, str, int]:
    """(attitude, height, size class) of a chain state; not defined for the free start."""
    size, base = divmod(state, STATES)
    return ATTITUDES[base // 3], HEIGHTS[base % 3], size


def state_name(state: int) -> str:
    if state == START:
        return "any"
    attitude, height, size = split_state(state)
    return f"{attitude}{height}" + (f"/{size}" if size else "")


def size_class(extent: float, step: float) -> int:
    """The size class of an extent in metres: rounded up to the next ``step``, so 1 is the narrowest.

    Rounding up is the cautious reading: a figure is never counted narrower than it is.
    """
    return max(1, math.ceil(extent / step - 1e-9))


def sizes_fit(a: int, b: int, step: float, join_space: float) -> bool:
    """Whether two figures joined end to start fit: half the extent of each, together, within ``join_space``.

    ``a`` and ``b`` are size classes; the extent used is the class upper edge, ``class * step``.
    """
    return (a + b) * step / 2 <= join_space + 1e-9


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
class Fit:
    """How far along the box one figure reaches at one (entry, exit) height pair (plan decision D18).

    Metres along the figure's heading from the box centre line, measured by the layout's own linear
    program over the sizes it allows (FlightAnalysis ``layout.reach``). ``approach`` is the furthest
    forward the figure's approach point, the previous figure's exit, may be. ``exit`` is, for a centre
    figure, the least the exit can be, and for a turnaround the greatest. ``awkward``: only the wider
    size limits reach this pair.
    """

    approach: float
    exit: float
    awkward: bool = False


# What the USG generator allows a figure: its drawn (entry, exit) heights such as ``("B", "T")``, or
# ``None`` where the USG leaves the heights open (NA: the rolling circles and reverse knife-edge flight).
UsgState = tuple[str, str] | None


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
    # Reach per height pair ("BB", "MT"), from the layout's own model; ``None`` when the index has
    # none (a synthetic or older index): the figure then takes part in no size matching by fit.
    fit: dict[str, Fit] | None = field(default=None, compare=False)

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
    # The USG generator's entry and exit height of each figure, from its drawings (``usg.py``);
    # ``None`` when the index has none (a synthetic one), which leaves it unrestricted.
    usg: dict[str, UsgState] | None = field(default=None, compare=False)
    # How many stall turns and spins each figure holds (``similar.py``); ``None``: one for a figure with the tag.
    similar: dict[str, dict[str, int]] | None = field(default=None, compare=False)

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
                fit=None if "fit" not in row else {
                    code.rstrip("!"): Fit(values[0], values[1], code.endswith("!")) for code, values in row["fit"].items()
                },
            )
            for row in data["figures"]
        )
        return FigureIndex(data["version"], data["edition"], data["heights_source"], figures)


@lru_cache(maxsize=1)
def load_index() -> FigureIndex:
    """The packaged index of the 2026 catalogue, with the USG generator's states attached."""
    text = files("pyolan.data").joinpath("f3a_unknown_index.json").read_text()
    index = FigureIndex.from_dict(json.loads(text))
    return replace(index, usg=load_usg_states(), similar=load_similar_counts())


def load_usg_states() -> dict[str, UsgState]:
    """The packaged ``f3a_usg_states.json`` (``scripts/build_usg_states.py``): catalogue number -> USG heights."""
    data = json.loads(files("pyolan.data").joinpath("f3a_usg_states.json").read_text())
    return {number: None if state is None else (state[0], state[1]) for number, state in data["states"].items()}


def load_similar_counts() -> dict[str, dict[str, int]]:
    """The packaged ``f3a_similar_counts.json`` (``scripts/build_similar_counts.py``): number -> {family: count}."""
    return json.loads(files("pyolan.data").joinpath("f3a_similar_counts.json").read_text())["counts"]
