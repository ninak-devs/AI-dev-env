"""Deterministic tests for P6 - deployment artefact generation and validation.

Every LLM call is replaced by a queued ``StubClient`` that returns predefined
``_DeploymentPayload`` objects, so the suite is offline and hermetic (no API
key, no Docker, no network). The tests exercise the real ``DeploymentAgent``
control flow plus its deterministic ``validate`` checks.
"""

from __future__ import annotations

import pytest

from src.agents.p6_deployment.agent import (
    DeploymentAgent,
    _DeploymentPayload,
)
from src.core.state import (
    DeploymentArtefacts,
    GeneratedCode,
    RequirementsDocument,
)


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


# A deployment payload that satisfies every validation rule.
_GOOD_DOCKERFILE = (
    "FROM python:3.12-slim\n"
    "WORKDIR /app\n"
    "COPY . /app\n"
    "RUN useradd --create-home appuser\n"
    "USER appuser\n"
    'CMD ["python", "-m", "app"]\n'
)
_GOOD_COMPOSE = (
    'version: "3.9"\n'
    "services:\n"
    "  app:\n"
    "    build: .\n"
    "    ports:\n"
    '      - "8000:8000"\n'
)


def _good_payload() -> dict:
    return {
        "dockerfile": _GOOD_DOCKERFILE,
        "docker_compose": _GOOD_COMPOSE,
        "run_script": "#!/bin/sh\nexec python -m app\n",
        "healthcheck_script": "#!/bin/sh\npython -c 'import app'\n",
        "env_template": "APP_ENV=\n",
    }


def _code() -> GeneratedCode:
    return GeneratedCode(
        files={
            "app/__init__.py": "",
            "app/main.py": "print('hi')\n",
            "requirements.txt": "fastapi\n",
        }
    )


def _req() -> RequirementsDocument:
    return RequirementsDocument(raw_prompt="A tiny calculator.", is_approved=True)


# -- 1. Happy path: artefacts generated, validated and marked --------------
def test_generate_deployment_builds_valid_artefacts_and_marks_generated():
    stub = StubClient([_good_payload()])
    agent = DeploymentAgent(stub)

    result = agent.generate_deployment(_req(), _code())

    # The real schema was requested and the prompt carried the source overview.
    assert stub.calls[0]["model"] is _DeploymentPayload
    assert "Source files" in stub.calls[0]["user"]
    assert "requirements.txt" in stub.calls[0]["user"]
    assert "fastapi" in stub.calls[0]["user"]

    assert isinstance(result, DeploymentArtefacts)
    assert result.validation_ok is True
    assert result.validation_issues == []
    assert result.build_status == "generated"
    assert result.dockerfile.strip().startswith("FROM python:3.12-slim")
    assert result.docker_compose is not None
    assert result.healthcheck_script is not None
    # Only one LLM call is needed when the payload is already valid.
    assert len(stub.calls) == 1


def test_generate_deployment_trims_whitespace_and_none_empties_fields():
    payload = {
        "dockerfile": "  " + _GOOD_DOCKERFILE + "  \n",
        "docker_compose": _GOOD_COMPOSE,
        "run_script": "   ",
        "healthcheck_script": "#!/bin/sh\ntrue\n",
        "env_template": "",
    }
    agent = DeploymentAgent(StubClient([payload]))

    result = agent.generate_deployment(_req(), _code())

    # Blank artefacts are normalised to ``None`` rather than empty strings.
    assert result.run_script is None
    assert result.env_template is None
    # Dockerfile kept but stripped of surrounding whitespace.
    assert result.dockerfile.startswith("FROM python:3.12-slim")


# -- 2. Validation: hidden problems are surfaced, build marked with issues --
def test_missing_dockerfile_and_compose_are_reported_as_issues():
    payload = {
        "dockerfile": "",
        "docker_compose": "",
        "run_script": "#!/bin/sh\ntrue\n",
        "healthcheck_script": "#!/bin/sh\ntrue\n",
        "env_template": "APP_ENV=\n",
    }
    agent = DeploymentAgent(StubClient([payload]))

    result = agent.generate_deployment(_req(), _code())

    assert result.validation_ok is False
    assert result.build_status == "generated_with_issues"
    joined = "\n".join(result.validation_issues)
    assert "Dockerfile is missing" in joined
    assert "docker-compose file is missing" in joined


