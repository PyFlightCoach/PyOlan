"""OpenAero's sequence rule checks (js/rulesWorker.js, loadRules and checkRules).

OpenAero checks a sequence against the rules of a competition programme: which
catalogue figures and roll elements are allowed, the limits on the rolls of each
figure (conversions and rules), and the sequence limits (number of figures, K,
snaps, repeats ...). The rule files are committed as OpenAero's rules worker reads
them (``data/openaero_rules.json``, written by ``tools/openaero/export-rules.js``).

This is a port of the worker, not a reinterpretation: the same sections, ``more=``
chaining, groups, conversions and rules, in the same order, with the same quirks.
The alert texts are shorter than OpenAero's (they are for a generator and for
tests, not for a pilot), and the free (un)known figure letter and reference
sequence checks are left out (they need OpenAero's form).

    rules = load_ruleset("CIVA", "Unlimited", "Unknown1")
    figs = [CheckFigure.from_direction(DirectionState().figure(t)) for t in tokens]
    alerts = rules.check(figs)

A figure is described by its check line (``FigureDirection.check_line``): the base
figure's aresti number, then a space before every roll position, the roll elements
joined by ";" (same direction) or "," (opposite), "0.0.0.0" for an empty position.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, replace
from functools import lru_cache
from importlib.resources import files
from typing import Iterable

# Aresti catalogue rules OpenAero always checks (rulesWorker.js, top of checkRules)
_UNLINKED_ROLLS = re.compile(
    r"[,; ](9\.[1-8]\.[0-9.]*;9\.[1-8]\.)|(9\.(9|10)\.[0-9.]*;9\.(9|10))|(9\.1[12]\.[0-9.]*;9\.1[12])"
)
_ADDITIONALS = re.compile(r"^(connectors|additionals)=([0-9]+)/([0-9]+)")


# Rule sections of our own, in OpenAero's syntax, after OpenAero's files: rulebook
# limits OpenAero does not check. Each section lists its lines, then continues with
# one OpenAero section (more= jumps and does not come back). Source: IAC Contest
# Rules 2026 Rev C, rule 24.5.2 (all categories) and 24.6 (by category); see
# docs/plans/aresti-unknown-generator.md in FCScoreFuture.
_IAC_ALL = (
    "group-hor8=^7\\.8\\.[1-8]\\.",
    "hor8-name=horizontal 8 (7.8.1 to 7.8.8)",
    "snap-maxperfig=1",  # 24.5.2 a
    "hor8-max=1",  # 24.5.2 b
    "spin-max=1",  # 24.5.2 c
)
FCSCORE_RULES: tuple[str, ...] = (
    "[IAC Intermediate Unknown-Rulebook]",
    *_IAC_ALL,
    "more=IAC Intermediate Unknown",
    "[IAC Advanced Unknown-Rulebook]",
    *_IAC_ALL,
    "more=IAC Advanced Unknown",
    # 24.6.1 and 24.6.2: Unlimited, with CIVA's Unlimited unknown figures and roll
    # limits (24.6.2 has the same opposite roll table)
    "[IAC Unlimited Unknown-Rulebook]",
    *_IAC_ALL,
    "basefig-min=10",
    "basefig-max=14",
    "k-max=400",
    "snap-max=6",
    "isnap-max=4",
    "osnap-max=4",
    "group-vsnap=^9\\.(9|10)\\.[16]\\.",
    "vsnap-name=vertically climbing flick(s)",
    "vsnap-min=1",
    "basefig-repeat=1",
    "roll-repeat=1",
    "snap-repeat=1",
    "spin-repeat=1",
    # CIVA allows two flicks in up to two figures; IAC one in every figure
    "final:snap-maxperfig=1",
    "more=CIVA Unlimited Unknownbase",
)


@lru_cache
def rule_lines() -> tuple[str, ...]:
    """All rule lines, in the order OpenAero concatenates the files, then ours."""
    data = json.loads(files("pyolan.data").joinpath("openaero_rules.json").read_text())
    lines: list[str] = []
    for name in data["source"]["order"]:
        lines.extend(data["files"][name])
    lines.extend(FCSCORE_RULES)
    return tuple(_sanitize(line) for line in lines)


def _sanitize(line: str) -> str:
    return re.sub(r"\s\s+", " ", line.replace("\t", " ")).strip()


def _js_regex(pattern: str) -> re.Pattern:
    """A JavaScript regex as Python's: the rules only use the common subset."""
    return re.compile(pattern)


