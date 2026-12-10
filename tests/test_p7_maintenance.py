"""P7 maintenance cycle (Person 3). Offline: stub LLM, fake sandbox, no Docker.

Case a (corrective): search silently returns nothing. The full cycle must
reproduce it with a red test, fix it green, classify it as a patch
(1.0.0 -> 1.0.1), align requirements and diagrams and export one commit's
worth of artefacts plus a commit message.
"""

from __future__ import annotations

import json

import pytest
from streamlit.testing.v1 import AppTest

from src.agents.p5_testing.sandbox import RunOutcome
from src.agents.p6_deployment.agent import DeploymentAgent, _DeploymentPayload
from src.agents.p7_maintenance.maintenance import (
    MaintenanceWorkflow,
    _ClassifyPayload,
    _FailingTestPayload,
    _FixPayload,
    _ReproducePayload,
    api_rule,
    bump_version,
    commit_message,
    max_bump,
    new_test_failures,
)
from src.core.state import (
    GeneratedCode,
    MaintenanceRecord,
    ProjectState,
    RequirementsDocument,
    SystemRequirement,
    TestResult as P5TestResult,
    UMLDiagrams,
)
from src.orchestration.graph import Orchestrator
from src.orchestration.nodes import M1, M2, M3, M4, M5, P6, P6_VERIFY, P7
from src.ui import pipeline_view

CLASS_DIAGRAM = """classDiagram
  class Task {
    +String title
  }
  class TaskList {
    +add(task) void
    +search(text) List
  }
  TaskList "1" --> "0..*" Task : contains
"""

MODELS = (
    "class Task:\n"
    "    def __init__(self, title):\n"
    "        self.title = title\n\n"
    "class TaskList:\n"
    "    def __init__(self):\n"
    "        self.items = []\n\n"
    "    def add(self, task):\n"
    "        self.items.append(task)\n\n"
    "    def search(self, text):\n"
    "        return []  # BUG: never finds anything\n"
)
FIXED = MODELS.replace(
    "        return []  # BUG: never finds anything\n",
    "        return [t for t in self.items if text.lower() in t.title.lower()]\n",
)
OLD_TESTS = {"tests/test_models.py": "from app.models import Task\n\ndef test_task():\n    assert Task('a').title == 'a'\n"}
NEW_TEST = (
    "from app.models import Task, TaskList\n\n"
    "def test_search_finds_task():\n"
    "    tasks = TaskList()\n"
    "    tasks.add(Task('Buy milk'))\n"
    "    assert [t.title for t in tasks.search('milk')] == ['Buy milk']\n"
)
REQUEST = "Searching for 'milk' returns nothing although a task 'Buy milk' exists."


class StubClient:
    def __init__(self, payloads):
        self.payloads = list(payloads)
        self.calls = []
        self.use_cache = True

    def call_structured(self, system_prompt, user_prompt, response_model, **kwargs):
        self.calls.append({"user": user_prompt, "model": response_model})
        if not self.payloads:
            raise AssertionError(f"no payload for {response_model.__name__}")
        payload = self.payloads.pop(0)
        return response_model(**payload) if isinstance(payload, dict) else payload.model_copy(deep=True)


class FakeSandbox:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.allow_execution = False
        self.runs = []

    def run(self, code_files, test_files, with_coverage=True):
        self.runs.append({"code": dict(code_files), "tests": dict(test_files)})
        return self.outcomes.pop(0)


def _requirements() -> RequirementsDocument:
    return RequirementsDocument(
        raw_prompt="tracker", is_approved=True, user_requirements=["UR-1: Find tasks"],
        system_requirements=[SystemRequirement(
            id="REQ-1.1", user_requirement_ref="UR-1", title="Search",
            specification="Search finds tasks by title.", acceptance_criteria=["matching tasks"])],
    )


def _p7_state() -> ProjectState:
    return ProjectState(
        project_name="demo", current_phase=P7, requirements=_requirements(),
        design=UMLDiagrams(class_diagram=CLASS_DIAGRAM, is_approved=True),
        code=GeneratedCode(files={"app/__init__.py": "", "app/models.py": MODELS}, is_approved=True),
        tests=P5TestResult(test_files=dict(OLD_TESTS), passed=True),
    )


RED = RunOutcome(executed=True, passed=False, returncode=1,
                 failures=["FAILED tests/test_cr1_search.py::test_search_finds_task - assert [] == ['Buy milk']"])
GREEN = RunOutcome(executed=True, passed=True, returncode=0, coverage_percent=91.0)


