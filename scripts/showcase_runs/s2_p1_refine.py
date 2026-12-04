"""Showcase 2, step 1: P1 refine through the orchestrator (Person 3).

Loads the existing requirements of 02_medium_booking, starts the graph at P1,
sends the developer's answers to Q1-Q5 plus the stdlib feedback as one
'refine' decision and writes the refined document to the scratchpad only.
LLM calls are cached in .llm_cache/, so a rerun is free.
"""

import json
import sys
from pathlib import Path

REPO = Path(sys.argv[1]).resolve()
OUT = REPO / "debug" / "s2_out"
sys.path.insert(0, str(REPO))

from src.agents.p2_p3_design.exporter import _requirements_markdown  # noqa: E402
from src.core.llm import LLMClient  # noqa: E402
from src.core.state import ProjectState, RequirementsDocument  # noqa: E402
from src.orchestration.graph import Orchestrator  # noqa: E402
from src.orchestration.nodes import P1  # noqa: E402

ANSWERS = {
    "Q1": (
        "One booking is exactly one hourly slot on the full hour; longer meetings "
        "need several bookings. Bookings are allowed only for future slots and at "
        "most 30 days in advance. No recurring bookings. A booking can be cancelled "
        "at any time before the slot starts."
    ),
    "Q2": (
        "The first request wins. The second receives HTTP 409 Conflict with a JSON "
        "error message. The rule is enforced by a UNIQUE constraint on "
        "(room_id, slot_start) in SQLite, so it also holds under concurrent requests."
    ),
    "Q3": (
        "No automatic retention period. A staff member can be deleted with "
        "DELETE /staff/{id}, but only if they have no future bookings; otherwise "
        "the API returns 409. Only the email address is stored as personal data."
    ),
    "Q4": (
        "Small office: up to 20 rooms, 200 staff and about 100 bookings per day. "
        "A single process is enough. Each request should be answered in under "
        "500 ms on a laptop. No load testing is required."
    ),
    "Q5": (
        "No authentication in this version (internal network only, documented as a "
        "limitation). There is one role; any caller may create staff, rooms and "
        "bookings."
    ),
}

FEEDBACK = (
    "Use only the Python standard library: http.server (ThreadingHTTPServer), "
    "sqlite3 and json. No FastAPI, Uvicorn, Pydantic or other third-party packages. "
    "Validate input by hand and return JSON errors with 400, 404 or 409. The "
    "database path comes from the environment variable BOOKING_DB_PATH (default "
    "/tmp/booking.db). Provide GET /health. Deployment is a single container; "
    "persistence must hold across requests while the container runs, a volume for "
    "container restarts is optional. Replace the OpenAPI documentation requirement "
    "with an endpoint list in the README. Serve a simple HTML page at GET / (no "
    "JavaScript framework) that lists rooms and bookings and has a form to create "
    "a booking."
)


def main() -> None:
    src = REPO / "showcases" / "02_medium_booking" / "p1_requirements" / "requirements.json"
    req = RequirementsDocument.model_validate_json(src.read_text(encoding="utf-8"))
    for q in req.clarification_questions:
        q.answer = None  # the old blanket answer is replaced by the real ones

    orch = Orchestrator(LLMClient(use_cache=True), allow_docker=False)
    thread = "s2-p1"
    orch.start(thread, ProjectState(project_name="02_medium_booking",
                                    current_phase=P1, requirements=req))
    print("start:", orch.get_state(thread).pending_review.agent_message)

    orch.resume(thread, {"action": "refine", "feedback": FEEDBACK, "answers": ANSWERS})
    state = orch.get_state(thread)
    print("refine:", state.pending_review.status, state.pending_review.agent_message)

    OUT.mkdir(exist_ok=True)
    doc = state.requirements
    (OUT / "requirements.json").write_text(doc.model_dump_json(indent=2), encoding="utf-8")
    (OUT / "requirements.md").write_text(_requirements_markdown(doc), encoding="utf-8")
    print("written to", OUT)


if __name__ == "__main__":
    main()
