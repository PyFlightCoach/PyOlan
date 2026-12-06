"""Generate F3A unknowns by seed and lay each out in-process; write one JSON line per seed.

    python scripts/layout_generated_unknowns.py --seeds 1-20 [--settings '{"avoid_awkward": false}']
        [--out DIR] [--max-seconds 600]

For each seed: ``generate_unknown`` (FAI preset, ``--settings`` laid over it as Settings fields),
``sequence_from_numbers`` from the rulebook fixture, then ``flightanalysis.layout.layout_sequence``
with the F3A builder and layout settings, starting from the builder (as the client does) and the
wind left to right, with the layout free to choose its own heights (the generator's heights are
information only, plan D12). The result file ``unknowns-<first>-<last>.jsonl`` in ``--out``
(default ``<cwd>/.test-artifacts/generated-unknowns``) has per seed: seed, numbers, success,
warnings, errors, seconds, and the exception if the layout raised. Nothing is written to tracked
source. A layout takes about 4-10 s on success and 30 s or more on failure, so keep batches small
(a batch of 20 is a few minutes) and cap memory, for example
``systemd-run --user --scope -p MemoryMax=3G``. A failure becomes a regression case from its
numbers list, not its seed (a later index or generator version draws other numbers).

Reads local fixtures only (no network, no database). The interpreter must import the ``pyolan``
under test (PYTHONPATH=<checkout>/src).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import traceback
from collections import Counter
from pathlib import Path

from pyolan.f3a.unknown import Settings, UnknownGenerator, load_catalogue, sequence_from_numbers

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "data" / "f3a" / "rulebook_2026.json"
SET_FIELDS = {"group_limit_exempt", "require", "exclude_groups", "exclude_numbers", "exclude_tags", "no_consecutive"}


def parse_seeds(text: str) -> list[int]:
    """``1-20``, ``5``, or a comma list of both (``1-5,9``)."""
    seeds: list[int] = []
    for part in text.split(","):
        low, _, high = part.partition("-")
        seeds.extend(range(int(low), int(high or low) + 1))
    return seeds


def make_settings(text: str | None) -> Settings:
    changes = json.loads(text) if text else {}
    for name in changes:
        if name in SET_FIELDS:
            changes[name] = frozenset(changes[name])
        elif name in ("k6", "k5"):
            changes[name] = tuple(changes[name])
    return Settings(**changes)


def lay_out(sequence, builder, layout_settings, wind):
    from flightanalysis.layout import layout_sequence

    return layout_sequence(sequence, builder, layout_settings, start="builder", wind=wind)


def named(message: str, numbers) -> str:
    """The layout names figures ``m<i>`` (position in the sequence); say the catalogue number instead."""
    return re.sub(r"\bm(\d+)\b", lambda m: f"{numbers[int(m[1])]}@{m[1]}" if int(m[1]) < len(numbers) else m[0], message)


def row_of(seed: int, unknown, result, seconds: float, raised: str | None) -> dict:
    numbers = list(unknown.numbers)
    row = dict(seed=seed, numbers=numbers, seconds=round(seconds, 1))
    if result is None:
        return row | dict(success=False, warnings=[], errors=[], exception=raised)
    return row | dict(
        success=bool(result.success),
        warnings=[named(str(w), numbers) for w in result.warnings],
        errors=[named(str(e), numbers) for e in result.report["errors"]],
        exception=None,
    )


def shape(message: str) -> str:
    """A message without its figure and its numbers, to count kinds of error."""
    return re.sub(r"[-+]?\d+(\.\d+)?", "#", re.sub(r"^\S+@\d+( option \d+)?: ", "", message))[:70]


def summarise(rows: list[dict]) -> str:
    ok = sum(r["success"] for r in rows)
    lines = [f"{ok} of {len(rows)} laid out; {sum(r['seconds'] for r in rows):.0f} s in all"]
    failures = [r for r in rows if not r["success"]]
    for r in failures:
        why = r["exception"] or "; ".join(r["errors"][:2]) or "layout reported no success and no error"
        lines.append(f"  seed {r['seed']:>6}  {r['seconds']:>5.1f} s  {why[:150]}")
    errors = Counter(shape(e) for r in failures for e in r["errors"])
    if errors:
        lines.append("error kinds: " + "; ".join(f"{n} x {k}" for k, n in errors.most_common(5)))
    figures = Counter(e.split("@")[0] for r in failures for e in r["errors"] if "@" in e.split(":")[0])
    if figures:
        lines.append("figures named in errors: " + ", ".join(f"{k} ({n})" for k, n in figures.most_common(8)))
    warnings = Counter(shape(w) for r in rows for w in r["warnings"])
    if warnings:
        lines.append("warnings: " + "; ".join(f"{n} x {k}" for k, n in warnings.most_common(5)))
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--seeds", default="1-20", help="for example 1-20 or 3,7,10-12")
    parser.add_argument("--settings", help='JSON of Settings fields, for example \'{"avoid_awkward": false}\'')
    parser.add_argument("--out", type=Path, default=Path.cwd() / ".test-artifacts" / "generated-unknowns")
    parser.add_argument("--max-seconds", type=float, default=900, help="stop starting new layouts after this long")
    parser.add_argument("--catalogue", type=Path, default=FIXTURE)
    args = parser.parse_args(argv)

    from schemas import Heading
    from tuning.builders import load_builder, load_layout

    seeds = parse_seeds(args.seeds)
    generator = UnknownGenerator(make_settings(args.settings))
    catalogue = load_catalogue(args.catalogue)
    builder, layout_settings = load_builder("f3a"), load_layout("f3a")
    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / f"unknowns-{seeds[0]}-{seeds[-1]}.jsonl"

    rows, began = [], time.perf_counter()
    with path.open("w") as out:
        for seed in seeds:
            if time.perf_counter() - began > args.max_seconds:
                print(f"time budget of {args.max_seconds:.0f} s reached before seed {seed}")
                break
            unknown = generator.generate(seed)
            start, result, raised = time.perf_counter(), None, None
            try:
                sequence = sequence_from_numbers(unknown.numbers, catalogue, name=f"seed {seed}")
                result = lay_out(sequence, builder, layout_settings, Heading.LTOR)
            except Exception as ex:  # a layout that raises is a failure to record, not to stop on
                raised = f"{type(ex).__name__}: {ex}"
                traceback.print_exc(file=sys.stderr)
            row = row_of(seed, unknown, result, time.perf_counter() - start, raised)
            rows.append(row)
            out.write(json.dumps(row) + "\n")
            out.flush()
            print(f"seed {seed:>6} {'ok  ' if row['success'] else 'FAIL'} {row['seconds']:>5.1f} s", flush=True)
    print(f"\n{path}\n{summarise(rows)}")
    return 0 if rows and all(r["success"] for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
