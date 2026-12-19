# Supported printers and media

## DYMO Rhino 6000 (experimental)

Select model `Rhino 6000`, driver `dymo_rhino_raster` and catalog media
`9` for continuous 9 mm tape. Only the original USB device `0922:0016`
is supported. Use manual cutting and a single finished image at nominal
180 dpi. Width runs along feed and height is 1–50 dots starting at head
dot 36. The 20/130 blank feed steps and OEM origin 44 come from the OEM
reference. Physical testing supports the corrected origin 36: a 120 × 50
frame at dots 36–85 printed fully with tape-edge clearance, while the OEM
50-dot placement at 44–93 clipped its lower border. A 40-dot frame at
44–83 printed fully. Minor discontinuities at one head position may
indicate a weak thermal element. Cassette variation and mechanical
tolerances remain unqualified.
Only luminance threshold is selectable. `Ready` cannot verify tape width,
mechanical condition or completion. See the [Rhino usage and timing
notes](../../README.md#experimental-dymo-rhino-6000).

## Brother QL

`brother_ql_raster` supports 18 documented models. Query `prent.models()` for
model IDs and `prent.media(model)` for compatible stock. `ResolvedMedia`
exposes nominal dimensions and tracking. The Rust driver's
`media_geometry` reports the printable dimensions and head offset.

| Raster family | Models |
| --- | --- |
| V6 | QL-500, QL-550, QL-560, QL-570, QL-580N, QL-650TD, QL-700, QL-1050, QL-1060N |
| QL-600 | QL-600, QL-710W, QL-720NW |
| QL-800 | QL-800, QL-810W, QL-820NWB |
| QL-1100 | QL-1100, QL-1110NWB, QL-1115NWB |

The default resolution is 300 × 300 dpi. Monochrome 300 × 600 dpi is available
on QL-570, QL-580N, QL-700, and the QL-600 and QL-800 families. The higher
resolution applies along the feed axis. Black/red encoding at 300 × 300 dpi
uses `62red` (DK-22251) on the QL-800 family. Two-color jobs cannot request
PackBits compression or an explicit quality priority. Bidirectional USB
preflight compares media type and dimensions. Status does not distinguish
DK-22251 from regular 62 mm stock.

## Status and completion

Bidirectional USB queries status before printing and requires a ready printer
and matching media. During printing, it reads each page's documented completion
and return-to-receiving sequence. A short observation window allows late printer
faults to be reported before returning `PRINTED`. The protocol implementation
covers all 18 models. Historical physical completion observations are for
selected QL-700 configurations. [Hardware evidence](../reference/hardware-verification.md)

Raw TCP and Linux device-file submissions report `SENT` after transmission
through the selected transport. A TCP `SENT` result means acceptance by the
local socket stack. An explicit TCP status query requires a raw endpoint that
responds to Brother commands. An explicit device-file query requires a readable
usblp interface. Write-only links cannot provide status or completion evidence.

See [connection and platform requirements](../../README.md#transport-requirements)
and the [Brother model capabilities](../reference/brother-ql/model-capabilities.md).
