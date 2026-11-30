"""Parse a Mermaid classDiagram string into a structured ClassModel.

This is the heart of UML-driven code generation (P4). The design phase stores
the class diagram as Mermaid *text*; P4 must generate from the *model*, not
from prose. We therefore parse the diagram into classes, attributes, methods,
enumerations and associations, and everything downstream generates from that.

The parser is deliberately tolerant: Mermaid class diagrams written by an LLM
vary in whitespace, ordering and optional annotations. It never raises on a
malformed line - it skips what it cannot understand so the agent can still
validate the result against the original text.
"""

from __future__ import annotations

import re
from typing import List, Optional, Tuple

from src.core.state import (
    ClassModel,
    UMLClass,
    UMLClassAttribute,
    UMLClassMethod,
    UMLRelation,
)

# Mermaid type hints that are not valid Python - map to Python-friendly ones.
_PRIMITIVE_MAP = {
    "String": "str",
    "string": "str",
    "str": "str",
    "int": "int",
    "Integer": "int",
    "long": "int",
    "float": "float",
    "double": "float",
    "bool": "bool",
    "boolean": "bool",
    "Boolean": "bool",
    "void": "None",
    "DateTime": "datetime",
    "Date": "date",
    "datetime": "datetime",
    "date": "date",
    "Decimal": "Decimal",
    "Any": "Any",
    "object": "Any",
}


def _python_type(raw: str) -> str:
    """Translate a UML attribute/return type into a Python type hint."""
    raw = (raw or "").strip()
    if not raw:
        return "Any"
    if raw.startswith("List~") and raw.endswith("~"):
        return "list[" + _python_type(raw[len("List~"):-1]) + "]"
    if raw.startswith("List<") and raw.endswith(">"):
        return "list[" + _python_type(raw[len("List<"):-1]) + "]"
    if raw.startswith("Optional~") and raw.endswith("~"):
        return _python_type(raw[len("Optional~"):-1]) + " | None"
    if raw.startswith("Dict~") and raw.endswith("~"):
        parts = raw[len("Dict~"):-1].split(",")
        if len(parts) == 2:
            return "dict[" + _python_type(parts[0]) + ", " + _python_type(parts[1]) + "]"
    if raw.startswith("Set~") and raw.endswith("~"):
        return "set[" + _python_type(raw[len("Set~"):-1]) + "]"
    return _PRIMITIVE_MAP.get(raw, raw)


def _split_params(raw: str) -> List[str]:
    """Split a parameter list like ``title, priority, tags`` into names."""
    raw = (raw or "").strip()
    if not raw:
        return []
    names: List[str] = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        name = re.split(r"[\s:]", part, maxsplit=1)[0].strip()
        name = name.split("=")[0].strip()
        if name and name != "self":
            names.append(name)
    return names


def _parse_member(line: str) -> Optional[Tuple[str, object]]:
    """Parse one member line into an attribute or a method."""
    text = line.strip()
    if not text:
        return None
    visibility = "+"
    if text and text[0] in "+-#~":
        visibility = text[0]
        text = text[1:].strip()
    if not text:
        return None

    if "(" in text and ")" in text:
        m = re.match(r"^(.*?)\(([^)]*)\)\s*(.*)$", text)
        if not m:
            return None
        head, params_raw, tail = m.group(1).strip(), m.group(2), m.group(3).strip()
        head_parts = head.split()
        if len(head_parts) >= 2:
            name = head_parts[-1]
            ret_from_head = head_parts[0]
        else:
            name = head_parts[0] if head_parts else ""
            ret_from_head = ""
        if tail:
            return_type = _python_type(tail)
        elif ret_from_head and not ret_from_head[0].isdigit():
            return_type = _python_type(ret_from_head)
        else:
            return_type = "None"
        method = UMLClassMethod(
            name=name,
            parameters=_split_params(params_raw),
            return_type=return_type,
            visibility=visibility,
        )
        return ("method", method)

    parts = text.split()
    if len(parts) >= 2:
        attr_type = _python_type(parts[0])
        name = parts[-1]
    else:
        attr_type = "Any"
        name = parts[0]
    name = name.split("=")[0].strip()
    attr = UMLClassAttribute(name=name, type=attr_type, visibility=visibility)
    return ("attribute", attr)


