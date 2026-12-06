"""Settings and presets of the Aresti unknown generator (IAC, CIVA, IMAC).

The figure and roll limits of each class come from OpenAero's rules
(pyolan.openaero_rules), with IAC rule 24 added in our own rule sections. The
presets give the sequence settings the rules do not: how many figures, and the K
range the generator aims at inside the rules' limits.
"""

from __future__ import annotations

from dataclasses import dataclass, field, fields, replace

DISCIPLINES = ("IAC", "CIVA", "IMAC")

# Family weights: how likely each Aresti family is when a figure is drawn (a family
# first, then a sub-family of it, then a figure, each among those still possible).
FAMILY_WEIGHTS: dict[str, float] = {"1": 1.5, "2": 0.5, "3": 0.5, "5": 1.0, "6": 0.5, "7": 1.5, "8": 2.5}


@dataclass(frozen=True)
class Settings:
    """What to generate. Fields left None take the preset of the class."""

    rules: str = "IAC"  # IAC, CIVA or IMAC
    category: str = "Advanced"
    # the OpenAero programme the rules come from (CIVA Unknown1 to 3)
    programme: str | None = None
    count: int | None = None  # figures, additionals not counted
    k_min: int | None = None  # total K of the figures (additionals not counted)
    k_max: int | None = None
    figure_k_min: int | None = None  # each figure, on top of the rules' limits
    figure_k_max: int | None = None
    # additional figures (CIVA Free Unknown, 1 to 4); None: the rules' number
    additionals_min: int | None = None
    additionals_max: int | None = None
    # roll positions: the chance an optional position gets a roll, and at most how
    # many elements one position holds
    roll_density: float = 0.6
    max_elements: int | None = None  # None: 2, or the preset's
    # two-element roll positions only on horizontal lines (IAC Advanced 24.6.2)
    unlinked_horizontal_only: bool | None = None
    snaps: bool = True
    spins: bool = True
    exclude_families: tuple[str, ...] = ()  # "6" or "8.6"
    exclude_numbers: tuple[str, ...] = ()  # catalogue numbers "8.5.2.1"
    family_weights: dict[str, float] = field(default_factory=lambda: dict(FAMILY_WEIGHTS))
    # box: every figure starts and ends on the main axis; at most this many figures
    # in a row that do not turn back
    cross_box: bool = False
    max_through_run: int = 2
    seed: int | None = None
    max_attempts: int = 400
    max_seconds: float = 30.0  # give up after this long (InfeasibleError)

    def resolved(self) -> "Settings":
        """The settings with the preset filled in."""
        preset = PRESETS.get((self.rules.upper(), self.category.title()))
        if preset is None:
            raise ValueError(f"no unknown preset for {self.rules} {self.category}")
        out = self
        for f in fields(Preset):
            if f.name in ("section",):
                continue
            if getattr(out, f.name, None) is None and getattr(preset, f.name) is not None:
                out = replace(out, **{f.name: getattr(preset, f.name)})
        if out.programme is None:
            out = replace(out, programme=preset.programme)
        return out

    @property
    def section(self) -> tuple[str, str, str]:
        s = self.resolved()
        return (s.rules.upper(), s.category.title(), s.programme)


@dataclass(frozen=True)
class Preset:
    programme: str
    count: int
    k_min: int | None
    k_max: int | None
    additionals_min: int | None = None
    additionals_max: int | None = None
    max_elements: int | None = None
    unlinked_horizontal_only: bool | None = None


PRESETS: dict[tuple[str, str], Preset] = {
    # IAC 2026 rule 24.6.1: figures 6-12, 10-14, 10-14 and K at most 175, 275, 400.
    # The aim is the top fifth of the K allowed. Intermediate: no unlinked rolls;
    # Advanced: unlinked rolls on horizontal lines only (24.6.2).
    ("IAC", "Intermediate"): Preset("Unknown-Rulebook", 10, 145, 175, max_elements=1),
    ("IAC", "Advanced"): Preset("Unknown-Rulebook", 12, 235, 275, unlinked_horizontal_only=True),
    ("IAC", "Unlimited"): Preset("Unknown-Rulebook", 12, 340, 400),
    # CIVA Free Unknown: 10 figures and 1 to 4 additionals (2.3.1.4); K per figure
    # comes from the rules, no total K
    ("CIVA", "Intermediate"): Preset("Unknown1", 10, None, None, 1, 2),
    ("CIVA", "Advanced"): Preset("Unknown1", 10, None, None, 1, 2),
    ("CIVA", "Unlimited"): Preset("Unknown1", 10, None, None, 1, 2),
    # IMAC: up to 15 figures (rule 16.3), no K rule; the user chose 10 figures and K
    # around the 2026 and 2027 knowns with about 10 % to spare (2026-12-06):
    # Sportsman 219-234, Intermediate 303-317, Advanced 363-385, Unlimited 462-508
    ("IMAC", "Sportsman"): Preset("Unknown", 10, 195, 260),
    ("IMAC", "Intermediate"): Preset("Unknown", 10, 270, 350),
    ("IMAC", "Advanced"): Preset("Unknown", 10, 325, 425),
    ("IMAC", "Unlimited"): Preset("Unknown", 10, 415, 560),
    ("IMAC", "Invitational"): Preset("Unknown", 10, 460, 620),
}


def presets() -> dict[str, list[str]]:
    """The classes each discipline offers."""
    out: dict[str, list[str]] = {}
    for rules, cat in PRESETS:
        out.setdefault(rules, []).append(cat)
    return out
