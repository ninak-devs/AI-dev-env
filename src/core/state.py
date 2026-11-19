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
# P4 - P6 - Code, tests, deployment
# ---------------------------------------------------------------------------
class GeneratedCode(BaseModel):
    files: Dict[str, str] = Field(default_factory=dict)
    is_approved: bool = False


class TestResult(BaseModel):
    test_files: Dict[str, str] = Field(default_factory=dict)
    passed: bool = False
    coverage_percent: float = 0.0
    stdout: str = ""
    stderr: str = ""
    retry_count: int = 0


class DeploymentArtefacts(BaseModel):
    dockerfile: Optional[str] = None
    docker_compose: Optional[str] = None
    run_script: Optional[str] = None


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

    #: Audit trail. maintenance_log is kept for backwards compatibility.
    maintenance_log: List[str] = Field(default_factory=list)
    ai_log: List[str] = Field(default_factory=list)

    def log(self, message: str) -> None:
        """Append a note to both audit trails."""
        self.ai_log.append(message)
        self.maintenance_log.append(message)