#: Arrow tokens recognised in an association line, longest first.
_ARROWS = [
    "<|--",
    "--|>",
    "*--",
    "--*",
    "..>",
    "<..",
    "-->",
    "<--",
    "o--",
    "--o",
    "--",
    "..",
]


def _parse_relation(line: str) -> Optional[UMLRelation]:
    """Parse an association/dependency line.

    Example: ``Task "1" --> "0..*" Tag : labelled with``.

    Implemented with plain string operations rather than one large regex so the
    escaping stays readable and robust against LLM formatting variation.
    """
    text = line.strip()
    if not text:
        return None
    if ":" in text:
        left, label = text.split(":", 1)
        label = label.strip().strip('"')
    else:
        left, label = text, ""
    left = left.strip()

    arrow = None
    for candidate in _ARROWS:
        if candidate in left:
            arrow = candidate
            break
    if arrow is None:
        return None

    src_part, tgt_part = left.split(arrow, 1)
    source = _leading_identifier(src_part)
    target = _leading_identifier(tgt_part)
    if not source or not target:
        return None

    left_mult = _multiplicity(src_part)
    right_mult = _multiplicity(tgt_part)

    return UMLRelation(
        source=source,
        target=target,
        label=label,
        left_multiplicity=left_mult,
        right_multiplicity=right_mult,
    )


def _leading_identifier(fragment: str) -> Optional[str]:
    """Return the first bare identifier in a fragment, skipping multiplicities."""
    fragment = fragment.strip().strip('"')
    m = re.search(r"[A-Za-z_]\w*", fragment)
    return m.group(0) if m else None


def _multiplicity(fragment: str) -> str:
    """Extract a quoted multiplicity like ``"0..*"`` from a relation fragment."""
    m = re.search(r'"([^"]*)"', fragment)
    return m.group(1) if m else ""


def parse_class_model(class_diagram: str) -> ClassModel:
    """Turn a Mermaid class-diagram string into a :class:`ClassModel`."""
    model = ClassModel()
    if not (class_diagram or "").strip():
        return model

    bodies: dict = {}
    current: Optional[str] = None
    declared: List[str] = []

    for raw in class_diagram.splitlines():
        line = raw.strip()
        if not line or line.startswith("classDiagram") or line.startswith("%%"):
            continue

        if line.startswith("class ") and line.endswith("{"):
            current = line[len("class "):-1].strip()
            bodies[current] = []
            if current not in declared:
                declared.append(current)
            continue
        if line == "}" and current is not None:
            current = None
            continue
        if current is not None:
            bodies[current].append(line)
            continue

        if line.startswith("class "):
            name = line[len("class "):].strip().rstrip("{}").strip()
            if name and name not in declared:
                declared.append(name)
                bodies.setdefault(name, [])
            continue
        relation = _parse_relation(line)
        if relation is not None:
            model.relations.append(relation)

    for name in declared:
        member_lines = bodies.get(name, [])
        is_enum = any("<<enumeration>>" in ml for ml in member_lines)
        if is_enum:
            values = [
                ml.strip().lstrip("+-#~").strip()
                for ml in member_lines
                if ml.strip() and not ml.strip().startswith("<<")
            ]
            model.classes.append(
                UMLClass(name=name, is_enumeration=True, enum_values=values)
            )
            continue

        uml_class = UMLClass(name=name)
        for ml in member_lines:
            if not ml.strip() or ml.strip().startswith("<<"):
                continue
            parsed = _parse_member(ml)
            if parsed is None:
                continue
            kind, obj = parsed
            if kind == "method":
                uml_class.methods.append(obj)
            else:
                uml_class.attributes.append(obj)
        model.classes.append(uml_class)

    return model


def python_imports_for(model: ClassModel) -> List[str]:
    """Suggest stdlib imports needed to satisfy the type hints in the model."""
    hints = " ".join(
        [a.type for c in model.classes for a in c.attributes]
        + [m.return_type for c in model.classes for m in c.methods]
    )
    needed = set()
    if "datetime" in hints or "date" in hints:
        needed.add("from datetime import datetime, date")
    if "Decimal" in hints:
        needed.add("from decimal import Decimal")
    return sorted(needed)
