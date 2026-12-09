"""Shared Pydantic models for the whole pipeline (P1-P7).

These models are the contract between the agents:
- P1 produces a RequirementsDocument.
- P2/P3 produce UMLDiagrams.
- P4-P6 add code, tests and deployment artefacts.

Everything is serialisable to JSON so a project can be saved, diffed and
re-loaded between sessions.
"""

from __future__ import annotations

from typing import ClassVar, Dict, List, Optional

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# P1 - Requirements
# ---------------------------------------------------------------------------
class ClarificationQuestion(BaseModel):
    """A single question the agent asks instead of guessing."""

    id: str = Field(description="Short stable id, e.g. Q1")
    category: str = Field(
        description="Scope, Ambiguity, Data Persistence, Error Handling, "
        "NFR, Privacy or AI Boundary"
    )
    question: str = Field(description="Precise question addressed to the developer")
    answer: Optional[str] = None


class SystemRequirement(BaseModel):
    """A precise, testable functional requirement."""

    id: str = Field(description="Hierarchical id, e.g. REQ-1.1")
    user_requirement_ref: str = Field(description="Reference to a UR id, e.g. UR-1")
    title: str
    specification: str = Field(description="Precise, testable specification")
    acceptance_criteria: List[str] = Field(default_factory=list)


class NonFunctionalRequirement(BaseModel):
    """A measurable quality constraint (performance, security, privacy...)."""

    id: str = Field(description="e.g. NFR-1")
    category: str = Field(
        description="Performance, Security, Privacy/GDPR, Availability or Usability"
    )
    constraint: str = Field(
        description="Measurable condition, e.g. response time < 300 ms or 48h offline"
    )


class RequirementsDocument(BaseModel):
    raw_prompt: str = ""
    is_ambiguous: bool = Field(
        default=False,
        description="True when important information is missing and questions are needed",
    )
    clarification_questions: List[ClarificationQuestion] = Field(default_factory=list)
    user_requirements: List[str] = Field(
        default_factory=list, description="UR-1, UR-2, ... business goals"
    )
    system_requirements: List[SystemRequirement] = Field(default_factory=list)
    non_functional_requirements: List[NonFunctionalRequirement] = Field(default_factory=list)
    is_approved: bool = False

    def unanswered_questions(self) -> List[ClarificationQuestion]:
        """Questions the developer still has to answer before approval."""
        return [q for q in self.clarification_questions if not q.answer]


# ---------------------------------------------------------------------------
# P2 / P3 - Design
# ---------------------------------------------------------------------------
class ArchitecturalDecision(BaseModel):
    id: str = Field(description="e.g. AD-1")
    title: str
    decision: str
    rationale: str = Field(
        description="Justification, including boundary, privacy or latency arguments"
    )


class ConsistencyCheckResult(BaseModel):
    """Outcome of the P3 cross-diagram consistency audit."""

    is_consistent: bool = False
    checks_performed: List[str] = Field(default_factory=list)
    issues_found: List[str] = Field(default_factory=list)
    improvement_suggestions: List[str] = Field(default_factory=list)


class DesignAnswer(BaseModel):
    """Answer to a developer's question about the design (P2 discussion).

    Answering never changes the design. An alternative is only a proposal: the
    developer decides whether to send it through the P3 refinement gate.
    """

    answer: str = Field(description="Direct answer grounded in the diagrams and requirements")
    referenced_elements: List[str] = Field(
        default_factory=list,
        description="Diagram elements the answer is about, e.g. 'Class Diagram: Task'",
    )
    related_requirements: List[str] = Field(
        default_factory=list, description="Requirement ids that motivate the choice, e.g. REQ-1.2"
    )
    related_decisions: List[str] = Field(
        default_factory=list, description="Architectural decision ids, e.g. AD-2"
    )
    alternative: Optional[str] = Field(
        default=None,
        description="A concrete alternative phrased as a change request, or null",
    )
    alternative_tradeoffs: Optional[str] = Field(
        default=None, description="What the alternative gains and loses, or null"
    )


