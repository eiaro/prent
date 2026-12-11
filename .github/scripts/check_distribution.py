"""Check the distribution allowlist before installation or upload."""

from __future__ import annotations

import argparse
from email import message_from_bytes
from pathlib import Path, PurePosixPath
from tarfile import open as open_tar
from zipfile import ZipFile

PACKAGE_FILES = {"__init__.py", "_native.pyi", "py.typed"}
ROOT_FILES = {"Cargo.lock", "Cargo.toml", "LICENSE", "PKG-INFO", "README.md", "pyproject.toml"}


def require(condition: object, message: object) -> None:
    if not condition:
        raise ValueError(message)


def check_metadata(data: bytes, dist: Path) -> str:
    metadata = message_from_bytes(data)
    version = metadata["Version"]
    if metadata["Name"] != "prent" or not version:
        raise ValueError("Prent name or version missing")
    require(metadata["License-Expression"] == "MIT", "expected MIT license")
    require(metadata["Requires-Python"] == ">=3.11", "unexpected Python version requirement")
    require("Typing :: Typed" in metadata.get_all("Classifier", []), "typing classifier missing")
    require(dist.name.startswith(f"prent-{version}"), "filename and metadata version disagree")
    return version


def check_wheel(path: Path) -> None:
    with ZipFile(path) as archive:
        files = {member for member in archive.namelist() if not member.endswith("/")}
        metadata_path = next(member for member in files if member.endswith(".dist-info/METADATA"))
        version = check_metadata(archive.read(metadata_path), path)
        dist_info = f"prent-{version}.dist-info"
        expected = {f"prent/{name}" for name in PACKAGE_FILES}
        expected |= {
            f"{dist_info}/METADATA",
            f"{dist_info}/RECORD",
            f"{dist_info}/WHEEL",
            f"{dist_info}/licenses/LICENSE",
        }
        extension = files & {"prent/_native.abi3.so", "prent/_native.pyd"}
        sbom = {f"{dist_info}/sboms/prent-python.cyclonedx.json"}
        require(
            len(extension) == 1 and expected <= files, f"missing wheel files: {expected - files}"
        )
        require(files <= expected | extension | sbom, files - expected - extension - sbom)
        require(
            "Tag: cp311-abi3-" in archive.read(f"{dist_info}/WHEEL").decode(), "missing abi3 tag"
        )


def check_sdist(path: Path) -> None:
    with open_tar(path) as archive:
        root = path.name.removesuffix(".tar.gz")
        members = archive.getmembers()
        required = {
            *ROOT_FILES,
            *(f"src/prent/{name}" for name in PACKAGE_FILES),
            "crates/prent/Cargo.toml",
            "crates/prent/src/lib.rs",
            "crates/prent-python/Cargo.toml",
            "crates/prent-python/src/lib.rs",
        }
        files = set()
        for member in members:
            parts = PurePosixPath(member.name).parts
            require(
                parts and parts[0] == root and ".." not in parts and "\\" not in member.name,
                member.name,
            )
            if member.isdir():
                continue
            require(member.isfile(), member.name)
            name = "/".join(parts[1:])
            files.add(name)
            require(
                name in required
                or name == "crates/prent/README.md"
                or (
                    len(parts) >= 5
                    and parts[1] == "crates"
                    and parts[2] in {"prent", "prent-python"}
                    and parts[3] in {"src", "examples", "tests"}
                    and parts[-1].endswith(".rs")
                ),
                member.name,
            )
        require(required <= files, required - files)
        pkg_info = archive.extractfile(f"{root}/PKG-INFO")
        if pkg_info is None:
            raise ValueError("missing source distribution metadata")
        check_metadata(pkg_info.read(), path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    files = sorted(args.directory.iterdir())
    require(files, "distribution directory is empty")
    for path in files:
        if path.suffix == ".whl":
            check_wheel(path)
        elif path.name.endswith(".tar.gz"):
            check_sdist(path)
        else:
            raise ValueError(f"Unexpected distribution file {path.name}")
        print(f"Verified {path.name}")


if __name__ == "__main__":
    main()
