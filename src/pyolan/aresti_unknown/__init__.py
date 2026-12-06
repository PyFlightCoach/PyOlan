"""Generated unknown sequences for the Aresti disciplines (IAC, CIVA, IMAC).

The F3A generator is pyolan.f3a.unknown; this one builds figures from OpenAero's
catalogue with rolls, under OpenAero's rules for the class (pyolan.openaero_rules).
"""

from .generate import (
    GENERATOR_VERSION,
    GeneratedFigure,
    GeneratedSequence,
    InfeasibleError,
    generate_unknown,
)
from .rules import PRESETS, Settings, presets

__all__ = [
    "GENERATOR_VERSION",
    "GeneratedFigure",
    "GeneratedSequence",
    "InfeasibleError",
    "PRESETS",
    "Settings",
    "generate_unknown",
    "presets",
]
