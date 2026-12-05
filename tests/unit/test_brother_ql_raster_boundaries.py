"""Brother QL raster package boundaries: catalogue only, no hardware, no runtime dependencies,
no registered driver (AGENTS.md §5, §16; TC-PK-05)."""

import ast
import json
import subprocess
import sys
from importlib import metadata, resources

import prent.drivers.brother_ql_raster as package
from prent import Driver
from prent.core.registry import ENTRY_POINT_GROUP

STANDARD_LIBRARY = {"__future__", "collections", "dataclasses", "enum", "types"}


def _imports(source: str) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def test_package_imports_only_the_standard_library_core_and_itself() -> None:
    """No transports, no Pillow, no PyUSB: the catalogue never touches hardware."""
    modules = [
        entry
        for entry in resources.files("prent.drivers.brother_ql_raster").iterdir()
        if entry.name.endswith(".py")
    ]
    assert modules
    for module in modules:
        for name in _imports(module.read_text(encoding="utf-8")):
            top = name.split(".")[0]
            if top == "prent":
                assert name.startswith(("prent.core", "prent.drivers.brother_ql_raster")), (
                    module.name,
                    name,
                )
            else:
                assert top in STANDARD_LIBRARY, (module.name, name)


def test_importing_the_package_loads_no_optional_or_hardware_modules() -> None:
    code = (
        "import json, sys; import prent.drivers.brother_ql_raster; "
        "print(json.dumps(sorted(m for m in ('usb', 'PIL', 'serial', "
        "'prent.transports') if m in sys.modules)))"
    )
    result = subprocess.run(  # noqa: S603 - fixed interpreter and argument list
        [sys.executable, "-c", code], capture_output=True, text=True, check=True, timeout=60
    )
    assert json.loads(result.stdout) == []


def test_importing_prent_does_not_import_drivers() -> None:
    code = "import json, sys; import prent; print(json.dumps('prent.drivers' in sys.modules))"
    result = subprocess.run(  # noqa: S603 - fixed interpreter and argument list
        [sys.executable, "-c", code], capture_output=True, text=True, check=True, timeout=60
    )
    assert json.loads(result.stdout) is False


def test_no_driver_is_implemented_or_registered() -> None:
    """No incomplete driver claims printing support (issue #19 scope)."""
    assert not any(isinstance(value, Driver) for value in vars(package).values())
    names = {entry.name for entry in metadata.entry_points(group=ENTRY_POINT_GROUP)}
    assert package.DRIVER_IDENTIFIER not in names