def _cycle_payloads(classify=None):
    refined_req = _requirements()
    refined_req.system_requirements[0].acceptance_criteria.append(
        "Search is case-insensitive and matches substrings of the title.")
    return [
        _ReproducePayload(
            summary="TaskList.search never returns matches.",
            affected_requirements=["REQ-1.1"], affected_classes=["TaskList"],
            reproduction_steps=["add Task('Buy milk')", "search('milk')"],
            expected_behaviour="[Buy milk]", actual_behaviour="[]",
            preliminary_category="corrective"),
        _FailingTestPayload(test_files={"tests/test_search.py": NEW_TEST,
                                        "tests/conftest.py": "x = 1\n",
                                        "app/models.py": "hacked = True\n"}),
        _FixPayload(files={"app/models.py": FIXED, "tests/test_models.py": "weakened\n"},
                    summary="search filters items by case-insensitive title match."),
        classify or _ClassifyPayload(category="corrective", bump="patch",
                                     rationale="Fixes a defect without API change."),
        refined_req,
        UMLDiagrams(class_diagram=CLASS_DIAGRAM),
        _DeploymentPayload(
            dockerfile="FROM python:3.12-slim\nWORKDIR /app\nCOPY . /app\nUSER 10001\n"
                       'CMD ["python", "-m", "app"]\n',
            docker_compose="services:\n  app:\n    build: .\n",
            run_script="#!/bin/sh\nexec python -m app\n",
            healthcheck_script="#!/bin/sh\npython -c 'import app'\n",
            env_template="# The app reads no environment variables.\n"),
    ]


@pytest.fixture
def verified(monkeypatch):
    def fake_verify(self, code, artefacts):
        artefacts.build_status = "built"
        artefacts.build_log = "Container passed its health probe."
        return artefacts
    monkeypatch.setattr(DeploymentAgent, "build_and_verify", fake_verify)


# ---------------------------------------------------------------------------
# Case a: corrective, full cycle through the graph
# ---------------------------------------------------------------------------
def test_corrective_bug_full_cycle(tmp_path, verified):
    stub = StubClient(_cycle_payloads())
    sandbox = FakeSandbox([RED, GREEN])
    orch = Orchestrator(stub, allow_docker=True, sandbox=sandbox, export_dir=tmp_path)
    state = orch.start("m1", _p7_state())
    assert state.current_phase == P7 and not state.drift_detected

    assert orch.resume("m1", {"action": "maintain"}).pending_review.agent_message.startswith("Not possible")

    # 1. Reproduce
    state = orch.resume("m1", {"action": "maintain", "feedback": REQUEST})
    assert state.current_phase == M1
    record = state.current_maintenance
    assert record.id == "CR-1" and record.version_before == "1.0.0"
    assert record.affected_classes == ["TaskList"] and record.category == "corrective"
    assert REQUEST in stub.calls[0]["user"]

    # 2. Failing test: only a new test module survives, under its own name, and it is red.
    state = orch.resume("m1", {"action": "approve"})
    assert state.current_phase == M2
    record = state.current_maintenance
    assert list(record.new_test_files) == ["tests/test_cr1_search.py"]
    assert record.red_confirmed and "RED as expected" in record.red_run
    assert sandbox.runs[0]["code"]["app/models.py"] == MODELS        # ran against the buggy code
    assert set(sandbox.runs[0]["tests"]) == {"tests/test_models.py", "tests/test_cr1_search.py"}

    # 3. Fix: tests are frozen, the fix is green.
    state = orch.resume("m1", {"action": "approve"})
    assert state.current_phase == M3
    record = state.current_maintenance
    assert record.green_confirmed and record.changed_files == ["app/models.py"]
    assert state.code.files["app/models.py"] == FIXED
    assert sandbox.runs[1]["tests"]["tests/test_models.py"] == OLD_TESTS["tests/test_models.py"]
    assert "tests/test_cr1_search.py" in state.tests.test_files

    # 4. Classify & version
    state = orch.resume("m1", {"action": "approve"})
    assert state.current_phase == M4
    record = state.current_maintenance
    assert (record.category, record.bump, record.version_after) == ("corrective", "patch", "1.0.1")
    assert record.api_changes == []

    # 5. Align design
    state = orch.resume("m1", {"action": "approve"})
    assert state.current_phase == M5
    record = state.current_maintenance
    assert record.status == "closed"
    # The title describes the change (fix summary), not the reported problem.
    assert record.commit_message.startswith("fix: search filters items by case-insensitive")
    assert len(record.commit_message.splitlines()[0]) <= 72
    assert "1.0.0 -> 1.0.1" in record.commit_message
    assert any("case-insensitive" in c for c in state.requirements.system_requirements[0].acceptance_criteria)

    assert "deployment (regenerated in P6)" in record.commit_message

    # Approve: version applied, deployment regenerated for the changed code,
    # container verified again, drift check, done.
    state = orch.resume("m1", {"action": "approve"})
    assert state.version == "1.0.1"
    assert state.current_phase == P6
    assert stub.calls[-1]["model"] is _DeploymentPayload
    assert "app/models.py" in stub.calls[-1]["user"]
    state = orch.resume("m1", {"action": "approve"})
    assert state.current_phase == P6_VERIFY
    state = orch.resume("m1", {"action": "approve"})
    assert state.current_phase == P7
    orch.resume("m1", {"action": "approve"})
    assert orch.is_finished("m1")
    assert stub.payloads == []

    project = tmp_path / "demo"
    assert (project / "CHANGELOG.md").read_text(encoding="utf-8").startswith("# Changelog\n\n## [1.0.1]")
    assert (project / "p7_maintenance/changes/CR-1_commit_message.txt").read_text(
        encoding="utf-8").startswith("fix: ")
    assert "Red confirmed: True" in (project / "p7_maintenance/changes/CR-1.md").read_text(encoding="utf-8")
    assert json.loads((project / "p7_maintenance/maintenance.json").read_text(encoding="utf-8"))["version"] == "1.0.1"
    assert (project / "p5_tests/tests/test_cr1_search.py").exists()
    assert (project / "p7_maintenance/p2_design/03_class.mmd").exists()
    assert "CR-1 closed: corrective, patch" in state.maintenance_log[-1]


