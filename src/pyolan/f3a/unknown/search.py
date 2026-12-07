"""Constraint search for the F3A unknown generator.

A backward reachability table over the slots says, for every state, whether the rest of the
sequence can still be finished: the state is the chain state (level attitude and height the next
figure must enter with), the K so far, the K6 count, the K5 count and the mask of required
families met. Sampling then walks forward and, at each slot, picks among the figures that keep
the sequence finishable: a group uniformly (``weighting="group"``, plan D8) or a figure
uniformly, then a figure of that group and one of its exit states. So no search is wasted on
dead ends of the totals, and an impossible request is known before any sampling.

Rules the table does not see (no figure twice, group limits, the duration limit) are applied
while sampling; a sequence that runs into them is dropped and sampled again, a few times at most.
"""

from __future__ import annotations

import random
from collections import defaultdict
from functools import cached_property

import numpy as np

from .index import START, STATES, FigureIndex, IndexFigure
from .rules import FAMILIES, Settings
from .usg import restrict_to_usg
from .size import Edge, block_count, edges as figure_edges, first_edges

MAX_ATTEMPTS = 200
COUNTED = ("stall_turn", "spin")


class InfeasibleError(ValueError):
    """No unknown satisfies the settings; the message says which constraint is the first to fail."""


def family_mask(figure: IndexFigure, require: tuple[str, ...]) -> int:
    return sum(1 << i for i, name in enumerate(require) if figure.group in FAMILIES[name])


def count_of(index: FigureIndex, figure: IndexFigure, family: str) -> int:
    """How many stall turns (``stall_turn``) or spins (``spin``) the figure holds.

    From the packaged counts; an index with none counts one for a figure with the tag.
    """
    if index.similar is None:
        return int(family in figure.tags)
    return index.similar.get(figure.number, {}).get(family, 0)


def has_tag(index: FigureIndex, figure: IndexFigure, tag: str) -> bool:
    """Whether the figure has the tag; stall turns and spins are counted in the figure's elements (``count_of``)."""
    return count_of(index, figure, tag) > 0 if tag in COUNTED else tag in figure.tags


def allowed(figure: IndexFigure, settings: Settings, slot: int) -> bool:
    """Whether the figure may stand in the slot, apart from the totals and repeats."""
    if figure.kind != settings.slot_kind(slot):
        return False
    if figure.number in settings.exclude_numbers or figure.group in settings.exclude_groups:
        return False
    if figure.tags & settings.exclude_tags:
        return False
    if settings.max_figure_k is not None and figure.k > settings.max_figure_k:
        return False
    if settings.max_figure_duration is not None and figure.duration > settings.max_figure_duration:
        return False
    if settings.spins_upwind and "spin" in figure.tags and not settings.slot_upwind(slot):
        return False
    return True


