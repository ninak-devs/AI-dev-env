"""P7 drift detection, repair and the demo scenario (Person 3). Offline."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

from src.agents.p4_codegen.exporter import export_code_artefacts, export_test_artefacts
from src.agents.p7_maintenance.agent import _CodeRepairPayload, read_code_from_disk
from src.agents.p7_maintenance.drift import align_uml, detect_drift
from src.core.state import (
    GeneratedCode,
    ProjectState,
    RequirementsDocument,
    SystemRequirement,
    TestResult as P5TestResult,
    UMLDiagrams,
)
from src.orchestration.graph import Orchestrator
from src.orchestration.nodes import DONE, P5_GEN, P7
from src.ui import pipeline_view

CLASS_DIAGRAM = """classDiagram
  class Task {
    +String title
    +bool done
    +markDone() void
  }
  class TaskStatus {
    <<enumeration>>
    Open
    Completed
  }
  class TaskList {
    +add(task) void
  }
  TaskList "1" --> "0..*" Task : contains
"""

MODELS = (
    "from enum import Enum\n\n"
    "class TaskStatus(Enum):\n"
    "    OPEN = 'open'\n"
    "    COMPLETED = 'completed'\n\n"
    "class Task:\n"
    "    def __init__(self, title):\n"
    "        self.title = title\n"
    "        self.done = False\n"
    "        self._cache = None\n\n"
    "    def markDone(self):\n"
    "        self.done = True\n\n"
    "    def _helper(self):\n"
    "        return 1\n\n"
    "class TaskList:\n"
    "    def __init__(self):\n"
    "        self.items = []\n\n"
    "    def add(self, task):\n"
    "        self.items.append(task)\n"
)
ERRORS = "class AppError(Exception):\n    pass\n\nclass NotFound(AppError):\n    pass\n"
FILES = {"app/__init__.py": "", "app/models.py": MODELS, "app/errors.py": ERRORS}
RENAMED = {**FILES, "app/models.py": MODELS.replace("def markDone(", "def complete(")}


def _keys(report):
    return {(i.kind, i.direction, i.class_name, i.member, i.severity) for i in report.items}


# ---------------------------------------------------------------------------
# Detection
# ---------------------------------------------------------------------------
def test_matching_code_has_no_drift_and_exceptions_are_info():
    report = detect_drift(CLASS_DIAGRAM, FILES)
    assert not report.has_drift
    keys = _keys(report)
    assert ("class", "missing_in_uml", "AppError", "", "info") in keys
    assert ("class", "missing_in_uml", "NotFound", "", "info") in keys  # transitive
    assert ("attribute", "missing_in_uml", "TaskList", "items", "info") in keys
    # Private members are never compared.
    assert not any(i.member in ("_cache", "_helper") for i in report.items)


def test_renamed_method_is_drift_in_both_directions():
    report = detect_drift(CLASS_DIAGRAM, RENAMED)
    drift = {(i.kind, i.direction, i.class_name, i.member) for i in report.drift_items()}
    assert drift == {
        ("method", "missing_in_code", "Task", "markDone"),
        ("method", "missing_in_uml", "Task", "complete"),
    }
    code_side = next(i for i in report.drift_items() if i.member == "complete")
    assert code_side.location.startswith("app/models.py:")


def test_extra_class_enum_value_and_missing_class():
    files = {
        **FILES,
        "app/models.py": MODELS.replace("    COMPLETED = 'completed'\n",
                                        "    COMPLETED = 'completed'\n    ARCHIVED = 'archived'\n")
                               .replace("class TaskList:", "class TaskService:\n    def run(self):\n"
                                        "        pass\n\nclass Unused:"),
    }
    drift = {(i.kind, i.direction, i.class_name, i.member) for i in detect_drift(CLASS_DIAGRAM, files).drift_items()}
    assert ("enum_value", "missing_in_uml", "TaskStatus", "ARCHIVED") in drift
    assert ("class", "missing_in_uml", "TaskService", "") in drift
    assert ("class", "missing_in_code", "TaskList", "") in drift


def test_showcase_one_drift_before_and_after_maintenance():
    """The approved P3 design lacks two classes of the final code: one the
    drift check found in P7 (ValidationResult) and one added by CR-1
    (TaskPriority). The maintained design has no drift."""
    base = Path("showcases/01_small_task_tracker")
    code = GeneratedCode.model_validate_json((base / "p4_code/code.json").read_text(encoding="utf-8"))
    design = UMLDiagrams.model_validate_json((base / "p2_design/design.json").read_text(encoding="utf-8"))
    report = detect_drift(design.class_diagram, code.files)
    assert {(i.kind, i.direction, i.class_name) for i in report.drift_items()} == {
        ("class", "missing_in_uml", "ValidationResult"),
        ("class", "missing_in_uml", "TaskPriority"),
    }
    info_classes = {i.class_name for i in report.info_items() if i.kind == "class"}
    assert info_classes == {"StorageError", "TaskNotFoundError", "ValidationError"}

    maintained = UMLDiagrams.model_validate_json(
        (base / "p7_maintenance/design.json").read_text(encoding="utf-8"))
    assert not detect_drift(maintained.class_diagram, code.files).has_drift


# ---------------------------------------------------------------------------
# Repair: diagram follows code
# ---------------------------------------------------------------------------
def test_align_uml_removes_drift_for_rename_and_new_class():
    files = {**RENAMED, "app/service.py": "class TaskService:\n    def __init__(self, repo):\n"
             "        self.repo = repo\n\n    def create(self, title):\n        pass\n"}
    report = detect_drift(CLASS_DIAGRAM, files)
    assert report.has_drift
    aligned = align_uml(CLASS_DIAGRAM, report, files)

    assert "+complete()" in aligned
    assert "markDone" not in aligned
    assert "class TaskService {" in aligned and "+create(title)" in aligned
    assert "AppError" not in aligned  # info items stay out of the diagram
    assert not detect_drift(aligned, files).has_drift


# ---------------------------------------------------------------------------
# Graph
# ---------------------------------------------------------------------------
class StubClient:
    def __init__(self, payloads=()):
        self.payloads = list(payloads)
        self.calls = []
        self.use_cache = True

    def call_structured(self, system_prompt, user_prompt, response_model, **kwargs):
        self.calls.append({"user": user_prompt, "model": response_model})
        payload = self.payloads.pop(0)
        return response_model(**payload) if isinstance(payload, dict) else payload


def _p7_state(files) -> ProjectState:
    req = RequirementsDocument(
        raw_prompt="tracker", is_approved=True, user_requirements=["UR-1"],
        system_requirements=[SystemRequirement(id="REQ-1", user_requirement_ref="UR-1",
                                               title="t", specification="s")],
    )
    return ProjectState(
        project_name="demo", current_phase=P7, requirements=req,
        design=UMLDiagrams(class_diagram=CLASS_DIAGRAM, is_approved=True),
        code=GeneratedCode(files=dict(files), is_approved=True),
        tests=P5TestResult(test_files={"tests/test_models.py": "def test_x():\n    assert True\n"}),
    )


def test_p7_blocks_approval_and_align_uml_fixes_diagram(tmp_path):
    orch = Orchestrator(StubClient(), export_dir=tmp_path)
    state = orch.start("d1", _p7_state(RENAMED))
    assert state.current_phase == P7
    assert state.drift_detected
    assert "Drift detected: 2" in state.pending_review.agent_message

    state = orch.resume("d1", {"action": "approve"})
    assert "Drift between class diagram and code remains" in state.pending_review.agent_message

    state = orch.resume("d1", {"action": "align_uml"})
    assert not state.drift_detected
    assert "+complete()" in state.design.class_diagram
    # The changed diagram is audited again, and the result is reported.
    audit = state.design.consistency_check
    assert audit is not None and any("aligned to the code" in c for c in audit.checks_performed)
    assert "Design audit:" in state.pending_review.agent_message

    state = orch.resume("d1", {"action": "approve"})
    assert state.current_phase == DONE  # code untouched in P7, nothing to re-test
    aligned = (tmp_path / "demo" / "p7_maintenance" / "03_class.mmd").read_text(encoding="utf-8")
    assert "+complete()" in aligned


def test_p7_align_code_uses_llm_then_retests(tmp_path):
    stub = StubClient([_CodeRepairPayload(files={"app/models.py": MODELS}, notes="Renamed back.")])
    orch = Orchestrator(stub, export_dir=tmp_path)
    orch.start("d2", _p7_state(RENAMED))

    state = orch.resume("d2", {"action": "align_code"})
    assert not state.drift_detected
    assert "def markDone(" in state.code.files["app/models.py"]
    assert "Renamed back." in state.pending_review.agent_message
    assert "complete" in stub.calls[0]["user"]  # the drift was sent to the model

    state = orch.resume("d2", {"action": "approve"})
    assert state.current_phase == P5_GEN  # changed code goes through testing again
    assert "Reusing the reviewed test suite" in state.pending_review.agent_message


def test_p7_edit_reloads_code_and_rechecks():
    orch = Orchestrator(StubClient())
    state = orch.start("d3", _p7_state(FILES))
    assert not state.drift_detected

    edited = GeneratedCode(files=RENAMED).model_dump()
    state = orch.resume("d3", {"action": "edit", "edited": edited})
    assert state.current_phase == P7
    assert state.drift_detected


def test_align_actions_only_in_p7():
    orch = Orchestrator(StubClient([{"files": {"app/models.py": MODELS}}]))
    state = _p7_state(FILES)
    state.current_phase = "P4_CODE"
    orch.start("d4", state)
    result = orch.resume("d4", {"action": "align_uml"})
    assert result.pending_review.agent_message.startswith("Not possible")


# ---------------------------------------------------------------------------
# Demo scenario in the UI: edit code on disk -> drift -> repair
# ---------------------------------------------------------------------------
_APP = """
from src.ui.app import (render_requirements, render_design, render_audit,
                        _render_code, _render_tests, _render_deployment)
