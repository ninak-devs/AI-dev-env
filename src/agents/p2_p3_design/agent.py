"""Phases P2 and P3 - UML design and interactive refinement.

The agent produces seven Mermaid views from an approved requirements
document, and can refine them on developer feedback. On top of the LLM's own
self-review we run deterministic checks in Python ("immediately verifiable
output"): a diagram that the model claims is fine but that is missing a header
or an unlabelled decision branch is still reported as a problem.
"""

from __future__ import annotations

import re
from typing import List, Tuple

from src.agents.p2_p3_design.mermaid_syntax import mermaid_syntax_issues
from src.agents.p2_p3_design.prompts import (
    P2_DESIGN_SYSTEM_PROMPT,
    P2_EXPLAIN_SYSTEM_PROMPT,
    P3_AUDIT_SYSTEM_PROMPT,
    P3_REFINEMENT_SYSTEM_PROMPT,
)
from src.core.llm import LLMClient
from src.core.state import (
    ConsistencyCheckResult,
    DesignAnswer,
    RequirementsDocument,
    UMLDiagrams,
)

#: How many earlier question/answer pairs are sent along for follow-ups.
_EXPLAIN_HISTORY_TURNS = 3

#: field name -> (required mermaid header, human readable label)
_REQUIRED_HEADERS = {
    "use_case_diagram": ("flowchart", "Use Case Diagram"),
    "activity_diagram": ("flowchart", "Activity Diagram"),
    "class_diagram": ("classDiagram", "Class Diagram"),
    "state_machine_diagram": ("stateDiagram", "State Machine Diagram"),
    "sequence_diagram": ("sequenceDiagram", "Sequence Diagram"),
    "component_diagram": ("flowchart", "Component Diagram"),
    "deployment_diagram": ("flowchart", "Deployment Diagram"),
}


def _strip_fences(text: str) -> str:
    """Remove accidental ```mermaid fences around a diagram body."""
    body = (text or "").strip()
    if not body.startswith("```"):
        return body
    lines = body.splitlines()
    lines = lines[1:]  # drop opening fence (possibly ```mermaid)
    while lines and lines[-1].strip().startswith("```"):
        lines.pop()
    return "\n".join(lines).strip()


def _class_bodies(class_diagram: str) -> dict:
    """Map class name -> body lines. Deliberately regex-free."""
    bodies: dict = {}
    current = None
    for raw in (class_diagram or "").splitlines():
        line = raw.strip()
        if line.startswith("class ") and line.endswith("{"):
            current = line[len("class "):-1].strip()
            bodies[current] = []
        elif current is not None:
            if line == "}":
                current = None
            else:
                bodies[current].append(line)
    return bodies


def _lifecycle_entities(class_diagram: str) -> set:
    """Entities that clearly own a lifecycle and need a state machine.

    Two signals, both cheap and low-false-positive:
    * a status/state enumeration owned by the entity (TodoStatus -> Todo),
    * a scheduling lifecycle expressed as a startDate/endDate pair.
    """
    entities: set = set()
    for name, body in _class_bodies(class_diagram).items():
        joined = " ".join(body)
        if "<<enumeration>>" in joined:
            for suffix in ("Status", "State"):
                if name.endswith(suffix) and len(name) > len(suffix):
                    entities.add(name[: -len(suffix)])
        if "startDate" in joined and "endDate" in joined:
            entities.add(name)
    return {entity for entity in entities if entity}


def _enum_literals(class_diagram: str, enum_name: str) -> set:
    body = _class_bodies(class_diagram).get(enum_name, [])
    if "<<enumeration>>" not in " ".join(body):
        return set()
    return {line for line in body if line and not line.startswith("<<")}


def _covered_entities(class_diagram: str, state_machine: str) -> set:
    """Entities the state machine actually models.

    A ``%% entities:`` declaration, when present, is authoritative. Otherwise
    fall back to evidence: an entity counts as covered when the states in the
    diagram include literals of its own status enumeration. Without this, a
    model that forgets the declaration would be reported for entities it did
    model correctly.
    """
    declared = _declared_entities(state_machine)
    if declared:
        return declared

    states = set(
        re.findall(r"(?<![A-Za-z0-9_])([A-Z][A-Za-z0-9_]*)", state_machine or "")
    ) - {"stateDiagram"}
    covered: set = set()
    for entity in _lifecycle_entities(class_diagram):
        literals = _enum_literals(class_diagram, entity + "Status") | _enum_literals(
            class_diagram, entity + "State"
        )
        if literals & states:
            covered.add(entity)
    return covered


