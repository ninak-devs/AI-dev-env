"""Portable path checks for generated artefacts that are written to disk."""

import re
from pathlib import PureWindowsPath


def safe_relative_path(path: str) -> str:
    """Return a canonical relative path or reject unsafe/ambiguous names."""
    parts = path.replace("\\", "/").split("/")
    if any(
        not part or part.casefold() in {".", "..", ".git"}
        or part.endswith((" ", ".")) or PureWindowsPath(part).is_reserved()
        or re.search(r'[<>:"|?*\x00-\x1f]', part)
        for part in parts
    ):
        raise ValueError("Unsafe relative file path.")
    return "/".join(parts)
