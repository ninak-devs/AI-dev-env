"""Portable path checks for generated artefacts that are written to disk."""

import ntpath
import re
from pathlib import PureWindowsPath

# Windows device names (CON, NUL, COM1, ...) on every platform. ntpath.isreserved
# exists from Python 3.13; PurePath.is_reserved is deprecated there and is
# removed in 3.15, so keep it only as the fallback for older interpreters.
if hasattr(ntpath, "isreserved"):
    _is_reserved = ntpath.isreserved
else:  # pragma: no cover - Python < 3.13
    def _is_reserved(name: str) -> bool:
        return PureWindowsPath(name).is_reserved()


def safe_relative_path(path: str) -> str:
    """Return a canonical relative path or reject unsafe/ambiguous names."""
    parts = path.replace("\\", "/").split("/")
    if any(
        not part or part.casefold() in {".", "..", ".git"}
        or part.endswith((" ", ".")) or _is_reserved(part)
        or re.search(r'[<>:"|?*\x00-\x1f]', part)
        for part in parts
    ):
        raise ValueError("Unsafe relative file path.")
    return "/".join(parts)
