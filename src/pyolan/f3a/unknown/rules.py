"""Settings of the F3A unknown generator and the FAI 2026 preset (Annex 5G.2).

``Settings()`` is the FAI preset, so every default is a rule of the annex:

1. entry matches the previous exit: attitude and height always; direction by alternation; size
   (``size_match``, on in the preset): a centre figure and the turnaround next to it must fit the box
   together, by the layout's own reach table (``size_rule="fit"``, plan decision D18; ``"extent"`` is the
   first reading, a fixed 300 m of half extents, D11)
2. no figure twice: always on
3. no centre figures twice from the same group, except group 23: ``max_per_group_centre``
4. spins entered into the wind: ``spins_upwind``
   Beside the annex, ``max_stall_turns``, ``max_spins`` and ``no_consecutive`` keep a sequence from repeating
   itself (feedback 2026-12-06: the annex only forbids a repeated figure and a repeated centre group), and ``usg_only`` (on in the preset) keeps a figure to the entry and exit heights the
   official USG generator gives it (feedback 2026-12-06), cutting our feasible pairs to the intersection
5. three K6 and 6. four K5: ``k6``, ``k5``
7. 17 figures, 9 centre (5 upwind, 4 downwind) and 8 turnaround (4 left, 4 right): ``count``;
   the figures alternate centre and turnaround starting on a centre figure, upwind first
8. total K at least 70: ``k_min``, here 70 to 74 (decided 2026-12-05, D3)

The annex requires no figure family (spin, stall turn, rolling circle, roll), so ``require`` is
empty in the preset. Everything else is an option for easier or different unknowns.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

# Families a user may require, as sets of catalogue groups (dedicated groups only, plan D5).
FAMILIES: dict[str, frozenset[str]] = {
    "spin": frozenset({"19", "G"}),
    "stall_turn": frozenset({"20", "H"}),
    "rolling_circle": frozenset({"22"}),
    "roll": frozenset({"23"}),
}
# Families whose figures a sequence may hold only so many of (``max_stall_turns``, ``max_spins``), and the tags
# ``no_consecutive`` may name.
TAGS = ("spin", "stall_turn", "knife_edge", "snap", "rolling", "inverted_entry")
WEIGHTINGS = ("group", "figure")
SIZE_RULES = ("fit", "extent")
FAI_COUNT = 17
FAI_K6 = 3
FAI_K5 = 4


@dataclass(frozen=True)
class Settings:
    count: int = FAI_COUNT
    k_min: int = 70
    k_max: int = 74
    k6: tuple[int, int] = (FAI_K6, FAI_K6)  # (min, max) number of K6 figures
    k5: tuple[int, int] = (FAI_K5, FAI_K5)
    max_figure_k: int | None = None
    max_per_group_centre: int | None = 1  # rule 3; None for no limit
    max_per_group_turnaround: int | None = None
    group_limit_exempt: frozenset[str] = frozenset({"23"})
    require: frozenset[str] = frozenset()  # names from FAMILIES
    exclude_groups: frozenset[str] = frozenset()
    exclude_numbers: frozenset[str] = frozenset()
    exclude_tags: frozenset[str] = frozenset()
    spins_upwind: bool = True  # rule 4
    first_direction: str = "upwind"  # heading of the first centre figure; the headings alternate
    avoid_awkward: bool = True  # leave out height pairs the layout flags awkward
    usg_only: bool = True  # draw only the entry and exit heights the USG generator allows a figure (usg.py)
    size_match: bool = True  # rule 1, size: a join may not ask for more box than there is (D11, D18); False turns it off
    size_rule: str = "fit"  # "fit": the layout's reach table (D18); "extent": the first reading, the 300 m rule
    size_margin: float = 10.0  # metres of room "fit" keeps in each join beyond what the layout needs (D18: the table is sharp to about 10 m)
    join_space: float = 300.0  # "extent" only: half the extent of each figure at a join, together, at most this
    size_step: float | None = None  # metres: the size block; None is 20 for "fit" and 50 for "extent"
    max_stall_turns: int | None = 2  # stall turns in the whole sequence, counted inside figures (Figure N and Figure H hold two)
    max_spins: int | None = 2  # spins in the whole sequence
    no_consecutive: frozenset[str] = frozenset({"spin", "stall_turn"})  # a figure with one of these tags may not follow one with the same
    weighting: str = "group"  # "group": each group equally likely at each slot (D8); "figure": each figure
    max_duration: float | None = None  # seconds, total of the template durations
    max_figure_duration: float | None = None

    def __post_init__(self):
        if self.count < 1 or self.count > 25:
            raise ValueError("count must be 1 to 25")
        if self.k_min > self.k_max:
            raise ValueError("k_min is above k_max")
        for name in ("k6", "k5"):
            low, high = getattr(self, name)
            if not 0 <= low <= high:
                raise ValueError(f"{name} must be (min, max) with 0 <= min <= max")
        unknown = self.require - FAMILIES.keys()
        if unknown:
            raise ValueError(f"unknown families {sorted(unknown)}; known: {sorted(FAMILIES)}")
        if self.join_space <= 0 or (self.size_step is not None and self.size_step <= 0):
            raise ValueError("join_space and size_step must be positive")
        if self.size_rule not in SIZE_RULES:
            raise ValueError(f"size_rule must be one of {SIZE_RULES}")
        if self.size_margin < 0:
            raise ValueError("size_margin must not be negative")
        for name in ("max_stall_turns", "max_spins"):
            if getattr(self, name) is not None and getattr(self, name) < 0:
                raise ValueError(f"{name} must not be negative")
        if self.no_consecutive - set(TAGS):
            raise ValueError(f"no_consecutive names unknown tags {sorted(self.no_consecutive - set(TAGS))}; known: {list(TAGS)}")
        if ("stall_turn" in self.require and self.max_stall_turns == 0) or ("spin" in self.require and self.max_spins == 0):
            raise ValueError("a required family cannot also be capped at none")
        if self.weighting not in WEIGHTINGS:
            raise ValueError(f"weighting must be one of {WEIGHTINGS}")
        if self.first_direction not in ("upwind", "downwind"):
            raise ValueError("first_direction must be 'upwind' or 'downwind'")
        for name in ("max_per_group_centre", "max_per_group_turnaround"):
            if getattr(self, name) is not None and getattr(self, name) < 1:
                raise ValueError(f"{name} must be at least 1 or None")

    @property
    def centre_count(self) -> int:
        return (self.count + 1) // 2

    @property
    def turnaround_count(self) -> int:
        return self.count // 2

    def slot_kind(self, slot: int) -> str:
        """Centre figures and turnarounds alternate, starting on a centre figure."""
        return "centre" if slot % 2 == 0 else "turnaround"

    def slot_upwind(self, slot: int) -> bool:
        """Whether the figure in this slot is entered flying into the wind.

        A turnaround is entered flying the way the centre figure before it flew.
        """
        upwind = (slot // 2) % 2 == 0
        return upwind if self.first_direction == "upwind" else not upwind

    def replace(self, **changes) -> "Settings":
        return replace(self, **changes)


def fai_2026() -> Settings:
    """Annex 5G.2 as written, with total K 70 to 74 (the annex asks for at least 70)."""
    return Settings()


def target_k(target: int, spread: int = 2) -> tuple[int, int]:
    """The K range for a 'target K' shortcut: target minus and plus ``spread`` (D3)."""
    return target - spread, target + spread


def scaled(count: int, k_min: int, k_max: int, **changes) -> Settings:
    """Settings for another count or K range, with K6 and K5 capped in proportion (D4).

    The caps are the FAI counts scaled by ``count / 17``, rounded up, with a minimum of 0, and
    the group rules of the preset. A simpler unknown thus never has more hard figures than the
    rulebook one. Further changes override.
    """
    k6 = (0, math.ceil(FAI_K6 * count / FAI_COUNT))
    k5 = (0, math.ceil(FAI_K5 * count / FAI_COUNT))
    return Settings(count=count, k_min=k_min, k_max=k_max, k6=k6, k5=k5, **changes)