def test_not_reproduced_blocks_and_refine_rewrites_the_test(tmp_path):
    passing = RunOutcome(executed=True, passed=True, returncode=0)
    payloads = _cycle_payloads()[:2] + [_FailingTestPayload(test_files={"tests/test_search.py": NEW_TEST})]
    stub = StubClient(payloads)
    orch = Orchestrator(stub, allow_docker=True, sandbox=FakeSandbox([passing, RED]))
    orch.start("m2", _p7_state())
    orch.resume("m2", {"action": "maintain", "feedback": REQUEST})
    state = orch.resume("m2", {"action": "approve"})
    assert not state.current_maintenance.red_confirmed
    assert "NOT reproduced" in state.current_maintenance.red_run

    state = orch.resume("m2", {"action": "approve"})
    assert state.current_phase == M2
    assert "issue is not reproduced" in state.pending_review.agent_message

    state = orch.resume("m2", {"action": "refine", "feedback": "Use a lowercase query."})
    assert state.current_maintenance.red_confirmed
    assert "Use a lowercase query." in stub.calls[-1]["user"]


def test_without_docker_red_and_green_need_force():
    stub = StubClient(_cycle_payloads()[:3])
    orch = Orchestrator(stub, allow_docker=False)
    orch.start("m3", _p7_state())
    orch.resume("m3", {"action": "maintain", "feedback": REQUEST})
    state = orch.resume("m3", {"action": "approve"})
    assert "Docker execution is disabled" in state.current_maintenance.red_run
    assert orch.resume("m3", {"action": "approve"}).current_phase == M2
    state = orch.resume("m3", {"action": "approve", "force": True})
    assert state.current_phase == M3 and not state.current_maintenance.green_confirmed


def test_api_rule_overrides_model_and_developer_can_edit_bump():
    removed = FIXED.replace("    def search(self, text):", "    def find(self, text):")
    payloads = _cycle_payloads(classify=_ClassifyPayload(category="corrective", bump="patch"))
    payloads[2] = _FixPayload(files={"app/models.py": removed}, summary="renamed search")
    orch = Orchestrator(StubClient(payloads), allow_docker=True, sandbox=FakeSandbox([RED, GREEN]))
    orch.start("m4", _p7_state())
    orch.resume("m4", {"action": "maintain", "feedback": REQUEST})
    for _ in range(3):
        state = orch.resume("m4", {"action": "approve"})
    record = state.current_maintenance
    assert state.current_phase == M4
    assert record.bump == "major" and record.version_after == "2.0.0"
    assert "removed TaskList.search" in record.api_changes
    assert "Rule:" in record.rationale

    edited = record.model_copy(update={"bump": "minor"}).model_dump()
    state = orch.resume("m4", {"action": "edit", "edited": edited})
    assert state.current_maintenance.version_after == "1.1.0"


def test_maintain_only_in_p7():
    state = _p7_state()
    state.current_phase = "P4_CODE"
    orch = Orchestrator(StubClient([{"files": {"app/models.py": MODELS}}]))
    orch.start("m5", state)
    result = orch.resume("m5", {"action": "maintain", "feedback": REQUEST})
    assert result.pending_review.agent_message.startswith("Not possible")


