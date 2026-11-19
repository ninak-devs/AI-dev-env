"""Persist Person 1's artefacts (P1 + P2/P3) into a showcase folder.

Layout produced under ``<output_dir>``::

    p1_requirements/requirements.json
    p1_requirements/requirements.md
    p2_design/*.mmd            (one file per diagram)
    p2_design/design.json
    docs/design.md             (the reviewed document, Piz Alva style)
"""

from __future__ import annotations

import json
from pathlib import Path

from src.core.state import RequirementsDocument, UMLDiagrams

#: Diagram field -> file name used on disk.
_DIAGRAM_FILES = {
    "use_case_diagram": "01_use_case.mmd",
    "activity_diagram": "02_activity.mmd",
    "class_diagram": "03_class.mmd",
    "state_machine_diagram": "04_state_machine.mmd",
    "sequence_diagram": "05_sequence.mmd",
    "component_diagram": "06_component.mmd",
    "deployment_diagram": "07_deployment.mmd",
}


def _requirements_markdown(req: RequirementsDocument) -> str:
    parts: list[str] = ["# Requirements", ""]
    parts += ["## Raw description", "", req.raw_prompt or "_(none)_", ""]
    parts += ["## User requirements", ""]
    parts += [f"- {ur}" for ur in req.user_requirements] or ["_(none)_"]
    parts += ["", "## System requirements", ""]
    if req.system_requirements:
        for sr in req.system_requirements:
            parts += [
                f"### {sr.id} - {sr.title}",
                "",
                f"Refines: {sr.user_requirement_ref or 'n/a'}",
                "",
                sr.specification,
                "",
                "Acceptance criteria:",
            ]
            parts += [f"- {ac}" for ac in sr.acceptance_criteria]
            parts += [""]
    else:
        parts += ["_(none)_", ""]

    parts += ["## Non-functional requirements", ""]
    if req.non_functional_requirements:
        parts += [
            f"- **{nfr.id}** [{nfr.category}]: {nfr.constraint}"
            for nfr in req.non_functional_requirements
        ]
    else:
        parts += ["_(none)_"]
    parts += [""]

    if req.clarification_questions:
        parts += ["## Clarification questions", ""]
        for q in req.clarification_questions:
            answer = q.answer or "_unanswered_"
            parts += [f"- **{q.id}** [{q.category}] {q.question}", f"  - Answer: {answer}"]
        parts += [""]

    status = "approved" if req.is_approved else "not approved"
    parts += [f"_Status: {status}; ambiguous: {req.is_ambiguous}_", ""]
    return "\n".join(parts)


def export_left_wing_artefacts(
    output_dir: str | Path,
    req_doc: RequirementsDocument,
    design: UMLDiagrams,
) -> None:
    """Write requirements, diagrams and ``docs/design.md`` for one project."""
    base = Path(output_dir)
    req_dir = base / "p1_requirements"
    des_dir = base / "p2_design"
    docs_dir = base / "docs"
    for directory in (req_dir, des_dir, docs_dir):
        directory.mkdir(parents=True, exist_ok=True)

    # 1. Requirements as JSON (machine readable) and Markdown (reviewable).
    (req_dir / "requirements.json").write_text(
        req_doc.model_dump_json(indent=2), encoding="utf-8"
    )
    (req_dir / "requirements.md").write_text(
        _requirements_markdown(req_doc), encoding="utf-8"
    )

    # 2. One .mmd per diagram, plus the whole design as JSON.
    for field_name, filename in _DIAGRAM_FILES.items():
        content = getattr(design, field_name)
        if content:
            (des_dir / filename).write_text(content.strip() + "\n", encoding="utf-8")
    (des_dir / "design.json").write_text(
        design.model_dump_json(indent=2), encoding="utf-8"
    )

    # 3. The combined design document.
    (docs_dir / "design.md").write_text(
        _design_markdown(req_doc, design), encoding="utf-8"
    )


def _design_markdown(req: RequirementsDocument, design: UMLDiagrams) -> str:
    """Render ``docs/design.md``: requirements -> decisions -> the seven views."""
    fence = "```"
    parts: list[str] = ["# System Design and Architecture", ""]

    parts += ["## 1. Requirements summary", "", "### User requirements", ""]
    parts += [f"- {ur}" for ur in req.user_requirements] or ["_(none)_"]
    parts += ["", "### System requirements", ""]
    parts += [
        f"- **{sr.id} ({sr.title})**: {sr.specification}"
        for sr in req.system_requirements
    ] or ["_(none)_"]
    parts += ["", "### Non-functional requirements", ""]
    parts += [
        f"- **{nfr.id}** [{nfr.category}]: {nfr.constraint}"
        for nfr in req.non_functional_requirements
    ] or ["_(none)_"]
    parts += ["", "---", "", "## 2. Architectural decisions", ""]

    if design.architectural_decisions:
        parts += ["| ID | Title | Decision | Rationale |", "| :--- | :--- | :--- | :--- |"]
        for ad in design.architectural_decisions:
            parts.append(
                f"| {ad.id} | {ad.title} | {ad.decision} | {ad.rationale} |"
            )
    else:
        parts += ["_(no decisions documented)_"]

    consistency = design.consistency_check
    if consistency is not None:
        parts += ["", "### Consistency audit", ""]
        parts += [f"- Consistent: {consistency.is_consistent}"]
        parts += [f"- Checks performed: {len(consistency.checks_performed)}"]
        for check in consistency.checks_performed:
            parts.append(f"  - {check}")
        if consistency.issues_found:
            parts += ["", "Issues:"]
            parts += [f"- {issue}" for issue in consistency.issues_found]
        if consistency.improvement_suggestions:
            parts += ["", "Suggestions:"]
            parts += [f"- {s}" for s in consistency.improvement_suggestions]

    parts += ["", "---", "", "## 3. UML models", ""]
    for index, (field_name, label) in enumerate(UMLDiagrams.DIAGRAM_FIELDS.items(), start=1):
        body = (getattr(design, field_name) or "").strip()
        parts += [f"### 3.{index} {label}", ""]
        if body:
            parts += [fence + "mermaid", body, fence, ""]
        else:
            parts += ["_(diagram missing)_", ""]

    status = "approved" if design.is_approved else "not approved"
    parts += ["---", "", f"_Design status: {status}_", ""]
    return "\n".join(parts)


def save_state(output_dir: str | Path, state_json: str) -> None:
    """Convenience helper for saving a whole ProjectState snapshot."""
    base = Path(output_dir)
    base.mkdir(parents=True, exist_ok=True)
    parsed = json.loads(state_json)
    (base / "project_state.json").write_text(
        json.dumps(parsed, indent=2, ensure_ascii=False), encoding="utf-8"
    )