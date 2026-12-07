"""An independent PackBits decoder and compressed-job parser for the Brother QL tests (#33).

Written from the run rules in docs/reference/brother-ql/raster-protocol.md §4.1, not from Prent's
encoder: a count byte 0 to 127 is followed by that many plus one literal bytes; a count byte
129 to 255 (-127 to -1) by one byte repeated 257 minus the count times; 128 (-128) is not
defined and is rejected (BR-Q08). Test support only: nothing here is imported by
``src/prent``.
"""

from __future__ import annotations

ZERO_LINE = 0x5A  # Z
RASTER_LINE = 0x67  # g
PRINT_WITH_FEEDING = b"\x1a"


class DecodeError(ValueError):
    """The data is not valid PackBits or not a valid compressed raster section."""


def packbits_decode(data: bytes) -> bytes:
    """Expand PackBits *data*; raise :class:`DecodeError` on a truncated run or ``80h``."""
    out = bytearray()
    index = 0
    while index < len(data):
        count = data[index]
        index += 1
        if count == 0x80:
            raise DecodeError(f"undefined count byte 80h at offset {index - 1}")
        if count < 0x80:
            length = count + 1
            if index + length > len(data):
                raise DecodeError("truncated literal run")
            out += data[index : index + length]
            index += length
        else:
            if index >= len(data):
                raise DecodeError("truncated repeat run")
            out += bytes([data[index]]) * (257 - count)
            index += 1
    return bytes(out)


def count_bytes(data: bytes) -> list[int]:
    """The count bytes of PackBits *data*, in order."""
    counts = []
    index = 0
    while index < len(data):
        count = data[index]
        counts.append(count)
        index += 1 + (count + 1 if count < 0x80 else 1)
    return counts


def decode_raster_section(section: bytes, line_bytes: int) -> tuple[list[bytes], list[bytes]]:
    """Parse compressed raster commands up to the final ``1A``.

    Returns the decoded full-head lines and the raw commands (``Z`` or ``g 00 n data``).
    Every ``g`` line must expand to exactly *line_bytes*; ``Z`` is a line of zeros.
    """
    if not section.endswith(PRINT_WITH_FEEDING):
        raise DecodeError("the raster section does not end with 1A")
    body = section[:-1]
    lines: list[bytes] = []
    raw: list[bytes] = []
    index = 0
    while index < len(body):
        command = body[index]
        if command == ZERO_LINE:
            lines.append(bytes(line_bytes))
            raw.append(body[index : index + 1])
            index += 1
            continue
        if command != RASTER_LINE or index + 3 > len(body) or body[index + 1] != 0:
            raise DecodeError(f"unexpected byte {command:#04x} at offset {index}")
        length = body[index + 2]
        data = body[index + 3 : index + 3 + length]
        if len(data) != length:
            raise DecodeError("truncated g command")
        line = packbits_decode(data)
        if len(line) != line_bytes:
            raise DecodeError(f"a line expands to {len(line)} bytes, not {line_bytes}")
        lines.append(line)
        raw.append(body[index : index + 3 + length])
        index += 3 + length
    return lines, raw
