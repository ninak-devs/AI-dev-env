"""Main view: the LangGraph pipeline with human review gates (Person 3, C3).

One tab per phase: Start, P1 Requirements, P2-P3 Design, P4 Code, P5 Tests,
P6 Deployment, P7 Maintenance. Each phase tab has two columns:

- left:  while the phase waits for a review, the chat with the agents, the
         feedback field and the review buttons (Approve & continue / Request
         change / Edit manually, plus Send to P4 after a test run); otherwise
         the agents' reports for this phase,
- right: the phase's artefacts (requirements, Mermaid diagrams, code, tests,
         deployment and container status, drift, maintenance) and *Changes*,
         a diff against any earlier version.

After every decision the tab of the next phase opens. The Start tab starts a
run and shows the progress and the whole chat.

The renderers of the existing tabs are passed in by ``app.py`` so the views
look the same and nothing is duplicated. The run itself lives in the
``Orchestrator``: the compiled graph is cached with ``st.cache_resource`` and
the run is selected by ``st.session_state.pl_thread_id``.

This view does not write into the session keys of the standalone tools
(``req_doc``, ``design``, ``code`` ...): they keep their own data.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List

import streamlit as st
from src.ui.components.diagram import show_mermaid

from src.ui.components.diagram import TAB_OPEN_KEY
from src.ui.diff_view import render_changes

from src.agents.p7_maintenance.agent import read_code_from_disk
from src.core.llm import LLMClient
from src.core.state import (
    DeploymentArtefacts,
    DriftReport,
    GeneratedCode,
    PhaseResult,
    MaintenanceRecord,
    ProjectState,
    RequirementsDocument,
    TestResult,
    UMLDiagrams,
)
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
    M1,
    M2,
    M3,
    M4,
    M5,
    MAINTENANCE_PHASES,
    P7,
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
    P7: "P7 Drift check",
    M1: "P7.1 Reproduce",
    M2: "P7.2 Failing test (red)",
    M3: "P7.3 Fix (green)",
    M4: "P7.4 Classify & version",
    M5: "P7.5 Align design",
}

_STATUS_BADGE = {
    "APPROVED": ":green[approved]",
    "SKIPPED": ":gray[skipped]",
    "FAILED": ":red[failed]",
    "AWAITING_REVIEW": ":orange[awaiting review]",
}

START_TAB = "Start"
#: Phase tab -> the graph phases it shows.
PHASE_TABS = {
    "P1 Requirements": (P1,),
    "P2-P3 Design": (P2, P3),
    "P4 Code": (P4,),
    "P5 Tests": (P5_GEN, P5_RUN),
    "P6 Deployment": (P6, P6_VERIFY),
    "P7 Maintenance": (P7, M1, M2, M3, M4, M5),
}
#: Phase tab -> artefacts offered in its "Changes" section.
_CHANGE_FIELDS = {
    "P1 Requirements": ("requirements",),
    "P2-P3 Design": ("design",),
    "P4 Code": ("code",),
    "P5 Tests": ("tests",),
    "P6 Deployment": ("deployment",),
    "P7 Maintenance": ("code", "tests", "design", "requirements"),
}
MAIN_TABS_KEY = "main_tabs"
#: Set after a decision; opens that tab on the next run (before st.tabs exists).
_GOTO_KEY = "pl_goto_tab"


def tab_of_phase(phase: str) -> str:
    """The tab that shows a graph phase; the Start tab once the run is done."""
    for label, phases in PHASE_TABS.items():
        if phase in phases:
            return label
    return START_TAB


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
def _setup() -> Orchestrator:
    st.session_state.setdefault("pl_thread_id", None)
    st.session_state.setdefault("pl_chat", [])
    st.session_state.setdefault("pl_editing", False)

    orch = get_orchestrator()
    orch.llm.use_cache = st.session_state.get("use_cache", True)
    st.session_state.setdefault("pl_docker_allowed", True)
    st.session_state.setdefault("pl_compose_allowed", False)
    orch.allow_docker = st.session_state.pl_docker_allowed
    orch.compose_check = orch.allow_docker and st.session_state.pl_compose_allowed
    return orch


def render_pipeline_tabs(
    renderers: Dict[str, Callable[..., None]],
    extra_tabs: Dict[str, Callable[[], None]] | None = None,
) -> None:
    """The main tab bar: Start, one tab per phase, then ``extra_tabs``.

    Only the open tab runs (``on_change="rerun"``): Mermaid fails in a hidden
    tab, and every phase tab uses the same review widgets.
    """
    orch = _setup()
    extra_tabs = extra_tabs or {}
    goto = st.session_state.pop(_GOTO_KEY, None)
    labels = [START_TAB, *PHASE_TABS, *extra_tabs]
    if goto in labels:
        st.session_state[MAIN_TABS_KEY] = goto
    tabs = st.tabs(labels, key=MAIN_TABS_KEY, on_change="rerun")
    for label, tab in zip(labels, tabs):
        if not tab.open:
            continue
        st.session_state[TAB_OPEN_KEY] = True
        with tab:
            if label == START_TAB:
                _render_start_tab(orch)
            elif label in PHASE_TABS:
                _render_phase_tab(orch, label, renderers)
            else:
                extra_tabs[label]()


def render_pipeline_tab(renderers: Dict[str, Callable[..., None]]) -> None:
    """The pipeline tabs without extra tabs (used by the UI tests)."""
    render_pipeline_tabs(renderers)


_NOT_WAITING_HINT = (
    "This run is not waiting for your review, so there is nothing to approve here. "
    "The last step was probably interrupted, for example by a click while the agents "
    "were working. Press **Start a new pipeline run** below, then start again in the "
    "**Start** tab: describe your idea or load an example in the sidebar."
)


def _render_start_tab(orch: Orchestrator) -> None:
    thread = st.session_state.pl_thread_id
    if thread is None:
        st.header("Start a project")
        _render_start(orch)
        return
    state = orch.get_state(thread)
    finished = orch.is_finished(thread)
    left, right = st.columns([2, 3], gap="large")
    with left:
        st.subheader("Progress")
        _render_progress(state, finished)
        if finished:
            st.success("Pipeline finished. Artefacts were exported on every approval.")
        elif orch.is_waiting(thread):
            st.info(f"Waiting for your review in the **{tab_of_phase(state.current_phase)}** tab.")
        else:
            st.warning(_NOT_WAITING_HINT)
        _reset_button(primary=not finished and not orch.is_waiting(thread))
    with right:
        st.subheader("Chat with the agents")
        _render_chat(height=560)


def _render_phase_tab(
    orch: Orchestrator, label: str, renderers: Dict[str, Callable[..., None]]
) -> None:
    thread = st.session_state.pl_thread_id
    if thread is None:
        st.info("No pipeline run yet. Start one in the **Start** tab.")
        return
    state = orch.get_state(thread)
    finished = orch.is_finished(thread)
    active = state.current_phase in PHASE_TABS[label] and not finished

    left, right = st.columns([2, 3], gap="large")
    with left:
        if active:
            st.caption(f"Project `{state.project_name}` · version `{state.version}`")
            _render_chat()
            _render_controls(orch, thread, state)
        else:
            _render_phase_reports(state, label)
            if finished:
                st.caption("The pipeline is finished.")
            else:
                here = PHASE_LABELS.get(state.current_phase, state.current_phase)
                st.caption(f"Current step: {here}, in the **{tab_of_phase(state.current_phase)}** tab.")
    with right:
        _render_artefacts(label, state, renderers)
        st.divider()
        render_changes(orch.history(thread), _CHANGE_FIELDS[label], key=f"pl_changes_{label}")


def _render_phase_reports(state: ProjectState, label: str) -> None:
    """The agents' last report for each phase of this tab."""
    latest: Dict[str, PhaseResult] = {}
    for result in state.phase_results:
        if result.phase in PHASE_TABS[label]:
            latest[result.phase] = result
    if not latest:
        order = list(PHASE_ORDER)
        first = order.index(PHASE_TABS[label][0])
        done = state.current_phase == DONE
        if done or (state.current_phase in order and order.index(state.current_phase) > first):
            st.info("This run started after this phase: its artefacts were loaded, "
                    "not generated in this run.")
        else:
            st.info("This phase has not been reached yet.")
        return
    for result in latest.values():
        with st.chat_message("assistant"):
            st.markdown(_format_result(result))


