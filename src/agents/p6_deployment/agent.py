"""Generate deployment artefacts and verify applications after approval."""

from __future__ import annotations

import ast
import re
import shutil
import tempfile
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Dict, List, Set
from zipfile import ZIP_DEFLATED, ZipFile

from pydantic import BaseModel

from src.agents.p4_codegen.paths import safe_relative_path
from src.agents.p6_deployment.compose_check import compose_check, write_bundle
from src.agents.p6_deployment.runtime import VERIFICATION_DOCKERFILE, verify
from src.agents.p6_deployment.prompts import P6_DEPLOYMENT_SYSTEM_PROMPT
from src.core.llm import LLMClient
from src.core.state import DeploymentArtefacts, GeneratedCode, RequirementsDocument, UMLDiagrams

_SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9]{16,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"(?i)api[_-]?key\s*=\s*[^\s]*[A-Za-z0-9]{12,}"),
    re.compile(r"(?i)password\s*=\s*['\"]?[^\s'\"]{6,}"),
]

# ---------------------------------------------------------------------------
# Build context safety rules (used by DeploymentAgent._write_context)
# ---------------------------------------------------------------------------
_MAX_CONTEXT_FILES = 256
_MAX_CONTEXT_FILE_BYTES = 2 * 1024 * 1024
_MAX_CONTEXT_TOTAL_BYTES = 32 * 1024 * 1024

