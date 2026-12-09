"""Persist Person 2's artefacts (P4 code, P5 tests, P6 deployment).

Layout produced under ``<output_dir>``::

    p4_code/            <generated source tree> + code.json
    p5_tests/           <pytest suite> + tests.json
    p6_deployment/      Dockerfile, docker-compose.yml, run.sh, healthcheck.sh
                        .env.example, deployment.json, HOW_TO_RUN.md

The generated source tree is written verbatim (paths are validated upstream by
CodeGenerationAgent), so no path escaping happens here.
"""

from __future__ import annotations

import json
from pathlib import Path

from src.agents.p4_codegen.paths import safe_relative_path
from src.agents.p6_deployment.bundle import how_to_run
from src.core.state import DeploymentArtefacts, GeneratedCode, TestResult


def _write_tree(base: Path, files: dict) -> None:
    for rel_path, content in (files or {}).items():
        # Defence in depth: never write outside the artefact directory.
        try:
            target = base / safe_relative_path(rel_path)
            target.resolve().relative_to(base.resolve())
        except ValueError:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content or "", encoding="utf-8")


def export_code_artefacts(output_dir: str | Path, code: GeneratedCode) -> None:
    base = Path(output_dir) / "p4_code"
    base.mkdir(parents=True, exist_ok=True)
    _write_tree(base, code.files)
    (base / "code.json").write_text(
        code.model_dump_json(indent=2), encoding="utf-8"
    )


def export_test_artefacts(output_dir: str | Path, tests: TestResult) -> None:
    base = Path(output_dir) / "p5_tests"
    base.mkdir(parents=True, exist_ok=True)
    _write_tree(base, tests.test_files)
    (base / "tests.json").write_text(
        tests.model_dump_json(indent=2), encoding="utf-8"
    )


def export_deployment_artefacts(
    output_dir: str | Path, deployment: DeploymentArtefacts
) -> None:
    base = Path(output_dir) / "p6_deployment"
    base.mkdir(parents=True, exist_ok=True)

    if deployment.dockerfile:
        (base / "Dockerfile").write_text(deployment.dockerfile + "\n", encoding="utf-8")
    if deployment.docker_compose:
        (base / "docker-compose.yml").write_text(
            deployment.docker_compose + "\n", encoding="utf-8"
        )
    if deployment.run_script:
        (base / "run.sh").write_text(deployment.run_script + "\n", encoding="utf-8")
    if deployment.healthcheck_script:
        (base / "healthcheck.sh").write_text(
            deployment.healthcheck_script + "\n", encoding="utf-8"
        )
    if deployment.env_template:
        (base / ".env.example").write_text(
            deployment.env_template + "\n", encoding="utf-8"
        )
    (base / "deployment.json").write_text(
        deployment.model_dump_json(indent=2), encoding="utf-8"
    )
    # Dockerfile and compose need the code beside them: say how to bundle it.
    (base / "HOW_TO_RUN.md").write_text(
        how_to_run(Path(output_dir).as_posix()), encoding="utf-8"
    )


def export_right_wing_artefacts(
    output_dir: str | Path,
    code: GeneratedCode | None = None,
    tests: TestResult | None = None,
    deployment: DeploymentArtefacts | None = None,
) -> None:
    """Export whichever of the P4-P6 artefacts have been generated."""
    if code is not None:
        export_code_artefacts(output_dir, code)
    if tests is not None:
        export_test_artefacts(output_dir, tests)
    if deployment is not None:
        export_deployment_artefacts(output_dir, deployment)
