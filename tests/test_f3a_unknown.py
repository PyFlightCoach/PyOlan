"""The F3A unknown generator: rules, chaining, settings, determinism and the packaged index.

Search tests use small synthetic indexes (no catalogue, no layout); the FAI-preset and index
tests use the packaged index, whose table builds in a few hundredths of a second.
"""

import json
from collections import Counter
from pathlib import Path

import pytest

from pyolan.f3a.unknown import (
    FAMILIES,
    FigureIndex,
    InfeasibleError,
    Settings,
    UnknownGenerator,
    explain,
    fai_2026,
    generate_unknown,
    load_index,
    reachable_k,
    scaled,
    target_k,
)

DATA = Path(__file__).parent / "data" / "f3a"


def fig(number, kind="centre", k=3, pairs=("BB",), entry="U", exit="U", tags=(), duration=10.0, group=None, extent=100,
        fit=None):
    """One synthetic index row; ``pairs`` are height codes such as "BB" or "BM!" (awkward).

    ``fit`` is a dict of height code to [approach, exit] metres (the layout's reach, plan D18); without it the
    figure has no reach data and takes no part in size matching by fit."""
    row = dict(
        number=number, group=group or number.split(".")[0], kind=kind, k=k, tags=list(tags),
        variants=[dict(entry=entry, exit=exit, pairs=[p for p in pairs], duration=duration, extent=extent)],
    )
    if fit is not None:
        row["fit"] = fit
    return row


def index(*rows) -> FigureIndex:
    return FigureIndex.from_dict(dict(version=1, edition="test", heights_source="synthetic", figures=list(rows)))


def small(count, **changes) -> Settings:
    """Settings for a synthetic index: no K6/K5 counts, no group limit, any total K."""
    base = dict(count=count, k_min=0, k_max=6 * count, k6=(0, count), k5=(0, count),
                max_per_group_centre=None, max_per_group_turnaround=None, size_margin=0.0)
    return Settings(**(base | changes))


def joins_fit(by_number, a, b, margin=0.0) -> bool:
    """Whether the layout's reach says generated figure ``a`` then ``b`` fit the box together with ``margin`` to spare (D18)."""
    fa, fb = by_number[a.number], by_number[b.number]
    ra = fa.fit[a.entry_height + a.exit_height]
    rb = fb.fit[b.entry_height + b.exit_height]
    if fa.kind == "centre":  # centre figure then the turnaround after it
        return ra.exit <= rb.approach - margin + 1e-9
    return -rb.approach + margin <= ra.exit + 1e-9  # turnaround then the centre figure after it


# ------------------------------------------------------------------ the FAI preset


def test_preset_values():
    s = fai_2026()
    assert (s.count, s.k_min, s.k_max, s.k6, s.k5) == (17, 70, 74, (3, 3), (4, 4))
    assert s.require == frozenset() and s.max_per_group_centre == 1 and s.group_limit_exempt == {"23"}
    assert (s.centre_count, s.turnaround_count) == (9, 8)
    assert target_k(72) == (70, 74)


@pytest.fixture(scope="module")
def fai_unknowns():
    generator = UnknownGenerator(fai_2026())
    return generator.index, [generator.generate(seed) for seed in range(40)]


def test_preset_follows_annex_5g2(fai_unknowns):
    idx, unknowns = fai_unknowns
    by_number = idx.by_number()
    for unknown in unknowns:
        figures = unknown.figures
        assert len(figures) == 17                                          # 7
        assert [f.kind for f in figures] == ["centre", "turnaround"] * 8 + ["centre"]
        assert (unknown.centre_count, unknown.turnaround_count) == (9, 8)  # 7a, 7b
        assert sum(f.kind == "centre" and f.heading == "upwind" for f in figures) == 5
        assert sum(f.kind == "centre" and f.heading == "downwind" for f in figures) == 4
        assert (unknown.k6, unknown.k5) == (3, 4)                          # 5, 6
        assert 70 <= unknown.total_k <= 74                                 # 8
        assert len(set(unknown.numbers)) == 17                             # 2
        centre_groups = Counter(f.group for f in figures if f.kind == "centre" and f.group != "23")
        assert max(centre_groups.values()) == 1                            # 3
        for f in figures:                                                  # 4
            if "spin" in f.tags:
                assert f.heading == "upwind", f.number
        for f, nxt in zip(figures, figures[1:]):                           # 1
            assert (f.exit_attitude, f.exit_height) == (nxt.entry_attitude, nxt.entry_height)
            assert joins_fit(by_number, f, nxt, unknown.settings.size_margin)  # 1, size (D18)
        for f in figures:                                                  # each step is a pair of the index
            variants = by_number[f.number].variants
            assert any(
                v.entry == f.entry_attitude and v.exit == f.exit_attitude
                and any(p.entry == f.entry_height and p.exit == f.exit_height for p in v.pairs)
                for v in variants
            ), f.number
            assert not f.awkward and f.k == by_number[f.number].k


def test_preset_needs_no_family(fai_unknowns):
    """The annex requires no spin, stall turn, rolling circle or roll: not every unknown has one."""
    _, unknowns = fai_unknowns
    groups = [{f.group for f in u.figures} for u in unknowns]
    for family in FAMILIES.values():
        assert any(not (g & family) for g in groups)


