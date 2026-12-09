"""P7 maintenance cycle from the lecture (Person 3, criterion C2).

    Reproduce -> Failing test -> Fix -> Classify & version -> Align design

The LLM does the creative work (analysis, test, fix, classification proposal,
requirement and diagram updates). Everything that can be decided by rules is
deterministic and overrides the model:

- "red" and "green" come from real pytest runs in the P5 Docker sandbox,
- the SemVer bump is at least what the public API diff demands
  (removed public class or method -> major, added -> minor),
- the version number, changelog entry and commit message are generated text.

The workflow never commits. It writes a commit message the developer uses.
"""

from __future__ import annotations

import ast
import re
from datetime import date
from typing import Any, Dict, List, Optional, Set, Tuple

from pydantic import BaseModel, Field

from src.agents.p1_requirements.agent import RequirementsAgent
from src.agents.p2_p3_design.agent import DesignAgent
from src.agents.p4_codegen.paths import safe_relative_path
from src.agents.p5_testing.agent import _looks_like_test_path
from src.agents.p7_maintenance.drift import collect_code_classes
from src.core.llm import LLMClient
from src.core.state import MaintenanceRecord, RequirementsDocument, UMLDiagrams

CATEGORIES = ("corrective", "preventive", "adaptive", "additive", "perfective", "emergency")
BUMPS = ("patch", "minor", "major")

# ---------------------------------------------------------------------------
# Prompts and response schemas
# ---------------------------------------------------------------------------
_REPRODUCE_PROMPT = """You are a maintenance engineer. A developer reported a bug or
requested a change for an existing Python project. Analyse it against the approved
requirements, the class diagram and the code. Do not change anything yet.

Return: a one-sentence summary; the affected requirement ids (REQ-x, NFR-x) and
class names; concrete reproduction steps a test can follow; the expected
behaviour; the current (actual) behaviour of the code; and a preliminary
maintenance category: corrective (bug), preventive, adaptive (environment),
additive (new functionality), perfective (quality, no new behaviour) or
emergency (urgent production fix)."""

_FAILING_TEST_PROMPT = """You write pytest tests that reproduce a reported bug or specify
a requested change. The tests must FAIL against the current code and PASS once
the change is implemented correctly. Follow the existing test style and reuse
existing fixtures (conftest.py). Test observable behaviour, not internals.
Return only NEW test modules (path -> content) under tests/. Never modify or
repeat existing test files. Do not change application code."""

_FIX_PROMPT = """You implement a maintenance change in an existing Python project.
Make the smallest change to the application code so that the new failing tests
pass and all existing tests keep passing. Never modify tests. Keep names from
the class diagram; add new public methods only when the change needs them.
Never add secrets, network access or shell execution.
Return ONLY the application files you changed (path -> complete new content)
and a one-sentence summary."""

_CLASSIFY_PROMPT = """Classify a completed maintenance change.
Category (lecture, ISO/IEC 14764 based): corrective (fixes a defect), preventive
(prevents future faults), adaptive (adapts to a changed environment), additive
(adds new functionality), perfective (improves quality without new behaviour),
emergency (unscheduled urgent fix).
SemVer bump: patch (backwards-compatible fix), minor (backwards-compatible new
functionality), major (breaking change of the public API).
Justify both in one or two sentences."""


class _ReproducePayload(BaseModel):
    summary: str = ""
    affected_requirements: List[str] = Field(default_factory=list)
    affected_classes: List[str] = Field(default_factory=list)
    reproduction_steps: List[str] = Field(default_factory=list)
    expected_behaviour: str = ""
    actual_behaviour: str = ""
    preliminary_category: str = ""


class _FailingTestPayload(BaseModel):
    test_files: Dict[str, str] = Field(default_factory=dict)
    notes: str = ""


class _FixPayload(BaseModel):
    files: Dict[str, str] = Field(default_factory=dict)
    summary: str = ""


class _ClassifyPayload(BaseModel):
    category: str = ""
    bump: str = ""
    rationale: str = ""


# ---------------------------------------------------------------------------
# Deterministic rules
# ---------------------------------------------------------------------------
def public_api(files: Dict[str, str]) -> Set[str]:
    """Public classes and methods (``Class`` and ``Class.method``), no exceptions."""
    api: Set[str] = set()
    for name, cls in collect_code_classes(files).items():
        if name.startswith("_") or cls.is_exception:
            continue
        api.add(name)
        for member in [*cls.methods, *cls.properties]:
            if not member.startswith("_"):
                api.add(f"{name}.{member}")
    return api


def api_rule(before: Dict[str, str], after: Dict[str, str]) -> Tuple[str, List[str]]:
    """Minimum SemVer bump demanded by the public API diff, with the reasons."""
    old, new = public_api(before), public_api(after)
    removed, added = sorted(old - new), sorted(new - old)
    changes = [f"removed {item}" for item in removed] + [f"added {item}" for item in added]
    if removed:
        return "major", changes
    if added:
        return "minor", changes
    return "patch", changes


