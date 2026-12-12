"""Phase adapters for the LangGraph orchestration (Person 3).

Each node wraps one of the existing agents without changing it:

1. read the inputs from the graph state,
2. call the agent (generate, or refine when the developer gave feedback),
3. write the artefact back and attach a uniform :class:`PhaseResult`.

The graph itself (review gate, routing, cycles) lives in ``graph.py``.

Phase ids double as node names. P5 and P6 are split into a generation step
and an execution step, because running tests and building containers need a
separate approval (Docker execution) after the developer has reviewed the
generated files. This mirrors the approval gates Person 2 built in the UI.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from src.agents.p1_requirements.agent import RequirementsAgent
from src.agents.p2_p3_design.agent import DesignAgent
from src.agents.p2_p3_design.exporter import export_left_wing_artefacts, save_state
from src.agents.p4_codegen.agent import CodeGenerationAgent, validate_against_design
from src.agents.p4_codegen.exporter import (
    export_code_artefacts,
    export_deployment_artefacts,
    export_test_artefacts,
)
from src.agents.p5_testing.agent import TestingAgent
from src.agents.p5_testing.sandbox import SandboxRunner
from src.agents.p6_deployment.agent import DeploymentAgent
from src.agents.p7_maintenance.agent import (
    MaintenanceAgent,
    export_maintenance_artefacts,
    export_maintenance_change,
    recheck,
)
from src.agents.p7_maintenance.drift import align_uml, format_report
from src.agents.p7_maintenance.maintenance import (
    CATEGORIES,
    MaintenanceWorkflow,
    api_rule,
    bump_version,
    changelog_entry,
    commit_message,
    max_bump,
    new_test_failures,
)
from src.core.llm import LLMClient
from src.core.state import (
    DeploymentArtefacts,
    GeneratedCode,
    MaintenanceRecord,
    PhaseResult,
    ProjectState,
    RequirementsDocument,
    TestResult,
    UMLDiagrams,
)

# ---------------------------------------------------------------------------
# Phase ids (also the node names in the graph)
# ---------------------------------------------------------------------------
P1 = "P1_REQUIREMENTS"
P2 = "P2_DESIGN"
P3 = "P3_REFINEMENT"
P4 = "P4_CODE"
P5_GEN = "P5_TEST_GENERATION"
P5_RUN = "P5_TEST_RUN"
P6 = "P6_DEPLOYMENT"
P6_VERIFY = "P6_VERIFICATION"
P7 = "P7_DRIFT"
# Maintenance cycle (lecture): Reproduce -> Failing test -> Fix -> Classify -> Align
M1 = "P7_REPRODUCE"
M2 = "P7_FAILING_TEST"
M3 = "P7_FIX"
M4 = "P7_CLASSIFY"
M5 = "P7_ALIGN"
MAINTENANCE_PHASES: List[str] = [M1, M2, M3, M4, M5]
DONE = "DONE"

PHASE_ORDER: List[str] = [P1, P2, P3, P4, P5_GEN, P5_RUN, P6, P6_VERIFY, P7, *MAINTENANCE_PHASES]

#: Which ProjectState field holds the artefact a phase produces, and its model.
#: Used for manual edits by the developer.
ARTEFACT_OF_PHASE: Dict[str, tuple[str, type[BaseModel]]] = {
    P1: ("requirements", RequirementsDocument),
    P2: ("design", UMLDiagrams),
    P3: ("design", UMLDiagrams),
    P4: ("code", GeneratedCode),
    P5_GEN: ("tests", TestResult),
    P5_RUN: ("tests", TestResult),
    P6: ("deployment", DeploymentArtefacts),
    P6_VERIFY: ("deployment", DeploymentArtefacts),
    P7: ("code", GeneratedCode),
    **{phase: ("current_maintenance", MaintenanceRecord) for phase in MAINTENANCE_PHASES},
}


# ---------------------------------------------------------------------------
# Graph state and review input
# ---------------------------------------------------------------------------
class OrchestrationState(ProjectState):
    """ProjectState plus transient input from the last review decision.

    Kept out of ``src/core/state.py`` because it only matters while the graph
    runs. ``ProjectState.model_validate`` ignores the extra field.
    """

    review_answers: Dict[str, str] = Field(default_factory=dict)
    #: Last P7 action: "", "align_uml", "align_code" or "edit_design".
    p7_action: str = ""
    #: True once P7 changed the code; approving P7 then re-runs tests and deployment.
    p7_code_changed: bool = False


class ReviewDecision(BaseModel):
    """What the developer sends back at a review gate.

    - ``approve``: accept the artefact and continue with the next phase.
    - ``refine``: run the same phase again with ``feedback`` (and, in P1,
      ``answers`` to the clarifying questions).
    - ``edit``: replace the artefact with ``edited`` (a JSON dict of the
      artefact model) and review it again.
    - ``bugfix``: only after P5_TEST_RUN, send the failures back to P4.
    - ``rerun``: only after P5_TEST_RUN, run the same tests on the same code
      again (e.g. after Docker was not running); no LLM call.
    - ``align_uml``: only in P7, update the class diagram from the code.
    - ``align_code``: only in P7, update the code from the class diagram (LLM).
    - ``maintain``: only in P7, start a change request (``feedback`` = the
      bug report or change request) through the five maintenance steps.
    - ``edit_design``: only in P7, replace the design with ``edited`` (a
      design change, typically to the class diagram) and check the drift;
      ``align_code`` then carries the change into the code.

    In P7, ``edit`` replaces the code (for example re-read from disk after a
    manual change in the IDE) and runs the drift check again.
    """

    action: Literal[
        "approve", "refine", "edit", "bugfix", "rerun", "align_uml", "align_code",
        "maintain", "edit_design",
    ]
    feedback: str = ""
    answers: Dict[str, str] = Field(default_factory=dict)
    edited: Optional[Dict[str, Any]] = None
    #: Approve despite a blocker: open P1 questions, red tests or a failed
    #: container verification (see ``graph.approval_blocker``).
    force: bool = False


# ---------------------------------------------------------------------------
# Feedback for agents that have no refine method (P4 to P6)
# ---------------------------------------------------------------------------
class _FeedbackClient:
    """LLM proxy that appends developer feedback to every user prompt.

    P4, P5 and P6 only offer ``generate`` methods. Instead of changing them,
    the adapter hands them this proxy, so the regeneration sees the feedback.
    The cache key includes the prompt, so feedback never hits a stale entry.
    """

    def __init__(self, inner: Any, feedback: str) -> None:
        self.inner = inner
        self.feedback = feedback.strip()

    def call_structured(self, system_prompt, user_prompt, response_model, **kwargs):
        user_prompt = (
            f"{user_prompt}\n\n"
            "Developer feedback on the previous version. Apply it:\n"
            f'"""\n{self.feedback}\n"""'
        )
        return self.inner.call_structured(
            system_prompt, user_prompt, response_model, **kwargs
        )


# ---------------------------------------------------------------------------
# Nodes
# ---------------------------------------------------------------------------
class PhaseNodes:
    """Holds the shared dependencies and exposes one callable per phase."""

    def __init__(
        self,
        llm_client: Any | None = None,
        *,
        allow_docker: bool = False,
        export_dir: str | Path | None = None,
        sandbox: Any | None = None,
    ) -> None:
        self.llm = llm_client or LLMClient()
        self.allow_docker = allow_docker
        #: P6 verification also starts the generated compose file (needs network).
        self.compose_check = False
        self.export_dir = Path(export_dir) if export_dir else None
        self.sandbox = sandbox

    # -- helpers -----------------------------------------------------------
    def _client(self, state: OrchestrationState) -> Any:
        if state.human_feedback and state.human_feedback.strip():
            return _FeedbackClient(self.llm, state.human_feedback)
        return self.llm

    def _testing_agent(self, client: Any) -> TestingAgent:
        if self.sandbox is not None:
            return TestingAgent(llm_client=client, sandbox=self.sandbox)
        return TestingAgent(llm_client=client)

    @staticmethod
    def report(
        state: ProjectState,
        phase: str,
        *,
        changed: List[str],
        message: str,
        prompt: str,
        status: str = "AWAITING_REVIEW",
    ) -> PhaseResult:
        return PhaseResult(
            phase=phase,
            status=status,
            changed_artefacts=changed,
            agent_message=message,
            review_prompt=prompt,
        )

    @staticmethod
    def _finish(state: OrchestrationState, result: PhaseResult, **artefacts) -> Dict[str, Any]:
        """State update shared by all nodes: artefacts, report, cleared input."""
        return {
            **artefacts,
            "current_phase": result.phase,
            "pending_review": result,
            "phase_results": [*state.phase_results, result],
            "human_feedback": None,
            "review_answers": {},
        }

    def _guard(
        self, phase: str, body: Callable[[OrchestrationState], Dict[str, Any]]
    ) -> Callable[[OrchestrationState], Dict[str, Any]]:
        """Turn an agent error into a FAILED report instead of crashing the graph.

        The developer can then retry with ``refine`` (optionally with feedback).
        """

        def node(state: OrchestrationState) -> Dict[str, Any]:
            try:
                return body(state)
            except Exception as exc:  # LLMError, ValueError, Docker errors ...
                result = self.report(
                    state,
                    phase,
                    changed=[],
                    message=f"{phase} failed: {type(exc).__name__}: {exc}",
                    prompt="Retry with 'refine' (optionally with feedback).",
                    status="FAILED",
                )
                update = self._finish(state, result)
                # Keep the feedback so a plain retry uses it again.
                update["human_feedback"] = state.human_feedback
                return update

        node.__name__ = phase
        return node

    def as_dict(self) -> Dict[str, Callable[[OrchestrationState], Dict[str, Any]]]:
        """Node name -> guarded callable, in pipeline order."""
        bodies = {
            P1: self._p1,
            P2: self._p2,
            P3: self._p3,
            P4: self._p4,
            P5_GEN: self._p5_generate,
            P5_RUN: self._p5_run,
            P6: self._p6,
            P6_VERIFY: self._p6_verify,
            P7: self._p7,
            M1: self._m_reproduce,
            M2: self._m_failing_test,
            M3: self._m_fix,
            M4: self._m_classify,
            M5: self._m_align,
        }
        return {phase: self._guard(phase, body) for phase, body in bodies.items()}

    # -- P1 ----------------------------------------------------------------
    def _p1(self, state: OrchestrationState) -> Dict[str, Any]:
        agent = RequirementsAgent(self.llm)
        current = state.requirements
        is_fresh = not (current.system_requirements or current.clarification_questions)

        if is_fresh:
            doc = agent.analyze_initial_prompt(current.raw_prompt)
        else:
            doc = current.model_copy(deep=True)
            if state.review_answers:
                doc = agent.incorporate_answers(doc, state.review_answers)
            if state.human_feedback:
                doc = agent.refine_requirements(doc, state.human_feedback)
        doc.is_approved = False

        open_questions = doc.unanswered_questions()
        message = (
            f"{len(doc.user_requirements)} user requirements, "
            f"{len(doc.system_requirements)} system requirements, "
            f"{len(doc.non_functional_requirements)} NFRs. "
            f"Open clarifying questions: {len(open_questions)}."
        )
        prompt = (
            "Answer the open questions ('refine' with answers) or approve anyway."
            if open_questions
            else "Approve the requirements or request changes."
        )
        result = self.report(state, P1, changed=["requirements"], message=message, prompt=prompt)
        return self._finish(state, result, requirements=doc)

    # -- P2 ----------------------------------------------------------------
    def _p2(self, state: OrchestrationState) -> Dict[str, Any]:
        agent = DesignAgent(self.llm)
        if state.design is not None and state.human_feedback:
            design = agent.refine_design(state.design, state.requirements, state.human_feedback)
        else:
            design = agent.generate_initial_design(state.requirements)

        result = self.report(
            state,
            P2,
            changed=["design"],
            message=_design_summary(design),
            prompt="Review the seven diagrams. Approve to run the P3 audit, or request changes.",
        )
        return self._finish(state, result, design=design)

    # -- P3 ----------------------------------------------------------------
    def _p3(self, state: OrchestrationState) -> Dict[str, Any]:
        if state.design is None:
            raise ValueError("P3 needs a design from P2.")
        agent = DesignAgent(self.llm)
        design = state.design.model_copy(deep=True)
        if state.human_feedback:
            design = agent.refine_design(design, state.requirements, state.human_feedback)
        design.consistency_check = agent.self_review_design(design, state.requirements)
        design.is_approved = False

        result = self.report(
            state,
            P3,
            changed=["design"],
            message=_design_summary(design),
            prompt="Approve the design for code generation, or request a refinement.",
        )
        return self._finish(state, result, design=design)

    # -- P4 ----------------------------------------------------------------
    def _p4(self, state: OrchestrationState) -> Dict[str, Any]:
        code = CodeGenerationAgent(self._client(state)).generate_code(
            state.requirements, state.design
        )
        issues = code.validation_issues
        message = f"{len(code.files)} files generated. " + (
            "Structural validation passed."
            if code.validation_ok
            else f"Validation issues ({len(issues)}): " + "; ".join(issues[:5])
        )
        result = self.report(
            state,
            P4,
            changed=["code"],
            message=message,
            prompt="Review the code. Approve to generate tests, or request changes.",
        )
        return self._finish(state, result, code=code)

    # -- P5 ----------------------------------------------------------------
    def _p5_generate(self, state: OrchestrationState) -> Dict[str, Any]:
        existing = state.tests.test_files
        if existing and not state.human_feedback:
            # Bugfix cycle: keep the reviewed suite, the fix must satisfy it.
            tests = TestResult(test_files=dict(existing))
            message = f"Reusing the reviewed test suite ({len(existing)} files)."
        else:
            tests = self._testing_agent(self._client(state)).generate_and_test(
                state.requirements,
                state.code,
                allow_execution=False,
                run_tests=False,
                design=state.design,
            )
            message = f"{len(tests.test_files)} test files generated."

        run_hint = (
            "Approve to run them in the Docker sandbox."
            if self.allow_docker
            else "Approve to continue to deployment (Docker execution is disabled, "
            "the tests are not run)."
        )
        result = self.report(
            state,
            P5_GEN,
            changed=["tests"],
            message=message,
            prompt=f"Review the tests. {run_hint}",
        )
        return self._finish(state, result, tests=tests)

    def _p5_run(self, state: OrchestrationState) -> Dict[str, Any]:
        # Self-healing may rewrite the code in place, so work on a copy.
        code = state.code.model_copy(deep=True)
        tests = self._testing_agent(self.llm).generate_and_test(
            state.requirements,
            code,
            allow_execution=self.allow_docker,
            design=state.design,
            reviewed_tests=state.tests.test_files,
        )
        changed = ["tests"]
        if code.files != state.code.files:
            changed.append("code")

        if tests.execution_skipped:
            message = f"Test run skipped: {tests.skip_reason}"
        else:
            verdict = "passed" if tests.passed else "FAILED"
            message = (
                f"Tests {verdict}. Coverage {tests.coverage_percent:.0f}%. "
                f"Self-healing attempts: {tests.retry_count}."
            )
            if tests.failures:
                message += " Failures: " + "; ".join(tests.failures[:5])
        if "code" in changed:
            message += " Self-healing changed the source code, review it before approving."

        result = self.report(
            state,
            P5_RUN,
            changed=changed,
            message=message,
            prompt=(
                "Approve to continue to deployment, 'bugfix' to send the failures "
                "back to P4, or 'refine' to regenerate the tests."
            ),
        )
        return self._finish(state, result, tests=tests, code=code)

    # -- P6 ----------------------------------------------------------------
    def _p6(self, state: OrchestrationState) -> Dict[str, Any]:
        deployment = DeploymentAgent(self._client(state)).generate_deployment(
            state.requirements, state.code, design=state.design
        )
        message = f"Deployment artefacts: {deployment.build_status}." + (
            ""
            if deployment.validation_ok
            else " Issues: " + "; ".join(deployment.validation_issues[:5])
        )
        run_hint = (
            "Approve to build and health-check the container."
            if self.allow_docker
            else "Approve to finish (Docker execution is disabled, verification is skipped)."
        )
        result = self.report(
            state,
            P6,
            changed=["deployment"],
            message=message,
            prompt=f"Review Dockerfile, compose file and scripts. {run_hint}",
        )
        return self._finish(state, result, deployment=deployment)

    def _p6_verify(self, state: OrchestrationState) -> Dict[str, Any]:
        agent = DeploymentAgent(
            self.llm, allow_execution=self.allow_docker, compose=self.compose_check
        )
        deployment = agent.build_and_verify(state.code, state.deployment.model_copy(deep=True))
        log_tail = "\n".join(deployment.build_log.strip().splitlines()[-5:])
        message = f"Verification: {deployment.build_status}.\n{log_tail}".strip()
        if deployment.compose_status != "not_run":
            message += (
                f"\n\nGenerated Dockerfile and compose file (docker compose): "
                f"{deployment.compose_status}.\n{deployment.compose_log}"
            ).rstrip()
        elif self.compose_check and deployment.build_status == "built":
            message += "\n\nThe docker compose start did not run."
        result = self.report(
            state,
            P6_VERIFY,
            changed=["deployment"],
            message=message,
            prompt="Approve to finish the pipeline, or 'refine' to regenerate the artefacts.",
        )
        return self._finish(state, result, deployment=deployment)

    # -- P7 ----------------------------------------------------------------
    def _p7(self, state: OrchestrationState) -> Dict[str, Any]:
        """Drift check, optionally after a repair in one of the two directions."""
        if state.design is None:
            raise ValueError("P7 needs a design with a class diagram.")
        design = state.design
        code = state.code
        changed: List[str] = ["drift_report"]
        notes = ""

        if state.p7_action == "align_uml":
            before = recheck(design, code)
            design = design.model_copy(
                deep=True,
                update={
                    "class_diagram": align_uml(design.class_diagram or "", before, code.files),
                    "is_approved": False,
                },
            )
            design = DesignAgent.recheck_after_change(
                design, "the class diagram was aligned to the code"
            )
            changed.append("design")
            notes = (
                f"Class diagram updated from the code ({len(before.drift_items())} change(s)). "
                "Other diagrams are not updated automatically. "
                f"Design audit: {_audit_summary(design)}."
            )
        elif state.p7_action == "align_code":
            before = recheck(design, code)
            code, model_note = MaintenanceAgent(self._client(state)).repair_code(
                design, code, before
            )
            changed.append("code")
            notes = f"Code updated from the class diagram. {model_note}".strip()
        elif state.p7_action == "edit_design":
            changed.append("design")
            notes = (
                "The developer changed the design. 'Update code from diagram' carries "
                "the change into the code; the other diagrams are not updated."
            )

        # The code may come from disk or a repair: give it a current P4 check.
        code = validate_against_design(code, design)
        report = recheck(design, code)
        message = format_report(report)
        if notes:
            message = f"{notes}\n\n{message}"
        prompt = (
            "Update the diagram from the code, update the code from the diagram, "
            "or approve despite the drift."
            if report.has_drift
            else "Approve to finish"
            + (" (the changed code is tested and deployed again)." if (
                state.p7_code_changed or "code" in changed) else ".")
        )
        result = self.report(state, P7, changed=changed, message=message, prompt=prompt)
        update = self._finish(state, result, design=design, code=code)
        update.update(
            drift_report=report,
            drift_detected=report.has_drift,
            p7_action="",
            p7_code_changed=state.p7_code_changed or "code" in changed,
        )
        return update

    # -- P7 maintenance cycle ----------------------------------------------
    def _record(self, state: OrchestrationState) -> MaintenanceRecord:
        record = state.current_maintenance
        if record is None:
            raise ValueError("No change request in progress. Start one in P7.")
        return record

    def _all_tests(self, state: OrchestrationState, record: MaintenanceRecord) -> Dict[str, str]:
        return {**state.tests.test_files, **record.new_test_files}

    def _runner(self) -> Any:
        runner = self.sandbox or SandboxRunner()
        runner.allow_execution = True
        return runner

    def _store(self, state: OrchestrationState, record: MaintenanceRecord) -> List[MaintenanceRecord]:
        return [*state.maintenance_records[:-1], record]

    def _m_reproduce(self, state: OrchestrationState) -> Dict[str, Any]:
        record = MaintenanceWorkflow(self._client(state)).reproduce(
            self._record(state), state.requirements, state.design, state.code.files
        )
        steps = "\n".join(f"{i}. {s}" for i, s in enumerate(record.reproduction_steps, 1))
        message = (
            f"{record.id}: {record.summary}\n\n"
            f"Affected: {', '.join(record.affected_requirements + record.affected_classes) or '-'}\n"
            f"Expected: {record.expected_behaviour}\nActual: {record.actual_behaviour}\n"
            f"Steps:\n{steps}\nPreliminary category: {record.category or '-'}"
        )
        result = self.report(state, M1, changed=["maintenance"], message=message,
                             prompt="Approve the analysis to write a failing test, or correct it.")
        return self._finish(state, result, maintenance_records=self._store(state, record))

    def _m_failing_test(self, state: OrchestrationState) -> Dict[str, Any]:
        record = self._record(state)
        new_tests = MaintenanceWorkflow(self._client(state)).write_failing_tests(
            record, state.code.files, state.tests.test_files
        )
        record = record.model_copy(update={"new_test_files": new_tests})
        if self.allow_docker:
            outcome = self._runner().run(state.code.files, self._all_tests(state, record))
            own = new_test_failures(outcome.failures, new_tests, state.tests.test_files)
            red = outcome.executed and not outcome.passed and bool(own)
            if not outcome.executed:
                run = f"Not executed: {outcome.skipped_reason or outcome.stderr[:300]}"
            elif outcome.passed:
                run = "All tests pass, including the new ones: the issue is NOT reproduced."
            else:
                other = [f for f in outcome.failures if f not in own]
                run = f"RED as expected: {len(own)} new test(s) fail."
                if other:
                    run += f" Also failing ({len(other)}), check them: " + "; ".join(other[:3])
                if not own:
                    run = "Tests fail, but none of the new tests: " + "; ".join(outcome.failures[:3])
            run_lines = "\n".join(own[:5])
        else:
            red, run, run_lines = False, "Skipped: Docker execution is disabled.", ""
        record = record.model_copy(update={
            "red_confirmed": red, "red_run": f"{run}\n{run_lines}".strip(),
        })
        message = f"New test module(s): {', '.join(sorted(new_tests))}\n{record.red_run}"
        result = self.report(state, M2, changed=["maintenance", "tests"], message=message,
                             prompt="Approve the failing test to implement the fix, or refine the test.")
        return self._finish(state, result, maintenance_records=self._store(state, record))

    def _m_fix(self, state: OrchestrationState) -> Dict[str, Any]:
        record = self._record(state)
        code_before = record.code_before or dict(state.code.files)
        all_tests = self._all_tests(state, record)
        failures = [line for line in record.red_run.splitlines()[1:] if line.strip()]
        files, summary, _ = MaintenanceWorkflow(self._client(state)).implement_fix(
            record, state.design, state.code.files, all_tests, failures
        )
        code = state.code.model_copy(deep=True, update={"files": files, "is_approved": False})
        # Informational here: step 5 aligns the diagram, and P7 validates again.
        code = validate_against_design(code, state.design)
        tests = state.tests
        if self.allow_docker:
            agent = TestingAgent(llm_client=self.llm, sandbox=self._runner())
            tests = agent.generate_and_test(
                state.requirements, code, allow_execution=True,
                design=state.design, reviewed_tests=all_tests,
            )
            green = tests.passed
            run = (f"GREEN: all {len(all_tests)} test files pass, coverage "
                   f"{tests.coverage_percent:.0f}%, self-healing attempts {tests.retry_count}."
                   if green else "Still failing: " + "; ".join(tests.failures[:5]))
        else:
            green, run = False, "Skipped: Docker execution is disabled."
            tests = tests.model_copy(update={"test_files": all_tests})
        changed = sorted(p for p in set(files) | set(code_before)
                         if files.get(p) != code_before.get(p))
        record = record.model_copy(update={
            "code_before": code_before, "fix_summary": summary, "changed_files": changed,
            "green_confirmed": green, "green_run": run, "status": "fixed",
        })
        message = f"{summary}\nChanged: {', '.join(changed) or '-'}\n{run}"
        if code.validation_issues:
            message += (f"\nClass diagram check: {len(code.validation_issues)} difference(s), "
                        "e.g. " + code.validation_issues[0] + " Step 5 aligns the diagram.")
        result = self.report(state, M3, changed=["maintenance", "code", "tests"], message=message,
                             prompt="Review the diff. Approve to classify and version the change.")
        return self._finish(state, result, code=code, tests=tests,
                            maintenance_records=self._store(state, record))

    def _m_classify(self, state: OrchestrationState) -> Dict[str, Any]:
        record = self._record(state)
        rule, api_changes = api_rule(record.code_before or state.code.files, state.code.files)
        record = record.model_copy(update={"api_changes": api_changes})
        proposal = MaintenanceWorkflow(self._client(state)).classify(record)
        category = proposal.category.strip().lower()
        if category not in CATEGORIES:
            category = record.category or "corrective"
        bump = max_bump(proposal.bump.strip().lower(), rule)
        rationale = proposal.rationale.strip()
        if bump != proposal.bump.strip().lower():
            rationale += f" Rule: the public API diff requires at least '{rule}'."
        record = record.model_copy(update={
            "category": category, "bump": bump, "rationale": rationale.strip(),
            "version_before": state.version,
            "version_after": bump_version(state.version, bump), "status": "classified",
        })
        message = (
            f"Category: {category}. SemVer: {bump} "
            f"({record.version_before} -> {record.version_after}).\n{record.rationale}\n"
            f"Public API changes: {', '.join(api_changes) or 'none'}"
        )
        result = self.report(state, M4, changed=["maintenance"], message=message,
                             prompt="Approve the classification, or edit category/bump manually.")
        return self._finish(state, result, maintenance_records=self._store(state, record))

    def _m_align(self, state: OrchestrationState) -> Dict[str, Any]:
        record = self._record(state)
        req, design = MaintenanceWorkflow(self._client(state)).align(
            record, state.requirements, state.design
        )
        report = recheck(design, state.code)
        aligned = ["requirements", "all seven diagrams (P3 refine)"]
        if report.has_drift:
            # The class diagram must use the implemented names: apply the
            # deterministic repair on top of the LLM refinement.
            design = design.model_copy(update={
                "class_diagram": align_uml(design.class_diagram or "", report, state.code.files)
            })
            fixed = [f"{i.class_name}.{i.member}" if i.member else i.class_name
                     for i in report.drift_items()]
            report = recheck(design, state.code)
            aligned.append(f"class diagram (aligned to code: {', '.join(fixed)})")
            design = DesignAgent.recheck_after_change(
                design, "the class diagram was aligned to the code")
        aligned += ["code", "tests", "CHANGELOG.md", "deployment (regenerated in P6)"]
        record = record.model_copy(update={"aligned_artefacts": aligned, "status": "closed"})
        record = record.model_copy(update={
            "changelog_entry": changelog_entry(record),
            "commit_message": commit_message(record),
        })
        new_reqs = len(req.system_requirements) - len(state.requirements.system_requirements)
        message = (
            f"Requirements updated ({new_reqs:+d} system requirements), diagrams refined. "
            f"{format_report(report).splitlines()[0]}\n"
            f"Design audit: {_audit_summary(design)}.\n"
            f"Version after approval: {record.version_after}. "
            "The commit message is ready in the Maintenance view."
        )
        result = self.report(state, M5, changed=["requirements", "design", "maintenance"],
                             message=message,
                             prompt="Approve to close the change request; P6 then regenerates the deployment for the changed code.")
        return self._finish(state, result, requirements=req, design=design,
                            drift_report=report, drift_detected=report.has_drift,
                            maintenance_records=self._store(state, record))

    # -- approval side effects ---------------------------------------------
    def approve(
        self, state: OrchestrationState, skipped_next: Optional[str] = None
    ) -> Dict[str, Any]:
        """Mark the current artefact approved and export it. Returns a state update.

        ``skipped_next`` names an execution step the graph jumps over because
        Docker is not allowed. It is recorded so the UI can show it.
        """
        phase = state.current_phase
        update: Dict[str, Any] = {}

        if phase == P1:
            update["requirements"] = state.requirements.model_copy(
                update={"is_approved": True}
            )
        elif phase == P3 and state.design is not None:
            update["design"] = state.design.model_copy(update={"is_approved": True})
        elif phase == P7:
            if state.design is not None:
                update["design"] = state.design.model_copy(update={"is_approved": True})
            update["code"] = state.code.model_copy(update={"is_approved": True})
        elif phase == M3:
            update["code"] = state.code.model_copy(update={"is_approved": True})
        elif phase == M5 and state.current_maintenance is not None:
            record = state.current_maintenance
            update["version"] = record.version_after or state.version
            update["requirements"] = state.requirements.model_copy(update={"is_approved": True})
            if state.design is not None:
                update["design"] = state.design.model_copy(update={"is_approved": True})
            update["code"] = state.code.model_copy(update={"is_approved": True})
            note = (f"{record.id} closed: {record.category}, {record.bump}, "
                    f"{record.version_before} -> {record.version_after}")
            update["maintenance_log"] = [*state.maintenance_log, note]
            update["ai_log"] = [*state.ai_log, note]
        elif phase == P4 or (phase == P5_RUN and "code" in _changed(state)):
            # Approving P5 also signs off code that self-healing changed.
            update["code"] = state.code.model_copy(update={"is_approved": True})

        approved = state.pending_review.model_copy(update={"status": "APPROVED"})
        update["pending_review"] = None
        update["phase_results"] = [*state.phase_results, approved]

        if skipped_next is not None:
            update.update(self._skip(state, skipped_next, update["phase_results"]))

        self._export(state.model_copy(update=update), phase)
        return update

    @staticmethod
    def _skip(
        state: OrchestrationState, phase: str, history: List[PhaseResult]
    ) -> Dict[str, Any]:
        """Record an execution step that did not run (Docker not allowed)."""
        reason = "Skipped: Docker execution is disabled (allow_docker=False)."
        update: Dict[str, Any] = {
            "phase_results": [
                *history,
                PhaseResult(
                    phase=phase,
                    status="SKIPPED",
                    agent_message=reason,
                    review_prompt="",
                ),
            ]
        }
        if phase == P5_RUN:
            update["tests"] = state.tests.model_copy(
                update={"execution_skipped": True, "skip_reason": reason}
            )
        elif phase == P6_VERIFY:
            update["deployment"] = state.deployment.model_copy(
                update={"build_status": "skipped", "build_log": reason}
            )
        return update

    def _export(self, state: ProjectState, phase: str) -> None:
        """Write the approved artefacts to ``<export_dir>/<project_name>/``."""
        if self.export_dir is None:
            return
        base = self.export_dir / state.project_name
        if phase == P3 and state.design is not None:
            export_left_wing_artefacts(base, state.requirements, state.design)
        elif phase == P4:
            # A run started from an approved showcase skips the P3 export.
            if state.design is not None and not (base / "p1_requirements" / "requirements.json").is_file():
                export_left_wing_artefacts(base, state.requirements, state.design)
            export_code_artefacts(base, state.code)
        elif phase == P5_GEN:
            # Without Docker the run step is skipped; the suite must still reach disk.
            export_test_artefacts(base, state.tests)
        elif phase == P5_RUN:
            export_test_artefacts(base, state.tests)
            export_code_artefacts(base, state.code)
        elif phase == P7:
            export_maintenance_artefacts(base, state.design, state.drift_report)
            export_code_artefacts(base, state.code)
        elif phase == M5 and state.current_maintenance is not None:
            export_maintenance_change(base, state, state.current_maintenance)
        elif phase in (P6, P6_VERIFY):
            export_deployment_artefacts(base, state.deployment)
        save_state(base, ProjectState.model_validate(state.model_dump()).model_dump_json())


# ---------------------------------------------------------------------------
# Small formatting helpers
# ---------------------------------------------------------------------------
def _changed(state: ProjectState) -> List[str]:
    return state.pending_review.changed_artefacts if state.pending_review else []


def _audit_summary(design: UMLDiagrams) -> str:
    check = design.consistency_check
    if check is None:
        return "no audit yet"
    if check.is_consistent:
        return "consistent"
    return f"{len(check.issues_found)} consistency issues: " + "; ".join(check.issues_found[:3])


def _design_summary(design: UMLDiagrams) -> str:
    present = 7 - len(design.missing_diagrams())
    return (
        f"{present}/7 diagrams, {len(design.architectural_decisions)} architectural "
        f"decisions, audit: {_audit_summary(design)}."
    )
