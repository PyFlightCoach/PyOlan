"""These primitives map the olan letters onto sequences of loops, lines, stallturns, tailslides and turns

The key outputs of this module are the olan_figs dictionary and the ofig_re regex.

The olan_figs dictionary maps each olan letter onto an instance of OFig.
    The OFig instance contains the elements (OlanEl instances) that make up the figure. 
    The sign of the loopamount value in each OlanEl is selected to form the most basic representation of the figure,
    so with no rolls and upright entry (but possibly requiring inverted exit).

The ofig_re regex combines all the olan letters and matches an olan expression that representing a figure.

"""
from __future__ import annotations

import keyword
import re
from dataclasses import dataclass, field
from typing import Literal


@dataclass
class OlanEl:
    kind: Literal["Loop", "Line", "Spin", "Stallturn", "Tailslide", "Turn"]
    loopamount: float
    canRoll: bool
    direction: int = None
    rolltype: Literal["oi", "io", "o", "i"] = "i"
    turnamount: float = 0
    # a roll slot between two curves with no line drawn (OpenAero's "d=_d="): a
    # roll there is flown on a short line, no roll means no line at all
    bare: bool = False
    # a loop OpenAero draws as a curve, not as a corner (drawn.py): at least one of its
    # drawing characters is 180 degrees or more, or is followed by "=" (makeCorner).
    # How the loop is drawn, not what is flown, so it is left out of comparisons.
    round: bool = field(default=False, compare=False)


def lo(amount: float, canRoll: bool = False, round: bool = False) -> OlanEl:
    return OlanEl("Loop", amount, canRoll, round=round)


def li() -> OlanEl:
    return OlanEl("Line", 0, True)


def sp() -> OlanEl:
    return OlanEl("Spin", -0.25, True)


def ts(direction: int = 1) -> OlanEl:
    return OlanEl("Tailslide", 0.5 * direction, False, direction)


def st() -> OlanEl:
    return OlanEl("Stallturn", 0.5, False)


def tu(rolltype: str, amount: float = 1 / 4) -> OlanEl:
    return OlanEl("Turn", 0, True, None, rolltype, amount)

@dataclass
class OFig:
    name: str
    short_name: str
    chars: str
    oels: list[OlanEl]
    invertable: bool = False
    turnable: int | None = None

    def __post_init__(self):
        # Schedules use the short names as attributes (and a number is appended to
        # repeats), so each must be a Python identifier.
        if not self.short_name.isidentifier() or keyword.iskeyword(self.short_name):
            raise ValueError(
                f"short name {self.short_name!r} of {self.name!r} is not a valid attribute name"
            )

    def pattern(self) -> str:
        if not self.invertable:
            return self.chars
        else:
            return f"{self.chars}|i{self.chars.replace('|', '|i')}"

    def loop_count(self) -> list[float]:
        """get the direction of each line, 0 upwind, 0.25 vertical, 0.5 downwind, 0.75 vdown"""
        angles = []
        for el in self.oels:
            if isinstance(el, lo):
                angles.append(el.amount)
            else:
                if len(angles):
                    angles.append(angles[-1])
                else:
                    angles.append(0)
        return [a % 1 for a in angles]


def create_ofig_dict(ofigs: list[OFig]) -> dict[str, OFig]:
    figs = {}
    for f in ofigs:
        if "|" not in f.chars:
            figs[f.chars] = f
        else:
            for c in f.chars.split("|"):
                figs[c] = f
    return figs



