"""Regression tests for two defects found on a real requirements run.

1. A questionnaire answered only in part was approved while the unanswered
   question was still open (``is_ambiguous`` reported False).
2. The State Machine Diagram modelled only one of four lifecycle entities yet
   passed every deterministic check.
"""

from typing import Type, TypeVar

from pydantic import BaseModel

from src.agents.p1_requirements.agent import RequirementsAgent
from src.agents.p2_p3_design.agent import DesignAgent
from src.core.state import (
    ClarificationQuestion,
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

    def call_structured(
        self, system_prompt, user_prompt, response_model: Type[T], use_cache=None
    ):
        self.calls.append({"model": response_model})
        return self.responses.pop(0)


def _doc() -> RequirementsDocument:
    return RequirementsDocument(
        raw_prompt="exchange semester planner",
        is_ambiguous=True,
        clarification_questions=[
            ClarificationQuestion(
                id="Q1", category="Scope", question="Which platform?"
            ),
            ClarificationQuestion(
                id="Q5", category="Privacy", question="May data leave the device?"
            ),
        ],
        user_requirements=["UR-1: Plan trips"],
        system_requirements=[
            SystemRequirement(
                id="REQ-1.1",
                user_requirement_ref="UR-1",
                title="Create trip",
                specification="A trip can be created.",
                acceptance_criteria=["Trip is stored"],
            )
        ],
    )


# -- defect 1: partial answers must stay ambiguous --------------------------


def test_partially_answered_questionnaire_stays_ambiguous():
    doc = _doc()
    model_reply = _doc()
    model_reply.is_ambiguous = False  # the prompt tells the model to claim this

    result = RequirementsAgent(StubClient([model_reply])).incorporate_answers(
        doc, {"Q1": "Android"}  # Q5 deliberately left out
    )

    assert result.is_ambiguous is True, "an open question must keep the document ambiguous"
    assert [q.id for q in result.unanswered_questions()] == ["Q5"]


def test_fully_answered_questionnaire_clears_ambiguity():
    doc = _doc()
    model_reply = _doc()
    model_reply.is_ambiguous = True

    result = RequirementsAgent(StubClient([model_reply])).incorporate_answers(
        doc, {"Q1": "Android", "Q5": "No data leaves the device"}
    )

    assert result.is_ambiguous is False
    assert result.unanswered_questions() == []


def test_blank_answer_counts_as_unanswered():
    doc = _doc()
    model_reply = _doc()
    model_reply.is_ambiguous = False

    result = RequirementsAgent(StubClient([model_reply])).incorporate_answers(
        doc, {"Q1": "Android", "Q5": "   "}
    )

    assert result.is_ambiguous is True


# -- defect 2: state machine coverage ---------------------------------------

_CLASS_DIAGRAM = """classDiagram
  class Todo {
    +String title
    +TodoStatus status
  }

  class TodoStatus {
    <<enumeration>>
    Open
    Done
  }

  class Trip {
    +String name
    +Date startDate
    +Date endDate
  }

  Todo "0..*" --> "1" TodoStatus : has status
"""

_TODO_ONLY_STATE_MACHINE = """stateDiagram-v2
  [*] --> Open : create()
  Open --> Done : markDone()
  Done --> [*] : delete()
"""

_TWO_ENTITY_STATE_MACHINE = """%% entities: Todo, Trip
stateDiagram-v2
  [*] --> Open : create()
  Open --> Done : markDone()
  Done --> [*] : delete()
  [*] --> Planned : plan()
  Planned --> Completed : end date reached
  Completed --> [*] : archive()
"""


def _design(state_machine: str, class_diagram: str = _CLASS_DIAGRAM) -> UMLDiagrams:
    return UMLDiagrams(
        class_diagram=class_diagram,
        state_machine_diagram=state_machine,
        use_case_diagram="flowchart LR",
        activity_diagram="flowchart TD",
        sequence_diagram="sequenceDiagram",
        component_diagram="flowchart LR",
        deployment_diagram="flowchart TB",
    )


def _coverage_issues(design: UMLDiagrams):
    issues = DesignAgent.run_programmatic_consistency_checks(design)
    return [i for i in issues if "not modelled in the State Machine" in i]


def test_unmodelled_lifecycle_entity_is_reported():
    issues = _coverage_issues(_design(_TODO_ONLY_STATE_MACHINE))
    assert issues, "Trip has start/end dates and was not modelled"
    assert "Trip" in issues[0]
    assert "Todo" not in issues[0]


def test_declared_entity_scope_silences_the_coverage_issue():
    assert _coverage_issues(_design(_TWO_ENTITY_STATE_MACHINE)) == []


def test_entity_without_lifecycle_is_not_demanded():
    class_diagram = """classDiagram
  class Country {
    +String name
  }
  class Todo {
    +String title
  }
"""
    assert _coverage_issues(_design(_TODO_ONLY_STATE_MACHINE, class_diagram)) == []
