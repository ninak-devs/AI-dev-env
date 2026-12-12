"""Prepare the drift step of the live demo: a developer's code change, made before the talk.

Adds one method to the generated Task class of showcase 1, as a developer would
in the IDE:

    def isCompleted(self) -> bool:
        return self.status == TaskStatus.Completed

The class diagram does not have it, so in the app "Reload code from disk" then
reports the drift, and "Update diagram from code" adds ``+isCompleted() bool``
to the diagram. Nothing is renamed, so the tests (and the bug injection run in
the demo) behave exactly as before.

Usage, after "Start drift check (P7)" in the app::

    .venv\\Scripts\\python.exe scripts\\demo_drift.py

Undo (after the demo)::

    powershell -ExecutionPolicy Bypass -File scripts\\demo_reset.ps1
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / "showcases" / "01_small_task_tracker" / "p4_code" / "app" / "models.py"
ANCHOR = "    def toggleStatus(self) -> None:\n"
METHOD = (
    "    def isCompleted(self) -> bool:\n"
    "        return self.status == TaskStatus.Completed\n"
    "\n"
)


def main() -> int:
    raw = MODELS.read_bytes().decode("utf-8")
    newline = "\r\n" if "\r\n" in raw else "\n"
    text = raw.replace("\r\n", "\n")
    if "def isCompleted(" in text:
        print("Already prepared: Task.isCompleted() is in app/models.py.")
        return 0
    if text.count(ANCHOR) != 1:
        print("app/models.py is not in its committed state. Run scripts\\demo_reset.ps1 first.")
        return 1
    text = text.replace(ANCHOR, METHOD + ANCHOR)
    MODELS.write_bytes(text.replace("\n", newline).encode("utf-8"))
    line = text[: text.index("    def isCompleted(")].count("\n") + 1
    print(f"Added Task.isCompleted() to app/models.py (line {line}).")
    print("In the app: Drift, then Reload code from disk. Undo: scripts\\demo_reset.ps1")
    return 0


if __name__ == "__main__":
    sys.exit(main())
