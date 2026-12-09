"""Deterministic tests for P4 - UML-driven code generation.

All LLM calls are replaced by a stub client; no network, no API key. Every
test uses the real ``CodeGenerationAgent``, ``parse_class_model`` and the
shared ``src.core.state`` models.
"""

from __future__ import annotations

import pytest

from src.agents.p4_codegen.agent import (
    CodeGenerationAgent,
    _GeneratedCodePayload,
    is_safe_path,
)
from src.agents.p4_codegen.uml_parser import parse_class_model, python_imports_for
from src.core.state import ClassModel, RequirementsDocument, UMLDiagrams


class StubClient:
    """Returns queued payloads instead of calling the network.

    A payload may be a plain dict (validated into ``response_model``) or an
    already-constructed model instance.
    """

    def __init__(self, payloads):
        self.payloads = list(payloads)
        self.calls = []

    def call_structured(
        self,
        system_prompt,
        user_prompt,
        response_model,
        use_cache=None,
        attempts=2,
    ):
        self.calls.append(
            {"system": system_prompt, "user": user_prompt, "model": response_model}
        )
        if not self.payloads:
            raise AssertionError("StubClient ran out of queued payloads")
        payload = self.payloads.pop(0)
        if isinstance(payload, dict):
            return response_model(**payload)
        return payload


# A minimal, realistic Mermaid class diagram (two classes + one enumeration).
CLASS_DIAGRAM = """
classDiagram
class Task {
  +String title
  +bool done
  +create(title)
  +markDone()
}
class TaskList {
  +add(task)
  +all()
}
class Status {
  <<enumeration>>
  TODO
  DONE
}
TaskList "1" --> "0..*" Task : contains
"""

# A valid generated project that realises the ClassModel above.
VALID_FILES = {
    "app/__init__.py": "",
    "app/models.py": (
        "from enum import Enum\n"
        "\n"
        "class Status(Enum):\n"
        "    TODO = 'todo'\n"
        "    DONE = 'done'\n"
        "\n"
        "class Task:\n"
        "    def __init__(self, title):\n"
        "        self.title = title\n"
        "        self.done = False\n"
        "\n"
        "    def create(self, title):\n"
        "        return Task(title)\n"
        "\n"
        "    def markDone(self):\n"
        "        self.done = True\n"
        "\n"
        "class TaskList:\n"
        "    def __init__(self):\n"
        "        self._items = []\n"
        "\n"
        "    def add(self, task):\n"
        "        self._items.append(task)\n"
        "\n"
        "    def all(self):\n"
        "        return list(self._items)\n"
    ),
    "requirements.txt": "",
}


def _req() -> RequirementsDocument:
    return RequirementsDocument(raw_prompt="A small task tracker.", is_approved=True)


def _design(class_diagram: str | None = CLASS_DIAGRAM) -> UMLDiagrams:
    return UMLDiagrams(class_diagram=class_diagram, is_approved=True)


# -- 1. UML class parsing --------------------------------------------------
def test_parse_class_model_extracts_classes_methods_attributes_and_enum():
    model = parse_class_model(CLASS_DIAGRAM)

    names = model.class_names()
    assert "Task" in names
    assert "TaskList" in names
    assert "Status" in names

    task = model.by_name("Task")
    assert task is not None
    assert {a.name for a in task.attributes} == {"title", "done"}
    assert {m.name for m in task.methods} == {"create", "markDone"}

    status = model.by_name("Status")
    assert status is not None
    assert status.is_enumeration is True
    assert set(status.enum_values) == {"TODO", "DONE"}


def test_parse_class_model_maps_uml_types_to_python_hints():
    model = parse_class_model(CLASS_DIAGRAM)
    task = model.by_name("Task")
    attr_types = {a.name: a.type for a in task.attributes}
    assert attr_types["title"] == "str"
    assert attr_types["done"] == "bool"


def test_parse_class_model_captures_relations_and_is_tolerant_of_garbage():
    model = parse_class_model(CLASS_DIAGRAM)
    assert any(
        r.source == "TaskList" and r.target == "Task" for r in model.relations
    )

    # Empty / malformed input must never raise; it just yields no classes.
    assert parse_class_model("").classes == []
    assert parse_class_model("classDiagram\n%% only a comment").classes == []
    assert parse_class_model("this is not { valid \n ??? ").relations == []


def test_python_imports_for_reports_datetime_and_decimal():
    model = parse_class_model(
        "classDiagram\nclass Order {\n  +DateTime created\n  +Decimal total\n}"
    )
    imports = python_imports_for(model)
    assert any("datetime" in line for line in imports)
    assert any("Decimal" in line for line in imports)


