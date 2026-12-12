"""Drive one showcase through the orchestrator, one review decision at a time.

Used on 2026-12-12 for the current runs of showcases 1 to 3. The run starts at
P1 from ``<run dir>/prompt.txt``, writes the agent's report after every step to
``out_NNN.txt`` and waits for the next decision in ``cmd_NNN.json`` (a
``ReviewDecision`` as JSON, or ``{"quit": true}``). Docker and the compose check
are on; approvals export to ``showcases/<project>/``. The decisions and reports
of the three runs are in each showcase's ``review_log/``.

    python scripts/showcase_runs/drive_showcase.py <run dir> <project name>
"""

import json
import os
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from dotenv import load_dotenv  # noqa: E402 (after sys.path setup)

from src.core.llm import LLMClient  # noqa: E402
from src.orchestration.graph import Orchestrator, approval_blocker  # noqa: E402

RUN_DIR = Path(sys.argv[1]).resolve()
PROJECT = sys.argv[2]


def report(orch, n, state, seconds):
    pending = state.pending_review
    lines = [
        f"STEP {n}  phase={state.current_phase}  status={pending.status if pending else None}  "
        f"({seconds:.0f}s)  finished={orch.is_finished(PROJECT)}  version={state.version}"
    ]
    if pending:
        lines += ["--- agent message ---", pending.agent_message or "",
                  "--- prompt ---", pending.review_prompt or ""]
    blocker = approval_blocker(state)
    if blocker:
        lines.append(f"--- BLOCKER --- {blocker}")
    if state.current_phase == "P1_REQUIREMENTS":
        for question in state.requirements.unanswered_questions():
            lines.append(f"QUESTION {question.id}: {question.question}")
    (RUN_DIR / f"out_{n:03d}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (RUN_DIR / "state.json").write_text(state.model_dump_json(indent=1), encoding="utf-8")


def main():
    os.chdir(ROOT)
    load_dotenv()
    orch = Orchestrator(LLMClient(use_cache=True), allow_docker=True,
                        export_dir=ROOT / "showcases")
    orch.compose_check = True
    prompt = (RUN_DIR / "prompt.txt").read_text(encoding="utf-8")
    started = time.time()
    report(orch, 0, orch.new_project(PROJECT, PROJECT, prompt), time.time() - started)
    n = 1
    while True:
        command = RUN_DIR / f"cmd_{n:03d}.json"
        if not command.exists():
            time.sleep(1)
            continue
        time.sleep(0.3)  # let the writer finish
        decision = json.loads(command.read_text(encoding="utf-8"))
        if decision.get("quit"):
            return
        started = time.time()
        try:
            report(orch, n, orch.resume(PROJECT, decision), time.time() - started)
        except Exception:
            (RUN_DIR / f"out_{n:03d}.txt").write_text(
                "ERROR\n" + traceback.format_exc(), encoding="utf-8")
        n += 1


if __name__ == "__main__":
    main()
