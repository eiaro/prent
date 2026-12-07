"""BR-HW01: generate one diagnostic payload. Manual script; sends nothing.

Run from the repository root after editing the constants below::

    uv run python tests/hardware/br_hw01_generate.py

Writes the payload to the git-ignored ``tests/hardware/output/`` and appends a ``generated``
event (identifier, size, SHA-256, Prent version, commit) to ``br-hw01-log.jsonl`` there. See
docs/archive/brother-ql/hardware-investigations.md, BR-HW01 procedure. This is not a pytest
module and not a CLI.
"""

from __future__ import annotations

import datetime
import json
import shutil
import subprocess
from pathlib import Path

import prent
from prent.drivers.brother_ql_raster import CUT_EACH_LABEL, orientation_hypothesis
from prent.drivers.brother_ql_raster.diagnostics import (
    ALIGNMENT_PATTERN,
    ORIENTATION_PATTERN,
    diagnostic_payload,
)

MODEL = "QL-820NWB"  # or "QL-700"
MEDIA = "62"  # "62" for BR-HW01-ORI-1; narrow tape such as "29" for BR-HW01-ALN-1
PATTERN = ORIENTATION_PATTERN  # or ALIGNMENT_PATTERN
HYPOTHESIS = "H-LFM"
MARGIN_DOTS = 35
PRINTER_RECOVERY = True  # provisional choice P23-REC (BR-C11)
CUTTER = CUT_EACH_LABEL

OUTPUT = Path("tests/hardware/output")  # git-ignored
LOG = OUTPUT / "br-hw01-log.jsonl"

_ = ALIGNMENT_PATTERN  # imported so that switching PATTERN needs no import change


def _git(*args: str) -> str:
    git = shutil.which("git")
    if git is None:
        return "unknown"
    # Fixed arguments, no shell: records which source produced the payload.
    result = subprocess.run([git, *args], capture_output=True, text=True, check=False)  # noqa: S603
    return result.stdout.strip() if result.returncode == 0 else "unknown"


def _uncommitted_changes() -> bool | None:
    """Whether tracked files differ from the commit; ``None`` if git cannot tell."""
    status = _git("status", "--porcelain", "--untracked-files=no")
    return None if status == "unknown" else status != ""


def main() -> None:
    payload = diagnostic_payload(
        MODEL,
        MEDIA,
        PATTERN,
        orientation=orientation_hypothesis(HYPOTHESIS),
        cutter=CUTTER,
        printer_recovery=PRINTER_RECOVERY,
        margin_dots=MARGIN_DOTS,
    )
    OUTPUT.mkdir(parents=True, exist_ok=True)
    path = OUTPUT / (payload.identifier.replace("/", "_") + ".bin")
    path.write_bytes(payload.data)
    record = {
        "event": "generated",
        "utc": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
        "prent": prent.__version__,
        "commit": _git("rev-parse", "HEAD"),
        "uncommitted_changes": _uncommitted_changes(),
        "identifier": payload.identifier,
        "size": len(payload.data),
        "sha256": payload.sha256,
        "file": path.as_posix(),
    }
    with LOG.open("a", encoding="utf-8") as log:
        log.write(json.dumps(record) + "\n")
    print(json.dumps(record, indent=2))


if __name__ == "__main__":
    main()
