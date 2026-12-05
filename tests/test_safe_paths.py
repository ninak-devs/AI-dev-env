"""safe_relative_path rejects paths that are unsafe on any OS (P4 writes them to disk)."""

import pytest

from src.agents.p4_codegen.paths import safe_relative_path


@pytest.mark.parametrize("path", [
    "CON", "app/nul.txt", "COM1.py", "lpt9", "AUX/x.py",   # Windows device names
    "../etc/passwd", "app/../x.py", ".git/config", "", "a//b",
    "trailing.", "space /x.py", "a:b.py", "q?.py",
])
def test_unsafe_paths_are_rejected(path):
    with pytest.raises(ValueError):
        safe_relative_path(path)


@pytest.mark.parametrize("path, expected", [
    ("app/models.py", "app/models.py"),
    ("app\\cli.py", "app/cli.py"),
    ("tests/test_console.py", "tests/test_console.py"),  # "console" is not a device name
])
def test_safe_paths_are_normalised(path, expected):
    assert safe_relative_path(path) == expected