def _js_replacement(replace: str) -> str:
    """JavaScript $1 references as Python's."""
    return re.sub(r"\$(\d)", r"\\g<\1>", replace.replace("\\", "\\\\"))


@dataclass
class Group:
    regex: re.Pattern
    min: int | None = None
    max: int | None = None
    repeat: int | None = None
    totrepeat: int | None = None
    minperfig: int | None = None
    maxperfig: int | None = None
    name: str = ""


@dataclass
class Conversion:
    regex: re.Pattern
    replace: str
    full_figure: bool


@dataclass
class Rule:
    conv: str
    less: int | None = None
    total_less: int | None = None
    regex: re.Pattern | None = None
    why: str = ""


@dataclass
class CheckFigure:
    """One figure as the rules worker sees it."""

    aresti: list[str]
    k: list[int]
    check_line: str
    additional: bool = False
    olan: str = ""

    @property
    def total_k(self) -> int:
        return sum(self.k)

    @staticmethod
    def from_direction(d, additional: bool = False, k: list[int] | None = None) -> "CheckFigure":
        """From a FigureDirection. The rules only use the K of the whole figure, so a
        figure's K is given as one number on its base when the per-element K is not."""
        if k is None:
            k = [d.k_powered or 0] + [0] * (len(d.aresti) - 1)
        return CheckFigure(list(d.aresti), k, d.check_line, additional, d.token)


@dataclass(frozen=True)
class Alert:
    kind: str  # notAllowed, rule, min, max, repeat, minperfig, maxperfig, ...
    message: str
    figures: tuple[int, ...] = ()  # 1-based figure numbers, additionals not counted
    group: str = ""

    def __str__(self) -> str:
        figs = f"({','.join(map(str, self.figures))}) " if self.figures else ""
        return figs + self.message


