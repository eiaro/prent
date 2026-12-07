"""Loader for the QL-700 status packets captured on hardware (issue #46).

The fixture and its provenance record are in ``tests/fixtures/brother_ql/status/``. Test
support only: nothing here is imported by ``src/prent``.
"""

from __future__ import annotations

import json
from pathlib import Path

__all__ = ["QL700_CAPTURES", "load"]

FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "fixtures"
    / "brother_ql"
    / "status"
    / "ql700_usb_2026-12-07.json"
)
_NAMES = frozenset({"idle", "cover_open", "no_media", "media_mismatch"})


def load(path: Path = FIXTURE) -> dict[str, bytes]:
    """The captured packets by name, each checked to be 32 bytes starting with ``80 20 42``.

    Raises:
        ValueError: if the file is not the expected schema or a packet is malformed.
    """
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != 1 or data.get("model") != "QL-700":
        raise ValueError(f"{path.name}: unexpected schema or model")
    packets = data["packets"]
    if set(packets) != _NAMES:
        raise ValueError(f"{path.name}: expected packets {sorted(_NAMES)}, got {sorted(packets)}")
    result: dict[str, bytes] = {}
    for name, entry in packets.items():
        raw = bytes.fromhex(entry["hex"])
        if len(raw) != 32 or not raw.startswith(b"\x80\x20\x42"):
            raise ValueError(f"{path.name}: packet {name!r} is not a 32-byte status packet")
        result[name] = raw
    return result


QL700_CAPTURES = load()
