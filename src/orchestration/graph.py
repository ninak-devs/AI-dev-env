"""LangGraph state machine for the whole pipeline (Person 3, criterion C4).

Flow::

    P1 -> review -> P2 -> review -> P3 -> review -> P4 -> review
       -> P5_TEST_GENERATION -> review -> P5_TEST_RUN -> review
       -> P6_DEPLOYMENT -> review -> P6_VERIFICATION -> review
       -> P7_DRIFT -> review -> END   (or back to P5 when P7 changed the code)

Maintenance cycle (lecture), started from P7 with ``maintain``::

    P7_REPRODUCE -> P7_FAILING_TEST (must be red) -> P7_FIX (must be green)
       -> P7_CLASSIFY (category + SemVer) -> P7_ALIGN (requirements, diagrams)
       -> P6_VERIFICATION -> P7_DRIFT

Every phase node ends in the same ``review`` node. It pauses the graph with
``interrupt()`` and resumes with a :class:`ReviewDecision`:

- ``approve``  -> next phase (artefact marked approved and exported)
- ``refine``   -> same phase again with feedback (refinement cycle)
- ``edit``     -> artefact replaced by the developer, then reviewed again
- ``bugfix``   -> after P5_TEST_RUN only: failures go back to P4 (bugfix cycle)
- ``rerun``    -> after P5_TEST_RUN only: the same tests run again on the same
  code, e.g. after Docker was not running
- ``align_uml`` / ``align_code`` -> P7 only: repair the drift in one direction,
  then check again. Approving P7 after a code change re-runs tests and
  deployment (maintenance cycle).

Without Docker permission (``allow_docker=False``) the execution steps
P5_TEST_RUN and P6_VERIFICATION are skipped. Each skip is recorded as a
``PhaseResult`` with status ``SKIPPED`` and in the artefact itself
(``tests.execution_skipped``, ``deployment.build_status == "skipped"``).
The demo runs with ``allow_docker=True``.

Usage in Streamlit (later)::

    @st.cache_resource            # one graph + checkpointer per server process
    def get_orchestrator() -> Orchestrator:
        return Orchestrator(LLMClient(), export_dir="showcases")

    orch = get_orchestrator()
    st.session_state.setdefault("thread_id", str(uuid.uuid4()))  # one run per browser session
    orch.llm.use_cache = st.session_state.use_cache                # do NOT key the cache on this

``st.cache_resource`` keeps the compiled graph and the ``InMemorySaver`` alive
across reruns, and the ``thread_id`` in ``st.session_state`` selects the run.
Creating a new Orchestrator (for example by passing ``use_cache`` as a cached
argument) would start with an empty checkpointer and lose the run.

OPEN POINT: ``InMemorySaver`` is lost when the Streamlit server restarts. For the
demo, decide whether to switch to ``SqliteSaver`` (package
``langgraph-checkpoint-sqlite``, pass it as ``checkpointer``).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from pydantic import BaseModel

import src.core.state as state_module
import src.orchestration.nodes as nodes_module
from src.agents.p2_p3_design.agent import DesignAgent
from src.core.state import MaintenanceRecord, PhaseResult, ProjectState, UMLDiagrams
from src.agents.p7_maintenance.maintenance import bump_version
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
    OrchestrationState,
    PhaseNodes,
    ReviewDecision,
)

REVIEW = "review"


# ---------------------------------------------------------------------------
# Checkpoint serialisation
# ---------------------------------------------------------------------------
def make_serializer() -> JsonPlusSerializer:
    """Serializer that explicitly allows our Pydantic state models.

    LangGraph warns when it loads unregistered types from a checkpoint and
    will block them in a future version. Pass the same serializer to a
    SqliteSaver if we switch (``SqliteSaver(conn, serde=make_serializer())``).
    """
    allowed = []
    for module in (state_module, nodes_module):
        for name, obj in vars(module).items():
            if (
                isinstance(obj, type)
                and issubclass(obj, BaseModel)
                and obj.__module__ == module.__name__
            ):
                allowed.append((module.__name__, name))
    return JsonPlusSerializer(allowed_msgpack_modules=allowed)


# ---------------------------------------------------------------------------
# Routing
# ---------------------------------------------------------------------------
def _next_phase(state: OrchestrationState, allow_docker: bool) -> str:
    """Phase after an approval. Execution steps need Docker permission."""
    phase = state.current_phase
    if phase == P7:
        # Code changed during maintenance: test and deploy it again.
        return P5_GEN if state.p7_code_changed else END
    following = {
        P1: P2,
        P2: P3,
        P3: P4,
        P4: P5_GEN,
        P5_GEN: P5_RUN if allow_docker else P6,
        P5_RUN: P6,
        P6: P6_VERIFY if allow_docker else P7,
        P6_VERIFY: P7,
        M1: M2,
        M2: M3,
        M3: M4,
        M4: M5,
        # Tests already ran green in M3. The changed code needs a fresh
        # deployment: regenerate it (P6), verify it, then the drift check.
        M5: P6,
    }
    return following[phase]


#: Execution step jumped over after approving this phase when Docker is off.
_SKIPPED_WITHOUT_DOCKER = {P5_GEN: P5_RUN, P6: P6_VERIFY}

#: Where 'refine' goes. Execution steps re-generate their inputs.
_REFINE_TARGET = {P5_RUN: P5_GEN, P6_VERIFY: P6}


def _entry(state: OrchestrationState) -> str:
    """Start at the phase stored in the state (P1 for a new project).

    This lets a loaded showcase with approved P1 to P3 start directly at P4.
    """
    return state.current_phase if state.current_phase in PHASE_ORDER else P1


def build_graph(nodes: PhaseNodes) -> StateGraph:
    """Assemble the (uncompiled) graph."""
    graph = StateGraph(OrchestrationState)

    for name, node in nodes.as_dict().items():
        graph.add_node(name, node)
        graph.add_edge(name, REVIEW)

    def review(state: OrchestrationState) -> Command:
        # Everything before interrupt() runs again on resume, so keep it pure.
        raw = interrupt(state.pending_review.model_dump() if state.pending_review else {})
        decision = ReviewDecision.model_validate(raw)
        return _handle_decision(state, decision, nodes)

    graph.add_node(REVIEW, review, destinations=(*PHASE_ORDER, REVIEW, END))
    graph.add_conditional_edges(START, _entry, PHASE_ORDER)
    return graph


def approval_blocker(state: ProjectState) -> Optional[str]:
    """Why approving the current phase needs an explicit override, if at all.

    A failed check must not pass silently: open clarifying questions, a design
    audit with issues, code or deployment artefacts with validation issues, red
    tests and a failed container verification all need ``force=True``.
    """
    phase = state.current_phase
    if phase == P1 and state.requirements.unanswered_questions():
        return "Clarifying questions are still open."
    audit = state.design.consistency_check if state.design is not None else None
    if phase == P3 and audit is not None and not audit.is_consistent:
        count = len(audit.issues_found)
        return (f"The design audit found {count} issue(s). Refine the design, or approve "
                "it for code generation anyway.")
    if phase == P4 and state.code.validation_issues:
        count = len(state.code.validation_issues)
        return (f"The code does not match the class diagram ({count} issue(s)). Request "
                "changes, or approve it anyway.")
    if phase == P6 and state.deployment.validation_issues:
        count = len(state.deployment.validation_issues)
        return (f"The deployment artefacts failed validation ({count} issue(s)); the "
                "container check would refuse to build them. Refine them, or approve anyway.")
    if phase == P5_RUN and not state.tests.passed:
        return "The test run did not pass."
    if phase == P6_VERIFY and state.deployment.build_status != "built":
        return f"The container verification did not succeed ({state.deployment.build_status})."
    if phase == P6_VERIFY and state.deployment.compose_status == "failed":
        return ("The generated Dockerfile and compose file did not start with docker compose. "
                "Refine them, or approve anyway.")
    if phase == P7 and state.drift_detected:
        return "Drift between class diagram and code remains."
    record = state.current_maintenance
    if phase == M2 and record is not None and not record.red_confirmed:
        return "The new tests do not fail against the current code: the issue is not reproduced."
    if phase == M3 and record is not None and not record.green_confirmed:
        return "The test suite is not confirmed green after the fix."
    return None


def _reject(state: OrchestrationState, reason: str) -> Command:
    """Stay at the review gate and tell the developer why."""
    pending = state.pending_review or PhaseResult(phase=state.current_phase)
    note = pending.model_copy(
        update={"agent_message": f"Not possible: {reason}\n\n{pending.agent_message}"}
    )
    return Command(update={"pending_review": note}, goto=REVIEW)


def _handle_decision(
    state: OrchestrationState, decision: ReviewDecision, nodes: PhaseNodes
) -> Command:
    phase = state.current_phase
    failed = state.pending_review is not None and state.pending_review.status == "FAILED"

    if decision.action == "approve":
        if failed:
            return _reject(state, "a failed phase cannot be approved. Use 'refine' to retry.")
        blocker = approval_blocker(state)
        if blocker and not decision.force:
            return _reject(state, f"{blocker} Fix it or approve with force=True.")
        target = _next_phase(state, nodes.allow_docker)
        skipped = None if nodes.allow_docker else _SKIPPED_WITHOUT_DOCKER.get(phase)
        update = nodes.approve(state, skipped_next=skipped)
        if phase == P7:
            update["p7_code_changed"] = False
        if target == END:
            update["current_phase"] = DONE
        return Command(update=update, goto=target)

    if decision.action == "refine":
        feedback = decision.feedback.strip()
        if not (feedback or decision.answers or failed or phase == P7):
            return _reject(state, "'refine' needs feedback or answers.")
        update: Dict[str, Any] = {
            "human_feedback": feedback or state.human_feedback,
            "review_answers": dict(decision.answers),
        }
        return Command(update=update, goto=_REFINE_TARGET.get(phase, phase))

    if decision.action == "edit":
        if decision.edited is None:
            return _reject(state, "'edit' needs the edited artefact.")
        field, model = ARTEFACT_OF_PHASE[phase]
        try:
            artefact = model.model_validate(decision.edited)
        except Exception as exc:  # pydantic ValidationError
            return _reject(state, f"the edited {field} is not valid: {exc}")
        if phase in MAINTENANCE_PHASES:
            # e.g. the developer overrides category or SemVer bump in step 4.
            if artefact.bump and artefact.version_before:
                artefact.version_after = bump_version(artefact.version_before, artefact.bump)
            edited = PhaseResult(
                phase=phase,
                changed_artefacts=["maintenance"],
                agent_message=f"The developer edited {artefact.id} manually.",
                review_prompt="Approve the edited record or request changes.",
            )
            return Command(
                update={
                    "maintenance_records": [*state.maintenance_records[:-1], artefact],
                    "pending_review": edited,
                    "phase_results": [*state.phase_results, edited],
                },
                goto=REVIEW,
            )
        if hasattr(artefact, "is_approved"):
            artefact.is_approved = False
        if phase == P7:
            # New code (e.g. re-read from disk after a manual change): check
            # the drift again right away; the code must be re-tested later.
            return Command(
                update={field: artefact, "p7_code_changed": True, "p7_action": ""},
                goto=P7,
            )
        edited = PhaseResult(
            phase=phase,
            changed_artefacts=[field],
            agent_message=f"The developer edited the {field} manually.",
            review_prompt="Approve the edited version or request changes.",
        )
        return Command(
            update={
                field: artefact,
                "pending_review": edited,
                "phase_results": [*state.phase_results, edited],
            },
            goto=REVIEW,
        )

    if decision.action == "maintain":
        if phase != P7:
            return _reject(state, "a change request can only be started in P7.")
        request = decision.feedback.strip()
        if not request:
            return _reject(state, "describe the bug or change request in the feedback.")
        record = MaintenanceRecord(
            id=f"CR-{len(state.maintenance_records) + 1}",
            request=request,
            version_before=state.version,
        )
        return Command(
            update={
                "maintenance_records": [*state.maintenance_records, record],
                "human_feedback": None,
            },
            goto=M1,
        )

    if decision.action == "edit_design":
        # A design change after deployment: P7 shows the drift it causes and
        # the developer carries it into the code with 'align_code'.
        if phase != P7:
            return _reject(state, "'edit_design' is only available in P7.")
        if decision.edited is None:
            return _reject(state, "'edit_design' needs the edited design.")
        try:
            design = UMLDiagrams.model_validate(decision.edited)
        except Exception as exc:  # pydantic ValidationError
            return _reject(state, f"the edited design is not valid: {exc}")
        design = DesignAgent.recheck_after_change(
            design.model_copy(update={"is_approved": False}),
            "the developer edited the design in P7",
        )
        return Command(update={"design": design, "p7_action": "edit_design"}, goto=P7)

    if decision.action in ("align_uml", "align_code"):
        if phase != P7:
            return _reject(state, f"'{decision.action}' is only available in P7.")
        if not state.drift_detected:
            return _reject(state, "there is no drift to repair.")
        return Command(
            update={"p7_action": decision.action, "human_feedback": decision.feedback.strip() or None},
            goto=P7,
        )

    if decision.action == "rerun":
        if phase != P5_RUN:
            return _reject(state, "'rerun' is only available after a test run.")
        return Command(goto=P5_RUN)

    # bugfix
    if phase != P5_RUN:
        return _reject(state, "'bugfix' is only available after a test run.")
    failures = "\n".join(f"- {line}" for line in state.tests.failures) or "(none reported)"
    feedback = (
        "The reviewed test suite fails. Fix the implementation, keep the class "
        f"diagram names.\nFailing tests:\n{failures}"
    )
    if decision.feedback.strip():
        feedback += f"\nDeveloper note: {decision.feedback.strip()}"
    return Command(update={"human_feedback": feedback}, goto=P4)


# ---------------------------------------------------------------------------
# Public API for the UI and the CLI
# ---------------------------------------------------------------------------
class Orchestrator:
    """Compiled graph plus checkpointer. One instance serves many runs (threads)."""

    def __init__(
        self,
        llm_client: Any | None = None,
        *,
        allow_docker: bool = False,
        export_dir: str | Path | None = None,
        checkpointer: Any | None = None,
        sandbox: Any | None = None,
    ) -> None:
        self.nodes = PhaseNodes(
            llm_client, allow_docker=allow_docker, export_dir=export_dir, sandbox=sandbox
        )
        self.checkpointer = checkpointer or InMemorySaver(serde=make_serializer())
        self.graph = build_graph(self.nodes).compile(checkpointer=self.checkpointer)

    @property
    def llm(self) -> Any:
        return self.nodes.llm

    @property
    def allow_docker(self) -> bool:
        return self.nodes.allow_docker

    @allow_docker.setter
    def allow_docker(self, value: bool) -> None:
        # Read at every node run and approval, so a UI toggle applies to the
        # next step without rebuilding the graph (which would lose the runs).
        self.nodes.allow_docker = bool(value)

    @property
    def compose_check(self) -> bool:
        return self.nodes.compose_check

    @compose_check.setter
    def compose_check(self, value: bool) -> None:
        """P6 verification also starts the generated compose file (opt-in)."""
        self.nodes.compose_check = bool(value)

    @staticmethod
    def _config(thread_id: str) -> Dict[str, Any]:
        return {"configurable": {"thread_id": thread_id}}

    # -- running -----------------------------------------------------------
    def new_project(self, thread_id: str, project_name: str, raw_prompt: str) -> ProjectState:
        """Start a fresh run at P1 from a one-line description."""
        state = ProjectState(project_name=project_name, current_phase=P1)
        state.requirements.raw_prompt = raw_prompt
        return self.start(thread_id, state)

    def start(self, thread_id: str, state: ProjectState) -> ProjectState:
        """Start a run from any state. ``state.current_phase`` picks the entry node."""
        initial = OrchestrationState.model_validate(state.model_dump())
        self.graph.invoke(initial, self._config(thread_id))
        return self.get_state(thread_id)

    def resume(self, thread_id: str, decision: ReviewDecision | Dict[str, Any]) -> ProjectState:
        """Continue a paused run with the developer's decision."""
        if isinstance(decision, dict):
            decision = ReviewDecision.model_validate(decision)
        self.graph.invoke(Command(resume=decision.model_dump()), self._config(thread_id))
        return self.get_state(thread_id)

    # -- inspection --------------------------------------------------------
    def get_state(self, thread_id: str) -> ProjectState:
        snapshot = self.graph.get_state(self._config(thread_id))
        return ProjectState.model_validate(dict(snapshot.values))

    def history(self, thread_id: str) -> List[ProjectState]:
        """Every saved state of a run, oldest first (for the "what changed" view)."""
        states = []
        for snapshot in self.graph.get_state_history(self._config(thread_id)):
            if snapshot.values:
                states.append(ProjectState.model_validate(dict(snapshot.values)))
        return list(reversed(states))

    def pending_review(self, thread_id: str) -> Optional[PhaseResult]:
        """The report the developer has to decide on, or None."""
        if not self.is_waiting(thread_id):
            return None
        return self.get_state(thread_id).pending_review

    def is_waiting(self, thread_id: str) -> bool:
        snapshot = self.graph.get_state(self._config(thread_id))
        return bool(snapshot.interrupts)

    def is_finished(self, thread_id: str) -> bool:
        snapshot = self.graph.get_state(self._config(thread_id))
        return not snapshot.next and snapshot.values.get("current_phase") == DONE
