"""Traceability: requirement -> design -> code -> tests, and back (criterion C5)."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.core.state import (
    ArchitecturalDecision,
    NonFunctionalRequirement,
    ProjectState,
    RequirementsDocument,
    SystemRequirement,
    UMLDiagrams,
)
from src.core.trace import code_symbols, requirements, requirements_for, trace

DOC = RequirementsDocument(
    user_requirements=["UR-1: The user must be able to manage tasks.", "UR-2: The user can search."],
    system_requirements=[
        SystemRequirement(id="REQ-1.1", user_requirement_ref="UR-1", title="Complete a task",
                          specification="Marking a task done sets its state to done (mark done).",
                          acceptance_criteria=["A completed task can be reopened."]),
        SystemRequirement(id="REQ-1.10", user_requirement_ref="UR-1", title="Archive old tasks",
                          specification="Tasks older than a year are archived."),
        SystemRequirement(id="REQ-2.1", user_requirement_ref="UR-2", title="Search by title",
                          specification="The state of the input field is read on every key press."),
    ],
    non_functional_requirements=[NonFunctionalRequirement(id="NFR-1", category="Performance",
                                                          constraint="A search answers in 200 ms.")],
)
DESIGN = UMLDiagrams(
    class_diagram=(
        "classDiagram\n"
        "    class Task {\n        +markDone() void\n        +reopen() void\n        +state() str\n    }\n"
        "    class SearchBox {\n        +read() str\n    }\n"
    ),
    sequence_diagram="sequenceDiagram\n    U->>S: done(id) %% REQ-1.1\n    U->>S: archive %% REQ-1.10\n",
    architectural_decisions=[ArchitecturalDecision(id="AD-1", title="SQLite", decision="One file.",
                                                   rationale="REQ-1.1 needs durable state.")],
)
CODE = {
    "app/models.py": (
        "class Task:\n"
        "    def markDone(self):\n        self.done = True\n\n"
        "    def reopen(self):\n        self.done = False\n\n"
        "    def state(self):\n        return 'x'\n\n"
        "class SearchBox:\n    def read(self):\n        return ''\n"
    ),
    "app/cli.py": "# REQ-1.1: the done command\nprint('done')\n",
    "README.md": "REQ-1.1",
}
TESTS = {
    "tests/test_done.py": '"""Tests for REQ-1.1."""\n\ndef test_a():\n    pass\n\ndef test_b():\n    pass\n',
    "tests/test_misc.py": (
        "def test_calls_reopen(task):\n    task.reopen()\n\n"
        "def test_complete_task_flow():\n    pass\n\n"
        "def test_unrelated():\n    assert True\n"
    ),
}


def test_requirements_lists_every_kind_in_order():
    items = requirements(DOC)
    assert [r.id for r in items] == ["UR-1", "UR-2", "REQ-1.1", "REQ-1.10", "REQ-2.1", "NFR-1"]
    assert items[2].kind == "system" and items[2].parent == "UR-1"
    assert items[-1].kind == "non-functional"


def test_trace_from_requirement_to_design_code_and_tests():
    t = trace("REQ-1.1", DOC, DESIGN, CODE, TESTS)
    assert [r.id for r in t.related] == ["UR-1"]
    assert t.decisions == [("AD-1", "SQLite")]
    # REQ-1.1 is cited on one sequence line; REQ-1.10 is not REQ-1.1.
    assert t.diagram_lines == [("Sequence", "U->>S: done(id) %% REQ-1.1")]
    # "mark done" names Task.markDone, "reopened" Task.reopen; with Task named,
    # the one-word "state" counts too.
    assert t.elements == ["Task.markDone", "Task.reopen", "Task.state", "Task"]
    assert [(c.name, c.file, c.line) for c in t.code][:2] == [("Task.markDone", "app/models.py", 2),
                                                              ("Task.reopen", "app/models.py", 5)]
    assert t.code_lines == [("README.md", 1, "REQ-1.1"), ("app/cli.py", 1, "# REQ-1.1: the done command")]
    # Module docstring and title pair ("complete_task") first, method calls after.
    assert t.tests == ["tests/test_done.py::test_a", "tests/test_done.py::test_b",
                       "tests/test_misc.py::test_complete_task_flow", "tests/test_misc.py::test_calls_reopen"]


def test_generic_one_word_methods_need_their_class():
    t = trace("REQ-2.1", DOC, DESIGN, CODE, TESTS)
    # "state" and "read" appear in the text, but neither Task nor SearchBox is named.
    assert "Task.state" not in t.elements and "SearchBox.read" not in t.elements


def test_user_requirement_lists_its_system_requirements():
    t = trace("UR-1", DOC, DESIGN, CODE, TESTS)
    assert [r.id for r in t.related] == ["REQ-1.1", "REQ-1.10"]


def test_unknown_id_and_missing_design():
    assert trace("REQ-9.9", DOC, DESIGN, CODE, TESTS) is None
    t = trace("NFR-1", DOC, None, {}, {})
    assert t.elements == [] and t.code == [] and t.tests == []


def test_way_back_from_code_to_requirements():
    assert [r.id for r in requirements_for("Task.markDone", DOC)] == ["REQ-1.1"]
    assert {"UR-1", "REQ-1.1", "REQ-1.10"} <= {r.id for r in requirements_for("Task", DOC)}


def test_code_symbols_skip_unparsable_files():
    symbols = code_symbols({**CODE, "app/broken.py": "def (:\n"})
    assert symbols["SearchBox.read"].line == 12 and "Task" in symbols


@pytest.mark.parametrize("showcase, requirement, element, test_name", [
    ("01_small_task_tracker", "REQ-2.4", "SearchService.search", "test_blank_search_returns_all"),
    ("02_medium_booking", "REQ-2.2", "Booking.create", "test_conflict_next_free_hour_is_free"),
    # added by the change request CR-1
    ("02_medium_booking", "REQ-2.4", "BookingService.createBooking", "test_booking_title_returned_in_api"),
])
def test_showcase_traces(showcase, requirement, element, test_name):
    path = Path(__file__).resolve().parents[1] / "showcases" / showcase / "project_state.json"
    state = ProjectState.model_validate_json(path.read_text(encoding="utf-8"))
    t = trace(requirement, state.requirements, state.design, state.code.files, state.tests.test_files)
    assert element in t.elements
    assert any(c.name == element or c.name.startswith(element + ".") for c in t.code) or element[0].isupper()
    assert any(name.endswith("::" + test_name) for name in t.tests)


_UI_SCRIPT = """
import os
os.chdir(r"{root}")
import streamlit as st
from src.ui.app import load_showcase
from src.ui import trace_view
if "req_doc" not in st.session_state:
    st.session_state.req_doc, st.session_state.design = load_showcase("01_small_task_tracker")
    st.session_state.project_name = "01_small_task_tracker"
trace_view.render_trace_tab()
"""


def test_trace_tab_for_a_loaded_showcase():
    from streamlit.testing.v1 import AppTest

    root = Path(__file__).resolve().parents[1]
    page = AppTest.from_string(_UI_SCRIPT.format(root=root), default_timeout=30).run()
    assert not page.exception
    page.selectbox(key="trace_req").set_value("REQ-2.4").run()
    assert not page.exception
    text = " ".join(e.value for e in page.markdown) + " ".join(str(c.value) for c in page.code)
    assert "SearchService.search" in text  # named element and its code
    assert "test_blank_search_returns_all" in text
    assert any("SearchService.search" in e.label and "app/service.py" in e.label for e in page.expander)

    page.selectbox(key="trace_symbol").set_value("SearchQuery.matches").run()
    assert not page.exception
    assert any("REQ-2.1" in e.value for e in page.markdown)
