"""Build how often a figure contains a manoeuvre that should not be repeated too much in one unknown
(src/pyolan/data/f3a_similar_counts.json).

A figure may hold more than one: Figure N (26.1-26.4) and Figure H (28.1-28.4) each hold two stall turns.
The counts are read from the parsed figures (``parse_f3a_description``), not the words: Figure M
(16.1-16.6) holds two stall turns that its words do not mention. A stall turn element is one stall turn
(the most any member of an Option has); a figure with a spin element holds one spin (an opposite spin
is still one manoeuvre). Only non-zero counts are stored.
The generator's ``max_stall_turns`` and ``max_spins`` settings cap the totals over a sequence
(pyolan/f3a/unknown/similar.py).

    python scripts/build_similar_counts.py [--check]

Reads the local fixture only. The interpreter must import the ``pyolan`` under test (PYTHONPATH=<checkout>/src).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "data" / "f3a" / "rulebook_2026.json"
OUT = ROOT / "src" / "pyolan" / "data" / "f3a_similar_counts.json"


def counts_of(text: str, number: str, k: int) -> dict[str, int]:
    from schemas import aresti as a

    from pyolan.f3a import parse_f3a_description

    parsed = parse_f3a_description(text, number, k)
    figures = parsed.figures if isinstance(parsed, a.Option) else [parsed]
    kinds = [[e.kind for e in figure.elements if hasattr(e, "kind")] for figure in figures]
    found = {
        "stall_turn": max(row.count("stallturn") for row in kinds),
        "spin": int(any("spin" in row for row in kinds)),
    }
    return {name: n for name, n in found.items() if n}


def build() -> dict:
    counts = {}
    for row in json.loads(FIXTURE.read_text()):
        if found := counts_of(row["text"], row["number"], row["k"]):
            counts[row["number"]] = found
    return dict(edition="2026", source="counts of stall turn and spin elements of the parsed 2026 catalogue", counts=counts)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--check", action="store_true", help="compare with the packaged file, write nothing")
    args = parser.parse_args(argv)
    text = json.dumps(build(), separators=(",", ":"), ensure_ascii=True) + "\n"
    if args.check:
        same = OUT.exists() and OUT.read_text() == text
        print("counts are current" if same else "counts differ from the packaged file")
        return 0 if same else 1
    OUT.write_text(text)
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
