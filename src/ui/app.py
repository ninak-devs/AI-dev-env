"""Streamlit wizard for the left wing: P1 -> P2 -> P3, human-in-the-loop.

Run with:  streamlit run src/ui/app.py
"""
from __future__ import annotations

import hashlib
from html import escape
from pathlib import Path

import streamlit as st
from src.ui.components.diagram import TAB_OPEN_KEY, show_mermaid

from src.agents.p1_requirements.agent import RequirementsAgent
from src.agents.p2_p3_design.agent import DesignAgent
from src.agents.p2_p3_design.exporter import export_left_wing_artefacts
from src.agents.p4_codegen.agent import CodeGenerationAgent
from src.agents.p4_codegen.exporter import export_right_wing_artefacts
from src.agents.p4_codegen.uml_parser import parse_class_model
from src.agents.p5_testing.agent import TestingAgent
from src.agents.p5_testing.sandbox import SandboxRunner
from src.agents.p6_deployment.agent import DeploymentAgent
from src.core.llm import LLMClient, LLMError
from src.core.state import RequirementsDocument, UMLDiagrams
from src.ui.pipeline_view import render_pipeline_tabs
from src.ui.trace_view import render_trace_tab

SHOWCASE_DIR = Path("showcases")
DIAGRAM_HEIGHT = "420px"


def list_showcases() -> list[str]:
    if not SHOWCASE_DIR.is_dir():
        return []
    return sorted(
        p.name
        for p in SHOWCASE_DIR.iterdir()
        if p.is_dir() and (p / "p1_requirements" / "requirements.json").is_file()
    )


def load_showcase(name: str):
    """Load the newest requirements and design of a showcase.

    After a closed change request, ``p7_maintenance/`` holds the maintained
    versions that match the code on disk; the P1-P3 folders keep the
    originals. Loading the originals started P4 from an outdated design.
    """
    base = SHOWCASE_DIR / name
    maintained = base / "p7_maintenance" / "p1_requirements" / "requirements.json"
    req_path = maintained if maintained.is_file() else base / "p1_requirements" / "requirements.json"
    req = RequirementsDocument.model_validate_json(req_path.read_text(encoding="utf-8"))

    design = None
    for candidate in ("p7_maintenance", "p3_refined", "p2_design"):
        path = base / candidate / "design.json"
        if path.is_file():
            design = UMLDiagrams.model_validate_json(path.read_text(encoding="utf-8"))
            break
    return req, design


def get_llm() -> LLMClient:
    return LLMClient(use_cache=st.session_state.use_cache)


def requirements_fingerprint(doc: RequirementsDocument | None) -> str:
    """Identity of the requirements' content; approval is not content."""
    if doc is None:
        return ""
    payload = doc.model_dump_json(exclude={"is_approved"})
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _set_req_doc(doc: RequirementsDocument | None) -> None:
    """Replace the requirements and give the edit form fresh widgets.

    Streamlit keeps a widget's value under its key, so without a new key an
    edit box would keep showing the text of the previous document.
    """
    st.session_state.req_doc = doc
    st.session_state.req_rev = st.session_state.get("req_rev", 0) + 1


def _set_design(design: UMLDiagrams | None) -> None:
    """Store a design together with the requirements it was derived from."""
    st.session_state.design = design
    st.session_state.design_req_fp = (
        requirements_fingerprint(st.session_state.get("req_doc")) if design else ""
    )


def design_is_outdated() -> bool:
    """True when the requirements changed after the current design was made."""
    design, doc = st.session_state.get("design"), st.session_state.get("req_doc")
    known = st.session_state.get("design_req_fp", "")
    if design is None or doc is None or not known:
        return False  # no design, or its origin is unknown: nothing to compare
    return known != requirements_fingerprint(doc)


def _lines(text: str) -> list[str]:
    return [line.strip() for line in (text or "").splitlines() if line.strip()]


