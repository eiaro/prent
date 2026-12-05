"""Architectural boundary of the core (AGENTS.md §5, TC-PK-05)."""

import ast
from importlib import resources

ALLOWED_TOP_LEVEL = {"__future__", "collections", "dataclasses", "enum", "fractions", "math", "re"}
ALLOWED_TOP_LEVEL |= {"importlib", "inspect", "logging", "threading", "typing", "prent"}


def _imports(source: str) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def test_core_imports_only_standard_library_and_core() -> None:
    """The core must not import drivers, transports or third-party packages."""
    core = resources.files("prent.core")
    modules = [entry for entry in core.iterdir() if entry.name.endswith(".py")]
    assert modules
    for module in modules:
        for name in _imports(module.read_text(encoding="utf-8")):
            assert name.split(".")[0] in ALLOWED_TOP_LEVEL, (module.name, name)
            if name.startswith("prent"):
                assert name == "prent.core" or name.startswith("prent.core."), (module.name, name)