def max_bump(*bumps: str) -> str:
    valid = [b for b in bumps if b in BUMPS]
    return max(valid, key=BUMPS.index) if valid else "patch"


def bump_version(version: str, bump: str) -> str:
    match = re.match(r"^(\d+)\.(\d+)\.(\d+)", version or "")
    major, minor, patch = (int(x) for x in match.groups()) if match else (1, 0, 0)
    if bump == "major":
        return f"{major + 1}.0.0"
    if bump == "minor":
        return f"{major}.{minor + 1}.0"
    return f"{major}.{minor}.{patch + 1}"


def _test_function_names(files: Dict[str, str]) -> Set[str]:
    names: Set[str] = set()
    for content in files.values():
        try:
            tree = ast.parse(content)
        except SyntaxError:
            continue
        names |= {
            node.name for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name.startswith("test")
        }
    return names


def new_test_failures(
    failures: List[str], new_tests: Dict[str, str], old_tests: Dict[str, str] | None = None
) -> List[str]:
    """pytest failure lines that belong to the newly written tests.

    Matched by file path or by test function name. The sandbox now reports full
    node ids (``tests/test_x.py::test_y``), but runs before that fix reported
    them relative to /dev (``FAILED ../dev::test_list_warns_about_overdue_tasks``),
    so the name match is kept for those logs. Names that also exist in the old
    suite are ambiguous and only match together with the path.
    """
    names = _test_function_names(new_tests) - _test_function_names(old_tests or {})
    patterns = [*new_tests] + [f"::{name}" for name in names]
    own = []
    for line in failures:
        if any(p in line for p in patterns if not p.startswith("::")):
            own.append(line)
            continue
        # "::name" must end the node id (followed by " ", "[" or end of line).
        if any(re.search(re.escape(p) + r"(?=[\s\[]|$)", line) for p in patterns if p.startswith("::")):
            own.append(line)
    return own


def changelog_entry(record: MaintenanceRecord, today: Optional[date] = None) -> str:
    day = (today or date.today()).isoformat()
    lines = [
        f"## [{record.version_after}] - {day}",
        "",
        f"### {record.category.capitalize() or 'Changed'} ({record.id})",
        f"- {record.fix_summary or record.summary or record.request}",
    ]
    if record.api_changes:
        lines.append(f"- Public API: {', '.join(record.api_changes)}")
    if record.new_test_files:
        lines.append(f"- Tests: {', '.join(sorted(record.new_test_files))}")
    return "\n".join(lines) + "\n"


def commit_message(record: MaintenanceRecord) -> str:
    """Conventional commit message; design, code and tests go in one commit."""
    kind = {"corrective": "fix", "emergency": "fix", "additive": "feat",
            "perfective": "refactor", "preventive": "chore", "adaptive": "chore"}
    prefix = kind.get(record.category, "chore")
    breaking = "!" if record.bump == "major" else ""
    # The title describes the change (fix summary), not the reported problem.
    title = (record.fix_summary or record.summary or record.request).strip().rstrip(".")
    limit = 72 - len(prefix) - len(breaking) - 2
    if len(title) > limit:
        title = title[: limit - 3].rstrip() + "..."
    body = [
        f"{prefix}{breaking}: {title[:1].lower() + title[1:]}",
        "",
        f"Maintenance {record.id} ({record.category}, {record.bump}): "
        f"{record.version_before} -> {record.version_after}",
        "",
        f"Request: {record.request.strip()}",
    ]
    if record.fix_summary:
        body.append(f"Fix: {record.fix_summary}")
    if record.aligned_artefacts:
        body.append("Aligned in this commit: " + ", ".join(record.aligned_artefacts))
    if record.new_test_files:
        body.append("New tests: " + ", ".join(sorted(record.new_test_files)))
    return "\n".join(body) + "\n"


# ---------------------------------------------------------------------------
# LLM-backed steps
# ---------------------------------------------------------------------------
def _sources(files: Dict[str, str]) -> str:
    return "\n\n".join(f"### {p}\n{c}" for p, c in sorted(files.items()) if p.endswith(".py"))


