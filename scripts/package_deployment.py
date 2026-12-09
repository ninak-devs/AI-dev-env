"""Bundle a project's generated deployment and, with --check, run it with docker compose.

The generated Dockerfile needs the code from ``p4_code/`` and the files from
``p6_deployment/`` in one build context. This script puts them together.

    .venv\\Scripts\\python.exe scripts\\package_deployment.py 03_large_alerting
        writes showcases/03_large_alerting/dist/; then:
        cd showcases/03_large_alerting/dist && docker compose up -d --build

    .venv\\Scripts\\python.exe scripts\\package_deployment.py --check
        for every showcase: bundle into a temporary folder, `docker compose up
        --wait`, report, then remove containers, volumes and images again

A project is a showcase name or a path to a folder with p4_code/ and
p6_deployment/. The default P6 verification never builds the generated
Dockerfile or starts the compose file (only its opt-in compose check does);
--check does (needs Docker, and network for the
base image and any requirements).
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.agents.p6_deployment.bundle import assemble_bundle  # noqa: E402

SHOWCASES = ROOT / "showcases"


def resolve(project: str) -> Path:
    path = Path(project)
    if not path.is_dir():
        path = SHOWCASES / project
    if not (path / "p6_deployment").is_dir():
        raise SystemExit(f"{project}: no p6_deployment/ folder (not a deployed project).")
    return path.resolve()


def all_deployed() -> list[Path]:
    return sorted(p for p in SHOWCASES.iterdir() if (p / "p6_deployment" / "Dockerfile").is_file())


def compose(bundle: Path, name: str, *args: str, timeout: int = 600) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["docker", "compose", "--project-name", name, *args],
        cwd=bundle, capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=timeout,
    )


def package(project: Path) -> None:
    target = project / "dist"
    if target.exists():
        shutil.rmtree(target)  # only ever written by this script
    files = assemble_bundle(project, target)
    print(f"{project.name}: {len(files)} files in {target}")
    print(f"  cd {target} && docker compose up -d --build")


def check(project: Path) -> bool:
    """Build and start the generated compose file; True when every service is up."""
    name = f"deploy-check-{project.name.lower().replace('_', '-')}"
    with tempfile.TemporaryDirectory(prefix="deploy_check_") as tmp:
        bundle = Path(tmp) / "bundle"
        assemble_bundle(project, bundle)
        print(f"[{project.name}] docker compose up --build --wait ...", flush=True)
        try:
            up = compose(bundle, name, "up", "--detach", "--build", "--wait", "--wait-timeout", "120")
            ps = compose(bundle, name, "ps", "--all", "--format",
                         "{{.Service}}: {{.State}} {{.Health}}", timeout=60)
            print("  " + (ps.stdout.strip() or "(no containers)").replace("\n", "\n  "))
            if up.returncode != 0:
                print("  FAILED: " + (up.stderr.strip().splitlines() or ["?"])[-1])
                logs = compose(bundle, name, "logs", "--tail", "15", timeout=60)
                print("  " + logs.stdout.strip().replace("\n", "\n  "))
            else:
                print("  OK: every service is running; health checks passed where defined")
            return up.returncode == 0
        finally:
            compose(bundle, name, "down", "--volumes", "--rmi", "local", timeout=300)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("projects", nargs="*", help="showcase names or project folders (default: all)")
    parser.add_argument("--check", action="store_true",
                        help="start each bundle with docker compose, report, clean up")
    args = parser.parse_args()
    projects = [resolve(p) for p in args.projects] or all_deployed()

    if not args.check:
        for project in projects:
            package(project)
        return 0

    results = {project.name: check(project) for project in projects}
    print()
    for name, ok in results.items():
        print(f"{'OK    ' if ok else 'FAILED'} {name}")
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
