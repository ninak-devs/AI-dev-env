"""Show that the generated tests catch a real bug (grading criterion C7).

For each showcase, one bug that violates a specific requirement is injected
into an in-memory copy of the committed code. The showcase's own generated
test suite then runs in the P5 Docker sandbox twice:

1. against the buggy copy - it must FAIL, naming the tests that caught it,
2. against the original code (the "fix") - it must PASS.

No file under p4_code/ is ever modified, so there is nothing to restore. The
evidence is written to ``showcases/<name>/p5_tests/injected_bug.{md,json}``
(outside ``tests/``, so pytest never collects it).

Usage::

    python scripts/inject_bug_check.py                  # all showcases
    python scripts/inject_bug_check.py 02_medium_booking

Exit code 0 when every bug was caught and every fix passed, 1 otherwise.
Requires Docker and the ``ai-dev-env-sandbox:1.0`` image (see README).
"""

from __future__ import annotations

import argparse
import difflib
import json
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.agents.p5_testing.sandbox import RunOutcome, SandboxRunner  # noqa: E402
from src.agents.p7_maintenance.agent import read_code_from_disk  # noqa: E402

SHOWCASES = Path("showcases")


@dataclass(frozen=True)
class Mutation:
    """One deliberate bug: replace ``find`` (exactly once) with ``replace``."""

    showcase: str
    bug_id: str
    requirement: str
    description: str
    file: str
    find: str
    replace: str


MUTATIONS: List[Mutation] = [
    Mutation(
        showcase="01_small_task_tracker",
        bug_id="BUG-1",
        requirement="REQ-1.4 Complete and reopen a task",
        description="`Task.markDone()` leaves the task open instead of setting it to done.",
        file="app/models.py",
        find=(
            "    def markDone(self) -> None:\n"
            "        self.status = TaskStatus.Completed\n"
        ),
        replace=(
            "    def markDone(self) -> None:\n"
            "        self.status = TaskStatus.Open\n"
        ),
    ),
    Mutation(
        showcase="02_medium_booking",
        bug_id="BUG-1",
        requirement="REQ-3.2 Prevent double booking of the same room and slot",
        description=(
            "The `UNIQUE (room_id, slot_start)` constraint is dropped from the "
            "bookings table, so the same room can be booked twice for one slot."
        ),
        file="app/repository.py",
        find=(
            "    slot_start TEXT NOT NULL,\n"
            "    UNIQUE (room_id, slot_start)\n"
        ),
        replace="    slot_start TEXT NOT NULL\n",
    ),
    Mutation(
        showcase="03_large_alerting",
        bug_id="BUG-1",
        requirement="REQ-2.3 Rule evaluation semantics (trigger on a false-to-true transition)",
        description=(
            "The `Armed` guard in `Evaluator.evaluateRules` is removed, so an "
            "already triggered rule fires a new alert on every measurement."
        ),
        file="app/service.py",
        find=(
            "            if rule.state is not RuleState.Armed:\n"
            "                continue\n"
            "            self._attachBaseline(rule, measurement)\n"
            "            if not self.ruleEngine.evaluate(rule, measurement):\n"
        ),
        replace=(
            "            self._attachBaseline(rule, measurement)\n"
            "            if not self.ruleEngine.evaluate(rule, measurement):\n"
        ),
    ),
    Mutation(
        showcase="04_sea_battle",
        bug_id="BUG-1",
        requirement="REQ-4.2 No peeking or shooting out of turn",
        description=(
            "The turn check in `Game.fire` is removed, so a player can fire "
            "again before the opponent has had a turn."
        ),
        file="app/models.py",
        find=(
            "        player = self.playerById(playerId)\n"
            "        if self.currentTurnPlayerNumber != player.playerNumber:\n"
            "            raise ConflictError(\"not your turn\")\n"
        ),
        replace="        player = self.playerById(playerId)\n",
    ),
]


def read_tests_from_disk(project_dir: Path) -> Dict[str, str]:
    """The committed generated suite: everything under p5_tests/tests/."""
    base = project_dir / "p5_tests"
    return {
        path.relative_to(base).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted((base / "tests").rglob("*"))
        if path.is_file() and "__pycache__" not in path.parts
    }


def apply_mutation(code: Dict[str, str], mutation: Mutation) -> Dict[str, str]:
    """Return a copy of ``code`` with the bug injected. Never touches disk."""
    source = code.get(mutation.file)
    if source is None:
        raise ValueError(f"{mutation.showcase}: {mutation.file} does not exist")
    # Files may have been checked out with CRLF; match on normalised text.
    normalised = source.replace("\r\n", "\n")
    count = normalised.count(mutation.find)
    if count != 1:
        raise ValueError(
            f"{mutation.showcase}: the code to mutate occurs {count} times in "
            f"{mutation.file} (expected exactly once); the code has changed, "
            "update the mutation in scripts/inject_bug_check.py"
        )
    mutated = dict(code)
    mutated[mutation.file] = normalised.replace(mutation.find, mutation.replace)
    return mutated


