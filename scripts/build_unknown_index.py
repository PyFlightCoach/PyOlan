"""Build the F3A unknown generator's figure index (src/pyolan/data/f3a_unknown_index.json).

One entry per catalogue figure (the 2026 rulebook fixture, tests/data/f3a/rulebook_2026.json):
K, group, centre or turnaround, tags, and for each variant (an Option's figures; most entries
have one) the entry and exit attitude, the (entry, exit) height pairs the layout can fly it
with, the template's duration and its extent along the travel axis.

The heights are **ours**: the pairs the layout derived for the figure (FlightAnalysis
``layout.heights``, run by FlightAnalysis ``scripts/figure_heights_catalogue.py run``), read from
its per-entry ``results/*.json``. They are not the heights the rulebook states. Duration and
extent are measured here from the template at the builder's default sizes.

    python scripts/build_unknown_index.py --heights <dir with results/> [--heights <dir>...]
        [--fit-cache <dir>] [--workers N] [--refresh-fit] [--check]

Several ``--heights`` directories are read in order; an entry found in a later one replaces the
earlier (a partial re-derive over a full run). A figure or variant the layout cannot fly at any
height pair is kept with no pairs, and the generator leaves it out.

Fit table (plan D18): per figure and height pair, how far along the box the layout lets the figure
reach at its joins (FlightAnalysis ``layout.reach.figure_reach``: the layout's own linear program
over the sizes it allows), stored as ``fit``. It takes about one second a figure (15 to 30 minutes for
the catalogue on one worker), so each figure's result is cached as ``<fit-cache>/<number>.json`` and
reused; ``--refresh-fit`` recomputes. Without ``--fit-cache`` the index has no ``fit`` and size
matching by fit leaves every figure unconstrained.

Reads local fixtures only (no network, no database). ``--check`` rebuilds and compares with the
packaged file without writing. The interpreter must import the ``pyolan`` under test
(PYTHONPATH=<checkout>/src).
"""

from __future__ import annotations

import argparse
import json
import math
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
VERSION = 2  # 2: per-figure fit (the layout's reach, plan D18)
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



def reach_of(number: str, text: str, k: int, pairs: list[tuple[str, str]]) -> dict:
    """The layout's reach of one catalogue figure at its height ``pairs`` (names such as BTM) as a JSON-able dict.

    ``LTOR`` rows are entry, exit, awkward, approach, exit_min, exit_max.
    """
    from flightanalysis.layout.reach import figure_reach
    from schemas import Heading, Height
    from tuning.builders import load_builder, load_layout

    from pyolan.f3a.unknown import sequence_from_numbers

    sequence = sequence_from_numbers([number], {number: (text, k)})
    wanted = [(Height[a], Height[b]) for a, b in pairs]
    try:
        rows = figure_reach(sequence, load_builder("f3a"), load_layout("f3a"), wind=Heading.LTOR, pairs=wanted)
    except ValueError as error:  # the layout cannot prepare the figure (L.7 and L.8 have no planar member): no reach
        return dict(number=number, LTOR=[], error=str(error))
    return dict(number=number, LTOR=[[r.entry.name, r.exit.name, r.awkward, r.approach_max, r.exit_min, r.exit_max]
                                     for r in rows])


def fit_of(result: dict, kind: str) -> dict:
    """The index's ``fit`` of a figure: pair code (``!`` awkward) -> [approach, exit], rounded the cautious way.

    A centre figure keeps its least exit (rounded up) and a turnaround its greatest (rounded down);
    both keep the approach rounded down, so a join the table accepts fits.
    """
    fit = {}
    for entry, exit, awkward, approach, least, most in result["LTOR"]:
        code = LETTER[entry] + LETTER[exit] + ("!" if awkward else "")
        fit[code] = [math.floor(approach), math.ceil(least) if kind == "centre" else math.floor(most)]
    return fit


def _reach_task(args):
    number, text, k, pairs, path = args
    result = reach_of(number, text, k, pairs)
    path.write_text(json.dumps(result) + "\n")
    return number


def fit_results(rows: list[dict], pairs: dict[str, list[tuple[str, str]]], cache: Path, workers: int,
                refresh: bool) -> dict[str, dict]:
    """The reach result of every catalogue row, computing and caching those missing (in parallel).

    ``pairs`` are the height pairs the layout derived for each figure (the reach is asked at those only).
    """
    cache.mkdir(parents=True, exist_ok=True)
    todo = [(row["number"], row["text"], row["k"], pairs[row["number"]], cache / f"{row['number']}.json") for row in rows
            if refresh or not (cache / f"{row['number']}.json").exists()]
    print(f"fit: {len(rows) - len(todo)} cached, {len(todo)} to compute on {workers} worker(s)", flush=True)
    if workers > 1:
        from concurrent.futures import ProcessPoolExecutor

        with ProcessPoolExecutor(workers) as pool:
            for number in pool.map(_reach_task, todo):
                print(f"  fit {number}", flush=True)
    else:
        for task in todo:
            print(f"  fit {_reach_task(task)}", flush=True)
    return {row["number"]: json.loads((cache / f"{row['number']}.json").read_text()) for row in rows}


def build(heights: list[Path], fit_cache: Path | None = None, workers: int = 1, refresh: bool = False) -> dict:
    from tuning.builders import load_builder

    builder = load_builder("f3a")
    entries = []
    rows = json.loads(FIXTURE.read_text())
    derived = {row["number"]: json.loads(next(d / "results" / f"{row['number']}.json" for d in reversed(heights)
                                              if (d / "results" / f"{row['number']}.json").exists()).read_text())
               for row in rows}
    fits = {}
    if fit_cache is not None:
        pairs = {number: sorted({(pair["entry"], pair["exit"]) for option in result["options"] for pair in option["pairs"]})
                 for number, result in derived.items()}
        fits = fit_results(rows, pairs, fit_cache, workers, refresh)
    for row in rows:
        number = row["number"]
        result = derived[number]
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
        kind = "centre" if positions == {"CENTRE"} else "turnaround"
        entry = dict(number=number, group=group, kind=kind, k=row["k"], tags=tags_of(number, row["text"], variants),
                     variants=variants)
        if fits:
            entry["fit"] = fit_of(fits[number], kind)
        entries.append(entry)
    return dict(version=VERSION, edition="2026", heights_source="+".join(d.name for d in heights), figures=entries)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--heights", type=Path, required=True, action="append",
                        help="directory holding results/<number>.json (repeatable; later ones win)")
    parser.add_argument("--fit-cache", type=Path, help="directory of per-figure reach results (computed when missing)")
    parser.add_argument("--workers", type=int, default=1, help="processes computing missing reach results")
    parser.add_argument("--refresh-fit", action="store_true", help="recompute every cached reach result")
    parser.add_argument("--check", action="store_true", help="compare with the packaged index, write nothing")
    args = parser.parse_args(argv)
    index = build([d.resolve() for d in args.heights], args.fit_cache and args.fit_cache.resolve(), args.workers,
                  args.refresh_fit)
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
