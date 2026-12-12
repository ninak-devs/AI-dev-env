"""P7: the sequence and state machine diagrams against the code. Offline."""

from __future__ import annotations

import json
from pathlib import Path

from streamlit.testing.v1 import AppTest

from src.agents.p7_maintenance.agent import recheck
from src.agents.p7_maintenance.drift import align_uml, check_other_diagrams, detect_drift, format_report
from src.core.state import GeneratedCode, UMLDiagrams

ROOT = Path(__file__).resolve().parents[1]

CODE = {
    "app/service.py": '''
from enum import Enum


class GameStatus(Enum):
    WAITING = "waiting_for_opponent"
    ACTIVE = "active"


class AlertStatus(Enum):
    Pending = "Pending"


class Base:
    def describe(self):
        return ""


class Game(Base):
    pass


class GameService:
    def create_game(self):
        return Game()

    def fire(self, row, col):
        return "finished"
''',
}

SEQUENCE = """sequenceDiagram
    actor U as Player
    participant API as ApiHandler
    participant SVC as GameService
    participant G as Game
    U->>API: POST /api/games
    API->>SVC: createGame()
    SVC->>G: Game()
    SVC->>G: describe()
    G-->>SVC: summary()
    API->>SVC: fire(row, col)
    API->>+SVC: resign(token)
    API->>SVC: resign(token)
"""

STATES = """stateDiagram-v2
    %% Game
    [*] --> waiting_for_opponent : create
    waiting_for_opponent --> active : joined
    active --> finished : last ship sunk
    state "Alert" as AlertLifecycle {
        state "Pending" as AlertPending
        AlertPending --> Archived
    }
"""


def _by_kind(items, kind):
    return {(i.class_name, i.member): i for i in items if i.kind == kind}


def test_sequence_calls_are_matched_by_name_and_spelling():
    items = check_other_diagrams(SEQUENCE, "", {"Game", "GameService"}, CODE)
    calls = _by_kind(items, "sequence_call")
    # createGame = create_game, the constructor Game() and the inherited
    # describe() are found; the return arrow summary() is not a call.
    assert set(calls) == {("GameService", "resign")}
    item = calls[("GameService", "resign")]
    assert item.severity == "warning"
    assert item.location == "sequence diagram, line 12"  # reported once


def test_participant_that_is_no_class_is_info_only():
    items = check_other_diagrams(SEQUENCE, "", {"Game", "GameService"}, CODE)
    participants = _by_kind(items, "participant")
    assert set(participants) == {("ApiHandler", "")}
    assert participants[("ApiHandler", "")].severity == "info"
    # an actor is a person, never a class
    assert ("Player", "") not in participants


def test_states_found_as_enum_values_strings_and_prefixed_names():
    items = check_other_diagrams("", STATES, set(), CODE)
    states = {i.class_name for i in items if i.kind == "state"}
    # waiting_for_opponent and active are enum values, finished is a string,
    # AlertPending is Pending of AlertStatus, AlertLifecycle only groups states.
    assert states == {"Archived"}


def test_diagram_warnings_do_not_count_as_drift():
    class_diagram = "classDiagram\n  class GameService {\n    +create_game()\n    +fire(row, col)\n  }\n"
    plain = detect_drift(class_diagram, CODE)
    report = detect_drift(class_diagram, CODE, SEQUENCE, STATES)
    assert report.diagram_items
    assert report.items == plain.items
    assert report.has_drift == plain.has_drift
    assert all(i.severity != "drift" for i in report.diagram_items)
    text = format_report(report)
    assert "Sequence and state machine diagrams" in text
    assert "GameService.resign()" in text


def test_no_diagrams_no_warnings():
    report = detect_drift("classDiagram\n", CODE)
    assert report.diagram_items == []
    assert "Sequence and state machine" not in format_report(report)


def _task_tracker():
    state = json.loads((ROOT / "showcases/01_small_task_tracker/project_state.json")
                       .read_text(encoding="utf-8"))
    return UMLDiagrams(**state["design"]), GeneratedCode(**state["code"])


#: Calls in the showcases' sequence diagrams that the code does not have
#: (documented findings): isBlank() lives on SearchQuery, the free hours are
#: computed by another method, and the workers have run() while tick() is the
#: Scheduler's.
STALE_CALLS = {
    "01_small_task_tracker": {("SearchService", "isBlank")},
    "02_medium_booking": {("BookingService", "listFreeHours")},
    "03_large_alerting": {("CollectorWorker", "tick"), ("EvaluatorWorker", "tick")},
}


def test_the_showcases_report_exactly_their_known_stale_sequence_calls():
    for project in sorted((ROOT / "showcases").glob("0*")):
        state = json.loads((project / "project_state.json").read_text(encoding="utf-8"))
        report = recheck(UMLDiagrams(**state["design"]), GeneratedCode(**state["code"]))
        calls = {(i.class_name, i.member) for i in report.diagram_items if i.kind == "sequence_call"}
        assert calls == STALE_CALLS[project.name], project.name


def test_stale_sequence_diagram_after_a_rename_in_the_code():
    """A method renamed in the code: the class diagram is repaired, the
    sequence diagram still calls the old name and is flagged."""
    design, code = _task_tracker()
    files = dict(code.files)
    files["app/service.py"] = files["app/service.py"].replace("def createTask(", "def addTask(")
    files["app/cli.py"] = files["app/cli.py"].replace(".createTask(", ".addTask(")
    code = code.model_copy(update={"files": files})

    before = recheck(design, code)
    assert before.has_drift
    design = design.model_copy(update={
        "class_diagram": align_uml(design.class_diagram, before, code.files)
    })
    after = recheck(design, code)
    assert not after.has_drift
    calls = _by_kind(after.diagram_items, "sequence_call")
    assert ("TaskService", "createTask") in calls


def test_drift_view_shows_the_warnings():
    def page():
        import json as _json
        from pathlib import Path as _Path

        from src.agents.p7_maintenance.agent import recheck as _recheck
        from src.core.state import GeneratedCode as _Code, UMLDiagrams as _Design
        from src.ui.pipeline_view import _render_other_diagrams

        root = _Path.cwd()
        state = _json.loads((root / "showcases/02_medium_booking/project_state.json")
                            .read_text(encoding="utf-8"))
        _render_other_diagrams(_recheck(_Design(**state["design"]), _Code(**state["code"])))

    app = AppTest.from_function(page, default_timeout=30).run()
    assert not app.exception
    assert "3 warning(s)" in app.warning[0].value
    assert len(app.dataframe) == 1
