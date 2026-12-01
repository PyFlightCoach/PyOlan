"""F3A families, lettered groups L and M (turnaround humpty bumps).

Conventions decided per family (checked against the USG drawings):

- shape: the humpty bump of a turnaround is entry, a 1/4 loop up, a vertical upline,
  a 1/2 loop that carries on forwards over the top, a vertical downline and a 1/4
  loop out *backwards* (the exit heads the opposite way to the entry). In the loops'
  sense that is 1/4, then 1/2 and 1/4 the other way. Group L starts at the bottom;
  group M ("from top") is its mirror image about the entry height (down first). The two
  vertical lines are equal (one shared ``line_length``), so the figure finishes at the
  height it started.
- the rolls are "<roll> up" and "<roll> down", centred on the vertical lines (as for
  group 18). The up line is the one flown upwards: the first from the bottom, the
  second from the top. L names both; M.1 and M.2 only roll the down line.
- ``(pull, pull, push)``: the stated pull or push of each loop is passed to the loop
  clause (steps.Loop.pull), so the figure is only built if the stated rolls make
  the loops as stated, and the loop and roll directions follow from that.
- a quarter roll (1/4, 3/4, 3/4pt) on the first vertical line leaves the wings vertical in
  the figure plane. The half loop that follows is then an ordinary pulled or pushed loop,
  not a knife-edge loop (owner, catalogue review 2026-12-01: "a pull or push over the top,
  so it goes crossbox"): a pitch loop about the wing, which lies along the box, so the
  figure moves across the box over the top (``steps.CrossLoop``) and the second line is
  displaced from the first. The pull or push is the one stated for that loop; whether it
  goes in or out follows from the first roll's direction, the pilot's choice. The second
  roll (a quarter too) levels the wings again for the loop out, which is pulled or pushed
  as stated and checked as usual. The roll directions are one mirror option.
- where the text gives alternatives for the half loop across the box ("pull, pull, push,
  or pull, push, push": L.7, L.8) the figure is an Option of two figures, one per
  alternative, in the order written: pull against push cannot be a combination parameter.
  Alternatives for a loop that is not across the box are left to the pilot.
- ``with roll options, (half roll up or 1/4 roll up and down)`` (L.11, L.12): an
  Option with one figure for each choice; the roll on the up line only, or the same
  roll on both lines. The quarter rolls make the half loop one pulled across the box (the
  words give no pull or push; owner: "a pull over the top"); the half roll's is in the
  plane and left to the pilot. The quarter-roll figure exits as it entered (the USG list).
"""

from __future__ import annotations

import re
from dataclasses import replace
from fractions import Fraction

import schemas.positioning as p

from ..rolls import OlanRoll
from .errors import F3AParseError
from .rolls import is_quarter, require_roll
from .steps import Clause, CrossLoop, Entry, Exit, Line, Loop, Roll

from .families import Modifiers, family  # isort: skip

_PULLS_RE = re.compile(r"^(?:pull|push)(?:, (?:or )?(?:pull|push))*$")
_UP_DOWN_RE = re.compile(r"^(?P<roll>.+?) (?P<dir>up|down)$")
_BOTH_RE = re.compile(r"^(?P<roll>.+?) up and down$")
_BRACKET_RE = re.compile(r"\(([^()]*)\)")


def _pull_alternatives(group: str) -> list[list[bool]]:
    """``pull, pull, push`` or ``pull, pull, push, or pull, push, push`` -> for each
    alternative the pull (True) or push (False) of each of the three loops."""
    alternatives = [part.strip(" ,") for part in re.split(r",? or (?=pull|push)", group)]
    triples = []
    for alternative in alternatives:
        words = [w.strip() for w in alternative.split(",")]
        if len(words) != 3 or any(w not in ("pull", "push") for w in words):
            raise F3AParseError(f"humpty bump: expected three pulls or pushes, got {group!r}")
        triples.append([w == "pull" for w in words])
    return triples


def _pull_spec(triples: list[list[bool]]) -> list[bool | None]:
    """For each loop True (pulled), False (pushed) or None (the alternatives differ)."""
    first = triples[0]
    return [first[i] if all(t[i] == first[i] for t in triples) else None for i in range(3)]


