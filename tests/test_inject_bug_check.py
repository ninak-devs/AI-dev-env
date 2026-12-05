"""Offline checks for scripts/inject_bug_check.py (no Docker needed).

The sandbox runs themselves need Docker; these tests make sure the mutations
still apply to the committed showcase code, so the C7 evidence can always be
regenerated.
"""

from pathlib import Path

import pytest

from scripts.inject_bug_check import (
    MUTATIONS,
    SHOWCASES,
    _qualify,
    apply_mutation,
    read_tests_from_disk,
)
from src.agents.p7_maintenance.agent import read_code_from_disk


@pytest.mark.parametrize("mutation", MUTATIONS, ids=lambda m: m.showcase)
def test_mutation_applies_exactly_once_to_committed_code(mutation):
    code = read_code_from_disk(SHOWCASES / mutation.showcase)
    mutated = apply_mutation(code, mutation)
    assert mutated[mutation.file] != code[mutation.file].replace("\r\n", "\n")
    # Only the targeted file changes, and the original dict is untouched.
    assert {k for k in code if code[k] != mutated[k]} == {mutation.file}


@pytest.mark.parametrize("mutation", MUTATIONS, ids=lambda m: m.showcase)
def test_showcase_has_a_test_suite(mutation):
    tests = read_tests_from_disk(SHOWCASES / mutation.showcase)
    assert any(Path(p).name.startswith("test_") for p in tests)


def test_mutation_that_no_longer_matches_is_reported():
    mutation = MUTATIONS[0]
    with pytest.raises(ValueError, match="occurs 0 times"):
        apply_mutation({mutation.file: "nothing to see"}, mutation)


def test_failure_lines_get_their_file_back():
    tests = {"tests/test_a.py": "def test_x():\n    pass\n", "tests/test_b.py": "def test_y(): pass"}
    assert _qualify("FAILED ../dev::test_x - assert 1 == 2", tests) == (
        "tests/test_a.py::test_x - assert 1 == 2"
    )
    assert _qualify("FAILED ../dev::test_y[case1]", tests) == "tests/test_b.py::test_y[case1]"
    assert _qualify("FAILED ../dev::test_unknown - boom", tests) == "test_unknown - boom"
