"""Build a sequence from a list of catalogue numbers (the generator's output) for the layout.

The generator hands on **numbers** only (plan decision D12): the heights it chose are
information, not locks, so the layout derives its own. ``sequence_from_numbers`` parses each
number's catalogue line with ``parse_f3a_description`` (an Option stays an Option), gives every
figure a unique short name and returns a positioned ``schemas.aresti.Sequence`` ready for
``flightanalysis.layout.layout_sequence``.

The figure index holds measurements only, so the catalogue words are passed in: the rows of a
database ``catalogue_figures`` table, the rulebook fixture ``tests/data/f3a/rulebook_2026.json``
that the tests and the bulk layout script read, or ``load_packaged_catalogue()``, the packaged copy
of that fixture (``pyolan/data/f3a_catalogue.json``, kept equal to it by a test) that the analysis
server uses to lay a generated unknown out before it hands it on.
"""

from __future__ import annotations

import json
from functools import lru_cache
from importlib.resources import files
from collections.abc import Iterable, Mapping, Sequence as Seq
from pathlib import Path

from schemas import aresti as a

from pyolan.f3a import parse_f3a_description

Catalogue = Mapping[str, tuple[str, int]]  # number -> (description text, K)


def catalogue_from_rows(rows: Iterable[Mapping]) -> dict[str, tuple[str, int]]:
    """A catalogue from rows with ``number``, ``text`` and ``k`` (the rulebook fixture's shape)."""
    return {row["number"]: (row["text"], row["k"]) for row in rows}


def load_catalogue(path: str | Path) -> dict[str, tuple[str, int]]:
    """Read a JSON list of ``{"number", "text", "k"}`` rows, for example the rulebook fixture."""
    return catalogue_from_rows(json.loads(Path(path).read_text()))


@lru_cache(maxsize=1)
def load_packaged_catalogue() -> dict[str, tuple[str, int]]:
    """The 2026 catalogue wording packaged with PyOlan (a copy of the rulebook fixture)."""
    return catalogue_from_rows(json.loads(files("pyolan.data").joinpath("f3a_catalogue.json").read_text()))


def sequence_from_numbers(numbers: Seq[str], catalogue: Catalogue, name: str = "unknown",
                          rules: str = "f3a") -> a.Sequence:
    """The sequence of the catalogue figures ``numbers``, in order, positioned first / last.

    Figure ``i`` is named ``m{i}`` (short names must be unique and a number may not repeat in an
    unknown, but this does not rely on that). Raises ``KeyError`` for a number not in the catalogue.
    """
    figures = []
    for i, number in enumerate(numbers):
        try:
            text, k = catalogue[number]
        except KeyError:
            raise KeyError(f"catalogue figure {number!r} is not in the catalogue") from None
        parsed = parse_f3a_description(text, number, k)
        members = parsed.figures if isinstance(parsed, a.Option) else [parsed]
        for member in members:
            member.info = member.info.model_copy(update={"short_name": f"m{i}"})
        figures.append(parsed)
    return a.Sequence(name=name, rules=rules, figures=figures).positioned()
