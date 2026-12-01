"""Deterministic unit tests for the P5 Docker sandbox (``SandboxRunner``).

Every test mocks ``subprocess.run`` and ``shutil.which``: no container is ever
started, no Docker daemon is contacted and no network is used. The suite covers:

* execution is disabled by default and never shells out,
* the ``docker run`` command carries the full hardening flag set,
* a missing Docker CLI yields a clear error instead of a host fallback,
* every execution gets its own unique container name,
* a timeout force-removes the container before the workspace is deleted,
* a failed cleanup is reported without masking the original timeout,
* coverage and failure summaries are parsed from pytest output.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile

from src.agents.p5_testing.sandbox import SANDBOX_IMAGE, RunOutcome, SandboxRunner


class _FakeCompleted:
    """Minimal stand-in for ``subprocess.CompletedProcess``."""

    def __init__(self, returncode: int = 0, stdout: str = "", stderr: str = "") -> None:
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def _value_after(args: list[str], flag: str) -> str:
    """Return the token immediately following ``flag`` in ``args``."""
    assert flag in args, f"expected {flag!r} in docker argv, got: {args}"
    return args[args.index(flag) + 1]


def test_source_and_test_paths_cannot_overlap(monkeypatch, tmp_path):
    monkeypatch.setattr(shutil, "which", lambda name: "docker")
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))

    def fail_if_started(*args, **kwargs):
        raise AssertionError("Conflicting files reached Docker.")

    monkeypatch.setattr(subprocess, "run", fail_if_started)
    outcome = SandboxRunner(allow_execution=True).run(
        {"tests/Test_app.py": "source"},
        {"tests/test_app.py": "test"},
    )
    assert not outcome.executed
    assert "conflicting" in outcome.failures[0]
    assert not list(tmp_path.iterdir())


# -- 1. Execution disabled by default --------------------------------------
def test_execution_disabled_by_default_never_calls_docker(monkeypatch):
    calls: list = []

    def _explode(*args, **kwargs):  # pragma: no cover - must not be reached
        calls.append(args)
        raise AssertionError("subprocess.run must not be called when disabled")

    monkeypatch.setattr(subprocess, "run", _explode)

    runner = SandboxRunner()  # allow_execution defaults to False
    assert runner.allow_execution is False

    outcome = runner.run(
        {"app/calc.py": "def add(a, b):\n    return a + b\n"},
        {"tests/test_calc.py": "def test_add():\n    assert True\n"},
    )

    assert isinstance(outcome, RunOutcome)
    assert outcome.executed is False
    assert outcome.passed is False
    assert outcome.returncode is None
    assert "allow_execution" in outcome.skipped_reason
    # Nothing was executed - not even a docker invocation.
    assert calls == []


def _enable_docker(monkeypatch) -> None:
    """Pretend the docker CLI is on PATH; no daemon is contacted."""
    monkeypatch.setattr(
        shutil, "which", lambda name: "docker" if name == "docker" else None
    )


def _pin_workspace(monkeypatch, tmp_path, name: str = "p5_ws") -> str:
    """Redirect the throwaway workspace into pytest's tmp_path."""
    workdir = tmp_path / name
    monkeypatch.setattr(tempfile, "mkdtemp", lambda *a, **k: str(workdir))
    return str(workdir)


