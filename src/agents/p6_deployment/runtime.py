"""Build and verify a generated app with repository-controlled Docker commands."""

from __future__ import annotations

import subprocess
import time
import uuid
from pathlib import Path

from src.tools.docker_environment import disable_container_proxies, docker_cli_environment

VERIFICATION_LABEL = "ai-dev-env.p6-verification"

# No build step executes anything copied from the context.
VERIFICATION_DOCKERFILE = """FROM docker.io/library/python:3.12.7-slim-bookworm
WORKDIR /app
COPY . /app/
ENV HOME=/tmp PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 10001:10001
HEALTHCHECK --interval=2s --timeout=2s --retries=3 CMD ["/bin/sh", "/app/healthcheck.sh"]
ENTRYPOINT ["/bin/sh", "/app/run.sh"]
"""


class VerificationError(RuntimeError):
    """A Docker operation failed or exceeded its time limit."""


def _docker(executable: str, stage: str, args: list[str], timeout: float) -> str:
    # Keep Docker Desktop's OS/config discovery working without forwarding LLM
    # credentials, Docker context overrides, or proxy environment variables.
    try:
        result = subprocess.run(
            [executable, *args], env=docker_cli_environment(), timeout=timeout, check=False,
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, encoding="utf-8", errors="replace",
        )
    except subprocess.TimeoutExpired as exc:
        raise VerificationError(f"{stage} timed out.") from exc
    except OSError as exc:
        raise VerificationError(f"{stage} could not start the Docker CLI.") from exc
    if result.returncode:
        # Docker output may contain application-controlled text. Keep only
        # fixed diagnostics, including idempotent cleanup of absent resources.
        if stage == "Container removal" and result.stderr.startswith(
            "Error response from daemon: No such container:"
        ):
            return ""
        if stage == "Image removal" and result.stderr.startswith(
            "Error response from daemon: No such image:"
        ):
            return ""
        raise VerificationError(f"{stage} failed (Docker exit {result.returncode}).")
    return result.stdout.strip()


def verify(executable: str, context: Path, build_timeout: int,
           health_timeout: int) -> tuple[bool, str]:
    """Build, start, verify and remove uniquely named temporary resources."""
    name = f"p6-verify-{uuid.uuid4().hex}"
    image = f"{name}:local"
    messages = []
    startup_attempted = False
    success = False
    try:
        _docker(executable, "Image build",
                ["build", "--network", "none", "--label", f"{VERIFICATION_LABEL}=true",
                 "--tag", image, str(context)],
                build_timeout)
        messages.append("Image built.")
        startup_attempted = True
        _docker(executable, "Container startup", [
            "run", "--detach", "--name", name, "--pull", "never",
            "--network", "none", "--user", "10001:10001", "--read-only",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--memory", "512m", "--memory-swap", "512m", "--cpus", "1",
            "--pids-limit", "128", "--log-driver", "none",
            "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777",
            *disable_container_proxies(),
            image,
        ], min(30, health_timeout))
        messages.append("Container started.")
        deadline = time.monotonic() + health_timeout
        while (remaining := deadline - time.monotonic()) > 0:
            state = _docker(executable, "Health inspection", [
                "inspect", "--type", "container", "--format",
                "{{.State.Status}} {{.State.Health.Status}} {{.State.ExitCode}}", name,
            ], min(5, remaining))
            status, health, exit_code = (state.split() + ["", "", ""])[:3]
            if (status, health) == ("running", "healthy"):
                messages.append("Container passed its health probe.")
                success = True
                break
            if status != "running":
                # Only Docker's own integer is shown; container logs stay hidden.
                code = f" with code {exit_code}" if exit_code.lstrip("-").isdigit() else ""
                raise VerificationError(
                    f"Container exited{code} before it passed its health probe. "
                    "run.sh must keep the container running; a CLI app needs a "
                    "long-running mode after its checks."
                )
            if health != "starting":
                raise VerificationError(
                    "Container reported an unhealthy state: healthcheck.sh failed "
                    "three times in a row."
                )
            time.sleep(min(0.5, max(0, deadline - time.monotonic())))
        else:
            raise VerificationError("Container health verification timed out.")
    except VerificationError as exc:
        messages.append(str(exc))
    finally:
        cleanup_failed = False
        removals = [("Image removal", ["image", "rm", image])]
        if startup_attempted:
            removals.insert(0, ("Container removal", ["rm", "-f", "-v", name]))
        for stage, args in removals:
            try:
                _docker(executable, stage, args, 10)
            except VerificationError as exc:
                cleanup_failed = True
                messages.append(f"{exc} Check Docker resources named {name}.")
        if not cleanup_failed:
            messages.append("Temporary Docker resources removed.")
    return success and not cleanup_failed, "\n".join(messages)