def _requirements_editor(doc: RequirementsDocument) -> None:
    """Edit every requirement field; saving a change withdraws approval."""
    rev = st.session_state.get("req_rev", 0)
    with st.form(f"req_edit_{rev}"):
        st.markdown("#### User requirements")
        urs = st.text_area(
            "One per line", value="\n".join(doc.user_requirements),
            key=f"req_{rev}_urs", height=110,
        )
        st.markdown("#### System requirements")
        edited = {}
        for sr in doc.system_requirements:
            with st.expander(f"{sr.id} - {sr.title} ({sr.user_requirement_ref})"):
                edited[sr.id] = (
                    st.text_input("Title", value=sr.title, key=f"req_{rev}_t_{sr.id}"),
                    st.text_area("Specification", value=sr.specification,
                                 key=f"req_{rev}_s_{sr.id}", height=90),
                    st.text_area("Acceptance criteria, one per line",
                                 value="\n".join(sr.acceptance_criteria),
                                 key=f"req_{rev}_a_{sr.id}", height=90),
                )
        st.markdown("#### Non-functional requirements")
        nfrs = {
            nfr.id: st.text_input(f"{nfr.id} [{nfr.category}]", value=nfr.constraint,
                                  key=f"req_{rev}_n_{nfr.id}")
            for nfr in doc.non_functional_requirements
        }
        if not doc.non_functional_requirements:
            st.info("None yet.")
        saved = st.form_submit_button("Save edits")

    if not saved:
        return
    empty = [rid for rid, (title, spec, _) in edited.items() if not title.strip() or not spec.strip()]
    if empty:
        st.error("Title and specification must not be empty: " + ", ".join(empty))
        return
    new = doc.model_copy(deep=True)
    new.user_requirements = _lines(urs)
    for sr in new.system_requirements:
        title, spec, criteria = edited[sr.id]
        sr.title, sr.specification = title.strip(), spec.strip()
        sr.acceptance_criteria = _lines(criteria)
    for nfr in new.non_functional_requirements:
        nfr.constraint = nfrs[nfr.id].strip() or nfr.constraint
    if requirements_fingerprint(new) == requirements_fingerprint(doc):
        st.info("Nothing changed.")
        return
    was_approved = doc.is_approved
    new.is_approved = False
    _set_req_doc(new)
    st.session_state.req_flash = (
        "Edits saved. The requirements were approved before, so the approval was "
        "withdrawn: review and approve them again." if was_approved else "Edits saved."
    )
    st.rerun()


def render_requirements(doc: RequirementsDocument, editable: bool = False) -> None:
    """Show the structured requirements; in the Requirements tab, edit every field."""
    st.caption(f"Raw prompt: {doc.raw_prompt}")

    open_questions = doc.unanswered_questions()
    if open_questions:
        st.warning(f"{len(open_questions)} clarification question(s) still open.")

    answered = [q for q in doc.clarification_questions if q not in open_questions]
    if answered:
        st.markdown(f"#### Clarifying questions ({len(answered)} asked and answered)")
        for q in answered:
            st.markdown(f"- **{q.id} | {q.category}:** {q.question}")
        with st.expander("Answers given"):
            for q in answered:
                st.markdown(f"- **{q.id}:** {q.answer}")

    if editable:
        _requirements_editor(doc)
        return

    st.markdown("#### User requirements")
    if not doc.user_requirements:
        st.info("None yet.")
    for item in doc.user_requirements:
        st.markdown(f"- {item}")

    st.markdown("#### System requirements")
    for sr in doc.system_requirements:
        with st.expander(f"{sr.id} - {sr.title} ({sr.user_requirement_ref})"):
            st.write(sr.specification)
            if sr.acceptance_criteria:
                st.markdown("**Acceptance criteria**")
                for criterion in sr.acceptance_criteria:
                    st.markdown(f"- {criterion}")

    st.markdown("#### Non-functional requirements")
    if not doc.non_functional_requirements:
        st.info("None yet.")
    for nfr in doc.non_functional_requirements:
        st.markdown(f"- **{nfr.id}** [{nfr.category}] {nfr.constraint}")


