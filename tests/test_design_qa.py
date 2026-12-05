"""P2 design discussion: explain_design answers questions without changing the design."""

import pytest

from src.agents.p2_p3_design.agent import DesignAgent
from src.core.state import (
    ArchitecturalDecision,
    DesignAnswer,
    NonFunctionalRequirement,
    RequirementsDocument,
    SystemRequirement,
    UMLDiagrams,
)


class StubClient:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def call_structured(self, system_prompt, user_prompt, response_model, use_cache=None):
        self.calls.append({"system": system_prompt, "user": user_prompt, "model": response_model})
        return self.response


def _req() -> RequirementsDocument:
    return RequirementsDocument(
        raw_prompt="todo app",
        user_requirements=["UR-1: Manage tasks"],
        system_requirements=[
            SystemRequirement(
                id="REQ-1.1", user_requirement_ref="UR-1", title="Create task",
                specification="A task can be created.", acceptance_criteria=["stored"],
            )
        ],
        non_functional_requirements=[
            NonFunctionalRequirement(id="NFR-1", category="Performance", constraint="< 300 ms")
        ],
        is_approved=True,
    )


def _design() -> UMLDiagrams:
    return UMLDiagrams(
        class_diagram="classDiagram\n  class Task",
        architectural_decisions=[
            ArchitecturalDecision(id="AD-1", title="SQLite", decision="Use SQLite", rationale="local")
        ],
        is_approved=True,
    )


def test_answer_does_not_change_the_design():
    design = _design()
    before = design.model_dump_json()
    stub = StubClient(DesignAnswer(answer="Because REQ-1.1 needs persistence."))
    DesignAgent(stub).explain_design(design, _req(), "Why SQLite?")
    assert design.model_dump_json() == before
    assert stub.calls[0]["model"] is DesignAnswer


def test_question_and_artefacts_reach_the_model_but_not_the_audit():
    design = _design()
    design.consistency_check = None
    stub = StubClient(DesignAnswer(answer="ok"))
    DesignAgent(stub).explain_design(design, _req(), "  Why SQLite?  ")
    user = stub.calls[0]["user"]
    assert "Why SQLite?" in user and "REQ-1.1" in user and "AD-1" in user
    assert "consistency_check" not in user


def test_invented_ids_are_dropped_real_ones_kept():
    answer = DesignAnswer(
        answer="x",
        related_requirements=["REQ-1.1", "REQ-9.9", "NFR-1", "UR-1", "REQ-1.1"],
        related_decisions=["AD-1", "AD-7"],
    )
    result = DesignAgent(StubClient(answer)).explain_design(_design(), _req(), "Why?")
    assert result.related_requirements == ["REQ-1.1", "NFR-1", "UR-1"]
    assert result.related_decisions == ["AD-1"]


def test_blank_alternative_is_normalised_away():
    answer = DesignAnswer(answer="x", alternative="  ", alternative_tradeoffs="none")
    result = DesignAgent(StubClient(answer)).explain_design(_design(), _req(), "Alternative?")
    assert result.alternative is None and result.alternative_tradeoffs is None


def test_history_is_sent_and_capped():
    history = [(f"q{i}", f"a{i}") for i in range(5)]
    stub = StubClient(DesignAnswer(answer="x"))
    DesignAgent(stub).explain_design(_design(), _req(), "and then?", history)
    user = stub.calls[0]["user"]
    assert "q4" in user and "q2" in user and "q1" not in user


@pytest.mark.parametrize("question", ["", "   "])
def test_empty_question_is_rejected_without_llm_call(question):
    stub = StubClient(DesignAnswer(answer="x"))
    with pytest.raises(ValueError):
        DesignAgent(stub).explain_design(_design(), _req(), question)
    assert stub.calls == []


def test_works_without_requirements():
    stub = StubClient(DesignAnswer(answer="x", related_requirements=["REQ-1.1"]))
    result = DesignAgent(stub).explain_design(_design(), None, "Why?")
    assert result.answer == "x"
