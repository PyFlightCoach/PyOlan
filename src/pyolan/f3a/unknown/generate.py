"""generate_unknown: a seeded, reproducible F3A unknown from settings and a figure index."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from functools import lru_cache

from .index import FigureIndex, load_index, split_state
from .rules import Settings
from .search import MAX_ATTEMPTS, InfeasibleError, Table, explain, sample

GENERATOR_VERSION = 4  # 2: size matching by the layout's reach table (plan D18); 3: usg_only (feedback 2026-12-06); 4: a figure falls back from its USG pair to the pairs the layout can fly (feedback 2026-12-08)
SIZE_ROUND = 10.0  # metres: the reported size is the template extent rounded up to this


@dataclass(frozen=True)
class GeneratedFigure:
    number: str
    group: str
    kind: str  # "centre" or "turnaround"
    k: int
    heading: str  # "upwind" or "downwind": the heading the figure is entered on
    entry_attitude: str  # "U" or "I"
    entry_height: str  # "B", "M" or "T"
    exit_attitude: str
    exit_height: str
    duration: float  # seconds, template at default sizes
    awkward: bool  # the chosen height pair is one the layout flags awkward
    size: float | None  # template extent along the box in metres, rounded up to 10; None without size matching
    tags: tuple[str, ...]


@dataclass(frozen=True)
class GeneratedUnknown:
    figures: tuple[GeneratedFigure, ...]
    settings: Settings
    seed: int
    catalogue_edition: str
    index_version: int
    generator_version: int

    @property
    def numbers(self) -> tuple[str, ...]:
        return tuple(figure.number for figure in self.figures)

    @property
    def total_k(self) -> int:
        return sum(figure.k for figure in self.figures)

    @property
    def k6(self) -> int:
        return sum(figure.k == 6 for figure in self.figures)

    @property
    def k5(self) -> int:
        return sum(figure.k == 5 for figure in self.figures)

    @property
    def duration(self) -> float:
        return round(sum(figure.duration for figure in self.figures), 1)

    @property
    def centre_count(self) -> int:
        return sum(figure.kind == "centre" for figure in self.figures)

    @property
    def turnaround_count(self) -> int:
        return sum(figure.kind == "turnaround" for figure in self.figures)


class UnknownGenerator:
    """Settings fixed, the reachability table built once, many seeds drawn (a bulk run)."""

    def __init__(self, settings: Settings | None = None, index: FigureIndex | None = None):
        self.settings = settings or Settings()
        self.index = index or load_index()
        self.table = Table(self.index, self.settings)
        if not self.table.feasible:
            raise InfeasibleError(explain(self.index, self.settings))

    def generate(self, seed: int) -> GeneratedUnknown:
        s = self.settings
        rng = random.Random(seed)
        for _ in range(MAX_ATTEMPTS):
            chosen = sample(self.table, rng)
            if chosen is None:
                continue
            figures = tuple(self._figure(slot, *item) for slot, item in enumerate(chosen))
            if s.max_duration is not None and sum(f.duration for f in figures) > s.max_duration:
                continue
            return GeneratedUnknown(
                figures=figures,
                settings=s,
                seed=seed,
                catalogue_edition=self.index.edition,
                index_version=self.index.version,
                generator_version=GENERATOR_VERSION,
            )
        raise InfeasibleError(
            f"no unknown found in {MAX_ATTEMPTS} attempts: the group limits, the repeat rule or the "
            "duration limit leave too little room"
        )

    def _figure(self, slot, figure, enter, leave, awkward) -> GeneratedFigure:
        s = self.settings
        entry_attitude, entry_height, _ = split_state(enter)
        exit_attitude, exit_height, _ = split_state(leave)
        return GeneratedFigure(
            number=figure.number,
            group=figure.group,
            kind=figure.kind,
            k=figure.k,
            heading="upwind" if s.slot_upwind(slot) else "downwind",
            entry_attitude=entry_attitude,
            entry_height=entry_height,
            exit_attitude=exit_attitude,
            exit_height=exit_height,
            duration=figure.duration,
            awkward=awkward,
            size=float(math.ceil(figure.variants[0].extent / SIZE_ROUND) * SIZE_ROUND) if s.size_match else None,
            tags=tuple(sorted(figure.tags)),
        )


def redraw_seeds(seed: int, count: int) -> list[int]:
    """The seeds of the redraws that follow a draw from ``seed``: a fixed sequence of the seed alone.

    A caller that checks a draw (the analysis server lays it out) and draws again on failure uses
    these, so the same seed and settings give the same result however many redraws it took.
    """
    rng = random.Random(seed + 2**31)
    return [rng.randrange(2**31) for _ in range(count)]


@lru_cache(maxsize=8)
def _generator(settings: Settings) -> UnknownGenerator:
    return UnknownGenerator(settings)


def generate_unknown(settings: Settings | None = None, seed: int | None = None,
                     index: FigureIndex | None = None) -> GeneratedUnknown:
    """One unknown. The seed is always returned in the result; a random one is drawn if none is given.

    The packaged index's table is cached per settings, so repeated calls with the same settings
    cost a sampling only. A custom ``index`` builds its own generator.
    """
    settings = settings or Settings()
    if seed is None:
        seed = random.SystemRandom().randrange(2**31)
    generator = _generator(settings) if index is None else UnknownGenerator(settings, index)
    return generator.generate(seed)