class Table:
    """The reachability table of one set of settings over one index."""

    def __init__(self, index: FigureIndex, settings: Settings):
        self.index = restrict_to_usg(index, settings) if settings.usg_only else index
        index = self.index
        self.settings = settings
        self.require = tuple(sorted(settings.require))
        self.masks = 1 << len(self.require)
        self.k_cap = settings.k_max
        self.a_cap = settings.k6[1]
        self.b_cap = settings.k5[1]
        self.blocks = block_count(index, settings)
        self.edges = {f.number: figure_edges(f, settings, self.blocks) for f in index.figures}
        self.pool: list[dict[str, list[IndexFigure]]] = []  # per slot: group -> figures
        for slot in range(settings.count):
            groups: dict[str, list[IndexFigure]] = defaultdict(list)
            for figure in index.figures:
                if self.edges[figure.number] and allowed(figure, settings, slot):
                    groups[figure.group].append(figure)
            self.pool.append(dict(groups))

    @cached_property
    def reach(self) -> list[np.ndarray]:
        return self._backward()

    @property
    def shape(self) -> tuple[int, int, int, int, int]:
        return (STATES * self.blocks, self.k_cap + 1, self.a_cap + 1, self.b_cap + 1, self.masks)

    def _final(self) -> np.ndarray:
        s = self.settings
        out = np.zeros(self.shape, dtype=bool)
        k = np.arange(self.k_cap + 1)
        a = np.arange(self.a_cap + 1)
        b = np.arange(self.b_cap + 1)
        ok = (
            ((k >= s.k_min) & (k <= s.k_max))[:, None, None]
            & ((a >= s.k6[0]) & (a <= s.k6[1]))[None, :, None]
            & ((b >= s.k5[0]) & (b <= s.k5[1]))[None, None, :]
        )
        out[:, :, :, :, self.masks - 1] = ok[None]
        return out

    def _classes(self, slot: int):
        """Figures of the slot grouped by what the table sees: K, family mask and transitions."""
        classes: dict[tuple, None] = {}
        for figures in self.pool[slot].values():
            for figure in figures:
                found = self.edges[figure.number]
                if slot == 0:  # the first entry is free
                    found = first_edges(found)
                classes[(figure.k, family_mask(figure, self.require), found)] = None
        return classes

    def _step(self, nxt: np.ndarray, k: int, mask_bits: int, da: int, db: int, leave: int) -> np.ndarray | None:
        """What a figure of K ``k`` leaving to ``leave`` asks of the table at the next slot, shifted back."""
        if k > self.k_cap or da > self.a_cap or db > self.b_cap:
            return None
        masks = np.arange(self.masks) | mask_bits
        return nxt[leave, k:, da:, db:, :][..., masks]

    def _backward(self) -> list[np.ndarray]:
        n = self.settings.count
        reach = [None] * n + [self._final()]
        for slot in range(n - 1, -1, -1):
            cur = np.zeros(self.shape, dtype=bool)
            for k, mask_bits, found in self._classes(slot):
                da, db = int(k == 6), int(k == 5)
                for edge in found:
                    src = self._step(reach[slot + 1], k, mask_bits, da, db, edge.leave)
                    if src is not None:
                        cur[edge.enters(), : src.shape[0], : src.shape[1], : src.shape[2], :] |= src
            reach[slot] = cur
        return reach

    @property
    def feasible(self) -> bool:
        return bool(self.reach[0][START, 0, 0, 0, 0])

    def candidates(self, slot: int, state: tuple[int, int, int, int, int]):
        """(figure, enter, leave, awkward) the sequence may continue with from ``state`` at ``slot``."""
        chain, k, a, b, mask = state
        out = []
        for figures in self.pool[slot].values():
            for figure in figures:
                da, db = int(figure.k == 6), int(figure.k == 5)
                if k + figure.k > self.k_cap or a + da > self.a_cap or b + db > self.b_cap:
                    continue
                bits = family_mask(figure, self.require)
                options: dict[tuple[int, int], bool] = {}
                for edge in self.edges[figure.number]:
                    if slot > 0 and not edge.accepts(chain):
                        continue
                    if self.reach[slot + 1][edge.leave, k + figure.k, a + da, b + db, mask | bits]:
                        key = (chain if slot else edge.base, edge.leave)
                        options[key] = options.get(key, True) and edge.awkward
                out.extend((figure, enter, leave, awkward) for (enter, leave), awkward in options.items())
        return out


    def reachable(self) -> np.ndarray:
        """Boolean array over total K: reachable by some sequence meeting every other constraint.

        A forward pass over the same states, ignoring the K range (the table's K cap is the
        highest K a sequence of ``count`` figures can have).
        """
        s = self.settings
        now = np.zeros(self.shape, dtype=bool)
        now[START, 0, 0, 0, 0] = True
        for slot in range(s.count):
            nxt = np.zeros(self.shape, dtype=bool)
            for k, mask_bits, found in self._classes(slot):
                da, db = int(k == 6), int(k == 5)
                if k > self.k_cap or da > self.a_cap or db > self.b_cap:
                    continue
                for edge in found:
                    for m in range(self.masks):
                        nxt[edge.leave, k:, da:, db:, m | mask_bits] |= now[edge.enters(), : self.k_cap + 1 - k,
                                                                           : self.a_cap + 1 - da,
                                                                           : self.b_cap + 1 - db, m].any(axis=0)
            now = nxt
        a = np.arange(self.a_cap + 1)
        b = np.arange(self.b_cap + 1)
        keep = ((a >= s.k6[0]) & (a <= s.k6[1]))[:, None] & ((b >= s.k5[0]) & (b <= s.k5[1]))[None, :]
        final = now[:, :, :, :, self.masks - 1] & keep[None, None]
        return final.any(axis=(0, 2, 3))


