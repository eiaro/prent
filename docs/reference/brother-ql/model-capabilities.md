# Brother QL model capabilities

Query `prent.model(model).capabilities` and `prent.media(model)` for the runtime
catalog. The Rust driver's `media_geometry` gives printable dimensions and head
offset. Nominal stock dimensions and printable dimensions differ. Continuous
length limits and fixed-label padding vary by model and stock.

- All models support 300 × 300 dpi. QL-570, QL-580N, QL-700, and the QL-600 and
  QL-800 families also support monochrome 300 × 600 dpi. Quality priority is
  separate from resolution.
- The QL-800 family encodes black/red `62red` stock at 300 × 300 dpi. Two-color
  mode excludes compression and explicit quality priority.
- PackBits is available for QL-580N, QL-1050, QL-1060N, QL-710W, QL-720NW,
  QL-810W, QL-820NWB, and the QL-1100 family.
- The cutter capabilities vary. QL-500 has a manual cutter, and QL-550 and
  QL-650TD do not implement programmable cutting intervals. Drivers validate
  the requested mode and interval.

See [supported printers and media](../../user/supported-printers-and-media.md)
and the [raster reference](raster-protocol.md) for protocol details.
