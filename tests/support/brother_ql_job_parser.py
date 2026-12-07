"""An independent Brother QL raster job parser for the multi-page tests (issue #37).

Written from the command lengths and job structure in docs/reference/brother-ql/raster-protocol.md
§1, §1.2, §2, §4.1, §8 and §9, not from Prent's encoder: an invalidate run of ``00`` and
``ESC @`` once per job; then, per page, control codes, raster lines (``g 00 n`` + *n* bytes, or
``Z``), and ``0C`` after every page but the last, ``1A`` after the last. Compressed ``g`` lines
(after ``M 02``) are expanded with the independent PackBits decoder. Test support only: nothing
here is imported by ``src/prent``.
"""

from __future__ import annotations

from dataclasses import dataclass

from packbits_decoder import packbits_decode

ESC = 0x1B
PRINT_PAGE = 0x0C
PRINT_WITH_FEEDING = 0x1A

# ESC i <letter>: total command length in bytes, including ESC i and the letter (§1.2, §2, §6).
_ESC_I_LENGTHS = {
    0x61: 4,  # ESC i a n: command mode
    0x21: 4,  # ESC i ! n: automatic status notification
    0x7A: 13,  # ESC i z n1..n10: print information
    0x4D: 4,  # ESC i M n: various mode
    0x41: 4,  # ESC i A n: cut every n labels
    0x4B: 4,  # ESC i K n: expanded mode
    0x64: 5,  # ESC i d n1 n2: margin
}


class JobParseError(ValueError):
    """The data is not a well-formed raster job."""


@dataclass(frozen=True, slots=True)
class Page:
    """One page: its control commands in order, its full-head lines and its terminator."""

    commands: tuple[bytes, ...]
    lines: tuple[bytes, ...]
    raw_lines: tuple[bytes, ...]
    terminator: int

    def command(self, prefix: bytes) -> bytes:
        """The one control command that starts with *prefix*."""
        found = [c for c in self.commands if c.startswith(prefix)]
        if len(found) != 1:
            raise JobParseError(f"{len(found)} commands start with {prefix.hex(' ')}")
        return found[0]

    @property
    def print_information(self) -> bytes:
        return self.command(b"\x1b\x69\x7a")

    @property
    def page_flag(self) -> int:
        """n9 of ``ESC i z``: 0 on the first page, 1 on the following pages (§2)."""
        return self.print_information[11]

    @property
    def line_count(self) -> int:
        """n5 to n8 of ``ESC i z``: the raster line count, 32-bit little-endian (§2)."""
        return int.from_bytes(self.print_information[7:11], "little")


@dataclass(frozen=True, slots=True)
class Job:
    invalidate_bytes: int
    pages: tuple[Page, ...]


def parse_job(data: bytes, line_bytes: int) -> Job:
    """Split *data* into its pages; every ``g`` line must give *line_bytes* bytes."""
    index = 0
    while index < len(data) and data[index] == 0:
        index += 1
    invalidate = index
    if data[index : index + 2] != b"\x1b\x40":
        raise JobParseError(f"no ESC @ after the {invalidate} invalidate bytes")
    index += 2
    pages: list[Page] = []
    compressed = False
    while index < len(data):
        commands: list[bytes] = []
        lines: list[bytes] = []
        raw: list[bytes] = []
        while True:
            if index >= len(data):
                raise JobParseError("the job ends inside a page")
            byte = data[index]
            if byte in (PRINT_PAGE, PRINT_WITH_FEEDING):
                index += 1
                break
            if byte == ESC:
                if data[index + 1] != 0x69 or data[index + 2] not in _ESC_I_LENGTHS:
                    raise JobParseError(f"unknown ESC command at offset {index}")
                if lines:
                    raise JobParseError(f"a control command after raster lines at {index}")
                length = _ESC_I_LENGTHS[data[index + 2]]
                commands.append(data[index : index + length])
                index += length
            elif byte == 0x4D:  # M n: compression mode
                if lines:
                    raise JobParseError(f"M after raster lines at offset {index}")
                compressed = data[index + 1] == 0x02
                commands.append(data[index : index + 2])
                index += 2
            elif byte == 0x5A:  # Z: one blank line
                lines.append(bytes(line_bytes))
                raw.append(data[index : index + 1])
                index += 1
            elif byte == 0x67:  # g 00 n d1..dn
                if data[index + 1] != 0:
                    raise JobParseError(f"g without 00 at offset {index}")
                length = data[index + 2]
                payload = data[index + 3 : index + 3 + length]
                if len(payload) != length:
                    raise JobParseError("truncated g command")
                line = packbits_decode(payload) if compressed else payload
                if len(line) != line_bytes:
                    raise JobParseError(f"a line of {len(line)} bytes, not {line_bytes}")
                lines.append(line)
                raw.append(data[index : index + 3 + length])
                index += 3 + length
            else:
                raise JobParseError(f"unexpected byte {byte:#04x} at offset {index}")
        pages.append(Page(tuple(commands), tuple(lines), tuple(raw), data[index - 1]))
    if not pages:
        raise JobParseError("the job has no page")
    terminators = [page.terminator for page in pages]
    if terminators != [PRINT_PAGE] * (len(pages) - 1) + [PRINT_WITH_FEEDING]:
        raise JobParseError(f"page terminators {bytes(terminators).hex(' ')}")
    return Job(invalidate, tuple(pages))
