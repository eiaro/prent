"""Architectural boundary of the transport layer (AGENTS.md §5, §8, TC-PK-05, TC-CN-07)."""

import ast
import json
import subprocess
import sys
from importlib import resources

STANDARD_LIBRARY = {
    "__future__",
    "collections",
    "dataclasses",
    "enum",
    "errno",
    "importlib",
    "ipaddress",
    "math",
    "os",
    "pathlib",
    "re",
    "select",
    "socket",
    "sys",
    "time",
    "types",
    "typing",
}
MANUFACTURERS = ("brother", "zebra", "intermec", "honeywell", "tsc")


def _modules() -> list[tuple[str, str]]:
    package = resources.files("prent.transports")
    modules = [
        (entry.name, entry.read_text(encoding="utf-8"))
        for entry in package.iterdir()
        if entry.name.endswith(".py")
    ]
    assert modules
    return modules


def _imports(source: str) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def test_transports_import_only_the_standard_library_core_and_themselves() -> None:
    """Transports depend on the core only: no drivers, no optional or third-party packages."""
    for name, source in _modules():
        for imported in _imports(source):
            top = imported.split(".")[0]
            if top == "prent":
                assert imported.startswith(("prent.core", "prent.transports")), (name, imported)
            else:
                assert top in STANDARD_LIBRARY, (name, imported)


def test_only_the_usb_transport_loads_pyusb_and_only_lazily() -> None:
    """PyUSB is optional (TC-CN-07): no module imports it at import time (checked above), and
    only the USB transport names it, for the import made when a transport is constructed."""
    for name, source in _modules():
        mentions = "usb.core" in source or "usb.util" in source
        assert mentions == (name == "usb.py"), name


def test_transports_name_no_manufacturer() -> None:
    """Transports carry no printer-specific behaviour (AGENTS.md §8)."""
    for name, source in _modules():
        lowered = source.lower()
        for manufacturer in MANUFACTURERS:
            assert f"{manufacturer} " not in lowered, (name, manufacturer)
            assert f"{manufacturer}_" not in lowered, (name, manufacturer)


def test_core_does_not_import_transports() -> None:
    """Dependencies flow toward the core, never back (AGENTS.md §5)."""
    for entry in resources.files("prent.core").iterdir():
        if entry.name.endswith(".py"):
            for imported in _imports(entry.read_text(encoding="utf-8")):
                assert not imported.startswith("prent.transports"), (entry.name, imported)


def test_importing_transports_loads_no_optional_or_hardware_modules() -> None:
    code = (
        "import json, sys; import prent.transports, prent.transports.mock; "
        "print(json.dumps(sorted(m for m in ('usb', 'PIL', 'serial') "
        "if m in sys.modules)))"
    )
    result = subprocess.run(  # noqa: S603 - fixed interpreter and argument list
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    assert json.loads(result.stdout) == []