# ---------------------------------------------------------------------------
# Start
# ---------------------------------------------------------------------------
def _render_start(orch: Orchestrator) -> None:
    st.checkbox(
        "Allow tests and startup checks in Docker",
        value=st.session_state.pl_docker_allowed,
        key="pl_docker_choice",
        help="Requires Docker Desktop or a running Docker engine. Turn this off to review generated files without running them.",
    )
    st.checkbox(
        "Also check the generated Docker Compose setup",
        value=st.session_state.pl_compose_allowed,
        key="pl_compose_choice",
        disabled=not st.session_state.get("pl_docker_choice", True),
        help="Off by default. After the locked-down check passes, the generated build "
        "runs with network access (base image, pip install), all services must start and "
        "pass their health checks, then everything is removed. Takes minutes.",
    )
    new_col, showcase_col = st.columns(2, gap="large")

    with new_col:
        st.subheader("Build from an idea")
        st.caption("Describe what users should be able to do. The first step drafts requirements for you to review.")
        name = st.text_input("Project name", value="my_new_project", key="pl_project_name")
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
                _run(lambda: orch.new_project(thread, name.strip() or "my_new_project", prompt.strip()),
                     orch, thread, before=0)
                st.rerun()

    with showcase_col:
        st.subheader("Use an example project")
        req = st.session_state.get("req_doc")
        design = st.session_state.get("design")
        project = st.session_state.get("project_name")
        ready = req is not None and design is not None and bool(design.class_diagram)
        if ready:
            st.caption(f"Loaded: `{project}`")
        else:
            st.info("Select an example in the sidebar and click Load to enable these actions.")
        st.caption("Generate fresh Python code from the saved design in a separate project.")
        if st.button("Generate code from design", disabled=not ready, key="pl_start_showcase"):
            thread = _new_thread()
            state = ProjectState(
                project_name=f"{project}_p4_{thread[:12]}",
                current_phase=P4,
                requirements=req.model_copy(deep=True, update={"is_approved": True}),
                design=design.model_copy(deep=True, update={"is_approved": True}),
            )
            _chat("user", f"Start from showcase `{project}` at P4. Save as `{state.project_name}`.")
            _run(lambda: orch.start(thread, state), orch, thread, before=0)
            st.rerun()

        project_dir = _project_dir(orch, project)
        has_code = ready and project_dir is not None and (project_dir / "p4_code").is_dir()
        st.caption(
            "Compare the saved class diagram with the code, then review differences or start a change request."
        )
        if st.button("Start drift check (P7)", disabled=not has_code, key="pl_start_p7"):
            state = _maintenance_state(project, req, design, project_dir)
            thread = _new_thread()
            _chat("user", f"Start the drift check for `{project}` (P7).")
            _run(lambda: orch.start(thread, state), orch, thread, before=0)
            st.rerun()


