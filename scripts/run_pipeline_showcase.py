"""Run a showcase through the LangGraph pipeline without the UI (Person 3).

Starts from the approved requirements and design of a showcase at P4 and
approves every review gate automatically. Policy:

- a FAILED phase is retried once,
- a failing P5 test run is sent back to P4 once (bugfix cycle),
- a failed P6 verification is sent back to P6 once with concrete feedback,
- a failure is never approved automatically: the script stops instead.

Every PhaseResult is printed and saved to ``<showcase>/pipeline_run_log.json``.
LLM responses are cached in ``.llm_cache/``, so a repeated run costs nothing.

Usage::

    python scripts/run_pipeline_showcase.py 01_small_task_tracker [--no-docker]
        [--strict-p6-review]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.core.llm import LLMClient  # noqa: E402
from src.core.state import ProjectState, RequirementsDocument, UMLDiagrams  # noqa: E402
from src.orchestration.graph import Orchestrator, approval_blocker  # noqa: E402
from src.orchestration.nodes import P4, P5_RUN, P6_VERIFY  # noqa: E402

SHOWCASES = Path("showcases")
MAX_STEPS = 20

#: Developer feedback for a failed container verification (the human-in-the-loop
#: input the script stands in for). Written after the first live run, where the
#: generated run.sh finished its smoke checks and exited.
P6_FEEDBACK = (
    "The container verification failed: the container stopped before the health "
    "probe could run. run.sh is the container entrypoint and must keep running in "
    "the foreground. Keep the non-interactive smoke checks, then keep the process "
    "alive with a POSIX idle loop (for example: while true; do sleep 3600; done). "
    "healthcheck.sh must exit 0 while the container is running. Use only /tmp for "
    "writable state."
)

#: Reviewer feedback after the first repair weakened the smoke checks
#: (every command ended in '|| true'). Repeats the foreground rule because P6
#: regenerates its artefacts from scratch with only the current feedback.
P6_STRICT_FEEDBACK = (
    "Review of the verified artefacts: the smoke checks were weakened. Every "
    "command ends in '|| true' and the health probe only checks a marker file "
    "and an import, so a broken CLI would still pass. Requirements: "
    "(1) run.sh uses 'set -eu' and runs the non-interactive smoke checks "
    "(add, list, search, done) WITHOUT '|| true' or ignored errors; if any check "
    "fails, run.sh exits non-zero immediately, so the container stops and the "
    "verification fails. (2) Only after all checks succeeded, run.sh writes the "
    "ready marker /tmp/todo.ready and then stays in the foreground with a POSIX "
    "idle loop (while true; do sleep 3600; done). (3) healthcheck.sh exits "
    "non-zero unless the ready marker exists AND 'python -m app.cli list' "
    "succeeds against the same TODO_DB_PATH under /tmp. Use only /tmp for "
    "writable state."
)


def load_state(name: str) -> ProjectState:
    base = SHOWCASES / name
    req = RequirementsDocument.model_validate_json(
        (base / "p1_requirements" / "requirements.json").read_text(encoding="utf-8")
    )
    design_dir = base / "p3_refined" if (base / "p3_refined").is_dir() else base / "p2_design"
    design = UMLDiagrams.model_validate_json(
        (design_dir / "design.json").read_text(encoding="utf-8")
    )
    req.is_approved = True
    design.is_approved = True
    return ProjectState(project_name=name, current_phase=P4, requirements=req, design=design)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("showcase")
    parser.add_argument("--no-docker", action="store_true")
    parser.add_argument(
        "--strict-p6-review",
        action="store_true",
        help="After the P6 verification, send the strict reviewer feedback once.",
    )
    args = parser.parse_args()
    strict_sent = False

    orch = Orchestrator(
        LLMClient(use_cache=True), allow_docker=not args.no_docker, export_dir=SHOWCASES
    )
    thread = f"cli-{args.showcase}"
    log: list[dict] = []
    retried: set[str] = set()
    bugfixes = 0

    def record(decision: str, started: float) -> ProjectState:
        state = orch.get_state(thread)
        pending = state.pending_review
        entry = {
            "decision": decision,
            "seconds": round(time.time() - started, 1),
            "phase": state.current_phase,
            "status": pending.status if pending else "-",
            "message": pending.agent_message if pending else "",
        }
        log.append(entry)
        print(f"[{entry['seconds']:>6}s] {decision:<8} -> {entry['phase']} "
              f"({entry['status']})\n          {entry['message']}\n", flush=True)
        return state

    started = time.time()
    orch.start(thread, load_state(args.showcase))
    state = record("start", started)

    for _ in range(MAX_STEPS):
        if orch.is_finished(thread):
            break
        pending = state.pending_review
        phase = state.current_phase
        if pending.status == "FAILED" and phase not in retried:
            retried.add(phase)
            decision = {"action": "refine"}
        elif phase == P5_RUN and not state.tests.passed and bugfixes == 0 \
                and not state.tests.execution_skipped:
            bugfixes += 1
            decision = {"action": "bugfix"}
        elif phase == P6_VERIFY and state.deployment.build_status != "built" \
                and P6_VERIFY not in retried:
            retried.add(P6_VERIFY)
            decision = {"action": "refine", "feedback": P6_FEEDBACK}
        elif phase == P6_VERIFY and args.strict_p6_review and not strict_sent:
            # A human reviewer rejects a passing but weakened verification.
            strict_sent = True
            decision = {"action": "refine", "feedback": P6_STRICT_FEEDBACK}
        elif pending.status == "FAILED" or approval_blocker(state):
            # Never approve a failure automatically; that needs a human.
            print(f"Stopping at {phase}: {approval_blocker(state) or 'phase failed twice'}")
            break
        else:
            decision = {"action": "approve"}
        started = time.time()
        orch.resume(thread, decision)
        state = record(decision["action"], started)

    final = orch.get_state(thread)
    skipped = [r.phase for r in final.phase_results if r.status == "SKIPPED"]
    summary = {
        "showcase": args.showcase,
        "finished": orch.is_finished(thread),
        "run_at": datetime.now().isoformat(timespec="seconds"),
        "tests_passed": final.tests.passed,
        "coverage_percent": final.tests.coverage_percent,
        "healing_log": final.tests.healing_log,
        "build_status": final.deployment.build_status,
        "skipped_phases": skipped,
        "steps": log,
    }
    out = SHOWCASES / args.showcase / "pipeline_run_log.json"
    out.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "steps"}, indent=2))
    print(f"Log written to {out}")
    return 0 if summary["finished"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
