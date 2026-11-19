"""Tests for the Person 1 artefact exporter."""

import json

from src.agents.p2_p3_design.exporter import export_left_wing_artefacts
from src.core.state import (
    ArchitecturalDecision,
    ClarificationQuestion,
    NonFunctionalRequirement,
    RequirementsDocument,
    SystemRequirement,
    UMLDiagrams,
)


def _req() -> RequirementsDocument:
    return RequirementsDocument(
        raw_prompt="todo app",
        clarification_questions=[
            ClarificationQuestion(id="Q1", category="Scope", question="Platform?", answer="CLI")
        ],
        user_requirements=["UR-1: Manage tasks"],
        system_requirements=[
            SystemRequirement(
                id="REQ-1.1",
                user_requirement_ref="UR-1",
                title="Create task",
                specification="A task can be created.",
                acceptance_criteria=["Task is stored"],
            )
        ],
        non_functional_requirements=[
            NonFunctionalRequirement(id="NFR-1", category="Performance", constraint="< 300 ms")
        ],
        is_approved=True,
    )


def _design() -> UMLDiagrams:
    return UMLDiagrams(
        use_case_diagram='flowchart LR\n  subgraph S["X"]\n  end',
        class_diagram='classDiagram\n  class Task\n',
        architectural_decisions=[
            ArchitecturalDecision(id="AD-1", title="Local", decision="No cloud", rationale="Privacy")
        ],
    )


def test_export_creates_expected_files(tmp_path):
    export_left_wing_artefacts(tmp_path, _req(), _design())

    assert (tmp_path / "p1_requirements" / "requirements.json").exists()
    assert (tmp_path / "p1_requirements" / "requirements.md").exists()
    assert (tmp_path / "p2_design" / "01_use_case.mmd").exists()
    assert (tmp_path / "p2_design" / "03_class.mmd").exists()
    assert (tmp_path / "p2_design" / "design.json").exists()
    assert (tmp_path / "docs" / "design.md").exists()


def test_requirements_json_roundtrips(tmp_path):
    export_left_wing_artefacts(tmp_path, _req(), _design())
    data = json.loads((tmp_path / "p1_requirements" / "requirements.json").read_text("utf-8"))
    restored = RequirementsDocument.model_validate(data)
    assert restored.system_requirements[0].id == "REQ-1.1"
    assert restored.clarification_questions[0].answer == "CLI"


def test_design_markdown_contains_every_section(tmp_path):
    export_left_wing_artefacts(tmp_path, _req(), _design())
    md = (tmp_path / "docs" / "design.md").read_text("utf-8")
    assert "# System Design and Architecture" in md
    assert "AD-1" in md
    assert "```mermaid" in md
    assert "Use Case Diagram" in md
    # Diagrams that were never generated must be visibly missing, not silently dropped.
    assert "_(diagram missing)_" in md


def test_only_existing_diagrams_written_as_mmd(tmp_path):
    export_left_wing_artefacts(tmp_path, _req(), _design())
    written = {p.name for p in (tmp_path / "p2_design").glob("*.mmd")}
    assert written == {"01_use_case.mmd", "03_class.mmd"}