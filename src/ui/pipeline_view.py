"""Main view: the LangGraph pipeline with human review gates (Person 3, C3).

Two columns:

- left:  phase progress, chat with the agents, feedback field and the review
         buttons (Approve & continue / Request change / Edit manually, plus
         Send to P4 after a test run),
- right: artefact viewer (requirements, Mermaid diagrams, code, tests,
         deployment and container status).

The renderers of the existing tabs are passed in by ``app.py`` so the views
look the same and nothing is duplicated. The run itself lives in the
``Orchestrator``: the compiled graph is cached with ``st.cache_resource`` and
the run is selected by ``st.session_state.pl_thread_id``.

This view does not write into the session keys of the older tabs
(``req_doc``, ``design``, ``code`` ...). Syncing them is an open point.
"""

from __future__ import annotations

import json
import uuid
from typing import Any, Callable, Dict, List

import streamlit as st

from src.core.llm import LLMClient
from src.core.state import PhaseResult, ProjectState
from src.orchestration.graph import Orchestrator, approval_blocker
from src.orchestration.nodes import (
    ARTEFACT_OF_PHASE,
    DONE,
    P1,
    P2,
    P3,
    P4,
    P5_GEN,
    P5_RUN,
    P6,
    P6_VERIFY,
    PHASE_ORDER,
)

EXPORT_DIR = "showcases"

PHASE_LABELS = {
    P1: "P1 Requirements",
    P2: "P2 Design",
    P3: "P3 Refinement & audit",
    P4: "P4 Code",
    P5_GEN: "P5 Test generation",
    P5_RUN: "P5 Test run (Docker)",
    P6: "P6 Deployment artefacts",
    P6_VERIFY: "P6 Verification (Docker)",
}

_STATUS_BADGE = {
    "APPROVED": ":green[approved]",
    "SKIPPED": ":gray[skipped]",
    "FAILED": ":red[failed]",
    "AWAITING_REVIEW": ":orange[awaiting review]",
}

#: Viewer tab -> ProjectState field.
_VIEWS = {
    "Requirements": "requirements",
    "Design": "design",
    "Code": "code",
    "Tests": "tests",
    "Deployment": "deployment",
}


@st.cache_resource
def get_orchestrator() -> Orchestrator:
    """One graph and checkpointer per server process, shared by all reruns.

    Do not add arguments such as ``use_cache``: a new cache key would build a
    new Orchestrator with an empty checkpointer and lose the running pipeline.
    """
    return Orchestrator(LLMClient(), export_dir=EXPORT_DIR)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def render_pipeline_tab(renderers: Dict[str, Callable[..., None]]) -> None:
    """Render the pipeline view. ``renderers`` come from ``app.py``."""
    st.session_state.setdefault("pl_thread_id", None)
    st.session_state.setdefault("pl_chat", [])
    st.session_state.setdefault("pl_editing", False)

    orch = get_orchestrator()
    orch.llm.use_cache = st.session_state.get("use_cache", True)
    st.session_state.setdefault("pl_docker_allowed", True)
    orch.allow_docker = st.session_state.pl_docker_allowed

    st.header("Pipeline")
    thread = st.session_state.pl_thread_id
    if thread is None:
        _render_start(orch)
        return

    state = orch.get_state(thread)
    left, right = st.columns([2, 3], gap="large")
    with left:
        _render_progress(state, orch.is_finished(thread))
        _render_chat()
        _render_controls(orch, thread, state)
    with right:
        _render_viewer(state, renderers)


# ---------------------------------------------------------------------------
# Start
# ---------------------------------------------------------------------------
def _render_start(orch: Orchestrator) -> None:
    st.checkbox(
        "Allow Docker execution (P5 test run, P6 verification)",
        value=st.session_state.pl_docker_allowed,
        key="pl_docker_choice",
        help="Off: both steps are skipped and marked as skipped.",
    )
    new_col, showcase_col = st.columns(2, gap="large")

    with new_col:
        st.subheader("New project")
        name = st.text_input("Project name", value="ui_project", key="pl_project_name")
        prompt = st.text_area(
            "Describe the software you want to build",
            height=120,
            key="pl_prompt",
            placeholder="e.g. A small CLI task tracker with SQLite.",
        )
        if st.button("Start pipeline", type="primary", key="pl_start_new"):
            if not prompt.strip():
                st.warning("Enter a description first.")
            else:
                thread = _new_thread()
                _chat("user", prompt.strip())
                _run(lambda: orch.new_project(thread, name.strip() or "ui_project", prompt.strip()),
                     orch, thread, before=0)
                st.rerun()

    with showcase_col:
        st.subheader("Loaded showcase")
        req = st.session_state.get("req_doc")
        design = st.session_state.get("design")
        project = st.session_state.get("project_name")
        ready = req is not None and design is not None and bool(design.class_diagram)
        if ready:
            st.caption(f"`{project}`: requirements and design are loaded. Start at P4.")
        else:
            st.caption("Load a showcase in the sidebar to start directly at P4.")
        if st.button("Start from showcase at P4", disabled=not ready, key="pl_start_showcase"):
            state = ProjectState(
                project_name=project or "ui_project",
                current_phase=P4,
                requirements=req.model_copy(deep=True, update={"is_approved": True}),
                design=design.model_copy(deep=True, update={"is_approved": True}),
            )
            thread = _new_thread()
            _chat("user", f"Start from showcase `{state.project_name}` at P4.")
            _run(lambda: orch.start(thread, state), orch, thread, before=0)
            st.rerun()


