"""Phase P5 - test generation, execution and bounded self-healing.

The agent writes a pytest suite from the acceptance criteria, optionally runs
it in the sandbox, and - when tests fail - performs a *bounded* self-healing
loop that fixes the code (never the tests) and re-runs. Execution is disabled
by default; the UI/CLI must opt in explicitly, and even then the sandbox only
runs in a throwaway temp directory.

The self-healing loop is safety-capped in three ways:

* a hard maximum number of retries,
* the loop stops as soon as tests pass,
* the original test files are *frozen*: self-healing may only change the
  implementation. Any test content the model returns is discarded, and a
  healed source file may never be written to a path that belongs to the test
  suite, so the tests cannot be modified or overwritten to force a pass.
"""

from __future__ import annotations

from typing import Dict, List

from pydantic import BaseModel, Field
from src.agents.p4_codegen.agent import CodeGenerationAgent
from src.agents.p4_codegen.paths import safe_relative_path

from src.agents.p5_testing.prompts import (
    P5_HEALING_SYSTEM_PROMPT,
    P5_TEST_GENERATION_SYSTEM_PROMPT,
)
from src.agents.p5_testing.sandbox import SandboxRunner
from src.core.llm import LLMClient
from src.core.state import GeneratedCode, RequirementsDocument, TestResult, UMLDiagrams

#: Directories whose contents are always treated as test code.
_TEST_DIRECTORIES = {"tests", "test", "testing"}


def _looks_like_test_path(path: str) -> bool:
    """Return True if ``path`` belongs to the (protected) test suite.

    Healing is only allowed to fix implementation code, so anything that looks
    like a test module, a test package or pytest configuration is off limits.
    The check is deliberately conservative: a false positive merely prevents a
    source file from being healed, whereas a false negative would let a healing
    step tamper with the very tests it is supposed to satisfy.
    """
    normalised = (path or "").strip().replace("\\", "/")
    while normalised.startswith("./"):
        normalised = normalised[2:]
    normalised = normalised.lstrip("/")
    if not normalised:
        return False

    parts = normalised.casefold().split("/")
    if any(part in _TEST_DIRECTORIES for part in parts[:-1]):
        return True

    filename = parts[-1]
    return (
        filename.startswith("test_")
        or filename.endswith("_test.py")
        or filename in {"conftest.py", "pytest.ini", "tox.ini", "pyproject.toml", "setup.cfg"}
    )


class _TestPayload(BaseModel):
    """Schema for test generation: relative path -> file content."""

    test_files: Dict[str, str] = Field(default_factory=dict)


class _HealingPayload(BaseModel):
    """Schema for a self-healing step.

    ``test_files`` is accepted only so that a model that still returns it does
    not fail validation - it is *never* applied. The generated test suite is
    frozen once written; a healing step may only change the implementation.
    """

    files: Dict[str, str] = Field(default_factory=dict)
    test_files: Dict[str, str] = Field(default_factory=dict)
    reason: str = ""


