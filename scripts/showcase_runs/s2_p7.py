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
from src.orchestration.nodes import M3, P6_VERIFY, P7  # noqa: E402
from src.ui.pipeline_view import _maintenance_state  # noqa: E402

NAME = "02_medium_booking"
CHANGE_REQUEST = (
    "Minimum cancellation notice: a booking can only be cancelled if its slot starts at "
    "least 2 hours from now. DELETE /bookings/{id} for a booking that starts in less than "
    "2 hours returns HTTP 409 with a JSON error message and keeps the booking. Bookings "
    "that start 2 hours or more in the future can still be cancelled with HTTP 204 as "
    "before."
)
M3_FEEDBACK = "The new tests are still red. Fix the implementation, do not change any test."
P6_FEEDBACK = (
    "The container verification failed. run.sh is the container entrypoint and must "
    "start the HTTP server in the foreground with BOOKING_DB_PATH under /tmp. "
    "healthcheck.sh must exit 0 only if GET /health on the local port returns 200, "
    "using python urllib from the standard library."
)


def main() -> int:
    base = REPO / "showcases" / NAME
    req = RequirementsDocument.model_validate_json(
        (base / "p1_requirements" / "requirements.json").read_text(encoding="utf-8"))
    design = UMLDiagrams.model_validate_json(
        (base / "p2_design" / "design.json").read_text(encoding="utf-8"))
    orch = Orchestrator(LLMClient(use_cache=True), allow_docker=True,
                        export_dir=REPO / "showcases")
    thread = "s2-p7"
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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
