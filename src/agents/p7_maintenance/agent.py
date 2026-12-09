"""P7 maintenance agent: repair code from the diagram, persist P7 artefacts.

Detection and the diagram-side repair are deterministic (``drift.py``). Only
"code follows diagram" needs the LLM: it gets the class diagram, the drift
items and the current source files, and returns the files it changed. The
result is checked again with ``detect_drift`` before the developer sees it.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import Any, Dict, List

from pydantic import BaseModel, Field

from src.agents.p4_codegen.paths import safe_relative_path
from src.agents.p7_maintenance.drift import detect_drift
from src.core.llm import LLMClient
from src.core.state import DriftReport, GeneratedCode, UMLDiagrams

P7_CODE_REPAIR_SYSTEM_PROMPT = """You are a senior Python developer doing maintenance.
The UML class diagram is the approved design. The code has drifted from it.
Change the code so that it matches the class diagram again:

1. Implement every class, public method, attribute and enum value that the
   diagram models but the code lacks.
2. A public method or class that exists only in the code: if it is a renamed
   version of a modelled element, rename it back to the diagram name and update
   all call sites. Do not delete unrelated helper classes or exceptions.
3. Keep behaviour, signatures of untouched code, imports and style unchanged.
   Make the smallest change that removes the drift.
4. Never add secrets, network access or shell execution.