def test_group_23_may_repeat_in_centre():
    centre = [fig(f"23.{i}", k=6, group="23", pairs=("BB",)) for i in range(1, 4)]
    idx = index(*centre, fig("A.1", "turnaround", pairs=("BB",)), fig("A.2", "turnaround", pairs=("BB",)))
    s = Settings(count=5, k_min=18, k_max=30, k6=(0, 5), k5=(0, 5))
    assert Counter(generate_unknown(s, 1, idx).numbers[0::2]).total() == 3
    restricted = s.replace(group_limit_exempt=frozenset())
    with pytest.raises(InfeasibleError):
        generate_unknown(restricted, 1, idx)


def test_deterministic_and_seed_returned():
    a, b = generate_unknown(Settings(), 11), generate_unknown(Settings(), 11)
    assert a == b and a.seed == 11
    assert len({generate_unknown(Settings(), seed).numbers for seed in range(8)}) == 8
    assert generate_unknown(Settings()).seed >= 0


def test_result_records_provenance():
    unknown = generate_unknown(Settings(), 3)
    assert (unknown.catalogue_edition, unknown.index_version, unknown.generator_version) == ("2026", 2, 4)
    assert unknown.settings == Settings()
    assert unknown.duration == pytest.approx(sum(f.duration for f in unknown.figures), abs=0.15)


# ------------------------------------------------------------------ settings


def test_scaled_caps_hard_figures_in_proportion():
    s = scaled(9, 30, 36)
    assert (s.k6, s.k5) == ((0, 2), (0, 3))
    for seed in range(15):
        u = generate_unknown(s, seed)
        assert len(u.figures) == 9 and 30 <= u.total_k <= 36 and u.k6 <= 2 and u.k5 <= 3
        assert [f.kind for f in u.figures] == ["centre", "turnaround"] * 4 + ["centre"]


def test_even_count_ends_on_a_turnaround():
    u = generate_unknown(scaled(6, 14, 22), 2)
    assert [f.kind for f in u.figures] == ["centre", "turnaround"] * 3


def test_max_figure_k_and_exclusions():
    s = scaled(9, 28, 32, max_figure_k=4, exclude_groups=frozenset({"04", "E"}),
               exclude_tags=frozenset({"knife_edge", "snap"}), exclude_numbers=frozenset({"01.1"}))
    for seed in range(15):
        for f in generate_unknown(s, seed).figures:
            assert f.k <= 4 and f.group not in ("04", "E") and not {"knife_edge", "snap"} & set(f.tags)


def test_required_families_are_present():
    s = scaled(9, 30, 40, require=frozenset({"spin", "stall_turn", "rolling_circle", "roll"}))
    for seed in range(10):
        groups = {f.group for f in generate_unknown(s, seed).figures}
        assert all(groups & family for family in FAMILIES.values())


def test_spins_are_entered_into_the_wind():
    s = scaled(17, 50, 70, require=frozenset({"spin"}), spins_upwind=True)
    for seed in range(15):
        for f in generate_unknown(s, seed).figures:
            assert "spin" not in f.tags or f.heading == "upwind"
    # the rule follows the heading, not the slot: with the first heading downwind the slots swap
    d = s.replace(first_direction="downwind")
    for seed in range(5):
        u = generate_unknown(d, seed)
        assert u.figures[0].heading == "downwind"
        assert all("spin" not in f.tags or f.heading == "upwind" for f in u.figures)
    assert any("spin" in f.tags for seed in range(10) for f in generate_unknown(s, seed).figures)


def test_slot_headings():
    s = Settings()
    assert [s.slot_upwind(i) for i in range(6)] == [True, True, False, False, True, True]
    assert [Settings(first_direction="downwind").slot_upwind(i) for i in range(4)] == [False, False, True, True]


def test_max_duration_and_figure_duration():
    s = scaled(9, 28, 36, max_duration=210.0)
    for seed in range(8):
        assert generate_unknown(s, seed).duration <= 210.0
    s = scaled(9, 28, 36, max_figure_duration=20.0)
    assert all(f.duration <= 20.0 for f in generate_unknown(s, 4).figures)


@pytest.mark.parametrize("bad", [dict(count=0), dict(count=26), dict(k_min=80), dict(k6=(2, 1)),
                                 dict(require=frozenset({"loop"})), dict(weighting="size"),
                                 dict(first_direction="left"), dict(max_per_group_centre=0)])
def test_settings_validate(bad):
    with pytest.raises(ValueError):
        Settings(**bad)


# ------------------------------------------------------------------ infeasible requests


def test_impossible_k_is_reported_with_the_reachable_range():
    s = Settings(count=5, k6=(0, 5), k5=(0, 5))  # five figures hold at most 30 K
    ks = reachable_k(load_index(), s)
    assert ks.nonzero()[0].max() <= 30
    with pytest.raises(InfeasibleError, match=r"K 70-74 is out of reach.*reach K 13 to 28"):
        UnknownGenerator(s)


def test_names_the_constraint_that_fails():
    idx = index(fig("01.1", k=4), fig("A.1", "turnaround", k=3), fig("01.2", k=4))
    s = small(3, require=frozenset({"spin"}))
    assert "required families" in explain(idx, s)
    with pytest.raises(InfeasibleError, match="required families"):
        UnknownGenerator(s, idx)


def test_k6_count_needs_enough_figures():
    idx = index(fig("01.1", k=5), fig("A.1", "turnaround", k=3), fig("01.2", k=4), fig("A.2", "turnaround", k=2))
    with pytest.raises(InfeasibleError, match="K6 and K5"):
        UnknownGenerator(small(3, k6=(1, 3)), idx)