@dataclass
class RuleSet:
    """The rules of one programme, as loadRules leaves them."""

    description: str
    allow_cat: dict[str, list[str]] = field(default_factory=dict)
    cat_groups: dict[str, Group] = field(default_factory=dict)
    fig_groups: dict[str, Group] = field(default_factory=dict)
    rules: dict[str, Rule] = field(default_factory=dict)
    def_rules: list[str] = field(default_factory=list)
    convs: dict[str, list[Conversion]] = field(default_factory=dict)
    additional_max: int = 0
    additional_k: int = 0
    floating_point: int = 0
    k_rules: dict[str, int] = field(default_factory=dict)  # figure K set by the rules
    figure_letters: str = ""
    seq_checks: dict[str, re.Pattern] = field(default_factory=dict)
    _conv_cache: dict[tuple[str, str], str] = field(default_factory=dict, repr=False)
    _figure_cache: dict[tuple[str, int], tuple[Alert, ...]] = field(default_factory=dict, repr=False)

    # ---- per figure -----------------------------------------------------------
    def allowed(self, aresti: str) -> bool:
        return not self.allow_cat or aresti in self.allow_cat

    def figure_alerts(self, fig: CheckFigure, nr: int = 1) -> list[Alert]:
        """The alerts of one (not additional) figure: catalogue rules, allowed
        elements, the base figure's rules and per figure group limits."""
        key = (fig.check_line, fig.total_k)
        cached = self._figure_cache.get(key)
        if cached is None:
            cached = tuple(self._figure_alerts(fig))
            if len(self._figure_cache) < 200_000:
                self._figure_cache[key] = cached
        return [replace(a, figures=(nr,)) if a.figures else a for a in cached]

    def _figure_alerts(self, fig: CheckFigure, nr: int = 1) -> list[Alert]:
        alerts = catalogue_alerts(fig, nr)
        k_fig = fig.total_k
        group_fig: dict[str, list[str]] = {}
        for el in fig.aresti:
            for name, g in self.cat_groups.items():
                if name == "k":
                    continue
                m = g.regex.match(el)
                if m:
                    group_fig.setdefault(name, []).append(m.group(0))
            if self.allow_cat and el not in self.allow_cat:
                alerts.append(Alert("notAllowed", f"{el} not allowed", (nr,)))
        for name, matched in group_fig.items():
            g = self.cat_groups[name]
            if g.minperfig and len(matched) < g.minperfig:
                alerts.append(Alert("minperfig", f"minimum {g.minperfig} {g.name or name} per figure", (nr,), name))
            if g.maxperfig and len(matched) > g.maxperfig:
                alerts.append(Alert("maxperfig", f"maximum {g.maxperfig} {g.name or name} per figure", (nr,), name))
        if self.allow_cat:
            alerts.extend(self._base_rules(fig, nr))
        k = self.cat_groups.get("k")
        if k is not None:
            if k.minperfig is not None and k_fig < k.minperfig:
                alerts.append(Alert("minperfig", f"minimum K {k.minperfig} per figure", (nr,), "k"))
            if k.maxperfig is not None and k_fig > k.maxperfig:
                alerts.append(Alert("maxperfig", f"maximum K {k.maxperfig} per figure", (nr,), "k"))
        return alerts

    def _convert_element(self, conv: str, part: str) -> str:
        key = (conv, part)
        out = self._conv_cache.get(key)
        if out is None:
            out = part
            for c in self.convs.get(conv, []):
                if not c.full_figure:  # full figure conversions: allow-defrules only
                    out = c.regex.sub(c.replace, out)
            self._conv_cache[key] = out
        return out

    def _convert(self, conv: str, check: list[str]) -> list[str]:
        """Every conversion of conv applied to each element in turn (the result
        depends on the element alone, so it is cached)."""
        return [p if p in (" ", ",", ";") else self._convert_element(conv, p) for p in check]

    def _apply(self, rule: Rule, check: list[str], line: str) -> int:
        """How many times the rule is broken (OpenAero alerts once for every roll
        position over a "<" limit). check is the converted roll array, line the
        converted check line (for regex rules)."""
        if rule.regex is not None:
            return int(bool(rule.regex.search(line)))
        if rule.less is not None:
            total, broken = 0, 0
            for i in range(len(check) - 1, -1, -1):
                if check[i][:1].isdigit():
                    total += int(re.match(r"\d+", check[i]).group(0))
                if check[i] == " " or i == 0:
                    broken += total >= rule.less
                    total = 0
            return broken
        if rule.total_less is not None:
            total = sum(int(re.match(r"\d+", c).group(0)) for c in check if c[:1].isdigit())
            return int(total >= rule.total_less)
        return 0

    def _base_rules(self, fig: CheckFigure, nr: int) -> list[Alert]:
        alerts: list[Alert] = []
        full = fig.check_line
        base = full.split(" ")[0]
        if base not in self.allow_cat or (self.allow_cat[base][:1] == [""]):
            return alerts
        # the rolls only, split with the separators kept
        line = re.sub(r"^[0-9.]* ?", "", full, count=1)
        check_array = [p for p in re.split(r"([ ,;])", line)]
        exclude: list[str] = []
        check_line = line  # carried from rule to rule, as in OpenAero
        for rule_name in self.allow_cat[base]:
            if rule_name.startswith("^"):
                if ":" not in rule_name:
                    exclude.append(rule_name[1:])
                continue
            name, _, pos = rule_name.partition(":")
            check = list(check_array)
            if pos:
                # JavaScript compares the position loosely: a malformed one
                # ("2MAX540:2", a missing ";" in rules-imac.js) never matches
                want = int(pos) if pos.isdigit() else None
                roll_nr, check = 1, []
                for ca in check_array:
                    if roll_nr == want:
                        if ca == " ":
                            break
                        check.append(ca)
                    elif ca == " ":
                        roll_nr += 1
            rule = self.rules.get(name)
            if rule is None:
                continue
            if rule.conv:
                check = self._convert(rule.conv, check)
                check_line = "".join(check)
            for _ in range(self._apply(rule, check, check_line)):
                alerts.append(Alert("rule", rule.why or name, (nr,), name))
        for def_rule in self.def_rules:
            rule = self.rules.get(def_rule)
            if rule is None:
                continue
            name = def_rule.split(":")[0]
            if name in exclude:
                exclude.remove(name)
                continue
            check = list(check_array)
            if rule.conv and rule.conv in self.convs:
                convs = self.convs[rule.conv]
                if convs and convs[0].full_figure:
                    check_line = full
                    for c in convs:
                        check_line = c.regex.sub(c.replace, check_line)
                else:
                    check = self._convert(rule.conv, check)
                    check_line = "".join(check)
            for _ in range(self._apply(rule, check, check_line)):
                alerts.append(Alert("rule", rule.why or name, (nr,), name))
        return alerts

    # ---- sequence -------------------------------------------------------------
    def check(self, figures: Iterable[CheckFigure], text: str = "") -> list[Alert]:
        """All alerts of a sequence (figures in flight order, additionals marked)."""
        alerts: list[Alert] = []
        group_match: dict[str, list[tuple[str, int]]] = {}
        k_total = 0
        additionals = 0
        nr = 0
        for fig in figures:
            if not fig.aresti:
                continue
            if fig.additional:
                alerts.extend(catalogue_alerts(fig, nr + 1))
                additionals += 1
                continue
            nr += 1
            k_total += fig.total_k
            alerts.extend(self.figure_alerts(fig, nr))
            for el in fig.aresti:
                for name, g in self.cat_groups.items():
                    if name == "k":
                        continue
                    m = g.regex.match(el)
                    if m:
                        group_match.setdefault(name, []).append((m.group(0), nr))
            for name, g in self.fig_groups.items():
                for m in g.regex.finditer(fig.check_line):
                    group_match.setdefault(name, []).append((m.group(0), nr))
        if additionals and self.additional_max:
            k_total += self.additional_k
        k = self.cat_groups.get("k")
        if k is not None:
            if k.min is not None and k_total < k.min:
                alerts.append(Alert("min", f"minimum total K {k.min}", (), "k"))
            if k.max is not None and k_total > k.max:
                alerts.append(Alert("max", f"maximum total K {k.max}", (), "k"))
        for name, g in list(self.cat_groups.items()) + list(self.fig_groups.items()):
            if name == "k":
                continue
            matched = group_match.get(name, [])
            label = g.name or name
            if g.max is not None and len(matched) > g.max:
                alerts.append(Alert("max", f"maximum {g.max} {label}", _figs(matched), name))
            if g.min is not None and len(matched) < g.min:
                alerts.append(Alert("min", f"minimum {g.min} {label}", (), name))
            if g.repeat is not None or g.totrepeat is not None:
                by: dict[str, list[tuple[str, int]]] = {}
                for m in matched:
                    by.setdefault(m[0], []).append(m)
                if g.repeat is not None:
                    for el, ms in by.items():
                        if len(ms) > g.repeat:
                            alerts.append(Alert("repeat", f"{el} repeated ({label})", _figs(ms), name))
                if g.totrepeat is not None:
                    reps = [ms for ms in by.values() if len(ms) > 1]
                    if len(reps) > g.totrepeat:
                        alerts.append(Alert("totrepeat", f"too many repeats ({label})", (), name))
        for name, regex in self.seq_checks.items():
            if (name[0] != "!") != bool(regex.search(text)):
                alerts.append(Alert("seqcheck", name.lstrip("!"), ()))
        if self.additional_max:
            if not additionals:
                alerts.append(Alert("additional", "at least one additional figure is required", ()))
            elif additionals > self.additional_max:
                alerts.append(Alert("additional", f"at most {self.additional_max} additional figures", ()))
        return alerts


