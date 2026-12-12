"""Mermaid syntax checks in the P2/P3 design audit (no LLM, no browser)."""

from pathlib import Path

import pytest

from src.agents.p2_p3_design.agent import DesignAgent
from src.agents.p2_p3_design.mermaid_syntax import mermaid_syntax_issues
from src.core.state import UMLDiagrams

# The lines the model wrote in showcase 3's first design: both diagrams did
# not draw in the UI ("Syntax error in text") and every audit passed them.
NOTE_OVER_THREE = (
    "sequenceDiagram\n"
    "  participant S as Scheduler\n"
    "  participant MR as MeasurementRepository\n"
    "  participant AR as AlertRepository\n"
    "  Note over S,MR,AR: Purge cycle, interval read from environment\n"
    "  S->>MR: purgeOlderThan(48 hours)\n"
)
CLASS_ARROW_IN_FLOWCHART = (
    "flowchart LR\n"
    '  ProviderPort["<<component>>\\nProviderAdapter (interface)"]\n'
    '  WeatherAdapter["<<component>>\\nSimulatedWeatherProviderAdapter"]\n'
    '  WeatherAdapter --|>|"<<implement>>"| ProviderPort\n'
)


def test_note_over_three_participants_is_reported_with_its_line():
    issues = mermaid_syntax_issues("Sequence Diagram", NOTE_OVER_THREE)
    assert len(issues) == 1
    assert issues[0].startswith("Sequence Diagram line 5: a note spans at most two participants")


def test_note_over_two_participants_is_fine():
    fixed = NOTE_OVER_THREE.replace("Note over S,MR,AR", "Note over S,AR")
    assert mermaid_syntax_issues("Sequence Diagram", fixed) == []


def test_note_left_of_takes_one_participant():
    body = "sequenceDiagram\n  participant A\n  participant B\n  Note left of A,B: x\n"
    assert "takes one participant" in mermaid_syntax_issues("Sequence Diagram", body)[0]


def test_class_diagram_arrow_in_a_flowchart_is_reported():
    issues = mermaid_syntax_issues("Component Diagram", CLASS_ARROW_IN_FLOWCHART)
    assert len(issues) == 1
    assert "line 4: '--|>' is class diagram notation" in issues[0]
    fixed = CLASS_ARROW_IN_FLOWCHART.replace("--|>|", "-.->|")
    assert mermaid_syntax_issues("Component Diagram", fixed) == []


@pytest.mark.parametrize("arrow", ["<|--", "..|>", "<|.."])
def test_other_class_relations_in_a_flowchart_are_reported(arrow):
    body = f"flowchart LR\n  A {arrow} B\n"
    assert mermaid_syntax_issues("Deployment Diagram", body)


def test_flowchart_edges_with_circle_and_cross_ends_are_fine():
    body = "flowchart LR\n  A --o B\n  A --x C\n  A o--o D\n  A -.->|\"<<use>>\"| E\n"
    assert mermaid_syntax_issues("Component Diagram", body) == []


def test_unclosed_and_extra_blocks_in_a_sequence_diagram():
    unclosed = "sequenceDiagram\n  A->>B: hi\n  loop every minute\n    A->>B: ping\n"
    assert "not closed with 'end'" in mermaid_syntax_issues("Sequence Diagram", unclosed)[0]
    extra = "sequenceDiagram\n  alt ok\n    A->>B: x\n  else no\n    A->>B: y\n  end\n  end\n"
    assert "line 7: 'end' without an open block" in mermaid_syntax_issues("Sequence Diagram", extra)[0]


def test_subgraphs_must_be_closed_and_a_node_must_not_be_called_end():
    unclosed = 'flowchart TD\n  subgraph U["User"]\n    A --> B\n'
    assert "subgraph(s) are not closed" in mermaid_syntax_issues("Activity Diagram", unclosed)[0]
    end_node = "flowchart TD\n  A -->|done| end\n"
    assert "a node called 'end'" in mermaid_syntax_issues("Activity Diagram", end_node)[0]
    fine = "flowchart TD\n  A -->|done| End\n  End([Finish])\n"
    assert mermaid_syntax_issues("Activity Diagram", fine) == []


def test_class_and_state_blocks_must_be_closed():
    cls = "classDiagram\n  class Task {\n    +id String\n"
    assert "not closed" in mermaid_syntax_issues("Class Diagram", cls)[0]
    state = "stateDiagram-v2\n  state Active {\n    [*] --> Running\n  }\n  }\n"
    assert "line 5: '}' without an open block" in mermaid_syntax_issues("State Machine Diagram", state)[0]
    note = "stateDiagram-v2\n  [*] --> Open\n  note right of Open : uses {braces} in text\n"
    assert mermaid_syntax_issues("State Machine Diagram", note) == []


def test_comments_are_ignored():
    body = "sequenceDiagram\n  %% Note over A,B,C: only a comment\n  A->>B: x\n"
    assert mermaid_syntax_issues("Sequence Diagram", body) == []


def test_the_audit_reports_a_syntax_error_and_is_not_consistent():
    design = UMLDiagrams(sequence_diagram=NOTE_OVER_THREE, component_diagram=CLASS_ARROW_IN_FLOWCHART)
    issues = DesignAgent.run_programmatic_consistency_checks(design)
    assert any(i.startswith("Sequence Diagram line 5: a note spans") for i in issues)
    assert any(i.startswith("Component Diagram line 4: '--|>'") for i in issues)
    rechecked = DesignAgent.recheck_after_change(design, "a test")
    assert rechecked.consistency_check.is_consistent is False


@pytest.mark.parametrize("path", sorted(Path("showcases").glob("0*/**/design.json")), ids=str)
def test_every_showcase_diagram_passes_the_syntax_checks(path):
    design = UMLDiagrams.model_validate_json(path.read_text(encoding="utf-8"))
    issues = [i for i in DesignAgent.run_programmatic_consistency_checks(design)
              if "Mermaid cannot draw" in i]
    assert issues == []
