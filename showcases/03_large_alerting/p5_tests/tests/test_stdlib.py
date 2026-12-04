import ast
import sys
from pathlib import Path


def test_app_modules_use_stdlib_only():
    app_dir = Path(__file__).parent.parent / "app"
    stdlib = set(sys.stdlib_module_names)
    for py_file in app_dir.glob("*.py"):
        tree = ast.parse(py_file.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    assert top in stdlib or top == "app", (
                        f"{py_file.name} imports non-stdlib module {top}"
                    )
            elif isinstance(node, ast.ImportFrom):
                if node.level == 0 and node.module:
                    top = node.module.split(".")[0]
                    assert top in stdlib or top == "app", (
                        f"{py_file.name} imports non-stdlib module {top}"
                    )