def _project_dir(orch: Orchestrator, project: str | None) -> Path | None:
    export_dir = orch.nodes.export_dir
    if export_dir is None or not project:
        return None
    return Path(export_dir) / project


def _maintenance_state(project, req, design, project_dir: Path) -> ProjectState:
    """State for a P7 start: approved design, code from disk, last tests and deployment."""
    maintained = project_dir / "p7_maintenance"
    aligned = maintained / "design.json"
    if aligned.is_file():  # an earlier P7 run aligned the diagram
        design = UMLDiagrams.model_validate_json(aligned.read_text(encoding="utf-8"))
    maintained_req = maintained / "p1_requirements" / "requirements.json"
    if maintained_req.is_file():  # requirements updated by a closed change request
        req = RequirementsDocument.model_validate_json(maintained_req.read_text(encoding="utf-8"))
    version, records = "1.0.0", []
    history = maintained / "maintenance.json"
    if history.is_file():
        data = json.loads(history.read_text(encoding="utf-8"))
        version = data.get("version", version)
        records = [MaintenanceRecord.model_validate(r) for r in data.get("records", [])]
    tests_json = project_dir / "p5_tests" / "tests.json"
    deployment_json = project_dir / "p6_deployment" / "deployment.json"
    return ProjectState(
        project_name=project,
        current_phase=P7,
        requirements=req.model_copy(deep=True, update={"is_approved": True}),
        design=design.model_copy(deep=True, update={"is_approved": True}),
        code=GeneratedCode(files=read_code_from_disk(project_dir), is_approved=True),
        tests=(TestResult.model_validate_json(tests_json.read_text(encoding="utf-8"))
               if tests_json.is_file() else TestResult()),
        deployment=(DeploymentArtefacts.model_validate_json(
            deployment_json.read_text(encoding="utf-8"))
            if deployment_json.is_file() else DeploymentArtefacts()),
        version=version,
        maintenance_records=records,
    )


