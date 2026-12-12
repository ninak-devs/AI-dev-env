"""Streamlit pipeline view (Person 3). Offline: stub LLM, no Docker."""

from __future__ import annotations

from streamlit.testing.v1 import AppTest

from src.agents.p4_codegen.agent import _GeneratedCodePayload
from src.agents.p5_testing.agent import _TestPayload
from src.agents.p6_deployment.agent import _DeploymentPayload
from src.core.state import (
    ClarificationQuestion,
    ConsistencyCheckResult,
    RequirementsDocument,
    SystemRequirement,
    UMLDiagrams,
)
from src.orchestration.graph import Orchestrator
from src.ui import pipeline_view

CLASS_DIAGRAM = "classDiagram\nclass Task {\n  +String title\n  +markDone()\n}\n"
CODE = {
    "app/__init__.py": "",
    "app/models.py": (
        "class Task:\n"
        "    def __init__(self, title):\n"
        "        self.title = title\n\n"
        "    def markDone(self):\n"
        "        self.done = True\n"
    ),
}
DEPLOYMENT = {
    "dockerfile": "FROM python:3.12-slim\nWORKDIR /app\nCOPY . /app\nUSER 10001\n"
    'CMD ["python", "-m", "app"]\n',
    "docker_compose": "services:\n  app:\n    build: .\n",
    "run_script": "#!/bin/sh\nexec python -m app\n",
    "healthcheck_script": "#!/bin/sh\npython -c 'import app'\n",
    "env_template": "# The app reads no environment variables.\n",
}


class StubClient:
    def __init__(self, queues):
        self.queues = {model: list(items) for model, items in queues.items()}
        self.calls = []
        self.use_cache = True

    def call_structured(self, system_prompt, user_prompt, response_model, **kwargs):
        self.calls.append({"user": user_prompt, "model": response_model})
        payload = self.queues[response_model].pop(0)
        if isinstance(payload, dict):
            return response_model(**payload)
        return payload.model_copy(deep=True)


def _requirements(open_question: bool) -> RequirementsDocument:
    return RequirementsDocument(
        raw_prompt="task tracker",
        clarification_questions=(
            [ClarificationQuestion(id="Q1", category="Scope", question="CLI or web?")]
            if open_question
            else []
        ),
        user_requirements=["UR-1: Track tasks"],
        system_requirements=[
            SystemRequirement(
                id="REQ-1.1", user_requirement_ref="UR-1", title="Done",
                specification="A task can be marked done.",
                acceptance_criteria=["done is True"],
            )
        ],
    )


_SCRIPT = """
from src.ui.app import (render_requirements, render_design, render_audit,
                        _render_code, _render_tests, _render_deployment)
from src.ui.pipeline_view import render_pipeline_tab
render_pipeline_tab({"requirements": render_requirements, "design": render_design,
                     "audit": render_audit, "code": _render_code,
                     "tests": _render_tests, "deployment": _render_deployment})
"""


def _button(page, label):
    return next(b for b in page.button if b.label == label)


def _chat_text(page) -> str:
    return "\n".join(m["content"] for m in page.session_state.pl_chat)


