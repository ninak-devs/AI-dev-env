"""The deployment bundle: generated code and P6 artefacts in one build context. Offline."""

from __future__ import annotations

import pytest

from src.agents.p4_codegen.exporter import export_deployment_artefacts
from src.agents.p6_deployment.bundle import assemble_bundle
from src.core.state import DeploymentArtefacts


def _project(tmp_path):
    files = {
        "p4_code/app/__init__.py": "",
        "p4_code/app/cli.py": "print('hi')\n",
        "p4_code/app/__pycache__/cli.cpython-312.pyc": "x",
        "p4_code/requirements.txt": "",
        "p4_code/code.json": "{}",
        "p6_deployment/Dockerfile": "FROM python:3.12-slim\r\nCOPY app ./app\r\n",
        "p6_deployment/docker-compose.yml": "services:\n  app:\n    build: .\n",
        "p6_deployment/run.sh": "#!/bin/sh\r\nset -eu\r\nexec sleep infinity\r\n",
        "p6_deployment/deployment.json": "{}",
        "p6_deployment/HOW_TO_RUN.md": "text",
    }
    for rel, content in files.items():
        path = tmp_path / "proj" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode("utf-8"))
    return tmp_path / "proj"


def test_bundle_puts_code_and_deployment_side_by_side(tmp_path):
    project = _project(tmp_path)
    files = assemble_bundle(project, tmp_path / "dist")
    assert files == [
        "Dockerfile", "app/__init__.py", "app/cli.py",
        "docker-compose.yml", "requirements.txt", "run.sh",
    ]
    # /bin/sh rejects CRLF scripts (Git on Windows checks them out that way).
    assert (tmp_path / "dist" / "run.sh").read_bytes() == b"#!/bin/sh\nset -eu\nexec sleep infinity\n"


def test_bundle_refuses_collisions_and_existing_targets(tmp_path):
    project = _project(tmp_path)
    (project / "p4_code" / "run.sh").write_text("echo shadow\n", encoding="utf-8")
    with pytest.raises(ValueError, match="run.sh exists in both"):
        assemble_bundle(project, tmp_path / "dist")
    (tmp_path / "taken").mkdir()
    with pytest.raises(FileExistsError):
        assemble_bundle(project, tmp_path / "taken")


def test_export_explains_how_to_run_the_deployment(tmp_path):
    export_deployment_artefacts(tmp_path / "demo", DeploymentArtefacts(dockerfile="FROM x"))
    text = (tmp_path / "demo" / "p6_deployment" / "HOW_TO_RUN.md").read_text(encoding="utf-8")
    assert "scripts/package_deployment.py" in text
    assert (tmp_path / "demo").as_posix() in text
