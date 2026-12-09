"""P7 drift detection between the Mermaid class diagram and the code (Person 3).

Deterministic, no LLM. The class diagram is parsed with Person 2's
``parse_class_model``; the code is read with Python's ``ast``. Both are
compared in both directions:

=================  ===============================  ===============================
Element            missing in code                  missing in UML
=================  ===============================  ===============================
class              drift                            drift, exceptions only ``info``
method (public)    drift                            drift
attribute          drift                            ``info`` (conceptual diagrams
                                                    omit internal fields)
enum value         drift                            drift
=================  ===============================  ===============================

Private names (leading underscore) and dunder methods are implementation
details and never compared against the diagram.

The sequence and state machine diagrams are checked as well, by name
(``check_other_diagrams``). Their findings are *warnings* for the reviewer in
``DriftReport.diagram_items``: they do not count as drift, because
``align_uml`` repairs only the class diagram.

- Sequence diagram: every call ``A->>B: name(...)`` must exist as a method
  of B's class in the code (``createGame`` and ``create_game`` are the same
  name). Return arrows (``-->>``) and messages without a call are skipped.
  A participant that is neither a class in the code nor in the class diagram
  is reported as *info*: it may be a component or a renamed class.
- State machine: every state must appear in the code as an enum member or
  value, a string or a name; ``AlertPending`` also matches ``Pending`` of an
  enum whose name starts with ``Alert``.
- The activity diagram describes a process in prose and is not checked.

``align_uml`` repairs the diagram from the code (diagram follows code). The
opposite direction needs an LLM and lives in ``agent.py``.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
import re
from typing import Dict, List, Optional, Set, Tuple

from src.agents.p4_codegen.uml_parser import _parse_member, _parse_relation, parse_class_model
from src.core.state import DriftItem, DriftReport

_ENUM_BASES = {"Enum", "StrEnum", "IntEnum", "Flag", "IntFlag"}
_EXCEPTION_BASES = {
    "Exception", "BaseException", "ValueError", "RuntimeError", "LookupError",
    "KeyError", "IndexError", "TypeError", "OSError", "IOError", "PermissionError",
}


# ---------------------------------------------------------------------------
# Code side
# ---------------------------------------------------------------------------
@dataclass
class CodeClass:
    """What ``ast`` sees of one class."""

    name: str
    path: str
    line: int
    bases: List[str] = field(default_factory=list)
    methods: Dict[str, Tuple[int, List[str]]] = field(default_factory=dict)
    properties: Dict[str, int] = field(default_factory=dict)
    attributes: Dict[str, int] = field(default_factory=dict)
    enum_members: Dict[str, Tuple[int, str]] = field(default_factory=dict)
    is_exception: bool = False

    @property
    def is_enum(self) -> bool:
        return any(base in _ENUM_BASES for base in self.bases)

    def where(self, line: Optional[int] = None) -> str:
        return f"{self.path}:{line or self.line}"


def _base_name(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


def _decorators(node: ast.FunctionDef | ast.AsyncFunctionDef) -> Set[str]:
    names = set()
    for dec in node.decorator_list:
        if isinstance(dec, ast.Name):
            names.add(dec.id)
        elif isinstance(dec, ast.Attribute):
            names.add(dec.attr)  # e.g. title.setter -> "setter"
    return names


def collect_code_classes(files: Dict[str, str]) -> Dict[str, CodeClass]:
    """Class name -> CodeClass for every class in the ``.py`` files."""
    classes: Dict[str, CodeClass] = {}
    for path, content in sorted(files.items()):
        if not path.endswith(".py"):
            continue
        try:
            tree = ast.parse(content)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                classes[node.name] = _read_class(node, path)

    # Exceptions: built-in exception bases, *Error/*Exception names, or a base
    # that is itself an exception class in this code base (transitive).
    changed = True
    while changed:
        changed = False
        for cls in classes.values():
            if cls.is_exception:
                continue
            if any(
                base in _EXCEPTION_BASES
                or base.endswith(("Error", "Exception"))
                or (base in classes and classes[base].is_exception)
                for base in cls.bases
            ):
                cls.is_exception = True
                changed = True
    return classes


def _read_class(node: ast.ClassDef, path: str) -> CodeClass:
    cls = CodeClass(name=node.name, path=path, line=node.lineno,
                    bases=[_base_name(b) for b in node.bases])
    for child in node.body:
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            decorators = _decorators(child)
            if "property" in decorators:
                cls.properties[child.name] = child.lineno
            elif not decorators & {"setter", "deleter"}:
                params = [a.arg for a in child.args.args if a.arg not in ("self", "cls")]
                cls.methods[child.name] = (child.lineno, params)
            receiver = child.args.args[0].arg if child.args.args else None
            for sub in ast.walk(child):
                if (
                    receiver
                    and isinstance(sub, ast.Attribute)
                    and isinstance(sub.ctx, ast.Store)
                    and isinstance(sub.value, ast.Name)
                    and sub.value.id == receiver
                ):
                    cls.attributes.setdefault(sub.attr, sub.lineno)
        elif isinstance(child, ast.AnnAssign) and isinstance(child.target, ast.Name):
            cls.attributes.setdefault(child.target.id, child.lineno)
        elif isinstance(child, ast.Assign):
            for target in child.targets:
                if isinstance(target, ast.Name):
                    value = ""
                    if isinstance(child.value, ast.Constant):
                        value = str(child.value.value)
                    cls.enum_members[target.id] = (child.lineno, value)
                    cls.attributes.setdefault(target.id, child.lineno)
    return cls


def _public(name: str) -> bool:
    return not name.startswith("_")


# ---------------------------------------------------------------------------
# Comparison
# ---------------------------------------------------------------------------
def detect_drift(
    class_diagram: str,
    files: Dict[str, str],
    sequence_diagram: str = "",
    state_diagram: str = "",
) -> DriftReport:
    """Compare the class diagram with the code in both directions.

    The sequence and state machine diagrams, when given, are checked by
    ``check_other_diagrams`` into ``diagram_items``.
    """
    model = parse_class_model(class_diagram or "")
    code = collect_code_classes(files)
    items: List[DriftItem] = []
    uml_names = {c.name for c in model.classes}

    for uml in model.classes:
        impl = code.get(uml.name)
        if impl is None:
            items.append(DriftItem(
                kind="class", direction="missing_in_code", class_name=uml.name,
                location="class diagram",
                detail=f"Class '{uml.name}' is modelled but not implemented.",
            ))
            continue

        if uml.is_enumeration:
            items += _compare_enum(uml.name, uml.enum_values, impl)
            continue

        for method in uml.methods:
            if method.name and method.name not in impl.methods and method.name not in impl.properties:
                items.append(DriftItem(
                    kind="method", direction="missing_in_code", class_name=uml.name,
                    member=method.name, location="class diagram",
                    detail=f"{uml.name}.{method.name}() is modelled but not in the code.",
                ))
        for attr in uml.attributes:
            known = set(impl.attributes) | set(impl.properties) | set(impl.methods)
            if attr.name and {attr.name, f"_{attr.name}"}.isdisjoint(known):
                items.append(DriftItem(
                    kind="attribute", direction="missing_in_code", class_name=uml.name,
                    member=attr.name, location="class diagram",
                    detail=f"{uml.name}.{attr.name} is modelled but not in the code.",
                ))

        uml_methods = {m.name for m in uml.methods}
        uml_attrs = {a.name for a in uml.attributes}
        for name, (line, _params) in impl.methods.items():
            if _public(name) and name not in uml_methods and name not in uml_attrs:
                items.append(DriftItem(
                    kind="method", direction="missing_in_uml", class_name=uml.name,
                    member=name, location=impl.where(line),
                    detail=f"{uml.name}.{name}() exists in the code but not in the diagram.",
                ))
        code_attrs = {**impl.attributes, **impl.properties}
        for name, line in code_attrs.items():
            if _public(name) and name not in uml_attrs and name not in uml_methods \
                    and name.lstrip("_") not in uml_attrs:
                items.append(DriftItem(
                    kind="attribute", direction="missing_in_uml", class_name=uml.name,
                    member=name, severity="info", location=impl.where(line),
                    detail="Attribute not in the conceptual diagram (implementation detail).",
                ))

    for name, impl in code.items():
        if name in uml_names:
            continue
        if impl.is_exception:
            items.append(DriftItem(
                kind="class", direction="missing_in_uml", class_name=name,
                severity="info", location=impl.where(),
                detail="Exception class: implementation detail, not modelled.",
            ))
        else:
            items.append(DriftItem(
                kind="class", direction="missing_in_uml", class_name=name,
                location=impl.where(),
                detail=f"Class '{name}' exists in the code but not in the diagram.",
            ))

    items.sort(key=lambda i: (i.severity != "drift", i.class_name, i.kind, i.member))
    return DriftReport(
        items=items,
        checked_classes=sorted(uml_names | set(code)),
        diagram_items=check_other_diagrams(
            sequence_diagram, state_diagram, uml_names, files, code
        ),
    )


# ---------------------------------------------------------------------------
# Sequence and state machine diagrams
# ---------------------------------------------------------------------------
_PARTICIPANT = re.compile(r"^\s*(participant|actor)\s+(\w+)(?:\s+as\s+(.+?))?\s*$")
# A call: A->>B, A->B, A-xB, A-)B (one dash); returns use two dashes.
_CALL_ARROW = re.compile(r"^\s*(\w+)\s*-(?:>>|>|x|\))\s*[+-]?\s*(\w+)\s*:\s*(.*)$")
_CALL_NAME = re.compile(r"^\s*(?:\w+\.)?([A-Za-z_]\w*)\s*\(")
_TRANSITION = re.compile(r"^\s*(\[\*\]|\w+)\s*-->\s*(\[\*\]|\w+)")
_STATE_DECL = re.compile(r"^\s*state\s+(?:\"[^\"]*\"\s+as\s+)?(\w+)")


def _norm(name: str) -> str:
    """``createGame``, ``create_game`` and ``CreateGame`` compare equal."""
    return name.replace("_", "").lower()


def _members(name: str, code: Dict[str, CodeClass], seen: Optional[Set[str]] = None) -> Set[str]:
    """Normalised method, property and attribute names, base classes included."""
    seen = seen if seen is not None else set()
    impl = code.get(name)
    if impl is None or name in seen:
        return set()
    seen.add(name)
    found = {_norm(n) for n in (*impl.methods, *impl.properties, *impl.attributes)}
    for base in impl.bases:
        found |= _members(base, code, seen)
    return found


def _code_words(files: Dict[str, str]) -> Set[str]:
    """Every name, attribute and short string in the code, normalised."""
    words: Set[str] = set()
    for path, source in files.items():
        if not path.endswith(".py"):
            continue
        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Name):
                words.add(_norm(node.id))
            elif isinstance(node, ast.Attribute):
                words.add(_norm(node.attr))
            elif isinstance(node, ast.Constant) and isinstance(node.value, str) \
                    and len(node.value) <= 40:
                words.add(_norm(node.value))
    return words


def _check_sequence(diagram: str, uml_names: Set[str], code: Dict[str, CodeClass]) -> List[DriftItem]:
    items: List[DriftItem] = []
    lines = (diagram or "").splitlines()
    names: Dict[str, str] = {}
    for line in lines:
        match = _PARTICIPANT.match(line)
        if not match:
            continue
        alias, label = match.group(2), (match.group(3) or match.group(2)).strip()
        names[alias] = label
        if match.group(1) == "participant" and label not in code and label not in uml_names:
            items.append(DriftItem(
                kind="participant", direction="missing_in_code", class_name=label,
                severity="info", location="sequence diagram",
                detail=f"'{label}' is no class in the code or the class diagram: "
                "a component, or a class that was renamed.",
            ))
    reported: Set[Tuple[str, str]] = set()
    for number, line in enumerate(lines, start=1):
        match = _CALL_ARROW.match(line)
        if not match:
            continue
        target = names.get(match.group(2), match.group(2))
        call = _CALL_NAME.match(match.group(3))
        if not call or target not in code:
            continue
        method = call.group(1)
        if method in code or (target, method) in reported:
            continue  # a constructor call, or already reported
        if _norm(method) not in _members(target, code):
            reported.add((target, method))
            items.append(DriftItem(
                kind="sequence_call", direction="missing_in_code", class_name=target,
                member=method, severity="warning", location=f"sequence diagram, line {number}",
                detail=f"The sequence diagram calls {target}.{method}(), "
                "which the code does not have.",
            ))
    return items


def _check_states(diagram: str, files: Dict[str, str], code: Dict[str, CodeClass]) -> List[DriftItem]:
    states: List[str] = []
    for line in (diagram or "").splitlines():
        if line.strip().startswith("%%"):
            continue
        found = _TRANSITION.match(line)
        names = found.groups() if found else ()
        declared = _STATE_DECL.match(line)
        if declared:
            # "state X {" only groups states; X itself is not a state.
            names = () if line.rstrip().endswith("{") else (declared.group(1),)
        for name in names:
            if name != "[*]" and name not in states:
                states.append(name)
    if not states:
        return []
    words = _code_words(files)
    enum_values = [
        (_norm(impl.name), {_norm(m) for m in impl.enum_members} |
         {_norm(v) for _l, v in impl.enum_members.values() if v})
        for impl in code.values() if impl.is_enum
    ]
    classes = {_norm(name) for name in code}
    items: List[DriftItem] = []
    for state in states:
        key = _norm(state)
        if key in words or any(key in values for _e, values in enum_values):
            continue
        # AlertPending: an enum value with the class name in front.
        if any(
            key.endswith(value) and (key[: -len(value)] in classes or enum.startswith(key[: -len(value)]))
            for enum, values in enum_values for value in values if value and len(value) < len(key)
        ):
            continue
        items.append(DriftItem(
            kind="state", direction="missing_in_code", class_name=state,
            severity="warning", location="state machine diagram",
            detail=f"State '{state}' is not in the code as an enum value, string or name. "
            "It may be implicit (e.g. a deleted row) or missing.",
        ))
    return items


def check_other_diagrams(
    sequence_diagram: str,
    state_diagram: str,
    uml_names: Set[str],
    files: Dict[str, str],
    code: Optional[Dict[str, CodeClass]] = None,
) -> List[DriftItem]:
    """Sequence and state machine diagram against the code, by name."""
    code = code if code is not None else collect_code_classes(files)
    return _check_sequence(sequence_diagram, uml_names, code) + _check_states(
        state_diagram, files, code
    )


def _compare_enum(name: str, uml_values: List[str], impl: CodeClass) -> List[DriftItem]:
    """Enum values match by member name or value, ignoring case."""
    items: List[DriftItem] = []
    members = {m: v for m, (_line, v) in impl.enum_members.items() if _public(m)}
    spellings = {m.lower() for m in members} | {v.lower() for v in members.values() if v}
    for value in uml_values:
        if value.lower() not in spellings:
            items.append(DriftItem(
                kind="enum_value", direction="missing_in_code", class_name=name,
                member=value, location="class diagram",
                detail=f"Enum value {name}.{value} is modelled but not in the code.",
            ))
    uml_lower = {v.lower() for v in uml_values}
    for member, value in members.items():
        if member.lower() not in uml_lower and (value or "").lower() not in uml_lower:
            items.append(DriftItem(
                kind="enum_value", direction="missing_in_uml", class_name=name,
                member=member, location=impl.where(impl.enum_members[member][0]),
                detail=f"Enum value {name}.{member} exists in the code but not in the diagram.",
            ))
    return items


# ---------------------------------------------------------------------------
# Repair: the diagram follows the code
# ---------------------------------------------------------------------------
def _header_name(line: str) -> Optional[str]:
    text = line.strip()
    if text.startswith("class ") and text.endswith("{"):
        return text[len("class "):-1].strip()
    return None


def _find_block(lines: List[str], name: str) -> Optional[Tuple[int, int]]:
    for start, line in enumerate(lines):
        if _header_name(line) == name:
            for end in range(start + 1, len(lines)):
                if lines[end].strip() == "}":
                    return start, end
    return None


def _ensure_block(lines: List[str], name: str) -> Tuple[int, int]:
    block = _find_block(lines, name)
    if block:
        return block
    indent = "  "
    for index, line in enumerate(lines):
        if line.strip() == f"class {name}":
            indent = line[: len(line) - len(line.lstrip())]
            lines[index:index + 1] = [f"{indent}class {name} {{", f"{indent}}}"]
            return index, index + 1
    first_relation = next(
        (i for i, text in enumerate(lines) if _parse_relation(text) and not _header_name(text)),
        len(lines),
    )
    lines[first_relation:first_relation] = [f"{indent}class {name} {{", f"{indent}}}"]
    return first_relation, first_relation + 1


def _member_indent(lines: List[str], start: int, end: int) -> str:
    for line in lines[start + 1:end]:
        if line.strip():
            return line[: len(line) - len(line.lstrip())]
    header = lines[start]
    return header[: len(header) - len(header.lstrip())] + "  "


def _add_member(lines: List[str], name: str, text: str) -> None:
    start, end = _ensure_block(lines, name)
    lines.insert(end, f"{_member_indent(lines, start, end)}{text}")


def _remove_member(lines: List[str], class_name: str, member: str) -> None:
    block = _find_block(lines, class_name)
    if not block:
        return
    start, end = block
    for index in range(start + 1, end):
        text = lines[index].strip()
        if text.startswith("<<"):
            continue
        parsed = _parse_member(text)
        bare = text.lstrip("+-#~").strip()
        if (parsed and parsed[1].name == member) or bare == member:
            del lines[index]
            return


def _remove_class(lines: List[str], name: str) -> None:
    block = _find_block(lines, name)
    if block:
        del lines[block[0]:block[1] + 1]
    kept = []
    for line in lines:
        relation = _parse_relation(line) if not _header_name(line) else None
        if line.strip() == f"class {name}":
            continue
        if relation and name in (relation.source, relation.target):
            continue
        kept.append(line)
    lines[:] = kept


def align_uml(class_diagram: str, report: DriftReport, files: Dict[str, str]) -> str:
    """Return the class diagram updated so that it matches the code.

    Only ``drift`` items are applied; ``info`` items (exceptions, internal
    attributes) stay out of the conceptual diagram on purpose.
    """
    code = collect_code_classes(files)
    lines = (class_diagram or "classDiagram").rstrip("\n").split("\n")

    for item in report.drift_items():
        impl = code.get(item.class_name)
        if item.direction == "missing_in_uml":
            if item.kind == "class" and impl is not None:
                _ensure_block(lines, item.class_name)
                if impl.is_enum:
                    _add_member(lines, item.class_name, "<<enumeration>>")
                    for member in impl.enum_members:
                        if _public(member):
                            _add_member(lines, item.class_name, member)
                    continue
                for attr in sorted({**impl.attributes, **impl.properties}):
                    if _public(attr):
                        _add_member(lines, item.class_name, f"+{attr}")
                for method, (_line, params) in impl.methods.items():
                    if _public(method):
                        _add_member(lines, item.class_name, f"+{method}({', '.join(params)})")
            elif item.kind == "method" and impl is not None:
                params = impl.methods.get(item.member, (0, []))[1]
                _add_member(lines, item.class_name, f"+{item.member}({', '.join(params)})")
            elif item.kind in ("attribute", "enum_value"):
                prefix = "+" if item.kind == "attribute" else ""
                _add_member(lines, item.class_name, f"{prefix}{item.member}")
        else:
            if item.kind == "class":
                _remove_class(lines, item.class_name)
            else:
                _remove_member(lines, item.class_name, item.member)

    return "\n".join(lines) + "\n"


def format_report(report: DriftReport, limit: int = 6) -> str:
    """Short, human readable summary for the review message."""
    drift = report.drift_items()
    info = report.info_items()
    if not drift:
        head = "No drift between the class diagram and the code."
    else:
        head = f"Drift detected: {len(drift)} difference(s) between class diagram and code."
    lines = [head]
    for item in drift[:limit]:
        where = "code only" if item.direction == "missing_in_uml" else "diagram only"
        member = f".{item.member}" if item.member else ""
        lines.append(f"- {item.kind} {item.class_name}{member} ({where}, {item.location})")
    if len(drift) > limit:
        lines.append(f"- ... and {len(drift) - limit} more")
    if info:
        lines.append(f"Info only: {len(info)} implementation detail(s), e.g. exception classes.")
    warnings = [i for i in report.diagram_items if i.severity == "warning"]
    if warnings:
        lines.append(
            f"Sequence and state machine diagrams: {len(warnings)} warning(s), "
            "not counted as drift:"
        )
        for item in warnings[:limit]:
            member = f".{item.member}()" if item.member else ""
            lines.append(f"- {item.kind} {item.class_name}{member} ({item.location})")
        if len(warnings) > limit:
            lines.append(f"- ... and {len(warnings) - limit} more")
    return "\n".join(lines)

