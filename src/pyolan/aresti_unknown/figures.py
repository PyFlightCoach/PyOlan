"""Aresti figures for the unknown generator: catalogue patterns with their roll
positions filled, checked by OpenAero's reading (direction.py) and rules.

A figure is built from one OpenAero catalogue pattern (``openaero_k.json``,
``"+&h&+"``: the entry and exit attitude, the roll positions and the OLAN letters)
and one OLAN roll string per position. Each roll position has a kind (OpenAero's
pattern characters): ``_`` rolls that end where they started (full rolls), ``^``
rolls that end half a roll on (an odd number of half rolls), ``&`` any roll, ``$``
any roll or a spin, ``~`` none (a line). The pattern's ``+`` and ``-`` fix the entry
and exit attitude; rolls on a vertical line turn the heading instead.
"""

from __future__ import annotations

import json
import random
import re
from dataclasses import dataclass, field
from functools import lru_cache
from importlib.resources import files

from ..direction import DirectionState, FigureDirection
from ..openaero_rules import Alert, CheckFigure, RuleSet

MARKERS = "_^&$~"

# Roll elements (OLAN) and their rotation in degrees. Point rolls: "n m" is n
# points of a 1/m roll, so "24" is a 2x4 half roll. "8" alone is 2x8.
ROLLS: dict[str, int] = {
    "4": 90, "2": 180, "3": 270, "1": 360, "5": 450, "6": 540, "7": 630, "9": 720,
    "22": 360, "32": 540, "42": 720,
    "24": 180, "34": 270, "44": 360, "54": 450, "64": 540, "74": 630, "84": 720,
    "8": 90, "48": 180, "68": 270, "88": 360,
}  # fmt: skip
SNAPS: dict[str, int] = {
    "2f": 180, "3f": 270, "f": 360, "5f": 450, "6f": 540, "7f": 630, "9f": 720,
    "2if": 180, "3if": 270, "if": 360, "5if": 450, "6if": 540, "7if": 630, "9if": 720,
}  # fmt: skip
SPINS: dict[str, int] = {
    "s": 360, "5s": 450, "6s": 540, "7s": 630, "9s": 720,
    "is": 360, "5is": 450, "6is": 540, "7is": 630, "9is": 720,
}  # fmt: skip
ELEMENTS: dict[str, int] = {**ROLLS, **SNAPS, **SPINS}


def element_kind(e: str) -> str:
    return "spin" if e in SPINS else "snap" if e in SNAPS else "roll"


def fill_extent(fill: str) -> int:
    """The rotation of a roll position's OLAN, the second element after "," turning
    the other way."""
    if not fill:
        return 0
    total, sign = 0, 1
    for part in re.split(r"([,;])", fill):
        if part == ",":
            sign = -sign
        elif part != ";":
            total += sign * ELEMENTS[part]
    return total


@dataclass(frozen=True)
class Variant:
    """One catalogue pattern."""

    pattern: str
    aresti: str
    k: int
    entry: int  # 0 upright, 180 inverted
    exit: int
    markers: tuple[str, ...]  # kind of each roll position, in OLAN order

    @property
    def family(self) -> str:
        return self.aresti.split(".")[0]

    @property
    def subfamily(self) -> str:
        return ".".join(self.aresti.split(".")[:2])

    def olan(self, fills: tuple[str, ...]) -> str:
        """OLAN for this pattern with fills[i] at roll position i."""
        entry, items, exit_ = _pattern_items(self.pattern)
        out = "-" if entry == "-" else ""
        n = 0
        for it in items:
            if it[0] == "(":
                f = fills[n] if it[1:-1] else ""
                n += 1 if it[1:-1] else 0
                out += f"({f})"
            elif it in MARKERS:
                out += fills[n]
                n += 1
            else:
                out += it
        if not re.search(r"\([^)]+\)", out):
            out = out.replace("()", "")
        if exit_ == "-":
            out += "-"
        return out


def _pattern_items(pattern: str) -> tuple[str, list[str], str]:
    """'+_ao(_)_-' -> entry '+', items ['_', 'ao', '(_)', '_'], exit '-'."""
    entry, body, exit_ = pattern[0], pattern[1:-1], pattern[-1]
    items = re.findall(r"\([_^&$~]?\)|[_^&$~]|[a-zA-Z0-9]+", body)
    if "".join(items) != body:
        raise ValueError(f"cannot read the pattern {pattern}")
    return entry, items, exit_


@lru_cache
def variants() -> tuple[Variant, ...]:
    """Every Aresti catalogue pattern OpenAero has (family 0, its non-Aresti
    figures, left out)."""
    k = json.loads(files("pyolan.data").joinpath("openaero_k.json").read_text())
    out = []
    for vs in k["bases"].values():
        for pattern, aresti, kp, _kg in vs:
            if aresti.startswith("0.") or not re.fullmatch(r"[+-].*[+-]", pattern):
                continue
            try:
                _, items, _ = _pattern_items(pattern)
            except ValueError:
                continue
            markers = tuple(it[1:-1] if it[0] == "(" else it for it in items if it[0] == "(" and len(it) > 2 or it in MARKERS)
            out.append(Variant(pattern, aresti, kp, 0 if pattern[0] == "+" else 180, 0 if pattern[-1] == "+" else 180, markers))
    return tuple(out)