olan_figs = create_ofig_dict(
    [
        OFig("45 Degree Line", "dline", "d", [lo(1 / 8), li(), lo(-1 / 8)], True, -1),
        OFig("Vertical Line", "vline", "v", [lo(1 / 4), li(), lo(-1 / 4)], True, -1),
        OFig("Figure Z", "Z", "z", [lo(3 / 8), li(), lo(-3 / 8)], True, -1),
        OFig(
            "Sharks Tooth",
            "tooth",
            "t",
            [lo(1 / 8), li(), lo(-3 / 8), li(), lo(1 / 4)],
            True,
            -1,
        ),
        OFig(
            "Reverse Sharks Tooth",
            "rtooth",
            "k",
            [lo(1 / 4), li(), lo(-3 / 8), li(), lo(1 / 8)],
            True,
            2,
        ),
        OFig(
            "Z Tooth",
            "ztooth",
            "zt",
            [lo(3 / 8), li(), lo(3 / 8), li(), lo(1 / 4)],
            True,
            -1,
        ),
        OFig(
            "Reverse Z Tooth",
            "rztooth",
            "kz",
            [lo(1 / 4), li(), lo(3 / 8), li(), lo(3 / 8)],
            True,
            -1,
        ),
        OFig("Split S", "spl", "a", [li(), lo(-1 / 2), li()]),
        OFig("Immelman", "imm", "m", [li(), lo(1 / 2), li()]),
        OFig("Loop", "loop", "o", [lo(1, True)], True),
        OFig(
            "Reversing Loop",
            "revloop",
            "ao",
            [li(), lo(3 / 4, True), lo(-1 / 4), li()],
            True,
        ),
        OFig(
            "Square Loop",
            "sql",
            "qo",
            [
                lo(1 / 4),
                OlanEl("Line", 0, False),
                lo(1 / 4),
                li(),
                lo(1 / 4),
                OlanEl("Line", 0, False),
                lo(1 / 4),
            ],
            True,
        ),
        OFig(
            "Square on Corner",
            "sqc",
            "dq",
            [
                lo(1 / 8),
                li(),
                lo(1 / 4),
                OlanEl("Line", 0, False),
                lo(1 / 4),
                li(),
                lo(1 / 4),
                OlanEl("Line", 0, False),
                lo(1 / 8),
            ],
            True,
        ),
        OFig(
            "Octagon Loop",
            "octloop",
            "qq",
            [
                lo(1 / 8),
                OlanEl("Line", 0, False),
                lo(1 / 8),
                OlanEl("Line", 0, False),
                lo(1 / 8),
                OlanEl("Line", 0, False),
                lo(1 / 8),
                OlanEl("Line", 0, False),
                lo(1 / 8),
                OlanEl("Line", 0, False),
                lo(1 / 8),
                OlanEl("Line", 0, False),
                lo(1 / 8),
                OlanEl("Line", 0, False),
                lo(1 / 8),
            ],
            True,
        ),
        OFig("Cuban Eight", "cuban", "cc", 
             [li(), lo(5/8), li(), lo(-3/4), li(), lo(1/8)], 
             True),
        OFig("Half Cuban", "hc", "c", [li(), lo(5 / 8), li(), lo(-1 / 8)], True),
        OFig(
            "Reverse Half Cuban", "rhc", "rc", [lo(1 / 8), li(), lo(-5 / 8), li()], True
        ),
        OFig(
            "Goldfish", "gf", "g", [lo(1 / 8), li(), lo(-3 / 4), li(), lo(1 / 8)], True
        ),
        OFig(
            "Horizontal S", "hS", "ac", [li(), lo(5 / 8), li(), lo(-5 / 8), li()], True
        ),
        OFig("Figure P", "P", "p", [li(), lo(3 / 4, True), li(), lo(1 / 4)], True, -1),
        OFig(
            "Reverse Figure P",
            "rP",
            "rp",
            [lo(1 / 4), li(), lo(3 / 4, True), li()],
            True,
            -2,
        ),
        OFig("Q Loop", "Qloop", "q", [li(), lo(7 / 8, True), li(), lo(1 / 8)], True),
        OFig(
            "Reverse Q Loop",
            "rQloop",
            "rq",
            [lo(1 / 8), li(), lo(7 / 8, True), li()],
            True,
        ),
        OFig(
            "Teardrop",
            "tdrop",
            "y",
            [lo(1 / 8), li(), lo(5 / 8), li(), lo(1 / 4)],
            True,
            -1,
        ),
        OFig(
            "Reverse Teardrop",
            "rtdrop",
            "ry",
            [lo(1 / 4), li(), lo(5 / 8), li(), lo(1 / 8)],
            True,
            2,
        ),
        OFig(
            "Humpty Bump",
            "hump",
            "b",
            [lo(1 / 4), li(), lo(1 / 2), li(), lo(1 / 4)],
            True,
            -1,
        ),
        OFig(
            "Push Humpty",
            "phump",
            "pb",
            [lo(1 / 4), li(), lo(-1 / 2), li(), lo(1 / 4)],
            True,
            -1,
        ),
        OFig(
            "Lay Down Humpty",
            "lhump",
            "db",
            [lo(1 / 8), li(), lo(1 / 2), li(), lo(-1 / 8)],
            True,
        ),
        OFig(
            "Reverse Lay Down Humpty",
            "rlhump",
            "rdb",
            [lo(1 / 8), li(), lo(-1 / 2), li(), lo(-1 / 8)],
            True,
        ),
        OFig(
            "Double Humpty",
            "dhump",
            "bb|bB|Bb",
            [lo(1 / 4), li(), lo(1 / 2), li(), lo(1 / 2), li(), lo(-1 / 4)],
            True,
            -1,
        ),
        OFig(
            "Push Pull Humpty",
            "pdhump",
            "pbb|pbB|pBb",
            [lo(1 / 4), li(), lo(-1 / 2), li(), lo(1 / 2), li(), lo(-1 / 4)],
            True,
            -1,
        ),
        OFig(
            "Pull Push Humpty",
            "dphump",
            "bpb|bpB|Bpb",
            [lo(1 / 4), li(), lo(1 / 2), li(), lo(-1 / 2), li(), lo(-1 / 4)],
            True,
            -1,
        ),
        OFig(
            "Double Push Humpty",
            "ppdhump",
            "pbpb|pbpB|pBpb",
            [lo(1 / 4), li(), lo(-1 / 2), li(), lo(-1 / 2), li(), lo(-1 / 4)],
            True,
            -1,
        ),
        OFig(
            "Hammerhead", "hammer", "h", [lo(1 / 4), li(), st(), li(), lo(1 / 4)], False, -1
        ),
        OFig(
            "45 Entry Hammerhead",
            "hammer45e",
            "dh",
            [lo(1 / 8), li(), lo(1 / 8), li(), st(), li(), lo(1 / 4)],
            False,
            -1,
        ),
        OFig(
            "45 Exit Hammerhead",
            "hammer45x",
            "hd",
            [lo(1 / 4), li(), st(), li(), lo(1 / 8), li(), lo(1 / 8)],
        ),
        OFig(
            "Double 45 Hammerhead",
            "hammer45d",
            "dhd",
            [lo(1 / 8), li(), lo(1 / 8), li(), st(), li(), lo(1 / 8), li(), lo(1 / 8)],
        ),
        OFig(
            "Wheels Down Tailslide",
            "tslide",
            "ta",
            [lo(1 / 4), li(), ts(), li(), lo(1 / 4)],
            False,
            -1,
        ),
        OFig(
            "Canopy Down Tailslide",
            "itslide",
            "ita",
            [lo(1 / 4), li(), ts(-1), li(), lo(1 / 4)],
            False,
            -1,
        ),
        OFig(
            "Figure N",
            "N",
            "n",
            [lo(1 / 4), li(), lo(3 / 8), li(), lo(-3 / 8), li(), lo(-1 / 4)],
            True,
            -1,
        ),
        OFig(
            "Push Figure N",
            "pushN",
            "pn",
            [lo(1 / 4), li(), lo(-3 / 8), li(), lo(3 / 8), li(), lo(-1 / 4)],
            True,
            -1,
        ),
        OFig(
            "Bow Tie",
            "bow",
            "w",
            [lo(1 / 8), li(), lo(-3 / 8), li(), lo(3 / 8), li(), lo(-1 / 8)],
            True,
            4,
        ),
        OFig(
            "Super 8",
            "S8",
            "gg",
            [lo(1 / 8), li(), lo(-3 / 4), li(), lo(3 / 4), li(), lo(-1 / 8)],
            True,
        ),
        OFig("Figure S", "S", "mm", [lo(1 / 2), lo(-1 / 2)], True),
        OFig("Vertical 8", "v8", "oo", [lo(1 / 2), lo(-1), lo(1 / 2)], True),
        OFig("Figure 8", "eight", "ooo", [lo(1), lo(-1)], True),
        OFig(
            "Z Humpty",
            "zhump",
            "zb",
            [lo(3 / 8), li(), lo(1 / 2), li(), lo(1 / 8)],
            True,
        ),
        OFig(
            "Push Z Humpty",
            "pzhump",
            "rzb",
            [lo(3 / 8), li(), lo(-1 / 2), li(), lo(1 / 8)],
            True,
        ),
        OFig(
            "Reverse Z Humpty",
            "rzhump",
            "bz",
            [lo(1 / 8), li(), lo(1 / 2), li(), lo(3 / 8)],
            True,
        ),
        OFig(
            "Reverse Push Z Humpty",
            "rpzhump",
            "rbz",
            [lo(1 / 8), li(), lo(-1 / 2), li(), lo(3 / 8)],
            True,
        ),
        OFig(
            "Z Teardrop",
            "ztdrop",
            "zy",
            [lo(3 / 8), li(), lo(-5 / 8), li(), lo(1 / 4)],
            True,
            -1,
        ),
        OFig(
            "Reverse Z Teardrop",
            "rztdrop",
            "ryz",
            [lo(1 / 4), li(), lo(-5 / 8), li(), lo(3 / 8)],
            True,
            2,
        ),
        OFig("Turn", "turn", "j", [tu("i", 1 / 4)]),
        OFig("Rolling Turn", "rturn", "jo", [tu("o", 1 / 4)]),
        OFig("Rolling Turn", "rturn", "joi", [tu("oi", 1 / 4)]),
        OFig("Rolling Turn", "rturn", "jio", [tu("io", 1 / 4)]),
        OFig("Reverse Loop B", "revloopb", "pp", [li(), lo(1/4), lo(-1/2, True), li(), lo(1/4)], True, -1), 
        OFig("Reverse Loop B Exit", "rrevloopb", "rpp", [lo(1/4), li(), lo(-1/2, True), lo(1/4), li()], True, 2 ),
    ]
)

