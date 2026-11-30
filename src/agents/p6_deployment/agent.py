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
from typing import List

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


class _DeploymentPayload(BaseModel):
    """Schema the LLM must return for P6."""

    dockerfile: str = ""
    docker_compose: str = ""
    run_script: str = ""
    healthcheck_script: str = ""
    env_template: str = ""


class DeploymentAgent:
    """Generates and validates container deployment artefacts."""

    def __init__(self, llm_client: LLMClient | None = None) -> None:
        self.llm = llm_client or LLMClient()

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