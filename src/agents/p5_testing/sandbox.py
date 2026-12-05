"""Isolated Docker execution interface for generated code (P5).

Generated code is untrusted LLM output and is NEVER executed on the host. When
execution is explicitly opted into (``allow_execution=True``) pytest runs inside
a dedicated, hardened Docker container built from the pinned
``ai-dev-env-sandbox:1.0`` image (see ``docker/sandbox/Dockerfile``).

Guarantees of the sandbox:

* execution is opt-in - without ``allow_execution=True`` nothing runs at all,
* Docker is mandatory: a missing ``docker`` CLI returns a clear error instead of
  falling back to unisolated host execution,
* only the locally built image is used (``--pull never``); nothing is fetched,
* files are materialised into a throwaway temp directory bind-mounted
  read-only at ``/workspace`` - the repository itself is never mounted,
* the container has no network, runs as a non-root UID/GID, drops all Linux
  capabilities, forbids privilege escalation, uses a read-only root filesystem
  and is bounded in memory, CPU and process count,
* every run is given a unique container name; a timed-out run is force-removed
  with a bounded ``docker rm -f`` before the temp directory is deleted, and a
  failed cleanup is reported in ``RunOutcome`` without masking the timeout,
* pytest output is captured and parsed into coverage and failure summaries.

This is a pragmatic mitigation, not a formally verified security boundary: keep
treating any code that passed through it as untrusted. See
``docs/PERSON2_P4_P6.md``.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional
from src.agents.p4_codegen.paths import safe_relative_path
from src.tools.docker_environment import disable_container_proxies, docker_cli_environment


#: Locally built, reproducible P5 sandbox image (see docker/sandbox/Dockerfile).
#: Execution must use this pinned image; there is no fallback to host execution.
SANDBOX_IMAGE = "ai-dev-env-sandbox:1.0"

#: Upper bound (seconds) for the ``docker rm -f`` cleanup of a timed-out run.
#: Kept short so a wedged Docker daemon cannot stall the sandbox indefinitely.
CONTAINER_CLEANUP_TIMEOUT = 10


@dataclass
class RunOutcome:
    """Result of running pytest against a generated project in the sandbox.

    ``cleanup_error`` reports a container that could not be force-removed after
    a timeout. It is purely diagnostic: the timeout itself is still conveyed by
    ``stderr``/``failures``, so a failed cleanup never masks the real reason a
    run did not complete.
    """

    executed: bool = False
    passed: bool = False
    returncode: Optional[int] = None
    stdout: str = ""
    stderr: str = ""
    coverage_percent: float = 0.0
    failures: List[str] = field(default_factory=list)
    skipped_reason: str = ""
    cleanup_error: str = ""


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
    """Runs generated tests inside the hardened Docker sandbox, opt-in only.

    The host interpreter is never used to run generated code. Construction is
    cheap and side-effect free; all isolation is applied by
    :meth:`_build_docker_command` at execution time.
    """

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
        """Materialise files and run pytest inside the Docker sandbox.

        Execution only ever happens inside the isolated container - there is no
        host fallback. It remains strictly opt-in via ``allow_execution``.
        """
        if not self.allow_execution:
            return RunOutcome(
                executed=False,
                skipped_reason=(
                    "Execution is disabled by default. Generated code is never "
                    "run unless allow_execution=True is passed explicitly. "
                    "When enabled it runs only inside the Docker sandbox."
                ),
            )

        test_modules = [
            path for path in test_files
            if path.endswith(".py") and (
                path.replace("\\", "/").rsplit("/", 1)[-1].startswith("test_")
                or path.endswith("_test.py")
            )
        ]
        if not test_modules:
            return RunOutcome(skipped_reason="No pytest modules were available for execution.")

        # Docker is mandatory. Refuse clearly instead of falling back to the
        # host, which would execute untrusted generated code unisolated.
        if shutil.which("docker") is None:
            return RunOutcome(
                executed=False,
                passed=False,
                skipped_reason=(
                    "Docker is unavailable: the 'docker' CLI was not found on "
                    "PATH. The P5 sandbox requires Docker to run generated "
                    "tests in isolation; host execution is never used as a "
                    "fallback."
                ),
                failures=["Docker executable not found on PATH."],
            )

        workdir = Path(tempfile.mkdtemp(prefix="p5_sandbox_"))
        # Unique per-execution name so a timed-out container can be force-removed
        # by name; otherwise a survivor would be untraceable and keep running.
        container_name = f"p5-sandbox-{uuid.uuid4().hex}"
        try:
            try:
                paths = [safe_relative_path(path).casefold() for path in (*code_files, *test_files)]
                if len(paths) != len(set(paths)):
                    raise ValueError("Overlapping source or test paths.")
                self._materialise(workdir, code_files)
                self._materialise(workdir, test_files)
            except (ValueError, OSError):
                return RunOutcome(
                    skipped_reason="Could not stage generated files safely.",
                    failures=["Invalid or conflicting sandbox file paths."],
                )

            args = self._build_docker_command(
                workdir,
                with_coverage=with_coverage,
                container_name=container_name,
            )
            # Select only reviewed test modules.
            args += ["--", *(f"./{safe_relative_path(path)}" for path in test_modules)]
            try:
                proc = subprocess.run(
                    args,
                    capture_output=True,
                    text=True,
                    timeout=self.timeout,
                    env=docker_cli_environment(),
                )
            except subprocess.TimeoutExpired:
                # Killing the docker CLI does not stop the container. Force-remove
                # it explicitly; this runs before the ``finally`` block deletes
                # the workspace the container bind-mounts, so cleanup never races
                # a live mount.
                cleanup_error = self._remove_container(container_name)
                stderr = f"pytest timed out after {self.timeout}s."
                failures = ["Test run timed out."]
                if cleanup_error:
                    # Surface the leaked container without replacing the timeout.
                    stderr = f"{stderr} Container cleanup failed: {cleanup_error}."
                    failures.append(f"Container cleanup failed: {cleanup_error}.")
                return RunOutcome(
                    executed=True,
                    passed=False,
                    returncode=None,
                    stdout="",
                    stderr=stderr,
                    failures=failures,
                    cleanup_error=cleanup_error,
                )
            except FileNotFoundError as exc:
                # docker vanished between the check and the run; still no host
                # fallback - report a clear, non-executed error.
                return RunOutcome(
                    executed=False,
                    passed=False,
                    skipped_reason=(
                        f"Docker is unavailable: could not start 'docker': {exc}"
                    ),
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
            target = base / safe_relative_path(rel_path)
            target.resolve().relative_to(base.resolve())
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content or "", encoding="utf-8")

    @staticmethod
    def _remove_container(
        container_name: str, timeout: int = CONTAINER_CLEANUP_TIMEOUT
    ) -> str:
        """Force-remove a container left behind by a timed-out execution.

        Returns an empty string on success, or a short human-readable message
        describing why cleanup failed. Reporting - rather than raising - keeps
        the original timeout intact: a wedged daemon or a vanished CLI must
        never replace the real reason the run did not complete. A
        ``docker rm -f`` on an already-removed container exits non-zero, which
        is equally harmless and worth surfacing for diagnosis only.
        """
        if not container_name:
            return "no container name supplied; nothing to clean up"
        try:
            proc = subprocess.run(
                ["docker", "rm", "-f", container_name],
                capture_output=True,
                text=True,
                timeout=timeout,
                env=docker_cli_environment(),
            )
        except subprocess.TimeoutExpired:
            return (
                f"docker rm -f {container_name} timed out after {timeout}s; "
                "the container may still be running"
            )
        except (subprocess.SubprocessError, OSError) as exc:
            # Missing docker is an OSError; other subprocess faults are
            # SubprocessError. Neither may turn a timeout into a crash.
            return f"could not run docker rm -f {container_name}: {exc}"

        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip()
            message = (
                f"docker rm -f {container_name} exited with {proc.returncode}"
            )
            return f"{message}: {detail}" if detail else message
        return ""

    # -- docker command construction ---------------------------------------
    def _build_docker_command(
        self,
        workdir: Path,
        with_coverage: bool = True,
        container_name: str | None = None,
    ) -> List[str]:
        """Build the hardened ``docker run`` argv for the sandbox image.

        The returned command is *not* executed here - this helper only
        constructs the argument vector so the run logic and its tests can share
        one authoritative definition of the security posture. The container is:

        * fully network-isolated (``--network none``),
        * run as the image's unprivileged UID/GID (``--user 10001:10001``),
        * bounded in memory, CPU and process count,
        * stripped of all Linux capabilities and privilege escalation,
        * given a read-only root filesystem with a small writable ``/tmp``.

        The generated workspace is bind-mounted read-only at ``/workspace`` so
        the container can never modify the host, and ``HOME``/coverage output
        are redirected to the throwaway ``/tmp`` tmpfs. Neither the repository,
        ``.env``, API keys nor the Docker socket are ever mounted.
        """
        # Docker Desktop on Windows accepts forward-slash host paths.
        host_path = str(workdir).replace("\\", "/")

        command: List[str] = [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "--user",
            "10001:10001",
            "--workdir",
            "/workspace",
            "--memory",
            "512m",
            "--memory-swap",
            "512m",
            "--cpus",
            "1.0",
            "--pids-limit",
            "128",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=64m,mode=1777",
            "-e",
            "HOME=/tmp",
            "-e",
            "PYTHONDONTWRITEBYTECODE=1",
            "-e",
            "PYTHONUNBUFFERED=1",
            "-e",
            "PYTHONHASHSEED=0",
        ]
        if with_coverage:
            # Keep the coverage data file inside the writable tmpfs.
            command += ["-e", "COVERAGE_FILE=/tmp/.coverage"]

        # A unique, predictable name lets the timeout path remove a survivor.
        if container_name:
            command += ["--name", container_name]

        # Read-only bind mount of the throwaway workspace (only generated files).
        command += ["-v", f"{host_path}:/workspace:ro"]

        command += disable_container_proxies()
        # Never pull: only the locally built, pinned image may be used.
        command += ["--pull", "never"]

        command.append(SANDBOX_IMAGE)

        # Explicit pytest invocation; disable the cache plugin because the
        # workspace is read-only and caching would attempt a write. "-c
        # /dev/null" ignores any config file in the generated code, but it also
        # makes /dev the rootdir, so node ids came out as "../dev::test_x"
        # without their file. --rootdir restores "tests/test_x.py::test_x".
        command += ["python", "-m", "pytest", "-q", "--no-header", "-c", "/dev/null",
                    "--rootdir", "/workspace", "-p", "no:cacheprovider"]
        if with_coverage:
            command += ["--cov=.", "--cov-branch", "--cov-report=term", "--cov-config=/dev/null"]

        return command