def _class_diagram_dot(source: str) -> str:
    """Graphviz version of the class diagram, built from the P4 parser's ClassModel.

    Simplified on purpose: every relation is drawn as a plain arrow
    (inheritance, composition and dependency look the same) and stereotypes
    such as <<interface>> are not shown. The Mermaid view stays the reference.
    """
    model = parse_class_model(source)
    if not model.classes:
        return ""
    node_ids = {cls.name: f"class_{index}" for index, cls in enumerate(model.classes)}
    lines = ["digraph UML {", "graph [rankdir=TB];", "node [shape=plain];"]
    for cls in model.classes:
        members = [
            f"{attribute.visibility}{attribute.name}: {attribute.type}"
            for attribute in cls.attributes
        ] + [
            f"{method.visibility}{method.name}({', '.join(method.parameters)})"
            for method in cls.methods
        ] + cls.enum_values
        body = '<BR ALIGN="LEFT"/>'.join(escape(member) for member in members)
        if body:
            body = f'<TR><TD ALIGN="LEFT">{body}<BR ALIGN="LEFT"/></TD></TR>'
        lines.append(
            f'{node_ids[cls.name]} [label=<<TABLE BORDER="1" CELLBORDER="1" '
            f'CELLSPACING="0" CELLPADDING="5"><TR><TD BGCOLOR="#edf6ed">'
            f"<B>{escape(cls.name)}</B></TD></TR>{body}</TABLE>>];"
        )
    for relation in model.relations:
        if relation.source in node_ids and relation.target in node_ids:
            lines.append(
                f"{node_ids[relation.source]} -> {node_ids[relation.target]} "
                f'[label=<{escape(relation.label or " ")}>, '
                f'taillabel=<{escape(relation.left_multiplicity or " ")}>, '
                f'headlabel=<{escape(relation.right_multiplicity or " ")}>];'
            )
    return "\n".join([*lines, "}"])


def render_design(design: UMLDiagrams, *, view: str = "pipeline") -> None:
    """Show the architectural decisions and one selected diagram.

    ``view`` keeps the widget keys apart where several tabs show the design.
    """
    st.markdown("### Architecture decisions")
    if not design.architectural_decisions:
        st.info("None documented.")
    for ad in design.architectural_decisions:
        with st.expander(f"{ad.id} - {ad.title}"):
            st.markdown(f"**Decision.** {ad.decision}")
            st.markdown(f"**Rationale.** {ad.rationale}")

    st.markdown("### Diagrams")
    missing = [UMLDiagrams.DIAGRAM_FIELDS[n] for n in design.missing_diagrams()]
    if missing:
        st.error("Missing: " + ", ".join(missing))

    fields = list(UMLDiagrams.DIAGRAM_FIELDS)
    field = st.selectbox(
        "Diagram",
        fields,
        index=fields.index("class_diagram"),
        format_func=UMLDiagrams.DIAGRAM_FIELDS.__getitem__,
        key=f"diagram_{view}",
    )
    body = (getattr(design, field) or "").strip()
    if not body:
        st.warning("_(diagram missing)_")
        return
    dot = _class_diagram_dot(body) if field == "class_diagram" else ""
    simplified = bool(dot) and st.toggle(
        "Simplified view (Graphviz)",
        key=f"graphviz_{view}",
        help="Easier to read, but all relations look alike and stereotypes are hidden.",
    )
    # Rendered directly, not inside an expander: the Mermaid component does
    # not draw while its container is collapsed.
    try:
        if simplified:
            st.graphviz_chart(dot)
        else:
            show_mermaid(body, height=DIAGRAM_HEIGHT, key=f"m_{view}_{field}")
    except Exception as exc:
        st.error(f"Could not render this diagram: {exc}")
    with st.expander("Show Mermaid source"):
        st.code(body, language="mermaid")


def render_design_qa(
    design: UMLDiagrams,
    req_doc: RequirementsDocument | None,
    key: str,
    on_alternative=None,
) -> None:
    """P2 discussion: ask why a choice was made or for an alternative.

    Answering never changes the design. When ``on_alternative`` is given, a
    proposed alternative can be handed to it (the caller routes it through the
    normal P3 refinement and review gate); otherwise it is only shown.
    """
    history_key = f"{key}_qa_history"
    history = st.session_state.setdefault(history_key, [])

    st.markdown("### Ask about the design")
    st.caption(
        "Ask why a choice was made, what an element means, or for an alternative. "
        "Asking never changes the design."
    )
    for index, turn in enumerate(history):
        answer = turn["answer"]
        with st.chat_message("user"):
            st.markdown(turn["question"])
        with st.chat_message("assistant"):
            st.markdown(answer.answer)
            refs = [
                *(f"`{r}`" for r in answer.related_requirements),
                *(f"`{d}`" for d in answer.related_decisions),
            ]
            if refs:
                st.caption("Based on: " + ", ".join(refs))
            if answer.referenced_elements:
                st.caption("Elements: " + "; ".join(answer.referenced_elements))
            if answer.alternative:
                st.markdown(f"**Alternative.** {answer.alternative}")
                if answer.alternative_tradeoffs:
                    st.markdown(f"**Trade-offs.** {answer.alternative_tradeoffs}")
                if on_alternative is not None and st.button(
                    "Use as change request", key=f"{key}_qa_apply_{index}"
                ):
                    on_alternative(answer.alternative)

    with st.form(f"{key}_qa_form", clear_on_submit=True):
        question = st.text_input(
            "Question",
            key=f"{key}_qa_question",
            placeholder="e.g. Why is Booking a separate class from Room? "
            "What would change without a database?",
        )
        ask_col, clear_col = st.columns([1, 1])
        ask = ask_col.form_submit_button("Ask", type="primary")
        clear = clear_col.form_submit_button("Clear discussion")

    if clear:
        st.session_state[history_key] = []
        st.rerun()
    if ask:
        if not question.strip():
            st.warning("Type a question first.")
            return
        past = [(t["question"], t["answer"].answer) for t in history]
        try:
            with st.spinner("Looking at the diagrams..."):
                answer = DesignAgent(get_llm()).explain_design(design, req_doc, question, past)
        except (LLMError, ValueError) as exc:
            st.error(f"Could not answer: {exc}")
            return
        history.append({"question": question.strip(), "answer": answer})
        st.rerun()