def _humpty(
    name: str,
    mods: Modifiers,
    up: OlanRoll | None,
    down: OlanRoll | None,
    pulls: list[bool | None],
) -> list[Clause]:
    sense = -1 if mods.start == "top" else 1
    # path angle after the first loop and after the half loop (the two vertical lines)
    first_line = Fraction(1, 4) * sense % 1
    second_line = Fraction(-1, 4) * sense % 1
    rolls = {"up": up, "down": down}
    first, second = ("down", "up") if mods.start == "top" else ("up", "down")
    # a quarter roll leaves the wings vertical: the half loop is then a pulled or pushed
    # loop across the box, not a knife-edge loop
    across_box = is_quarter(rolls[first])
    if across_box and pulls[1] is None:
        raise F3AParseError(f"{name}: the half loop across the box needs a pull or a push")
    clauses: list[Clause] = [
        Entry(mods.entry),
        Loop(Fraction(1, 4), sense=sense, pull=pulls[0]),
        Line(frozenset({first_line}), label="first line"),
    ]
    if rolls[first] is not None:
        clauses.append(Roll(rolls[first]))
    if across_box:
        clauses.append(CrossLoop(pull=pulls[1]))
    else:
        clauses.append(Loop(Fraction(1, 2), sense=-sense, pull=pulls[1]))
    clauses.append(Line(frozenset({second_line}), label="second line"))
    if rolls[second] is not None:
        clauses.append(Roll(rolls[second]))
    clauses += [Loop(Fraction(1, 4), sense=-sense, pull=pulls[2]), Exit(mods.exit)]
    return clauses


@family("humpty bump with roll options")
def humpty_bump_options(name: str, mods: Modifiers, phrases: list[str]) -> list[list[Clause]]:
    text = ", ".join(phrases)
    if mods.start is not None or mods.first or mods.entry_form:
        raise F3AParseError(f"{name}: no start height expected")
    if not (match := re.fullmatch(r"\((?P<options>[^()]+)\)", text)):
        raise F3AParseError(f"{name}: expected '(<roll> up or <roll> up and down)', got {text!r}")
    choices = match.group("options").split(" or ")
    if len(choices) != 2:
        raise F3AParseError(f"{name}: expected two roll options, got {text!r}")
    figures: list[list[Clause]] = []
    for choice in choices:
        if both := _BOTH_RE.match(choice):
            roll = require_roll(both.group("roll"))
            rolls = (roll, roll)
        elif (up := _UP_DOWN_RE.match(choice)) and up.group("dir") == "up":
            rolls = (require_roll(up.group("roll")), None)
        else:
            raise F3AParseError(f"{name}: unexpected roll option {choice!r}")
        if is_quarter(rolls[0]):
            # the half loop goes across the box, pulled over the top; the words give no pulls
            # or pushes for the loops, so the exit attitude (the entry's, as the drawing and
            # the USG list have it) decides the direction of the second roll
            figures.append(_humpty(name, replace(mods, exit=mods.exit or mods.entry), *rolls, [None, True, None]))
        else:
            figures.append(_humpty(name, mods, *rolls, [None, None, None]))
    return figures


def turnaround_humpty_bump(name: str, mods: Modifiers, phrases: list[str]) -> list[Clause] | list[list[Clause]]:
    """Groups L and M: ``Humpty bump (pull, pull, push) half roll up, 2/4pt roll down``,
    ``Humpty bump from top, half roll down (push, push, push)``."""
    text = ", ".join(phrases)
    triples: list[list[bool]] | None = None
    for group in _BRACKET_RE.findall(text):
        if not _PULLS_RE.match(group) and not re.match(r"^(?:pull|push)", group):
            raise F3AParseError(f"{name}: unexpected {group!r}")
        if triples is not None:
            raise F3AParseError(f"{name}: the pulls and pushes are given twice")
        triples = _pull_alternatives(group)
    if triples is None:
        raise F3AParseError(f"{name}: the pull or push of each loop is missing")
    text = _BRACKET_RE.sub(" ", text)
    rolls: dict[str, OlanRoll] = {}
    for phrase in (part.strip() for part in text.split(",")):
        if not phrase:
            continue
        if phrase == "inverted exit":  # M.10; "exit inverted" is a shared modifier
            mods.exit = p.Orientation.INVERTED
            continue
        if not (match := _UP_DOWN_RE.match(phrase)) or match.group("dir") in rolls:
            raise F3AParseError(f"{name}: unexpected {phrase!r}, expected a roll up or down")
        rolls[match.group("dir")] = require_roll(match.group("roll"))
    required = {"down"} if mods.start == "top" else {"up", "down"}
    if not required <= set(rolls):
        raise F3AParseError(f"{name}: expected a roll {' and '.join(sorted(required))}, got {phrases!r}")
    pulls = _pull_spec(triples)
    up, down = rolls.get("up"), rolls.get("down")
    first = down if mods.start == "top" else up
    if is_quarter(first) and pulls[1] is None:
        # the half loop across the box is pulled or pushed: one figure for each alternative
        choices = list(dict.fromkeys(t[1] for t in triples))
        return [_humpty(name, mods, up, down, [pulls[0], choice, pulls[2]]) for choice in choices]
    return _humpty(name, mods, up, down, pulls)
