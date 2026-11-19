"""Run the P1-P3 pipeline reading the prompt from a text file.

Keeps long prompts out of the shell entirely.

Usage:
    python -m scripts.run_showcase_from_file <project_dir> <prompt_file>

The prompt file holds one line with the description, one with the answers.
"""

from __future__ import annotations

import sys
from pathlib import Path

from src.cli_left_wing import main


if __name__ == "__main__":
    project = sys.argv[1]
    lines = Path(sys.argv[2]).read_text(encoding="utf-8").splitlines()
    prompt, answer = lines[0].strip(), lines[1].strip()
    raise SystemExit(
        main(
            [
                "--project",
                project,
                "--prompt",
                prompt,
                "--auto",
                "--answer-text",
                answer,
            ]
        )
    )