def _new_thread() -> str:
    thread = str(uuid.uuid4())
    # The checkbox only exists on the start screen and Streamlit drops widget
    # state once a widget is gone, so keep the choice in a plain key.
    st.session_state.pl_docker_allowed = st.session_state.get("pl_docker_choice", True)
    st.session_state.pl_compose_allowed = st.session_state.get("pl_compose_choice", False)
    orch = get_orchestrator()
    orch.allow_docker = st.session_state.pl_docker_allowed
    orch.compose_check = orch.allow_docker and st.session_state.pl_compose_allowed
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
        if phase in MAINTENANCE_PHASES and not state.maintenance_records:
            continue  # the maintenance steps only appear once a change request exists
        result = latest.get(phase)
        if phase == state.current_phase and not finished:
            status = result.status if result else "AWAITING_REVIEW"
            badge = _STATUS_BADGE.get(status, status)
            lines.append(f"**> {PHASE_LABELS[phase]}** {badge}")
        elif result is not None:
            lines.append(f"{PHASE_LABELS[phase]} {_STATUS_BADGE.get(result.status, result.status)}")
        else:
            lines.append(f":gray[{PHASE_LABELS[phase]}]")
    st.markdown(f"**Project:** `{state.project_name}` · version `{state.version}`")
    st.markdown("  \n".join(lines))
    docker = "allowed" if st.session_state.get("pl_docker_allowed", True) else "disabled"
    if st.session_state.get("pl_docker_allowed", True) and st.session_state.get("pl_compose_allowed"):
        docker += ", P6 also starts the generated compose file"
    st.caption(f"Docker execution: {docker}")


def _render_chat(height: int = 320) -> None:
    box = st.container(height=height)
    with box:
        if not st.session_state.pl_chat:
            st.caption(
                "No messages yet. When you start a run, your request and the agents' "
                "reports appear here, one message per step."
            )
        for message in st.session_state.pl_chat:
            with st.chat_message(message["role"]):
                st.markdown(message["content"])


