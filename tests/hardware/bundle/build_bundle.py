"""Build the Brother QL hardware verification bundle (issue #25) as one ``.tar.gz`` archive.

For a printer attached to a Linux machine without the repository, such as a Raspberry Pi. Run
on the development machine, from anywhere in the repository (needs git and uv)::

    uv run python tests/hardware/bundle/build_bundle.py

By default the bundle is built from the **committed** revision ``HEAD`` (``git archive``):
uncommitted changes are not included, and the commit recorded in ``BUILD_INFO.json`` and in
every hardware record is exactly the source that was packaged. ``--worktree`` packages the
working tree instead, for trying the packaging itself; such a bundle is named ``-dirty`` and
records ``uncommitted_changes: true``.

The archive holds the Prent wheel built from that source, ``constraints.txt`` with the
``uv.lock`` versions of every dependency (``setup.sh`` installs Pillow, PyUSB and pytest from
PyPI within them), the hardware tests, ``check.py``, ``setup.sh``, ``run.sh`` and
``BUILD_INFO.json`` (commit, Prent version, SHA-256 of the wheel). Archive timestamps are the
commit time, so rebuilding the same commit gives the same archive.
"""

from __future__ import annotations

import argparse
import datetime
import gzip
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

# Source path -> path in the bundle.
FILES = {
    "tests/hardware/conftest.py": "tests/conftest.py",
    "tests/support/brother_ql_hardware.py": "tests/brother_ql_hardware.py",
    "tests/hardware/test_brother_ql_hardware.py": "tests/test_brother_ql_hardware.py",
    "tests/hardware/br_hw_report.py": "br_hw_report.py",
    "tests/hardware/bundle/check.py": "check.py",
    "tests/hardware/bundle/pytest.ini": "pytest.ini",
    "tests/hardware/bundle/README.md": "README.md",
    "tests/hardware/bundle/setup.sh": "setup.sh",
    "tests/hardware/bundle/run.sh": "run.sh",
    "LICENSE": "LICENSE",
}


def _run(args: list[str], cwd: Path, env: dict[str, str] | None = None) -> str:
    """Run a fixed tool command (no shell) and return its standard output."""
    print("+", " ".join(args), flush=True)
    result = subprocess.run(  # noqa: S603 - fixed tools, arguments from this script
        args, cwd=cwd, env=env, capture_output=True, text=True, check=False
    )
    if result.returncode:
        sys.stderr.write(result.stdout + result.stderr)
        raise SystemExit(f"command failed ({result.returncode}): {' '.join(args)}")
    return result.stdout


def _tool(name: str) -> str:
    path = shutil.which(name)
    if path is None:
        raise SystemExit(f"{name} is required on the build machine")
    return path


def _source(repo: Path, work: Path, worktree: bool) -> Path:
    """The source tree to package: ``HEAD`` extracted with ``git archive``, or the repo."""
    if worktree:
        return repo
    archive = subprocess.run(  # noqa: S603 - fixed git command
        [_tool("git"), "archive", "--format=tar", "HEAD"], cwd=repo, capture_output=True, check=True
    ).stdout
    source = work / "source"
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(source, filter="data")
    return source


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the hardware verification bundle.")
    parser.add_argument("--output", type=Path, default=Path("dist/hardware"))
    parser.add_argument("--worktree", action="store_true", help="package uncommitted changes")
    args = parser.parse_args()

    git, uv = _tool("git"), _tool("uv")
    repo = Path(_run([git, "rev-parse", "--show-toplevel"], Path.cwd()).strip())
    commit = _run([git, "rev-parse", "HEAD"], repo).strip()
    epoch = int(_run([git, "show", "-s", "--format=%ct", "HEAD"], repo).strip())
    dirty = bool(_run([git, "status", "--porcelain"], repo).strip())
    if dirty and not args.worktree:
        print("note: uncommitted changes are NOT included (packaging HEAD)", file=sys.stderr)
    uncommitted = dirty and args.worktree
    name = f"prent-hw-{commit[:12]}{'-dirty' if uncommitted else ''}"

    files: dict[str, bytes] = {}
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        source = _source(repo, work, args.worktree)
        built = work / "built"
        env = {**os.environ, "SOURCE_DATE_EPOCH": str(epoch)}
        _run([uv, "build", "--wheel", "--out-dir", str(built)], source, env)
        (wheel,) = built.glob("prent-*.whl")
        files[f"wheels/{wheel.name}"] = wheel.read_bytes()
        files["constraints.txt"] = _run(
            [uv, "export", "--frozen", "--no-hashes", "--no-emit-project",
             "--all-groups", "--all-extras",
             "--format", "requirements-txt"],
            source,
        ).encode()  # fmt: skip
        for src, dest in FILES.items():
            files[dest] = (source / src).read_bytes()

    version = wheel.name.split("-")[1]
    files["requirements.txt"] = f"./wheels/{wheel.name}[image,usb]\npytest\n".encode()
    info = {
        "bundle": name,
        "commit": commit,
        "commit_time": datetime.datetime.fromtimestamp(epoch, datetime.UTC).isoformat(),
        "uncommitted_changes": uncommitted,
        "packaged_from": "working tree" if args.worktree else "git archive HEAD",
        "prent_version": version,
        "prent_wheel": {
            "file": wheel.name,
            "sha256": hashlib.sha256(files[f"wheels/{wheel.name}"]).hexdigest(),
        },
    }
    files["BUILD_INFO.json"] = (json.dumps(info, indent=2) + "\n").encode()

    args.output.mkdir(parents=True, exist_ok=True)
    archive = args.output / f"{name}.tar.gz"
    with (
        archive.open("wb") as raw,
        gzip.GzipFile(fileobj=raw, mode="wb", mtime=epoch) as gz,
        tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as tar,
    ):
        for path, data in sorted(files.items()):
            if path.endswith(".sh"):
                data = data.replace(b"\r\n", b"\n")
            entry = tarfile.TarInfo(f"{name}/{path}")
            entry.size, entry.mtime = len(data), epoch
            entry.mode = 0o755 if path.endswith(".sh") else 0o644
            tar.addfile(entry, io.BytesIO(data))
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    print(f"wrote {archive} ({archive.stat().st_size // 1024} KiB), sha256 {digest}")
    print(f"commit {commit}{' with uncommitted changes' if uncommitted else ''}")


if __name__ == "__main__":
    main()
