"""The Aresti unknown generator: a seeded sequence of catalogue figures with rolls,
for IAC, CIVA and IMAC classes, that passes OpenAero's rules for the class.

    from pyolan.aresti_unknown import Settings, generate_unknown
    result = generate_unknown(Settings(rules="IAC", category="Advanced", seed=3))
    result.olan        # the sequence, OLAN as OpenAero reads it
    result.figures     # each figure: OLAN, aresti numbers, K, attitudes

How it works. Figures are drawn one at a time, in flight order. Each figure enters
in the attitude the one before it left in, starts and ends on the main axis, and is
drawn from a family (by weight), a sub-family and a catalogue pattern, with its
roll positions filled from what the rules allow on that line. A figure must keep
the sequence able to finish: its K leaves the rest of the K range reachable, it
does not use a base figure or roll the rules forbid repeating, a group with a
maximum (snaps, spins ...) is not exceeded, and when the figures left are needed
for a group with a minimum (two snaps, a spin ...) it adds to one. A sequence that
runs into a dead end is dropped and drawn again; the seed fixes the whole draw.
OpenAero's whole-sequence check (pyolan.openaero_rules) is the last step, so a
returned sequence has no rule alerts.
"""

from __future__ import annotations

import random
import re
import time
from dataclasses import asdict, dataclass, field
from functools import lru_cache

from ..direction import DirectionState
from ..openaero_rules import Alert, CheckFigure, RuleSet, load_ruleset
from .figures import Built, FigurePool, Variant
from .rules import Settings

GENERATOR_VERSION = 1

# Additional figures (CIVA Free Unknown 2.3.1.4 c): plain linking figures, by entry
# attitude. They turn back (half turn, Immelmann) or change the attitude (half roll).
LINKERS: dict[int, tuple[str, ...]] = {0: ("2j", "m2", "2-"), 180: ("-2j-", "-m2-", "-2")}


class InfeasibleError(ValueError):
    """No sequence found for the settings."""


@dataclass
class GeneratedFigure:
    olan: str
    aresti: list[str]
    k: int
    entry: str  # upright or inverted
    exit: str
    reverses: bool  # turns back along the axis
    additional: bool = False
    letter: str = ""  # CIVA figure letter, L for an additional


@dataclass
class GeneratedSequence:
    olan: str
    figures: list[GeneratedFigure]
    total_k: int  # figures, without additionals
    additional_k: int  # the K the rules give the additionals together
    settings: dict
    seed: int
    attempts: int
    generator_version: int = GENERATOR_VERSION
    alerts: list[str] = field(default_factory=list)

    @property
    def count(self) -> int:
        return sum(1 for f in self.figures if not f.additional)


def _attitude(a: int) -> str:
    return "upright" if a == 0 else "inverted"


@lru_cache(maxsize=16)
def _pool(section: tuple[str, str, str], max_elements: int, snaps: bool, spins: bool) -> FigurePool:
    return FigurePool(load_ruleset(*section), max_elements=max_elements, spins=spins, snaps=snaps)


_HORIZONTAL = re.compile(r"^9\.([1-8]\.3|(9|10)\.(3|8))\.")


def _unlinked_off_horizontal(b: Built) -> bool:
    """A position with two elements on a line that is not horizontal."""
    for pos in b.direction.check_line.split(" ")[1:]:
        parts = re.split(r"[,;]", pos)
        if len(parts) > 1 and not all(_HORIZONTAL.match(p) for p in parts):
            return True
    return False


