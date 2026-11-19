"""Guard the invariant: recorded issues always mean 'not consistent'."""

from src.agents.p2_p3_design.agent import DesignAgent
from src.core.state import (
    ArchitecturalDecision,
    ConsistencyCheckResult,
    RequirementsDocument,
    SystemRequirement,
    UMLDiagrams,
)


def _requirements() -> RequirementsDocument:
    return RequirementsDocument(
        raw_prompt="task tracker",
        user_requirements=["UR-1: Manage tasks"],
        system_requirements=[
            SystemRequirement(
                id="REQ-1.1",
                user_requirement_ref="UR-1",
                title="Create task",
                specification="A task can be created.",
            )
        ],
    )


def _design_claiming_consistent_with_issues() -> UMLDiagrams:
    """A model that lists issues but still claims consistency."""
    return UMLDiagrams(
        use_case_diagram='flowchart LR\n  subgraph S["X"]\n  end',
        activity_diagram='flowchart TD\n  subgraph U["U"]\n  A-->|yes|B\n  end',
        class_diagram='classDiagram\n  class Status {\n    <<enumeration>>\n    Open\n  }\n  Task "1" --> "1" Status\n',
        state_machine_diagram="stateDiagram-v2\n  [*] --> Open\n  Open --> [*]\n",
        sequence_diagram="sequenceDiagram\n  A->>B: req\n  B-->>A: res\n",
        component_diagram='flowchart LR\n  C["<<component>>\\nSvc"]\n',
        deployment_diagram='flowchart TB\n  N["<<device>>\\nHost"]\n  A -->|"HTTPS: JSON"| N\n',
        architectural_decisions=[],
        consistency_check=ConsistencyCheckResult(
            is_consistent=True,
            checks_performed=["all rules"],
            issues_found=["A deliberate simplification I made."],
        ),
    )


def test_issues_present_forces_inconsistent():
    cleaned = DesignAgent()._clean_and_check(_design_claiming_consistent_with_issues())
    assert cleaned.consistency_check.issues_found
    assert cleaned.consistency_check.is_consistent is False


def test_self_review_issues_force_inconsistent():
    from tests.test_agents_with_stub import StubClient

    stub = StubClient(
        [
            ConsistencyCheckResult(
                is_consistent=True,
                checks_performed=["rule1"],
                issues_found=["A contradiction the model still called consistent."],
            )
        ]
    )
    design = _design_claiming_consistent_with_issues()
    design.consistency_check = None
    result = DesignAgent(stub).self_review_design(design, _requirements())
    assert result.is_consistent is False


def test_clean_design_without_issues_stays_consistent():
    design = _design_claiming_consistent_with_issues()
    design.architectural_decisions = [
        ArchitecturalDecision(
            id="AD-1",
            title="Local only",
            decision="No external services",
            rationale="Privacy NFR forbids outbound data.",
        )
    ]
    design.consistency_check = ConsistencyCheckResult(
        is_consistent=True, checks_performed=["all rules"], issues_found=[]
    )
    cleaned = DesignAgent()._clean_and_check(design)
    assert cleaned.consistency_check.issues_found == []
    assert cleaned.consistency_check.is_consistent is True