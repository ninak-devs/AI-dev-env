"""Showcase 1: P7 from the exported, tested artefacts.

Same flow as ``s2_p7.py`` and as Part 2 of ``docs/demo_p7.md``: start the drift
check at P7 like the UI does, repair the drift with 'Update diagram from code'
(TaskService), run the overdue-warning change request through the five
maintenance steps, then the container verification and the final drift check.
Never approves a failure automatically.

The design is loaded like the UI's "Load a showcase" (p3_refined first), and
the change request is the exact text of the demo, so the cached LLM responses
also serve a rehearsal from the same starting state.
"""

import json
import sys
import time
from pathlib import Path

REPO = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(REPO))
import os  # noqa: E402

os.chdir(REPO)
from src.core.llm import LLMClient  # noqa: E402
from src.core.state import RequirementsDocument, UMLDiagrams  # noqa: E402
from src.orchestration.graph import Orchestrator, approval_blocker  # noqa: E402
from src.orchestration.nodes import M3, P6_VERIFY, P7  # noqa: E402
from src.ui.pipeline_view import _maintenance_state  # noqa: E402

NAME = "01_small_task_tracker"
#: Verbatim from docs/demo_p7.md, Part 2.
CHANGE_REQUEST = (
    "Overdue warning: tasks already have a due date. When the user runs `list` or "
    "`search`, the CLI must automatically print a warning to stderr if there are open "
    "tasks whose due date has passed, stating how many and their titles, without the "
    "user passing --overdue. Completed tasks and tasks without a due date never trigger "
    "the warning, and no warning is printed when nothing is overdue."
)
M3_FEEDBACK = "The new tests are still red. Fix the implementation, do not change any test."
#: The showcase 1 container rules from scripts/run_pipeline_showcase.py.
P6_FEEDBACK = (
    "The container verification failed. run.sh is the container entrypoint: it uses "
    "'set -eu', runs the non-interactive smoke checks (add, list, search, done) without "
    "'|| true', then writes the ready marker /tmp/todo.ready and stays in the foreground "
    "with a POSIX idle loop (while true; do sleep 3600; done). healthcheck.sh exits "
    "non-zero unless the ready marker exists AND 'python -m app.cli list' succeeds "
    "against the same TODO_DB_PATH under /tmp. Use only /tmp for writable state."
)


def _load_design(base: Path) -> UMLDiagrams:
    for candidate in ("p3_refined", "p2_design"):
        path = base / candidate / "design.json"
        if path.is_file():
            return UMLDiagrams.model_validate_json(path.read_text(encoding="utf-8"))
    raise FileNotFoundError(f"no design.json under {base}")


def main() -> int:
    base = REPO / "showcases" / NAME
    req = RequirementsDocument.model_validate_json(
        (base / "p1_requirements" / "requirements.json").read_text(encoding="utf-8"))
    design = _load_design(base)
    orch = Orchestrator(LLMClient(use_cache=True), allow_docker=True,
                        export_dir=REPO / "showcases")
    thread = "s1-p7"
    log: list = []
    sent: dict = {}

    def record(action: str, t0: float):
        st = orch.get_state(thread)
        pr = st.pending_review
        entry = {"decision": action, "seconds": round(time.time() - t0, 1),
                 "phase": st.current_phase, "status": pr.status if pr else "-",
                 "message": pr.agent_message if pr else ""}
        log.append(entry)
        print(f"[{entry['seconds']:>6}s] {action:<9} -> {entry['phase']} "
              f"({entry['status']})\n          {entry['message'][:700]}\n", flush=True)
        return st

    t0 = time.time()
    orch.start(thread, _maintenance_state(NAME, req, design, base))
    st = record("start", t0)
    for _ in range(30):
        if orch.is_finished(thread):
            break
        pr, phase = st.pending_review, st.current_phase
        if phase == P7 and st.drift_detected and not sent.get("align"):
            sent["align"] = True
            decision = {"action": "align_uml"}
        elif phase == P7 and not st.drift_detected and not sent.get("cr"):
            sent["cr"] = True
            decision = {"action": "maintain", "feedback": CHANGE_REQUEST}
        elif pr.status == "FAILED" and not sent.get("retry-" + phase):
            sent["retry-" + phase] = True
            decision = {"action": "refine"}
        elif phase == M3 and approval_blocker(st) and not sent.get("m3"):
            sent["m3"] = True
            decision = {"action": "refine", "feedback": M3_FEEDBACK}
        elif phase == P6_VERIFY and st.deployment.build_status != "built" \
                and not sent.get("p6"):
            sent["p6"] = True
            decision = {"action": "refine", "feedback": P6_FEEDBACK}
        elif pr.status == "FAILED" or approval_blocker(st):
            print(f"Stopping at {phase}: {approval_blocker(st) or 'phase failed twice'}")
            break
        else:
            decision = {"action": "approve"}
        t0 = time.time()
        orch.resume(thread, decision)
        st = record(decision["action"], t0)

    final = orch.get_state(thread)
    summary = {"showcase": NAME, "finished": orch.is_finished(thread),
               "reached": final.current_phase, "version": final.version,
               "build_status": final.deployment.build_status,
               "maintenance": [r.model_dump() for r in final.maintenance_records],
               "steps": log}
    (base / "p7_run_log.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("finished", "reached", "version",
                                               "build_status")}, indent=2))
    return 0 if summary["finished"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