Return ONLY the files you changed, each with its complete new content, in
'files' (relative path -> content). Explain the change in one sentence in 'notes'.
"""


class _CodeRepairPayload(BaseModel):
    files: Dict[str, str] = Field(default_factory=dict)
    notes: str = ""


class MaintenanceAgent:
    """LLM-backed repair for the direction "code follows diagram"."""

    def __init__(self, llm_client: Any | None = None) -> None:
        self.llm = llm_client or LLMClient()

    def repair_code(
        self, design: UMLDiagrams, code: GeneratedCode, report: DriftReport
    ) -> tuple[GeneratedCode, str]:
        """Return the repaired code and a short note. Raises ValueError on bad output."""
        if not report.has_drift:
            return code, "No drift, nothing to repair."

        drift_lines = "\n".join(
            f"- {i.kind} {i.class_name}{'.' + i.member if i.member else ''}: "
            f"{i.direction} ({i.location}). {i.detail}"
            for i in report.drift_items()
        )
        sources = "\n\n".join(
            f"### {path}\n{content}"
            for path, content in sorted(code.files.items())
            if path.endswith(".py")
        )
        user_msg = (
            f"Approved UML class diagram:\n{design.class_diagram}\n\n"
            f"Detected drift (diagram vs code):\n{drift_lines}\n\n"
            f"Current source files:\n{sources}\n\n"
            "Change the code so that it matches the diagram."
        )
        payload = self.llm.call_structured(
            system_prompt=P7_CODE_REPAIR_SYSTEM_PROMPT,
            user_prompt=user_msg,
            response_model=_CodeRepairPayload,
        )
        if not payload.files:
            raise ValueError("The model returned no changed files.")

        files = dict(code.files)
        for raw_path, content in payload.files.items():
            path = safe_relative_path(raw_path)
            if path.endswith(".py"):
                try:
                    ast.parse(content)
                except SyntaxError as exc:
                    raise ValueError(f"Repaired file {path} has a syntax error: {exc}") from exc
            files[path] = content

        repaired = code.model_copy(deep=True, update={"files": files, "is_approved": False})
        return repaired, payload.notes.strip()


def export_maintenance_artefacts(
    output_dir: str | Path, design: UMLDiagrams | None, report: DriftReport | None
) -> None:
    """Write ``p7_maintenance/``: aligned class diagram, design and drift report.

    Kept separate from ``p2_design/`` and ``p3_refined/`` so the original
    design of Person 1 stays untouched and the alignment is traceable.
    """
    base = Path(output_dir) / "p7_maintenance"
    base.mkdir(parents=True, exist_ok=True)
    if design is not None:
        (base / "design.json").write_text(design.model_dump_json(indent=2), encoding="utf-8")
        if design.class_diagram:
            (base / "03_class.mmd").write_text(
                design.class_diagram.strip() + "\n", encoding="utf-8"
            )
    if report is not None:
        (base / "drift_report.json").write_text(
            json.dumps(report.model_dump(mode="json"), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )


def read_code_from_disk(project_dir: str | Path) -> Dict[str, str]:
    """Read ``p4_code/`` back from disk (after a manual edit in the IDE)."""
    base = Path(project_dir) / "p4_code"
    if not base.is_dir():
        raise FileNotFoundError(f"No p4_code/ folder in {project_dir}.")
    files: Dict[str, str] = {}
    for path in sorted(base.rglob("*")):
        if path.is_file() and path.name != "code.json" and "__pycache__" not in path.parts:
            files[path.relative_to(base).as_posix()] = path.read_text(encoding="utf-8")
    return files


def recheck(design: UMLDiagrams | None, code: GeneratedCode) -> DriftReport:
    if design is None:
        return detect_drift("", code.files)
    return detect_drift(
        design.class_diagram or "", code.files,
        design.sequence_diagram or "", design.state_machine_diagram or "",
    )


__all__: List[str] = [
    "MaintenanceAgent",
    "export_maintenance_artefacts",
    "read_code_from_disk",
    "recheck",
]


def export_maintenance_change(output_dir: str | Path, state: Any, record: Any) -> None:
    """Write everything a closed change request touched, ready for ONE commit.

    ``p7_maintenance/`` holds the maintained requirements and all diagrams
    (same layout as Person 1's exporter), plus ``changes/<id>.md``, the commit
    message and ``maintenance.json`` (version and records). ``CHANGELOG.md``
    sits in the project root; ``p4_code/`` and ``p5_tests/`` are updated.
    The workflow never commits: the developer reviews and commits.
    """
    from src.agents.p2_p3_design.exporter import export_left_wing_artefacts
    from src.agents.p4_codegen.exporter import export_code_artefacts, export_test_artefacts

    base = Path(output_dir)
    maintenance = base / "p7_maintenance"
    changes = maintenance / "changes"
    changes.mkdir(parents=True, exist_ok=True)

    if state.design is not None:
        export_left_wing_artefacts(maintenance, state.requirements, state.design)
    export_maintenance_artefacts(base, state.design, state.drift_report)
    export_code_artefacts(base, state.code)
    export_test_artefacts(base, state.tests)

    changelog = base / "CHANGELOG.md"
    previous = changelog.read_text(encoding="utf-8") if changelog.is_file() else ""
    header = "# Changelog\n\n"
    body = previous[len(header):] if previous.startswith(header) else previous
    changelog.write_text(header + record.changelog_entry + "\n" + body, encoding="utf-8")

    (changes / f"{record.id}_commit_message.txt").write_text(record.commit_message, encoding="utf-8")
    (changes / f"{record.id}.md").write_text(_record_markdown(record), encoding="utf-8")
    (maintenance / "maintenance.json").write_text(
        json.dumps(
            {
                "version": record.version_after or state.version,
                "records": [r.model_dump(mode="json", exclude={"code_before"})
                            for r in state.maintenance_records],
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def _record_markdown(record: Any) -> str:
    """Human readable protocol of one change request (for review and the report)."""
    lines = [
        f"# {record.id}: {record.summary or record.request}",
        "",
        f"- Category: **{record.category}**, SemVer: **{record.bump}** "
        f"({record.version_before} -> {record.version_after})",
        f"- Status: {record.status}",
        "",
        "## Request",
        "",
        record.request.strip(),
        "",
        "## 1. Reproduce",
        "",
        f"- Affected: {', '.join(record.affected_requirements + record.affected_classes) or '-'}",
        f"- Expected: {record.expected_behaviour}",
        f"- Actual: {record.actual_behaviour}",
        *[f"{i}. {step}" for i, step in enumerate(record.reproduction_steps, 1)],
        "",
        "## 2. Failing test",
        "",
        f"- Files: {', '.join(sorted(record.new_test_files)) or '-'}",
        f"- Red confirmed: {record.red_confirmed}",
        f"- Run: {record.red_run}",
        "",
        "## 3. Fix",
        "",
        f"- {record.fix_summary}",
        f"- Changed files: {', '.join(record.changed_files) or '-'}",
        f"- Green confirmed: {record.green_confirmed}",
        f"- Run: {record.green_run}",
        "",
        "## 4. Classify & version",
        "",
        f"- {record.rationale}",
        f"- Public API changes: {', '.join(record.api_changes) or 'none'}",
        "",
        "## 5. Align design",
        "",
        f"- Aligned: {', '.join(record.aligned_artefacts)}",
        "",
        "## Commit message",
        "",
        "```",
        record.commit_message.rstrip(),
        "```",
        "",
    ]
    return "\n".join(lines)