def _new_thread() -> str:
    thread = str(uuid.uuid4())
    # The checkbox only exists on the start screen and Streamlit drops widget
    # state once a widget is gone, so keep the choice in a plain key.
    st.session_state.pl_docker_allowed = st.session_state.get("pl_docker_choice", True)
    get_orchestrator().allow_docker = st.session_state.pl_docker_allowed
    st.session_state.pl_thread_id = thread
    st.session_state.pl_chat = []
    st.session_state.pl_editing = False
    return thread


# ---------------------------------------------------------------------------
# Left column
# ---------------------------------------------------------------------------
def _render_progress(state: ProjectState, finished: bool) -> None:
    latest: Dict[str, PhaseResult] = {}
    for result in state.phase_results:
        latest[result.phase] = result

    lines: List[str] = []
    for phase in PHASE_ORDER:
        result = latest.get(phase)
        if phase == state.current_phase and not finished:
            status = result.status if result else "AWAITING_REVIEW"
            badge = _STATUS_BADGE.get(status, status)
            lines.append(f"**> {PHASE_LABELS[phase]}** {badge}")
        elif result is not None:
            lines.append(f"{PHASE_LABELS[phase]} {_STATUS_BADGE.get(result.status, result.status)}")
        else:
            lines.append(f":gray[{PHASE_LABELS[phase]}]")
    st.markdown(f"**Project:** `{state.project_name}`")
    st.markdown("  \n".join(lines))
    docker = "allowed" if st.session_state.get("pl_docker_allowed", True) else "disabled"
    st.caption(f"Docker execution: {docker}")


def _render_chat() -> None:
    box = st.container(height=320)
    with box:
        for message in st.session_state.pl_chat:
            with st.chat_message(message["role"]):
                st.markdown(message["content"])


def _render_controls(orch: Orchestrator, thread: str, state: ProjectState) -> None:
    if orch.is_finished(thread):
        st.success("Pipeline finished. Artefacts were exported on every approval.")
        _reset_button()
        return
    if not orch.is_waiting(thread):
        st.warning("The pipeline is not waiting for a review.")
        _reset_button()
        return

    pending = state.pending_review
    phase = state.current_phase
    if pending is not None and pending.review_prompt:
        st.info(pending.review_prompt)

    if st.session_state.pl_editing:
        _render_editor(orch, thread, state)
        return

    open_questions = state.requirements.unanswered_questions() if phase == P1 else []
    if open_questions:
        with st.form("pl_answers", clear_on_submit=True):
            st.markdown("**Clarifying questions**")
            answers = {
                q.id: st.text_input(f"{q.id} | {q.category}: {q.question}", key=f"pl_ans_{q.id}")
                for q in open_questions
            }
            if st.form_submit_button("Submit answers"):
                given = {k: v.strip() for k, v in answers.items() if v.strip()}
                if given:
                    _decide(orch, thread, {"action": "refine", "answers": given},
                            "Answers: " + "; ".join(f"{k}: {v}" for k, v in given.items()))
                else:
                    st.warning("Answer at least one question.")

    failed = pending is not None and pending.status == "FAILED"
    with st.form("pl_review", clear_on_submit=True):
        feedback = st.text_area("Feedback / change request", key="pl_feedback", height=90)
        blocker = approval_blocker(state)
        if blocker:
            st.warning(blocker)
        force = (
            st.checkbox(
                "Approve with open questions" if open_questions else "Approve despite failure",
                key="pl_force",
            )
            if blocker else False
        )
        c1, c2, c3 = st.columns(3)
        approve = c1.form_submit_button("Approve & continue", type="primary", disabled=failed)
        change = c2.form_submit_button("Retry" if failed else "Request change")
        edit = c3.form_submit_button("Edit manually", disabled=failed)
        bugfix = (
            st.form_submit_button("Send failures to P4 (bugfix)")
            if phase == P5_RUN else False
        )

    if approve:
        _decide(orch, thread, {"action": "approve", "force": bool(force)},
                f"Approve {PHASE_LABELS.get(phase, phase)}.")
    elif change:
        if not feedback.strip() and not failed:
            st.warning("Describe the change in the feedback field first.")
        else:
            _decide(orch, thread, {"action": "refine", "feedback": feedback},
                    feedback.strip() or "Retry.")
    elif edit:
        st.session_state.pl_editing = True
        st.rerun()
    elif bugfix:
        _decide(orch, thread, {"action": "bugfix", "feedback": feedback},
                "Send the failing tests back to P4." + (f" {feedback.strip()}" if feedback.strip() else ""))

    _reset_button()


