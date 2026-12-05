"""The helpers of scripts/layout_generated_unknowns.py (the layout runs themselves are minutes; not here)."""

import importlib.util
from pathlib import Path
from types import SimpleNamespace

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "layout_generated_unknowns.py"
spec = importlib.util.spec_from_file_location("layout_generated_unknowns", SCRIPT)
script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(script)


def test_seed_ranges():
    assert script.parse_seeds("1-3,7,9-10") == [1, 2, 3, 7, 9, 10]


def test_settings_fields_are_converted():
    s = script.make_settings('{"require": ["spin"], "k6": [0, 2], "avoid_awkward": false}')
    assert s.require == frozenset({"spin"}) and s.k6 == (0, 2) and not s.avoid_awkward
    assert script.make_settings(None) == script.Settings()


def test_layout_names_become_catalogue_numbers_and_failures_are_summarised():
    numbers = ["01.9", "A.5", "02.1"]
    result = SimpleNamespace(
        success=False, warnings=["m0: awkward height pair (MID to MID)"],
        report={"errors": ["m1: exit height missed by 31.7 m", "m1 option 0: entry is outside the chosen height tolerance"]},
    )
    row = script.row_of(4, SimpleNamespace(numbers=numbers), result, 12.34, None)
    assert row["errors"][0] == "A.5@1: exit height missed by 31.7 m" and row["warnings"][0].startswith("01.9@0:")
    raised = script.row_of(5, SimpleNamespace(numbers=numbers), None, 1.0, "ValueError: boom")
    text = script.summarise([row, raised, dict(row, seed=6, success=True, errors=[])])
    assert text.startswith("1 of 3 laid out") and "A.5 (2)" in text and "ValueError: boom" in text