# ------------------------------------------------------------------ chaining


def test_chain_follows_attitude_and_height():
    # centre figures: x1 upright BB, x2 BB inverted, y1 upright MM; turnarounds: t1 B->B inverted exit
    idx = index(
        fig("01.1", "centre", pairs=("BB",), entry="U", exit="U"),
        fig("01.2", "centre", pairs=("BB",), entry="I", exit="I"),
        fig("02.1", "centre", pairs=("MM",), entry="U", exit="U"),
        fig("A.1", "turnaround", pairs=("BB",), entry="U", exit="I"),
        fig("A.2", "turnaround", pairs=("BB",), entry="I", exit="U"),
        fig("01.3", "centre", pairs=("BB",), entry="U", exit="U"),
    )
    s = small(5)
    for seed in range(30):
        u = generate_unknown(s, seed, idx)
        for f, nxt in zip(u.figures, u.figures[1:]):
            assert (f.exit_attitude, f.exit_height) == (nxt.entry_attitude, nxt.entry_height)
        assert "02.1" not in u.numbers  # MM cannot be entered from, or left to, a BB figure


# ------------------------------------------------------------------ size (D11, first reading: "extent")


def test_extent_rule_size_class_rounds_up_and_joins_need_room():
    from pyolan.f3a.unknown.index import size_class, sizes_fit

    assert [size_class(e, 50) for e in (1, 50, 51, 81, 100, 452)] == [1, 1, 2, 2, 2, 10]
    assert sizes_fit(10, 2, 50, 300)        # 500 m and 100 m: (500 + 100) / 2 = 300, just fits
    assert not sizes_fit(10, 7, 50, 300)    # 500 m and 350 m: 425
    assert sizes_fit(3, 7, 50, 300)         # 150 m and 350 m: 250


def test_extent_rule_two_wide_figures_are_not_joined():
    idx = index(
        fig("01.1", "centre", extent=450), fig("01.2", "centre", extent=100),
        fig("A.1", "turnaround", extent=300), fig("A.2", "turnaround", extent=100),
    )
    for seed in range(40):
        u = generate_unknown(small(3, size_rule="extent"), seed, idx)
        for f, nxt in zip(u.figures, u.figures[1:]):
            assert (f.size + nxt.size) / 2 <= 300
        assert u.numbers[:2] != ("01.1", "A.1")
    # off: the same index offers the wide pair
    pairs = {generate_unknown(small(2, size_match=False), seed, idx).numbers for seed in range(60)}
    assert ("01.1", "A.1") in pairs


def test_extent_rule_can_make_a_request_infeasible_and_is_explained_by_turning_it_off():
    idx = index(fig("01.1", "centre", extent=450), fig("A.1", "turnaround", extent=450))
    extent = small(2, size_rule="extent")
    with pytest.raises(InfeasibleError):
        UnknownGenerator(extent, idx)
    assert "without size matching" in explain(idx, extent)
    assert generate_unknown(small(2, size_match=False), 1, idx).numbers == ("01.1", "A.1")


def test_first_figure_has_no_size_constraint_and_size_is_reported():
    idx = index(fig("01.1", "centre", extent=450), fig("A.1", "turnaround", extent=60))
    u = generate_unknown(small(2, size_rule="extent"), 3, idx)
    assert (u.figures[0].size, u.figures[1].size) == (450, 60)
    assert generate_unknown(small(2, size_match=False), 3, idx).figures[0].size is None


# ------------------------------------------------------------------ size by the layout's reach (D18)


def reach_index(centres, turnarounds):
    """An index of centre figures ``C<i>`` with fit (approach, exit) and turnarounds ``A<i>``, all flown BB."""
    rows = [fig(f"0{i}.1", "centre", fit={"BB": list(fit)}) for i, fit in enumerate(centres, 1)]
    rows += [fig(f"A.{i}", "turnaround", fit={"BB": list(fit)}) for i, fit in enumerate(turnarounds, 1)]
    return index(*rows)


def pairs_made(idx, count, **changes):
    return {generate_unknown(small(count, **changes), seed, idx).numbers for seed in range(60)}


def test_a_turnaround_must_reach_the_exit_of_the_centre_figure_before_it():
    # centre exit 100 m past the box centre; turnaround A.1 can take an approach at 120 m, A.2 only at 80 m
    idx = reach_index([(-60, 100)], [(120, 200), (80, 200)])
    assert pairs_made(idx, 2) == {("01.1", "A.1")}


def test_a_centre_figure_must_fit_the_exit_of_the_turnaround_before_it():
    # turnaround leaves up to 100 m toward the end; centre 02.1 starts 90 m before the centre line, 02.2 starts 150 m before
    idx = index(fig("01.1", "centre", fit={"BB": [-50, 0]}), fig("A.1", "turnaround", fit={"BB": [300, 100]}),
                fig("02.1", "centre", fit={"BB": [-90, 0]}), fig("03.1", "centre", fit={"BB": [-150, 0]}))
    made = pairs_made(idx, 3, max_per_group_centre=1)
    assert made and all(numbers[2] in ("01.1", "02.1") for numbers in made)
    assert all(numbers[2] != "03.1" for numbers in made)