class TestingAgent:
    """Generates tests and heals failures against the acceptance criteria."""

    def __init__(
        self,
        llm_client: LLMClient | None = None,
        sandbox: SandboxRunner | None = None,
    ) -> None:
        self.llm = llm_client or LLMClient()
        self.sandbox = sandbox or SandboxRunner()

    # -- public entry point ------------------------------------------------
    def generate_and_test(
        self,
        req_doc: RequirementsDocument,
        code: GeneratedCode,
        allow_execution: bool = False,
        max_healing_attempts: int = 2,
        run_tests: bool = True,
        *,
        design: UMLDiagrams | None = None,
        reviewed_tests: Dict[str, str] | None = None,
    ) -> TestResult:
        """Generate tests, run them (if allowed) and heal failures.

        Returns a :class:`TestResult`. When execution is not permitted the
        result carries ``execution_skipped=True`` and a human-readable reason
        instead of pretending the suite passed.

        The generated tests are frozen: healing has no way to change them, so a
        repair can only change the implementation files.
        """
        if code is None or not code.files:
            raise ValueError("Code must be generated before tests can be written.")

        test_files = (
            self._generate_tests(req_doc, code, design)
            if reviewed_tests is None else self._sanitise(reviewed_tests)
        )
        # Snapshot of the original suite; healing must never mutate this.
        frozen_tests = {
            path: content for path, content in test_files.items()
            if path.endswith(".py") and _looks_like_test_path(path)
        }

        if not run_tests or not allow_execution:
            reason = (
                "Test execution disabled: pass allow_execution=True (and use the "
                "Docker sandbox for isolation) to actually run the suite."
                if not allow_execution
                else "Test execution was not requested."
            )
            return TestResult(
                test_files=dict(frozen_tests),
                passed=False,
                coverage_percent=0.0,
                execution_skipped=True,
                skip_reason=reason,
            )

        # Execution enabled: run, heal, re-run within the retry budget.
        self.sandbox.allow_execution = True
        healing_log: List[str] = []
        attempts = 0
        outcome = self.sandbox.run(code.files, frozen_tests)

        while (
            outcome.executed and outcome.returncode in (1, 2)
            and not outcome.passed and attempts < max_healing_attempts
        ):
            attempts += 1
            healed = self._heal(req_doc, code.files, frozen_tests, outcome)
            if healed is None:
                healing_log.append(
                    f"Attempt {attempts}: model declined to heal (design conflict)."
                )
                break
            new_files, reason = healed
            if new_files == code.files:
                healing_log.append(f"Attempt {attempts}: no source changes proposed.")
                break
            if code.class_model is not None:
                issues = CodeGenerationAgent(self.llm).validate(new_files, code.class_model)
                if issues:
                    healing_log.append(f"Attempt {attempts}: repair rejected. " + " ".join(issues))
                    break
            code.files = new_files
            code.is_approved = False
            # ``frozen_tests`` is intentionally left untouched: healing can only
            # fix the implementation, never rewrite the suite.
            healing_log.append(f"Attempt {attempts}: {reason or 'code updated'}")
            outcome = self.sandbox.run(code.files, frozen_tests)

        return TestResult(
            test_files=dict(frozen_tests),
            passed=outcome.passed,
            coverage_percent=outcome.coverage_percent,
            stdout=outcome.stdout,
            stderr=outcome.stderr,
            retry_count=attempts,
            failures=outcome.failures,
            healing_log=healing_log,
            execution_skipped=not outcome.executed,
            skip_reason=outcome.skipped_reason,
        )

    # -- helpers -----------------------------------------------------------
    def _generate_tests(
        self, req_doc: RequirementsDocument, code: GeneratedCode,
        design: UMLDiagrams | None,
    ) -> Dict[str, str]:
        source_block = "\n\n".join(
            f"### {path}\n{content}" for path, content in code.files.items()
        )
        user_msg = (
            "System requirements and acceptance criteria:\n"
            f"{req_doc.model_dump_json(indent=2)}\n\n"
            "Activity and sequence diagrams (scenarios and branches):\n"
            f"{(design.activity_diagram or '') if design else ''}\n"
            f"{(design.sequence_diagram or '') if design else ''}\n\n"
            f"Generated source files:\n{source_block}\n\n"
            "Write the pytest suite now."
        )
        payload = self.llm.call_structured(
            system_prompt=P5_TEST_GENERATION_SYSTEM_PROMPT,
            user_prompt=user_msg,
            response_model=_TestPayload,
        )
        return self._sanitise(payload.test_files)

    def _heal(
        self,
        req_doc: RequirementsDocument,
        code_files: Dict[str, str],
        test_files: Dict[str, str],
        outcome,
    ) -> tuple[Dict[str, str], str] | None:
        """Ask the model to heal the *code* for the frozen test suite.

        Returns ``(healed_code_files, reason)`` or ``None`` when the model
        declines. Files the model leaves out are kept unchanged. Any test content the model returns is ignored, and healed
        files that collide with the protected test suite are dropped.
        """
        source_block = "\n\n".join(f"### {p}\n{c}" for p, c in code_files.items())
        test_block = "\n\n".join(f"### {p}\n{c}" for p, c in test_files.items())
        failures = "\n".join(outcome.failures) or "(no structured failures parsed)"
        user_msg = (
            "Acceptance criteria:\n"
            f"{req_doc.model_dump_json(indent=2)}\n\n"
            f"pytest failures:\n{failures}\n\n"
            f"Full stdout:\n{outcome.stdout}\n\n"
            f"Full stderr:\n{outcome.stderr}\n\n"
            f"Current source files:\n{source_block}\n\n"
            f"Current test files (READ-ONLY, do not modify):\n{test_block}\n\n"
            "Heal the code so the tests pass, without weakening them."
        )
        payload = self.llm.call_structured(
            system_prompt=P5_HEALING_SYSTEM_PROMPT,
            user_prompt=user_msg,
            response_model=_HealingPayload,
        )
        if not payload.files:
            # The model declined to change anything (e.g. a design conflict).
            return None
        healed = self._sanitise(payload.files, code_files)
        # Drop any healed file that would touch the test suite, so healing can
        # never modify or overwrite the original tests.
        healed = {
            path: content
            for path, content in healed.items()
            if not _looks_like_test_path(path)
        }
        if not healed:
            return None
        # The prompt asks for the full source set, but models often return only
        # the files they changed. Keep the untouched files, otherwise the
        # repair would be checked (and rejected) as if every other class were
        # missing.
        return {**code_files, **healed}, payload.reason

    @staticmethod
    def _sanitise(
        files: Dict[str, str], fallback: Dict[str, str] | None = None
    ) -> Dict[str, str]:
        cleaned: Dict[str, str] = {}
        for path, content in (files or {}).items():
            try:
                normalised = safe_relative_path(path)
            except ValueError:
                continue
            cleaned[normalised] = content or ""
        if not cleaned and fallback:
            return dict(fallback)
        return cleaned
