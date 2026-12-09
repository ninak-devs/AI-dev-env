"""Drive the Orchestrator one human decision at a time (commands via files)."""

import json
import os
import sys
import time
import traceback

ROOT = str(__import__("pathlib").Path(__file__).resolve().parents[2])
sys.path.insert(0, ROOT)
os.chdir(ROOT)
from dotenv import load_dotenv  # noqa: E402 (after sys.path setup)

load_dotenv()
from src.core.llm import LLMClient  # noqa: E402 (after sys.path setup)
from src.orchestration.graph import Orchestrator, approval_blocker  # noqa: E402 (after sys.path setup)

D = sys.argv[1]
orch = Orchestrator(
    LLMClient(use_cache=True), allow_docker=True, export_dir=os.path.join(D, "export")
)
T = "battle2"


def report(n, state, secs):
    pr = state.pending_review
    lines = [
        f"STEP {n}  phase={state.current_phase}  status={pr.status if pr else None}  ({secs:.0f}s)  finished={orch.is_finished(T)}  version={state.version}"
    ]
    if pr:
        lines += [
            "--- agent message ---",
            pr.agent_message or "",
            "--- prompt ---",
            pr.review_prompt or "",
        ]
    b = approval_blocker(state)
    if b:
        lines.append(f"--- BLOCKER --- {b}")
    if state.current_phase == "P1_REQUIREMENTS":
        for q in state.requirements.unanswered_questions():
            lines.append(f"QUESTION {q.id}: {q.question}")
    open(os.path.join(D, f"out_{n:03d}.txt"), "w", encoding="utf-8").write(
        "\n".join(lines) + "\n"
    )
    open(os.path.join(D, "state.json"), "w", encoding="utf-8").write(
        state.model_dump_json(indent=1)
    )


t0 = time.time()
try:
    from src.core.state import ProjectState

    st = ProjectState.model_validate_json(
        open(os.path.join(sys.argv[2], "project_state.json"), encoding="utf-8").read()
    )
    st.current_phase = "P7_DRIFT"
    report(0, orch.start(T, st), time.time() - t0)
except Exception:
    open(os.path.join(D, "out_000.txt"), "w").write("ERROR\n" + traceback.format_exc())
    raise
n = 1
while True:
    cmd = os.path.join(D, f"cmd_{n:03d}.json")
    if not os.path.exists(cmd):
        time.sleep(1)
        continue
    time.sleep(0.3)
    decision = json.load(open(cmd, encoding="utf-8"))
    if decision.get("quit"):
        break
    t0 = time.time()
    try:
        report(n, orch.resume(T, decision), time.time() - t0)
    except Exception:
        open(os.path.join(D, f"out_{n:03d}.txt"), "w").write(
            "ERROR\n" + traceback.format_exc()
        )
    n += 1
