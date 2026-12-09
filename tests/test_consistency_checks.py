"""Tests for the deterministic design checks (no LLM required)."""

from src.agents.p2_p3_design.agent import DesignAgent
from src.core.state import ArchitecturalDecision, UMLDiagrams


def _good_design() -> UMLDiagrams:
    return UMLDiagrams(
        use_case_diagram=(
            "flowchart LR\n"
            "  Dev([Developer])\n"
            '  subgraph SystemBoundary["Task Tracker"]\n'
            '    UC1(["Create Task"])\n'
            '    UC2(["Find Task"])\n'
            "  end\n"
            "  Dev --> UC1\n"
            "  Dev --> UC2\n"
        ),
        activity_diagram=(
            "flowchart TD\n"
            '  subgraph User["User"]\n'
            "    A[Enter task] --> B{Valid?}\n"
            "  end\n"
            "  B -->|yes| C[Save]\n"
            "  B -->|no| D[Show error]\n"
        ),
        class_diagram=(
            "classDiagram\n"
            "  class Task {\n"
            "    +id String\n"
            "    +status Status\n"
            "  }\n"
            "  class Status {\n"
            "    <<enumeration>>\n"
            "    Open\n"
            "    Done\n"
            "  }\n"
            '  Task "1" --> "1" Status\n'
        ),
        state_machine_diagram=(
            "stateDiagram-v2\n"
            "  [*] --> Open\n"
            "  Open --> Done: complete\n"
            "  Done --> [*]\n"
        ),
        sequence_diagram=(
            "sequenceDiagram\n"
            "  Dev->>Task: create()\n"
            "  Task-->>Dev: created\n"
        ),
        component_diagram=('flowchart LR\n  A["<<component>>\\nTaskService"]\n'),
        deployment_diagram=(
            "flowchart TB\n"
            '  subgraph Host["<<device>> Laptop"]\n'
            '    Art["<<artifact>>\\napp.py"]\n'
            "  end\n"
            '  Dev -->|"CLI: task data"| Art\n'
        ),
        architectural_decisions=[
            ArchitecturalDecision(
                id="AD-1",
                title="Local only",
                decision="No external services",
                rationale="Privacy NFR forbids sending task data outbound.",
            )
        ],
    )


def test_empty_design_reports_all_missing_diagrams():
    issues = DesignAgent.run_programmatic_consistency_checks(UMLDiagrams())
    assert any("Use Case Diagram is missing" in issue for issue in issues)
    assert any("No architectural decisions" in issue for issue in issues)


def test_well_formed_design_has_no_issues():
    issues = DesignAgent.run_programmatic_consistency_checks(_good_design())
    assert issues == []


def test_missing_system_boundary_is_flagged():
    design = _good_design()
    design.use_case_diagram = "flowchart LR\n  Dev([Developer]) --> UC1([\"Create Task\"])\n"
    issues = DesignAgent.run_programmatic_consistency_checks(design)
    assert any("system boundary" in issue.lower() for issue in issues)


def test_state_not_in_class_diagram_is_flagged():
    design = _good_design()
    design.state_machine_diagram = (
        "stateDiagram-v2\n  [*] --> Open\n  Open --> Archived\n  Archived --> [*]\n"
    )
    issues = DesignAgent.run_programmatic_consistency_checks(design)
    assert any("Archived" in issue and "Rule 4" in issue for issue in issues)


def test_state_alias_is_checked_by_its_label():
    """`state "Open" as TaskOpen` names the state Open; TaskOpen is only an id.

    Showcase 3 was reported inconsistent seven times because the check
    compared ids such as RuleArmed with the enumeration value Armed.
    """
    design = _good_design()
    design.state_machine_diagram = (
        "stateDiagram-v2\n"
        '  state "Open" as TaskOpen\n'
        '  state "Archived" as TaskArchived\n'
        "  [*] --> TaskOpen\n"
        "  TaskOpen --> TaskArchived\n"
    )
    issues = [i for i in DesignAgent.run_programmatic_consistency_checks(design) if "Rule 4" in i]
    assert issues == [
        "State 'Archived' (TaskArchived) from the State Machine Diagram does not "
        "appear in the Class Diagram status enumeration (Rule 4)."
    ]


def test_unlabelled_activity_branches_are_flagged():
    design = _good_design()
    design.activity_diagram = (
        "flowchart TD\n  subgraph User[\"User\"]\n    A --> B{ok?}\n  end\n"
    )
    issues = DesignAgent.run_programmatic_consistency_checks(design)
    assert any("labelled decision branches" in issue for issue in issues)


def test_clean_and_check_merges_llm_audit_and_marks_inconsistent():
    design = UMLDiagrams()
    cleaned = DesignAgent()._clean_and_check(design)
    assert cleaned.consistency_check is not None
    assert cleaned.consistency_check.is_consistent is False
    assert cleaned.consistency_check.issues_found

def test_recheck_after_change_replaces_a_stale_consistent_audit():
    """Showcase 2: P7 removed the enumeration after the LLM audit praised it."""
    from src.core.state import ConsistencyCheckResult

    design = _good_design()
    design.consistency_check = ConsistencyCheckResult(
        is_consistent=True, checks_performed=["Rule 4: states match Status"]
    )
    design.class_diagram = 'classDiagram\n  class Task {\n    +id String\n  }\n  Task "1" --> "1" Task\n'

    rechecked = DesignAgent.recheck_after_change(design, "the class diagram was aligned")
    audit = rechecked.consistency_check
    assert audit.is_consistent is False
    assert any("<<enumeration>>" in issue for issue in audit.issues_found)
    assert audit.checks_performed[0] == "Rule 4: states match Status"  # kept
    assert "re-run after the class diagram was aligned" in audit.checks_performed[-1]
    assert design.consistency_check.is_consistent is True  # the input is not mutated