class UMLDiagrams(BaseModel):
    """The seven Mermaid views plus architecture rationale."""

    use_case_diagram: Optional[str] = Field(
        None, description="Mermaid flowchart LR with an explicit system boundary"
    )
    activity_diagram: Optional[str] = Field(
        None, description="Mermaid flowchart with swimlanes and unhappy paths"
    )
    class_diagram: Optional[str] = Field(
        None, description="Mermaid classDiagram, conceptual, singular nouns"
    )
    state_machine_diagram: Optional[str] = Field(
        None, description="Mermaid stateDiagram-v2 matching the status enum"
    )
    sequence_diagram: Optional[str] = Field(
        None, description="Mermaid sequenceDiagram with solid/dashed arrows and alt/loop"
    )
    component_diagram: Optional[str] = Field(
        None, description="Mermaid flowchart with component stereotypes and interfaces"
    )
    deployment_diagram: Optional[str] = Field(
        None, description="Mermaid flowchart with device/artifact nodes and data path labels"
    )

    architectural_decisions: List[ArchitecturalDecision] = Field(default_factory=list)
    consistency_check: Optional[ConsistencyCheckResult] = None
    is_approved: bool = False

    #: Field name -> human readable label. ClassVar keeps it out of the JSON schema.
    DIAGRAM_FIELDS: ClassVar[Dict[str, str]] = {
        "use_case_diagram": "Use Case Diagram",
        "activity_diagram": "Activity Diagram",
        "class_diagram": "Class Diagram",
        "state_machine_diagram": "State Machine Diagram",
        "sequence_diagram": "Sequence Diagram",
        "component_diagram": "Component Diagram",
        "deployment_diagram": "Deployment Diagram",
    }

    def diagrams(self) -> Dict[str, Optional[str]]:
        """Return only the diagram texts, keyed by field name."""
        return {name: getattr(self, name) for name in self.DIAGRAM_FIELDS}

    def missing_diagrams(self) -> List[str]:
        return [name for name, text in self.diagrams().items() if not (text or "").strip()]


# ---------------------------------------------------------------------------
# P4 - Code generation: a structured view of the class diagram
# ---------------------------------------------------------------------------
class UMLClassAttribute(BaseModel):
    """A single attribute parsed from the UML class diagram."""

    name: str
    type: str = Field(default="Any", description="Python-friendly type hint")
    visibility: str = Field(default="+", description="UML visibility marker: + - # ~")


class UMLClassMethod(BaseModel):
    """A single operation parsed from the UML class diagram."""

    name: str
    parameters: List[str] = Field(default_factory=list, description="Parameter names")
    return_type: str = Field(default="None")
    visibility: str = Field(default="+")


class UMLClass(BaseModel):
    """A class or enumeration derived from the Mermaid class diagram."""

    name: str
    attributes: List[UMLClassAttribute] = Field(default_factory=list)
    methods: List[UMLClassMethod] = Field(default_factory=list)
    is_enumeration: bool = False
    enum_values: List[str] = Field(default_factory=list)


class UMLRelation(BaseModel):
    """An association / dependency between two UML classes."""

    source: str
    target: str
    label: str = ""
    left_multiplicity: str = ""
    right_multiplicity: str = ""


class ClassModel(BaseModel):
    """Structured view of the class diagram - the contract P4 generates from.

    The design phase stores diagrams as Mermaid *strings*. To derive code from
    the model (rather than from prose) we parse the class diagram into this
    structure first. P4-P6 are generated from a ``ClassModel`` plus the
    requirements, never from the raw prompt.
    """

    classes: List[UMLClass] = Field(default_factory=list)
    relations: List[UMLRelation] = Field(default_factory=list)

    def class_names(self) -> List[str]:
        return [c.name for c in self.classes]

    def by_name(self, name: str) -> Optional[UMLClass]:
        for cls in self.classes:
            if cls.name == name:
                return cls
        return None


# ---------------------------------------------------------------------------
# P4 - P6 - Code, tests, deployment
# ---------------------------------------------------------------------------
class GeneratedCode(BaseModel):
    files: Dict[str, str] = Field(default_factory=dict)
    is_approved: bool = False
    # -- P4 additions (defaults keep backwards compatibility) --------------
    class_model: Optional[ClassModel] = None
    validation_ok: bool = False
    validation_issues: List[str] = Field(default_factory=list)


class TestResult(BaseModel):
    test_files: Dict[str, str] = Field(default_factory=dict)
    passed: bool = False
    coverage_percent: float = 0.0
    stdout: str = ""
    stderr: str = ""
    retry_count: int = 0
    # -- P5 additions ------------------------------------------------------
    failures: List[str] = Field(default_factory=list)
    healing_log: List[str] = Field(default_factory=list)
    execution_skipped: bool = False
    skip_reason: str = ""


class DeploymentArtefacts(BaseModel):
    dockerfile: Optional[str] = None
    docker_compose: Optional[str] = None
    run_script: Optional[str] = None
    # -- P6 additions ------------------------------------------------------
    healthcheck_script: Optional[str] = None
    env_template: Optional[str] = None
    validation_issues: List[str] = Field(default_factory=list)
    validation_ok: bool = False
    build_status: str = Field(
        default="not_started",
        description="not_started|generated|generated_with_issues|built|failed|skipped",
    )
    build_log: str = ""
    verification_digest: str = ""
    compose_status: str = Field(
        default="not_run",
        description="not_run|passed|failed: the opt-in start of the generated "
        "Dockerfile and compose file with docker compose",
    )
    compose_log: str = ""


# ---------------------------------------------------------------------------
# P7 - Drift between the class diagram and the code (Person 3)
# ---------------------------------------------------------------------------
class DriftItem(BaseModel):
    """One difference between a UML diagram and the code."""

    kind: str = Field(
        description="class, method, attribute or enum_value (class diagram); "
        "sequence_call, participant or state (sequence and state machine diagrams)"
    )
    direction: str = Field(description="missing_in_code or missing_in_uml")
    class_name: str
    member: str = ""
    severity: str = Field(
        default="drift",
        description="drift (counts as drift), warning (other diagrams, for the "
        "reviewer) or info (implementation detail)",
    )
    location: str = Field(default="", description="e.g. app/service.py:12 or class diagram")
    detail: str = ""