def test_rounding_never_admits_a_join_that_does_not_fit():
    import random

    rng, checked = random.Random(5), 0
    for trial in range(6):
        centres = [(-rng.uniform(0, 150), rng.uniform(-50, 200)) for _ in range(4)]
        turnarounds = [(rng.uniform(0, 220), rng.uniform(0, 250)) for _ in range(4)]
        idx = reach_index(centres, turnarounds)
        by_number = idx.by_number()
        for seed in range(20):
            try:
                u = generate_unknown(small(5, size_step=rng.choice([1, 7, 10, 25]), size_margin=rng.choice([0.0, 10.0])),
                                     seed, idx)
            except InfeasibleError:
                break
            for a, b in zip(u.figures, u.figures[1:]):
                assert joins_fit(by_number, a, b, u.settings.size_margin), (a.number, b.number)
                checked += 1
    assert checked > 100


def test_margin_keeps_room_in_each_join():
    idx = reach_index([(-60, 100)], [(105, 200)])
    assert pairs_made(idx, 2, size_step=1) == {("01.1", "A.1")}
    with pytest.raises(InfeasibleError):
        UnknownGenerator(small(2, size_step=1, size_margin=10), idx)
    assert Settings().size_margin == 10  # the preset keeps 10 m (plan D18: the table is sharp to about 10 m)


def test_the_block_rounds_the_cautious_way():
    idx = reach_index([(-60, 101)], [(105, 200)])
    with pytest.raises(InfeasibleError):  # 101 m rounds up to 110 with 20 m blocks, the turnaround takes 105
        UnknownGenerator(small(2), idx)
    assert pairs_made(idx, 2, size_step=1) == {("01.1", "A.1")}


def test_size_rule_off_and_figures_without_reach_data_are_unconstrained():
    idx = reach_index([(-60, 500)], [(10, 200)])
    with pytest.raises(InfeasibleError):
        UnknownGenerator(small(2), idx)
    assert pairs_made(idx, 2, size_match=False) == {("01.1", "A.1")}
    bare = index(fig("01.1", "centre", extent=450), fig("A.1", "turnaround", extent=450))  # no fit data
    assert pairs_made(bare, 2) == {("01.1", "A.1")}


def test_a_pair_the_layout_cannot_reach_is_left_out_awkward_or_not():
    idx = index(fig("01.1", "centre", pairs=("BB", "MM"), fit={"BB": [-60, 0]}),   # no fit for MM: the layout cannot fly it
                fig("A.1", "turnaround", pairs=("BB", "MM"), fit={"BB": [200, 0], "MM": [200, 0]}))
    for seed in range(10):
        u = generate_unknown(small(2), seed, idx)
        assert u.figures[0].exit_height == "B"
    # a figure with data but no pair at all (L.9, L.10: the layout cannot fly them alone) is never drawn, awkward pairs allowed or not
    unusable = index(fig("01.1", "centre", pairs=("MM!",), fit={}), fig("A.1", "turnaround", pairs=("MM",), fit={"MM": [200, 0]}))
    for avoid in (True, False):
        with pytest.raises(InfeasibleError):
            UnknownGenerator(small(2, avoid_awkward=avoid), unusable)


def test_a_pair_that_needs_the_wide_limits_counts_as_awkward():
    idx = index(fig("01.1", "centre", pairs=("BB",), fit={"BB!": [-60, 0]}), fig("A.1", "turnaround", fit={"BB": [200, 0]}))
    with pytest.raises(InfeasibleError):
        UnknownGenerator(small(2), idx)
    u = generate_unknown(small(2, avoid_awkward=False), 1, idx)
    assert u.figures[0].awkward


def test_fit_is_read_from_the_index_rows():
    idx = index(fig("01.1", "centre", fit={"BB": [-60, 100], "MT!": [-10, 20]}))
    fit = idx.figures[0].fit
    assert (fit["BB"].approach, fit["BB"].exit, fit["BB"].awkward) == (-60, 100, False)
    assert fit["MT"].awkward and index(fig("02.1")).figures[0].fit is None


def test_a_pair_is_chosen_by_its_heights():
    # centre 01.1 flies BB or TT, the turnaround takes only T in and T out: so 01.1 must be TT
    idx = index(fig("01.1", pairs=("BB", "TT")), fig("A.1", "turnaround", pairs=("TT",)),
                fig("01.2", pairs=("TT",)))
    for seed in range(10):
        u = generate_unknown(small(3), seed, idx)
        assert (u.figures[0].entry_height, u.figures[0].exit_height) == ("T", "T")


def test_wrong_attitude_is_not_chained():
    idx = index(fig("01.1", exit="I"), fig("A.1", "turnaround", entry="U"))
    with pytest.raises(InfeasibleError):
        UnknownGenerator(small(2), idx)


def test_awkward_pairs_are_avoided_by_default():
    idx = index(fig("01.1", pairs=("BB!",)), fig("01.2", pairs=("BB", "MM!")), fig("A.1", "turnaround", pairs=("BB", "MM")))
    clean = [generate_unknown(small(1), seed, idx) for seed in range(12)]
    assert all(u.numbers[0] == "01.2" and not any(f.awkward for f in u.figures) for u in clean)
    free = [generate_unknown(small(1, avoid_awkward=False), seed, idx) for seed in range(40)]
    assert {u.numbers[0] for u in free} == {"01.1", "01.2"}
    assert any(f.awkward for u in free for f in u.figures)


def test_figure_without_a_pair_is_never_used():
    idx = index(fig("01.1", pairs=()), fig("01.2"), fig("A.1", "turnaround"))
    assert generate_unknown(small(1), 1, idx).numbers == ("01.2",)