def _render_controls(orch: Orchestrator, thread: str, state: ProjectState) -> None:
    if orch.is_finished(thread):
        st.success("Pipeline finished. Artefacts were exported on every approval.")
        _reset_button()
        return
    if not orch.is_waiting(thread):
        st.warning(_NOT_WAITING_HINT)
        _reset_button(primary=True)
        return

    pending = state.pending_review
    phase = state.current_phase
    st.subheader(f"Review · {PHASE_LABELS.get(phase, phase)}")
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
    approve_label = {
        P4: "Approve code & generate tests",
        P5_GEN: (
            "Approve tests & run in Docker" if orch.allow_docker
            else "Approve tests & prepare deployment files"
        ),
        P5_RUN: "Accept test result & prepare deployment files",
        P6: (
            "Approve files & check startup in Docker" if orch.allow_docker
            else "Approve files & check design drift"
        ),
        P6_VERIFY: "Accept deployment result & check design drift",
    }.get(phase, "Approve & continue")
    # An alternative chosen in the design discussion lands in the feedback
    # field; the developer still has to press "Request change" to apply it.
    prefill = st.session_state.pop("pl_feedback_prefill", None)
    if prefill:
        st.session_state["pl_feedback"] = prefill
        st.info("The alternative is in the feedback field. Review it, then press Request change.")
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
        approve = st.form_submit_button(approve_label, type="primary", disabled=failed, width="stretch")
        c1, c2 = st.columns(2)
        change_label = "Retry" if failed else ("Check drift again" if phase == P7 else "Request change")
        change = c1.form_submit_button(change_label)
        edit = c2.form_submit_button("Edit manually", disabled=failed)
        rerun = bugfix = False
        if phase == P5_RUN:
            r1, r2 = st.columns(2)
            rerun = r1.form_submit_button(
                "Run again", help="Run the same tests on the same code again, "
                "e.g. after starting Docker. Nothing is regenerated.")
            bugfix = r2.form_submit_button("Send failures to P4 (bugfix)")
        align_uml = align_code = False
        if phase == P7 and state.drift_detected:
            d1, d2 = st.columns(2)
            align_uml = d1.form_submit_button("Update diagram from code")
            align_code = d2.form_submit_button("Update code from diagram")

    if approve:
        _decide(orch, thread, {"action": "approve", "force": bool(force)},
                f"Approve {PHASE_LABELS.get(phase, phase)}.")
    elif change:
        if not feedback.strip() and not failed and phase != P7:
            st.warning("Describe the change in the feedback field first.")
        else:
            _decide(orch, thread, {"action": "refine", "feedback": feedback},
                    feedback.strip() or "Retry.")
    elif edit:
        st.session_state.pl_editing = True
        st.rerun()
    elif rerun:
        _decide(orch, thread, {"action": "rerun"}, "Run the same tests again.")
    elif bugfix:
        _decide(orch, thread, {"action": "bugfix", "feedback": feedback},
                "Send the failing tests back to P4." + (f" {feedback.strip()}" if feedback.strip() else ""))
    elif align_uml:
        _decide(orch, thread, {"action": "align_uml"}, "Update the class diagram from the code.")
    elif align_code:
        _decide(orch, thread, {"action": "align_code", "feedback": feedback},
                "Update the code from the class diagram.")

    if phase == P7:
        _reload_from_disk_button(orch, thread, state)
        _design_change_form(orch, thread, state)
        _change_request_form(orch, thread)
    _reset_button()


def _design_change_form(orch: Orchestrator, thread: str, state: ProjectState) -> None:
    """A design change after deployment: edit the class diagram, see the drift."""
    if state.design is None:
        return
    with st.expander("Change the class diagram (design change)"):
        st.caption(
            "Edit the Mermaid class diagram. The drift check then lists what the code "
            "is missing; *Update code from diagram* carries the change into the code, "
            "which is tested and deployed again."
        )
        with st.form("pl_design_change"):
            text = st.text_area(
                "Class diagram", value=state.design.class_diagram or "", height=300,
                key=f"pl_class_{len(state.phase_results)}", label_visibility="collapsed",
            )
            if st.form_submit_button("Save diagram and check drift"):
                if text.strip() == (state.design.class_diagram or "").strip():
                    st.warning("The class diagram is unchanged.")
                else:
                    edited = state.design.model_copy(update={"class_diagram": text.strip() + "\n"})
                    _decide(orch, thread,
                            {"action": "edit_design", "edited": edited.model_dump(mode="json")},
                            "Change the class diagram.")


def _change_request_form(orch: Orchestrator, thread: str) -> None:
    """Start the maintenance cycle: Reproduce -> Failing test -> Fix -> Classify -> Align."""
    st.divider()
    st.markdown("**Maintenance: bug report or change request**")
    with st.form("pl_change_request", clear_on_submit=True):
        request = st.text_area(
            "Change request", key="pl_change_request_text", height=110,
            placeholder="e.g. Show an automatic warning for open tasks whose due date has passed.",
            label_visibility="collapsed",
        )
        start = st.form_submit_button("Start maintenance")
    if start:
        if not request.strip():
            st.warning("Describe the bug or the change first.")
        else:
            _decide(orch, thread, {"action": "maintain", "feedback": request.strip()},
                    f"Change request: {request.strip()}")


def _reload_from_disk_button(orch: Orchestrator, thread: str, state: ProjectState) -> None:
    """Demo: the developer edits p4_code/ in the IDE, then P7 re-reads it."""
    project_dir = _project_dir(orch, state.project_name)
    if project_dir is None or not (project_dir / "p4_code").is_dir():
        return
    st.caption(f"Edited the code in `{project_dir / 'p4_code'}`? Re-read it and check again.")
    if st.button("Reload code from disk", key="pl_reload_code"):
        try:
            files = read_code_from_disk(project_dir)
        except OSError as exc:
            st.error(f"Could not read the code: {exc}")
            return
        edited = state.code.model_copy(update={"files": files}).model_dump(mode="json")
        _decide(orch, thread, {"action": "edit", "edited": edited},
                f"Reload the code from `{project_dir / 'p4_code'}`.")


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


