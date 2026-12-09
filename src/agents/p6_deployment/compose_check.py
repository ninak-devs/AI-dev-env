"""Opt-in P6 check: start the generated deployment itself with docker compose.

The default P6 verification (``runtime.py``) runs ``run.sh`` and
``healthcheck.sh`` in a locked-down image with a Dockerfile of its own: no
network, read-only, nothing from the generated Dockerfile is executed. It
does not test the generated Dockerfile or compose file.

This check does. It writes the code and the generated deployment files into
one build context, runs ``docker compose up --build --wait`` and removes
containers, volumes and images again. That executes the generated build
steps with network access (the base image and ``pip install`` need it), so it
is off by default and runs only after the locked-down check has passed.

Three things the generated compose file sets are reset for the check, so it
can run next to a deployment that is already up and never replaces its image:
published host ports, fixed container names and image names. Health checks
still run inside the containers.

Like ``runtime.py``, the log keeps Docker's own messages and the service
states, not the containers' output; ``scripts/package_deployment.py --check``
shows the logs.
"""

from __future__ import annotations

import subprocess
import uuid
from pathlib import Path
from typing import Dict, List, Tuple

from src.agents.p4_codegen.paths import safe_relative_path
from src.core.state import DeploymentArtefacts
from src.tools.docker_environment import docker_cli_environment

COMPOSE_FILE = "docker-compose.yml"
OVERRIDE_FILE = "compose.p6-check.yml"

#: The generated deployment files and the names they get in the build context.
_DEPLOYMENT_FILES = {
    "Dockerfile": "dockerfile",
    COMPOSE_FILE: "docker_compose",
    "run.sh": "run_script",
    "healthcheck.sh": "healthcheck_script",
    ".env.example": "env_template",
}


def write_bundle(files: Dict[str, str], artefacts: DeploymentArtefacts, target: Path) -> List[str]:
    """Write the code and the generated deployment files into ``target``.

    The in-memory twin of ``bundle.assemble_bundle``. Shell scripts get LF
    line endings. A code file named like a deployment file is refused.
    """
    planned: Dict[str, str] = {}
    for name, content in files.items():
        planned[safe_relative_path(name)] = content
    for name, field in _DEPLOYMENT_FILES.items():
        content = getattr(artefacts, field) or ""
        if not content.strip():
            continue
        if name in planned:
            raise ValueError(f"The code contains {name}, which the deployment also writes.")
        planned[name] = content.rstrip("\n") + "\n"
    for name in ("Dockerfile", COMPOSE_FILE):
        if name not in planned:
            raise ValueError(f"The deployment has no {name}.")

    root = target.resolve()
    for rel, content in planned.items():
        out = (root / rel).resolve()
        if root not in out.parents:
            raise ValueError(f"{rel!r} resolves outside the build context.")
        out.parent.mkdir(parents=True, exist_ok=True)
        if rel.endswith(".sh"):
            content = content.replace("\r\n", "\n")
        out.write_text(content, encoding="utf-8", newline="\n")
    return sorted(planned)


def _override(services: List[str]) -> str:
    """No host ports, container names or image names of the real deployment."""
    lines = ["services:"]
    for service in services:
        lines += [
            f"  {service}:",
            "    ports: !reset []",
            "    container_name: !reset null",
            "    image: !reset null",
        ]
    return "\n".join(lines) + "\n"


def _last_line(text: str) -> str:
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    return lines[-1] if lines else "no output"


def compose_check(
    executable: str, bundle: Path, timeout: int = 600, wait_timeout: int = 120
) -> Tuple[bool, str]:
    """Build and start the bundle; True when every service is up (and healthy)."""
    project = f"p6-compose-{uuid.uuid4().hex[:12]}"

    def compose(*args: str, limit: int = 60) -> subprocess.CompletedProcess:
        return subprocess.run(
            [executable, "compose", "--project-name", project, "-f", COMPOSE_FILE, *args],
            cwd=bundle, env=docker_cli_environment(), timeout=limit, check=False,
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            encoding="utf-8", errors="replace",
        )

    messages: List[str] = []
    ok = False
    started = False
    try:
        listed = compose("config", "--services")
        if listed.returncode:
            return False, f"The compose file is invalid: {_last_line(listed.stderr)}"
        services = [s.strip() for s in listed.stdout.splitlines() if s.strip()]
        (bundle / OVERRIDE_FILE).write_text(_override(services), encoding="utf-8", newline="\n")

        started = True
        up = compose("-f", OVERRIDE_FILE, "up", "--detach", "--build", "--wait",
                     "--wait-timeout", str(wait_timeout), limit=timeout)
        states = compose("-f", OVERRIDE_FILE, "ps", "--all", "--format",
                         "{{.Service}}: {{.State}} {{.Health}}")
        listing = [line.strip() for line in states.stdout.splitlines() if line.strip()]
        messages.append("Services: " + ("; ".join(listing) if listing else "none started"))
        if up.returncode:
            messages.append(f"docker compose up failed: {_last_line(up.stderr)}")
        else:
            ok = True
            messages.append(
                f"docker compose started all {len(services)} service(s); health checks "
                "passed where defined."
            )
    except subprocess.TimeoutExpired:
        messages.append(f"docker compose did not finish within {timeout} s.")
    except OSError:
        messages.append("Could not start the Docker CLI.")
    finally:
        if started:
            try:
                down = compose("-f", OVERRIDE_FILE, "down", "--volumes", "--rmi", "local",
                               "--remove-orphans", limit=300)
                if down.returncode:
                    ok = False
                    messages.append("Could not remove the compose project " + project + ".")
            except (subprocess.TimeoutExpired, OSError):
                ok = False
                messages.append("Could not remove the compose project " + project + ".")
    return ok, "\n".join(messages)
