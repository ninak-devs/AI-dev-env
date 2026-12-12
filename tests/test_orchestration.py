"""LangGraph orchestration tests (Person 3). Offline: stub LLM, fake sandbox."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.agents.p4_codegen.agent import _GeneratedCodePayload
from src.agents.p5_testing.agent import _HealingPayload, _TestPayload
from src.agents.p5_testing.sandbox import RunOutcome
from src.agents.p6_deployment.agent import _DeploymentPayload
from src.core.llm import LLMError
from src.core.state import (
    ClarificationQuestion,
    ConsistencyCheckResult,
    ProjectState,
    RequirementsDocument,
    SystemRequirement,
    UMLDiagrams,
)
from src.orchestration.graph import Orchestrator
from src.orchestration.nodes import (
    DONE,
    P1,
    P2,
    P3,
    P4,
    P5_GEN,
    P5_RUN,
    P6,
    P6_VERIFY,
    P7,
)


# ---------------------------------------------------------------------------
# Stubs
# ---------------------------------------------------------------------------
class StubClient:
    """Serves queued payloads per response model, records every call."""

    def __init__(self, queues):
        self.queues = {model: list(items) for model, items in queues.items()}
        self.calls = []
        self.use_cache = True

    def call_structured(self, system_prompt, user_prompt, response_model, **kwargs):
        self.calls.append({"user": user_prompt, "model": response_model})
        queue = self.queues.get(response_model)
        if not queue:
            raise AssertionError(f"No queued payload for {response_model.__name__}")
        payload = queue.pop(0)
        if isinstance(payload, Exception):
            raise payload
        if isinstance(payload, dict):
            return response_model(**payload)
        return payload.model_copy(deep=True)

    def remaining(self):
        return {m.__name__: len(q) for m, q in self.queues.items() if q}


class FakeSandbox:
    """Returns scripted RunOutcomes instead of starting Docker."""

    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.allow_execution = False
        self.runs = []

    def run(self, code_files, test_files, with_coverage=True):
        self.runs.append({"code": dict(code_files), "tests": dict(test_files)})
        return self.outcomes.pop(0)


# ---------------------------------------------------------------------------
# Fixture artefacts
# ---------------------------------------------------------------------------
CLASS_DIAGRAM = """classDiagram
class Task {
  +String title
  +bool done
  +markDone()
}
class TaskList {
  +add(task)
}
"""

CODE_FILES = {
    "app/__init__.py": "",
    "app/models.py": (
        "class Task:\n"
        "    def __init__(self, title):\n"
        "        self.title = title\n"
        "        self.done = False\n"
        "\n"
        "    def markDone(self):\n"
        "        self.done = True\n"
        "\n"
        "class TaskList:\n"
        "    def __init__(self):\n"
        "        self.items = []\n"
        "\n"
        "    def add(self, task):\n"
        "        self.items.append(task)\n"
    ),
}
TEST_FILES = {
    "tests/test_models.py": (
        "from app.models import Task\n\n"
        "def test_done():\n"
        "    t = Task('x')\n"
        "    t.markDone()\n"
        "    assert t.done is True\n"
    )
}
DEPLOYMENT = {
    "dockerfile": "FROM python:3.12-slim\nWORKDIR /app\nCOPY . /app\nUSER 10001\n"
    'CMD ["python", "-m", "app"]\n',
    "docker_compose": "services:\n  app:\n    build: .\n",
    "run_script": "#!/bin/sh\nexec python -m app\n",
    "healthcheck_script": "#!/bin/sh\npython -c 'import app'\n",
    "env_template": "# The app reads no environment variables.\n",
}


def _requirements(with_question: bool = True) -> RequirementsDocument:
    return RequirementsDocument(
        raw_prompt="a small task tracker",
        is_ambiguous=with_question,
        clarification_questions=(
            [ClarificationQuestion(id="Q1", category="Scope", question="CLI or web?")]
            if with_question
            else []
        ),
        user_requirements=["UR-1: Track tasks"],
        system_requirements=[
            SystemRequirement(
                id="REQ-1.1",
                user_requirement_ref="UR-1",
                title="Complete task",
                specification="A task can be marked as done.",
                acceptance_criteria=["done is True after markDone()"],
            )
        ],
    )


def _design(tag: str = "") -> UMLDiagrams:
    return UMLDiagrams(class_diagram=CLASS_DIAGRAM + tag)


def _audit() -> ConsistencyCheckResult:
    return ConsistencyCheckResult(is_consistent=True, checks_performed=["stub"])


def _left_wing_queues():
    answered = _requirements(with_question=False)
    return {
        RequirementsDocument: [_requirements(), answered],
        UMLDiagrams: [_design()],
        ConsistencyCheckResult: [_audit()],
    }


def _right_wing_queues():
    return {
        _GeneratedCodePayload: [{"files": dict(CODE_FILES)}],
        _TestPayload: [{"test_files": dict(TEST_FILES)}],
        _DeploymentPayload: [dict(DEPLOYMENT)],
    }


APPROVE = {"action": "approve"}


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------
def test_full_pipeline_without_docker(tmp_path: Path):
    stub = StubClient({**_left_wing_queues(), **_right_wing_queues()})
    orch = Orchestrator(stub, export_dir=tmp_path)

    state = orch.new_project("t1", "demo", "a small task tracker")
    assert state.current_phase == P1
    assert orch.is_waiting("t1")
    assert "Open clarifying questions: 1" in state.pending_review.agent_message

    # Approving with an open question is refused, the graph stays at P1.
    state = orch.resume("t1", APPROVE)
    assert state.current_phase == P1
    assert state.pending_review.agent_message.startswith("Not possible")

    # Answer the question -> P1 runs again (incorporate_answers).
    state = orch.resume("t1", {"action": "refine", "answers": {"Q1": "CLI"}})
    assert state.current_phase == P1
    assert state.requirements.unanswered_questions() == []

    expected = [P2, P3, P4, P5_GEN, P6, P7, DONE]  # no Docker: run steps are skipped
    for phase in expected:
        state = orch.resume("t1", APPROVE)
        if phase == P4:
            # The stub design fails the P3 audit: approval needs an explicit force.
            assert state.current_phase == P3
            assert "The design audit found" in state.pending_review.agent_message
            state = orch.resume("t1", {"action": "approve", "force": True})
        assert state.current_phase == phase

    assert orch.is_finished("t1")
    assert not orch.is_waiting("t1")
    assert state.requirements.is_approved
    assert state.design.is_approved
    assert state.code.is_approved
    assert state.deployment.dockerfile.startswith("FROM python")
    assert stub.remaining() == {}

    approved = [r.phase for r in state.phase_results if r.status == "APPROVED"]
    assert approved == [P1, P2, P3, P4, P5_GEN, P6, P7]
    assert state.drift_detected is False

    # Skipped execution steps are recorded for the UI.
    skipped = [r.phase for r in state.phase_results if r.status == "SKIPPED"]
    assert skipped == [P5_RUN, P6_VERIFY]
    assert state.tests.execution_skipped is True
    assert "allow_docker=False" in state.tests.skip_reason
    assert state.deployment.build_status == "skipped"
    assert "allow_docker=False" in state.deployment.build_log

    project = tmp_path / "demo"
    assert (project / "p2_design" / "03_class.mmd").exists()
    assert (project / "p4_code" / "app" / "models.py").exists()
    # Exported although the test run was skipped (before: never written without Docker).
    exported = json.loads((project / "p5_tests" / "tests.json").read_text(encoding="utf-8"))
    assert exported["test_files"] == state.tests.test_files
    assert exported["execution_skipped"] is True
    assert (project / "p6_deployment").is_dir()
    assert (project / "p7_maintenance" / "drift_report.json").exists()
    saved = json.loads((project / "project_state.json").read_text(encoding="utf-8"))
    assert "review_answers" not in saved


def test_refine_cycle_in_p2_passes_feedback_to_the_agent():
    queues = _left_wing_queues()
    queues[RequirementsDocument] = [_requirements(with_question=False)]
    queues[UMLDiagrams] = [_design(), _design("\nclass DueDate")]
    stub = StubClient(queues)
    orch = Orchestrator(stub)

    orch.new_project("t2", "demo", "a small task tracker")
    state = orch.resume("t2", APPROVE)
    assert state.current_phase == P2

    state = orch.resume("t2", {"action": "refine", "feedback": "add a due date"})
    assert state.current_phase == P2
    assert "DueDate" in state.design.class_diagram
    assert "add a due date" in stub.calls[-1]["user"]

    # 'refine' without feedback is refused.
    state = orch.resume("t2", {"action": "refine"})
    assert state.pending_review.agent_message.startswith("Not possible")


def test_p4_refine_uses_feedback_proxy():
    stub = StubClient({_GeneratedCodePayload: [{"files": dict(CODE_FILES)}] * 2})
    orch = Orchestrator(stub)
    start = _approved_state(P4)

    orch.start("t3", start)
    state = orch.resume("t3", {"action": "refine", "feedback": "use dataclasses"})
    assert state.current_phase == P4
    assert "use dataclasses" in stub.calls[-1]["user"]
    assert "use dataclasses" not in stub.calls[0]["user"]


def test_failed_phase_can_be_retried_but_not_approved():
    stub = StubClient(
        {RequirementsDocument: [LLMError("provider down"), _requirements(False)]}
    )
    orch = Orchestrator(stub)

    state = orch.new_project("t4", "demo", "a small task tracker")
    assert state.pending_review.status == "FAILED"
    assert "provider down" in state.pending_review.agent_message

    state = orch.resume("t4", APPROVE)
    assert state.pending_review.agent_message.startswith("Not possible")

    state = orch.resume("t4", {"action": "refine"})
    assert state.pending_review.status == "AWAITING_REVIEW"
    assert len(state.requirements.system_requirements) == 1


def test_manual_edit_replaces_artefact_and_reviews_again():
    stub = StubClient({_GeneratedCodePayload: [{"files": dict(CODE_FILES)}]})
    orch = Orchestrator(stub)
    orch.start("t5", _approved_state(P4))

    edited = orch.get_state("t5").code.model_dump()
    edited["files"]["app/extra.py"] = "X = 1\n"
    state = orch.resume("t5", {"action": "edit", "edited": edited})
    assert state.current_phase == P4
    assert "app/extra.py" in state.code.files
    assert "edited" in state.pending_review.agent_message

    state = orch.resume("t5", {"action": "edit", "edited": {"files": "not a dict"}})
    assert state.pending_review.agent_message.startswith("Not possible")


def test_bugfix_cycle_sends_failures_back_to_p4_and_keeps_tests():
    failing = RunOutcome(
        executed=True, passed=False, returncode=1, failures=["test_done: assert False"]
    )
    passing = RunOutcome(executed=True, passed=True, returncode=0, coverage_percent=80.0)
    sandbox = FakeSandbox([failing, passing])
    stub = StubClient(
        {
            _GeneratedCodePayload: [{"files": dict(CODE_FILES)}] * 2,
            _TestPayload: [{"test_files": dict(TEST_FILES)}],
            _HealingPayload: [{"files": {}}],  # model declines to self-heal
        }
    )
    orch = Orchestrator(stub, allow_docker=True, sandbox=sandbox)
    orch.start("t6", _approved_state(P4))

    assert orch.resume("t6", APPROVE).current_phase == P5_GEN
    state = orch.resume("t6", APPROVE)
    assert state.current_phase == P5_RUN
    assert state.tests.passed is False
    assert "FAILED" in state.pending_review.agent_message

    state = orch.resume("t6", {"action": "bugfix"})
    assert state.current_phase == P4
    assert "test_done: assert False" in stub.calls[-1]["user"]

    state = orch.resume("t6", APPROVE)
    assert state.current_phase == P5_GEN
    assert "Reusing the reviewed test suite" in state.pending_review.agent_message

    state = orch.resume("t6", APPROVE)
    assert state.current_phase == P5_RUN
    assert state.tests.passed is True
    assert sandbox.runs[0]["tests"] == sandbox.runs[1]["tests"] == TEST_FILES
    assert stub.remaining() == {}
    # With Docker allowed nothing is marked as skipped.
    assert not [r for r in state.phase_results if r.status == "SKIPPED"]


def test_failed_test_run_and_failed_verification_need_force(monkeypatch):
    from src.agents.p6_deployment.agent import DeploymentAgent

    def fake_verify(self, code, artefacts):
        artefacts.build_status = "failed"
        artefacts.build_log = "Container stopped or reported an unhealthy state."
        return artefacts

    monkeypatch.setattr(DeploymentAgent, "build_and_verify", fake_verify)
    failing = RunOutcome(executed=True, passed=False, returncode=1, failures=["test_done"])
    stub = StubClient(
        {
            _GeneratedCodePayload: [{"files": dict(CODE_FILES)}],
            _TestPayload: [{"test_files": dict(TEST_FILES)}],
            _HealingPayload: [{"files": {}}],
            _DeploymentPayload: [dict(DEPLOYMENT)],
        }
    )
    orch = Orchestrator(stub, allow_docker=True, sandbox=FakeSandbox([failing]))
    orch.start("t9", _approved_state(P4))
    orch.resume("t9", APPROVE)
    state = orch.resume("t9", APPROVE)
    assert state.current_phase == P5_RUN

    # Red tests: a plain approval is refused, an explicit override passes.
    state = orch.resume("t9", APPROVE)
    assert state.current_phase == P5_RUN
    assert "The test run did not pass" in state.pending_review.agent_message
    state = orch.resume("t9", {"action": "approve", "force": True})
    assert state.current_phase == P6

    state = orch.resume("t9", APPROVE)
    assert state.current_phase == P6_VERIFY
    assert state.deployment.build_status == "failed"

    # Failed verification: same rule.
    state = orch.resume("t9", APPROVE)
    assert state.current_phase == P6_VERIFY
    assert "container verification did not succeed" in state.pending_review.agent_message
    assert not orch.is_finished("t9")
    state = orch.resume("t9", {"action": "approve", "force": True})
    assert state.current_phase == P7
    orch.resume("t9", APPROVE)
    assert orch.is_finished("t9")


def test_rerun_runs_the_same_tests_again_without_llm_calls():
    """Docker was not running: 'rerun' repeats the test run unchanged."""
    docker_down = RunOutcome(
        executed=False, passed=False,
        skipped_reason="Docker is unavailable: the daemon is not running.",
    )
    passing = RunOutcome(executed=True, passed=True, returncode=0, coverage_percent=80.0)
    sandbox = FakeSandbox([docker_down, passing])
    stub = StubClient(
        {
            _GeneratedCodePayload: [{"files": dict(CODE_FILES)}],
            _TestPayload: [{"test_files": dict(TEST_FILES)}],
        }
    )
    orch = Orchestrator(stub, allow_docker=True, sandbox=sandbox)
    orch.start("t10", _approved_state(P4))
    orch.resume("t10", APPROVE)
    state = orch.resume("t10", APPROVE)
    assert state.current_phase == P5_RUN
    assert "Docker is unavailable" in state.pending_review.agent_message
    calls = len(stub.calls)

    state = orch.resume("t10", {"action": "rerun"})
    assert state.current_phase == P5_RUN
    assert state.tests.passed is True
    assert len(stub.calls) == calls  # nothing regenerated, no self-healing
    assert sandbox.runs[0] == sandbox.runs[1]
    assert sandbox.runs[1]["tests"] == TEST_FILES


def test_rerun_only_after_test_run():
    stub = StubClient({_GeneratedCodePayload: [{"files": dict(CODE_FILES)}]})
    orch = Orchestrator(stub)
    orch.start("t11", _approved_state(P4))
    state = orch.resume("t11", {"action": "rerun"})
    assert state.current_phase == P4
    assert state.pending_review.agent_message.startswith("Not possible")


def test_bugfix_only_after_test_run():
    stub = StubClient({_GeneratedCodePayload: [{"files": dict(CODE_FILES)}]})
    orch = Orchestrator(stub)
    orch.start("t7", _approved_state(P4))
    state = orch.resume("t7", {"action": "bugfix"})
    assert state.current_phase == P4
    assert state.pending_review.agent_message.startswith("Not possible")


def test_threads_are_independent():
    queues = _left_wing_queues()
    queues[RequirementsDocument] = [_requirements(False), _requirements(False)]
    stub = StubClient(queues)
    orch = Orchestrator(stub)

    orch.new_project("a", "project_a", "a small task tracker")
    orch.new_project("b", "project_b", "a small task tracker")
    orch.resume("a", APPROVE)

    assert orch.get_state("a").current_phase == P2
    assert orch.get_state("b").current_phase == P1
    assert orch.get_state("b").project_name == "project_b"


def test_showcase_can_start_directly_at_p4():
    base = Path("showcases/01_small_task_tracker")
    req = RequirementsDocument.model_validate_json(
        (base / "p1_requirements" / "requirements.json").read_text(encoding="utf-8")
    )
    design = UMLDiagrams.model_validate_json(
        (base / "p3_refined" / "design.json").read_text(encoding="utf-8")
    )
    req.is_approved = True
    design.is_approved = True
    state = ProjectState(
        project_name="tracker", current_phase=P4, requirements=req, design=design
    )

    stub = StubClient({_GeneratedCodePayload: [{"files": dict(CODE_FILES)}] * 2})
    orch = Orchestrator(stub)
    result = orch.start("t8", state)

    assert result.current_phase == P4
    assert result.pending_review is not None
    # P4 received the showcase's class diagram, not the stub fixture.
    assert "Task" in stub.calls[0]["user"]


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _approved_state(phase: str) -> ProjectState:
    req = _requirements(with_question=False)
    req.is_approved = True
    design = _design()
    design.is_approved = True
    return ProjectState(
        project_name="demo", current_phase=phase, requirements=req, design=design
    )


@pytest.fixture(autouse=True)
def _no_real_llm(monkeypatch):
    """Make sure no test ever reaches OpenRouter."""
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)


@pytest.mark.parametrize("phase, field, blocked", [
    ("P4_CODE", "code", True),
    ("P6_DEPLOYMENT", "deployment", True),
    ("P5_TEST_GENERATION", "code", False),  # only the phase that produced the artefact blocks
])
def test_validation_issues_block_approval(phase, field, blocked):
    from src.core.state import ProjectState
    from src.orchestration.graph import approval_blocker

    state = ProjectState(project_name="x", current_phase=phase)
    assert approval_blocker(state) is None  # never validated is not a failure
    getattr(state, field).validation_issues = ["class Board missing"]
    getattr(state, field).validation_ok = False
    message = approval_blocker(state)
    assert bool(message) is blocked
    if blocked:
        assert "1 issue(s)" in message

