"""Design view: one diagram at a time, optional Graphviz class diagram. Offline."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

from src.core.state import UMLDiagrams
from src.ui.app import _class_diagram_dot

SHOWCASE = Path("showcases/01_small_task_tracker/p7_maintenance/design.json")

_SCRIPT = """
from pathlib import Path
from src.core.state import UMLDiagrams
from src.ui.app import render_design
design = UMLDiagrams.model_validate_json(Path(r"{path}").read_text(encoding="utf-8"))
render_design(design, view="test")
"""


def _design() -> UMLDiagrams:
    return UMLDiagrams.model_validate_json(SHOWCASE.read_text(encoding="utf-8"))


def test_graphviz_class_diagram_shows_every_class_and_escapes_html():
    dot = _class_diagram_dot(_design().class_diagram)
    assert dot.startswith("digraph UML {") and dot.endswith("}")
    for name in ("Task", "TaskStatus", "TaskRepository", "TaskService"):
        assert f"<B>{name}</B>" in dot
    # Members such as "list[Task]" must not break the HTML-like label.
    assert "<Task>" not in dot.replace("<B>Task</B>", "")


def test_no_graphviz_view_for_a_diagram_without_classes():
    assert _class_diagram_dot("classDiagram\n") == ""


def test_picker_shows_one_diagram_and_toggles_the_graphviz_view():
    page = AppTest.from_string(_SCRIPT.format(path=SHOWCASE.resolve()), default_timeout=30).run()
    assert not page.exception
    picker = page.selectbox(key="diagram_test")
    assert len(picker.options) == 7
    assert picker.value == "class_diagram"

    page.toggle(key="graphviz_test").set_value(True).run()
    assert not page.exception

    picker.set_value("sequence_diagram").run()
    assert not page.exception
    assert not page.toggle  # the simplified view exists only for the class diagram
