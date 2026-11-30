"""Safe execution interface for generated code (P5).

Generated code MUST NOT be executed directly on the host by default: it is
untrusted output from an LLM. This module makes execution *opt-in* and, when
enabled, runs pytest in a temporary, isolated working directory as a
subprocess. It does NOT provide a full security boundary (no containers, no
seccomp); it is a pragmatic mitigation that:

* only ever runs when ``allow_execution=True`` is passed explicitly,
* materialises files into a throwaway temp directory, never over the repo,
* passes a timeout and captures stdout/stderr,
* refuses to run if the interpreter cannot be located.

For real isolation use the P6 Docker sandbox (see ``p6_deployment``) or a
dedicated container/VM. This is documented in ``docs/PERSON2_P4_P6.md``.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional


@dataclass
class RunOutcome:
    """Result of running pytest against a generated project."""

    executed: bool = False
    passed: bool = False
    returncode: Optional[int] = None
    stdout: str = ""
    stderr: str = ""
    coverage_percent: float = 0.0
    failures: List[str] = field(default_factory=list)
    skipped_reason: str = ""


def _parse_coverage(stdout: str) -> float:
    """Extract the TOTAL coverage percentage from a pytest-cov report."""
    for line in stdout.splitlines():
        if line.strip().startswith("TOTAL"):
            parts = line.split()
            for token in reversed(parts):
                token = token.strip("%")
                try:
                    return float(token)
                except ValueError:
                    continue
    return 0.0


def _parse_failures(stdout: str, stderr: str) -> List[str]:
    """Pull short failure summaries out of pytest output."""
    failures: List[str] = []
    for raw in (stdout + "\n" + stderr).splitlines():
        line = raw.strip()
        if line.startswith("FAILED") or line.startswith("ERROR"):
            failures.append(line)
    return failures


class SandboxRunner:
    """Runs generated tests in a temporary directory, opt-in only."""

    def __init__(
        self,
        allow_execution: bool = False,
        timeout: int = 120,
        python_executable: str | None = None,
    ) -> None:
        self.allow_execution = allow_execution
        self.timeout = timeout
        self.python_executable = python_executable or sys.executable

    def run(
        self,
        code_files: Dict[str, str],
        test_files: Dict[str, str],
        with_coverage: bool = True,
    ) -> RunOutcome:
        """Materialise files and run pytest, unless execution is disabled."""
        if not self.allow_execution:
            return RunOutcome(
                executed=False,
                skipped_reason=(
                    "Execution is disabled by default. Generated code is never "
                    "run on the host unless allow_execution=True is passed "
                    "explicitly. Use the Docker sandbox (P6) for real isolation."
                ),
            )

        workdir = Path(tempfile.mkdtemp(prefix="p5_sandbox_"))
        try:
            self._materialise(workdir, code_files)
            self._materialise(workdir, test_files)

            args = [self.python_executable, "-m", "pytest", "-q", "--no-header"]
            if with_coverage and self._has_pytest_cov():
                args += ["--cov=.", "--cov-report=term"]
            try:
                proc = subprocess.run(
                    args,
                    cwd=str(workdir),
                    capture_output=True,
                    text=True,
                    timeout=self.timeout,
                )
            except subprocess.TimeoutExpired:
                return RunOutcome(
                    executed=True,
                    passed=False,
                    returncode=None,
                    stdout="",
                    stderr=f"pytest timed out after {self.timeout}s.",
                    failures=["Test run timed out."],
                )
            except FileNotFoundError as exc:
                return RunOutcome(
                    executed=True,
                    passed=False,
                    skipped_reason=f"Could not start pytest: {exc}",
                    failures=[str(exc)],
                )

            return RunOutcome(
                executed=True,
                passed=proc.returncode == 0,
                returncode=proc.returncode,
                stdout=proc.stdout,
                stderr=proc.stderr,
                coverage_percent=_parse_coverage(proc.stdout) if with_coverage else 0.0,
                failures=_parse_failures(proc.stdout, proc.stderr),
            )
        finally:
            shutil.rmtree(workdir, ignore_errors=True)

    # -- helpers -----------------------------------------------------------
    @staticmethod
    def _materialise(base: Path, files: Dict[str, str]) -> None:
        for rel_path, content in (files or {}).items():
            target = base / rel_path.replace("\\", "/")
            try:
                target.resolve().relative_to(base.resolve())
            except ValueError:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content or "", encoding="utf-8")

    @staticmethod
    def _has_pytest_cov() -> bool:
        try:
            import pytest_cov  # noqa: F401
        except ImportError:
            return False
        return True
