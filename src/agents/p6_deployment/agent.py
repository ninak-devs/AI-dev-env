"""Phase P6 - deployment artefact generation and validation.

The agent generates a Dockerfile, docker-compose file, entrypoint, healthcheck
and an environment template, then validates them deterministically before a
developer can approve:

* base image is a pinned slim Python 3.12 image,
* a non-root user is created and used,
* no secrets / keys are baked into any artefact,
* a HEALTHCHECK or healthcheck script is present,
* compose file exists and does not enable privileged mode.

Actually building or running the container is left to the operator; the agent
only produces and checks the files (execution requires explicit approval in
the UI/CLI).
"""

from __future__ import annotations

import re
import shutil
import tempfile
from pathlib import Path
from typing import Dict, List, Set

from pydantic import BaseModel

from src.agents.p6_deployment.prompts import P6_DEPLOYMENT_SYSTEM_PROMPT
from src.core.llm import LLMClient
from src.core.state import DeploymentArtefacts, GeneratedCode, RequirementsDocument

_SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9]{16,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"(?i)api[_-]?key\s*=\s*[^\s]*[A-Za-z0-9]{12,}"),
    re.compile(r"(?i)password\s*=\s*['\"]?[^\s'\"]{6,}"),
]

# ---------------------------------------------------------------------------
# Build context safety rules (used by DeploymentAgent._write_context)
# ---------------------------------------------------------------------------
_WINDOWS_DRIVE = re.compile(r"^[A-Za-z]:")

_MAX_CONTEXT_FILES = 256
_MAX_CONTEXT_FILE_BYTES = 2 * 1024 * 1024
_MAX_CONTEXT_TOTAL_BYTES = 32 * 1024 * 1024

#: Files the agent writes itself; generated sources must never shadow them.
_RESERVED_CONTEXT_NAMES = {
    "dockerfile",
    "docker-compose.yml",
    "docker-compose.yaml",
    "compose.yml",
    "compose.yaml",
    ".dockerignore",
    "run.sh",
    "healthcheck.sh",
}

#: Host configuration / credential files that must never enter a build context.
_SECRET_FILE_NAMES = {
    ".env",
    ".env.local",
    ".env.production",
    ".netrc",
    ".npmrc",
    ".pypirc",
    ".git-credentials",
    ".htpasswd",
    "credentials",
    "credentials.json",
    "secrets.json",
    "secrets.yaml",
    "secrets.yml",
}
_SECRET_FILE_PREFIXES = (".env.", "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519")
_SECRET_FILE_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".keystore", ".jks", ".ppk")


def _safe_context_path(name: str) -> str:
    """Normalise ``name`` to a relative POSIX path, or raise ``ValueError``.

    Rejects absolute paths, Windows drive/UNC paths, home-relative paths,
    path traversal, NUL bytes and repository metadata. The result is always a
    plain relative path that stays inside the temporary context directory.
    """
    if not isinstance(name, str) or not name.strip():
        raise ValueError("empty file name")
    candidate = name.strip()
    if "\x00" in candidate:
        raise ValueError("file name contains a NUL byte")
    if candidate.startswith(("/", "\\", "~")):
        raise ValueError("absolute or home-relative path")
    if _WINDOWS_DRIVE.match(candidate) or candidate.startswith("\\\\"):
        raise ValueError("Windows drive or UNC path")
    if Path(candidate).is_absolute() or Path(candidate).drive:
        raise ValueError("absolute path")
    parts = re.split(r"[\\/]+", candidate)
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError("path traversal or empty path segment")
    if any(part.lower() == ".git" for part in parts):
        raise ValueError("refusing to copy repository metadata")
    return "/".join(parts)


def _is_secret_filename(rel_path: str) -> bool:
    """True when the last path segment looks like a credential/host file."""
    base = rel_path.rsplit("/", 1)[-1].lower()
    return (
        base in _SECRET_FILE_NAMES
        or base.startswith(_SECRET_FILE_PREFIXES)
        or base.endswith(_SECRET_FILE_SUFFIXES)
    )


class _DeploymentPayload(BaseModel):
    """Schema the LLM must return for P6."""

    dockerfile: str = ""
    docker_compose: str = ""
    run_script: str = ""
    healthcheck_script: str = ""
    env_template: str = ""