#: Files the agent writes itself; generated sources must never shadow them.
_RESERVED_CONTEXT_NAMES = {
    "dockerfile",
    "dockerfile.dockerignore",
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


def _context_digest(context: Path) -> str:
    digest = sha256()
    for path in sorted(context.rglob("*")):
        if path.is_file():
            digest.update(path.relative_to(context).as_posix().encode("utf-8"))
            digest.update(b"\0")
            digest.update(sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def _is_secret_filename(rel_path: str) -> bool:
    """True when the last path segment looks like a credential/host file."""
    base = rel_path.rsplit("/", 1)[-1].lower()
    return (
        base in _SECRET_FILE_NAMES
        or base.startswith(_SECRET_FILE_PREFIXES)
        or base.endswith(_SECRET_FILE_SUFFIXES)
    )


#: ``- app-data:/data`` in a compose file: a named volume (not a host path).
_NAMED_VOLUME = re.compile(r"""(?m)^\s*-\s*["']?([A-Za-z0-9][A-Za-z0-9_.-]*):(/[^:\s"']*)""")


def _unprepared_volume_targets(compose: str, dockerfile: str) -> List[str]:
    """Named volumes mounted where the image never prepared a directory.

    A fresh named volume takes the owner of the image's directory. When the
    Dockerfile does not create it, Docker creates it owned by root and the
    non-root app cannot write there. Showcase 3 restarted in a loop with
    "unable to open database file" because of this. The verification run
    never sees it: it uses /tmp and no compose file.
    """
    run_lines = " ".join(
        line for line in dockerfile.replace("\\\n", " ").splitlines()
        if re.match(r"(?i)\s*RUN\b", line)
    )
    issues = []
    mounts = {(volume, target.rstrip("/") or "/") for volume, target in _NAMED_VOLUME.findall(compose)}
    for volume, target in sorted(mounts):
        if target == "/tmp" or target.startswith("/tmp/"):
            continue  # world-writable in every image
        if not re.search(re.escape(target) + r"(?![\w/.-])", run_lines):
            issues.append(
                f"docker-compose mounts the volume '{volume}' at {target}, but no RUN "
                f"step in the Dockerfile creates {target} for the non-root user, so "
                "the app cannot write to it."
            )
    return issues


#: ``cd <dir>`` in a shell script; the directory is optional (plain ``cd`` goes to $HOME).
_CD = re.compile(r"""(?<![\w.$/-])cd(?:[ \t]+([^\s;&|)]+))?(?=[ \t]*(?:$|[;&|)\n]))""", re.M)
_PYTHON_MODULE = re.compile(r"\bpython(?:3(?:\.\d+)?)?\s+-m\s")


def _module_runs_outside_app(label: str, script: str) -> List[str]:
    """``python -m app...`` after the script left /app without PYTHONPATH.

    ``python -m`` finds the ``app`` package only through the current
    directory or PYTHONPATH. A generated run.sh did ``cd "$(mktemp -d ...)"``
    for its self-check and then failed with "No module named 'app'". The
    verification image sets no PYTHONPATH, so the script must set it itself.
    """
    code = "\n".join(line for line in script.splitlines() if not line.lstrip().startswith("#"))
    if not _PYTHON_MODULE.search(code) or re.search(r"\bPYTHONPATH=", code):
        return []
    away = [
        (target or "$HOME").strip("\"'")
        for target in _CD.findall(code)
        if (target or "").strip("\"'").rstrip("/") != "/app"
    ]
    if not away:
        return []
    return [
        f"The {label} changes to {away[0]} and then runs python -m without "
        "setting PYTHONPATH, so Python cannot find the app package. Add "
        "`export PYTHONPATH=/app` before the cd."
    ]


def _working_directory_without_pythonpath(artefacts: DeploymentArtefacts) -> List[str]:
    """A container that starts outside /app while nothing sets PYTHONPATH.

    The same failure as in :func:`_module_runs_outside_app`, one level up: a
    compose file set ``working_dir: /data`` (the app keeps its notes file in
    the working directory), and the health check ``import app.cli`` failed.
    The verification run never sees it: it ignores the compose file.
    """
    dockerfile = (artefacts.dockerfile or "").replace("\\\n", " ")
    compose = artefacts.docker_compose or ""
    env_lines = " ".join(re.findall(r"(?im)^\s*ENV[ \t]+(.*)$", dockerfile))
    if re.search(r"\bPYTHONPATH[= ]", env_lines) or re.search(r"\bPYTHONPATH\b", compose):
        return []
    elsewhere = []
    workdirs = re.findall(r"(?im)^\s*WORKDIR[ \t]+(\S+)", dockerfile)
    if workdirs and workdirs[-1].strip("\"'").rstrip("/") != "/app":
        elsewhere.append(f"the Dockerfile's WORKDIR is {workdirs[-1]}")
    for target in re.findall(r"(?m)^\s*working_dir:[ \t]*[\"']?([^\s\"'#]+)", compose):
        if target.rstrip("/") != "/app":
            elsewhere.append(f"docker-compose sets working_dir: {target}")
    if not elsewhere:
        return []
    where = "; ".join(dict.fromkeys(elsewhere))
    return [
        f"{where[0].upper()}{where[1:]}, but neither the Dockerfile "
        "nor docker-compose sets PYTHONPATH, so Python cannot find the app package "
        "there. Add `ENV PYTHONPATH=/app` to the Dockerfile."
    ]


def _reads_environment(node: ast.AST) -> ast.AST | None:
    """The name argument of ``os.getenv(x)``, ``os.environ.get(x)`` or ``os.environ[x]``."""
    if isinstance(node, ast.Call) and node.args:
        func = node.func
        if isinstance(func, ast.Attribute) and func.attr == "get" and (
            (isinstance(func.value, ast.Attribute) and func.value.attr == "environ")
            or (isinstance(func.value, ast.Name) and func.value.id == "environ")
        ):
            return node.args[0]
        if (isinstance(func, ast.Attribute) and func.attr == "getenv") or (
            isinstance(func, ast.Name) and func.id == "getenv"
        ):
            return node.args[0]
    if isinstance(node, ast.Subscript) and (
        (isinstance(node.value, ast.Attribute) and node.value.attr == "environ")
        or (isinstance(node.value, ast.Name) and node.value.id == "environ")
    ):
        return node.slice
    return None


def environment_variables_read(files: Dict[str, str]) -> List[str]:
    """Names of the environment variables the generated code reads.

    Finds ``os.getenv("X")``, ``os.environ.get("X")`` and ``os.environ["X"]``,
    and one level of helpers such as ``_env_int("PORT", 8000)`` whose body
    reads the environment with one of their parameters.
    """
    trees = []
    for path, text in files.items():
        if path.endswith(".py"):
            try:
                trees.append(ast.parse(text))
            except SyntaxError:
                continue
    names: Set[str] = set()
    helpers: Dict[str, int] = {}
    for tree in trees:
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                params = [a.arg for a in node.args.posonlyargs + node.args.args]
                for inner in ast.walk(node):
                    arg = _reads_environment(inner)
                    if isinstance(arg, ast.Name) and arg.id in params:
                        helpers[node.name] = params.index(arg.id) - (1 if params[:1] in (["self"], ["cls"]) else 0)
            arg = _reads_environment(node)
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                names.add(arg.value)
    for tree in trees:
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                name = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else None
                index = helpers.get(name or "")
                if index is not None and 0 <= index < len(node.args):
                    arg = node.args[index]
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                        names.add(arg.value)
    return sorted(names)


#: Variables for Python, pip and the shell, not settings of the generated app.
_RUNTIME_VARIABLE = re.compile(r"^(?:PYTHON\w*|PIP_\w+|HOME|PATH|TZ|LANG|LANGUAGE|LC_\w+|TMPDIR|USER)$")
_VARIABLE = r"[A-Za-z_][A-Za-z0-9_]*"


def _variables_set(artefacts: DeploymentArtefacts) -> Dict[str, str]:
    """Environment variables the artefacts give the app, with where they are set."""
    found: Dict[str, str] = {}
    dockerfile = (artefacts.dockerfile or "").replace("\\\n", " ")
    for line in re.findall(r"(?im)^\s*ENV[ \t]+(.*)$", dockerfile):
        pairs = re.findall(rf"({_VARIABLE})=", line) or re.findall(rf"^({_VARIABLE})\s", line)
        for name in pairs:
            found.setdefault(name, "Dockerfile")
    compose = artefacts.docker_compose or ""
    for block in re.finditer(r"(?m)^([ \t]+)environment:[ \t]*\n((?:\1[ \t]+.*\n?)+)", compose):
        for line in block.group(2).splitlines():
            match = re.match(rf"\s*(?:-\s*)?[\"']?({_VARIABLE})[\"']?\s*[:=]", line)
            if match:
                found.setdefault(match.group(1), "docker-compose")
    for line in re.findall(r"(?m)^\s*export[ \t]+(.*)$", artefacts.run_script or ""):
        for name in re.findall(rf"(?:^|\s)({_VARIABLE})(?==|\s|$)", line):
            found.setdefault(name, "run script")
    interpolated = set(re.findall(rf"\$\{{?({_VARIABLE})", compose))
    for name in re.findall(rf"(?m)^\s*({_VARIABLE})=", artefacts.env_template or ""):
        if name not in interpolated:  # values docker compose itself uses are fine
            found.setdefault(name, "env template")
    return found


def _unread_variables(artefacts: DeploymentArtefacts, code: GeneratedCode | None) -> List[str]:
    """Settings the deployment passes under a name the code never reads.

    The LLM sees only file names, not the code. It once set
    ``DATABASE_PATH=/data/alerts.db`` for an app that reads ``DB_PATH``; the
    app fell back to ``alerts.db`` in the read-only /app and crashed.
    """
    if code is None or not code.files:
        return []
    read = set(environment_variables_read(code.files))
    unread = {
        name: where for name, where in _variables_set(artefacts).items()
        if name not in read and not _RUNTIME_VARIABLE.match(name)
    }
    if not unread:
        return []
    listed = ", ".join(f"{name} ({where})" for name, where in sorted(unread.items()))
    expected = ", ".join(sorted(read)) or "none"
    return [
        f"The deployment sets {listed}, but the code never reads "
        f"{'it' if len(unread) == 1 else 'them'}. Variables the code reads: {expected}."
    ]


class _DeploymentPayload(BaseModel):
    """Schema the LLM must return for P6."""

    dockerfile: str = ""
    docker_compose: str = ""
    run_script: str = ""
    healthcheck_script: str = ""
    env_template: str = ""


class DeploymentAgent:
    """Generate reviewable artefacts and verify a restricted Docker runtime."""

    def __init__(
        self,
        llm_client: LLMClient | None = None,
        allow_execution: bool = False,
        build_timeout: int = 600,
        health_timeout: int = 60,
        compose: bool = False,
    ) -> None:
        self.llm = llm_client or LLMClient()
        self.allow_execution = allow_execution
        self.build_timeout = build_timeout
        self.health_timeout = health_timeout
        #: Also start the generated Dockerfile and compose file (``compose_check``).
        self.compose = compose

    # -- build context -----------------------------------------------------
    def _write_context(
        self, code: GeneratedCode, artefacts: DeploymentArtefacts
    ) -> Path:
        """Stage generated sources and runtime scripts with a fixed Dockerfile."""
        if not code or not code.files:
            raise ValueError("Cannot prepare a build context: no generated code.")
        if not artefacts.run_script or not artefacts.healthcheck_script:
            raise ValueError("Docker verification needs both run.sh and healthcheck.sh.")

        problems: List[str] = []
        planned: Dict[str, str] = {}
        seen: Set[str] = set()
        total_bytes = 0

        for name in sorted(code.files):
            try:
                rel = safe_relative_path(name)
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
            if rel.casefold() in seen:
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

            seen.add(rel.casefold())
            planned[rel] = content

        for path, script in (("run.sh", artefacts.run_script),
                             ("healthcheck.sh", artefacts.healthcheck_script)):
            if len(script.encode("utf-8")) > _MAX_CONTEXT_FILE_BYTES:
                problems.append(f"{path} exceeds the per-file size limit")
            planned[path] = script.replace("\r\n", "\n").replace("\r", "\n")

        requirements = next(
            (content for path, content in planned.items()
             if path.casefold() == "requirements.txt"), ""
        )
        if any(line.strip() and not line.lstrip().startswith("#")
               for line in requirements.splitlines()):
            problems.append("Docker verification does not install third-party requirements")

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

            (root / "Dockerfile").write_text(
                VERIFICATION_DOCKERFILE, encoding="utf-8", newline="\n"
            )
        except Exception:
            # Never leak a half-written context directory.
            shutil.rmtree(context_dir, ignore_errors=True)
            raise

        return context_dir

    def verification_bundle(self, code: GeneratedCode, artefacts: DeploymentArtefacts) -> bytes:
        """Package the same context that the approved Docker check used."""
        if artefacts.build_status != "built" or self.validate(artefacts, code):
            raise ValueError("Verify the current deployment before downloading its bundle.")
        context = self._write_context(code, artefacts)
        try:
            if _context_digest(context) != artefacts.verification_digest:
                raise ValueError("The build context changed after verification.")
            buffer = BytesIO()
            with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
                for path in sorted(context.rglob("*")):
                    if path.is_file():
                        archive.write(path, path.relative_to(context).as_posix())
            return buffer.getvalue()
        finally:
            shutil.rmtree(context)

    # -- public entry point ------------------------------------------------
    def generate_deployment(
        self, req_doc: RequirementsDocument, code: GeneratedCode, *,
        design: UMLDiagrams | None = None,
    ) -> DeploymentArtefacts:
        """Generate deployment artefacts and validate them deterministically."""
        if code is None or not code.files:
            raise ValueError("Code must be generated before deployment artefacts.")

        requirements_txt = code.files.get("requirements.txt", "")
        source_overview = "\n".join(sorted(code.files.keys()))
        user_msg = (
            "Non-functional requirements:\n"
            f"{req_doc.model_dump_json(indent=2)}\n\n"
            "Deployment diagram:\n"
            f"{(design.deployment_diagram or '') if design else ''}\n\n"
            f"Source files:\n{source_overview}\n\n"
            f"requirements.txt contents:\n{requirements_txt}\n\n"
            "Environment variables the code reads (use exactly these names): "
            f"{', '.join(environment_variables_read(code.files)) or 'none, the app uses its built-in defaults'}\n\n"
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
        issues = self.validate(artefacts, code)
        artefacts.validation_issues = issues
        artefacts.validation_ok = not issues
        artefacts.build_status = "generated" if not issues else "generated_with_issues"
        return artefacts

    # -- execution gate (build/verify) --------------------------------------
    def build_and_verify(
        self, code: GeneratedCode, artefacts: DeploymentArtefacts
    ) -> DeploymentArtefacts:
        """Verify a disposable container after an explicit opt-in.

        With ``compose=True`` and a passed locked-down check, the generated
        Dockerfile and compose file are started as well (``compose_status``).
        """
        artefacts.verification_digest = ""
        artefacts.compose_status = "not_run"
        artefacts.compose_log = ""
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
        issues = self.validate(artefacts, code)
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
        executable = shutil.which("docker")
        if executable is None:
            artefacts.build_status = "failed"
            artefacts.build_log = (
                "Cannot build: Docker is unavailable - the 'docker' CLI was "
                "not found on PATH. Host execution is never used as a fallback."
            )
            return artefacts

        artefacts.build_status = "failed"
        try:
            context_dir = self._write_context(code, artefacts)
        except (ValueError, OSError) as exc:
            detail = str(exc) if isinstance(exc, ValueError) else "Could not stage the build context."
            artefacts.build_log = detail
            return artefacts

        try:
            digest = _context_digest(context_dir)
            success, artefacts.build_log = verify(
                executable, context_dir, self.build_timeout, self.health_timeout
            )
            if success:
                artefacts.build_status = "built"
                artefacts.verification_digest = digest
        except OSError:
            artefacts.build_log = "Could not read the temporary build context."
        finally:
            try:
                shutil.rmtree(context_dir)
            except OSError:
                artefacts.build_status = "failed"
                artefacts.verification_digest = ""
                artefacts.build_log += "\nCould not remove the temporary build context."
        if self.compose and artefacts.build_status == "built":
            self._compose_check(executable, code, artefacts)
        return artefacts

    def _compose_check(
        self, executable: str, code: GeneratedCode, artefacts: DeploymentArtefacts
    ) -> None:
        """Start the generated deployment itself with docker compose."""
        bundle = Path(tempfile.mkdtemp(prefix="p6_compose_"))
        try:
            write_bundle(code.files, artefacts, bundle)
            ok, artefacts.compose_log = compose_check(
                executable, bundle, timeout=self.build_timeout
            )
            artefacts.compose_status = "passed" if ok else "failed"
        except (ValueError, OSError) as exc:
            artefacts.compose_status = "failed"
            artefacts.compose_log = f"Could not prepare the compose bundle: {exc}"
        finally:
            shutil.rmtree(bundle, ignore_errors=True)

    # -- validation --------------------------------------------------------
    def validate(
        self, artefacts: DeploymentArtefacts, code: GeneratedCode | None = None
    ) -> List[str]:
        """Return deterministic problems with the artefacts (empty = ok).

        With ``code``, also check that every setting uses a variable name the
        code reads.
        """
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
            users = re.findall(r"(?im)^\s*USER[ \t]+([^\s:#]+)", dockerfile)
            if not users or users[-1].lower() in {"root", "0"}:
                issues.append(
                    "Dockerfile does not switch to a non-root USER."
                )
            healthchecks = re.findall(r"(?im)^\s*HEALTHCHECK[ \t]+(.*)$", dockerfile)
            if (not healthchecks or healthchecks[-1].strip().upper() == "NONE") and not artefacts.healthcheck_script:
                issues.append(
                    "No HEALTHCHECK in the Dockerfile and no healthcheck script."
                )

        if not compose.strip():
            issues.append("docker-compose file is missing.")
        else:
            if re.search(r'(?im)["\']?\bprivileged["\']?\s*:\s*["\']?(?:true|yes|on)\b', compose):
                issues.append("docker-compose enables privileged mode.")
            issues += _unprepared_volume_targets(compose, dockerfile)

        issues += _module_runs_outside_app("run script", artefacts.run_script or "")
        issues += _module_runs_outside_app("healthcheck script", artefacts.healthcheck_script or "")
        issues += _working_directory_without_pythonpath(artefacts)
        issues += _unread_variables(artefacts, code)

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