@dataclass
class Built:
    """A built figure: its OLAN and what OpenAero reads from it."""

    variant: Variant
    fills: tuple[str, ...]
    olan: str
    direction: FigureDirection
    alerts: list[Alert] = field(default_factory=list)

    @property
    def k(self) -> int:
        return self.direction.k_powered or 0

    @property
    def aresti(self) -> list[str]:
        return self.direction.aresti

    @property
    def check(self) -> CheckFigure:
        return CheckFigure.from_direction(self.direction)

    @property
    def changes_axis(self) -> bool:
        """Leaves on the other axis (X to Y): a cross-box exit."""
        d = self.direction
        return (d.exit_direction - d.entry_direction) % 180 != 0

    @property
    def reverses(self) -> bool:
        """Leaves flying the other way along the axis it entered on."""
        d = self.direction
        return not self.changes_axis and (d.exit_physical - d.entry_physical) % 360 == 180


def build(variant: Variant, fills: tuple[str, ...]) -> Built | None:
    """The figure, or None when OpenAero does not read it as this pattern with
    these rolls (a correction roll, another pattern, a roll without an aresti
    number)."""
    olan = variant.olan(fills)
    d = DirectionState().figure(olan)
    if not d.resolved or d.k_powered is None or d.corrections or d.pattern != variant.pattern:
        return None
    n_elements = sum(len([p for p in re.split(r"[,;]", f) if p]) for f in fills)
    if len(d.aresti) != 1 + n_elements or d.aresti[0] != variant.aresti:
        return None
    return Built(variant, fills, olan, d)


# The elements a roll position may hold two of. Two-element positions are drawn from
# these only: they are the combinations sequences use (opposite rolls, a snap and a
# roll), and the full product of every element would be thousands per position.
PAIR_ELEMENTS = ("4", "2", "3", "1", "24", "44", "8", "2f", "3f", "f", "2if", "3if", "if")


def slot_fills(marker: str, max_elements: int = 2, spins: bool = True) -> list[str]:
    """The OLAN roll strings tried at a roll position of this kind: none, one
    element or two (Aresti: at most two, a spin only first, two of the same type
    turning opposite ways). The kind's rotation rule is applied (``_`` a whole
    number of rolls, ``^`` a half more); the line decides the rest."""
    if marker == "~":
        return [""]
    singles = list(ROLLS) + list(SNAPS) + (list(SPINS) if marker == "$" and spins else [])
    out = [""] + singles
    if max_elements >= 2:
        firsts = [e for e in PAIR_ELEMENTS] + ([e for e in ("s", "is")] if marker == "$" and spins else [])
        for a in firsts:
            for b in PAIR_ELEMENTS:
                same = element_kind(a) == element_kind(b)
                for sep in (",",) if same else (",", ";"):
                    out.append(f"{a}{sep}{b}")
    if marker == "_":
        out = [f for f in out if fill_extent(f) % 360 == 0]
    elif marker == "^":
        out = [f for f in out if fill_extent(f) % 360 == 180]
    return out


def fill_weight(fill: str) -> float:
    """How often a fill is drawn, before the rules and K: rolls more often than
    snaps, single elements more often than two, plain rolls more often than point
    rolls."""
    if not fill:
        return 1.0
    w = 1.0
    for part in re.split(r"[,;]", fill):
        kind = element_kind(part)
        w *= {"roll": 1.0, "snap": 0.5, "spin": 1.5}[kind]
        if kind == "roll" and len(part) == 2:
            w *= 0.5  # point roll
        if ELEMENTS[part] > 450:
            w *= 0.4  # more than one and a quarter rotations
    if re.search(r"[,;]", fill):
        w *= 0.25
    return w


@dataclass
class FigurePool:
    """The figures a rule set allows, built on demand.

    For each pattern and roll position it keeps the fills that pass the rules
    with the other positions empty (``options``), so a figure is drawn from fills
    that are allowed on their own; the whole figure is checked again."""

    rules: RuleSet
    max_elements: int = 2
    spins: bool = True
    snaps: bool = True
    _options: dict[tuple[str, int], list[tuple[str, Built]]] = field(default_factory=dict)

    def allowed_variants(self) -> list[Variant]:
        return [v for v in variants() if self.rules.allowed(v.aresti) and not v.aresti.startswith("9.")]

    def options(self, v: Variant, slot: int) -> list[tuple[str, Built]]:
        key = (v.pattern, slot)
        if key in self._options:
            return self._options[key]
        out = []
        empty = tuple("" for _ in v.markers)
        for fill in slot_fills(v.markers[slot], self.max_elements, self.spins):
            if not self.snaps and "f" in fill:
                continue
            fills = empty[:slot] + (fill,) + empty[slot + 1:]
            b = build(v, fills)
            if b is None:
                continue
            alerts = [a for a in self.rules.figure_alerts(b.check) if a.kind not in ("minperfig",)]
            # an empty position may be filled elsewhere: only rolls on this
            # position are judged here
            if alerts and fill:
                continue
            out.append((fill, b))
        self._options[key] = out
        return out

    def sample(self, v: Variant, rng: random.Random, density: float = 0.6, tries: int = 30,
               k_range: tuple[float, float] | None = None) -> Built | None:
        """A random figure of the pattern that passes the rules (and has K in
        k_range when given). density is the chance an optional roll position gets
        a roll."""
        if not all(self.options(v, slot) for slot in range(len(v.markers))):
            return None
        for _ in range(tries):
            fills = []
            for slot in range(len(v.markers)):
                names = [f for f, _ in self.options(v, slot)]
                if "" in names and (len(names) == 1 or rng.random() > density):
                    fills.append("")
                    continue
                pick = [f for f in names if f] or names
                fills.append(rng.choices(pick, weights=[fill_weight(f) for f in pick])[0])
            b = build(v, tuple(fills))
            if b is None:
                continue
            if k_range is not None and not (k_range[0] <= b.k <= k_range[1]):
                continue
            b.alerts = self.rules.figure_alerts(b.check)
            if not b.alerts:
                return b
        return None