def _figs(matched: list[tuple[str, int]]) -> tuple[int, ...]:
    return tuple(sorted({m[1] for m in matched}))


def catalogue_alerts(fig: CheckFigure, nr: int) -> list[Alert]:
    """The Aresti catalogue rules OpenAero checks in every rule set (with
    "non-Aresti rolls" off)."""
    alerts = []
    line = fig.check_line
    if re.search(r"[,;][^ ]*[,;]", line):
        alerts.append(Alert("catalogue", "at most two rotation elements on a roll position", (nr,)))
    if _UNLINKED_ROLLS.search(line):
        alerts.append(Alert("catalogue", "unlinked rolls of the same type must be opposite", (nr,)))
    if re.search(r"[,;]9\.1[12]\.", line):
        alerts.append(Alert("catalogue", "a spin must be the first rotation element", (nr,)))
    if re.match(r"^1\.1\.1[^0]+0\.0\.0\.0$", line):
        alerts.append(Alert("catalogue", "a roll is required on family 1.1.1", (nr,)))
    return alerts


@lru_cache
def _catalogue_numbers() -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The figure and the roll aresti numbers OpenAero knows (fig and rollFig)."""
    k = json.loads(files("pyolan.data").joinpath("openaero_k.json").read_text())
    figures = dict.fromkeys(v[1] for variants in k["bases"].values() for v in variants)
    rolls = dict.fromkeys(v[0] for v in k["rolls"].values())
    return tuple(figures), tuple(rolls)


def available() -> list[tuple[str, str, str]]:
    """(rules, category, programme) of every [section] in the rule files."""
    out = []
    for line in rule_lines():
        m = re.match(r"^\[([^ ]+) ([^ ]+) (.+)\]$", line)
        if m:
            out.append((m.group(1), m.group(2), m.group(3)))
    return out


@lru_cache
def load_ruleset(rules: str, category: str, programme: str) -> RuleSet:
    """loadRules(ruleName, catName, programName). Raises KeyError for a programme
    the rule files do not have."""
    lines = rule_lines()
    target = f"{rules} {category} {programme}".lower()
    section: dict[str, int] = {}
    for i, line in enumerate(lines):
        if line[:1] in "[(":
            section[re.sub(r"[\[\]()]", "", line).lower()] = i
    if target not in section or lines[section[target]][0] != "[":
        raise KeyError(f"no OpenAero rules for {rules} {category} {programme}")

    rs = RuleSet(f"{rules} {category} {programme}")

    def walk():
        """The lines loadRules parses: the global lines, then the section and
        the sections its more= lines lead to."""
        parse, rule_section = True, target
        i = 0
        while i < len(lines):
            line = lines[i]
            if line[:1] in "[(":
                parse = rule_section is not None and i == section.get(rule_section)
            elif parse:
                line = re.sub(r" *= *", "=", line)
                if not re.match(r"^why[-_].+", line):
                    line = re.sub(r" *([:;]) *", r"\1", line)
                m = re.match(r"^more=(.*)$", line)
                if m and m.group(1).lower() in section:
                    i = section[m.group(1).lower()]
                    rule_section = None
                    parse = True
                    i += 1
                    continue
                yield line
            i += 1

    # first run: groups
    for line in walk():
        if line.startswith("group-"):
            name, _, regex = line[len("group-"):].partition("=")
            rs.cat_groups[name] = Group(_js_regex(regex + "[0-9.]*"))
        elif line.startswith("Group-"):
            name, _, regex = line[len("Group-"):].partition("=")
            rs.fig_groups[name] = Group(_js_regex(regex if regex.endswith("$") else regex + r"[0-9\. ]*"))

    allow_regex: list[tuple[re.Pattern, list[str]]] = []
    final: list[str] = []

    def apply(line: str) -> None:
        if line.startswith("final:"):
            # ours only: applied after every other line, so it wins over the
            # OpenAero section it continues with
            final.append(line[len("final:"):])
        elif m := re.match(r"^([Cc])onv-([^=]+)=(.*)$", line):
            convs = []
            for part in m.group(3).split(";"):
                pat, _, rep = part.partition("=")
                convs.append(Conversion(_js_regex(pat + ".*"), _js_replacement(rep), m.group(1) == "C"))
            rs.convs[m.group(2)] = convs
        elif line.startswith("allow="):
            body = line[len("allow="):]
            cat = re.match(r"^[^\s]*", body).group(0)
            rules_ = [r.strip() for r in body[len(cat):].split(";")]
            allow_regex.append((_js_regex(cat), rules_))
        elif line.startswith("allow-defrules="):
            rs.def_rules = list(dict.fromkeys(re.sub(r"\s+", "", line[len("allow-defrules="):]).split(";")))
        elif re.match(r"^[0-9]+\.", line):
            cat = re.match(r"^[^\s(]*", line).group(0)
            rest = line
            k_override = re.search(r"\([0-9,:\s]*\)", rest)
            ks: list[str] = []
            if k_override:
                rest = rest.replace(k_override.group(0), "", 1)
                ks = re.sub(r"[()\s]", "", k_override.group(0)).split(",")
            fig_rules = re.sub(r"\s+", "", rest[len(cat):]).split(";")
            if fig_rules == [""]:
                fig_rules = []
            multiple = re.search(r"[0-9]+-[0-9]+$", cat)
            if multiple:
                lo, hi = (int(x) for x in multiple.group(0).split("-"))
                stem = cat[: -len(multiple.group(0))]
                for j in range(lo, hi + 1):
                    rs.allow_cat[stem + str(j)] = fig_rules
                    if ks and j - lo < len(ks) and ks[j - lo] != "":
                        rs.k_rules[stem + str(j)] = int(ks[j - lo])
            else:
                rs.allow_cat[cat] = fig_rules
                if ks:
                    rs.k_rules[cat] = int(ks[0])
        elif m := re.match(r"^([^-]+)-(min|max|repeat|totrepeat|minperfig|maxperfig)=(\d+)$", line):
            for groups in (rs.cat_groups, rs.fig_groups):
                if m.group(1) in groups:
                    setattr(groups[m.group(1)], m.group(2), int(m.group(3)))
        elif m := re.match(r"^([^-]+)-name=(.+)$", line):
            for groups in (rs.cat_groups, rs.fig_groups):
                if m.group(1) in groups:
                    groups[m.group(1)].name = m.group(2)
        elif re.match(r"^rule-[^=]+=.+", line):
            name = re.match(r"[^=]+", line).group(0)[len("rule-"):]
            parts = line[len("rule-" + name + "="):]
            colon = parts.find(":")
            conv, check = parts[:colon], parts[colon + 1:]
            if m := re.match(r"^<(.*)", check):
                rs.rules[name] = Rule(conv, less=int(m.group(1)))
            elif m := re.match(r"^\+<(.*)", check):
                rs.rules[name] = Rule(conv, total_less=int(m.group(1)))
            else:
                rs.rules[name] = Rule(conv, regex=_js_regex(check))
        elif m := re.match(r"^why-([^=]+)=(.+)", line):
            if m.group(1) in rs.rules:
                rs.rules[m.group(1)].why = m.group(2)
        elif line.startswith("floating-point"):
            rs.floating_point = int(re.search(r"[0-9]+", line).group(0))
        elif m := _ADDITIONALS.match(line):
            rs.additional_max, rs.additional_k = int(m.group(2)), int(m.group(3))
        elif line.startswith("figure-letters="):
            rs.figure_letters = line.split("=", 1)[1].replace(" ", "")
        elif line.startswith("seqcheck-"):
            name, _, regex = line[len("seqcheck-"):].partition("=")
            rs.seq_checks[name] = _js_regex(regex)


    for line in walk():
        apply(line)
    for line in final:
        apply(line)

    # allow= regexes extend the explicit list to every matching catalogue number.
    # A figure gets the line's rules ([""] for none, which also skips the default
    # rules), a roll element none.
    figures, rolls = _catalogue_numbers()
    for regex, rules_ in allow_regex:
        for num in figures:
            if regex.search(num) and num not in rs.allow_cat:
                rs.allow_cat[num] = list(rules_)
        for num in rolls:
            if regex.search(num) and num not in rs.allow_cat:
                rs.allow_cat[num] = []
    return rs
