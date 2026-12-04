"""Showcase 2: P4 to P6 with the developer decisions Lena approved (Person 3).

Same policy as scripts/run_pipeline_showcase.py (never auto-approve a failure),
plus the reviewed feedback for the first P5 run: regenerate the three invalid
tests, then one bugfix with a targeted note. Exports to showcases/ and writes
a step log. Cached LLM calls make reruns cheap.
"""

import json
import sys
import time
from pathlib import Path

REPO = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "scripts"))
import os  # noqa: E402

os.chdir(REPO)
from run_pipeline_showcase import load_state  # noqa: E402
from src.core.llm import LLMClient  # noqa: E402
from src.orchestration.graph import Orchestrator, approval_blocker  # noqa: E402
from src.orchestration.nodes import P4, P5_GEN, P5_RUN, P6_VERIFY, P7  # noqa: E402

NAME = "03_large_alerting"
TEST_FEEDBACK = (
    "Remove the Dockerfile test, the Dockerfile is created later in P6. Accept single "
    "or double quotes in HTML attributes. Check the README for each endpoint by method "
    "and path, independent of table formatting. Keep all other tests."
)
BUGFIX_NOTE = (
    "Reject slot_start in the past with 400. On HTML form errors, render the page with "
    "a visible message containing the word \"Error\". Change only what is needed: keep "
    "every module, class and function name of the current code unchanged, in particular "
    "app.cli.BookingRequestHandler, because the reviewed tests import them."
)
P6_FEEDBACK = (
    "The container verification failed. run.sh is the container entrypoint and must "
    "start all three processes (web, collector, evaluator) and keep the web server in "
    "the foreground, with the SQLite file under /tmp. healthcheck.sh must exit 0 only if GET /health "
    "on the local port returns 200, using python urllib from the standard library."
)


def main() -> int:
    orch = Orchestrator(LLMClient(use_cache=True, max_tokens=96000), allow_docker=True,
                        export_dir=REPO / "showcases")
    thread = "s3-p4p6"
    log: list = []
    sent = {"tests": True, "bugfix": False, "p6": False}
    retried: set = set()

    def record(action: str, t0: float):
        st = orch.get_state(thread)
        pr = st.pending_review
        entry = {"decision": action, "seconds": round(time.time() - t0, 1),
                 "phase": st.current_phase, "status": pr.status if pr else "-",
                 "message": pr.agent_message if pr else ""}
        log.append(entry)
        print(f"[{entry['seconds']:>6}s] {action:<8} -> {entry['phase']} "
              f"({entry['status']})\n          {entry['message'][:600]}\n", flush=True)
        return st

    t0 = time.time()
    orch.start(thread, load_state(NAME))
    st = record("start", t0)
    for _ in range(25):
        if orch.is_finished(thread):
            break
        pr, phase = st.pending_review, st.current_phase
        if phase == P7:
            print("Reached P7 drift check, stopping here for review.")
            break
        if pr.status == "FAILED" and phase not in retried:
            retried.add(phase)
            decision = {"action": "refine"}
        elif phase == P5_RUN and not st.tests.passed and not sent["tests"]:
            sent["tests"] = True
            decision = {"action": "refine", "feedback": TEST_FEEDBACK}
        elif phase == P5_RUN and not st.tests.passed and not sent["bugfix"]:
            sent["bugfix"] = True
            decision = {"action": "bugfix"}
        elif phase == P6_VERIFY and st.deployment.build_status != "built" and not sent["p6"]:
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
    summary = {"showcase": NAME, "reached": final.current_phase,
               "tests_passed": final.tests.passed,
               "coverage_percent": final.tests.coverage_percent,
               "failures": final.tests.failures, "healing_log": final.tests.healing_log,
               "build_status": final.deployment.build_status, "steps": log}
    dbg = REPO / "debug" / "s3_p5"
    dbg.mkdir(exist_ok=True)
    (dbg / "final_tests.json").write_text(final.tests.model_dump_json(indent=2))
    (dbg / "final_code.json").write_text(final.code.model_dump_json(indent=2))
    (REPO / "showcases" / NAME / "pipeline_run_log.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "steps"}, indent=2)[:3000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