def _state_labels(state_machine: str) -> dict:
    """Map state aliases to their labels: ``state "Armed" as RuleArmed``."""
    return {
        alias: label.strip()
        for label, alias in re.findall(
            r'^\s*state\s+"([^"]+)"\s+as\s+([A-Za-z_][A-Za-z0-9_]*)', state_machine or "", re.M
        )
    }


def _declared_entities(state_machine: str) -> set:
    """Read the optional '%% entities: A, B' scope declaration."""
    for line in (state_machine or "").splitlines():
        stripped = line.strip()
        if stripped.startswith("%%") and "entities:" in stripped:
            payload = stripped.split("entities:", 1)[1]
            return {part.strip() for part in payload.split(",") if part.strip()}
    return set()


class DesignAgent:
    """Generates and refines the multi-view UML design."""

    def __init__(self, llm_client: LLMClient | None = None) -> None:
        self.llm = llm_client or LLMClient()

    # -- P2 ----------------------------------------------------------------
    def generate_initial_design(self, req_doc: RequirementsDocument) -> UMLDiagrams:
        """Generate all seven diagrams plus architectural decisions."""
        if req_doc is None or not req_doc.system_requirements:
            raise ValueError(
                "The requirements document needs system requirements before "
                "a design can be derived from it."
            )

        user_msg = (
            f"Approved Requirements Document:\n{req_doc.model_dump_json(indent=2)}\n\n"
            "Generate all seven Mermaid UML diagrams (use case, activity, class, "
            "state machine, sequence, component, deployment), the architectural "
            "decisions AD-1...AD-5, and an initial self-review in "
            "consistency_check."
        )
        design = self.llm.call_structured(
            system_prompt=P2_DESIGN_SYSTEM_PROMPT,
            user_prompt=user_msg,
            response_model=UMLDiagrams,
        )
        design.is_approved = False
        return self._clean_and_check(design)

    def explain_design(
        self,
        design: UMLDiagrams,
        req_doc: RequirementsDocument | None,
        question: str,
        history: List[Tuple[str, str]] | None = None,
    ) -> DesignAnswer:
        """Answer a developer's question about the design without changing it.

        ``history`` holds earlier ``(question, answer)`` pairs so follow-ups
        such as "and what would that cost?" have context. The returned
        alternative is a proposal only; applying it goes through
        :meth:`refine_design` and the developer's review gate.
        """
        if not question or not question.strip():
            raise ValueError("The question must not be empty.")
        if design is None:
            raise ValueError("There is no design to discuss yet.")

        # The audit is not needed to explain a choice and only costs tokens.
        design_json = design.model_dump_json(indent=2, exclude={"consistency_check"})
        req_json = req_doc.model_dump_json(indent=2) if req_doc is not None else "(none)"
        earlier = ""
        if history:
            turns = history[-_EXPLAIN_HISTORY_TURNS:]
            earlier = "Earlier in this discussion:\n" + "\n".join(
                f"Q: {q}\nA: {a}" for q, a in turns
            ) + "\n\n"
        user_msg = (
            f"Requirements:\n{req_json}\n\n"
            f"Current UML Design:\n{design_json}\n\n"
            f"{earlier}"
            f"Developer question:\n\"\"\"\n{question.strip()}\n\"\"\""
        )
        answer = self.llm.call_structured(
            system_prompt=P2_EXPLAIN_SYSTEM_PROMPT,
            user_prompt=user_msg,
            response_model=DesignAnswer,
        )
        return self._ground_answer(answer, design, req_doc)

    @staticmethod
    def _ground_answer(
        answer: DesignAnswer,
        design: UMLDiagrams,
        req_doc: RequirementsDocument | None,
    ) -> DesignAnswer:
        """Drop cited ids that do not exist, so a citation is always real."""
        if req_doc is not None:
            known_reqs = {r.id for r in req_doc.system_requirements}
            known_reqs |= {n.id for n in req_doc.non_functional_requirements}
            # User requirements are plain strings such as "UR-1: ...".
            known_reqs |= {ur.split(":", 1)[0].strip() for ur in req_doc.user_requirements}
            answer.related_requirements = [
                rid for rid in dict.fromkeys(answer.related_requirements) if rid in known_reqs
            ]
        known_ads = {ad.id for ad in design.architectural_decisions}
        answer.related_decisions = [
            ad for ad in dict.fromkeys(answer.related_decisions) if ad in known_ads
        ]
        if answer.alternative is not None and not answer.alternative.strip():
            answer.alternative = None
        if answer.alternative is None:
            answer.alternative_tradeoffs = None
        return answer

    # -- P3 ----------------------------------------------------------------
    def refine_design(
        self,
        current_design: UMLDiagrams,
        req_doc: RequirementsDocument,
        developer_feedback: str,
    ) -> UMLDiagrams:
        """Apply developer feedback consistently across all diagrams."""
        if not developer_feedback or not developer_feedback.strip():
            raise ValueError("Developer feedback must not be empty.")

        user_msg = (
            f"Approved Requirements:\n{req_doc.model_dump_json(indent=2)}\n\n"
            f"Current UML Design:\n{current_design.model_dump_json(indent=2)}\n\n"
            f"Developer feedback / change request:\n\"\"\"\n"
            f"{developer_feedback.strip()}\n\"\"\"\n\n"
            "Update every affected diagram and the architectural decisions "
            "consistently, then verify the five consistency rules and document "
            "the result in consistency_check."
        )
        updated = self.llm.call_structured(
            system_prompt=P3_REFINEMENT_SYSTEM_PROMPT,
            user_prompt=user_msg,
            response_model=UMLDiagrams,
        )
        # Keep diagrams the model failed to return instead of silently losing them.
        for field_name in _REQUIRED_HEADERS:
            if not (getattr(updated, field_name) or "").strip():
                setattr(updated, field_name, getattr(current_design, field_name))
        if not updated.architectural_decisions:
            updated.architectural_decisions = current_design.architectural_decisions
        updated.is_approved = False
        return self._clean_and_check(updated)

    def self_review_design(
        self, current_design: UMLDiagrams, req_doc: RequirementsDocument
    ) -> ConsistencyCheckResult:
        """Audit the design against the requirements and the consistency rules."""
        if req_doc is None:
            raise ValueError(
                "An audit needs the requirements document to check coverage against."
            )
        user_msg = (
            f"Requirements:\n{req_doc.model_dump_json(indent=2)}\n\n"
            f"Current UML Design:\n{current_design.model_dump_json(indent=2)}\n\n"
            "Perform a rigorous self-review against the requirements and the "
            "five consistency rules."
        )
        result = self.llm.call_structured(
            system_prompt=P3_AUDIT_SYSTEM_PROMPT,
            user_prompt=user_msg,
            response_model=ConsistencyCheckResult,
        )
        local_issues = self.run_programmatic_consistency_checks(current_design)
        if local_issues:
            result.issues_found = list(dict.fromkeys([*result.issues_found, *local_issues]))
            result.is_consistent = False
        return result

    @classmethod
    def recheck_after_change(cls, design: UMLDiagrams, change: str) -> UMLDiagrams:
        """Run the deterministic checks again after a change the audit did not see.

        P7 aligns the class diagram to the code after the LLM refined and
        audited the design. In showcase 2 that removed an enumeration the
        audit still praised, so the stored audit said "consistent" while the
        checks found four issues. Findings are added, never removed.
        """
        issues = cls.run_programmatic_consistency_checks(design)
        audit = design.consistency_check or ConsistencyCheckResult(is_consistent=True)
        merged = list(dict.fromkeys([*audit.issues_found, *issues]))
        audit = audit.model_copy(update={
            "checks_performed": [
                *audit.checks_performed,
                f"Deterministic structural checks re-run after {change}.",
            ],
            "issues_found": merged,
            "is_consistent": audit.is_consistent and not merged,
        })
        return design.model_copy(update={"consistency_check": audit})

    # -- shared helpers ----------------------------------------------------
    def _clean_and_check(self, design: UMLDiagrams) -> UMLDiagrams:
        """Strip stray fences, then merge deterministic findings into the audit."""
        for field_name in _REQUIRED_HEADERS:
            value = getattr(design, field_name)
            if value:
                setattr(design, field_name, _strip_fences(value))

        local_issues = self.run_programmatic_consistency_checks(design)
        if design.consistency_check is None:
            design.consistency_check = ConsistencyCheckResult(
                is_consistent=not local_issues,
                checks_performed=["Deterministic structural checks (programmatic)"],
                issues_found=list(local_issues),
            )
        else:
            if local_issues:
                design.consistency_check.issues_found = list(
                    dict.fromkeys(
                        [*design.consistency_check.issues_found, *local_issues]
                    )
                )
            # A report that lists issues but claims to be consistent is
            # self-contradictory; any recorded issue means "not consistent".
            if design.consistency_check.issues_found:
                design.consistency_check.is_consistent = False
        return design

    @staticmethod
    def run_programmatic_consistency_checks(design: UMLDiagrams) -> List[str]:
        """Cheap, deterministic checks a reviewer would otherwise do by hand."""
        issues: List[str] = []

        # 1. Presence and required header.
        for field_name, (header, label) in _REQUIRED_HEADERS.items():
            body = (getattr(design, field_name) or "").strip()
            if not body:
                issues.append(f"{label} is missing or empty.")
                continue
            if header.lower() not in body.lower():
                issues.append(f"{label} does not contain a '{header}' header.")

        # 1b. Mermaid syntax: one bad line and the whole diagram does not draw.
        for field_name, (_, label) in _REQUIRED_HEADERS.items():
            issues.extend(mermaid_syntax_issues(label, getattr(design, field_name) or ""))

        # 2. Use case diagram: explicit system boundary.
        uc = design.use_case_diagram or ""
        if uc and "subgraph" not in uc.lower():
            issues.append(
                "Use Case Diagram has no explicit system boundary (expected a subgraph)."
            )

        # 3. Activity diagram: decision branches must be labelled.
        activity = design.activity_diagram or ""
        if activity:
            decisions = re.findall(r"\w+\s*\{([^}]*)\}\s*\n?", activity)
            for index, decision_text in enumerate(decisions, start=1):
                if not decision_text.strip():
                    issues.append(f"Activity Diagram decision #{index} has an empty label.")
            if "|" not in activity:
                issues.append(
                    "Activity Diagram has no labelled decision branches (expected |yes|/|no|)."
                )
            if "subgraph" not in activity.lower():
                issues.append("Activity Diagram has no swimlanes (expected subgraphs).")

        # 4. Class diagram: multiplicities and a status enumeration.
        class_diagram = design.class_diagram or ""
        if class_diagram:
            if "<<enumeration>>" not in class_diagram:
                issues.append(
                    "Class Diagram has no <<enumeration>> for the primary status."
                )
            if not re.search(r'"\s*(0\.\.1|1\.\.\*|1|0\.\.\*)\s*"', class_diagram):
                issues.append("Class Diagram associations have no multiplicities.")

        # 5. State machine: must start from an initial pseudo-state.
        state_machine = design.state_machine_diagram or ""
        if state_machine and "[*]" not in state_machine:
            issues.append("State Machine Diagram has no initial or final state ([*]).")

        # 6. Sequence diagram: dashed responses must exist.
        sequence = design.sequence_diagram or ""
        if sequence and "-->>" not in sequence:
            issues.append(
                "Sequence Diagram has no dashed response arrows (-->>)."
            )

        # 7. Deployment: communication paths should carry protocol/data labels.
        deployment = design.deployment_diagram or ""
        if deployment and "|" not in deployment:
            issues.append(
                "Deployment Diagram has no labelled communication paths "
                "(expected protocol and data)."
            )

        # 8. Architecture rationale must exist and cover the AI boundary.
        if not design.architectural_decisions:
            issues.append("No architectural decisions (AD-1...AD-n) documented.")

        # 9. Rule 4 heuristic: state names should appear in the class diagram.
        if state_machine and class_diagram:
            states = set(re.findall(r"^\s*([A-Z][A-Za-z0-9_]*)\s*:\s*$", state_machine, re.M))
            for left, right in re.findall(
                r"([A-Z][A-Za-z0-9_]*)\s*-->\s*([A-Z][A-Za-z0-9_]*)", state_machine
            ):
                states.update({left, right})
            # `state "Armed" as RuleArmed`: the alias only makes the id unique
            # inside the diagram; the label is the state's name.
            labels = _state_labels(state_machine)
            for state in sorted(states):
                label = labels.get(state, state)
                if label not in class_diagram and state not in class_diagram:
                    name = f"'{label}'" if label == state else f"'{label}' ({state})"
                    issues.append(
                        f"State {name} from the State Machine Diagram does not "
                        "appear in the Class Diagram status enumeration (Rule 4)."
                    )

        # 10. Coverage: an entity with a lifecycle needs a state machine.
        # Rule 4 only compares the states that ARE modelled, so a diagram that
        # silently ignores three of four entities still passed every check.
        if class_diagram:
            covered = _covered_entities(class_diagram, state_machine)
            for entity in sorted(_lifecycle_entities(class_diagram) - covered):
                issues.append(
                    f"Entity '{entity}' has a lifecycle (status enumeration or "
                    "start/end dates) but is not modelled in the State Machine "
                    "Diagram. Add its states, or declare the intended scope with "
                    "a '%% entities: ...' line in the state machine."
                )

        return issues