def _prefill_feedback(change_request: str) -> None:
    """Hand an alternative from the design discussion to the review form."""
    st.session_state["pl_feedback_prefill"] = change_request
    st.rerun()


def _reset_button(primary: bool = False) -> None:
    """Clear the run. ``primary`` highlights it when it is the only way on."""
    st.divider()
    if st.button("Start a new pipeline run", key="pl_reset",
                 type="primary" if primary else "secondary"):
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
    st.session_state[_GOTO_KEY] = (
        START_TAB if orch.is_finished(thread) else tab_of_phase(state.current_phase)
    )


def _format_result(result: PhaseResult) -> str:
    badge = _STATUS_BADGE.get(result.status, result.status)
    label = PHASE_LABELS.get(result.phase, result.phase)
    return f"**{label}** {badge}\n\n{result.agent_message}"


def _chat(role: str, content: str) -> None:
    st.session_state.pl_chat.append({"role": role, "content": content})


# ---------------------------------------------------------------------------
# Right column
# ---------------------------------------------------------------------------
def _render_artefacts(
    label: str, state: ProjectState, renderers: Dict[str, Callable[..., None]]
) -> None:
    if label == "P1 Requirements":
        if state.requirements.system_requirements or state.requirements.clarification_questions:
            renderers["requirements"](state.requirements, editable=False)
        else:
            st.info("No requirements yet.")
            st.caption(
                "Requirements are drafted in P1 from a short project description. "
                "Start a run in the **Start** tab under *Build from an idea*, answer the "
                "clarifying questions, then approve. Or load an example in the sidebar."
            )
    elif label == "P2-P3 Design":
        if state.design is None:
            st.info("No design yet.")
            return
        renderers["audit"](state.design.consistency_check)
        renderers["design"](state.design)
        if "design_qa" in renderers:
            st.divider()
            at_design_gate = state.current_phase in (P2, P3) and state.pending_review is not None
            renderers["design_qa"](
                state.design,
                state.requirements,
                key=f"pl_{st.session_state.pl_thread_id}",
                on_alternative=_prefill_feedback if at_design_gate else None,
            )
    elif label == "P4 Code":
        if state.code.files:
            renderers["code"](state.code)
        else:
            st.info("No code yet.")
    elif label == "P5 Tests":
        if state.tests.test_files:
            renderers["tests"](state.tests)
        else:
            st.info("No tests yet.")
    elif label == "P6 Deployment":
        _render_container_status(state)
        if state.deployment.dockerfile:
            renderers["deployment"](state.deployment)
        else:
            st.info("No deployment artefacts yet.")
    elif label == "P7 Maintenance":
        views = ["Drift", "Maintenance"]
        default = 1 if state.current_phase in MAINTENANCE_PHASES else 0
        view = st.radio(
            "View", views, index=default, horizontal=True,
            key=f"pl_p7_view_{state.current_phase}", label_visibility="collapsed",
        )
        if view == "Drift":
            _render_drift(state)
        else:
            _render_maintenance(state)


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
    compose = state.deployment.compose_status
    if compose != "not_run":
        label = ":green[started, all services up]" if compose == "passed" else ":red[failed]"
        st.markdown(f"**Generated Dockerfile and compose file:** {label}")
        if state.deployment.compose_log:
            st.code(state.deployment.compose_log, language="text")


