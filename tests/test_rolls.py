import numpy as np
import schemas.positioning as pos

from pyolan.rolls import OlanRoll, oroll_re, ro, sn


def test_oroll_re():
    assert oroll_re.search("2f").group(0) == "2f"
    assert oroll_re.search("2").group(0) == "2"
    assert oroll_re.search("24is").group(0) == "24is"


def check_roll_parse(roll, expected):
    assert OlanRoll.parse(roll).roll_arr == expected


def test_parse_roll():
    check_roll_parse("1", [ro(1)])
    check_roll_parse("1f", [sn(1, False)])
    check_roll_parse("1f,1f", [sn(1, False), sn(-1, False)])
    check_roll_parse("1f;1f", [sn(1, False), sn(1, False)])
    check_roll_parse("22;1", [ro(0.5), ro(0.5), ro(1)])
    check_roll_parse("22;1", [ro(0.5), ro(0.5), ro(1)])
    # a leading "," reverses the first roll, a leading ";" keeps it (OpenAero; F23)
    check_roll_parse(",8", [ro(-1 / 8), ro(-1 / 8)])
    check_roll_parse(";8", [ro(1 / 8), ro(1 / 8)])
    check_roll_parse(",2,2", [ro(-1 / 2), ro(1 / 2)])


def check_olanroll(rollstr, angles, rtypes):
    oroll: OlanRoll = OlanRoll.parse(rollstr)
    assert oroll.angles() == angles
    assert oroll.rolltypes() == rtypes


def test_olanroll():
    check_olanroll("1", pos.r(1), "roll")
    check_olanroll("1f", pos.r(1), "snap")
    check_olanroll("1f,1f", pos.r([1, -1]), "snap")
    check_olanroll("1f;1f", pos.r([1, 1]), "snap")
    check_olanroll("22", pos.r([0.5, 0.5]), "roll")
    check_olanroll("22,1f", pos.r([0.5, 0.5, -1]), "rrs")
    check_olanroll("1s,1f", pos.r([1, -1]), "-s")
    # a negative snap ("if") is the builder's "n": it breaks the other way in pitch
    check_olanroll("1if", pos.r(1), "n")
    check_olanroll("3if,3if", pos.r([0.75, -0.75]), "nn")
    check_olanroll("3f,3if", pos.r([0.75, -0.75]), "sn")
    check_olanroll("22,1if", pos.r([0.5, 0.5, -1]), "rrn")


def test_olanroll_single():
    check_olanroll("f", pos.r(1), "snap")


def test_oroll_pfc_roll():
    assert OlanRoll.parse("88").pfc_roll() == "8x8"

    assert OlanRoll.parse("2,2f").pfc_roll() == pos.r([0.5, -0.5])


def test_point_roll_and_separate_rolls_stay_distinct():
    """F14: "24" is one two point roll, "4;4" two quarter rolls; same geometry."""
    points, separate = OlanRoll.parse("24").roll_arr, OlanRoll.parse("4;4").roll_arr
    assert points == separate
    assert [r.piece for r in points] == [0, 0]
    assert [r.piece for r in separate] == [0, 1]


def test_separator_with_no_roll_adds_none():
    """F6: OpenAero reads a trailing ";" or "," as nothing."""
    assert OlanRoll.parse("4,").roll_arr == [ro(0.25)]
    assert OlanRoll.parse("5s;").turns() == [1.25]


def test_a_reversed_point_roll_is_passed_as_angles():
    """The builder's "NxM" point roll string has no sign (F23)."""
    assert OlanRoll.parse("24").pfc_roll() == "2x4"
    np.testing.assert_allclose(OlanRoll.parse(",24").pfc_roll(), np.radians([-90, -90]))
