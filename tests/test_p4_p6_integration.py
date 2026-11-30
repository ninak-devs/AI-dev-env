"""End-to-end integration test across P4, P5 and P6.

This exercises the real hand-off between the three agents - the ``GeneratedCode``
produced by P4 is fed straight into P5 and then into P6 - while every LLM call is
served by a single queued ``StubClient``. Nothing touches the network, and the
generated code is *never executed*: P5 is run with execution disabled and a
sentinel sandbox that fails loudly if it is ever invoked.

The point of the test is the contract chain, not the individual validators:

    RefDoc + UMLDiagrams --P4--> GeneratedCode(+ClassModel)
                                  --P5--> TestResult
                                  --P6--> DeploymentArtefacts

It asserts that each phase consumes the previous phase's real output (so the
shared ``src.core.state`` models stay compatible) and that the correct response
schema is requested from the model at each step.
"""

from __future__ import annotations

from src.agents.p4_codegen.agent import CodeGenerationAgent, _GeneratedCodePayload
from src.agents.p5_testing.agent import TestingAgent as P5Agent, _TestPayload
from src.agents.p6_deployment.agent import DeploymentAgent, _DeploymentPayload
from src.core.state import (
    DeploymentArtefacts,
    GeneratedCode,
    RequirementsDocument,
    TestResult as P5TestResult,
    UMLDiagrams,
)


class StubClient:
    """Shared, queued LLM stand-in used by all three agents.

    Payloads are consumed in call order, which is exactly the P4 -> P5 -> P6
    order of the integration flow. Recording the ``response_model`` lets the
    test prove each phase asked for its own schema.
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


class _ExplodingSandbox:
    """Guard rail: the generated code must never be executed in this test."""

    def __init__(self):
        self.allow_execution = False
        self.runs = []

    def run(self, code_files, test_files, with_coverage=True):  # pragma: no cover
        self.runs.append({"code": dict(code_files), "tests": dict(test_files)})
        raise AssertionError(
            "Generated code must not be executed by the integration test."
        )


# -- Inputs: a requirements doc and an approved design ----------------------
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

# A code payload that realises every class/method in the ClassModel above.
_GENERATED_FILES = {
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
    "requirements.txt": "fastapi\npytest\n",
}

_TEST_FILES = {
    "tests/test_models.py": (
        "from app.models import Task, TaskList\n"
        "\n"
        "def test_task_lifecycle():\n"
        "    task = Task('write tests')\n"
        "    task.markDone()\n"
        "    assert task.done is True\n"
    )
}

_DEPLOYMENT_PAYLOAD = {
    "dockerfile": (
        "FROM python:3.12-slim\n"
        "WORKDIR /app\n"
        "COPY . /app\n"
        "RUN useradd --create-home appuser\n"
        "USER appuser\n"
        'CMD ["python", "-m", "app"]\n'
    ),
    "docker_compose": (
        'version: "3.9"\n'
        "services:\n"
        "  app:\n"
        "    build: .\n"
        "    ports:\n"
        '      - "8000:8000"\n'
    ),
    "run_script": "#!/bin/sh\nexec python -m app\n",
    "healthcheck_script": "#!/bin/sh\npython -c 'import app'\n",
    "env_template": "APP_ENV=\n",
}


def test_p4_p5_p6_integration_pipeline_with_mocked_llm():
    """P4 -> P5 -> P6 must chain on the shared state models, offline."""
    requirements = RequirementsDocument(
        raw_prompt="A small task tracker.",
        user_requirements=["UR-1: Track tasks"],
        is_approved=True,
    )
    design = UMLDiagrams(class_diagram=CLASS_DIAGRAM, is_approved=True)

    # One queue, consumed strictly in phase order: P4, then P5, then P6.
    stub = StubClient(
        [
            {"files": dict(_GENERATED_FILES)},   # P4 code generation
            {"test_files": dict(_TEST_FILES)},   # P5 test generation
            dict(_DEPLOYMENT_PAYLOAD),           # P6 deployment artefacts
        ]
    )

    # -- P4: UML-driven code generation -----------------------------------
    code: GeneratedCode = CodeGenerationAgent(stub).generate_code(
        requirements, design
    )

    assert isinstance(code, GeneratedCode)
    assert code.validation_ok is True
    assert code.validation_issues == []
    assert code.is_approved is False  # developer sign-off still required
    assert code.class_model is not None
    assert {"Task", "TaskList", "Status"} <= set(code.class_model.class_names())
    assert set(code.files) == set(_GENERATED_FILES)

    # -- P5: test generation, execution disabled --------------------------
    sandbox = _ExplodingSandbox()
    p5 = P5Agent(llm_client=stub, sandbox=sandbox)
    tests: P5TestResult = p5.generate_and_test(
        requirements, code, allow_execution=False
    )

    assert isinstance(tests, P5TestResult)
    assert tests.test_files == _TEST_FILES
    # Execution disabled: we report "skipped" honestly, we do not fake a pass
    # and, critically, no generated code is ever run.
    assert tests.execution_skipped is True
    assert tests.passed is False
    assert "allow_execution" in tests.skip_reason
    assert sandbox.runs == []  # sentinel proves the sandbox was never called

    # -- P6: deployment artefacts -----------------------------------------
    deployment: DeploymentArtefacts = DeploymentAgent(stub).generate_deployment(
        requirements, code
    )

    assert isinstance(deployment, DeploymentArtefacts)
    assert deployment.validation_ok is True
    assert deployment.validation_issues == []
    assert deployment.build_status == "generated"
    assert deployment.dockerfile.startswith("FROM python:3.12-slim")
    assert deployment.healthcheck_script is not None

    # -- Cross-phase contract assertions ----------------------------------
    # Exactly three model calls, one per phase, in the right order and with
    # each phase requesting its own response schema.
    assert len(stub.calls) == 3
    assert stub.calls[0]["model"] is _GeneratedCodePayload
    assert stub.calls[1]["model"] is _TestPayload
    assert stub.calls[2]["model"] is _DeploymentPayload
    assert stub.payloads == []  # nothing left unconsumed

    # P4 generated from the parsed ClassModel, not from the raw prompt.
    assert "ClassModel" in stub.calls[0]["user"]
    assert "TaskList" in stub.calls[0]["user"]

    # P5 was handed P4's real output (source files) as context.
    assert "app/models.py" in stub.calls[1]["user"]
    assert "markDone" in stub.calls[1]["user"]

    # P6 was handed P4's real requirements.txt, closing the loop end-to-end.
    assert "requirements.txt" in stub.calls[2]["user"]
    assert "fastapi" in stub.calls[2]["user"]