def _render_editor(orch: Orchestrator, thread: str, state: ProjectState) -> None:
    field, _ = ARTEFACT_OF_PHASE[state.current_phase]
    artefact = getattr(state, field)
    st.markdown(f"**Edit `{field}` (JSON)**")
    text = st.text_area(
        "Artefact",
        value=json.dumps(artefact.model_dump(mode="json"), indent=2, ensure_ascii=False),
        height=400,
        key=f"pl_edit_{state.current_phase}_{len(state.phase_results)}",
        label_visibility="collapsed",
    )
    save, cancel = st.columns(2)
    if save.button("Save edit", type="primary", key="pl_save_edit"):
        try:
            edited = json.loads(text)
        except json.JSONDecodeError as exc:
            st.error(f"Invalid JSON: {exc}")
            return
        st.session_state.pl_editing = False
        _decide(orch, thread, {"action": "edit", "edited": edited}, f"Manual edit of `{field}`.")
    if cancel.button("Cancel", key="pl_cancel_edit"):
        st.session_state.pl_editing = False
        st.rerun()


def _reset_button() -> None:
    st.divider()
    if st.button("Start a new pipeline run", key="pl_reset"):
        st.session_state.pl_thread_id = None
        st.session_state.pl_chat = []
        st.session_state.pl_editing = False
        st.rerun()


# ---------------------------------------------------------------------------
# Running the graph
# ---------------------------------------------------------------------------
def _decide(orch: Orchestrator, thread: str, decision: Dict[str, Any], user_text: str) -> None:
    before = len(orch.get_state(thread).phase_results)
    _chat("user", user_text)
    _run(lambda: orch.resume(thread, decision), orch, thread, before=before)
    st.rerun()


def _run(step: Callable[[], ProjectState], orch: Orchestrator, thread: str, before: int) -> None:
    """Run one graph step and post the agents' reports to the chat."""
    try:
        with st.spinner("The agents are working... this can take a minute."):
            state = step()
    except Exception as exc:  # unexpected errors outside the guarded nodes
        _chat("assistant", f":red[Error: {type(exc).__name__}: {exc}]")
        return

    new_results = [r for r in state.phase_results[before:] if r.status != "APPROVED"]
    for result in new_results:
        _chat("assistant", _format_result(result))
    if not new_results and state.pending_review is not None:
        # The graph refused the decision and stayed at the review gate.
        _chat("assistant", _format_result(state.pending_review))
    if orch.is_finished(thread):
        _chat("assistant", "Pipeline finished.")


def _format_result(result: PhaseResult) -> str:
    badge = _STATUS_BADGE.get(result.status, result.status)
    label = PHASE_LABELS.get(result.phase, result.phase)
    return f"**{label}** {badge}\n\n{result.agent_message}"


def _chat(role: str, content: str) -> None:
    st.session_state.pl_chat.append({"role": role, "content": content})


# ---------------------------------------------------------------------------
# Right column
# ---------------------------------------------------------------------------
def _default_view(phase: str) -> str:
    if phase == DONE:
        return "Deployment"
    field = ARTEFACT_OF_PHASE.get(phase, ("requirements", None))[0]
    return next(label for label, f in _VIEWS.items() if f == field)


def _render_viewer(state: ProjectState, renderers: Dict[str, Callable[..., None]]) -> None:
    labels = list(_VIEWS)
    view = st.radio(
        "Artefact",
        labels,
        index=labels.index(_default_view(state.current_phase)),
        horizontal=True,
        key=f"pl_view_{state.current_phase}",
        label_visibility="collapsed",
    )

    if view == "Requirements":
        if state.requirements.system_requirements or state.requirements.clarification_questions:
            renderers["requirements"](state.requirements, editable=False)
        else:
            st.info("No requirements yet.")
    elif view == "Design":
        if state.design is None:
            st.info("No design yet.")
        else:
            renderers["audit"](state.design.consistency_check)
            renderers["design"](state.design)
    elif view == "Code":
        if state.code.files:
            renderers["code"](state.code)
        else:
            st.info("No code yet.")
    elif view == "Tests":
        if state.tests.test_files:
            renderers["tests"](state.tests)
        else:
            st.info("No tests yet.")
    elif view == "Deployment":
        _render_container_status(state)
        if state.deployment.dockerfile:
            renderers["deployment"](state.deployment)
        else:
            st.info("No deployment artefacts yet.")


def _render_container_status(state: ProjectState) -> None:
    status = state.deployment.build_status
    text = {
        "not_started": ":gray[not started]",
        "generated": ":blue[artefacts generated, not built]",
        "generated_with_issues": ":orange[artefacts generated with issues]",
        "built": ":green[built, started and health-checked]",
        "failed": ":red[verification failed]",
        "skipped": ":gray[skipped (Docker disabled)]",
    }.get(status, status)
    st.markdown(f"**Container status:** {text}")