# ---------------------------------------------------------------------------
# Deterministic rules
# ---------------------------------------------------------------------------
def test_semver_rules():
    base = {"app/m.py": "class A:\n    def run(self):\n        pass\n"}
    added = {"app/m.py": base["app/m.py"] + "    def stop(self):\n        pass\n"}
    removed = {"app/m.py": "class A:\n    pass\n"}
    exc = {"app/m.py": base["app/m.py"] + "class Boom(Exception):\n    pass\n"}
    assert api_rule(base, base) == ("patch", [])
    assert api_rule(base, added) == ("minor", ["added A.stop"])
    assert api_rule(base, removed)[0] == "major"
    assert api_rule(base, exc) == ("patch", [])  # exceptions are not public API here
    assert max_bump("patch", "minor") == "minor" and max_bump("bogus") == "patch"
    assert [bump_version("1.0.0", b) for b in ("patch", "minor", "major")] == ["1.0.1", "1.1.0", "2.0.0"]
    assert bump_version("1.4.2", "minor") == "1.5.0"


def test_failure_matching_and_commit_message():
    new = {"tests/test_cr1_x.py": "def test_a():\n    pass\n\ndef test_b():\n    pass\n"}
    old = {"tests/test_models.py": "def test_b():\n    pass\n"}
    lines = ["FAILED tests/test_cr1_x.py::test_a - boom", "FAILED tests/test_models.py::test_b"]
    assert new_test_failures(lines, new, old) == [lines[0]]
    # Sandbox format from the first live run: node ids relative to pytest's rootdir.
    live = ["FAILED ../dev::test_a - AssertionError", "FAILED ../dev::test_b - x",
            "FAILED ../dev::test_ab - y"]
    assert new_test_failures(live, new, old) == [live[0]]  # test_b is ambiguous, test_ab unrelated
    record = MaintenanceRecord(id="CR-2", request="Add overdue warning", summary="Warn about overdue tasks",
                               category="additive", bump="minor", version_before="1.0.1",
                               version_after="1.1.0", aligned_artefacts=["requirements"])
    message = commit_message(record)
    assert message.startswith("feat: warn about overdue tasks")
    assert "CR-2 (additive, minor): 1.0.1 -> 1.1.0" in message
    record.bump = "major"
    assert commit_message(record).startswith("feat!: ")


def test_failing_test_paths_are_namespaced_and_filtered():
    stub = StubClient([_FailingTestPayload(test_files={
        "tests/test_search.py": NEW_TEST, "tests/unit/test_more.py": NEW_TEST,
        "tests/test_cr7_page.py": NEW_TEST,  # already prefixed: not test_cr7_cr7_page.py
        "tests/conftest.py": "x = 1\n", "app/models.py": "hacked = True\n"})])
    record = MaintenanceRecord(id="CR-7", request=REQUEST)
    tests = MaintenanceWorkflow(stub).write_failing_tests(record, {"app/models.py": MODELS}, OLD_TESTS)
    assert set(tests) == {"tests/test_cr7_search.py", "tests/test_cr7_more.py", "tests/test_cr7_page.py"}


# ---------------------------------------------------------------------------
# UI
# ---------------------------------------------------------------------------
_APP = """
from src.ui.app import (render_requirements, render_design, render_audit,
                        _render_code, _render_tests, _render_deployment)
from src.ui.pipeline_view import render_pipeline_tab
render_pipeline_tab({"requirements": render_requirements, "design": render_design,
                     "audit": render_audit, "code": _render_code,
                     "tests": _render_tests, "deployment": _render_deployment})
"""


def test_ui_change_request_runs_through_the_cycle(monkeypatch, verified):
    orch = Orchestrator(StubClient(_cycle_payloads()), allow_docker=True,
                        sandbox=FakeSandbox([RED, GREEN]))
    monkeypatch.setattr(pipeline_view, "get_orchestrator", lambda: orch)
    orch.start("ui", _p7_state())

    page = AppTest.from_string(_APP, default_timeout=30)
    page.session_state["pl_thread_id"] = "ui"
    page.session_state["pl_chat"] = []
    page.session_state["main_tabs"] = "P7 Maintenance"  # the run was started outside the UI
    page.run()

    page.text_area(key="pl_change_request_text").input(REQUEST)
    next(b for b in page.button if b.label == "Start maintenance").click().run()
    assert not page.exception
    assert orch.get_state("ui").current_phase == M1
    assert any("P7.1 Reproduce" in m.value for m in page.markdown)

    for _ in range(4):
        next(b for b in page.button if b.label == "Approve & continue").click().run()
        assert not page.exception
    assert orch.get_state("ui").current_phase == M5
    assert any(c.value.startswith("fix: ") for c in page.code)  # commit message shown to copy
