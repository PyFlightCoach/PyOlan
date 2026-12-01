"""Default sizes of an F3A catalogue figure that let every line hold its rolls.

A figure's template is built from the default values of its size parameters (``line_length``,
``loop_radius``). Its geometry is written so that the figure closes and is symmetric: the
lines of a Cuban eight are ``2*loop_radius`` long, the base of a triangular loop
``line_length*1.4142``, the top line of an hourglass ``0.7071*(line_length-2*loop_radius)``.
Those relations hold only while no ``max`` in an element's expression takes its floor: the
pads either side of the rolls on a line are at least 20 m (FlightAnalysis ``pad``), the top
line of an hourglass at least 10 m. When the rolls need more room than the nominal length, the
pads stretch the line and the figure no longer closes (a Cuban eight with 2/4 point rolls
exits 21 m below its entry at the builder's defaults), so its centre marks are not on its
axis.

``fit_sizes`` raises the size parameters until no floor is taken: for each ``max`` that takes
its floor, the parameter that raises the nominal value fastest is raised by as much as it
needs. The result is the figure's own defaults (``Figure.ndmps``); the flown sizes are
measured from the flight as before.
"""

from __future__ import annotations

import functools
from dataclasses import fields, is_dataclass

from schemas import aresti as a

SIZE_PARAMETERS = ("line_length", "loop_radius")
STEP = 1.0  # metres, to measure how a nominal value changes with a size parameter
MARGIN = 0.5  # metres above the floor, so rounding does not leave a floor taken
ITERATIONS = 20


@functools.cache
def builder():
    """The F3A builder (Tuning), loaded once."""
    from tuning.builders import load_builder

    return load_builder("f3a")


def _maxes(opp, found: list) -> list:
    """Every ``max`` in an element property expression."""
    from flightanalysis.definition.operations.funopp import FunOpp
    from flightanalysis.definition.operations.operation import Opp

    if isinstance(opp, FunOpp) and opp.opp == "max":
        found.append(opp)
    if isinstance(opp, Opp) and is_dataclass(opp):
        for f in fields(opp):
            value = getattr(opp, f.name, None)
            for item in value if isinstance(value, list | tuple) else [value]:
                if isinstance(item, Opp):
                    _maxes(item, found)
    return found


def _value(x, mps) -> float:
    return float(x(mps)) if callable(x) else float(x)


def _floors(maxes: list, mps) -> list[tuple[object, float]]:
    """The ``max`` expressions that take their floor, with how far the nominal value is below it."""
    out = []
    for m in maxes:
        short = _value(m.b, mps) - _value(m.a, mps)
        if short > 1e-6:
            out.append((m, short))
    return out


def fit_sizes(fig: a.Figure, start: dict[str, float] | None = None) -> dict[str, float]:
    """The size parameters (``start`` overriding the builder's defaults) that the figure needs.

    Returns only the parameters that changed from ``start`` (or from the defaults).
    """
    b = builder()
    mdef = b._create_mdef(fig.model_copy(update=dict(ndmps=fig.ndmps | (start or {}))))
    mps = mdef.mps
    params = [k for k in SIZE_PARAMETERS if k in mps.data]
    if not params:
        return {}
    initial = {k: float(mps.data[k].defaul) for k in params}
    maxes = [m for ed in mdef.eds for prop in ed.props.values() for m in _maxes(prop, [])]

    for _ in range(ITERATIONS):
        floors = _floors(maxes, mps)
        if not floors:
            break
        m, short = max(floors, key=lambda x: x[1])
        gains = {}
        for k in params:
            base = _value(m.a, mps)
            mps.data[k].defaul += STEP
            gains[k] = (_value(m.a, mps) - base) / STEP
            mps.data[k].defaul -= STEP
        k, gain = max(gains.items(), key=lambda x: x[1])
        if gain <= 1e-9:
            break  # no size parameter lengthens this line: its floor is part of its design
        mps.data[k].defaul += (short + MARGIN) / gain

    return {k: round(float(mps.data[k].defaul), 1) for k in params if float(mps.data[k].defaul) > initial[k] + 1e-6}