def render_audit(audit) -> None:
    """Show the consistency report, distinguishing issues from suggestions."""
    st.markdown("### Consistency audit")
    if audit is None:
        st.info("No audit recorded yet. Run the consistency checks below.")
        return

    if audit.is_consistent:
        st.success("Consistent - no issues recorded.")
    else:
        st.error(f"Inconsistent - {len(audit.issues_found)} issue(s) found.")

    for issue in audit.issues_found:
        st.markdown(f"- :red[!] {issue}")
    for suggestion in audit.improvement_suggestions:
        st.markdown(f"- :blue[>] {suggestion}")

    if audit.checks_performed:
        with st.expander("Checks performed"):
            for check in audit.checks_performed:
                st.markdown(f"- {check}")


def render_sidebar(showcases) -> None:
    """Project picker, cache toggle, and where to go next."""
    st.sidebar.title("Project Workspace")
    st.sidebar.caption("Requirements, design, code, tests, deployment and maintenance")

    st.sidebar.checkbox(
        "Use LLM Cache (.llm_cache/)",
        value=True,
        key="use_cache",
        help="ON reuses cached responses and costs nothing. OFF makes live LLM calls.",
    )

    st.sidebar.markdown("---")
    st.sidebar.subheader("Load a showcase")
    choice = st.sidebar.selectbox(
        "Existing project",
        options=["- new project -", *showcases],
        key="showcase_pick",
    )
    if st.sidebar.button("Load", width="stretch") and choice != "- new project -":
        st.session_state.pending_load = choice
        st.rerun()
    loaded = st.session_state.get("loaded_showcase")
    if loaded:
        st.sidebar.success(
            f"Loaded **{loaded['name']}**: {loaded['requirements']} system requirements, "
            f"{loaded['diagrams']} diagrams{loaded['code']}."
        )
        if st.session_state.get("pl_thread_id"):
            st.sidebar.caption(
                "A pipeline run is still open. To run this project, press "
                "*Start a new pipeline run* in the **Start** tab."
            )

    st.sidebar.markdown("---")
    st.sidebar.caption(
        "After loading, open the **Start** tab: *Start from showcase at P4* runs code, "
        "tests and deployment; *Start drift check (P7)* opens drift repair and maintenance. "
        "Each phase has its own tab, which opens when the phase waits for your review."
    )


def _init_state() -> None:
    st.session_state.setdefault("req_doc", None)
    st.session_state.setdefault("design", None)
    st.session_state.setdefault("pending_load", None)
    st.session_state.setdefault("req_rev", 0)
    st.session_state.setdefault("design_req_fp", "")
    st.session_state.setdefault("code", None)
    st.session_state.setdefault("tests", None)
    st.session_state.setdefault("deployment", None)


def _apply_pending_load() -> None:
    """Pull a showcase into session state, if one was requested."""
    name = st.session_state.get("pending_load")
    if not name:
        return
    try:
        req, design = load_showcase(name)
    except Exception as exc:
        st.sidebar.error(f"Could not load '{name}': {exc}")
        st.session_state.pending_load = None
        st.session_state.loaded_showcase = None
        return
    _set_req_doc(req)
    _set_design(design)  # a saved design is taken to match its saved requirements
    st.session_state.project_name = name
    st.session_state.pending_load = None
    diagrams = sum(
        1 for field in UMLDiagrams.DIAGRAM_FIELDS if design is not None and getattr(design, field)
    )
    has_code = (SHOWCASE_DIR / name / "p4_code").is_dir()
    st.session_state.loaded_showcase = {
        "name": name,
        "requirements": len(req.system_requirements),
        "diagrams": diagrams,
        "code": ", code on disk" if has_code else "",
    }
    st.toast(f"Loaded {name}.")


