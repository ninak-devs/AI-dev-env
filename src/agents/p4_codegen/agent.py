"""Phase P4 - UML-driven code generation.

The agent turns an *approved* design into Python source files. Crucially it
generates from a ClassModel parsed out of the class diagram (not from the raw
prompt), then validates the result before a developer can approve it:

* path safety (no absolute paths, no ``..`` traversal, expected file types),
* Python syntax (``ast.parse``),
* basic UML-to-code consistency (every modelled class and method is present),
* no hard-coded secrets and no obviously unsafe constructs.

Generation and repair both go through the shared LLMClient, so the disk cache
and structured-output guarantees apply for free.
"""

from __future__ import annotations

import ast
import re
from typing import Dict, List, Set

from pydantic import BaseModel, Field
from src.agents.p4_codegen.paths import safe_relative_path

from src.agents.p4_codegen.prompts import (
    P4_CODEGEN_SYSTEM_PROMPT,
    P4_REPAIR_SYSTEM_PROMPT,
)
from src.agents.p4_codegen.uml_parser import parse_class_model
from src.core.llm import LLMClient
from src.core.state import ClassModel, GeneratedCode, RequirementsDocument, UMLDiagrams

#: File types we accept as generated output.
_ALLOWED_SUFFIXES = (
    ".py",
    ".txt",
    ".md",
    ".cfg",
    ".ini",
    ".toml",
    ".json",
    ".env.example",
)

#: Patterns that suggest an embedded secret. Conservative to avoid false alarms.
_SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9]{16,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"(?i)api[_-]?key\s*=\s*['\"][^'\"]{8,}['\"]"),
    re.compile(r"(?i)password\s*=\s*['\"][^'\"]+['\"]"),
    re.compile(r"(?i)secret\s*=\s*['\"][^'\"]{8,}['\"]"),
]

#: Constructs we refuse in generated code.
_UNSAFE_PATTERNS = [
    (re.compile(r"\bos\.system\s*\("), "os.system() call"),
    (
        re.compile(r"\bsubprocess\.(Popen|run|call|check_output|check_call)\s*\("),
        "subprocess invocation",
    ),
    (re.compile(r"(?<!\w)eval\s*\("), "eval() call"),
    (re.compile(r"(?<!\w)exec\s*\("), "exec() call"),
    (re.compile(r"\b__import__\s*\("), "dynamic __import__()"),
]


class _GeneratedCodePayload(BaseModel):
    """Schema the LLM must return: a mapping of relative path -> file content."""

    files: Dict[str, str] = Field(default_factory=dict)
    notes: List[str] = Field(default_factory=list)


def is_safe_path(path: str) -> bool:
    """Reject absolute paths, traversal and unexpected file types."""
    if not path or path != path.strip():
        return False
    try:
        normalised = safe_relative_path(path)
    except ValueError:
        return False
    if not normalised.endswith(_ALLOWED_SUFFIXES):
        return False
    return True


def _collect_code_symbols(files: Dict[str, str]) -> Dict[str, Dict[str, Set[str]]]:
    """Map class name -> {'methods': set, 'attributes': set} across all .py files."""
    symbols: Dict[str, Dict[str, Set[str]]] = {}
    for path, content in files.items():
        if not path.endswith(".py"):
            continue
        try:
            tree = ast.parse(content)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                entry = symbols.setdefault(
                    node.name, {"methods": set(), "attributes": set(), "values": set()}
                )
                for child in node.body:
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        entry["methods"].add(child.name)
                        if child.args.args:
                            receiver = child.args.args[0].arg
                            for member in ast.walk(child):
                                if (
                                    isinstance(member, ast.Attribute)
                                    and isinstance(member.ctx, ast.Store)
                                    and isinstance(member.value, ast.Name)
                                    and member.value.id == receiver
                                ):
                                    entry["attributes"].add(member.attr)
                    elif isinstance(child, ast.AnnAssign) and isinstance(
                        child.target, ast.Name
                    ):
                        entry["attributes"].add(child.target.id)
                    elif isinstance(child, ast.Assign):
                        for target in child.targets:
                            if isinstance(target, ast.Name):
                                entry["attributes"].add(target.id)
                        # Enum member values (Completed = "done"), see validate().
                        if isinstance(child.value, ast.Constant) and isinstance(
                            child.value.value, str
                        ):
                            entry["values"].add(child.value.value)
    return symbols