def _render_drift(state: ProjectState) -> None:
    report = state.drift_report
    if report is None:
        st.info("No drift check yet. It runs in P7.")
        return
    drift, info = report.drift_items(), report.info_items()
    if drift:
        st.error(f"Drift detected: {len(drift)} difference(s) between class diagram and code.")
    else:
        st.success("No drift: the class diagram and the code match.")
    rows = [
        {
            "severity": item.severity,
            "element": item.kind,
            "where": "code only" if item.direction == "missing_in_uml" else "diagram only",
            "name": f"{item.class_name}.{item.member}" if item.member else item.class_name,
            "location": item.location,
            "detail": item.detail,
        }
        for item in report.items
    ]
    if rows:
        st.dataframe(rows, hide_index=True, width="stretch")
    st.caption(
        f"{len(report.checked_classes)} classes checked. Info items (exceptions, internal "
        f"attributes: {len(info)}) are implementation details and do not count as drift."
    )
    _render_other_diagrams(report)
    if state.design is not None and state.design.class_diagram:
        st.markdown("#### Class diagram")
        try:
            show_mermaid(state.design.class_diagram, height="420px", key="pl_drift_class")
        except Exception as exc:
            st.error(f"Could not render the class diagram: {exc}")
        with st.expander("Show Mermaid source"):
            st.code(state.design.class_diagram, language="mermaid")


def _render_other_diagrams(report: DriftReport) -> None:
    """Sequence and state machine diagram vs code: warnings, not drift."""
    st.markdown("#### Sequence and state machine diagrams")
    warnings = [i for i in report.diagram_items if i.severity == "warning"]
    if warnings:
        st.warning(
            f"{len(warnings)} warning(s): these diagrams name methods or states the code "
            "does not have. Fix the code, or update the diagrams with a change request "
            "(Maintenance: its 'Align design' step refines all seven diagrams)."
        )
    else:
        st.success("Every call in the sequence diagram and every state is found in the code.")
    if report.diagram_items:
        st.dataframe(
            [
                {
                    "severity": item.severity,
                    "element": item.kind,
                    "name": f"{item.class_name}.{item.member}()" if item.member else item.class_name,
                    "location": item.location,
                    "detail": item.detail,
                }
                for item in report.diagram_items
            ],
            hide_index=True,
            width="stretch",
        )
    st.caption(
        "Checked by name: calls in the sequence diagram against the methods of the "
        "class, states against enum values and names in the code. Warnings do not count "
        "as drift, since 'Update diagram from code' repairs only the class diagram. "
        "The activity diagram is prose and is not checked."
    )


def _render_maintenance(state: ProjectState) -> None:
    record = state.current_maintenance
    if record is None:
        st.info("No change request yet. Start one in P7 (Maintenance).")
        return
    st.markdown(f"### {record.id}: {record.summary or record.request}")
    st.caption(f"Status: {record.status} · version {state.version}")
    steps = [
        ("1. Reproduce", bool(record.summary)),
        ("2. Failing test (red)", record.red_confirmed),
        ("3. Fix (green)", record.green_confirmed),
        ("4. Classify & version", bool(record.bump)),
        ("5. Align design", record.status == "closed"),
    ]
    st.markdown("  \n".join(f"{':green[done]' if ok else ':gray[open]'} {label}" for label, ok in steps))

    with st.expander("Request and analysis", expanded=record.status == "reproduced"):
        st.markdown(f"**Request:** {record.request}")
        st.markdown(f"**Expected:** {record.expected_behaviour or '-'}")
        st.markdown(f"**Actual:** {record.actual_behaviour or '-'}")
        for i, step in enumerate(record.reproduction_steps, 1):
            st.markdown(f"{i}. {step}")
    if record.new_test_files:
        with st.expander("New failing test(s)"):
            st.markdown(record.red_run)
            for path, content in sorted(record.new_test_files.items()):
                st.markdown(f"`{path}`")
                st.code(content, language="python")
    if record.fix_summary:
        with st.expander("Fix"):
            st.markdown(f"{record.fix_summary}  \nChanged: {', '.join(record.changed_files) or '-'}")
            st.markdown(record.green_run)
            for path in record.changed_files:
                st.markdown(f"`{path}`")
                st.code(state.code.files.get(path, "(deleted)"), language="python")
    if record.bump:
        st.markdown(
            f"**{record.category}** · **{record.bump}** · "
            f"`{record.version_before}` → `{record.version_after}`"
        )
        st.caption(record.rationale)
        if record.api_changes:
            st.caption("Public API: " + ", ".join(record.api_changes))
    if record.commit_message:
        st.markdown("**Commit message** (you commit design, code and tests together)")
        st.code(record.commit_message, language="text")
        st.markdown("**Changelog entry**")
        st.code(record.changelog_entry, language="markdown")
