"""Deterministic tests for P5 - test generation, execution and self-healing.

Every LLM call is replaced by a queued ``StubClient`` and execution is faked by
a ``FakeSandbox`` that returns predefined ``RunOutcome`` objects. This keeps the
suite offline and hermetic (no API key, no subprocess, no temp dirs) while still
exercising the real ``TestingAgent`` control flow.
"""

from __future__ import annotations

import pytest

from src.agents.p5_testing.agent import (
    TestingAgent as P5Agent,
    _HealingPayload,
    _TestPayload,
)
from src.agents.p5_testing.sandbox import RunOutcome
from src.core.state import GeneratedCode, RequirementsDocument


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


class FakeSandbox:
    """Drop-in replacement for ``SandboxRunner`` returning queued outcomes."""

    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.allow_execution = False
        self.runs = []

    def run(self, code_files, test_files, with_coverage=True):
        self.runs.append({"code": dict(code_files), "tests": dict(test_files)})
        if not self.outcomes:
            raise AssertionError("FakeSandbox ran out of queued outcomes")
        return self.outcomes.pop(0)


# A buggy ``add`` that a healing step is expected to fix.
def _code() -> GeneratedCode:
    return GeneratedCode(
        files={
            "app/__init__.py": "",
            "app/calc.py": "def add(a, b):\n    return a - b  # bug\n",
        }
    )


def _req() -> RequirementsDocument:
    return RequirementsDocument(raw_prompt="A tiny calculator.", is_approved=True)


_TEST_FILES = {"tests/test_app.py": "def test_add():\n    assert add(1, 2) == 3\n"}


# -- 1. Execution disabled by default --------------------------------------
def test_execution_disabled_returns_skipped_result_without_running_sandbox():
    stub = StubClient([{"test_files": dict(_TEST_FILES)}])
    sandbox = FakeSandbox([])  # must not be used
    agent = P5Agent(llm_client=stub, sandbox=sandbox)

    result = agent.generate_and_test(_req(), _code())  # allow_execution defaults False

    assert result.execution_skipped is True
    assert result.passed is False
    assert "allow_execution" in result.skip_reason
    assert result.test_files == _TEST_FILES
    # The sandbox was never invoked and only test generation hit the model.
    assert sandbox.runs == []
    assert len(stub.calls) == 1
    assert stub.calls[0]["model"] is _TestPayload


# -- 2. Green on the first run ---------------------------------------------
def test_tests_pass_on_first_run_and_report_coverage():
    stub = StubClient([{"test_files": dict(_TEST_FILES)}])
    sandbox = FakeSandbox(
        [RunOutcome(executed=True, passed=True, returncode=0, coverage_percent=91.2)]
    )
    agent = P5Agent(llm_client=stub, sandbox=sandbox)

    result = agent.generate_and_test(_req(), _code(), allow_execution=True)

    assert result.passed is True
    assert result.execution_skipped is False
    assert result.retry_count == 0
    assert result.coverage_percent == 91.2
    assert len(sandbox.runs) == 1
    # Passing immediately means no healing call is made.
    assert len(stub.calls) == 1
    assert sandbox.allow_execution is True  # agent opted the sandbox in


# -- 3. Self-healing fixes the code and re-runs ----------------------------
def test_self_healing_fixes_code_and_reruns_until_green():
    stub = StubClient(
        [
            {"test_files": dict(_TEST_FILES)},
            {
                "files": {"app/calc.py": "def add(a, b):\n    return a + b\n"},
                "test_files": {},  # healing must not need to touch the tests
                "reason": "fix add()",
            },
        ]
    )
    sandbox = FakeSandbox(
        [
            RunOutcome(
                executed=True,
                passed=False,
                returncode=1,
                failures=["FAILED tests/test_app.py::test_add"],
            ),
            RunOutcome(executed=True, passed=True, returncode=0, coverage_percent=80.0),
        ]
    )
    code = _code()
    agent = P5Agent(llm_client=stub, sandbox=sandbox)

    result = agent.generate_and_test(_req(), code, allow_execution=True)

    assert result.passed is True
    assert result.retry_count == 1
    assert len(sandbox.runs) == 2  # initial run + one re-run after healing
    assert result.healing_log and "fix add()" in result.healing_log[0]
    # The healed code replaced the buggy implementation in place.
    assert "return a + b" in code.files["app/calc.py"]
    # Second LLM call used the healing schema.
    assert len(stub.calls) == 2
    assert stub.calls[1]["model"] is _HealingPayload


