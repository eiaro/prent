# Brother QL model capabilities

For accepted model/media pairs, see [Supported printers and media](../../user/supported-printers-and-media.md).
The model and media tables in `prent.drivers.brother_ql_raster` provide the
runtime catalogue. Query `Printer.printable_area` and `Printer.capabilities`
for the selected target.

- Resolution is 300 × 300 dpi for encoded jobs. Quality priority changes the
  device setting while retaining the same raster resolution.
- The selected media determines the printable width and, for fixed-size
  labels, printable length. The encoder aligns those dots in the model's
  full raster row. Nominal roll dimensions and printable dimensions differ.
- The driver pads short continuous labels to 150 dots and validates maximum
  length against the model. Fixed-size labels use their exact printable length.
- The QL-550 and QL-650TD cannot cut at intervals greater than one label.
  The interval field accepts up to 255 labels on models that support it.
- PackBits is available for QL-580N, QL-810W, QL-820NWB,
  QL-1050, QL-1060N, QL-1100, and QL-1110NWB. Use the reported compression capability
  at runtime.
- Two-colour and higher-resolution raster encoding are outside the release.

See [raster commands](raster-protocol.md) for feed, alignment, model-specific
command fields, and source references. The
[geometry investigation](../../archive/brother-ql/model-and-media-investigation.md)
preserves derivations and source comparisons.