def _p1_tab() -> None:
    st.header("Requirements")
    doc = st.session_state.req_doc

    if doc is None:
        prompt = st.text_area(
            "Describe the software you want to build",
            height=120,
            placeholder="e.g. A small to-do app to manage and search tasks.",
        )
        if st.button("Analyse description", type="primary"):
            if not prompt.strip():
                st.warning("Enter a description first.")
                return
            try:
                with st.spinner("Analysing..."):
                    _set_req_doc(RequirementsAgent(get_llm()).analyze_initial_prompt(prompt))
                st.rerun()
            except LLMError as exc:
                st.error(f"LLM error: {exc}")
        return

    st.caption(f"Project: {st.session_state.get('project_name', 'new project')}")
    flash = st.session_state.pop("req_flash", None)
    if flash:
        st.info(flash)

    open_questions = doc.unanswered_questions()
    if open_questions:
        st.subheader("Clarification needed")
        with st.form("clarifications"):
            answers = {}
            for question in open_questions:
                st.markdown(f"**{question.id} | {question.category}** - {question.question}")
                answers[question.id] = st.text_input(
                    "Your answer", key=f"ans_{question.id}"
                )
            submitted = st.form_submit_button("Submit answers", type="primary")
        if submitted:
            if not any(a.strip() for a in answers.values()):
                st.warning("Answer at least one question.")
            else:
                try:
                    with st.spinner("Folding answers into the document..."):
                        _set_req_doc(RequirementsAgent(get_llm()).incorporate_answers(doc, answers))
                    st.rerun()
                except LLMError as exc:
                    st.error(f"LLM error: {exc}")

    st.divider()
    render_requirements(doc, editable=True)

    st.divider()
    st.subheader("Refine")
    feedback = st.text_input("Change request (optional)")
    if st.button("Apply feedback") and feedback.strip():
        try:
            with st.spinner("Refining requirements..."):
                _set_req_doc(RequirementsAgent(get_llm()).refine_requirements(doc, feedback))
            st.rerun()
        except LLMError as exc:
            st.error(f"LLM error: {exc}")

    st.divider()
    remaining = st.session_state.req_doc.unanswered_questions()
    if remaining:
        st.warning(
            f"{len(remaining)} question(s) are still unanswered. Approving now "
            "exports a document with known gaps."
        )
        confirm = st.checkbox("I accept these gaps", key="force_approve")
        disabled = not confirm
    else:
        disabled = False

    if st.button("Approve requirements", type="primary", disabled=disabled):
        st.session_state.req_doc.is_approved = True
        st.success("Requirements approved. Continue to the Design tab.")


def _p2_tab() -> None:
    st.header("Design")
    doc = st.session_state.req_doc
    design = st.session_state.design

    if doc is None:
        st.info("Complete P1 first.")
        return
    if not doc.is_approved:
        st.warning("Approve the requirements in the Requirements tab first.")
        return

    if design is None:
        if st.button("Generate design", type="primary"):
            try:
                with st.spinner("Generating seven diagrams... this can take a minute."):
                    _set_design(DesignAgent(get_llm()).generate_initial_design(doc))
                st.rerun()
            except LLMError as exc:
                st.error(f"LLM error: {exc}")
        return

    if design_is_outdated():
        st.warning(
            "The requirements changed after this design was made, so it may no "
            "longer match them. Regenerate it, or apply the change in the Refinement tab."
        )
        if st.button("Regenerate design from the current requirements"):
            try:
                with st.spinner("Generating seven diagrams... this can take a minute."):
                    _set_design(DesignAgent(get_llm()).generate_initial_design(doc))
                st.rerun()
            except LLMError as exc:
                st.error(f"LLM error: {exc}")

    render_design(design, view="design")
    st.divider()
    render_design_qa(design, doc, key="p2", on_alternative=_apply_design_alternative)


def _apply_design_alternative(change_request: str) -> None:
    """Send an alternative from the design discussion through P3 refinement."""
    try:
        with st.spinner("Applying the alternative across all diagrams..."):
            _set_design(DesignAgent(get_llm()).refine_design(
                st.session_state.design, st.session_state.req_doc, change_request
            ))
    except LLMError as exc:
        st.error(f"LLM error: {exc}")
        return
    st.rerun()