# -- 2. Path safety --------------------------------------------------------
def test_is_safe_path_accepts_relative_and_rejects_traversal_and_absolute():
    assert is_safe_path("app/models.py") is True
    assert is_safe_path("requirements.txt") is True
    assert is_safe_path("/etc/passwd") is False
    assert is_safe_path("../secrets.py") is False
    assert is_safe_path("app/../../evil.py") is False
    assert is_safe_path("C:/windows/system32.py") is False
    assert is_safe_path("app/binary.exe") is False
    assert is_safe_path("  ") is False


# -- 3. Code generation with a mocked LLM ----------------------------------
def test_generate_code_uses_parsed_class_model_and_passes_validation():
    stub = StubClient([{"files": VALID_FILES}])
    result = CodeGenerationAgent(stub).generate_code(_req(), _design())

    # The prompt sent to the model must carry the parsed ClassModel (UML-driven).
    assert stub.calls[0]["model"] is _GeneratedCodePayload
    assert "ClassModel" in stub.calls[0]["user"]
    assert "TaskList" in stub.calls[0]["user"]

    assert result.validation_ok is True
    assert result.validation_issues == []
    assert result.is_approved is False  # developer approval still required
    assert result.class_model is not None
    assert "Task" in result.class_model.class_names()
    # No repair call should be needed for an already-valid payload.
    assert len(stub.calls) == 1


def test_generate_code_triggers_repair_when_first_payload_is_incomplete():
    broken = {"app/models.py": "class Task:\n    pass\n"}  # missing members
    stub = StubClient([{"files": broken}, {"files": VALID_FILES}])

    result = CodeGenerationAgent(stub).generate_code(
        _req(), _design(), max_repair_attempts=1
    )

    # Two LLM calls: initial generation + one repair pass.
    assert len(stub.calls) == 2
    assert "Problems" in stub.calls[1]["user"]
    assert result.validation_ok is True


# -- 4. Syntax / consistency validation ------------------------------------
def test_validate_flags_syntax_errors_secrets_and_uml_drift():
    agent = CodeGenerationAgent(StubClient([]))
    model = parse_class_model(CLASS_DIAGRAM)

    files = {
        "app/broken.py": "def oops(:\n    pass\n",  # invalid Python
        "app/config.py": "API_KEY = 'sk-abcdefghijklmnopqrstuvwx'\n",  # secret
    }
    issues = agent.validate(files, model)

    text = "\n".join(issues)
    assert "Syntax error" in text
    assert "secret" in text.lower()
    # Task/TaskList are not realised anywhere -> missing-class issues.
    assert "Task" in text


def test_validate_rejects_absolute_paths_and_unsafe_constructs():
    agent = CodeGenerationAgent(StubClient([]))
    files = {
        "/etc/passwd": "x = 1\n",
        "app/run.py": "import os\nos.system('rm -rf /')\n",
    }
    issues = agent.validate(files, ClassModel())
    text = "\n".join(issues)
    assert "Unsafe or disallowed file path" in text
    assert "os.system" in text


# -- 5. Invalid / incomplete UML handling -----------------------------------
def test_generate_code_requires_a_class_diagram():
    with pytest.raises(ValueError):
        CodeGenerationAgent(StubClient([])).generate_code(_req(), _design(""))


def test_generate_code_refuses_unapproved_design_before_llm_call():
    design = _design()
    design.is_approved = False
    with pytest.raises(ValueError, match="approved design"):
        CodeGenerationAgent(StubClient([])).generate_code(_req(), design)


def test_generate_code_rejects_a_diagram_with_no_parsable_classes():
    with pytest.raises(ValueError):
        CodeGenerationAgent(StubClient([])).generate_code(
            _req(), _design("classDiagram\n  %% nothing useful\n")
        )


def test_enum_values_match_member_name_or_value_ignoring_case():
    """Same rule as the P7 drift check: `open` is realised by `Open = "open"`.

    Showcase 1 names its members Open/Completed with the values open/done;
    the stricter old rule reported both values as missing.
    """
    model = parse_class_model(
        "classDiagram\n  class TaskStatus {\n    <<enumeration>>\n"
        "    open\n    done\n    archived\n  }\n"
    )
    files = {
        "app/models.py": "from enum import Enum\n\n"
        "class TaskStatus(Enum):\n    Open = 'open'\n    Completed = 'done'\n"
    }
    issues = CodeGenerationAgent.validate(files, model)
    assert issues == ["Enumeration value 'TaskStatus.archived' is missing."]
