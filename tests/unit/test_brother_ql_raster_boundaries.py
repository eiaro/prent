"""Brother QL raster package boundaries: transports only in the driver module, no hardware or
optional dependency on import, Pillow only when an image is prepared, and the driver registered
under ``brother_ql_raster`` (AGENTS.md §5, §7, §16; TC-PK-05; issue #41)."""

import ast
import json
import subprocess
import sys
from importlib import metadata, resources

import prent.drivers.brother_ql_raster as package
from prent import Driver
from prent.core.registry import ENTRY_POINT_GROUP

STANDARD_LIBRARY = {
    "__future__",
    "collections",
    "dataclasses",
    "enum",
    "hashlib",
    "math",  # the driver's completion_timeout check (issue #43)
    "time",  # the driver's monotonic status deadlines (issue #43)
    "types",
    "typing",
}


def _names(node: ast.AST) -> set[str]:
    if isinstance(node, ast.Import):
        return {alias.name for alias in node.names}
    if isinstance(node, ast.ImportFrom) and node.module:
        return {node.module}
    return set()


def _imports(source: str) -> tuple[set[str], set[str]]:
    """Imports at run time, and imports only inside ``if TYPE_CHECKING:`` blocks."""
    tree = ast.parse(source)
    typing_only: set[str] = set()
    typing_nodes: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.If) and ast.unparse(node.test) == "TYPE_CHECKING":
            for child in node.body:
                for inner in ast.walk(child):
                    typing_only |= _names(inner)
                    typing_nodes.add(id(inner))
    runtime: set[str] = set()
    for node in ast.walk(tree):
        if id(node) not in typing_nodes:
            runtime |= _names(node)
    return runtime, typing_only


def test_package_imports_only_the_standard_library_core_imaging_and_itself() -> None:
    """No PyUSB; Pillow only for type checking (it is loaded lazily by prent.imaging when an
    image is prepared). Only the driver module uses transports: the catalogue, preparation,
    encoder and diagnostics never send."""
    modules = [
        entry
        for entry in resources.files("prent.drivers.brother_ql_raster").iterdir()
        if entry.name.endswith(".py")
    ]
    assert modules
    for module in modules:
        runtime, typing_only = _imports(module.read_text(encoding="utf-8"))
        for name in runtime:
            top = name.split(".")[0]
            if top == "prent":
                allowed: tuple[str, ...] = (
                    "prent.core",
                    "prent.drivers.brother_ql_raster",
                    "prent.imaging",
                )
                if module.name == "driver.py":
                    allowed += ("prent.transports",)
                assert name.startswith(allowed), (module.name, name)
            else:
                assert top in STANDARD_LIBRARY, (module.name, name)
        assert all(
            name.split(".")[0] == "PIL" or name.startswith("prent.drivers.brother_ql_raster")
            for name in typing_only
        ), (module.name, typing_only)


def test_imaging_imports_only_the_standard_library_and_core() -> None:
    """prent.imaging is reusable: no driver, no transport; Pillow is imported lazily."""
    source = resources.files("prent").joinpath("imaging.py").read_text(encoding="utf-8")
    runtime, typing_only = _imports(source)
    for name in runtime:
        top = name.split(".")[0]
        if top == "prent":
            assert name.startswith("prent.core"), name
        else:
            assert top in STANDARD_LIBRARY | {"importlib", "fractions"}, name
    assert typing_only == {"PIL"}


def test_catalogue_works_and_preparation_fails_clearly_without_pillow() -> None:
    """Without prent[image], the catalogue still works and preparation names the extra."""
    code = "\n".join(
        [
            "import json, sys",
            "sys.modules['PIL'] = None  # makes any import of Pillow fail",
            "import prent, prent.imaging",
            "from prent.drivers.brother_ql_raster import prepare_image, resolve",
            "combination = resolve('QL-700', '62')",
            "try:",
            "    prepare_image(object(), combination)",
            "except prent.ConfigurationError as exc:",
            "    print(json.dumps([str(exc), type(exc.__cause__).__name__]))",
        ]
    )
    result = subprocess.run(  # noqa: S603 - fixed interpreter and argument list
        [sys.executable, "-c", code], capture_output=True, text=True, check=True, timeout=60
    )
    message, cause = json.loads(result.stdout)
    assert "prent[image]" in message
    assert cause in ("ImportError", "ModuleNotFoundError")


def test_importing_the_package_loads_no_optional_or_hardware_modules() -> None:
    code = (
        "import json, sys; import prent.drivers.brother_ql_raster; "
        "print(json.dumps(sorted(m for m in ('usb', 'PIL', 'serial') if m in sys.modules)))"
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


def test_the_driver_is_registered_as_an_entry_point() -> None:
    """Issue #41: the built-in driver is registered like a plugin, under its identifier, and
    refers to the driver class (AGENTS.md §7)."""
    entries = [
        entry
        for entry in metadata.entry_points(group=ENTRY_POINT_GROUP)
        if entry.name == package.DRIVER_IDENTIFIER
    ]
    assert [entry.value for entry in entries] == [
        "prent.drivers.brother_ql_raster:BrotherQLRasterDriver"
    ]
    assert isinstance(entries[0].load()(), Driver)