def _p3_tab() -> None:
    st.header("Refinement and consistency")
    doc = st.session_state.req_doc
    design = st.session_state.design

    if design is None:
        st.info("Generate a design in the Design tab first.")
        return
    if design_is_outdated():
        st.warning(
            "The requirements changed after this design was made. A refinement "
            "below uses the current requirements and brings the design up to date; "
            "or regenerate it in the Design tab."
        )

    st.subheader("Change request")
    feedback = st.text_input(
        "Describe the change to apply across all diagrams",
        key="p3_feedback",
    )
    if st.button("Refine design", disabled=not feedback.strip()):
        try:
            with st.spinner("Refining all diagrams..."):
                _set_design(DesignAgent(get_llm()).refine_design(design, doc, feedback))
            st.rerun()
        except LLMError as exc:
            st.error(f"LLM error: {exc}")

    st.divider()
    st.subheader("Consistency")
    col_a, col_b = st.columns(2)
    if col_a.button("Run consistency checks", type="primary"):
        try:
            with st.spinner("Auditing..."):
                audit = DesignAgent(get_llm()).self_review_design(
                    st.session_state.design, doc
                )
            st.session_state.design.consistency_check = audit
            st.rerun()
        except LLMError as exc:
            st.error(f"LLM error: {exc}")

    if col_b.button("Export to showcases/"):
        name = st.session_state.get("project_name") or "ui_project"
        try:
            export_left_wing_artefacts(SHOWCASE_DIR / name, doc, st.session_state.design)
            st.success(f"Artefacts written to showcases/{name}/")
        except OSError as exc:
            st.error(f"Export failed: {exc}")

    st.divider()
    render_audit(st.session_state.design.consistency_check)
    st.divider()
    render_design(st.session_state.design, view="refinement")


def _render_code(code) -> None:
    """Show generated source files, validation state and UML class model."""
    if code.validation_ok:
        st.success("Validation passed: paths, syntax and UML consistency OK.")
    elif not code.validation_issues:
        st.info("Not validated against the class diagram yet.")
    else:
        st.error(f"Validation found {len(code.validation_issues)} issue(s).")
        for issue in code.validation_issues:
            st.markdown(f"- :red[!] {issue}")

    if code.class_model is not None:
        with st.expander(f"ClassModel ({len(code.class_model.classes)} classes)"):
            for uml_class in code.class_model.classes:
                kind = "enumeration" if uml_class.is_enumeration else "class"
                st.markdown(f"**{uml_class.name}** _({kind})_")
                if uml_class.is_enumeration:
                    st.caption(", ".join(uml_class.enum_values))
                elif uml_class.attributes or uml_class.methods:
                    for attr in uml_class.attributes:
                        st.caption(f"  {attr.visibility} {attr.name}: {attr.type}")
                    for method in uml_class.methods:
                        params = ", ".join(method.parameters)
                        st.caption(
                            f"  {method.visibility} {method.name}({params}) -> {method.return_type}"
                        )

    st.markdown("### Generated files")
    for path in sorted(code.files):
        with st.expander(path):
            st.code(code.files[path] or "", language="python" if path.endswith(".py") else "text")


def _render_tests(tests) -> None:
    """Show generated tests, run outcome, coverage and healing history."""
    if tests.execution_skipped:
        st.warning(f"Tests not executed: {tests.skip_reason}")
    elif tests.passed:
        st.success(f"All tests passed (coverage {tests.coverage_percent:.1f}%).")
    else:
        st.error(f"Tests failed after {tests.retry_count} healing attempt(s).")
        for failure in tests.failures:
            st.markdown(f"- :red[!] {failure}")

    if tests.healing_log:
        st.markdown("### Self-healing log")
        for entry in tests.healing_log:
            st.markdown(f"- {entry}")

    st.markdown("### Test files")
    for path in sorted(tests.test_files):
        with st.expander(path):
            st.code(tests.test_files[path] or "", language="python")

    if tests.stdout or tests.stderr:
        with st.expander("pytest output"):
            if tests.stdout:
                st.code(tests.stdout, language="text")
            if tests.stderr:
                st.code(tests.stderr, language="text")