class _Draw:
    """One attempt at a sequence."""

    def __init__(self, s: Settings, rules: RuleSet, pool: FigurePool, rng: random.Random,
                 deadline: float = float("inf")):
        self.s, self.rules, self.pool, self.rng = s, rules, pool, rng
        self.deadline = deadline
        self.attitude = 0
        self.run = 0  # figures in a row that did not turn back
        self.k = 0
        self.figures: list[tuple[Built | None, str, bool]] = []  # (figure, olan, additional)
        self.group_count: dict[str, int] = {}
        self.element_count: dict[tuple[str, str], int] = {}

    # ---- limits -------------------------------------------------------------
    def _group_matches(self, b: Built) -> list[tuple[str, str]]:
        out = []
        for el in b.aresti:
            for name, g in self.rules.cat_groups.items():
                if name == "k":
                    continue
                m = g.regex.match(el)
                if m:
                    out.append((name, m.group(0)))
        return out

    def _fits(self, b: Built, remaining: int) -> bool:
        s = self.s
        if b.changes_axis and not s.cross_box:
            return False
        if not b.reverses and self.run + 1 > s.max_through_run:
            return False
        if s.unlinked_horizontal_only and _unlinked_off_horizontal(b):
            return False
        if b.variant.aresti in s.exclude_numbers:
            return False
        matches = self._group_matches(b)
        counts = dict(self.group_count)
        elements = dict(self.element_count)
        for name, el in matches:
            g = self.rules.cat_groups[name]
            counts[name] = counts.get(name, 0) + 1
            if g.max is not None and counts[name] > g.max:
                return False
            elements[(name, el)] = elements.get((name, el), 0) + 1
            if g.repeat is not None and elements[(name, el)] > g.repeat:
                return False
        # groups with a minimum: the figures left after this one must be able to
        # make up what is still missing (one group per figure at least)
        missing = sum(
            max(0, g.min - counts.get(name, 0))
            for name, g in self.rules.cat_groups.items()
            if g.min and name not in ("k", "basefig", "basefigex11")
        )
        return missing <= remaining - 1

    def _k_window(self, remaining: int) -> tuple[float, float, float]:
        """The K this figure may have, and the K it aims at."""
        s, rules = self.s, self.rules
        kg = rules.cat_groups.get("k")
        fig_min = max(v for v in (s.figure_k_min, kg.minperfig if kg else None, 1) if v is not None)
        caps = [v for v in (s.figure_k_max, kg.maxperfig if kg else None) if v is not None]
        fig_max = min(caps) if caps else 90
        k_min = s.k_min if s.k_min is not None else (kg.min if kg and kg.min else None)
        k_max = s.k_max if s.k_max is not None else (kg.max if kg and kg.max else None)
        rest = remaining - 1
        lo, hi = fig_min, fig_max
        if k_min is not None:
            lo = max(lo, k_min - self.k - rest * fig_max)
        if k_max is not None:
            hi = min(hi, k_max - self.k - rest * fig_min)
        if k_min is not None and k_max is not None:
            aim = ((k_min + k_max) / 2 - self.k) / remaining
        else:
            aim = (fig_min + fig_max) / 2 if caps else fig_min * 1.4
        return lo, hi, aim

    # ---- drawing ------------------------------------------------------------
    def _candidates(self) -> list[Variant]:
        s = self.s
        out = []
        for v in self.pool.allowed_variants():
            if v.entry != self.attitude:
                continue
            if v.family in s.exclude_families or v.subfamily in s.exclude_families:
                continue
            if s.family_weights.get(v.family, 0) <= 0:
                continue
            out.append(v)
        return out

    def _pick_variant(self, cands: list[Variant]) -> Variant:
        rng = self.rng
        fams: dict[str, dict[str, list[Variant]]] = {}
        for v in cands:
            fams.setdefault(v.family, {}).setdefault(v.subfamily, []).append(v)
        names = sorted(fams)
        fam = rng.choices(names, weights=[self.s.family_weights.get(f, 0) for f in names])[0]
        sub = rng.choice(sorted(fams[fam]))
        return rng.choice(fams[fam][sub])

    def figure(self, remaining: int, tries: int = 300) -> Built | None:
        lo, hi, aim = self._k_window(remaining)
        if lo > hi:
            return None
        cands = self._candidates()
        if not cands:
            return None
        rng = self.rng
        # aim near the K the rest of the sequence needs, widen if that fails
        bands = [(max(lo, aim * 0.7), min(hi, aim * 1.3)), (lo, hi)]
        for band in bands:
            if band[0] > band[1]:
                continue
            for _ in range(tries // len(bands)):
                if time.monotonic() > self.deadline:
                    return None
                v = self._pick_variant(cands)
                b = self.pool.sample(v, rng, density=self.s.roll_density, tries=4, k_range=band)
                if b is not None and self._fits(b, remaining):
                    return b
        return None

    def add(self, b: Built) -> None:
        self.figures.append((b, b.olan, False))
        self.k += b.k
        self.attitude = b.variant.exit
        self.run = 0 if b.reverses else self.run + 1
        for name, el in self._group_matches(b):
            self.group_count[name] = self.group_count.get(name, 0) + 1
            self.element_count[(name, el)] = self.element_count.get((name, el), 0) + 1

    def add_linker(self) -> None:
        opts = list(LINKERS[self.attitude])
        if self.run >= self.s.max_through_run:
            opts = [o for o in opts if DirectionState().figure(o).exit_physical == 180]
        olan = self.rng.choice(opts)
        d = DirectionState().figure(olan)
        self.figures.append((None, olan, True))
        self.attitude = d.exit_attitude
        self.run = 0 if (d.exit_physical - d.entry_physical) % 360 == 180 else self.run + 1


def _letters(rules: RuleSet, n: int) -> list[str]:
    return list(rules.figure_letters[:n]) if rules.figure_letters else []


def sequence_text(figures: list[GeneratedFigure]) -> str:
    """OLAN for the sequence, with figure letters as OpenAero writes them."""
    parts = []
    for f in figures:
        if f.letter:
            parts.append(f'"@{f.letter}"')
        parts.append(f.olan)
    return " ".join(parts)


def generate_unknown(settings: Settings | None = None) -> GeneratedSequence:
    """A sequence for the settings (a preset class when fields are None). Raises
    InfeasibleError when none is found in settings.max_attempts draws."""
    s = (settings or Settings()).resolved()
    seed = s.seed if s.seed is not None else random.SystemRandom().randrange(2**31)
    rng = random.Random(seed)
    rules = load_ruleset(*s.section)
    pool = _pool(s.section, s.max_elements or 2, s.snaps, s.spins)
    n = s.count
    _check_k_bounds(s, rules, pool, n)
    started = time.monotonic()
    if rules.additional_max:
        a_min = s.additionals_min if s.additionals_min is not None else 1
        a_max = s.additionals_max if s.additionals_max is not None else rules.additional_max
    else:
        a_min = a_max = 0
    for attempt in range(1, s.max_attempts + 1):
        if time.monotonic() - started > s.max_seconds:
            raise InfeasibleError(
                f"no {s.rules} {s.category} sequence of {n} figures found in {s.max_seconds:.0f} s "
                f"({attempt - 1} draws); widen the K range or allow more figures or rolls"
            )
        draw = _Draw(s, rules, pool, rng, started + s.max_seconds)
        n_add = rng.randint(a_min, a_max) if a_max else 0
        gaps = set(rng.sample(range(1, n), min(n_add, n - 1))) if n_add else set()
        ok = True
        for i in range(n):
            if i in gaps:
                draw.add_linker()
            b = draw.figure(n - i)
            if b is None:
                ok = False
                break
            draw.add(b)
        if not ok:
            continue
        out = _result(draw, rules, s, seed, attempt)
        if out is not None:
            return out
    raise InfeasibleError(
        f"no {s.rules} {s.category} sequence of {n} figures found in {s.max_attempts} draws; "
        "widen the K range or allow more figures or rolls"
    )


def _check_k_bounds(s: Settings, rules: RuleSet, pool: FigurePool, n: int) -> None:
    """Refuse at once a K range no sequence of n figures can reach: every figure
    has at least the smallest base K of the class (rolls only add)."""
    kg = rules.cat_groups.get("k")
    floor = min((v.k for v in pool.allowed_variants()), default=0)
    if kg is not None and kg.minperfig:
        floor = max(floor, kg.minperfig)
    if s.figure_k_min:
        floor = max(floor, s.figure_k_min)
    k_max = s.k_max if s.k_max is not None else (kg.max if kg and kg.max else None)
    if k_max is not None and n * floor > k_max:
        raise InfeasibleError(
            f"{n} figures of {s.rules} {s.category} have at least K {n * floor}, above the maximum {k_max}"
        )
    cap = kg.maxperfig if kg and kg.maxperfig else None
    if s.figure_k_max:
        cap = min(cap, s.figure_k_max) if cap else s.figure_k_max
    if cap is not None and s.k_min is not None and n * cap < s.k_min:
        raise InfeasibleError(
            f"{n} figures of at most K {cap} cannot reach the minimum K {s.k_min}"
        )


def _result(draw: _Draw, rules: RuleSet, s: Settings, seed: int, attempt: int) -> GeneratedSequence | None:
    letters = iter(_letters(rules, s.count))
    figs: list[GeneratedFigure] = []
    checks: list[CheckFigure] = []
    state = DirectionState()
    for b, olan, additional in draw.figures:
        d = state.figure(olan)
        if d.entry_conflict is not None or not d.resolved:
            return None
        letter = ("L" if additional else next(letters, "")) if rules.figure_letters else ""
        figs.append(
            GeneratedFigure(
                olan, list(d.aresti), d.k_powered or 0, _attitude(d.entry_attitude), _attitude(d.exit_attitude),
                (d.exit_physical - d.entry_physical) % 360 == 180 and (d.exit_direction - d.entry_direction) % 180 == 0,
                additional, letter,
            )
        )
        checks.append(CheckFigure.from_direction(d, additional=additional))
    text = sequence_text(figs)
    alerts: list[Alert] = rules.check(checks, text)
    if alerts:
        return None
    total = sum(f.k for f in figs if not f.additional)
    if s.k_min is not None and total < s.k_min or s.k_max is not None and total > s.k_max:
        return None
    n_add = sum(f.additional for f in figs)
    return GeneratedSequence(
        text, figs, total, rules.additional_k if n_add else 0, _settings_dict(s), seed, attempt,
    )


def _settings_dict(s: Settings) -> dict:
    d = asdict(s)
    d["exclude_families"] = list(s.exclude_families)
    d["exclude_numbers"] = list(s.exclude_numbers)
    return d