def test_pipeline_view_runs_p1_to_end_without_docker(monkeypatch):
    stub = StubClient(
        {
            RequirementsDocument: [_requirements(True), _requirements(False)],
            UMLDiagrams: [UMLDiagrams(class_diagram=CLASS_DIAGRAM)],
            ConsistencyCheckResult: [ConsistencyCheckResult(is_consistent=True)],
            _GeneratedCodePayload: [{"files": dict(CODE)}],
            _TestPayload: [{"test_files": {"tests/test_m.py": "def test_x():\n    assert True\n"}}],
            _DeploymentPayload: [dict(DEPLOYMENT)],
        }
    )
    orch = Orchestrator(stub)
    monkeypatch.setattr(pipeline_view, "get_orchestrator", lambda: orch)

    page = AppTest.from_string(_SCRIPT, default_timeout=30).run()
    page.checkbox(key="pl_docker_choice").uncheck().run()
    page.text_area(key="pl_prompt").input("a small task tracker").run()
    _button(page, "Start pipeline").click().run()

    assert not page.exception
    assert "Open clarifying questions: 1" in _chat_text(page)
    assert orch.allow_docker is False

    # Answer the open question through the form.
    page.text_input(key="pl_ans_Q1").input("CLI")  # form: input and submit in one run
    _button(page, "Submit answers").click().run()
    assert "Answers: Q1: CLI" in _chat_text(page)

    # Request change without feedback is refused in the UI, no LLM call.
    calls = len(stub.calls)
    _button(page, "Request change").click().run()
    assert len(stub.calls) == calls
    assert any("Describe the change" in w.value for w in page.warning)

    # Each approval opens the tab of the next phase, where the buttons are.
    opened = []
    approval_labels = [
        "Approve & continue", "Approve & continue", "Approve & continue",
        "Approve code & generate tests", "Approve tests & prepare deployment files",
        "Approve files & check design drift", "Approve & continue",
    ]
    for label in approval_labels:
        if any("The design audit found" in w.value for w in page.warning):
            page.checkbox(key="pl_force").check()  # the stub design fails the P3 audit
        _button(page, label).click().run()
        assert not page.exception
        opened.append(page.session_state["main_tabs"])
    assert opened == ["P2-P3 Design", "P2-P3 Design", "P4 Code", "P5 Tests",
                      "P6 Deployment", "P7 Maintenance", "Start"]

    chat = _chat_text(page)
    assert "P5 Test run (Docker)** :gray[skipped]" in chat
    assert "P6 Verification (Docker)** :gray[skipped]" in chat
    assert "Pipeline finished." in chat
    assert any("Pipeline finished" in s.value for s in page.success)

    # A finished phase tab shows its artefacts and the agents' reports.
    page.session_state["main_tabs"] = "P6 Deployment"
    page.run()
    assert any("skipped (Docker disabled)" in m.value for m in page.markdown)
    assert not page.button  # no review buttons outside the active phase


def test_run_again_repeats_the_p5_test_run(monkeypatch, tmp_path):
    from src.agents.p5_testing.sandbox import RunOutcome
    from src.core.state import ProjectState

    class FakeSandbox:
        def __init__(self, outcomes):
            self.outcomes, self.allow_execution, self.runs = list(outcomes), False, []

        def run(self, code_files, test_files, with_coverage=True):
            self.runs.append(dict(test_files))
            return self.outcomes.pop(0)

    sandbox = FakeSandbox([
        RunOutcome(executed=False, passed=False, skipped_reason="Docker is unavailable."),
        RunOutcome(executed=True, passed=True, returncode=0, coverage_percent=90.0),
    ])
    stub = StubClient({
        _GeneratedCodePayload: [{"files": dict(CODE)}],
        _TestPayload: [{"test_files": {"tests/test_m.py": "def test_x():\n    assert True\n"}}],
    })
    orch = Orchestrator(stub, allow_docker=True, sandbox=sandbox, export_dir=tmp_path)
    monkeypatch.setattr(pipeline_view, "get_orchestrator", lambda: orch)
    req = _requirements(False)
    req.is_approved = True
    orch.start("rerun", ProjectState(
        project_name="demo", current_phase="P4_CODE", requirements=req,
        design=UMLDiagrams(class_diagram=CLASS_DIAGRAM, is_approved=True)))
    orch.resume("rerun", {"action": "approve", "force": True})
    orch.resume("rerun", {"action": "approve"})
    assert orch.get_state("rerun").tests.passed is False

    page = AppTest.from_string(_SCRIPT, default_timeout=30)
    page.session_state["pl_thread_id"] = "rerun"
    page.session_state["pl_chat"] = []
    page.session_state["main_tabs"] = "P5 Tests"
    page.run()
    calls = len(stub.calls)
    _button(page, "Run again").click().run()

    assert not page.exception
    state = orch.get_state("rerun")
    assert state.current_phase == "P5_TEST_RUN" and state.tests.passed is True
    assert len(stub.calls) == calls  # the same tests, nothing regenerated
    assert sandbox.runs[0] == sandbox.runs[1]
    assert "Run the same tests again." in _chat_text(page)


def test_manual_edit_round_trip(monkeypatch):
    stub = StubClient({RequirementsDocument: [_requirements(False)]})
    orch = Orchestrator(stub)
    monkeypatch.setattr(pipeline_view, "get_orchestrator", lambda: orch)

    page = AppTest.from_string(_SCRIPT, default_timeout=30).run()
    page.text_area(key="pl_prompt").input("a small task tracker").run()
    _button(page, "Start pipeline").click().run()

    _button(page, "Edit manually").click().run()
    editor = next(t for t in page.text_area if t.key.startswith("pl_edit_"))
    edited = editor.value.replace("A task can be marked done.", "Edited by hand.")
    editor.input(edited).run()
    _button(page, "Save edit").click().run()

    assert not page.exception
    state = orch.get_state(page.session_state.pl_thread_id)
    assert state.requirements.system_requirements[0].specification == "Edited by hand."
    assert "Manual edit of `requirements`" in _chat_text(page)


