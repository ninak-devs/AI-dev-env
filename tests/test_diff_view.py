"""The "Changes" view: earlier versions of an artefact against the current one."""

from __future__ import annotations

from streamlit.testing.v1 import AppTest

from src.agents.p4_codegen.agent import _GeneratedCodePayload
from src.core.state import (
    DeploymentArtefacts,
    GeneratedCode,
    PhaseResult,
    ProjectState,
    RequirementsDocument,
    SystemRequirement,
    UMLDiagrams,
)
from src.orchestration.graph import Orchestrator
from src.orchestration.nodes import P4
from src.ui import pipeline_view
from src.ui.diff_view import artefact_texts, diff_texts, versions
from tests.test_orchestration import APPROVE, CODE_FILES, StubClient, _approved_state


def _state(files, phase=P4, status="AWAITING_REVIEW") -> ProjectState:
    return ProjectState(
        project_name="p",
        current_phase=phase,
        code=GeneratedCode(files=files),
        phase_results=[PhaseResult(phase=phase, status=status, agent_message="")],
    )


def test_texts_for_every_artefact_kind():
    req = RequirementsDocument(system_requirements=[SystemRequirement(
        id="REQ-1.1", user_requirement_ref="UR-1", title="Done",
        specification="A task can be marked done.", acceptance_criteria=["done is True"],
    )])
    assert "REQ-1.1 Done (UR-1)" in artefact_texts(req)["System requirements"]
    design = UMLDiagrams(class_diagram="classDiagram\n  class Task")
    assert artefact_texts(design) == {"Class Diagram": "classDiagram\n  class Task"}
    deploy = DeploymentArtefacts(dockerfile="FROM python", run_script="python -m app")
    assert set(artefact_texts(deploy)) == {"Dockerfile", "run.sh"}
    assert artefact_texts(None) == {}


def test_versions_skip_unchanged_states_and_are_labelled():
    history = [
        ProjectState(project_name="p"),  # no code yet
        _state({"app/a.py": "x = 1\n"}),
        _state({"app/a.py": "x = 1\n"}, status="APPROVED"),  # same code, approved
        _state({"app/a.py": "x = 2\n", "app/b.py": "y = 1\n"}),
    ]
    found = versions(history, "code")
    assert [label for label, _ in found] == ["v1 · P4 Code, for review", "v2 · P4 Code, for review"]


def test_diff_names_added_changed_and_removed_parts():
    changes = diff_texts(
        {"app/a.py": "x = 1\ny = 2\n", "app/old.py": "gone\n"},
        {"app/a.py": "x = 1\ny = 3\n", "app/new.py": "fresh\n"},
    )
    by_name = {name: (diff, plus, minus) for name, diff, plus, minus in changes}
    assert set(by_name) == {"app/a.py", "app/new.py", "app/old.py"}
    assert by_name["app/a.py"][1:] == (1, 1)
    assert "-y = 2" in by_name["app/a.py"][0] and "+y = 3" in by_name["app/a.py"][0]
    assert by_name["app/new.py"][1:] == (1, 0)
    assert by_name["app/old.py"][1:] == (0, 1)


def test_history_holds_the_code_before_and_after_a_change_request():
    changed = dict(CODE_FILES, **{"app/models.py": CODE_FILES["app/models.py"] + "\n# due date\n"})
    stub = StubClient({_GeneratedCodePayload: [{"files": dict(CODE_FILES)}, {"files": changed}]})
    orch = Orchestrator(stub)
    orch.start("d1", _approved_state(P4))
    orch.resume("d1", {"action": "refine", "feedback": "add a due date"})

    found = versions(orch.history("d1"), "code")
    assert len(found) == 2
    changes = diff_texts(found[0][1], found[1][1])
    assert [name for name, *_ in changes] == ["app/models.py"]
    assert "+# due date" in changes[0][1]


_SCRIPT = """
from src.ui.app import (render_requirements, render_design, render_audit,
                        _render_code, _render_tests, _render_deployment)
from src.ui.pipeline_view import render_pipeline_tab
render_pipeline_tab({"requirements": render_requirements, "design": render_design,
                     "audit": render_audit, "code": _render_code,
                     "tests": _render_tests, "deployment": _render_deployment})
"""


def test_phase_tab_shows_what_changed_after_feedback(monkeypatch):
    changed = dict(CODE_FILES, **{"app/models.py": CODE_FILES["app/models.py"] + "\n# due date\n"})
    stub = StubClient({_GeneratedCodePayload: [{"files": dict(CODE_FILES)}, {"files": changed}]})
    orch = Orchestrator(stub)
    monkeypatch.setattr(pipeline_view, "get_orchestrator", lambda: orch)
    orch.start("d2", _approved_state(P4))

    page = AppTest.from_string(_SCRIPT, default_timeout=30)
    page.session_state["pl_thread_id"] = "d2"
    page.session_state["pl_chat"] = []
    page.session_state["main_tabs"] = "P4 Code"
    page.run()
    assert any("Only one version so far" in c.value for c in page.caption)

    page.text_area(key="pl_feedback").input("add a due date")
    next(b for b in page.button if b.label == "Request change").click().run()
    assert not page.exception
    assert page.session_state["main_tabs"] == "P4 Code"
    assert any("1 part(s) changed" in m.value for m in page.markdown)
    assert any("+# due date" in c.value for c in page.code)
    assert page.selectbox(key="pl_changes_P4 Code_code_version_2").value.startswith("v1")

    orch.resume("d2", APPROVE)  # the approved code stays the same version
    page.run()
    assert any("1 part(s) changed" in m.value for m in page.markdown)


def test_a_new_version_resets_the_comparison_to_the_previous_one(monkeypatch):
    v2 = dict(CODE_FILES, **{"app/models.py": CODE_FILES["app/models.py"] + "\n# v2\n"})
    v3 = dict(v2, **{"app/models.py": v2["app/models.py"] + "# v3\n"})
    stub = StubClient({_GeneratedCodePayload: [{"files": dict(CODE_FILES)}, {"files": v2}, {"files": v3}]})
    orch = Orchestrator(stub)
    monkeypatch.setattr(pipeline_view, "get_orchestrator", lambda: orch)
    orch.start("d3", _approved_state(P4))
    orch.resume("d3", {"action": "refine", "feedback": "v2"})
    page = AppTest.from_string(_SCRIPT, default_timeout=30)
    page.session_state["pl_thread_id"] = "d3"
    page.session_state["pl_chat"] = []
    page.session_state["main_tabs"] = "P4 Code"
    page.run()
    page.selectbox(key="pl_changes_P4 Code_code_version_2").set_value("v1 · P4 Code, for review").run()
    orch.resume("d3", {"action": "refine", "feedback": "v3"})
    page.run()
    # Three versions now: the comparison starts at v2, the one before the current.
    assert page.selectbox(key="pl_changes_P4 Code_code_version_3").value.startswith("v2")
    assert any("+# v3" in c.value for c in page.code)
    assert not any("+# v2" in c.value for c in page.code)
