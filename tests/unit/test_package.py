"""Package-level smoke tests for the Prent scaffold."""

import json
import subprocess
import sys
from importlib import metadata, resources

import prent


def test_version_matches_distribution_metadata() -> None:
    assert prent.__version__ == metadata.version("prent")


def test_version_is_initial_development_release() -> None:
    assert prent.__version__ == "0.1.0.dev0"


def test_package_ships_py_typed_marker() -> None:
    assert resources.files("prent").joinpath("py.typed").is_file()


def test_distribution_declares_mit_license() -> None:
    assert metadata.metadata("prent")["License-Expression"] == "MIT"


def test_import_does_not_load_optional_or_hardware_modules() -> None:
    """Importing Prent must not require hardware libraries or imaging dependencies."""
    code = (
        "import json, sys; import prent; "
        "print(json.dumps(sorted(m for m in ('usb', 'PIL', 'serial') if m in sys.modules)))"
    )
    result = subprocess.run(  # noqa: S603 - fixed interpreter and argument list
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    assert json.loads(result.stdout) == []