class DriftReport(BaseModel):
    """Result of comparing the class diagram with the code via ``ast``."""

    items: List[DriftItem] = Field(default_factory=list)
    checked_classes: List[str] = Field(default_factory=list)
    diagram_items: List[DriftItem] = Field(
        default_factory=list,
        description="Sequence and state machine diagram vs code. Shown to the "
        "reviewer; not counted as drift and not repaired by align_uml.",
    )

    def drift_items(self) -> List[DriftItem]:
        return [item for item in self.items if item.severity == "drift"]

    def info_items(self) -> List[DriftItem]:
        return [item for item in self.items if item.severity == "info"]

    @property
    def has_drift(self) -> bool:
        return bool(self.drift_items())


class MaintenanceRecord(BaseModel):
    """One change request through the lecture's maintenance cycle.

    Reproduce -> Failing test -> Fix -> Classify & version -> Align design.
    """

    id: str = Field(description="e.g. CR-1")
    request: str = Field(description="Bug report or change request as written by the developer")
    status: str = Field(
        default="open",
        description="open, reproduced, fixed, classified or closed",
    )

    # 1. Reproduce
    summary: str = ""
    affected_requirements: List[str] = Field(default_factory=list)
    affected_classes: List[str] = Field(default_factory=list)
    reproduction_steps: List[str] = Field(default_factory=list)
    expected_behaviour: str = ""
    actual_behaviour: str = ""

    # 2. Failing test
    new_test_files: Dict[str, str] = Field(default_factory=dict)
    red_confirmed: bool = False
    red_run: str = ""

    # 3. Fix
    code_before: Dict[str, str] = Field(default_factory=dict)
    fix_summary: str = ""
    changed_files: List[str] = Field(default_factory=list)
    green_confirmed: bool = False
    green_run: str = ""

    # 4. Classify & version
    category: str = Field(
        default="",
        description="corrective, preventive, adaptive, additive, perfective or emergency",
    )
    bump: str = Field(default="", description="patch, minor or major")
    rationale: str = ""
    api_changes: List[str] = Field(default_factory=list)
    version_before: str = ""
    version_after: str = ""

    # 5. Align design
    aligned_artefacts: List[str] = Field(default_factory=list)
    changelog_entry: str = ""
    commit_message: str = ""


# ---------------------------------------------------------------------------
# Orchestration - what a phase reports to the developer (Person 3)
# ---------------------------------------------------------------------------
class PhaseResult(BaseModel):
    """Uniform report of one phase run, shown at the human review gate.

    The agents keep returning their own artefact models. The orchestration
    layer wraps each run in a PhaseResult so the UI can treat all phases alike.
    """

    phase: str = Field(description="e.g. P2_DESIGN")
    status: str = Field(
        default="AWAITING_REVIEW",
        description="AWAITING_REVIEW, IN_PROGRESS, FAILED, APPROVED or SKIPPED",
    )
    changed_artefacts: List[str] = Field(default_factory=list)
    agent_message: str = ""
    review_prompt: str = ""


# ---------------------------------------------------------------------------
# Root state
# ---------------------------------------------------------------------------
class ProjectState(BaseModel):
    project_name: str = "unnamed_project"
    current_phase: str = "P1_REQUIREMENTS"
    human_feedback: Optional[str] = None

    requirements: RequirementsDocument = Field(default_factory=RequirementsDocument)
    design: Optional[UMLDiagrams] = None
    code: GeneratedCode = Field(default_factory=GeneratedCode)
    tests: TestResult = Field(default_factory=TestResult)
    deployment: DeploymentArtefacts = Field(default_factory=DeploymentArtefacts)

    drift_detected: bool = False
    drift_report: Optional[DriftReport] = None

    #: Semantic version of the generated project (starts at the first verified deployment).
    version: str = "1.0.0"
    maintenance_records: List[MaintenanceRecord] = Field(default_factory=list)

    @property
    def current_maintenance(self) -> Optional[MaintenanceRecord]:
        """The change request currently in the maintenance cycle, if any."""
        return self.maintenance_records[-1] if self.maintenance_records else None

    # -- orchestration additions (defaults keep backwards compatibility) ----
    #: The report currently waiting for the developer's decision.
    pending_review: Optional[PhaseResult] = None
    #: History of every phase run, including refinements and approvals.
    phase_results: List[PhaseResult] = Field(default_factory=list)

    #: Audit trail. maintenance_log is kept for backwards compatibility.
    maintenance_log: List[str] = Field(default_factory=list)
    ai_log: List[str] = Field(default_factory=list)

    def log(self, message: str) -> None:
        """Append a note to both audit trails."""
        self.ai_log.append(message)
        self.maintenance_log.append(message)
