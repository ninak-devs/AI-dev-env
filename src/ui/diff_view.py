"""What changed: compare an earlier version of an artefact with the current one.

Every pipeline step is saved by the LangGraph checkpointer, so earlier
versions of the requirements, the design, the code, the tests and the
deployment are already there (``Orchestrator.history``). Each artefact is
turned into named texts (one per requirement block, diagram or file) and
compared line by line with ``difflib``.
"""

from __future__ import annotations

import difflib
from typing import Any, Dict, List, Sequence, Tuple

import streamlit as st

from src.core.state import (
    DeploymentArtefacts,
    GeneratedCode,
    ProjectState,
    RequirementsDocument,
    TestResult,
    UMLDiagrams,
)

#: ProjectState field -> label shown to the reviewer.
FIELD_LABELS = {
    "requirements": "Requirements",
    "design": "Design",
    "code": "Code",
    "tests": "Tests",
    "deployment": "Deployment",
}


def _requirements_texts(doc: RequirementsDocument) -> Dict[str, str]:
    texts: Dict[str, str] = {}
    if doc.user_requirements:
        texts["User requirements"] = "\n".join(doc.user_requirements)
    if doc.system_requirements:
        blocks = []
        for req in doc.system_requirements:
            lines = [f"{req.id} {req.title} ({req.user_requirement_ref})", f"  {req.specification}"]
            lines += [f"  - {c}" for c in req.acceptance_criteria]
            blocks.append("\n".join(lines))
        texts["System requirements"] = "\n\n".join(blocks)
    if doc.non_functional_requirements:
        texts["Non-functional requirements"] = "\n".join(
            f"{n.id} [{n.category}] {n.constraint}" for n in doc.non_functional_requirements
        )
    if doc.clarification_questions:
        texts["Clarifying questions"] = "\n".join(
            f"{q.id} {q.question} -> {q.answer or '(open)'}" for q in doc.clarification_questions
        )
    return texts


def _design_texts(design: UMLDiagrams) -> Dict[str, str]:
    texts = {
        label: getattr(design, field)
        for field, label in UMLDiagrams.DIAGRAM_FIELDS.items()
        if getattr(design, field)
    }
    if design.architectural_decisions:
        texts["Architectural decisions"] = "\n\n".join(
            f"{d.id} {d.title}\n  {d.decision}\n  Rationale: {d.rationale}"
            for d in design.architectural_decisions
        )
    return texts


def artefact_texts(value: Any) -> Dict[str, str]:
    """Named texts of one artefact, ready for a line diff."""
    if value is None:
        return {}
    if isinstance(value, RequirementsDocument):
        return _requirements_texts(value)
    if isinstance(value, UMLDiagrams):
        return _design_texts(value)
    if isinstance(value, GeneratedCode):
        return dict(value.files)
    if isinstance(value, TestResult):
        return dict(value.test_files)
    if isinstance(value, DeploymentArtefacts):
        names = {
            "Dockerfile": value.dockerfile,
            "docker-compose.yml": value.docker_compose,
            "run.sh": value.run_script,
            "healthcheck.sh": value.healthcheck_script,
            ".env.example": value.env_template,
        }
        return {name: text for name, text in names.items() if text}
    raise TypeError(f"No text form for {type(value).__name__}.")


def _version_label(state: ProjectState, number: int) -> str:
    from src.ui.pipeline_view import PHASE_LABELS  # avoid an import cycle

    last = state.phase_results[-1] if state.phase_results else None
    if last is None:
        return f"v{number} · start"
    phase = PHASE_LABELS.get(last.phase, last.phase)
    status = {"AWAITING_REVIEW": "for review", "APPROVED": "approved"}.get(
        last.status, last.status.lower()
    )
    return f"v{number} · {phase}, {status}"


def versions(history: Sequence[ProjectState], field: str) -> List[Tuple[str, Dict[str, str]]]:
    """Distinct versions of one artefact, oldest first, as (label, texts)."""
    found: List[Tuple[str, Dict[str, str]]] = []
    for state in history:
        texts = artefact_texts(getattr(state, field))
        if not texts or (found and found[-1][1] == texts):
            continue
        found.append((_version_label(state, len(found) + 1), texts))
    return found


def diff_texts(old: Dict[str, str], new: Dict[str, str]) -> List[Tuple[str, str, int, int]]:
    """(name, unified diff, lines added, lines removed) for every changed text."""
    changes = []
    for name in sorted(set(old) | set(new)):
        before = (old.get(name) or "").splitlines()
        after = (new.get(name) or "").splitlines()
        if before == after:
            continue
        lines = list(difflib.unified_diff(
            before, after,
            fromfile=name if name in old else "(new)",
            tofile=name if name in new else "(removed)",
            lineterm="", n=2,
        ))
        added = sum(1 for line in lines if line.startswith("+") and not line.startswith("+++"))
        removed = sum(1 for line in lines if line.startswith("-") and not line.startswith("---"))
        changes.append((name, "\n".join(lines), added, removed))
    return changes


def render_changes(history: Sequence[ProjectState], fields: Sequence[str], key: str) -> None:
    """Expander: pick an earlier version and see what changed since then."""
    available = [(f, versions(history, f)) for f in fields]
    available = [(f, v) for f, v in available if len(v) > 1]
    title = "Changes: what is different from an earlier version"
    with st.expander(title, expanded=False):
        if not available:
            st.caption("Only one version so far: nothing to compare yet.")
            return
        if len(available) > 1:
            names = [FIELD_LABELS[f] for f, _ in available]
            # The key names the options: a new artefact gets a fresh widget.
            chosen = st.radio("Artefact", names, horizontal=True,
                              key=f"{key}_field_{'_'.join(names)}")
            field, found = available[names.index(chosen)]
        else:
            field, found = available[0]
        labels = [label for label, _ in found[:-1]]
        old_label = st.selectbox(
            f"Compare the current {FIELD_LABELS[field].lower()} ({found[-1][0]}) with",
            list(reversed(labels)),
            # A new version resets the choice to the version right before it.
            key=f"{key}_{field}_version_{len(found)}",
        )
        old = found[labels.index(old_label)][1]
        changes = diff_texts(old, found[-1][1])
        if not changes:
            st.caption("No differences.")
            return
        added = sum(c[2] for c in changes)
        removed = sum(c[3] for c in changes)
        st.markdown(f"**{len(changes)} part(s) changed:** :green[+{added}] :red[-{removed}] lines")
        for name, diff, plus, minus in changes:
            st.markdown(f"`{name}` :green[+{plus}] :red[-{minus}]")
            st.code(diff, language="diff")