class DeploymentAgent:
    """Generates and validates container deployment artefacts.

    Generation is always available. Actually building and starting the
    container is gated behind ``allow_execution``: unlike P4/P5 it defaults to
    ``False`` so that merely constructing an agent never touches Docker. The
    ``build_timeout`` and ``health_timeout`` bounds are stored now so the
    execution path can enforce them without changing this signature later.
    """

    def __init__(
        self,
        llm_client: LLMClient | None = None,
        allow_execution: bool = False,
        build_timeout: int = 600,
        health_timeout: int = 60,
    ) -> None:
        self.llm = llm_client or LLMClient()
        self.allow_execution = allow_execution
        self.build_timeout = build_timeout
        self.health_timeout = health_timeout

    # -- build context -----------------------------------------------------
    def _write_context(
        self, code: GeneratedCode, artefacts: DeploymentArtefacts
    ) -> Path:
        """Materialise generated files plus the Dockerfile into a temp context.

        Only in-memory artefacts are written: the repository is never copied
        and no host environment variable or API key is read, forwarded or
        baked in. Generated scripts and compose files are written as data and
        never executed. Unsafe names (absolute, Windows drive, traversal,
        reserved deployment files, secret files) and secret-looking content
        are rejected before anything is written.

        Returns the temporary directory, which the caller owns and must
        delete (``shutil.rmtree``) once the build finished or was abandoned.
        """
        if code is None or not code.files:
            raise ValueError("Cannot prepare a build context: no generated code.")
        dockerfile = (getattr(artefacts, "dockerfile", None) or "").strip()
        if not dockerfile:
            raise ValueError(
                "Cannot prepare a build context: the Dockerfile is empty."
            )

        problems: List[str] = []
        planned: Dict[str, str] = {}
        seen: Set[str] = set()
        total_bytes = 0

        for name in sorted(code.files):
            try:
                rel = _safe_context_path(name)
            except ValueError as exc:
                problems.append(f"{name!r}: {exc}")
                continue
            if _is_secret_filename(rel):
                problems.append(f"{rel!r}: secret or host configuration file")
                continue
            if rel.rsplit("/", 1)[-1].lower() in _RESERVED_CONTEXT_NAMES:
                problems.append(
                    f"{rel!r}: collides with a generated deployment file"
                )
                continue
            if rel in seen:
                problems.append(f"{rel!r}: duplicate path")
                continue

            content = code.files[name]
            if not isinstance(content, str):
                problems.append(f"{rel!r}: content is not text")
                continue
            size = len(content.encode("utf-8"))
            if size > _MAX_CONTEXT_FILE_BYTES:
                problems.append(f"{rel!r}: file exceeds the per-file size limit")
                continue
            if len(planned) >= _MAX_CONTEXT_FILES:
                problems.append("too many files for a build context")
                break
            total_bytes += size
            if total_bytes > _MAX_CONTEXT_TOTAL_BYTES:
                problems.append("build context exceeds the total size limit")
                break
            if any(pattern.search(content) for pattern in _SECRET_PATTERNS):
                problems.append(f"{rel!r}: possible baked-in secret")
                continue

            seen.add(rel)
            planned[rel] = content

        if problems:
            raise ValueError(
                "Refusing to prepare the build context: " + "; ".join(problems)
            )

        context_dir = Path(tempfile.mkdtemp(prefix="p6_build_context_"))
        try:
            root = context_dir.resolve()
            for rel, content in planned.items():
                target = (root / rel).resolve()
                if target != root and root not in target.parents:
                    raise ValueError(
                        f"{rel!r}: resolves outside the build context"
                    )
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8", newline="\n")

            # The generated Dockerfile is always authoritative.
            (root / "Dockerfile").write_text(
                dockerfile + "\n", encoding="utf-8", newline="\n"
            )
            (root / ".dockerignore").write_text(
                "\n".join(
                    [".env*", ".git", "**/*.pem", "**/*.key", "**/secrets*"]
                )
                + "\n",
                encoding="utf-8",
                newline="\n",
            )
        except Exception:
            # Never leak a half-written context directory.
            shutil.rmtree(context_dir, ignore_errors=True)
            raise

        return context_dir

    # -- public entry point ------------------------------------------------
    def generate_deployment(
        self, req_doc: RequirementsDocument, code: GeneratedCode
    ) -> DeploymentArtefacts:
        """Generate deployment artefacts and validate them deterministically."""
        if code is None or not code.files:
            raise ValueError("Code must be generated before deployment artefacts.")

        requirements_txt = code.files.get("requirements.txt", "")
        source_overview = "\n".join(sorted(code.files.keys()))
        user_msg = (
            "Non-functional requirements:\n"
            f"{req_doc.model_dump_json(indent=2)}\n\n"
            f"Source files:\n{source_overview}\n\n"
            f"requirements.txt contents:\n{requirements_txt}\n\n"
            "Generate the deployment artefacts now."
        )
        payload = self.llm.call_structured(
            system_prompt=P6_DEPLOYMENT_SYSTEM_PROMPT,
            user_prompt=user_msg,
            response_model=_DeploymentPayload,
        )

        artefacts = DeploymentArtefacts(
            dockerfile=payload.dockerfile.strip() or None,
            docker_compose=payload.docker_compose.strip() or None,
            run_script=payload.run_script.strip() or None,
            healthcheck_script=payload.healthcheck_script.strip() or None,
            env_template=payload.env_template.strip() or None,
        )
        issues = self.validate(artefacts)
        artefacts.validation_issues = issues
        artefacts.validation_ok = not issues
        artefacts.build_status = "generated" if not issues else "generated_with_issues"
        return artefacts

    # -- execution gate (build/verify) --------------------------------------
    def build_and_verify(
        self, code: GeneratedCode, artefacts: DeploymentArtefacts
    ) -> DeploymentArtefacts:
        """Gate and prepare a real Docker build/verify of the artefacts.

        This is the first step of actual deployment. It performs every check
        that does not require Docker and records the outcome in
        ``build_status``/``build_log``. The build and run commands themselves
        are deliberately NOT issued yet.

        Outcomes, in order:

        * ``skipped`` - execution was not approved (``allow_execution=False``);
          nothing is validated or executed,
        * ``failed`` - the code or the artefacts are missing/invalid,
        * ``failed`` - the ``docker`` CLI is unavailable (never a host fallback),
        * ``generated`` - all pre-flight checks passed; ready to build.

        The passed-in ``DeploymentArtefacts`` is mutated and returned so the
        caller keeps a single object in ``ProjectState``.
        """
        # 1. Opt-in gate. Must come first: an unapproved agent touches nothing.
        if not self.allow_execution:
            artefacts.build_status = "skipped"
            artefacts.build_log = (
                "Deployment execution is disabled by default. Artefacts were "
                "generated but not built. Pass allow_execution=True to permit "
                "building and verifying the container."
            )
            return artefacts

        # 2. There must be code to package.
        if code is None or not code.files:
            artefacts.build_status = "failed"
            artefacts.build_log = (
                "Cannot build: no generated code was provided."
            )
            return artefacts

        # 3. Deterministic validation. Invalid artefacts must never be built.
        issues = self.validate(artefacts)
        artefacts.validation_issues = issues
        artefacts.validation_ok = not issues
        if issues:
            artefacts.build_status = "failed"
            artefacts.build_log = (
                "Cannot build: deployment artefacts failed validation: "
                + "; ".join(issues)
            )
            return artefacts

        # 4. Docker is mandatory. Refuse clearly instead of falling back to the
        # host, mirroring the P5 sandbox contract.
        if shutil.which("docker") is None:
            artefacts.build_status = "failed"
            artefacts.build_log = (
                "Cannot build: Docker is unavailable - the 'docker' CLI was "
                "not found on PATH. Host execution is never used as a fallback."
            )
            return artefacts

        # 5. Pre-flight passed. Subsequent steps (docker build / compose up /
        # health verification) are not implemented yet; the status records that
        # the artefacts are ready to build rather than that they were built.
        artefacts.build_status = "generated"
        artefacts.build_log = (
            "Pre-flight checks passed (artefacts valid, Docker available). "
            "Build and health verification not yet implemented "
            f"(build_timeout={self.build_timeout}s, "
            f"health_timeout={self.health_timeout}s)."
        )
        return artefacts

    # -- validation --------------------------------------------------------
    def validate(self, artefacts: DeploymentArtefacts) -> List[str]:
        """Return deterministic problems with the artefacts (empty = ok)."""
        issues: List[str] = []
        dockerfile = artefacts.dockerfile or ""
        compose = artefacts.docker_compose or ""

        if not dockerfile.strip():
            issues.append("Dockerfile is missing.")
        else:
            if not re.search(r"(?im)^\s*FROM\s+python:3\.12.*slim", dockerfile):
                issues.append(
                    "Dockerfile should start FROM a pinned slim python:3.12 image."
                )
            if not re.search(r"(?im)^\s*USER\s+(?!root)", dockerfile):
                issues.append(
                    "Dockerfile does not switch to a non-root USER."
                )
            if "HEALTHCHECK" not in dockerfile.upper() and not artefacts.healthcheck_script:
                issues.append(
                    "No HEALTHCHECK in the Dockerfile and no healthcheck script."
                )

        if not compose.strip():
            issues.append("docker-compose file is missing.")
        else:
            if "privileged: true" in compose:
                issues.append("docker-compose enables privileged mode.")

        for label, text in (
            ("Dockerfile", dockerfile),
            ("docker-compose", compose),
            ("run script", artefacts.run_script or ""),
            ("healthcheck script", artefacts.healthcheck_script or ""),
            ("env template", artefacts.env_template or ""),
        ):
            for pattern in _SECRET_PATTERNS:
                if pattern.search(text):
                    issues.append(f"Possible baked-in secret in the {label}.")
                    break

        return issues