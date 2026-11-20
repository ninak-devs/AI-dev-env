"""Streamlit wizard for the left wing: P1 -> P2 -> P3, human-in-the-loop.

Run with:  streamlit run src/ui/app.py
"""
from __future__ import annotations

import json
from pathlib import Path

import streamlit as st
from streamlit_mermaid import st_mermaid

from src.agents.p1_requirements.agent import RequirementsAgent
from src.agents.p2_p3_design.agent import DesignAgent
from src.agents.p2_p3_design.exporter import export_left_wing_artefacts
from src.core.llm import LLMClient, LLMError
from src.core.state import RequirementsDocument, UMLDiagrams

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
    """Load requirements + best available design for a showcase."""
    base = SHOWCASE_DIR / name
    req_path = base / "p1_requirements" / "requirements.json"
    req = RequirementsDocument.model_validate_json(req_path.read_text(encoding="utf-8"))

    design = None
    for candidate in ("p3_refined", "p2_design"):
        path = base / candidate / "design.json"
        if path.is_file():
            design = UMLDiagrams.model_validate_json(path.read_text(encoding="utf-8"))
            break
    return req, design


def get_llm() -> LLMClient:
    return LLMClient(use_cache=st.session_state.use_cache)


def render_requirements(doc: RequirementsDocument, editable: bool = False) -> None:
    """Show the structured requirements; optionally edit the specification."""
    st.caption(f"Raw prompt: {doc.raw_prompt}")

    open_questions = doc.unanswered_questions()
    if open_questions:
        st.warning(f"{len(open_questions)} clarification question(s) still open.")

    st.markdown("#### User requirements")
    if not doc.user_requirements:
        st.info("None yet.")
    for item in doc.user_requirements:
        st.markdown(f"- {item}")

    st.markdown("#### System requirements")
    for sr in doc.system_requirements:
        with st.expander(f"{sr.id} - {sr.title} ({sr.user_requirement_ref})"):
            if editable:
                sr.specification = st.text_area(
                    "Specification",
                    value=sr.specification,
                    key=f"spec_{sr.id}",
                    height=90,
                )
            else:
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


def render_design(design: UMLDiagrams) -> None:
    """Render all seven Mermaid views plus the architectural decisions."""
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

    for field_name, label in UMLDiagrams.DIAGRAM_FIELDS.items():
        body = (getattr(design, field_name) or "").strip()
        st.markdown(f"#### {label}")
        if not body:
            st.warning("_(diagram missing)_")
            continue
        # The chart is rendered directly, not inside an expander: the Mermaid
        # component does not draw while its container is collapsed, which left
        # every diagram but the use-case view showing source code only.
        try:
            st_mermaid(body, height=DIAGRAM_HEIGHT, key=f"m_{field_name}")
        except Exception as exc:
            st.error(f"Could not render this diagram: {exc}")
        with st.expander("Show Mermaid source"):
            st.code(body, language="mermaid")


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
    """Project picker, cache toggle, and extension notes."""
    st.sidebar.title("Left Wing Wizard")
    st.sidebar.caption("P1 Requirements - P2 Design - P3 Refinement")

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
    if st.sidebar.button("Load", use_container_width=True) and choice != "- new project -":
        st.session_state.pending_load = choice
        st.rerun()

    st.sidebar.markdown("---")
    st.sidebar.caption(
        "Right wing (P4-P6) and maintenance (P7) are separate tabs below "
        "so Person 2 and Person 3 can plug their phases in."
    )


def _init_state() -> None:
    st.session_state.setdefault("req_doc", None)
    st.session_state.setdefault("design", None)
    st.session_state.setdefault("pending_load", None)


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
        return
    st.session_state.req_doc = req
    st.session_state.design = design
    st.session_state.project_name = name
    st.session_state.pending_load = None


def _p1_tab() -> None:
    st.header("P1 - Requirements")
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
                    st.session_state.req_doc = RequirementsAgent(get_llm()).analyze_initial_prompt(prompt)
                st.rerun()
            except LLMError as exc:
                st.error(f"LLM error: {exc}")
        return

    st.caption(f"Project: {st.session_state.get('project_name', 'new project')}")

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
                        st.session_state.req_doc = RequirementsAgent(get_llm()).incorporate_answers(doc, answers)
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
                st.session_state.req_doc = RequirementsAgent(get_llm()).refine_requirements(doc, feedback)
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
    st.header("P2 - Design")
    doc = st.session_state.req_doc
    design = st.session_state.design

    if doc is None:
        st.info("Complete P1 first.")
        return
    if not doc.is_approved:
        st.warning("Approve the requirements in the P1 tab first.")
        return

    if design is None:
        if st.button("Generate design", type="primary"):
            try:
                with st.spinner("Generating seven diagrams... this can take a minute."):
                    st.session_state.design = DesignAgent(get_llm()).generate_initial_design(doc)
                st.rerun()
            except LLMError as exc:
                st.error(f"LLM error: {exc}")
        return

    render_design(design)


def _p3_tab() -> None:
    st.header("P3 - Refinement and consistency")
    doc = st.session_state.req_doc
    design = st.session_state.design

    if design is None:
        st.info("Generate a design in the P2 tab first.")
        return

    st.subheader("Change request")
    feedback = st.text_input(
        "Describe the change to apply across all diagrams",
        key="p3_feedback",
    )
    if st.button("Refine design", disabled=not feedback.strip()):
        try:
            with st.spinner("Refining all diagrams..."):
                st.session_state.design = DesignAgent(get_llm()).refine_design(
                    design, doc, feedback
                )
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
    render_design(st.session_state.design)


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
    render_sidebar(list_showcases())
    _apply_pending_load()

    st.title("AI-Assisted Software Engineering")

    tabs = st.tabs(
        [
            "P1 Requirements",
            "P2 Design",
            "P3 Refinement",
            "P4-P6 Code (Person 2)",
            "P7 Maintenance (Person 3)",
        ]
    )

    with tabs[0]:
        _p1_tab()
    with tabs[1]:
        _p2_tab()
    with tabs[2]:
        _p3_tab()
    with tabs[3]:
        st.header("P4-P6 - Code, tests, deployment")
        st.info(
            "Not implemented yet. Person 2 can implement this tab against "
            "`GeneratedCode` and `TestResult` in `src/core/state.py`."
        )
    with tabs[4]:
        st.header("P7 - Maintenance / drift")
        st.info(
            "Not implemented yet. Person 3 can implement this tab against "
            "`ProjectState.drift_detected` and `maintenance_log`."
        )


if __name__ == "__main__":
    main()
