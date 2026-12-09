"""Traceability tab: from a requirement to the design, the code and the tests, and back.

Sources, in this order: the current pipeline run, or else the artefacts in the
session (a showcase loaded in the sidebar, or the phase tabs). For a loaded
showcase without code in the session, ``p4_code/`` and ``p5_tests/`` are read
from its folder.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional, Tuple

import streamlit as st

from src.core.state import RequirementsDocument, UMLDiagrams
from src.core.trace import code_symbols, requirements, requirements_for, trace

SHOWCASE_DIR = Path("showcases")
_KIND = {"user": "User requirement", "system": "System requirement", "non-functional": "Non-functional requirement"}

Sources = Tuple[str, Optional[RequirementsDocument], Optional[UMLDiagrams], Dict[str, str], Dict[str, str]]


def _read_folder(base: Path) -> Dict[str, str]:
    if not base.is_dir():
        return {}
    return {
        p.relative_to(base).as_posix(): p.read_text(encoding="utf-8", errors="replace")
        for p in sorted(base.rglob("*"))
        if p.is_file() and p.suffix in {".py", ".md", ".txt", ".toml", ".cfg", ".ini"}
        and "__pycache__" not in p.parts
    }


def _pipeline_sources() -> Optional[Sources]:
    thread = st.session_state.get("pl_thread_id")
    if not thread:
        return None
    from src.ui.pipeline_view import get_orchestrator  # the cached orchestrator

    try:
        state = get_orchestrator().get_state(thread)
    except Exception:  # noqa: BLE001 - a broken run must not break this tab
        return None
    if not state.requirements.system_requirements:
        return None
    return (f"pipeline run `{state.project_name}`", state.requirements, state.design,
            dict(state.code.files), dict(state.tests.test_files))


def _session_sources() -> Optional[Sources]:
    doc = st.session_state.get("req_doc")
    if doc is None:
        return None
    design = st.session_state.get("design")
    code = st.session_state.get("code")
    tests = st.session_state.get("tests")
    files = dict(code.files) if code is not None else {}
    test_files = dict(tests.test_files) if tests is not None else {}
    name = st.session_state.get("project_name") or ""
    folder = SHOWCASE_DIR / name if name else None
    if folder is not None and not files:
        files = _read_folder(folder / "p4_code")
    if folder is not None and not test_files:
        test_files = {f"tests/{k}": v for k, v in _read_folder(folder / "p5_tests" / "tests").items()}
    label = f"showcase `{name}`" if name else "the phase tabs"
    return label, doc, design, files, test_files


def render_trace_tab() -> None:
    st.header("Traceability")
    st.caption(
        "Follow a requirement into the design, the code and the tests, or go back "
        "from a class or method to its requirements. Requirement ids are found "
        "where an artefact cites them. The generated code does not cite ids, so "
        "the step to the code uses the class and method names the requirement "
        "mentions: a heuristic, not a guarantee."
    )
    options = [s for s in (_pipeline_sources(), _session_sources()) if s is not None]
    if not options:
        st.info("Load a showcase in the sidebar, or run the pipeline up to P1 at least.")
        return
    if len(options) > 1:
        labels = [o[0] for o in options]
        chosen = st.radio("Source", labels, horizontal=True, key="trace_source")
        source = options[labels.index(chosen)]
    else:
        source = options[0]
        st.caption(f"Source: {source[0]}")
    _, doc, design, code_files, test_files = source

    forward, back = st.tabs(["Requirement → design → code → tests", "Code → requirements"])
    with forward:
        _render_forward(doc, design, code_files, test_files)
    with back:
        _render_back(doc, code_files)


def _render_forward(doc, design, code_files, test_files) -> None:
    items = requirements(doc)
    if not items:
        st.info("No requirements yet.")
        return
    labels = {r.id: f"{r.id} - {r.title}" for r in items}
    rid = st.selectbox("Requirement", list(labels), format_func=labels.get, key="trace_req")
    t = trace(rid, doc, design, code_files, test_files)
    if t is None:
        return

    st.subheader("Requirement")
    st.markdown(f"**{rid} {t.requirement.title}** ({_KIND[t.requirement.kind]})")
    st.write(t.requirement.detail or t.requirement.text)
    if t.requirement.criteria:
        st.markdown("Acceptance criteria:\n" + "\n".join(f"- {c}" for c in t.requirement.criteria))
    if t.related:
        heading = "Refines" if t.requirement.kind == "system" else "Refined by"
        st.markdown(f"{heading}: " + ", ".join(f"**{r.id}** {r.title}" for r in t.related))

    st.subheader("Design")
    if design is None:
        st.caption("No design yet.")
    else:
        if t.decisions:
            st.markdown("Architectural decisions that cite it: "
                        + ", ".join(f"**{ad}** {title}" for ad, title in t.decisions))
        if t.diagram_lines:
            st.markdown("Diagram lines that cite it:")
            st.code("\n".join(f"[{d}] {line}" for d, line in t.diagram_lines), language=None)
        if t.elements:
            st.markdown("Class diagram elements the requirement names: "
                        + ", ".join(f"`{e}`" for e in t.elements))
        if not (t.decisions or t.diagram_lines or t.elements):
            st.caption("No design element cites or is named by this requirement.")

    st.subheader("Code")
    if not code_files:
        st.caption("No code yet.")
    else:
        for symbol in t.code:
            lines = code_files[symbol.file].splitlines()[symbol.line - 1:symbol.end_line]
            if len(lines) > 30:
                lines = lines[:30] + ["    ..."]
            with st.expander(f"{symbol.name}  -  {symbol.file}:{symbol.line}"):
                st.code("\n".join(lines), language="python")
        for path, number, line in t.code_lines:
            st.markdown(f"`{path}:{number}` cites it: `{line}`")
        if not (t.code or t.code_lines):
            st.caption("No class or method the requirement names was found in the code.")

    st.subheader("Tests")
    if not test_files:
        st.caption("No tests yet.")
    elif t.tests:
        st.caption("First the tests that cite the requirement or are named after it, "
                   "then the tests that call a method it names.")
        st.code("\n".join(t.tests), language=None)
    else:
        st.caption("No test cites this requirement, is named after it or calls a method it names.")


def _render_back(doc, code_files) -> None:
    symbols = code_symbols(code_files)
    if not symbols:
        st.info("No code yet.")
        return
    name = st.selectbox("Class or method", sorted(symbols), key="trace_symbol")
    symbol = symbols[name]
    st.caption(f"Defined in `{symbol.file}:{symbol.line}`")
    found = requirements_for(name, doc)
    if found:
        st.markdown("\n".join(f"- **{r.id}** {r.title}" for r in found))
    else:
        st.caption("No requirement names this class or method.")