def reachable_k(index: FigureIndex, settings: Settings) -> np.ndarray:
    """Boolean array over total K (index = K) of the totals the other settings allow.

    ``settings.k_min`` and ``k_max`` are ignored. It is what the user is told when the K range
    cannot be met, and what a dialog shows live.
    """
    return Table(index, settings.replace(k_min=0, k_max=6 * settings.count)).reachable()


def explain(index: FigureIndex, settings: Settings) -> str:
    """Why the settings cannot be met: the K range they reach and the first constraint to relax."""

    def fits(candidate: Settings) -> bool:
        return bool(reachable_k(index, candidate)[settings.k_min: settings.k_max + 1].any())

    ks = np.flatnonzero(reachable_k(index, settings))
    reach = f"these settings reach K {ks[0]} to {ks[-1]}" if len(ks) else "these settings reach no K"
    relaxed = [
        ("the required families", settings.replace(require=frozenset())),
        ("the K6 and K5 counts", settings.replace(k6=(0, settings.count), k5=(0, settings.count))),
        ("the USG heights", settings.replace(usg_only=False)),
        ("the exclusions and caps", settings.replace(
            exclude_groups=frozenset(), exclude_numbers=frozenset(), exclude_tags=frozenset(),
            max_figure_k=None, max_figure_duration=None)),
        ("avoiding awkward heights", settings.replace(avoid_awkward=False)),
        ("the spin rule", settings.replace(spins_upwind=False)),
        ("size matching", settings.replace(size_match=False)),
    ]
    advice = next((f"; without {label} they could be met" for label, candidate in relaxed if fits(candidate)), "")
    return f"total K {settings.k_min}-{settings.k_max} is out of reach: {reach}{advice}"


def sample(table: Table, rng: random.Random) -> list[tuple[IndexFigure, int, int, bool]] | None:
    """One sequence as (figure, enter state, leave state, awkward), or None at a repeat or group limit."""
    s = table.settings
    state = (START, 0, 0, 0, 0)
    used: set[str] = set()
    per_group: dict[tuple[str, str], int] = defaultdict(int)
    chosen = []
    totals = {"stall_turn": 0, "spin": 0}
    caps = {"stall_turn": s.max_stall_turns, "spin": s.max_spins}
    before: frozenset[str] = frozenset()  # the no_consecutive tags of the figure before
    for slot in range(s.count):
        kind = s.slot_kind(slot)
        limit = s.max_per_group_centre if kind == "centre" else s.max_per_group_turnaround
        options = [
            c for c in table.candidates(slot, state)
            if c[0].number not in used
            and (limit is None or c[0].group in s.group_limit_exempt or per_group[kind, c[0].group] < limit)
            and not (before & {t for t in s.no_consecutive if has_tag(table.index, c[0], t)})
            and all(caps[f] is None or totals[f] + count_of(table.index, c[0], f) <= caps[f] for f in totals)
        ]
        if not options:
            return None
        if s.weighting == "group":
            groups = sorted({c[0].group for c in options})
            group = groups[rng.randrange(len(groups))]
            options = [c for c in options if c[0].group == group]
        numbers = sorted({c[0].number for c in options})
        number = numbers[rng.randrange(len(numbers))]
        options = sorted((c for c in options if c[0].number == number), key=lambda c: c[1:])
        figure, enter, leave, awkward = options[rng.randrange(len(options))]
        chosen.append((figure, enter, leave, awkward))
        used.add(figure.number)
        before = frozenset(t for t in s.no_consecutive if has_tag(table.index, figure, t))
        for f in totals:
            totals[f] += count_of(table.index, figure, f)
        per_group[kind, figure.group] += 1
        state = (leave, state[1] + figure.k, state[2] + int(figure.k == 6), state[3] + int(figure.k == 5),
                 state[4] | family_mask(figure, table.require))
    return chosen