def test_full_app_starts_showcase_at_p4_in_phase_tabs(monkeypatch):
    stub = StubClient({_GeneratedCodePayload: [{"files": dict(CODE)}]})
    orch = Orchestrator(stub)
    monkeypatch.setattr(pipeline_view, "get_orchestrator", lambda: orch)

    page = AppTest.from_string(
        "from src.ui.app import main\nmain()\n", default_timeout=60
    )
    page.session_state["pending_load"] = "01_small_task_tracker"
    page.run()
    assert [t.label for t in page.tabs][:9] == [
        "Start", "P1 Requirements", "P2-P3 Design", "P4 Code", "P5 Tests",
        "P6 Deployment", "P7 Maintenance", "Traceability", "Standalone tools",
    ]

    _button(page, "Generate code from design").click().run()
    assert not page.exception
    state = orch.get_state(page.session_state.pl_thread_id)
    assert state.current_phase == "P4_CODE"
    assert state.project_name.startswith("01_small_task_tracker_p4_")
    assert "Task" in stub.calls[0]["user"]
    assert page.session_state["main_tabs"] == "P4 Code"
    assert any(b.label == "Approve code & generate tests" for b in page.button)

    # The design tab shows the loaded diagrams; the review stays in P4.
    page.session_state["main_tabs"] = "P2-P3 Design"
    page.run()
    assert not page.exception
    assert not any(b.label == "Approve code & generate tests" for b in page.button)

    # The original phase tools are still there, grouped in one tab.
    page.session_state["main_tabs"] = "Standalone tools"
    page.run()
    assert not page.exception
    assert [t.label for t in page.tabs][-4:] == [
        "Requirements", "Design", "Refinement", "Code, Testing & Deployment",
    ]


def test_approving_showcase_p4_saves_to_a_separate_project(monkeypatch, tmp_path):
    from src.ui import app

    showcase = "01_small_task_tracker"
    original = tmp_path / showcase / "project_state.json"
    original.parent.mkdir()
    saved = b'{"version":"1.1.0","maintenance_records":[{"id":"CR-1"}]}'
    original.write_bytes(saved)
    stub = StubClient({
        _GeneratedCodePayload: [{"files": dict(CODE)}],
        _TestPayload: [{"test_files": {"tests/test_m.py": "def test_done():\n    assert True\n"}}],
    })
    orch = Orchestrator(stub, export_dir=tmp_path)
    monkeypatch.setattr(pipeline_view, "get_orchestrator", lambda: orch)
    monkeypatch.setattr(app, "SHOWCASE_DIR", tmp_path)
    monkeypatch.setattr(
        app, "load_showcase",
        lambda name: (_requirements(False), UMLDiagrams(class_diagram=CLASS_DIAGRAM)),
    )
    page = AppTest.from_string("from src.ui.app import main\nmain()\n", default_timeout=60)
    page.session_state["pending_load"] = showcase
    page.run()
    page.checkbox(key="pl_docker_choice").uncheck()
    _button(page, "Generate code from design").click().run()
    _button(page, "Approve code & generate tests").click().run()

    assert not page.exception
    state = orch.get_state(page.session_state.pl_thread_id)
    assert original.read_bytes() == saved
    assert state.project_name in app.list_showcases()
    assert (tmp_path / state.project_name / "p2_design" / "design.json").is_file()
    assert (tmp_path / state.project_name / "project_state.json").is_file()
    assert (tmp_path / state.project_name / "p4_code" / "app" / "models.py").is_file()


def test_loading_a_showcase_is_confirmed_in_the_sidebar():
    page = AppTest.from_string("from src.ui.app import main\nmain()\n", default_timeout=60)
    page.run()
    assert not page.sidebar.success

    page.session_state["pending_load"] = "03_large_alerting"
    page.run()
    assert not page.exception
    confirmed = [s.value for s in page.sidebar.success]
    assert len(confirmed) == 1
    assert confirmed[0].startswith("Loaded **03_large_alerting**:")
    assert "7 diagrams, code on disk" in confirmed[0]