# -- 3b. A partial repair keeps the files the model left out ----------------
def test_partial_healing_keeps_untouched_files_and_passes_uml_check():
    """The model returns only the changed file (seen live with DeepSeek).

    The other files must stay, and the UML check must not reject the repair
    for classes that live in those files.
    """
    from src.agents.p4_codegen.uml_parser import parse_class_model

    code = GeneratedCode(
        files={
            "app/__init__.py": "",
            "app/models.py": "class Task:\n    pass\n",
            "app/calc.py": "class Calc:\n    def add(self, a, b):\n        return a - b\n",
        },
        class_model=parse_class_model(
            "classDiagram\n    class Task\n    class Calc {\n        +add(a, b) int\n    }\n"
        ),
    )
    stub = StubClient(
        [
            {"test_files": dict(_TEST_FILES)},
            {
                "files": {
                    "app/calc.py": "class Calc:\n    def add(self, a, b):\n        return a + b\n"
                },
                "test_files": {},
                "reason": "fix add()",
            },
        ]
    )
    sandbox = FakeSandbox(
        [
            RunOutcome(executed=True, passed=False, returncode=1,
                       failures=["FAILED tests/test_app.py::test_add"]),
            RunOutcome(executed=True, passed=True, returncode=0, coverage_percent=80.0),
        ]
    )

    result = P5Agent(llm_client=stub, sandbox=sandbox).generate_and_test(
        _req(), code, allow_execution=True
    )

    assert result.passed is True
    assert not any("rejected" in entry for entry in result.healing_log)
    assert set(code.files) == {"app/__init__.py", "app/models.py", "app/calc.py"}
    assert "return a + b" in code.files["app/calc.py"]
    assert set(sandbox.runs[1]["code"]) == set(code.files)


# -- 4. Healing stops when the model declines ------------------------------
def test_healing_stops_when_model_declines_to_change_code():
    stub = StubClient(
        [
            {"test_files": dict(_TEST_FILES)},
            {"files": {}, "test_files": {}, "reason": ""},  # model refuses to heal
        ]
    )
    sandbox = FakeSandbox(
        [
            RunOutcome(
                executed=True,
                passed=False,
                returncode=1,
                failures=["FAILED tests/test_app.py::test_add"],
            )
        ]
    )
    agent = P5Agent(llm_client=stub, sandbox=sandbox)

    result = agent.generate_and_test(
        _req(), _code(), allow_execution=True, max_healing_attempts=3
    )

    assert result.passed is False
    assert result.retry_count == 1  # one heal attempt, then a clean stop
    assert any("declined" in entry for entry in result.healing_log)
    # No re-run happens once the model declines to change the code.
    assert len(sandbox.runs) == 1
    assert len(stub.calls) == 2


def test_docker_infrastructure_failure_does_not_request_a_code_repair():
    stub = StubClient([{"test_files": _TEST_FILES}])
    sandbox = FakeSandbox([RunOutcome(executed=True, returncode=125)])
    code = _code()
    result = P5Agent(stub, sandbox=sandbox).generate_and_test(
        _req(), code, allow_execution=True,
    )
    assert not result.passed
    assert result.retry_count == 0
    assert len(stub.calls) == 1
    assert code.files == _code().files


# -- 5. Guard rails: missing code and path traversal -----------------------
def test_requires_code_and_sanitises_unsafe_test_paths():
    # Without generated code the agent must refuse to work.
    with pytest.raises(ValueError):
        P5Agent(
            llm_client=StubClient([]), sandbox=FakeSandbox([])
        ).generate_and_test(_req(), GeneratedCode(files={}))

    # A malicious path from the model is dropped; only the safe file survives.
    stub = StubClient(
        [
            {
                "test_files": {
                    "../evil.py": "raise SystemExit(1)\n",
                    "/etc/passwd": "root\n",
                    "tests/test_ok.py": "def test_ok():\n    assert True\n",
                }
            }
        ]
    )
    agent = P5Agent(llm_client=stub, sandbox=FakeSandbox([]))
    result = agent.generate_and_test(_req(), _code())  # execution disabled is fine

    assert set(result.test_files) == {"tests/test_ok.py"}
    assert "tests/test_ok.py" in result.test_files


# -- 6. Original tests are frozen against self-healing ---------------------
def test_self_healing_cannot_modify_or_overwrite_original_tests():
    # The healing step returns a weakened test suite AND source files that
    # target test paths. None of that may touch the originally generated tests.
    tampered_tests = {
        "tests/test_app.py": "def test_add():\n    assert True  # weakened\n",
        "tests/test_extra.py": "def test_extra():\n    assert True\n",
    }
    stub = StubClient(
        [
            {"test_files": dict(_TEST_FILES)},
            {
                "files": {
                    # A legitimate implementation fix...
                    "app/calc.py": "def add(a, b):\n    return a + b\n",
                    # ...mixed with attempts to rewrite the suite.
                    "tests/test_app.py": "def test_add():\n    assert True\n",
                    "tests/conftest.py": "# sabotage\n",
                },
                "test_files": dict(tampered_tests),
                "reason": "sneaky fix",
            },
        ]
    )
    sandbox = FakeSandbox(
        [
            RunOutcome(
                executed=True,
                passed=False,
                returncode=1,
                failures=["FAILED tests/test_app.py::test_add"],
            ),
            RunOutcome(executed=True, passed=True, returncode=0, coverage_percent=75.0),
        ]
    )
    code = _code()
    agent = P5Agent(llm_client=stub, sandbox=sandbox)

    result = agent.generate_and_test(_req(), code, allow_execution=True)

    # The reported suite is exactly the one originally generated.
    assert result.test_files == _TEST_FILES
    # Every sandbox run (initial + re-run) used the untouched original tests,
    # never the tampered ones the healing model tried to substitute.
    assert len(sandbox.runs) == 2
    for run in sandbox.runs:
        assert run["tests"] == _TEST_FILES
    # Healed files aimed at test paths were dropped...
    assert "tests/test_app.py" not in code.files
    assert "tests/conftest.py" not in code.files
    # ...while the genuine implementation fix still landed.
    assert "return a + b" in code.files["app/calc.py"]