from src.ui.pipeline_view import render_pipeline_tab
render_pipeline_tab({"requirements": render_requirements, "design": render_design,
                     "audit": render_audit, "code": _render_code,
                     "tests": _render_tests, "deployment": _render_deployment})
"""


def _button(page, label):
    return next(b for b in page.button if b.label == label)


def test_demo_scenario_manual_edit_detected_and_repaired_in_ui(tmp_path, monkeypatch):
    project = tmp_path / "demo"
    export_code_artefacts(project, GeneratedCode(files=FILES))
    export_test_artefacts(project, _p7_state(FILES).tests)
    stub = StubClient([_CodeRepairPayload(files={"app/models.py": MODELS})])
    orch = Orchestrator(stub, export_dir=tmp_path)
    monkeypatch.setattr(pipeline_view, "get_orchestrator", lambda: orch)

    page = AppTest.from_string(_APP, default_timeout=30)
    base = _p7_state(FILES)
    page.session_state["req_doc"] = base.requirements
    page.session_state["design"] = base.design
    page.session_state["project_name"] = "demo"
    page.run()

    _button(page, "Start drift check (P7)").click().run()
    assert not page.exception
    thread = page.session_state.pl_thread_id
    assert not orch.get_state(thread).drift_detected

    # 1. The developer renames a method by hand in the IDE.
    models = project / "p4_code" / "app" / "models.py"
    models.write_text(models.read_text(encoding="utf-8").replace("def markDone(", "def complete("),
                      encoding="utf-8")

    # 2. P7 re-reads the code and detects the drift.
    _button(page, "Reload code from disk").click().run()
    assert not page.exception
    assert orch.get_state(thread).drift_detected
    assert any("Drift detected" in e.value for e in page.error)

    # 3. Repair through the UI: the code follows the diagram.
    _button(page, "Update code from diagram").click().run()
    assert not page.exception
    state = orch.get_state(thread)
    assert not state.drift_detected
    assert "def markDone(" in state.code.files["app/models.py"]

    # 4. Approving writes the repaired code back and re-runs the tests.
    _button(page, "Approve & continue").click().run()
    final = orch.get_state(thread)
    assert final.current_phase == P5_GEN
    assert final.pending_review.status == "AWAITING_REVIEW"
    assert "def markDone(" in read_code_from_disk(project)["app/models.py"]


def test_p7_validates_code_that_did_not_come_from_p4():
    """Code read from disk had no validation result and showed as failed."""
    orch = Orchestrator(StubClient())
    state = orch.start("d6", _p7_state(FILES))
    assert state.code.validation_ok
    assert state.code.validation_issues == []

    broken = {**FILES, "app/models.py": MODELS.replace("class TaskList", "class Other")}
    state = orch.resume("d6", {"action": "edit", "edited": GeneratedCode(files=broken).model_dump()})
    assert not state.code.validation_ok
    assert any("TaskList" in issue for issue in state.code.validation_issues)


# A design change after deployment: Task gets a new method in the diagram.
ARCHIVED_DIAGRAM = CLASS_DIAGRAM.replace("    +markDone() void\n", "    +markDone() void\n    +archive() void\n")
ARCHIVED_MODELS = MODELS.replace(
    "    def _helper(self):", "    def archive(self):\n        self.done = True\n\n    def _helper(self):")


def test_design_change_in_p7_propagates_to_the_code(tmp_path):
    """C2: change the diagram -> drift -> 'Update code from diagram' -> tested again."""
    stub = StubClient([_CodeRepairPayload(files={"app/models.py": ARCHIVED_MODELS}, notes="Added archive.")])
    orch = Orchestrator(stub, export_dir=tmp_path)
    state = orch.start("d7", _p7_state(FILES))
    assert not state.drift_detected

    edited = state.design.model_copy(update={"class_diagram": ARCHIVED_DIAGRAM}).model_dump()
    state = orch.resume("d7", {"action": "edit_design", "edited": edited})
    assert state.current_phase == P7
    assert "+archive() void" in state.design.class_diagram
    assert state.drift_detected
    assert "The developer changed the design" in state.pending_review.agent_message
    assert any(i.member == "archive" for i in state.drift_report.drift_items())

    state = orch.resume("d7", {"action": "align_code"})
    assert not state.drift_detected
    assert "def archive(" in state.code.files["app/models.py"]

    state = orch.resume("d7", {"action": "approve"})
    assert state.current_phase == P5_GEN  # the changed code is tested again
    exported = (tmp_path / "demo" / "p7_maintenance" / "03_class.mmd").read_text(encoding="utf-8")
    assert "+archive() void" in exported


def test_edit_design_needs_the_edited_design():
    orch = Orchestrator(StubClient())
    orch.start("d8", _p7_state(FILES))
    state = orch.resume("d8", {"action": "edit_design"})
    assert "needs the edited design" in state.pending_review.agent_message


def test_design_change_form_in_the_ui(tmp_path, monkeypatch):
    project = tmp_path / "demo"
    export_code_artefacts(project, GeneratedCode(files=FILES))
    orch = Orchestrator(StubClient(), export_dir=tmp_path)
    monkeypatch.setattr(pipeline_view, "get_orchestrator", lambda: orch)

    page = AppTest.from_string(_APP, default_timeout=30)
    base = _p7_state(FILES)
    page.session_state["req_doc"] = base.requirements
    page.session_state["design"] = base.design
    page.session_state["project_name"] = "demo"
    page.run()
    _button(page, "Start drift check (P7)").click().run()
    thread = page.session_state.pl_thread_id

    area = next(a for a in page.text_area if a.key.startswith("pl_class_"))
    area.input(ARCHIVED_DIAGRAM)
    _button(page, "Save diagram and check drift").click().run()
    assert not page.exception
    state = orch.get_state(thread)
    assert "+archive() void" in state.design.class_diagram
    assert state.drift_detected