def _render_deployment(deployment) -> None:
    """Show deployment artefacts, static checks and the last verification."""
    if deployment.validation_ok:
        st.success("Deployment artefacts passed static checks.")
    else:
        st.error(f"{len(deployment.validation_issues)} deployment issue(s).")
        for issue in deployment.validation_issues:
            st.markdown(f"- :red[!] {issue}")
    if deployment.build_status == "built":
        st.success("Docker startup and health verified. Temporary resources removed.")
    elif deployment.build_status == "failed":
        st.error("Docker verification failed.")
    if deployment.build_log:
        st.code(deployment.build_log, language="text")

    items = [
        ("Dockerfile", deployment.dockerfile, "dockerfile"),
        ("docker-compose.yml", deployment.docker_compose, "yaml"),
        ("run.sh", deployment.run_script, "bash"),
        ("healthcheck.sh", deployment.healthcheck_script, "bash"),
        (".env.example", deployment.env_template, "text"),
    ]
    for label, content, lang in items:
        if content:
            with st.expander(label):
                st.code(content, language=lang)


def _p4_p6_tab() -> None:
    st.header("Code, Testing & Deployment")
    doc = st.session_state.req_doc
    design = st.session_state.design

    if doc is None:
        st.info("Complete P1 first.")
        return
    if not doc.is_approved:
        st.warning("Approve the requirements in the Requirements tab first.")
        return
    if design is None or not (design.class_diagram or "").strip():
        st.warning("Generate a design with a class diagram in the Design tab first.")
        return
    inputs = (
        st.session_state.get("project_name"),
        doc.model_dump_json(exclude={"is_approved"}),
        design.model_dump_json(exclude={"is_approved", "consistency_check"}),
    )
    state_approved = st.session_state.get("right_wing_design_approved", False)
    if st.session_state.get("right_wing_inputs") != inputs or (state_approved and not design.is_approved):
        st.session_state.right_wing_inputs = inputs
        st.session_state.right_wing_design_approved = False
        st.session_state.code = None
        st.session_state.tests = None
        st.session_state.deployment = None
    if not st.session_state.right_wing_design_approved:
        st.info("Review the current requirements and design before generating code.")
        if st.button("Approve design for code generation"):
            design.is_approved = True
            st.session_state.right_wing_design_approved = True
            st.rerun()
        return

    # ---- P4: code ------------------------------------------------------
    st.subheader("UML-driven code generation")
    if st.session_state.code is None:
        st.caption(
            "Generates Python from the parsed ClassModel, then validates paths, "
            "syntax and UML-to-code consistency (with one automatic repair pass)."
        )
        if st.button("Generate code", type="primary"):
            try:
                with st.spinner("Generating and validating code..."):
                    st.session_state.code = CodeGenerationAgent(get_llm()).generate_code(doc, design)
                st.rerun()
            except (LLMError, ValueError) as exc:
                st.error(f"Code generation failed: {exc}")
        return

    code = st.session_state.code
    _render_code(code)
    if st.button("Regenerate code"):
        st.session_state.code = None
        st.session_state.tests = None
        st.session_state.deployment = None
        st.rerun()
    if not code.is_approved:
        if st.session_state.tests is not None:
            st.subheader("Test results for this code")
            _render_tests(st.session_state.tests)
        if st.button("Approve generated code", disabled=not code.validation_ok):
            code.is_approved = True
            st.rerun()
        return

    st.divider()

    # ---- P5: tests -----------------------------------------------------
    st.subheader("Test generation and self-healing")
    st.caption("Review the generated tests, then approve a Docker sandbox run and up to two repair attempts.")
    tests = st.session_state.tests
    if tests is None:
        if st.button("Generate tests"):
            try:
                with st.spinner("Writing tests from acceptance criteria..."):
                    st.session_state.tests = TestingAgent(get_llm()).generate_and_test(
                        doc, code, design=design,
                    )
                st.rerun()
            except (LLMError, ValueError) as exc:
                st.error(f"Test generation failed: {exc}")
    else:
        _render_tests(tests)
        if st.button("Regenerate tests"):
            st.session_state.tests = None
            st.session_state.deployment = None
            st.rerun()
        if st.button("Approve and run tests in Docker", disabled=not tests.test_files):
            try:
                with st.spinner("Running sandboxed tests and checking repairs..."):
                    candidate = code.model_copy(deep=True)
                    result = TestingAgent(get_llm(), sandbox=SandboxRunner()).generate_and_test(
                        doc, candidate, allow_execution=True, reviewed_tests=tests.test_files,
                    )
                    st.session_state.code = candidate
                    st.session_state.tests = result
                    st.session_state.deployment = None
                st.rerun()
            except (LLMError, ValueError) as exc:
                st.error(f"Test execution failed: {exc}")

    st.divider()

    # ---- P6: deployment ------------------------------------------------
    st.subheader("Deployment artefacts")
    if st.session_state.deployment is None:
        if st.button("Generate deployment artefacts"):
            try:
                with st.spinner("Generating Dockerfile, compose and scripts..."):
                    st.session_state.deployment = DeploymentAgent(get_llm()).generate_deployment(
                        doc, code, design=design
                    )
                st.rerun()
            except (LLMError, ValueError) as exc:
                st.error(f"Deployment generation failed: {exc}")
    else:
        deployment = st.session_state.deployment
        _render_deployment(deployment)
        if st.button("Regenerate deployment artefacts"):
            st.session_state.deployment = None
            st.rerun()
        st.caption(
            "Verification builds a temporary image with the project's fixed Docker recipe. "
            "It runs the reviewed scripts in an isolated container and removes the resources."
        )
        if tests is None or not tests.passed:
            st.info("Run the tests successfully before approving Docker verification.")
        if st.button(
            "Approve and verify deployment in Docker",
            disabled=not deployment.validation_ok or tests is None or not tests.passed,
        ):
            with st.spinner("Building, starting and checking the container..."):
                agent = DeploymentAgent(allow_execution=True)
                agent.build_and_verify(code, deployment)
                st.session_state.verified_bundle = None
                if deployment.build_status == "built":
                    try:
                        st.session_state.verified_bundle = agent.verification_bundle(code, deployment)
                    except (ValueError, OSError):
                        pass  # The post-rerun status reports an unavailable download.
            st.rerun()
        if deployment.build_status == "built":
            bundle = st.session_state.get("verified_bundle")
            if bundle is not None:
                st.download_button("Download verified Docker bundle", bundle,
                                   file_name="verified-deployment.zip", mime="application/zip")
            else:
                st.warning("The verified bundle could not be prepared.")

    st.divider()
    st.subheader("Export")
    st.caption(
        "Writes p4_code/, p5_tests/ and p6_deployment/ into the project folder. "
        "No container is built or run here."
    )
    if st.button("Export P4-P6 artefacts"):
        name = st.session_state.get("project_name") or "ui_project"
        try:
            export_right_wing_artefacts(
                SHOWCASE_DIR / name,
                code=st.session_state.code,
                tests=st.session_state.tests,
                deployment=st.session_state.deployment,
            )
            st.success(f"Artefacts written to showcases/{name}/")
        except OSError as exc:
            st.error(f"Export failed: {exc}")


