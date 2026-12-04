"""Showcase 3: P1 to P3 through the orchestrator, stage by stage (Person 3).

Same idea as s2_run.py, but starts from a fresh description. Decisions are
appended to DECISIONS as Lena reviews; cached calls make reruns cheap.

    python s3_run.py <repo> <stage>
"""

import json
import sys
from pathlib import Path

REPO = Path(sys.argv[1]).resolve()
STAGE = sys.argv[2]
OUT = REPO / "debug" / "s3_out"
sys.path.insert(0, str(REPO))

from src.agents.p2_p3_design.exporter import _requirements_markdown  # noqa: E402
from src.core.llm import LLMClient  # noqa: E402
from src.core.state import ProjectState, RequirementsDocument  # noqa: E402
from src.orchestration.graph import Orchestrator  # noqa: E402
from src.orchestration.nodes import P1  # noqa: E402

PROJECT = "03_large_alerting"
PROMPT = (
    "A service that watches weather and stock market data and alerts users when their "
    "rules are triggered. It needs a background worker that collects the data, an event "
    "queue between the components, a web frontend and a Docker deployment."
)

ANSWERS = {
    "Q1": (
        "Two rule types: (a) threshold above or below a value on one metric, e.g. "
        "temperature in Zurich below 0 or price of ABC above 120; (b) change of more "
        "than X percent within the last N minutes. Combined weather and stock conditions "
        "are out of scope. Data comes from built-in simulated providers (weather: "
        "temperature and wind for 5 cities; stocks: price for 5 symbols), producing a new "
        "value every 10 seconds as a random walk. Providers sit behind an adapter "
        "interface so a real API could be added later; this version makes no network calls."
    ),
    "Q2": (
        "The simulated provider can fail on purpose (environment variable FAILURE_RATE). "
        "The collector retries 3 times with backoff (1, 2, 4 seconds). After that the "
        "metric is marked stale, rules on it are not evaluated, and the frontend shows it "
        "as stale. The system never alerts on stale data."
    ),
    "Q3": (
        "SQLite stores users, rules, measurements (24 hours, older ones are purged by the "
        "worker), the event queue (processed events kept 24 hours) and the alert history "
        "(30 days) with delivery status pending or delivered."
    ),
    "Q4": (
        "Nothing is sent to external services and there is no email. Users are identified "
        "by a username only. Deleting a user deletes their rules and alerts."
    ),
    "Q5": (
        "An alert must appear within 30 seconds after the triggering measurement was "
        "collected. One alert per rule and crossing; the rule fires again only after its "
        "condition was false in between."
    ),
}

FEEDBACK = (
    "Only the Python standard library. Three components: a collector worker that writes "
    "measurement events into an event queue (SQLite table, at-least-once delivery, "
    "idempotent consumer), an evaluator worker that consumes events, evaluates rules and "
    "writes alerts, and a web server (http.server) with a JSON API, GET /health and an "
    "HTML frontend that refreshes every 10 seconds. Alerts are shown in the app only. No "
    "authentication; the user enters a username. Deployment: docker-compose with three "
    "services (web, collector, evaluator) sharing one volume for the SQLite file, plus a "
    "single-container mode where run.sh starts all three processes, used for the "
    "automated verification."
)

#: Review of the first refine: invented 5 s limit contradicts the 10 s refresh,
#: fixed intervals would make the generated tests slow.
P1_FIX = (
    "NFR-6: a stale status must be visible after the next frontend refresh (within 10 "
    "seconds); remove the 5 second limit. Make the collection interval, the retry "
    "backoff delays and the frontend refresh interval configurable via environment "
    "variables (defaults 10 s, 1/2/4 s and 10 s), so automated tests can use short "
    "intervals. Keep everything else unchanged."
)

#: Developer review of the P3 self-audit (Lena, 2026-12-04).
P3_FIX = (
    "Add the classes CollectorWorker, EvaluatorWorker, WebServer, EventQueue and "
    "Repository (all SQLite access) to the class diagram, matching the sequence "
    "lifelines. Replace the lifeline SimulatedProvider with ProviderAdapter. Add the "
    "re-arm path (Triggered back to Armed when the condition is false) to the activity "
    "and sequence diagrams, and a GET /health path for the Operator. In the state "
    "machine, use one composite state per entity (Rule, Measurement, Event, Alert) whose "
    "inner states are named exactly like the enum values."
)

STAGES = ["p0", "p1", "p2", "p3", "p3fix", "export"]
DECISIONS: list = [
    ("p1", {"action": "refine", "feedback": FEEDBACK, "answers": ANSWERS}),
    ("p1", {"action": "refine", "feedback": P1_FIX}),
    ("p2", {"action": "approve"}),   # P1 approved -> P2 generates the diagrams
    ("p3", {"action": "approve"}),   # P2 approved -> P3 self-review
    ("p3fix", {"action": "refine", "feedback": P3_FIX}),
    ("export", {"action": "approve"}),  # P3 approved -> export (and P4 starts)
]


def dump(state) -> None:
    OUT.mkdir(exist_ok=True)
    (OUT / "requirements.json").write_text(state.requirements.model_dump_json(indent=2))
    (OUT / "requirements.md").write_text(_requirements_markdown(state.requirements))
    if state.design is not None:
        (OUT / "design.json").write_text(state.design.model_dump_json(indent=2))


def main() -> None:
    export = REPO / "showcases" if STAGE == "export" else None
    orch = Orchestrator(LLMClient(use_cache=True, max_tokens=96000), allow_docker=False, export_dir=export)
    thread = "s3"
    orch.start(thread, ProjectState(project_name=PROJECT, current_phase=P1,
                                    requirements=RequirementsDocument(raw_prompt=PROMPT)))
    st = orch.get_state(thread)
    print("start    ->", st.current_phase, st.pending_review.status,
          st.pending_review.agent_message, flush=True)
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
