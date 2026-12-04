"""Showcase 2: P7 from the exported, tested artefacts (Person 3).

Loads the state like the UI's "drift check at P7" start, repairs the drift with
'Update diagram from code', runs the approved change request through the five
maintenance steps, then the container verification and the final drift check.
Never approves a failure automatically.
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
from src.orchestration.nodes import M2, M3, P6_VERIFY, P7  # noqa: E402
from src.ui.pipeline_view import _maintenance_state  # noqa: E402

NAME = "03_large_alerting"
CHANGE_REQUEST = (
    "Bug: when the web server, collector and evaluator start at the same time on a new "
    "database, one of them sometimes crashes with \"sqlite3.OperationalError: database "
    "is locked\" while creating the schema and switching to WAL mode. In single-container "
    "mode the container then stops. Expected: all processes start reliably; schema "
    "creation and the WAL switch wait for the lock (busy timeout) and are safe when "
    "several processes initialise the same database at the same time."
)
#: Developer review of step 2: the first test did not reproduce the race. Verified
#: locally: 6 synchronised processes crash in 6 of 15 rounds with the current code.
M2_FEEDBACK = (
    "The new test does not reproduce the bug, the race needs real concurrency. Write the "
    "test like this: for 10 rounds, create a fresh temporary directory, compute a start "
    "time 1 second in the future, and start 6 separate Python processes with subprocess "
    "(sys.executable -c ...). Each process first adds the project root to sys.path and "
    "imports app.repository (Repository and EventQueue) BEFORE waiting, because import "
    "time differs between processes and spoils the timing. Only then it busy-waits until "
    "the start time and immediately constructs Repository and EventQueue on the same new "
    "database file. Collect stderr and exit codes. The test fails if any process in any "
    "round exits non-zero. Keep the test under 60 seconds."
)
M3_FEEDBACK = "The new tests are still red. Fix the implementation, do not change any test."
P6_FEEDBACK = (
    "The container verification failed. run.sh is the container entrypoint and must "
    "start all three processes and keep running in the foreground with DB_PATH under /tmp. "
    "healthcheck.sh must exit 0 only if GET /health on the local port returns 200, "
    "using python urllib from the standard library."
)


def main() -> int:
    base = REPO / "showcases" / NAME
    req = RequirementsDocument.model_validate_json(
        (base / "p1_requirements" / "requirements.json").read_text(encoding="utf-8"))
    design = UMLDiagrams.model_validate_json(
        (base / "p2_design" / "design.json").read_text(encoding="utf-8"))
    orch = Orchestrator(LLMClient(use_cache=True, max_tokens=96000), allow_docker=True,
                        export_dir=REPO / "showcases")
    thread = "s3-p7"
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
        elif phase == M2 and approval_blocker(st) and not sent.get("m2"):
            sent["m2"] = True
            decision = {"action": "refine", "feedback": M2_FEEDBACK}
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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