class MaintenanceWorkflow:
    """The LLM parts of the five steps. Stateless; the record carries the state."""

    def __init__(self, llm_client: Any | None = None) -> None:
        self.llm = llm_client or LLMClient()

    # 1 ---------------------------------------------------------------------
    def reproduce(
        self, record: MaintenanceRecord, req: RequirementsDocument,
        design: UMLDiagrams, code_files: Dict[str, str],
    ) -> MaintenanceRecord:
        payload = self.llm.call_structured(
            system_prompt=_REPRODUCE_PROMPT,
            user_prompt=(
                f"Change request {record.id}:\n\"\"\"\n{record.request}\n\"\"\"\n\n"
                f"Requirements:\n{req.model_dump_json(indent=2)}\n\n"
                f"Class diagram:\n{design.class_diagram}\n\n"
                f"Current source files:\n{_sources(code_files)}"
            ),
            response_model=_ReproducePayload,
        )
        category = payload.preliminary_category.strip().lower()
        return record.model_copy(update={
            "summary": payload.summary.strip(),
            "affected_requirements": payload.affected_requirements,
            "affected_classes": payload.affected_classes,
            "reproduction_steps": payload.reproduction_steps,
            "expected_behaviour": payload.expected_behaviour.strip(),
            "actual_behaviour": payload.actual_behaviour.strip(),
            "category": category if category in CATEGORIES else "",
            "status": "reproduced",
        })

    # 2 ---------------------------------------------------------------------
    def write_failing_tests(
        self, record: MaintenanceRecord, code_files: Dict[str, str],
        existing_tests: Dict[str, str],
    ) -> Dict[str, str]:
        payload = self.llm.call_structured(
            system_prompt=_FAILING_TEST_PROMPT,
            user_prompt=(
                f"Change request {record.id}: {record.request}\n"
                f"Analysis: {record.summary}\n"
                f"Reproduction steps:\n" + "\n".join(f"- {s}" for s in record.reproduction_steps)
                + f"\nExpected: {record.expected_behaviour}\nActual: {record.actual_behaviour}\n\n"
                f"Existing test files (do not repeat):\n{_sources(existing_tests)}\n\n"
                f"Current source files:\n{_sources(code_files)}"
            ),
            response_model=_FailingTestPayload,
        )
        prefix = record.id.lower().replace("-", "")
        tests: Dict[str, str] = {}
        for raw_path, content in payload.test_files.items():
            try:
                path = safe_relative_path(raw_path)
            except ValueError:
                continue
            if not path.endswith(".py") or not _looks_like_test_path(path):
                continue
            name = path.rsplit("/", 1)[-1]
            if name == "conftest.py":
                continue
            # Own module name per change request: never overwrite the frozen suite.
            stem = name[len("test_"):] if name.startswith("test_") else name
            if stem.startswith(f"{prefix}_"):  # the model often names it test_cr1_... itself
                stem = stem[len(prefix) + 1:]
            target = f"tests/test_{prefix}_{stem}"
            ast.parse(content)  # a broken test module would never turn red for the right reason
            tests[target] = content
        if not tests:
            raise ValueError("The model returned no usable test module.")
        return tests

    # 3 ---------------------------------------------------------------------
    def implement_fix(
        self, record: MaintenanceRecord, design: UMLDiagrams,
        code_files: Dict[str, str], test_files: Dict[str, str], failures: List[str],
    ) -> Tuple[Dict[str, str], str, List[str]]:
        payload = self.llm.call_structured(
            system_prompt=_FIX_PROMPT,
            user_prompt=(
                f"Change request {record.id}: {record.request}\n"
                f"Analysis: {record.summary}\nExpected: {record.expected_behaviour}\n\n"
                f"Class diagram:\n{design.class_diagram}\n\n"
                "Failing tests:\n" + ("\n".join(failures) or "(not run)") + "\n\n"
                f"Test files (read-only):\n{_sources(test_files)}\n\n"
                f"Current source files:\n{_sources(code_files)}"
            ),
            response_model=_FixPayload,
        )
        files = dict(code_files)
        changed: List[str] = []
        for raw_path, content in payload.files.items():
            path = safe_relative_path(raw_path)
            if _looks_like_test_path(path):
                continue  # tests are frozen, a fix must not touch them
            if path.endswith(".py"):
                ast.parse(content)
            if files.get(path) != content:
                files[path] = content
                changed.append(path)
        if not changed:
            raise ValueError("The model proposed no change to the application code.")
        return files, payload.summary.strip(), sorted(changed)

    # 4 ---------------------------------------------------------------------
    def classify(self, record: MaintenanceRecord) -> _ClassifyPayload:
        return self.llm.call_structured(
            system_prompt=_CLASSIFY_PROMPT,
            user_prompt=(
                f"Change request {record.id}: {record.request}\n"
                f"Analysis: {record.summary}\nFix: {record.fix_summary}\n"
                f"Changed files: {', '.join(record.changed_files)}\n"
                f"Public API changes: {', '.join(record.api_changes) or 'none'}\n"
                f"Preliminary category: {record.category or 'none'}"
            ),
            response_model=_ClassifyPayload,
        )

    # 5 ---------------------------------------------------------------------
    def align(
        self, record: MaintenanceRecord, req: RequirementsDocument, design: UMLDiagrams,
    ) -> Tuple[RequirementsDocument, UMLDiagrams]:
        """Propagate the change: requirements first, then all seven diagrams."""
        change = (
            f"Maintenance {record.id} ({record.category}, version {record.version_after}): "
            f"{record.request.strip()}\nImplemented as: {record.fix_summary}\n"
            f"Public API changes: {', '.join(record.api_changes) or 'none'}"
        )
        new_req = RequirementsAgent(self.llm).refine_requirements(
            req,
            f"{change}\nAdd or update the system requirements and acceptance criteria "
            "so that they describe this behaviour. Keep all existing ids.",
        )
        new_req.is_approved = True
        new_design = DesignAgent(self.llm).refine_design(
            design,
            new_req,
            f"{change}\nUpdate every affected diagram consistently. Use exactly the "
            "class and method names of the implementation.",
        )
        return new_req, new_design
