# Brother QL raster implementation

Prent registers the Brother QL raster driver as `brother_ql_raster`. It validates the
model and media, prepares monochrome or supported black/red content, encodes the job, and submits
it through TCP, USB, or a Linux printer device file.

- [Raster protocol](raster-protocol.md) describes job framing, commands, and model-specific encoding.
- [Status and transports](status-and-transports.md) describes packet decoding and completion evidence.
- [Model capabilities](model-capabilities.md) describes geometry and option constraints.
- [Open questions](open-questions.md) indexes limitations and deferred investigations.
- [Protocol sources](../protocol-references.md) and [provenance](../../provenance.md) identify the evidence and its scope. The [research index](../../archive/brother-ql/protocol-research-index.md#evidence-classes) defines the historical evidence tags.

For accepted identifiers and supported configurations, see
[Supported printers and media](../../user/supported-printers-and-media.md).
