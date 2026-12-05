"""Build the F3A unknown generator's figure index (src/pyolan/data/f3a_unknown_index.json).

One entry per catalogue figure (the 2026 rulebook fixture, tests/data/f3a/rulebook_2026.json):
K, group, centre or turnaround, tags, and for each variant (an Option's figures; most entries
have one) the entry and exit attitude, the (entry, exit) height pairs the layout can fly it
with, the template's duration and its extent along the travel axis.

The heights are **ours**: the pairs the layout derived for the figure (FlightAnalysis
``layout.heights``, run by FlightAnalysis ``scripts/figure_heights_catalogue.py run``), read from
its per-entry ``results/*.json``. They are not the heights the rulebook states. Duration and
extent are measured here from the template at the builder's default sizes.

    python scripts/build_unknown_index.py --heights <dir with results/> [--heights <dir>...] [--check]

Several ``--heights`` directories are read in order; an entry found in a later one replaces the
earlier (a partial re-derive over a full run). A figure or variant the layout cannot fly at any
height pair is kept with no pairs, and the generator leaves it out.

Reads local fixtures only (no network, no database). ``--check`` rebuilds and compares with the
packaged file without writing. The interpreter must import the ``pyolan`` under test
(PYTHONPATH=<checkout>/src).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import geometry as g
import numpy as np
import schemas.positioning as p
from flightdata import State
from schemas import aresti as a

from pyolan.f3a import parse_f3a_description

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "data" / "f3a" / "rulebook_2026.json"
INDEX = ROOT / "src" / "pyolan" / "data" / "f3a_unknown_index.json"
VERSION = 1
LETTER = {"BTM": "B", "MID": "M", "TOP": "T"}
ATT = {p.Orientation.UPRIGHT: "U", p.Orientation.INVERTED: "I"}


def tags_of(number: str, text: str, variants: list[dict]) -> list[str]:
    """Tags read from the catalogue words (``spin`` also marks J.38-45, whose spin is the entry)."""
    low = text.lower()
    tags = {
        "spin": "spin" in low,
        "stall_turn": "stall turn" in low,
        "knife_edge": "knife" in low,
        "snap": "snap" in low,
        "rolling": "roll" in low,
        "inverted_entry": any(v["entry"] == "I" for v in variants),
    }
    return sorted(tag for tag, present in tags.items() if present)


def measure(fig: a.Figure, builder) -> tuple[float, float]:
    """(duration in seconds, extent along the travel axis in metres) of the template at default sizes."""
    mdef = builder.create_mdef(fig)
    for name in mdef.mps.data:
        if name.startswith("roll_option"):
            mdef.mps.data[name].defaul = 0
    itrans = g.Transformation(g.Euler(fig.info.start.orientation, 0, p.Heading.RTOL), g.P0())
    templates = mdef.create().create_template(itrans)
    tp = State.stack(templates, "element")
    return float(tp.t[-1] - tp.t[0]), float(np.ptp(tp.pos.x))


def pair_code(pair: dict) -> str:
    return LETTER[pair["entry"]] + LETTER[pair["exit"]] + ("!" if pair["awkward"] or pair["out_of_box"] > 0 else "")


def build(heights: list[Path]) -> dict:
    from tuning.builders import load_builder

    builder = load_builder("f3a")
    entries = []
    for row in json.loads(FIXTURE.read_text()):
        number = row["number"]
        result = json.loads(next(d / "results" / f"{number}.json" for d in reversed(heights)
                                 if (d / "results" / f"{number}.json").exists()).read_text())
        parsed = parse_f3a_description(row["text"], number, row["k"])
        figures = parsed.figures if isinstance(parsed, a.Option) else [parsed]
        if len(figures) != len(result["options"]):
            raise SystemExit(f"{number}: {len(figures)} figures but {len(result['options'])} derived options")
        variants = []
        for fig, option in zip(figures, result["options"]):
            seconds, extent = measure(fig, builder)
            variants.append(dict(
                entry=ATT[fig.info.start.orientation],
                exit=ATT[fig.info.end.orientation],
                pairs=[pair_code(pair) for pair in option["pairs"]],
                duration=round(seconds, 1),
                extent=round(extent),
                position=fig.info.position.name,
            ))
        positions = {v.pop("position") for v in variants}
        if len(positions) != 1:
            raise SystemExit(f"{number}: variants differ in position {positions}")
        group = number.split(".")[0]
        entries.append(dict(
            number=number,
            group=group,
            kind="centre" if positions == {"CENTRE"} else "turnaround",
            k=row["k"],
            tags=tags_of(number, row["text"], variants),
            variants=variants,
        ))
    return dict(version=VERSION, edition="2026", heights_source="+".join(d.name for d in heights), figures=entries)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--heights", type=Path, required=True, action="append",
                        help="directory holding results/<number>.json (repeatable; later ones win)")
    parser.add_argument("--check", action="store_true", help="compare with the packaged index, write nothing")
    args = parser.parse_args(argv)
    index = build([d.resolve() for d in args.heights])
    text = json.dumps(index, separators=(",", ":"), ensure_ascii=True) + "\n"
    if args.check:
        same = INDEX.read_text() == text
        print("index is current" if same else "index differs from the packaged file")
        return 0 if same else 1
    INDEX.write_text(text)
    print(f"wrote {INDEX} ({len(index['figures'])} figures)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