def test_no_figure_twice():
    idx = index(fig("01.1"), fig("02.1"), fig("A.1", "turnaround"), fig("A.2", "turnaround"), fig("03.1"))
    for seed in range(20):
        numbers = generate_unknown(small(5), seed, idx).numbers
        assert len(set(numbers)) == 5


def test_group_limit_for_turnarounds():
    idx = index(*[fig(f"0{i}.1") for i in range(1, 6)], fig("A.1", "turnaround"), fig("A.2", "turnaround"),
                fig("D.1", "turnaround"), fig("D.2", "turnaround"), fig("H.1", "turnaround"))
    for seed in range(15):
        u = generate_unknown(small(7, max_per_group_turnaround=1), seed, idx)
        turns = [f.group for f in u.figures if f.kind == "turnaround"]
        assert len(set(turns)) == len(turns) == 3
    two_groups = index(*[fig(f"0{i}.1") for i in range(1, 6)], fig("A.1", "turnaround"), fig("A.2", "turnaround"),
                       fig("D.1", "turnaround"))
    with pytest.raises(InfeasibleError):
        generate_unknown(small(7, max_per_group_turnaround=1), 0, two_groups)  # three turnarounds, two groups


# ------------------------------------------------------------------ weighting


def test_each_group_equally_likely_by_default():
    idx = index(fig("01.1"), *[fig(f"02.{i}") for i in range(1, 10)])
    firsts = Counter(generate_unknown(small(1), seed, idx).figures[0].group for seed in range(400))
    assert 140 < firsts["01"] < 260
    by_figure = Counter(
        generate_unknown(small(1, weighting="figure"), seed, idx).figures[0].group for seed in range(400)
    )
    assert by_figure["01"] < 80


def test_unknown_generator_reuses_its_table():
    g = UnknownGenerator(small(1), index(fig("01.1"), fig("02.1")))
    assert {g.generate(s).numbers for s in range(10)} == {("01.1",), ("02.1",)}


# ------------------------------------------------------------------ the packaged index

RULEBOOK = json.loads((DATA / "rulebook_2026.json").read_text())


def test_index_covers_the_rulebook_fixture():
    idx = load_index()
    assert [f.number for f in idx.figures] == [e["number"] for e in RULEBOOK]
    assert {f.number: f.k for f in idx.figures} == {e["number"]: e["k"] for e in RULEBOOK}
    assert Counter(f.kind for f in idx.figures) == {"centre": 365, "turnaround": 316}
    assert idx.edition == "2026"


def test_index_groups_follow_the_numbering():
    for f in load_index().figures:
        assert f.group == f.number.split(".")[0]
        assert (f.kind == "centre") == f.group.isdigit() or f.group in ("J", "D", "H") or f.kind == "turnaround"
        if f.group.isdigit():
            assert f.kind == "centre"
        assert f.variants and all(v.entry in "UI" and v.exit in "UI" and v.duration > 0 for v in f.variants)


def test_spin_tag_marks_the_spin_figures():
    spins = {f.number for f in load_index().figures if "spin" in f.tags}
    assert {n for n in spins if n.split(".")[0] in ("19", "G")} == {
        e["number"] for e in RULEBOOK if e["number"].split(".")[0] in ("19", "G")}
    assert spins - {e["number"] for e in RULEBOOK if e["number"].split(".")[0] in ("19", "G")} == {
        f"J.{i}" for i in range(38, 46)}


UNFLYABLE = {"L.7", "L.8", "L.9", "L.10", "M.7", "M.8", "M.9", "M.10"}


def test_every_figure_but_eight_can_be_flown_at_some_height():
    """L.7 to L.10 and M.7 to M.10 (humpty bumps and rolling turns across the box) have no feasible pair in the
    derived set: the layout cannot fly them alone at any height pair (D13 re-derive, 2026-12-06)."""
    unusable = {f.number for f in load_index().figures if not any(v.pairs for v in f.variants)}
    assert unusable == UNFLYABLE


def test_generated_numbers_exist_and_avoid_unusable_figures():
    idx = load_index().by_number()
    for seed in range(20):
        for number in generate_unknown(Settings(), seed).numbers:
            assert number in idx and number not in UNFLYABLE


# ------------------------------------------------------------------ the index against the parser

PINNED = ["01.1", "01.9", "10.23", "23.19", "19.1", "22.3", "H.14", "J.10", "F.5", "N.9"]