# -- 2. Docker security flags ----------------------------------------------
def test_docker_run_command_applies_all_security_flags(monkeypatch, tmp_path):
    _pin_workspace(monkeypatch, tmp_path, "p5_work")
    _enable_docker(monkeypatch)

    captured: dict = {}

    def _fake_run(args, **kwargs):
        captured["args"] = list(args)
        captured["kwargs"] = kwargs
        return _FakeCompleted(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", _fake_run)

    runner = SandboxRunner(allow_execution=True)
    outcome = runner.run(
        {"app/calc.py": "def add(a, b):\n    return a + b\n"},
        {"tests/test_calc.py": "def test_add():\n    assert True\n"},
    )

    assert outcome.executed is True
    assert outcome.passed is True

    args = captured["args"]
    assert args[0] == "docker"
    assert args[1] == "run"

    # Isolation from the network and the host.
    assert _value_after(args, "--network") == "none"
    assert _value_after(args, "--user") == "10001:10001"
    assert _value_after(args, "--workdir") == "/workspace"

    # Resource and process limits.
    assert _value_after(args, "--memory") == "512m"
    assert _value_after(args, "--memory-swap") == "512m"
    assert _value_after(args, "--cpus") == "1.0"
    assert _value_after(args, "--pids-limit") == "128"

    # No capabilities, no privilege escalation, read-only root filesystem.
    assert _value_after(args, "--cap-drop") == "ALL"
    assert _value_after(args, "--security-opt") == "no-new-privileges"
    assert "--read-only" in args

    # Writable scratch space is a hardened tmpfs.
    tmpfs = _value_after(args, "--tmpfs")
    assert "noexec" in tmpfs
    assert "nosuid" in tmpfs
    assert "size=64m" in tmpfs

    # Only the pinned local image, never pulled.
    assert _value_after(args, "--pull") == "never"
    assert args.index(SANDBOX_IMAGE) == args.index("--pull") + 2

    # The generated workspace is bind-mounted read-only; nothing else is mounted.
    mounts = [args[i + 1] for i, token in enumerate(args) if token == "-v"]
    assert len(mounts) == 1
    assert mounts[0].endswith(":/workspace:ro")
    assert not any("docker.sock" in arg for arg in args)
    assert not any(".env" in arg for arg in args)

    # The execution timeout is passed through to subprocess.run.
    assert captured["kwargs"]["timeout"] == runner.timeout


# -- 3. Docker unavailable - no host fallback ------------------------------
def test_docker_unavailable_returns_error_without_host_fallback(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: None)

    def _no_filesystem(*args, **kwargs):  # pragma: no cover - must not be reached
        raise AssertionError("no temp dir should be created without docker")

    monkeypatch.setattr(tempfile, "mkdtemp", _no_filesystem)

    calls: list = []

    def _explode(*args, **kwargs):  # pragma: no cover - must not be reached
        calls.append(args)
        raise AssertionError("host execution is never a fallback")

    monkeypatch.setattr(subprocess, "run", _explode)

    runner = SandboxRunner(allow_execution=True)
    outcome = runner.run(
        {"app/calc.py": "print('hi')\n"},
        {"tests/test_calc.py": "def test_x():\n    assert True\n"},
    )

    assert isinstance(outcome, RunOutcome)
    assert outcome.executed is False
    assert outcome.passed is False
    assert "Docker is unavailable" in outcome.skipped_reason
    assert "fallback" in outcome.skipped_reason
    assert outcome.failures  # the error is surfaced, not swallowed
    # Neither docker nor any host process was started.
    assert calls == []


# -- 4. Every execution gets a unique container name -----------------------
def test_separate_executions_use_unique_container_names(monkeypatch, tmp_path):
    from itertools import count

    counter = count()

    def _mkdtemp(*args, **kwargs):
        # A distinct workspace per run, created on demand by _materialise.
        return str(tmp_path / f"ws_{next(counter)}")

    monkeypatch.setattr(tempfile, "mkdtemp", _mkdtemp)
    _enable_docker(monkeypatch)

    seen: list = []

    def _fake_run(args, **kwargs):
        seen.append(list(args))
        return _FakeCompleted(returncode=0)

    monkeypatch.setattr(subprocess, "run", _fake_run)

    runner = SandboxRunner(allow_execution=True)
    files = {"app/calc.py": "def add(a, b):\n    return a + b\n"}
    tests = {"tests/test_calc.py": "def test_add():\n    assert True\n"}

    runner.run(files, tests)
    runner.run(files, tests)

    assert len(seen) == 2
    names = [_value_after(args, "--name") for args in seen]

    # A name is assigned exactly once per execution and is unpredictable.
    for args, name in zip(seen, names):
        assert args.count("--name") == 1
        assert name.startswith("p5-sandbox-")
        assert len(name) > len("p5-sandbox-")

    # Two runs never share a name, so a leftover container stays traceable.
    assert names[0] != names[1]


# -- 5. Timeout force-removes the container before the workspace goes away --
def test_timeout_removes_container_before_workspace_deletion(monkeypatch, tmp_path):
    from pathlib import Path

    workdir = _pin_workspace(monkeypatch, tmp_path)
    _enable_docker(monkeypatch)

    observed: dict = {}

    def _fake_run(args, **kwargs):
        if args[1] == "run":
            raise subprocess.TimeoutExpired(cmd=args, timeout=kwargs.get("timeout"))
        # This is ``docker rm -f <name>``. Record whether the bind-mount source
        # still exists: it must, or we would delete a directory a live container
        # still has mounted.
        observed["rm_args"] = list(args)
        observed["workspace_present"] = Path(workdir).is_dir()
        return _FakeCompleted(returncode=0)

    monkeypatch.setattr(subprocess, "run", _fake_run)

    runner = SandboxRunner(allow_execution=True, timeout=5)
    outcome = runner.run(
        {"app/calc.py": "def add(a, b):\n    return a + b\n"},
        {"tests/test_calc.py": "def test_add():\n    assert True\n"},
    )

    # The timeout is still reported through the unchanged RunOutcome contract.
    assert outcome.executed is True
    assert outcome.passed is False
    assert outcome.returncode is None
    assert "timed out" in outcome.stderr
    assert outcome.failures == ["Test run timed out."]
    # A successful cleanup leaves nothing to report.
    assert outcome.cleanup_error == ""

    # Force-removal happened, by name, against the container that ran.
    assert observed["rm_args"][:3] == ["docker", "rm", "-f"]
    assert observed["rm_args"][3].startswith("p5-sandbox-")

    # Cleanup ran before rmtree: the workspace existed during removal and is
    # gone by the time run() returns.
    assert observed["workspace_present"] is True
    assert not Path(workdir).exists()


# -- 6. A failing cleanup is reported, never masking the original timeout ---
def test_cleanup_failure_is_reported_without_masking_the_timeout(
    monkeypatch, tmp_path
):
    _pin_workspace(monkeypatch, tmp_path)
    _enable_docker(monkeypatch)

    def _fake_run(args, **kwargs):
        # Both the run and the ``docker rm -f`` cleanup time out (wedged daemon).
        raise subprocess.TimeoutExpired(cmd=args, timeout=kwargs.get("timeout"))

    monkeypatch.setattr(subprocess, "run", _fake_run)

    runner = SandboxRunner(allow_execution=True, timeout=5)
    outcome = runner.run(
        {"app/calc.py": "print('hi')\n"},
        {"tests/test_calc.py": "def test_x():\n    assert True\n"},
    )

    # The cleanup fault is captured, not raised...
    assert isinstance(outcome, RunOutcome)
    assert outcome.executed is True
    assert outcome.passed is False
    assert outcome.returncode is None

    # ...and reported explicitly, so a leaked container is diagnosable.
    assert outcome.cleanup_error
    assert "docker rm -f" in outcome.cleanup_error
    assert "timed out after" in outcome.cleanup_error

    # The original timeout still leads: it is the primary failure reason.
    assert outcome.stderr.startswith("pytest timed out after 5s.")
    assert "Container cleanup failed" in outcome.stderr
    assert outcome.failures[0] == "Test run timed out."
    assert any("Container cleanup failed" in f for f in outcome.failures)


# -- 7. Coverage and failure parsing ---------------------------------------
def test_parses_coverage_percent_and_failure_lines(monkeypatch, tmp_path):
    _pin_workspace(monkeypatch, tmp_path)
    _enable_docker(monkeypatch)

    stdout = (
        "FAILED tests/test_calc.py::test_add - assert 1 == 3\n"
        "ERROR tests/test_calc.py::test_setup - RuntimeError: boom\n"
        "TOTAL        120     20    83%\n"
    )
    stderr = "short test summary info\nFAILED tests/test_calc.py::test_mul\n"

    captured: dict = {}

    def _fake_run(args, **kwargs):
        captured["args"] = list(args)
        return _FakeCompleted(returncode=1, stdout=stdout, stderr=stderr)

    monkeypatch.setattr(subprocess, "run", _fake_run)

    runner = SandboxRunner(allow_execution=True)
    outcome = runner.run(
        {"app/calc.py": "def add(a, b):\n    return a - b\n"},
        {"tests/test_calc.py": "def test_add():\n    assert False\n"},
    )

    # Coverage comes from the pytest-cov TOTAL row.
    assert outcome.coverage_percent == 83.0
    # Coverage was requested through the container command.
    assert "--cov=." in captured["args"]
    assert "--cov-report=term" in captured["args"]
    assert "-e" in captured["args"]
    assert "COVERAGE_FILE=/tmp/.coverage" in captured["args"]

    # Failures from stdout and stderr are collected verbatim and in order.
    assert outcome.failures == [
        "FAILED tests/test_calc.py::test_add - assert 1 == 3",
        "ERROR tests/test_calc.py::test_setup - RuntimeError: boom",
        "FAILED tests/test_calc.py::test_mul",
    ]

    # A non-zero exit means failure, with stdout/stderr preserved for healing.
    assert outcome.executed is True
    assert outcome.passed is False
    assert outcome.returncode == 1
    assert outcome.stdout == stdout
    assert outcome.stderr == stderr

    # Without coverage requested nothing is parsed and no --cov flag is sent.
    def _fake_run_plain(args, **kwargs):
        captured["args"] = list(args)
        return _FakeCompleted(returncode=0, stdout=stdout, stderr="")

    monkeypatch.setattr(subprocess, "run", _fake_run_plain)
    plain = runner.run(
        {"app/calc.py": "def add(a, b):\n    return a + b\n"},
        {"tests/test_calc.py": "def test_add():\n    assert True\n"},
        with_coverage=False,
    )
    assert plain.coverage_percent == 0.0
    assert "--cov=." not in captured["args"]
    assert "COVERAGE_FILE=/tmp/.coverage" not in captured["args"]
