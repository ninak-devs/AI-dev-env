"""Deterministic tests for P6 - deployment artefact generation and validation.

Every LLM call is replaced by a queued ``StubClient`` that returns predefined
``_DeploymentPayload`` objects, so the suite is offline and hermetic (no API
key, no Docker, no network). The tests exercise the real ``DeploymentAgent``
control flow plus its deterministic ``validate`` checks.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from src.agents.p6_deployment import runtime
from src.agents.p6_deployment.agent import (
    DeploymentAgent,
    environment_variables_read,
    _DeploymentPayload,
)
from src.core.state import (
    DeploymentArtefacts,
    GeneratedCode,
    ProjectState,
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
        "env_template": "# The app reads no environment variables.\n",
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
        "env_template": "# The app reads no environment variables.\n",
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


def _verification_inputs():
    return GeneratedCode(files={"app.py": "print('example')\n"}), DeploymentArtefacts(
        **_good_payload()
    )


def test_unapproved_build_does_not_even_look_up_docker(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("Unapproved deployment touched Docker or the filesystem.")

    monkeypatch.setattr(shutil, "which", unexpected)
    monkeypatch.setattr(tempfile, "mkdtemp", unexpected)
    code, artefacts = _verification_inputs()
    result = DeploymentAgent(StubClient([])).build_and_verify(code, artefacts)
    assert result.build_status == "skipped"


@pytest.mark.parametrize("path", [
    "../escape.py", "app/a.py:stream", "app/CON.txt", "app/.git/config",
    ".env", "Dockerfile.dockerignore", "APP.PY",
])
def test_invalid_context_never_calls_docker(path, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: "docker")

    def unexpected(*args, **kwargs):
        pytest.fail("An unsafe context reached Docker.")

    monkeypatch.setattr(subprocess, "run", unexpected)
    code, artefacts = _verification_inputs()
    code.files[path] = "ignored"
    assert DeploymentAgent(StubClient([]), allow_execution=True).build_and_verify(
        code, artefacts
    ).build_status == "failed"


@pytest.mark.parametrize(("failure", "reason", "commands"), [
    ("build", "Image build timed out", ["build", "image"]),
    ("run", "Container startup timed out", ["build", "run", "rm", "image"]),
    ("inspect", "reported an unhealthy state", ["build", "run", "inspect", "rm", "image"]),
    ("rm", "Container removal failed", ["build", "run", "inspect", "rm", "image"]),
    (None, "passed its health probe", ["build", "run", "inspect", "rm", "image"]),
])
def test_docker_lifecycle_and_cleanup(failure, reason, commands, monkeypatch, tmp_path):
    monkeypatch.setattr(shutil, "which", lambda name: "docker")
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setenv("FICTITIOUS_PROVIDER_TOKEN", "fixture-only")
    calls = []

    def fake_run(args, **kwargs):
        assert "OPENROUTER_API_KEY" not in kwargs["env"]
        assert "FICTITIOUS_PROVIDER_TOKEN" not in kwargs["env"]
        calls.append(args)
        command = args[1]
        if command == "build":
            context = Path(args[-1])
            assert (context / "Dockerfile").read_text() == runtime.VERIFICATION_DOCKERFILE
            assert not (context / "docker-compose.yml").exists()
        if command == "run":
            for flag in ("--read-only", "--cap-drop", "--security-opt", "--memory",
                         "--pids-limit", "--tmpfs", "--user"):
                assert flag in args
            assert args[args.index("--network") + 1] == "none"
            assert "--publish" not in args
        if command == failure and command in {"build", "run"}:
            raise subprocess.TimeoutExpired(args, kwargs["timeout"])
        if command == "rm" and command == failure:
            return subprocess.CompletedProcess(args, 1, "", "untrusted diagnostics")
        state = "running unhealthy" if failure == "inspect" else "running healthy"
        return subprocess.CompletedProcess(args, 0, state, "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    code, artefacts = _verification_inputs()
    agent = DeploymentAgent(StubClient([]), allow_execution=True)
    result = agent.build_and_verify(code, artefacts)
    assert result.build_status == ("built" if failure is None else "failed")
    assert reason in result.build_log
    assert "untrusted diagnostics" not in result.build_log
    assert [command[1] for command in calls] == commands
    assert calls[-1][-1] == calls[0][calls[0].index("--tag") + 1]
    if "rm" in commands:
        assert calls[-2][-1] == calls[1][calls[1].index("--name") + 1]
    assert not list(tmp_path.iterdir())
    if failure is None:
        code.files["app.py"] = "raise SystemExit(1)"
        with pytest.raises(ValueError, match="changed after verification"):
            agent.verification_bundle(code, artefacts)


def test_health_deadline_cleans_up_after_starting_status(monkeypatch, tmp_path):
    times = iter([0, 0, 0.5, 1])
    monkeypatch.setattr(runtime.time, "monotonic", lambda: next(times))
    monkeypatch.setattr(runtime.time, "sleep", lambda duration: None)
    stages = []

    def fake_docker(executable, stage, args, timeout):
        stages.append(stage)
        return "running starting"

    monkeypatch.setattr(runtime, "_docker", fake_docker)
    ok, log = runtime.verify("docker", tmp_path, 5, 1)
    assert not ok
    assert "health verification timed out" in log
    assert stages[-2:] == ["Container removal", "Image removal"]


@pytest.mark.parametrize(("state", "reason"), [
    # A CLI run.sh that finishes its checks and exits (seen in a live run).
    ("exited starting 0", "Container exited with code 0 before it passed its health probe"),
    ("exited unhealthy 1", "Container exited with code 1"),
    ("running unhealthy 0", "healthcheck.sh failed three times"),
])
def test_failed_verification_says_why(state, reason, monkeypatch, tmp_path):
    monkeypatch.setattr(runtime, "_docker", lambda executable, stage, args, timeout: (
        state if stage == "Health inspection" else ""))
    ok, log = runtime.verify("docker", tmp_path, 5, 5)
    assert not ok
    assert reason in log


_VOLUME_COMPOSE = (
    "services:\n"
    "  web:\n"
    "    build: .\n"
    "    volumes:\n"
    "      - app-data:/data\n"
    "      - scratch:/tmp\n"
    "  worker:\n"
    "    build: .\n"
    "    volumes:\n"
    "      - app-data:/data\n"
    "volumes:\n"
    "  app-data:\n"
    "  scratch:\n"
)


def test_named_volume_needs_a_prepared_directory():
    """Showcase 3: /data was never created, so uid 10001 could not write to it."""
    agent = DeploymentAgent(StubClient([]))
    payload = _good_payload()
    artefacts = DeploymentArtefacts(**{**payload, "docker_compose": _VOLUME_COMPOSE})
    issues = [i for i in agent.validate(artefacts) if "volume" in i]
    assert len(issues) == 1  # one issue per volume, not per service; /tmp is exempt
    assert "'app-data' at /data" in issues[0]

    prepared = _GOOD_DOCKERFILE.replace(
        "RUN useradd --create-home appuser\n",
        "RUN useradd --create-home appuser \\\n && mkdir -p /data && chown appuser /data\n",
    )
    artefacts.dockerfile = prepared
    assert not [i for i in agent.validate(artefacts) if "volume" in i]

    # An ENV line that only mentions the path does not create the directory.
    artefacts.dockerfile = _GOOD_DOCKERFILE + "ENV DB_PATH=/data/app.db\n"
    assert [i for i in agent.validate(artefacts) if "volume" in i]


# The generated run.sh that failed live with "No module named 'app'".
_CD_AWAY_RUN = (
    "#!/bin/sh\nset -eu\n\n"
    'VERIFY_DIR="$(mktemp -d /tmp/notes-verify.XXXXXX)"\n'
    'cd "$VERIFY_DIR"\n\n'
    'python -m app.cli add "verification note" >/dev/null\n'
    "exec sleep infinity\n"
)


@pytest.mark.parametrize(
    "script, flagged",
    [
        (_CD_AWAY_RUN, True),
        (_CD_AWAY_RUN.replace("set -eu\n", "set -eu\nexport PYTHONPATH=/app\n"), False),
        ('#!/bin/sh\ncd /app\nexec python -m app.cli\n', False),
        ('#!/bin/sh\ncd "/app/"\nexec python3 -m app.cli\n', False),
        ("#!/bin/sh\ncd\npython -m app.cli --help\n", True),  # plain cd goes to $HOME
        ("#!/bin/sh\n(cd /tmp && python3 -m app.cli --help)\n", True),
        ("#!/bin/sh\ncd /tmp\nexec sleep infinity\n", False),  # no python -m
        ("#!/bin/sh\n# cd /tmp\nexec python -m app.cli\n", False),  # comment only
        ("#!/bin/sh\nPYTHONPATH=/app python -m app.cli & cd /tmp\n", False),
    ],
)
def test_python_module_needs_app_on_path_after_cd(script, flagged):
    agent = DeploymentAgent(StubClient([]))
    artefacts = DeploymentArtefacts(**{**_good_payload(), "run_script": script})
    issues = [i for i in agent.validate(artefacts) if "PYTHONPATH" in i]
    assert bool(issues) is flagged
    if flagged:
        assert issues[0].startswith("The run script changes to ")

    artefacts = DeploymentArtefacts(**{**_good_payload(), "healthcheck_script": script})
    assert bool([i for i in agent.validate(artefacts) if "PYTHONPATH" in i]) is flagged


@pytest.mark.parametrize("showcase", sorted((Path(__file__).resolve().parents[1] / "showcases").glob("0*/p6_deployment")), ids=lambda p: p.parent.name)
def test_showcase_scripts_pass_the_pythonpath_check(showcase):
    agent = DeploymentAgent(StubClient([]))
    artefacts = DeploymentArtefacts(
        **{
            **_good_payload(),
            "run_script": (showcase / "run.sh").read_text(encoding="utf-8"),
            "healthcheck_script": (showcase / "healthcheck.sh").read_text(encoding="utf-8"),
        }
    )
    assert not [i for i in agent.validate(artefacts) if "PYTHONPATH" in i]


@pytest.mark.parametrize("showcase", sorted((Path(__file__).resolve().parents[1] / "showcases").glob("0*/project_state.json")), ids=lambda p: p.parent.name)
def test_committed_showcase_deployments_pass_validation_with_their_code(showcase):
    state = ProjectState.model_validate_json(showcase.read_text(encoding="utf-8"))
    assert DeploymentAgent(StubClient([])).validate(state.deployment, state.code) == []


# Showcase 3's configuration: a direct read and helpers that take the name.
_CONFIG_CODE = {
    "app/models.py": (
        "import os\n"
        "from os import environ, getenv\n\n"
        "def _env_int(name: str, default: int) -> int:\n"
        "    raw = os.environ.get(name)\n"
        "    return int(raw) if raw else default\n\n"
        "class Config:\n"
        "    @classmethod\n"
        "    def _flag(cls, name):\n"
        "        return getenv(name) == '1'\n\n"
        "    @classmethod\n"
        "    def load(cls):\n"
        "        return (os.environ.get('DB_PATH') or 'alerts.db', _env_int('PORT', 8000),\n"
        "                cls._flag('DEBUG'), environ['API_TOKEN'], os.getenv('LOG_LEVEL', 'INFO'))\n"
    ),
    "app/other.py": "LABELS = {'USD': 1, 'ABC': 2}\n",  # upper-case strings that are not settings
    "app/broken.py": "def (:\n",  # unparsable files are skipped
    "README.md": "os.environ.get('NOT_CODE')\n",
}


def test_environment_variables_read_finds_direct_reads_and_helpers():
    assert environment_variables_read(_CONFIG_CODE) == ["API_TOKEN", "DB_PATH", "DEBUG", "LOG_LEVEL", "PORT"]
    assert environment_variables_read({"app/main.py": "print('hi')\n"}) == []


def test_setting_a_variable_the_code_never_reads_is_flagged():
    """Live: DATABASE_PATH was set for an app that reads DB_PATH; it crashed."""
    agent = DeploymentAgent(StubClient([]))
    code = GeneratedCode(files=_CONFIG_CODE)
    compose = (
        "services:\n  web:\n    build: .\n    environment:\n"
        '      DATABASE_PATH: "/data/alerts.db"\n'
        '      PORT: "${WEB_PORT:-8000}"\n'
        "    ports:\n      - \"${WEB_PORT:-8000}:8000\"\n"
    )
    artefacts = DeploymentArtefacts(**{
        **_good_payload(),
        "docker_compose": compose,
        "dockerfile": _GOOD_DOCKERFILE + "ENV PYTHONPATH=/app PIP_NO_CACHE_DIR=1 HOME=/tmp\n",
        "run_script": "#!/bin/sh\nexport DB_PATH=/tmp/a.db PORT\nexec python -m app.cli\n",
        "env_template": "WEB_PORT=8000\nLOG_LEVEL=INFO\n",  # WEB_PORT feeds compose itself
    })
    issues = [i for i in agent.validate(artefacts, code) if "never reads" in i]
    assert issues == [
        "The deployment sets DATABASE_PATH (docker-compose), but the code never reads it. "
        "Variables the code reads: API_TOKEN, DB_PATH, DEBUG, LOG_LEVEL, PORT."
    ]
    # Without the code there is nothing to compare against.
    assert not [i for i in agent.validate(artefacts) if "never reads" in i]

    # Each place a setting can come from is checked.
    for field, text, where in [
        ("dockerfile", _GOOD_DOCKERFILE + "ENV DATA_DIR /data\n", "Dockerfile"),
        ("run_script", "#!/bin/sh\nexport NOTES_FILE=/tmp/n.json\nexec python -m app\n", "run script"),
        ("env_template", "NOTES_DATA_DIR=/data\n", "env template"),
        ("docker_compose", "services:\n  app:\n    environment:\n      - HOST=0.0.0.0\n", "docker-compose"),
    ]:
        artefacts = DeploymentArtefacts(**{**_good_payload(), field: text})
        issues = [i for i in agent.validate(artefacts, code) if "never reads" in i]
        assert len(issues) == 1 and f"({where})" in issues[0], (field, issues)


def test_prompt_lists_the_variables_the_code_reads():
    stub = StubClient([_good_payload(), _good_payload()])
    agent = DeploymentAgent(stub)
    code = GeneratedCode(files={**_CONFIG_CODE, "app/__init__.py": ""})
    agent.generate_deployment(_req(), code)
    assert "use exactly these names): API_TOKEN, DB_PATH, DEBUG, LOG_LEVEL, PORT" in stub.calls[0]["user"]
    agent.generate_deployment(_req(), _code())
    assert "use exactly these names): none" in stub.calls[1]["user"]


@pytest.mark.parametrize(
    "dockerfile_extra, compose_extra, expected",
    [
        ("", "    working_dir: /data\n", "Docker-compose sets working_dir: /data, but neither"),
        ("WORKDIR /srv\n", "", "The Dockerfile's WORKDIR is /srv, but neither"),
        ("ENV PYTHONPATH=/app\n", "    working_dir: /data\n", None),
        ("", "    working_dir: /data\n    environment:\n      PYTHONPATH: /app\n", None),
        ("", "    working_dir: /app/\n", None),
        ("WORKDIR /app\n", "", None),
    ],
)
def test_container_outside_app_needs_pythonpath(dockerfile_extra, compose_extra, expected):
    """Live: working_dir /data made the health check `import app.cli` fail."""
    artefacts = DeploymentArtefacts(**{
        **_good_payload(),
        "dockerfile": _GOOD_DOCKERFILE + dockerfile_extra,
        "docker_compose": "services:\n  notes:\n    build: .\n" + compose_extra,
    })
    issues = [i for i in DeploymentAgent(StubClient([])).validate(artefacts) if "PYTHONPATH" in i]
    if expected is None:
        assert issues == []
    else:
        assert len(issues) == 1 and issues[0].startswith(expected)