def test_dockerfile_must_use_pinned_slim_image_and_non_root_user():
    bad = (
        "FROM python:3.10\n"  # wrong version, not slim
        "WORKDIR /app\n"
        "HEALTHCHECK CMD python -c 'import app'\n"
        "USER root\n"  # root user
    )
    artefacts = DeploymentArtefacts(
        dockerfile=bad,
        docker_compose=_GOOD_COMPOSE,
    )
    issues = DeploymentAgent(StubClient([])).validate(artefacts)
    joined = "\n".join(issues)

    assert "pinned slim python:3.12" in joined
    assert "non-root USER" in joined


def test_healthcheck_required_when_none_present():
    # No HEALTHCHECK in the Dockerfile and no healthcheck script -> issue.
    dockerfile = (
        "FROM python:3.12-slim\n"
        "USER appuser\n"
    )
    artefacts = DeploymentArtefacts(
        dockerfile=dockerfile,
        docker_compose=_GOOD_COMPOSE,
        healthcheck_script=None,
    )
    issues = DeploymentAgent(StubClient([])).validate(artefacts)
    assert any("HEALTHCHECK" in issue for issue in issues)

    # Providing a healthcheck script satisfies the requirement.
    artefacts.healthcheck_script = "#!/bin/sh\ntrue\n"
    assert not any(
        "No HEALTHCHECK" in issue
        for issue in DeploymentAgent(StubClient([])).validate(artefacts)
    )


def test_privileged_compose_mode_is_flagged():
    compose = _GOOD_COMPOSE + "    privileged: true\n"
    artefacts = DeploymentArtefacts(
        dockerfile=_GOOD_DOCKERFILE,
        docker_compose=compose,
        healthcheck_script="#!/bin/sh\ntrue\n",
    )
    issues = DeploymentAgent(StubClient([])).validate(artefacts)
    assert any("privileged" in issue for issue in issues)


# -- 3. Secret detection across every artefact -----------------------------
def test_secrets_baked_into_artefacts_are_detected():
    bearer = "API_KEY = 'sk-abcdefghijklmnopqrstuvwx'"  # matches sk- pattern
    password = "DATABASE_PASSWORD=hunter2hunter2"  # matches password pattern

    dockerfile = _GOOD_DOCKERFILE + f"ENV {bearer}\n"
    artefacts = DeploymentArtefacts(
        dockerfile=dockerfile,
        docker_compose=_GOOD_COMPOSE,
        run_script=f"#!/bin/sh\nexport {password}\n",
        healthcheck_script="#!/bin/sh\ntrue\n",
        env_template="TOKEN=AKIAABCDEFGHIJKLMNOP\n",  # AWS key pattern
    )
    issues = "\n".join(DeploymentAgent(StubClient([])).validate(artefacts))

    assert "secret in the Dockerfile" in issues
    assert "secret in the run script" in issues
    assert "secret in the env template" in issues


# -- 4. Guard rails --------------------------------------------------------
def test_generate_deployment_requires_generated_code():
    agent = DeploymentAgent(StubClient([]))

    with pytest.raises(ValueError):
        agent.generate_deployment(_req(), GeneratedCode(files={}))
    with pytest.raises(ValueError):
        agent.generate_deployment(_req(), None)


# -- 5. Validate is pure and empty artefacts are "ok-by-absence" ----------
def test_validate_is_deterministic_and_does_not_touch_the_llm():
    stub = StubClient([])  # must never be used by validate()
    agent = DeploymentAgent(stub)

    artefacts = DeploymentArtefacts(
        dockerfile=_GOOD_DOCKERFILE,
        docker_compose=_GOOD_COMPOSE,
        healthcheck_script="#!/bin/sh\ntrue\n",
    )

    assert agent.validate(artefacts) == []
    assert agent.validate(artefacts) == []  # no hidden state
    assert stub.calls == []