@pytest.fixture(scope="module")
def build_script():
    import importlib.util

    path = Path(__file__).parents[1] / "scripts" / "build_unknown_index.py"
    spec = importlib.util.spec_from_file_location("build_unknown_index", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("number", PINNED)
def test_index_matches_the_parser_and_template(number, build_script):
    """Attitudes, kind, tags, duration and extent are what the parser and template give now.

    The height pairs come from the layout derivation (a long run) and are not rebuilt here.
    """
    from schemas import aresti as a
    from tuning.builders import load_builder

    from pyolan.f3a import parse_f3a_description

    row = next(e for e in RULEBOOK if e["number"] == number)
    entry = load_index().by_number()[number]
    parsed = parse_f3a_description(row["text"], number, row["k"])
    figures = parsed.figures if isinstance(parsed, a.Option) else [parsed]
    builder = load_builder("f3a")
    assert len(figures) == len(entry.variants)
    for figure, variant in zip(figures, entry.variants):
        assert variant.entry == build_script.ATT[figure.info.start.orientation]
        assert variant.exit == build_script.ATT[figure.info.end.orientation]
        seconds, extent = build_script.measure(figure, builder)
        assert variant.duration == pytest.approx(seconds, abs=0.06)
        assert variant.extent == pytest.approx(extent, abs=1)
    kind = "centre" if figures[0].info.position.name == "CENTRE" else "turnaround"
    assert entry.kind == kind
    assert entry.tags == frozenset(build_script.tags_of(number, row["text"], [dict(entry=v.entry) for v in entry.variants]))


# ------------------------------------------------------------------ sequence_from_numbers


def test_sequence_from_numbers_builds_a_positioned_sequence():
    from schemas import aresti as a

    from pyolan.f3a.unknown import load_catalogue, sequence_from_numbers

    catalogue = load_catalogue(DATA / "rulebook_2026.json")
    unknown = generate_unknown(Settings(), 5)
    sequence = sequence_from_numbers(unknown.numbers, catalogue, name="seed 5")
    assert (sequence.name, sequence.rules, len(sequence.figures)) == ("seed 5", "f3a", 17)
    infos = [(f.figures[0] if isinstance(f, a.Option) else f).info for f in sequence.figures]
    assert [i.short_name for i in infos] == [f"m{i}" for i in range(17)]
    assert [i.sequence_position for i in infos][0] is not None and infos[8].sequence_position is None
    assert [i.k for i in infos] == [f.k for f in unknown.figures]
    for figure in sequence.figures:  # every member of an Option carries the same short name
        members = figure.figures if isinstance(figure, a.Option) else [figure]
        assert len({m.info.short_name for m in members}) == 1


def test_sequence_from_numbers_names_a_missing_number():
    from pyolan.f3a.unknown import load_catalogue, sequence_from_numbers

    with pytest.raises(KeyError, match="99.99"):
        sequence_from_numbers(["99.99"], load_catalogue(DATA / "rulebook_2026.json"))


# ------------------------------------------------------------------ the USG restriction (feedback 2026-12-06)

USG_SCRIPT = Path(__file__).parent.parent / "scripts" / "build_usg_states.py"


def _usg_script():
    import importlib.util

    spec = importlib.util.spec_from_file_location("build_usg_states", USG_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_usg_states_cover_the_catalogue_and_are_current():
    idx = load_index()
    assert idx.usg is not None and set(idx.usg) == {f.number for f in idx.figures}
    assert _usg_script().main(["--check"]) == 0
    na = {number for number, state in idx.usg.items() if state is None}
    assert na == {f"22.{i}" for i in range(1, 13)} | {"23.19"}
    assert all(state is None or (state[0] in "BMT" and state[1] in "BMT") for state in idx.usg.values())


def test_usg_states_are_the_drawn_heights():
    """Spot values, among them figures of the FAI generator sample (whose heights are the USG drawing's)."""
    idx = load_index()
    assert idx.usg["14.11"] == ("T", "T") and idx.usg["14.1"] == ("B", "B") and idx.usg["14.7"] == ("M", "M")
    assert idx.usg["D.7"] == ("T", "B") and idx.usg["E.39"] == ("T", "M") and idx.usg["01.9"] == ("T", "T")
    assert idx.usg["15.13"] == ("T", "T") and idx.usg["D.5"] == ("B", "T") and idx.usg["14.8"] == ("M", "M")
    assert idx.usg["Q.8"] == ("M", "T") and idx.usg["Q.9"] == ("M", "T")  # the rulebook's Q.8, Q.9 are the drawings' Q.7, Q.8


def test_restriction_cuts_pairs_to_the_usg_state():
    from pyolan.f3a.unknown.usg import restrict_to_usg

    rows = [fig("1.1", pairs=("BB", "MM", "TT")), fig("1.2", pairs=("BB", "MM")), fig("1.3", pairs=("BB", "MM")),
            fig("1.4", pairs=("TT",))]
    plain = index(*rows)
    assert restrict_to_usg(plain) is plain  # no states attached: not restricted
    states = {"1.1": ("M", "M"), "1.2": None, "1.3": ("T", "T")}
    cut = restrict_to_usg(FigureIndex(plain.version, plain.edition, plain.heights_source, plain.figures, states))
    by = cut.by_number()
    assert [str(p.entry + p.exit) for p in by["1.1"].variants[0].pairs] == ["MM"]
    assert [str(p.entry + p.exit) for p in by["1.2"].variants[0].pairs] == ["BB", "MM"]  # NA: every pair stays
    assert by["1.3"].variants[0].pairs == ()  # the drawn pair is not one of ours: the figure has none left
    assert "1.4" not in by  # not offered by the USG at all


def test_generated_figures_are_in_the_usg_state_where_it_can_be_drawn():
    """A figure is drawn at its USG pair, unless that pair cannot be drawn: then at the layout's other pairs (decision 3)."""
    from pyolan.f3a.unknown.size import block_count, edges
    from pyolan.f3a.unknown.usg import restrict_figure

    idx = load_index()
    settings = Settings()
    by_number = idx.by_number()
    blocks = block_count(idx, settings)
    generator = UnknownGenerator(settings)
    moved = set()
    for seed in range(60):
        for f in generator.generate(seed).figures:
            state = idx.usg[f.number]
            if state is None or (f.entry_height, f.exit_height) == state:
                continue
            moved.add(f.number)
            assert not edges(restrict_figure(by_number[f.number], state), settings, blocks), (seed, f.number)
    assert moved  # the fallback is used at all
    off = UnknownGenerator(Settings(usg_only=False))
    assert any(
        idx.usg[f.number] is not None and (f.entry_height, f.exit_height) != idx.usg[f.number]
        for seed in range(60) for f in off.generate(seed).figures
    )  # without the restriction the layout's other pairs are drawn


def test_groups_f_d_and_c_are_drawable_and_the_undrawable_stay_out():
    """Decisions 3 and 7 (feedback 2026-12-08): the strict rule dropped F, D, C and others; 26 figures stay out."""
    from pyolan.f3a.unknown.search import Table

    idx = load_index()
    drawn = {number for number, found in Table(idx, Settings()).edges.items() if found}
    assert {"D.1", "D.12", "C.3", "C.4", "F.5", "F.64", "11.1", "H.7", "20.7", "14.21"} <= drawn
    never = {"L.7", "L.8", "L.9", "L.10", "M.7", "M.8", "M.9", "M.10"}  # no pair the layout can fly alone
    disagree = {"F.3", "F.4", "F.15", "F.16", "F.23", "F.24", "F.35", "F.36"} | {f"K.{i}" for i in range(17, 25)}
    assert not (drawn & (never | disagree))


def test_the_usg_pair_wins_where_it_works():
    """Fallback never changes a figure whose USG pair can be drawn: 14.11 stays at TT."""
    from pyolan.f3a.unknown.search import Table

    table = Table(load_index(), Settings())
    for number in ("14.11", "14.13", "14.1"):
        figure = table.index.by_number()[number]
        state = load_index().usg[number]
        assert {(p.entry, p.exit) for v in figure.variants for p in v.pairs} == {tuple(state)}


def test_a_figure_falls_back_only_when_every_pair_it_has_can_be_flown():
    from pyolan.f3a.unknown.usg import restrict_to_usg

    rows = [fig("1.1", pairs=("BB", "MM")), fig("1.2", pairs=("BB", "MM"), fit={"BB": [0, 0]}),
            fig("1.3", pairs=("BB", "MM"), fit={"BB": [0, 0], "MM": [0, 0]})]
    plain = index(*rows)
    states = {"1.1": ("T", "T"), "1.2": ("T", "T"), "1.3": ("T", "T")}
    with_states = FigureIndex(plain.version, plain.edition, plain.heights_source, plain.figures, states)
    pairs = lambda idx, n: [p.entry + p.exit for p in idx.by_number()[n].variants[0].pairs]
    strict = restrict_to_usg(with_states)
    assert pairs(strict, "1.1") == pairs(strict, "1.3") == []  # strict: nothing left
    cut = restrict_to_usg(with_states, small(2))
    assert pairs(cut, "1.1") == ["BB", "MM"] and pairs(cut, "1.3") == ["BB", "MM"]  # no reach data, or all of it
    assert pairs(cut, "1.2") == []  # MM has no reach: the layout cannot fly it, the figure stays out


def test_a_vertical_eight_from_top_never_starts_in_the_middle():
    """The reported figure: 14.11-14.16 (vertical eight from top) was drawn with the pair MM, starting at middle height."""
    idx = load_index()
    from pyolan.f3a.unknown.search import Table

    for usg_only, expected in ((False, {"TT", "MM"}), (True, {"TT"})):
        table = Table(idx, Settings(usg_only=usg_only))
        for number in ("14.11", "14.12", "14.13", "14.14", "14.15", "14.16"):
            figure = table.index.by_number()[number]
            assert {p.entry + p.exit for v in figure.variants for p in v.pairs} == expected, (usg_only, number)


def test_the_restriction_is_a_setting_and_explained():
    assert Settings().usg_only and not Settings(usg_only=False).usg_only
    assert generate_unknown(Settings(), 4).numbers != generate_unknown(Settings(usg_only=False), 4).numbers
    idx = load_index()
    # a centre figure of group 10, then F.3 or F.4: their USG pair BM cannot be flown, and nor can they fall back
    groups = {f.group for f in idx.figures} - {"10", "F"}
    only = Settings(count=2, k_min=0, k_max=12, k6=(0, 2), k5=(0, 2), exclude_groups=frozenset(groups),
                    exclude_numbers=frozenset(f.number for f in idx.figures if f.group == "F" and f.number not in ("F.3", "F.4")))
    UnknownGenerator(only.replace(usg_only=False))
    with pytest.raises(InfeasibleError, match="the USG heights"):
        UnknownGenerator(only)


@pytest.mark.parametrize(
    "settings",
    [
        Settings(),
        scaled(11, *target_k(46)),
        scaled(9, 22, 28),
        scaled(21, 88, 96),
        Settings(require=frozenset({"spin", "rolling_circle"})),
        Settings(require=frozenset({"spin", "stall_turn", "rolling_circle", "roll"})),
    ],
)
def test_the_fai_presets_still_generate_under_the_usg_restriction(settings):
    generator = UnknownGenerator(settings)
    for seed in range(20):
        unknown = generator.generate(seed)
        assert settings.k_min <= unknown.total_k <= settings.k_max and len(unknown.figures) == settings.count
    assert generator.generate(0).generator_version == 4


# ------------------------------------------------------------------ similar manoeuvres (feedback 2026-12-06)

SIMILAR_SCRIPT = Path(__file__).parent.parent / "scripts" / "build_similar_counts.py"


def _counts(unknown, family):
    from pyolan.f3a.unknown.search import count_of

    idx = load_index()
    by = idx.by_number()
    return [count_of(idx, by[n], family) for n in unknown.numbers]


def test_similar_counts_are_current_and_read_from_the_elements():
    import importlib.util

    spec = importlib.util.spec_from_file_location("build_similar_counts", SIMILAR_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.main(["--check"]) == 0
    counts = load_index().similar
    assert counts["16.2"] == {"stall_turn": 2}  # Figure M: two stall turns that its words do not mention
    assert counts["26.1"] == {"stall_turn": 2} and counts["26.5"] == {"stall_turn": 1}  # Figure N
    assert counts["28.3"] == {"stall_turn": 2}  # Figure H
    assert counts["20.1"] == {"stall_turn": 1} and counts["H.7"] == {"stall_turn": 1}
    assert counts["19.3"] == {"spin": 1} and counts["G.1"] == {"spin": 1} and counts["J.40"] == {"spin": 1}  # an opposite spin is one
    assert "14.1" not in counts


def test_no_more_than_two_stall_turns_and_two_spins_and_none_in_a_row():
    generator = UnknownGenerator(Settings())
    for seed in range(150):
        unknown = generator.generate(seed)
        stalls, spins = _counts(unknown, "stall_turn"), _counts(unknown, "spin")
        assert sum(stalls) <= 2 and sum(spins) <= 2, seed
        for family in (stalls, spins):
            assert not any(a and b for a, b in zip(family, family[1:])), seed


def test_the_similar_rules_are_settings():
    # avoid_awkward off: a spin that loses height only starts and ends clean from the top to the bottom, so two
    # spins in a row (bottom exit, top entry) need an awkward pair (feedback 2026-12-06, spin_min_drop)
    loose = Settings(usg_only=False, max_stall_turns=None, max_spins=None, no_consecutive=frozenset(), avoid_awkward=False)
    generator = UnknownGenerator(loose)
    seen = [generator.generate(seed) for seed in range(150)]
    assert any(sum(_counts(u, "stall_turn")) > 2 for u in seen)
    # two spins in a row now need two awkward pairs (top to middle, then middle to bottom): about 1 seed in 500
    assert any(sum(a and b for a, b in zip(_counts(u, "spin"), _counts(u, "spin")[1:]))
               for u in map(generator.generate, range(150, 700)))
    three = UnknownGenerator(Settings(max_stall_turns=3))
    assert max(sum(_counts(three.generate(seed), "stall_turn")) for seed in range(150)) == 3
    none = UnknownGenerator(Settings(max_stall_turns=0, max_spins=0))
    assert all(sum(_counts(none.generate(seed), "stall_turn")) == 0 for seed in range(30))


def test_the_similar_settings_are_checked():
    with pytest.raises(ValueError, match="unknown tags"):
        Settings(no_consecutive=frozenset({"loop"}))
    with pytest.raises(ValueError, match="cannot also be capped"):
        Settings(require=frozenset({"stall_turn"}), max_stall_turns=0)
    with pytest.raises(ValueError, match="must not be negative"):
        Settings(max_spins=-1)


def test_a_synthetic_index_counts_one_for_a_tagged_figure():
    rows = [fig("1.1", kind="centre", tags=("stall_turn",)), fig("1.2", kind="centre", tags=("stall_turn",)),
            fig("1.3", kind="centre"), fig("2.1", kind="turnaround", tags=("stall_turn",)),
            fig("2.2", kind="turnaround")]
    idx = index(*rows)
    s = small(3, max_stall_turns=1, size_match=False)
    for seed in range(30):
        unknown = generate_unknown(s, seed, idx)
        assert sum("stall_turn" in f.tags for f in unknown.figures) <= 1
        assert not any("stall_turn" in a.tags and "stall_turn" in b.tags for a, b in zip(unknown.figures, unknown.figures[1:]))


def test_the_packaged_index_flags_half_height_spins_and_tight_loops_awkward():
    """Feedback 2026-12-06 (reach rebuilt with the layout's spin_min_drop and 0.8 minimum loop radius)."""
    by_number = load_index().by_number()
    for number in ("19.1", "19.12", "G.1", "G.8"):  # spins that lose height: only top to bottom is clean
        fit = by_number[number].fit
        assert {code: f.awkward for code, f in fit.items()} == {"TB": False, "TM": True, "MB": True}, number
    eight = by_number["14.20"].fit  # a vertical knife-edge eight: bottom to bottom only
    assert not eight["BB"].awkward and eight["MM"].awkward
    assert by_number["K.11"].fit["MM"].awkward and not by_number["K.11"].fit["BB"].awkward
    # a spin that does not lose height keeps its own flags (J.38-J.45 enter with the spin)
    assert not by_number["J.38"].fit["TT"].awkward


# ------------------------------------------------------------------ packaged catalogue and redraw seeds (feedback 2026-12-08, T)

def test_the_packaged_catalogue_is_the_rulebook_fixture():
    from pyolan.f3a.unknown import load_catalogue, load_packaged_catalogue

    assert load_packaged_catalogue() == load_catalogue(DATA / "rulebook_2026.json")
    assert set(load_packaged_catalogue()) == {f.number for f in load_index().figures}


def test_redraw_seeds_are_a_fixed_sequence_of_the_seed():
    from pyolan.f3a.unknown import redraw_seeds

    assert redraw_seeds(7, 3) == redraw_seeds(7, 3) and redraw_seeds(7, 3)[:2] == redraw_seeds(7, 2)
    assert redraw_seeds(7, 3) != redraw_seeds(8, 3) and len(set(redraw_seeds(7, 3) + [7])) == 4
    assert all(0 <= s < 2**31 for s in redraw_seeds(7, 3))
