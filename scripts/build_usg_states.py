"""Build the USG generator's figure states (src/pyolan/data/f3a_usg_states.json).

The official USG generator gives each catalogue figure the entry and exit height of its drawing
(tests/data/f3a/usg_drawings.json, scraped from the USG group drawings by scrape_usg_drawings.py) and
chains figures on equal exit and entry state. Its states are NA, meaning any height, for the rolling
circles (group 22) and reverse knife-edge flight (23.19); the FAI generator sample
(docs/investigations/f3a-unknown-import/faiunknowngenerator-sample.json) shows this for 22.11 and 23.19.
Rulebook numbers Q.8 and Q.9 are the drawings' Q.7 and Q.8.

The file holds ``{"states": {number: [entry, exit] or null}}`` with heights B, M, T; ``null`` is NA.
The generator's ``usg_only`` setting cuts the figure index to these (pyolan/f3a/unknown/usg.py).

    python scripts/build_usg_states.py [--check]

Reads the two local fixtures only.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "tests" / "data" / "f3a"
OUT = ROOT / "src" / "pyolan" / "data" / "f3a_usg_states.json"
HEIGHT = {"low": "B", "middle": "M", "high": "T"}
RULEBOOK_TO_USG = {"Q.8": "Q.7", "Q.9": "Q.8"}
SOURCE = (
    "USG group drawings (tests/data/f3a/usg_drawings.json): entry and exit height of each figure; "
    "null (NA) for the rolling circles and 23.19, as in the FAI generator sample"
)


def is_na(number: str) -> bool:
    return number.startswith("22.") or number == "23.19"


def build() -> dict:
    drawings = {e["number"]: e for e in json.loads((DATA / "usg_drawings.json").read_text())}
    rulebook = json.loads((DATA / "rulebook_2026.json").read_text())
    states = {}
    for row in rulebook:
        number = row["number"]
        drawing = drawings[RULEBOOK_TO_USG.get(number, number)]
        states[number] = None if is_na(number) else [HEIGHT[drawing["entry_height"]], HEIGHT[drawing["exit_height"]]]
    return dict(edition="2026", source=SOURCE, states=states)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--check", action="store_true", help="compare with the packaged file, write nothing")
    args = parser.parse_args(argv)
    text = json.dumps(build(), separators=(",", ":"), ensure_ascii=True) + "\n"
    if args.check:
        same = OUT.exists() and OUT.read_text() == text
        print("states are current" if same else "states differ from the packaged file")
        return 0 if same else 1
    OUT.write_text(text)
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
