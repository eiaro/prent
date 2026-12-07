"""PackBits (TIFF) compression of Brother QL raster lines, compression mode 2 (issue #33).

The encoding follows Brother's description, the same in the four raster references, as
summarised in ``docs/reference/brother-ql/raster-protocol.md`` §4.1 (V6 p.22-23; QL600 p.36-37;
QL800 p.37-38; QL1100 p.38-39):

- the data is a sequence of runs, each led by a signed count byte;
- *N* identical bytes are the count byte ``-(N - 1)`` (two's complement) and the byte once;
- *N* bytes sent as they are (a literal run) are the count byte ``N - 1`` and the *N* bytes;
- a line whose compressed form would be longer than the head width is sent as literal data;
- trailing zero bytes are encoded too: a compressed line always expands to the full head width.

A count byte holds runs of 1 to 128 bytes. ``80h`` (-128) is not defined by the references and
is never emitted (BR-Q08).

Encoding choices of Prent's own [D], which change only the compressed bytes, never the decoded
line (the issue accepts output that differs from the OEM driver's bytes):

- a run of three or more identical bytes is a repeat run; shorter runs stay in literal runs,
  where a repeat would save nothing;
- runs are split at 128 bytes, the longest a count byte holds;
- the literal fallback is the line in literal runs of at most 128 bytes: one run of 91 bytes
  for a 90-byte line, as the references describe; two runs of 164 bytes for a 162-byte line,
  because a single count byte cannot hold a literal run of 162 bytes (BR-C27).

Blank lines are not handled here: the job encoder sends them as ``Z`` (raster-protocol.md §1.2).

Every function is pure and deterministic and returns immutable ``bytes``. Nothing here knows a
model, a job or a transport, or is verified on hardware (BR-HW11).
"""

from __future__ import annotations

from prent.core.exceptions import ConfigurationError

__all__ = ["MAX_RUN", "compress_raster_line", "packbits_encode", "packbits_literal"]

MAX_RUN = 128
"""The longest run one count byte holds, repeat or literal (raster-protocol.md §4.1)."""

_MIN_REPEAT = 3
"""The shortest run Prent encodes as a repeat run [D]."""


def packbits_encode(data: bytes) -> bytes:
    """*data* in PackBits runs: repeat runs for three or more identical bytes, literal runs
    otherwise, each at most :data:`MAX_RUN` bytes. Empty *data* gives empty bytes.

    Raises:
        ConfigurationError: if *data* is not ``bytes``.
    """
    _require_bytes(data)
    out = bytearray()
    literal_start = 0
    index = 0
    size = len(data)
    while index < size:
        value = data[index]
        end = index + 1
        while end < size and end - index < MAX_RUN and data[end] == value:
            end += 1
        if end - index >= _MIN_REPEAT:
            _literal(out, data, literal_start, index)
            out.append(257 - (end - index))  # -(N - 1) as an unsigned byte; N <= 128: >= 81h
            out.append(value)
            literal_start = end
        index = end
    _literal(out, data, literal_start, size)
    return bytes(out)


def packbits_literal(data: bytes) -> bytes:
    """*data* as literal runs only, each at most :data:`MAX_RUN` bytes.

    Raises:
        ConfigurationError: if *data* is not ``bytes``.
    """
    _require_bytes(data)
    out = bytearray()
    _literal(out, data, 0, len(data))
    return bytes(out)


def compress_raster_line(line: bytes) -> bytes:
    """The compressed data of one full-head raster line, for ``g 00 n``.

    :func:`packbits_encode` where its result is no longer than *line*; otherwise the literal
    fallback (:func:`packbits_literal`), as the references prescribe for a line that would grow
    (raster-protocol.md §4.1). The result decodes to exactly *line*.

    Raises:
        ConfigurationError: if *line* is not non-empty ``bytes``.
    """
    _require_bytes(line)
    if not line:
        raise ConfigurationError("a raster line has at least one data byte")
    encoded = packbits_encode(line)
    if len(encoded) > len(line):
        return packbits_literal(line)
    return encoded


def _literal(out: bytearray, data: bytes, start: int, stop: int) -> None:
    """Append ``data[start:stop]`` as literal runs of at most :data:`MAX_RUN` bytes."""
    while start < stop:
        chunk = data[start : min(stop, start + MAX_RUN)]
        out.append(len(chunk) - 1)
        out += chunk
        start += len(chunk)


def _require_bytes(data: object) -> None:
    if type(data) is not bytes:
        raise ConfigurationError(f"raster data must be bytes, got {type(data).__name__}")
