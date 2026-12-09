"""Opt-in P6 check: the generated Dockerfile and compose file with docker compose.

Offline: ``subprocess.run`` is replaced, no Docker is needed.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from src.agents.p6_deployment import agent as agent_module
from src.agents.p6_deployment import compose_check as cc
from src.agents.p6_deployment.agent import DeploymentAgent, _DeploymentPayload
from src.agents.p5_testing.agent import _TestPayload
from src.agents.p4_codegen.agent import _GeneratedCodePayload
from src.core.state import DeploymentArtefacts, GeneratedCode, ProjectState
from src.orchestration.graph import Orchestrator, approval_blocker
from src.orchestration.nodes import P4, P6_VERIFY, P7
from tests.test_orchestration import (
    APPROVE, CODE_FILES, DEPLOYMENT, TEST_FILES, FakeSandbox, StubClient, _approved_state,
)
from src.agents.p5_testing.sandbox import RunOutcome

ARTEFACTS = DeploymentArtefacts(
    dockerfile="FROM python:3.12-slim\nCOPY app ./app\nCMD [\"python\", \"-m\", \"app.cli\"]",
    docker_compose="services:\n  web:\n    build: .\n    image: web:local\n    ports:\n      - \"8000:8000\"\n",
    run_script="#!/bin/sh\r\nexec python -m app.cli\r\n",
    healthcheck_script="#!/bin/sh\nexit 0",
    env_template="APP_PORT=8000",
)
FILES = {"app/__init__.py": "", "app/cli.py": "print('hi')\n"}


# -- bundle ------------------------------------------------------------------
def test_bundle_holds_the_code_and_the_generated_files(tmp_path):
    written = cc.write_bundle(FILES, ARTEFACTS, tmp_path)
    assert written == sorted([
        ".env.example", "Dockerfile", "app/__init__.py", "app/cli.py",
        "docker-compose.yml", "healthcheck.sh", "run.sh",
    ])
    assert (tmp_path / "run.sh").read_bytes() == b"#!/bin/sh\nexec python -m app.cli\n"
    assert "app.cli" in (tmp_path / "Dockerfile").read_text(encoding="utf-8")


@pytest.mark.parametrize("files, artefacts, message", [
    ({"Dockerfile": "FROM x"}, ARTEFACTS, "which the deployment also writes"),
    (FILES, ARTEFACTS.model_copy(update={"docker_compose": ""}), "no docker-compose.yml"),
    ({"../evil.py": "x"}, ARTEFACTS, None),
])
def test_bundle_refuses_collisions_missing_files_and_escapes(tmp_path, files, artefacts, message):
    with pytest.raises(ValueError, match=message):
        cc.write_bundle(files, artefacts, tmp_path)


def test_override_keeps_the_real_deployment_untouched():
    text = cc._override(["web", "worker"])
    for service in ("web", "worker"):
        assert f"  {service}:" in text
    assert text.count("ports: !reset []") == 2
    assert text.count("container_name: !reset null") == 2
    assert text.count("image: !reset null") == 2


# -- compose_check with a fake Docker CLI --------------------------------------
class FakeDocker:
    def __init__(self, up_code=0, config_code=0):
        self.calls = []
        self.up_code = up_code
        self.config_code = config_code

    def __call__(self, args, cwd=None, **kwargs):
        self.calls.append(args)
        sub = args[args.index("compose") + 1:]
        verb = next(a for a in sub if a in ("config", "up", "ps", "down"))
        if verb == "config":
            return subprocess.CompletedProcess(args, self.config_code, "web\nworker\n", "bad yaml")
        if verb == "up":
            assert (Path(cwd) / cc.OVERRIDE_FILE).is_file()
            return subprocess.CompletedProcess(args, self.up_code, "", "container web is unhealthy")
        if verb == "ps":
            return subprocess.CompletedProcess(args, 0, "web: running healthy\nworker: running \n", "")
        return subprocess.CompletedProcess(args, 0, "", "")

    def verbs(self):
        return [next(a for a in c if a in ("config", "up", "ps", "down")) for c in self.calls]


def test_compose_check_passes_and_cleans_up(tmp_path, monkeypatch):
    docker = FakeDocker()
    monkeypatch.setattr(cc.subprocess, "run", docker)
    ok, log = cc.compose_check("docker", tmp_path)
    assert ok
    assert docker.verbs() == ["config", "up", "ps", "down"]
    projects = {c[c.index("--project-name") + 1] for c in docker.calls}
    assert len(projects) == 1 and projects.pop().startswith("p6-compose-")
    assert {"--build", "--wait"} <= set(docker.calls[1])
    assert {"--volumes", "--rmi", "local"} <= set(docker.calls[-1])
    assert "web: running healthy" in log
    assert "started all 2 service(s)" in log


def test_compose_check_reports_a_failed_start_and_still_cleans_up(tmp_path, monkeypatch):
    docker = FakeDocker(up_code=1)
    monkeypatch.setattr(cc.subprocess, "run", docker)
    ok, log = cc.compose_check("docker", tmp_path)
    assert not ok
    assert docker.verbs()[-1] == "down"
    assert "container web is unhealthy" in log


def test_invalid_compose_file_starts_nothing(tmp_path, monkeypatch):
    docker = FakeDocker(config_code=1)
    monkeypatch.setattr(cc.subprocess, "run", docker)
    ok, log = cc.compose_check("docker", tmp_path)
    assert not ok
    assert docker.verbs() == ["config"]
    assert "invalid" in log


# -- the agent ---------------------------------------------------------------
@pytest.fixture
def docker_present(monkeypatch):
    monkeypatch.setattr(agent_module.shutil, "which", lambda name: "docker")
    monkeypatch.setattr(DeploymentAgent, "validate", lambda self, a, code=None: [])
    monkeypatch.setattr(DeploymentAgent, "_write_context", lambda self, code, a: Path("unused"))
    monkeypatch.setattr(agent_module, "_context_digest", lambda path: "digest")
    monkeypatch.setattr(agent_module.shutil, "rmtree", lambda *a, **k: None)
    calls = []

    def fake_compose(executable, bundle, timeout=600):
        calls.append(sorted(p.name for p in Path(bundle).iterdir()))
        return True, "Services: web: running healthy"

    monkeypatch.setattr(agent_module, "compose_check", fake_compose)
    return calls


def _verify(monkeypatch, success, compose):
    monkeypatch.setattr(agent_module, "verify", lambda *a: (success, "Container passed."))
    agent = DeploymentAgent(llm_client=object(), allow_execution=True, compose=compose)
    return agent.build_and_verify(GeneratedCode(files=FILES), ARTEFACTS.model_copy(deep=True))


def test_compose_check_is_off_by_default(docker_present, monkeypatch):
    result = _verify(monkeypatch, success=True, compose=False)
    assert result.build_status == "built"
    assert result.compose_status == "not_run"
    assert docker_present == []


def test_compose_check_runs_after_the_locked_down_check(docker_present, monkeypatch):
    result = _verify(monkeypatch, success=True, compose=True)
    assert result.compose_status == "passed"
    assert "docker-compose.yml" in docker_present[0] and "app" in docker_present[0]


def test_no_compose_start_when_the_locked_down_check_fails(docker_present, monkeypatch):
    result = _verify(monkeypatch, success=False, compose=True)
    assert result.build_status == "failed"
    assert result.compose_status == "not_run"
    assert docker_present == []


# -- pipeline ------------------------------------------------------------------
def test_failed_compose_start_blocks_approval():
    state = ProjectState(project_name="p", current_phase=P6_VERIFY)
    state.deployment.build_status = "built"
    assert approval_blocker(state) is None
    state.deployment.compose_status = "failed"
    assert "did not start with docker compose" in approval_blocker(state)


def test_pipeline_reports_the_compose_start(monkeypatch):
    def fake_verify(self, code, artefacts):
        assert self.compose is True
        artefacts.build_status = "built"
        artefacts.compose_status = "failed"
        artefacts.compose_log = "docker compose up failed: container web is unhealthy"
        return artefacts

    monkeypatch.setattr(DeploymentAgent, "build_and_verify", fake_verify)
    passing = RunOutcome(executed=True, passed=True, returncode=0)
    stub = StubClient({
        _GeneratedCodePayload: [{"files": dict(CODE_FILES)}],
        _TestPayload: [{"test_files": dict(TEST_FILES)}],
        _DeploymentPayload: [dict(DEPLOYMENT)],
    })
    orch = Orchestrator(stub, allow_docker=True, sandbox=FakeSandbox([passing]))
    orch.compose_check = True
    orch.start("c1", _approved_state(P4))
    for _ in range(4):  # P4 -> P5 tests -> P5 run -> P6 -> P6 verification
        state = orch.resume("c1", APPROVE)
    assert state.current_phase == P6_VERIFY
    assert "container web is unhealthy" in state.pending_review.agent_message

    state = orch.resume("c1", APPROVE)
    assert state.current_phase == P6_VERIFY  # refused
    state = orch.resume("c1", {"action": "approve", "force": True})
    assert state.current_phase == P7


def test_start_screen_offers_the_compose_check(monkeypatch):
    from streamlit.testing.v1 import AppTest

    from src.ui import pipeline_view
    from tests.test_pipeline_ui import _SCRIPT, _button

    orch = Orchestrator(StubClient({}))
    monkeypatch.setattr(pipeline_view, "get_orchestrator", lambda: orch)
    page = AppTest.from_string(_SCRIPT, default_timeout=30).run()
    box = page.checkbox(key="pl_compose_choice")
    assert box.value is False and not box.disabled  # opt-in
    assert orch.compose_check is False

    page.checkbox(key="pl_docker_choice").uncheck().run()
    assert page.checkbox(key="pl_compose_choice").disabled  # needs Docker

    page.checkbox(key="pl_docker_choice").check().run()
    page.checkbox(key="pl_compose_choice").check().run()
    page.text_area(key="pl_prompt").input("a small task tracker").run()
    monkeypatch.setattr(orch, "start", lambda thread, state: None)
    _button(page, "Start pipeline").click().run()
    assert orch.compose_check is True