# Streamlit's status widget animates the running person (and its exercise
# variants) in the top-right. There is no configuration option for that icon,
# so hide the widget; the `st.spinner` calls still report progress in place.
_HIDE_STATUS_WIDGET = """
<style>
    [data-testid="stStatusWidget"] {display: none;}
</style>
"""


def main() -> None:
    st.set_page_config(page_title="AI SE Environment", layout="wide")
    st.markdown(_HIDE_STATUS_WIDGET, unsafe_allow_html=True)
    _init_state()
    _apply_pending_load()  # before the sidebar, which confirms the load
    render_sidebar(list_showcases())

    st.title("AI-Assisted Software Engineering")

    # One tab per phase (pipeline_view), then Traceability and the original
    # standalone phase tools. Only the open tab runs: drawn in a hidden tab,
    # Mermaid 10.2.4 fails and every diagram there showed "Syntax error in text".
    render_pipeline_tabs(
        {
            "requirements": render_requirements,
            "design": render_design,
            "design_qa": render_design_qa,
            "audit": render_audit,
            "code": _render_code,
            "tests": _render_tests,
            "deployment": _render_deployment,
        },
        {"Traceability": render_trace_tab, "Standalone tools": _standalone_tools},
    )


def _standalone_tools() -> None:
    """The original per-phase views (Person 1 and Person 2), separate from the pipeline."""
    st.caption(
        "The original per-phase tools. They keep their own data and do not share it "
        "with the pipeline run in the phase tabs."
    )
    labels = ["Requirements", "Design", "Refinement", "Code, Testing & Deployment"]
    tabs = st.tabs(labels, key="tool_tabs", on_change="rerun")
    for tab, render in zip(tabs, (_p1_tab, _p2_tab, _p3_tab, _p4_p6_tab)):
        if tab.open:
            st.session_state[TAB_OPEN_KEY] = True
            with tab:
                render()


if __name__ == "__main__":
    main()