# OpenAero legacy names and compound field codes. Since Phase D (D10) a figure that
# OpenAero has is built from OpenAero's drawing string (drawn.py), whatever these
# hand-written elements say, and a code OpenAero has no figure for (the compound turns
# jj, jojo, jijo, joji, joj, jjoi, jojio, and bh, ph, pbh) raises in OlanFig.take. The
# entries stay so that the error can name the code. th is OpenAero's point tip, which
# no element flies: it raises too (D11), and its elements here are never built.
olan_figs.update(
    create_ofig_dict(
        [
            OFig("Horizontal S", "hS", "cm", [li(), lo(5 / 8), li(), lo(-5 / 8), li()], True),
            OFig("Reversing Loop", "revloop", "or", [li(), lo(3 / 4, True), lo(-1 / 4), li()], True),
            OFig("Reverse Reversing Loop", "rrevloop", "rao|ro", [li(), lo(1 / 4), lo(-3 / 4, True), li()], True),
            OFig("Double Turn", "dturn", "jj", [tu("i"), tu("i")]),
            OFig("Outside Rolling Turns", "orturns", "jojo", [tu("o"), tu("o")]),
            OFig("Inside Outside Turns", "iorturns", "jijo", [tu("i"), tu("o")]),
            OFig("Outside Inside Turns", "oirturns", "joji", [tu("o"), tu("i")]),
            OFig("Outside Rolling Turn", "orturn", "joj", [tu("o"), tu("i"), tu("o")]),
            OFig("Inside Reversing Turn", "irevturn", "jjoi", [tu("i"), tu("oi", 1 / 2)]),
            OFig("Outside Reversing Turn", "orevturn", "jojio", [tu("o"), tu("io", 1 / 2)]),
            OFig("Double Z", "dblz", "dz", [lo(1 / 8), li(), lo(-1 / 8), lo(3 / 8), li(), lo(-3 / 8)], True),
            OFig("Double Vertical Z", "dblvz", "dvz", [lo(1 / 4), li(), lo(-1 / 4), lo(1 / 4), li(), lo(-1 / 4), lo(1 / 4), li(), lo(-1 / 4)], True),
            OFig("Double Vertical Diamond", "dblvd", "dvd", [lo(1 / 4), li(), lo(-1 / 4), lo(-1 / 4), li(), lo(1 / 4), lo(-1 / 4), li(), lo(1 / 4)], True),
            OFig(
                "Reverse Octagon Loop",
                "roctloop",
                "rqq",
                [
                    lo(1 / 8), OlanEl("Line", 0, False),
                    lo(1 / 8), OlanEl("Line", 0, False),
                    lo(-1 / 8), OlanEl("Line", 0, False),
                    lo(-1 / 8), OlanEl("Line", 0, False),
                    lo(-1 / 8), OlanEl("Line", 0, False),
                    lo(-1 / 8), OlanEl("Line", 0, False),
                    lo(-1 / 8), OlanEl("Line", 0, False),
                    lo(-1 / 8),
                ],
                True,
            ),
            OFig("Extended Vertical Lines", "vlines", "vv", [lo(1 / 4), li(), lo(-1 / 4), li(), lo(1 / 4), li(), lo(-1 / 4)], True),
            OFig("Hat", "hat", "hat", [lo(1 / 4), li(), lo(-1 / 4), li(), lo(1 / 4), li(), lo(-1 / 4)], True),
            OFig("Triangle", "tri", "tri", [lo(1 / 8), li(), lo(3 / 8), li(), lo(-3 / 8), li(), lo(-1 / 8)], True),
            OFig(
                "Extended Immelman",
                "ximm",
                "xm",
                [
                    lo(1 / 8, True),
                    lo(1 / 8, True),
                    lo(1 / 8, True),
                    lo(1 / 8),
                ],
                True,
            ),
            OFig(
                "Extended Split S",
                "xspl",
                "xa",
                [
                    li(),
                    lo(-1 / 2),
                    li(),
                    lo(1 / 2),
                    OlanEl("Line", 0, False),
                    lo(-1 / 2),
                    li(),
                ],
                True,
            ),
            OFig("Loop and Turn", "loopturn", "oj", [lo(1, True), tu("i")], True),
            OFig("Loop and Turn", "loopturn", "oaj", [lo(1, True), li(), lo(-1 / 2), li(), tu("i", 1 / 4)], True),
            OFig("Loop and Turn", "loopturn", "oajj", [lo(1, True), li(), lo(-1 / 2), li(), tu("i", 1 / 2)], True),
            OFig("Loop and Turn", "loopturn", "oajjj", [lo(1, True), li(), lo(-1 / 2), li(), tu("i", 3 / 4)], True),
            OFig("Loop and Turn", "loopturn", "oajjjj", [lo(1, True), li(), lo(-1 / 2), li(), tu("i", 1)], True),
            OFig("Half Barrel Roll", "hbarrel", "aj|mj", [li(), lo(1 / 2), li()], True),
            OFig(
                "Hammer P Loop",
                "hammerp",
                "hp|ph|pbh",
                [lo(1 / 4), li(), st(), li(), lo(3 / 4, True), OlanEl("Line", 0, False)],
                True,
            ),
            OFig("Tip Hammerhead", "tiphammer", "th", [lo(1 / 4), li(), st(), li(), lo(-1 / 4)], True),
            OFig("Humpty Hammerhead", "humphammer", "bh", [lo(1 / 4), li(), lo(1 / 2), li(), st(), li(), lo(1 / 4)], True),
            OFig("Rolling Turnaround", "turnaround", "jw", [tu("o"), tu("i")]),
            OFig("Vertical Cuban", "vcuban", "vc|cv", [lo(1 / 4), li(), lo(5 / 8), li(), lo(-3 / 4), li(), lo(1 / 8)], True),
            OFig(
                "Reverse Cuban",
                "rcuban",
                "rcc",
                [lo(1 / 8), li(), lo(-3 / 4), li(), lo(5 / 8), li()],
                True,
            ),
            OFig(
                "Reverse Cuban Eight",
                "rcubaneight",
                "co",
                [li(), lo(5 / 8), li(), lo(-3 / 4), OlanEl("Line", 0, False), lo(1 / 8)],
                True,
            ),
        ]
    )
)

# A figure can be followed (or preceded) directly by a bare snap or spin with no
# turns digit: "ivis" is the iv downline with a one turn inverted spin, "dif" the
# 45 degree line with a full inverted snap (OpenAero reads a bare f/s as 360
# degrees). The roll characters are kept out of the figure code.
_roll_chars = "if|f|is|s"


ofig_re = re.compile(
    rf"([^a-zA-Z]|{_roll_chars}|^)({'|'.join(sorted((f.pattern() for f in olan_figs.values()), key=len, reverse=True))})([^a-zA-Z]|{_roll_chars}|$)"
)