def _qualify(failure: str, tests: Dict[str, str]) -> str:
    """Turn pytest's 'FAILED ../dev::test_x - msg' into 'tests/file.py::test_x - msg'.

    The sandbox runs pytest with ``-c /dev/null``, so node ids lose their file
    path. Recover it from the suite: the file that defines the test function.
    """
    body = failure.split(" ", 1)[1] if " " in failure else failure
    node, _, message = body.partition(" - ")
    name = node.rsplit("::", 1)[-1]
    test_name = name.split("[", 1)[0]  # parametrised ids: test_x[case]
    files = [path for path, text in tests.items() if f"def {test_name}(" in text]
    where = f"{files[0]}::{name}" if len(files) == 1 else name
    return f"{where} - {message}" if message else where


def _summary_line(outcome: RunOutcome) -> str:
    """pytest's final 'N failed, M passed in Xs' line."""
    for line in reversed(outcome.stdout.splitlines()):
        stripped = line.strip("= ").strip()
        if " in " in stripped and ("passed" in stripped or "failed" in stripped):
            return stripped
    return outcome.skipped_reason or outcome.stderr.strip()[-200:] or "(no summary)"


def _run(code: Dict[str, str], tests: Dict[str, str]) -> tuple[RunOutcome, float]:
    start = time.time()
    outcome = SandboxRunner(allow_execution=True, timeout=300).run(code, tests)
    return outcome, time.time() - start


def check(mutation: Mutation) -> dict:
    project_dir = SHOWCASES / mutation.showcase
    code = read_code_from_disk(project_dir)
    tests = read_tests_from_disk(project_dir)
    mutated = apply_mutation(code, mutation)

    print(f"[{mutation.showcase}] {mutation.requirement}")
    print(f"  injecting: {mutation.description}")
    buggy, buggy_secs = _run(mutated, tests)
    print(f"  with bug : {_summary_line(buggy)}")
    fixed, fixed_secs = _run(code, tests)
    print(f"  fixed    : {_summary_line(fixed)}")

    caught = buggy.executed and not buggy.passed and bool(buggy.failures)
    fix_ok = fixed.executed and fixed.passed
    diff = "".join(
        difflib.unified_diff(
            code[mutation.file].replace("\r\n", "\n").splitlines(keepends=True),
            mutated[mutation.file].splitlines(keepends=True),
            fromfile=f"p4_code/{mutation.file} (committed)",
            tofile=f"p4_code/{mutation.file} (bug injected)",
            n=2,
        )
    )
    return {
        "showcase": mutation.showcase,
        "bug_id": mutation.bug_id,
        "requirement": mutation.requirement,
        "description": mutation.description,
        "file": f"p4_code/{mutation.file}",
        "diff": diff,
        "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "with_bug": {
            "passed": buggy.passed,
            "summary": _summary_line(buggy),
            "failing_tests": [_qualify(f, tests) for f in buggy.failures],
            "seconds": round(buggy_secs, 1),
        },
        "after_fix": {
            "passed": fixed.passed,
            "summary": _summary_line(fixed),
            "coverage_percent": fixed.coverage_percent,
            "seconds": round(fixed_secs, 1),
        },
        "bug_caught": caught,
        "fix_verified": fix_ok,
    }


def to_markdown(result: dict) -> str:
    ok = result["bug_caught"] and result["fix_verified"]
    verdict = "caught and fixed" if ok else "NOT demonstrated"
    lines = [
        f"# Injected bug: {verdict}",
        "",
        "Generated by `scripts/inject_bug_check.py`. A bug that violates one "
        "requirement is injected into an in-memory copy of the committed code; "
        "the generated test suite runs in the P5 Docker sandbox against the "
        "buggy copy and then against the original code.",
        "",
        f"- **Requirement:** {result['requirement']}",
        f"- **Bug:** {result['description']}",
        f"- **Run at:** {result['run_at']}",
        "",
        "## The injected change",
        "",
        "```diff",
        result["diff"].rstrip(),
        "```",
        "",
        "## With the bug: tests fail",
        "",
        f"`{result['with_bug']['summary']}`",
        "",
    ]
    lines += [f"- `{name}`" for name in result["with_bug"]["failing_tests"]] or ["_(none)_"]
    lines += [
        "",
        "## After the fix (original code): tests pass",
        "",
        f"`{result['after_fix']['summary']}` "
        f"(coverage {result['after_fix']['coverage_percent']:.0f} %)",
        "",
    ]
    return "\n".join(lines)


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("showcases", nargs="*", help="default: all with a mutation")
    args = parser.parse_args(argv)

    selected = [m for m in MUTATIONS if not args.showcases or m.showcase in args.showcases]
    if not selected:
        print(f"No mutation defined for: {', '.join(args.showcases)}", file=sys.stderr)
        return 1

    all_ok = True
    for mutation in selected:
        result = check(mutation)
        out = SHOWCASES / mutation.showcase / "p5_tests"
        (out / "injected_bug.json").write_text(
            json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        (out / "injected_bug.md").write_text(to_markdown(result), encoding="utf-8")
        ok = result["bug_caught"] and result["fix_verified"]
        all_ok &= ok
        print(f"  verdict  : {'caught and fixed' if ok else 'NOT demonstrated'}"
              f" -> {out / 'injected_bug.md'}\n")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
