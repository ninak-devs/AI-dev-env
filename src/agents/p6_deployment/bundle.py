"""Put the generated code and the P6 artefacts into one runnable folder.

The generated Dockerfile copies ``app/`` and ``run.sh`` from one build
context, but the export keeps them apart (``p4_code/`` and
``p6_deployment/``), so ``docker compose up`` in either folder fails. The
bundle is that build context: the code and the deployment files side by
side, written to ``dist/`` (gitignored) and never edited by hand.

The default P6 verification does not use the generated Dockerfile or compose
file (see ``runtime.py``). ``scripts/package_deployment.py --check`` and the
opt-in P6 compose check (``compose_check.py``) start them with docker compose.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import List

#: Files that describe the artefacts and are not part of the image.
_SKIPPED = {"code.json", "deployment.json", "HOW_TO_RUN.md"}

HOW_TO_RUN = """# How to run this deployment

The files here are the deployment artefacts generated in P6. The Dockerfile
expects one build context with the generated code (`../p4_code/`) and these
files side by side, so put them together first. From the repository root:

```bash
# writes {project}/dist/
python scripts/package_deployment.py {project}
cd {project}/dist
docker compose up -d --build
```

`python scripts/package_deployment.py {project} --check` builds the bundle,
starts it with docker compose, waits until every service is running (and
healthy, where a health check is defined) and removes it again.

The P6 verification in the environment checks `run.sh` and `healthcheck.sh`
in a locked-down image with a Dockerfile of its own (no network, read-only,
writable state only in `/tmp`). It builds this Dockerfile and starts this
compose file only with the opt-in compose check; `--check` always does.
"""


def how_to_run(project: str) -> str:
    """The HOW_TO_RUN.md text for a project folder (path from the repository root)."""
    return HOW_TO_RUN.format(project=project)


def assemble_bundle(project_dir: str | Path, target: str | Path) -> List[str]:
    """Copy ``p4_code/`` and ``p6_deployment/`` into ``target``; return the files.

    ``target`` must not exist yet. Shell scripts get LF line endings, because
    Git on Windows may check them out with CRLF, which ``/bin/sh`` rejects.
    """
    project_dir, target = Path(project_dir), Path(target)
    sources = [project_dir / "p4_code", project_dir / "p6_deployment"]
    for source in sources:
        if not source.is_dir():
            raise FileNotFoundError(f"No {source.name}/ folder in {project_dir}.")
    if target.exists():
        raise FileExistsError(f"{target} already exists.")

    planned = {}
    for source in sources:
        for path in sorted(source.rglob("*")):
            rel = path.relative_to(source)
            if not path.is_file() or path.name in _SKIPPED or "__pycache__" in rel.parts:
                continue
            key = rel.as_posix()
            if key in planned:
                raise ValueError(
                    f"{key} exists in both p4_code/ and p6_deployment/; "
                    "the bundle would have to drop one of them."
                )
            planned[key] = path

    for key, path in planned.items():
        out = target / key
        out.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix == ".sh":
            out.write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))
        else:
            shutil.copyfile(path, out)
    return sorted(planned)
