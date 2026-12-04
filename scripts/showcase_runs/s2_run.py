"""Showcase 2: P1 to P3 through the orchestrator, stage by stage (Person 3).

Replays the developer's decisions in order and stops after the requested
stage, so Lena can review before the next one. Completed LLM calls come from
.llm_cache/, so rerunning with a later stage costs only the new calls.

    python s2_run.py <repo> p1|p2|p3|p3fix|export
"""

import json
import sys
from pathlib import Path

REPO = Path(sys.argv[1]).resolve()
STAGE = sys.argv[2]
OUT = REPO / "debug" / "s2_out"
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from s2_p1_refine import ANSWERS, FEEDBACK  # noqa: E402
from src.agents.p2_p3_design.exporter import _requirements_markdown  # noqa: E402
from src.core.llm import LLMClient  # noqa: E402
from src.core.state import ProjectState, RequirementsDocument  # noqa: E402
from src.orchestration.graph import Orchestrator  # noqa: E402
from src.orchestration.nodes import P1  # noqa: E402

#: Review of the first refine: DeepSeek dropped the list endpoint (old REQ-3.4).
P1_FIX = (
    "Add GET /bookings returning all bookings as a JSON array, optionally filtered "
    "by room_id and date. Keep everything else unchanged."
)

#: Developer review of the P3 self-audit: the audit missed the status/UNIQUE conflict.
P3_FIX = (
    "Cancelling a booking deletes its row, so GET /bookings/{id} returns 404 and the "
    "slot can be booked again under UNIQUE(room_id, slot_start). Remove BookingStatus "
    "and the status attribute from all diagrams; the state machine may only model "
    "the request-level life of a booking (requested, stored, deleted). Also fix the "
    "three issues of the audit: add the 303 redirect branch for POST /ui/bookings in "
    "the activity diagram, cover the Operator actor and GET /health in a behavioural "
    "diagram, and make every sequence lifeline match a class or component name."
)

STAGES = ["p1", "p2", "p3", "p3fix", "export"]
DECISIONS = [
    ("p1", {"action": "refine", "feedback": FEEDBACK, "answers": ANSWERS}),
    ("p1", {"action": "refine", "feedback": P1_FIX}),
    ("p2", {"action": "approve"}),   # P1 approved -> P2 generates the diagrams
    ("p3", {"action": "approve"}),   # P2 approved -> P3 self-review
    ("p3fix", {"action": "refine", "feedback": P3_FIX}),
    ("export", {"action": "approve"}),  # P3 approved -> export to showcases/
]


def dump(state) -> None:
    OUT.mkdir(exist_ok=True)
    (OUT / "requirements.json").write_text(state.requirements.model_dump_json(indent=2))
    (OUT / "requirements.md").write_text(_requirements_markdown(state.requirements))
    if state.design is not None:
        (OUT / "design.json").write_text(state.design.model_dump_json(indent=2))


def main() -> None:
    src = REPO / "showcases" / "02_medium_booking" / "p1_requirements" / "requirements.json"
    req = RequirementsDocument.model_validate_json(src.read_text(encoding="utf-8"))
    for q in req.clarification_questions:
        q.answer = None  # the old blanket answer is replaced by the real ones

    export = REPO / "showcases" if STAGE == "export" else None
    orch = Orchestrator(LLMClient(use_cache=True), allow_docker=False, export_dir=export)
    thread = "s2"
    orch.start(thread, ProjectState(project_name="02_medium_booking",
                                    current_phase=P1, requirements=req))
    limit = STAGES.index(STAGE)
    for stage, decision in DECISIONS:
        if STAGES.index(stage) > limit:
            break
        orch.resume(thread, decision)
        st = orch.get_state(thread)
        pr = st.pending_review
        print(f"{decision['action']:<8} -> {st.current_phase} "
              f"({pr.status if pr else '-'}) {pr.agent_message if pr else ''}", flush=True)
        if pr and pr.status == "FAILED":
            break
    dump(orch.get_state(thread))
    print("written to", OUT)


if __name__ == "__main__":
    main()
