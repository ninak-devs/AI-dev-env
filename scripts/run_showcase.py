"""Run the P1-P3 pipeline for a showcase without shell quoting problems.

Usage:
    python -m scripts.run_showcase <project_dir> <prompt> <answer_text>
"""

from __future__ import annotations

import sys

from src.cli_left_wing import main


if __name__ == "__main__":
    project, prompt, answer = sys.argv[1], sys.argv[2], sys.argv[3]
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
