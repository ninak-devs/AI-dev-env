"""Agent wiring tests using a stub LLM client (no network, no API key)."""

from typing import Type, TypeVar

from pydantic import BaseModel

from src.agents.p1_requirements.agent import RequirementsAgent
from src.agents.p2_p3_design.agent import DesignAgent
from src.core.state import (
    ClarificationQuestion,
    ConsistencyCheckResult,
    RequirementsDocument,
    SystemRequirement,
    UMLDiagrams,
)

T = TypeVar("T", bound=BaseModel)


class StubClient:
    """Returns queued responses instead of calling the network."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def call_structured(self, system_prompt, user_prompt, response_model: Type[T], use_cache=None):
        self.calls.append(
            {"system": system_prompt, "user": user_prompt, "model": response_model}
        )
        payload = self.responses.pop(0)
        return payload


def _ambiguous_doc() -> RequirementsDocument:
    return RequirementsDocument(
        raw_prompt="todo app",
        is_ambiguous=True,
        clarification_questions=[
            ClarificationQuestion(id="Q1", category="Scope", question="Which platform?"),
            ClarificationQuestion(id="Q2", category="NFR", question="Offline support?"),
        ],
        user_requirements=["UR-1: Manage tasks"],
        system_requirements=[
            SystemRequirement(
                id="REQ-1.1",
                user_requirement_ref="UR-1",
                title="Create task",
                specification="A task can be created with a title.",
                acceptance_criteria=["Task is stored"],
            )
        ],
    )


def test_p1_elicitation_sets_raw_prompt_and_keeps_ids():
    doc = _ambiguous_doc()
    doc.clarification_questions[0].id = ""  # simulate a model slip
    stub = StubClient([doc])
    result = RequirementsAgent(stub).analyze_initial_prompt("todo app")
    assert result.raw_prompt == "todo app"
    assert all(q.id for q in result.clarification_questions)
    assert stub.calls[0]["model"] is RequirementsDocument


def test_p1_incorporate_answers_requires_answers():
    doc = _ambiguous_doc()
    stub = StubClient([])  # must not be called
    result = RequirementsAgent(stub).incorporate_answers(doc, {})
    assert result is doc
    assert stub.calls == []


def test_p1_incorporate_answers_applies_and_clears_ambiguity():
    doc = _ambiguous_doc()
    final = _ambiguous_doc()
    final.is_ambiguous = True
    stub = StubClient([final])
    result = RequirementsAgent(stub).incorporate_answers(doc, {"Q1": "CLI", "Q2": "SQLite"})
    assert result.clarification_questions[0].answer == "CLI"
    assert result.is_ambiguous is False
    assert result.raw_prompt == "todo app"


def test_p1_empty_prompt_is_rejected():
    try:
        RequirementsAgent(StubClient([])).analyze_initial_prompt("   ")
    except ValueError:
        return
    raise AssertionError("expected ValueError for empty prompt")


def test_p2_generate_requires_system_requirements():
    try:
        DesignAgent(StubClient([])).generate_initial_design(RequirementsDocument(raw_prompt="x"))
    except ValueError:
        return
    raise AssertionError("expected ValueError without system requirements")


def test_p2_generate_strips_fences_and_keeps_missing_diagrams_reported():
    design = UMLDiagrams(use_case_diagram="```mermaid\nflowchart LR\n  A-->B\n```")
    stub = StubClient([design])
    result = DesignAgent(stub).generate_initial_design(_ambiguous_doc())
    assert result.use_case_diagram.startswith("flowchart")
    assert result.is_approved is False
    # Six diagrams are missing, so the deterministic audit must be inconsistent.
    assert result.consistency_check.is_consistent is False
    assert any("Activity Diagram is missing" in i for i in result.consistency_check.issues_found)


def test_p3_refine_restores_diagrams_the_model_dropped():
    current = UMLDiagrams(
        use_case_diagram="flowchart LR\n  subgraph S[\"X\"]\n  end",
        activity_diagram="flowchart TD\n  subgraph U[\"U\"]\n  A-->|yes|B\n  end",
    )
    partial = UMLDiagrams(activity_diagram="flowchart TD\n  subgraph U[\"U\"]\n  A-->|no|B\n  end")
    stub = StubClient([partial])
    result = DesignAgent(stub).refine_design(current, _ambiguous_doc(), "change it")
    assert result.use_case_diagram == current.use_case_diagram
    assert result.is_approved is False


def test_p3_refine_rejects_empty_feedback():
    try:
        DesignAgent(StubClient([])).refine_design(UMLDiagrams(), _ambiguous_doc(), "  ")
    except ValueError:
        return
    raise AssertionError("expected ValueError for empty feedback")


def test_p3_self_review_merges_programmatic_issues():
    stub = StubClient([ConsistencyCheckResult(is_consistent=True, checks_performed=["rule1"])])
    result = DesignAgent(stub).self_review_design(UMLDiagrams(), _ambiguous_doc())
    assert result.is_consistent is False
    assert result.issues_found