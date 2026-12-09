"""Traceability: from a requirement to the design, the code and the tests, and back.

Requirement ids (``UR-1``, ``REQ-1.2``, ``NFR-3``) are found literally wherever
an artefact cites them: architectural decisions, diagram lines, code, tests.
The generated code does not cite requirement ids, so the step from a
requirement to the code goes through the names the requirement mentions: a
class or method of the class diagram whose name appears in the requirement
text (``fire``, ``Game``, ``markDone`` as "mark done") is linked to where the
code defines it. That link is a heuristic and the UI says so.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from src.agents.p4_codegen.uml_parser import parse_class_model
from src.core.state import RequirementsDocument, UMLDiagrams

_DIAGRAMS = (
    ("Use case", "use_case_diagram"),
    ("Activity", "activity_diagram"),
    ("Class", "class_diagram"),
    ("State machine", "state_machine_diagram"),
    ("Sequence", "sequence_diagram"),
    ("Component", "component_diagram"),
    ("Deployment", "deployment_diagram"),
)
#: One-word method names that occur in almost every requirement text.
_GENERIC = {
    "state", "status", "read", "write", "load", "save", "get", "set", "list", "create",
    "update", "delete", "remove", "add", "find", "run", "start", "stop", "open", "close",
    "connect", "value", "data", "info", "name", "time", "check", "validate", "handle",
}
_STOPWORDS = {"the", "and", "for", "with", "from", "into", "only", "per", "all", "any", "out", "not"}
_UR_ID = re.compile(r"^\s*(UR-\d+)\s*[:.)-]?\s*(.*)$", re.S)


@dataclass
class Requirement:
    id: str
    kind: str  # "user", "system" or "non-functional"
    title: str
    text: str  # everything the name matching reads (title included)
    parent: str = ""  # the UR a system requirement refines
    detail: str = ""  # for display: the specification without the title
    criteria: List[str] = field(default_factory=list)


@dataclass
class CodeSymbol:
    name: str  # "Game" or "Game.fire"
    file: str
    line: int
    end_line: int


@dataclass
class Trace:
    requirement: Requirement
    related: List[Requirement] = field(default_factory=list)
    decisions: List[Tuple[str, str]] = field(default_factory=list)  # (AD id, title)
    diagram_lines: List[Tuple[str, str]] = field(default_factory=list)  # (diagram, line)
    elements: List[str] = field(default_factory=list)  # design elements the text names
    code: List[CodeSymbol] = field(default_factory=list)
    code_lines: List[Tuple[str, int, str]] = field(default_factory=list)  # id cited in code
    tests: List[str] = field(default_factory=list)  # "tests/x.py::test_y"


def requirements(doc: Optional[RequirementsDocument]) -> List[Requirement]:
    """Every requirement of the document, in document order."""
    if doc is None:
        return []
    items: List[Requirement] = []
    for number, raw in enumerate(doc.user_requirements, start=1):
        match = _UR_ID.match(raw)
        rid, text = (match.group(1), match.group(2).strip()) if match else (f"UR-{number}", raw)
        items.append(Requirement(rid, "user", _shorten(text), text, detail=text))
    for sr in doc.system_requirements:
        text = " ".join([sr.title, sr.specification, *sr.acceptance_criteria])
        items.append(Requirement(sr.id, "system", sr.title, text, sr.user_requirement_ref,
                                 sr.specification, list(sr.acceptance_criteria)))
    for nfr in doc.non_functional_requirements:
        items.append(Requirement(nfr.id, "non-functional", nfr.category,
                                 f"{nfr.category}: {nfr.constraint}", detail=nfr.constraint))
    return items


def code_symbols(files: Dict[str, str]) -> Dict[str, CodeSymbol]:
    """Classes and their methods, keyed ``Class`` and ``Class.method``."""
    symbols: Dict[str, CodeSymbol] = {}
    for path, source in sorted(files.items()):
        if not path.endswith(".py"):
            continue
        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue
        for node in tree.body:
            if not isinstance(node, ast.ClassDef):
                continue
            symbols.setdefault(node.name, CodeSymbol(node.name, path, node.lineno, node.end_lineno or node.lineno))
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    key = f"{node.name}.{item.name}"
                    symbols.setdefault(key, CodeSymbol(key, path, item.lineno, item.end_lineno or item.lineno))
    return symbols


def trace(
    requirement_id: str,
    doc: Optional[RequirementsDocument],
    design: Optional[UMLDiagrams],
    code_files: Dict[str, str],
    test_files: Dict[str, str],
) -> Optional[Trace]:
    """Everything that cites or implements one requirement."""
    items = requirements(doc)
    current = next((r for r in items if r.id == requirement_id), None)
    if current is None:
        return None
    result = Trace(current)
    result.related = [
        r for r in items
        if (current.kind == "system" and r.id == current.parent)
        or (current.kind == "user" and r.parent == current.id)
    ]
    cites = _cites(requirement_id)

    if design is not None:
        for ad in design.architectural_decisions:
            if cites.search(" ".join([ad.title, ad.decision, ad.rationale])):
                result.decisions.append((ad.id, ad.title))
        for label, attr in _DIAGRAMS:
            for line in (getattr(design, attr) or "").splitlines():
                if cites.search(line):
                    result.diagram_lines.append((label, line.strip()))

    # Design elements the requirement names, then where the code defines them.
    model = parse_class_model((design.class_diagram or "") if design else "")
    symbols = code_symbols(code_files)
    methods, classes = [], []
    for cls in model.classes:
        class_named = _mentions(current.text, cls.name)
        if class_named:
            classes.append(cls.name)
        for method in cls.methods:
            # A generic one-word method ("state", "read") counts only together
            # with its class; "fire" or "markDone" are specific on their own.
            words = _words(method.name.strip("_"))
            specific = class_named or len(words) > 1 or words[:1] not in ([w] for w in _GENERIC)
            if specific and _mentions(current.text, method.name):
                methods.append(f"{cls.name}.{method.name}")
    result.elements = methods + classes
    result.code = [symbols[name] for name in result.elements if name in symbols]

    for path, source in sorted(code_files.items()):
        for number, line in enumerate(source.splitlines(), start=1):
            if cites.search(line):
                result.code_lines.append((path, number, line.strip()))

    called = {name.split(".", 1)[1] for name in methods}
    result.tests = _tests_for(test_files, cites, called, _title_pairs(current.title))
    return result


def requirements_for(symbol: str, doc: Optional[RequirementsDocument]) -> List[Requirement]:
    """The way back: requirements whose text names a class or ``Class.method``."""
    name = symbol.rsplit(".", 1)[-1]
    return [r for r in requirements(doc) if _mentions(r.text, name)]


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _cites(requirement_id: str) -> re.Pattern:
    """``REQ-1.1`` but not ``REQ-1.10`` or ``REQ-1.1.2``."""
    return re.compile(rf"(?<![\w.-]){re.escape(requirement_id)}(?![\w]|\.\d)")


def _words(name: str) -> List[str]:
    """``markDone`` -> ["mark", "done"], ``place_fleet`` -> ["place", "fleet"]."""
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name).replace("_", " ")
    return [w.lower() for w in spaced.split() if w]


def _mentions(text: str, name: str) -> bool:
    """Whether the text names a class or method (word match; -s, -ed, -ing allowed)."""
    words = _words(name.strip("_"))
    if not words or len("".join(words)) < 4:
        return False  # "id", "get", "run" would match almost anything
    phrase = r"[\s_-]*".join(re.escape(w) for w in words)
    return re.search(rf"(?<![A-Za-z]){phrase}(?:e?s|e?d|ing)?(?![A-Za-z])", text, re.I) is not None


def _title_pairs(title: str) -> List[str]:
    """Adjacent word pairs of a title: "Prevent double booking" -> ["prevent_double", "double_booking"]."""
    words = [_singular(w) for w in re.findall(r"[a-z0-9]+", title.lower())
             if len(w) > 2 and w not in _STOPWORDS]
    return [f"{a}_{b}" for a, b in zip(words, words[1:])]


def _singular(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def _tests_for(test_files: Dict[str, str], cites: re.Pattern, called: set, pairs: List[str]) -> List[str]:
    strong: List[str] = []  # cite the requirement or are named after it
    weak: List[str] = []  # call a method the requirement names
    for path, source in sorted(test_files.items()):
        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue
        lines = source.splitlines()
        module_cites = bool(cites.search(ast.get_docstring(tree) or ""))  # """Tests for REQ-1.4"""
        for node in ast.walk(tree):
            if not (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test")):
                continue
            body = "\n".join(lines[node.lineno - 1:node.end_lineno or node.lineno])
            calls = {
                (n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", ""))
                for n in ast.walk(node) if isinstance(n, ast.Call)
            }
            name = "_".join(_singular(w) for w in node.name.lower().split("_"))
            if module_cites or cites.search(body) or any(pair in name for pair in pairs):
                strong.append(f"{path}::{node.name}")
            elif calls & called:
                weak.append(f"{path}::{node.name}")
    return strong + weak


def _shorten(text: str, limit: int = 70) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"
