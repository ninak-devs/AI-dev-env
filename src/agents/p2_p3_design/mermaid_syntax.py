"""Deterministic Mermaid syntax checks for the seven design views.

The design prompts ask for valid Mermaid, but the model does not always
deliver it, and a single bad line stops Mermaid from drawing the whole
diagram ("Syntax error in text"). The LLM audit reads the diagrams as text and
does not notice. These checks catch the mistakes the model actually made, and
a few close relatives, line by line. They are not a full Mermaid parser: a
diagram without findings can still fail to draw.

Each finding names the diagram, the line number and the fix, so that it can go
straight into the P3 refinement feedback.
"""

from __future__ import annotations

import re
from typing import List

#: Blocks that a sequence diagram closes with ``end``.
_SEQUENCE_BLOCKS = {"loop", "alt", "opt", "par", "critical", "break", "rect", "box"}

#: Class diagram relations (inheritance, realization) that flowcharts reject.
_CLASS_ARROW = re.compile(r"<\|--|<\|\.\.|--\|>|\.\.\|>")

#: ``A --> end`` or ``end[...]``: a node called ``end`` closes a subgraph in a
#: flowchart instead of naming a node.
_END_NODE = re.compile(r"(-->|---|-\.->|==>)\s*(\|[^|]*\|\s*)?end\s*$|^\s*end\s*[\[\(\{>]")

_NOTE = re.compile(r"^\s*note\s+(over|left of|right of)\s+([^:]+):", re.IGNORECASE)


def _body_lines(body: str) -> List[tuple]:
    """(line number, stripped text) for every line that is not a comment."""
    result = []
    for number, line in enumerate(body.splitlines(), start=1):
        text = line.strip()
        if text and not text.startswith("%%"):
            result.append((number, text))
    return result


def _check_sequence(label: str, lines: List[tuple]) -> List[str]:
    issues: List[str] = []
    depth = 0
    for number, text in lines[1:]:
        note = _NOTE.match(text)
        if note:
            kind, who = note.group(1).lower(), [p for p in note.group(2).split(",") if p.strip()]
            if kind == "over" and len(who) > 2:
                issues.append(
                    f"{label} line {number}: a note spans at most two participants "
                    f"('{text.split(':')[0]}'); Mermaid cannot draw the diagram. "
                    "Name the first and the last participant only."
                )
            elif kind != "over" and len(who) > 1:
                issues.append(
                    f"{label} line {number}: 'Note {kind}' takes one participant "
                    f"('{text.split(':')[0]}'); Mermaid cannot draw the diagram."
                )
            continue
        first = text.split()[0].lower()
        if first in _SEQUENCE_BLOCKS:
            depth += 1
        elif first == "end":
            depth -= 1
            if depth < 0:
                issues.append(f"{label} line {number}: 'end' without an open block; "
                              "Mermaid cannot draw the diagram.")
                depth = 0
    if depth > 0:
        issues.append(f"{label}: {depth} block(s) (loop, alt, opt, par, ...) are not "
                      "closed with 'end'; Mermaid cannot draw the diagram.")
    return issues


def _check_flowchart(label: str, lines: List[tuple]) -> List[str]:
    issues: List[str] = []
    depth = 0
    for number, text in lines[1:]:
        if _CLASS_ARROW.search(text):
            issues.append(
                f"{label} line {number}: '{_CLASS_ARROW.search(text).group(0)}' is class "
                "diagram notation and is not valid in a flowchart; Mermaid cannot draw the "
                "diagram. Use a labelled arrow such as -.->|\"<<implement>>\"| instead."
            )
        first = text.split()[0]
        if first == "subgraph":
            depth += 1
        elif text == "end":
            depth -= 1
            if depth < 0:
                issues.append(f"{label} line {number}: 'end' without an open subgraph; "
                              "Mermaid cannot draw the diagram.")
                depth = 0
        elif _END_NODE.search(text):
            issues.append(
                f"{label} line {number}: a node called 'end' closes a subgraph instead; "
                "Mermaid cannot draw the diagram. Rename the node (for example End)."
            )
    if depth > 0:
        issues.append(f"{label}: {depth} subgraph(s) are not closed with 'end'; "
                      "Mermaid cannot draw the diagram.")
    return issues


def _check_braces(label: str, lines: List[tuple]) -> List[str]:
    """Class and state diagrams: every ``{`` block must be closed."""
    issues: List[str] = []
    depth = 0
    for number, text in lines[1:]:
        # Braces inside notes and quoted labels are text, not blocks.
        if text.lower().startswith("note"):
            continue
        code = re.sub(r'"[^"]*"', "", text)
        depth += code.count("{") - code.count("}")
        if depth < 0:
            issues.append(f"{label} line {number}: '}}' without an open block; "
                          "Mermaid cannot draw the diagram.")
            depth = 0
    if depth > 0:
        issues.append(f"{label}: {depth} block(s) opened with '{{' are not closed; "
                      "Mermaid cannot draw the diagram.")
    return issues


def mermaid_syntax_issues(label: str, body: str) -> List[str]:
    """Syntax findings for one diagram; empty when none of the checks fires."""
    lines = _body_lines(body or "")
    if not lines:
        return []
    kind = lines[0][1].split()[0]
    if kind == "sequenceDiagram":
        return _check_sequence(label, lines)
    if kind in ("flowchart", "graph"):
        return _check_flowchart(label, lines)
    if kind in ("classDiagram", "stateDiagram", "stateDiagram-v2"):
        return _check_braces(label, lines)
    return []