class CodeGenerationAgent:
    """Generates, validates and (optionally) repairs Python code from UML."""

    def __init__(self, llm_client: LLMClient | None = None) -> None:
        self.llm = llm_client or LLMClient()

    # -- public entry point ------------------------------------------------
    def generate_code(
        self,
        req_doc: RequirementsDocument,
        design: UMLDiagrams,
        max_repair_attempts: int = 1,
    ) -> GeneratedCode:
        """Generate code from an approved design, validating and repairing."""
        if not req_doc.is_approved:
            raise ValueError("Approve the requirements before generating code.")
        if design is None or not design.is_approved or not (design.class_diagram or "").strip():
            raise ValueError(
                "An approved design with a class diagram is required before "
                "code can be generated."
            )

        class_model = parse_class_model(design.class_diagram or "")
        if not class_model.classes:
            raise ValueError(
                "The class diagram could not be parsed into any classes; "
                "refine the design before generating code."
            )

        user_msg = self._build_generation_prompt(req_doc, design, class_model)
        payload = self.llm.call_structured(
            system_prompt=P4_CODEGEN_SYSTEM_PROMPT,
            user_prompt=user_msg,
            response_model=_GeneratedCodePayload,
        )

        files = self._sanitise_files(payload.files)
        issues = self.validate(files, class_model)

        attempts = 0
        while issues and attempts < max_repair_attempts:
            attempts += 1
            repair_msg = self._build_repair_prompt(files, class_model, issues)
            repair_payload = self.llm.call_structured(
                system_prompt=P4_REPAIR_SYSTEM_PROMPT,
                user_prompt=repair_msg,
                response_model=_GeneratedCodePayload,
            )
            repaired = self._sanitise_files(repair_payload.files)
            if repaired:
                files = repaired
            issues = self.validate(files, class_model)

        return GeneratedCode(
            files=files,
            is_approved=False,
            class_model=class_model,
            validation_ok=not issues,
            validation_issues=issues,
        )

    # -- validation --------------------------------------------------------
    @staticmethod
    def validate(files: Dict[str, str], class_model: ClassModel) -> List[str]:
        """Return a list of problems; empty means the output is acceptable."""
        issues: List[str] = []

        if not files:
            return ["No files were generated."]

        for path, content in files.items():
            if not is_safe_path(path):
                issues.append(f"Unsafe or disallowed file path: '{path}'.")
                continue
            if path.endswith(".py"):
                try:
                    ast.parse(content)
                except SyntaxError as exc:
                    issues.append(
                        f"Syntax error in '{path}': {exc.msg} (line {exc.lineno})."
                    )
            for pattern in _SECRET_PATTERNS:
                if pattern.search(content):
                    issues.append(
                        f"Possible hard-coded secret detected in '{path}'."
                    )
            for pattern, label in _UNSAFE_PATTERNS:
                if pattern.search(content):
                    issues.append(f"Unsafe construct in '{path}': {label}.")

        # UML-to-code consistency: every modelled class must be realised.
        symbols = _collect_code_symbols(files)
        for uml_class in class_model.classes:
            if uml_class.name not in symbols:
                issues.append(
                    f"Class '{uml_class.name}' from the UML model is missing "
                    "from the generated code."
                )
                continue
            realised = symbols[uml_class.name]
            for attribute in uml_class.attributes:
                names = {attribute.name, f"_{attribute.name}"}
                if names.isdisjoint(realised["attributes"] | realised["methods"]):
                    issues.append(f"Attribute '{uml_class.name}.{attribute.name}' is missing.")
            # Same rule as the P7 drift check: an enumeration value matches a
            # member by name or by value, ignoring case (open -> Open = "open").
            spellings = {s.casefold() for s in realised["attributes"] | realised["values"]}
            for value in uml_class.enum_values:
                if value.casefold() not in spellings:
                    issues.append(f"Enumeration value '{uml_class.name}.{value}' is missing.")
            for method in uml_class.methods:
                if method.name and method.name not in realised["methods"]:
                    if method.name.startswith("__"):
                        continue
                    issues.append(
                        f"Method '{uml_class.name}.{method.name}' from the UML "
                        "model is missing from the generated code."
                    )

        if not any(path.endswith(".py") for path in files):
            issues.append("No Python source files were generated.")

        return issues

    # -- helpers -----------------------------------------------------------
    @staticmethod
    def _sanitise_files(raw_files: Dict[str, str]) -> Dict[str, str]:
        """Normalise paths and drop disallowed entries before validation."""
        cleaned: Dict[str, str] = {}
        for path, content in (raw_files or {}).items():
            normalised = (path or "").strip().replace("\\", "/")
            if not normalised:
                continue
            cleaned[normalised] = content if content is not None else ""
        return cleaned

    @staticmethod
    def _build_generation_prompt(
        req_doc: RequirementsDocument, design: UMLDiagrams, class_model: ClassModel
    ) -> str:
        return (
            "Approved requirements document:\n"
            f"{req_doc.model_dump_json(indent=2, exclude={'raw_prompt'})}\n\n"
            "ClassModel parsed from the approved class diagram:\n"
            f"{class_model.model_dump_json(indent=2)}\n\n"
            "State machine diagram (behaviour):\n"
            f"{(design.state_machine_diagram or '').strip()}\n\n"
            "Sequence diagram (interactions):\n"
            f"{(design.sequence_diagram or '').strip()}\n\n"
            "Deployment diagram (runtime architecture):\n"
            f"{(design.deployment_diagram or '').strip()}\n\n"
            "Generate the complete Python project now, realising every class "
            "and method in the ClassModel."
        )

    @staticmethod
    def _build_repair_prompt(
        files: Dict[str, str], class_model: ClassModel, issues: List[str]
    ) -> str:
        joined = "\n".join(f"- {issue}" for issue in issues)
        file_block = "\n\n".join(
            f"### {path}\n{content}\n" for path, content in files.items()
        )
        return (
            "The generated code failed validation.\n\n"
            f"Problems:\n{joined}\n\n"
            "ClassModel that must be realised:\n"
            f"{class_model.model_dump_json(indent=2)}\n\n"
            f"Current files:\n{file_block}\n\n"
            "Return the full corrected file set."
        )


def validate_against_design(code: GeneratedCode, design: UMLDiagrams | None) -> GeneratedCode:
    """Run the P4 checks on code that did not come from P4.

    Code read back from disk, edited by hand or repaired in P7 carries no
    validation result. Without this it showed as "failed with 0 issues".
    """
    class_model = parse_class_model((design.class_diagram or "") if design else "")
    issues = CodeGenerationAgent.validate(code.files, class_model)
    return code.model_copy(update={
        "class_model": class_model,
        "validation_ok": not issues,
        "validation_issues": issues,
    })
