# Python API

Prent 0.2.0 requires standard CPython 3.11 or newer. Install `prent[image]` to
prepare image files, encoded bytes or Pillow images. USB, catalogs and
discovery are part of the base package. See the [quick start](../../README.md).

- `Printer(model=..., media=..., connection=..., driver=...)` resolves the
  configuration offline. The driver is optional when the model is unique.
  `Printer.from_discovered(device, media=...)` requires an identified device
  with a usable endpoint.
- `prepare(image, options)` and `prepare_pages(images, options)` return a
  `PreparedJob` with bytes in `payload`, exclusive offsets in `page_ends`, and
  effective `options`. `print(image, options)`, `print_pages(images, options)`
  and `submit(job)` return a `PrintResult`. `print(job)` also submits a
  prepared job.
- `PrintOptions` accepts copies, `CutMode` and cut interval, `Compression`,
  `Resolution`, `FeedMargins` in micrometres, `ColorMode`, threshold and
  `PrintPriority`. Drivers validate supported combinations. Omitted options use
  driver defaults. Speed and darkness settings are available to drivers that
  implement them.
- `models()` and `model(id)` expose `ModelProfile` and `Capabilities`.
  `media(model)` lists `ResolvedMedia`; `media(model, identifier)` resolves a
  stock. Configuration accepts a string, `MediaSpec`, or `CustomMedia` where
  supported by the selected driver.
- `discover()` returns `DiscoveredPrinter` records. For capture of source
  warnings, use `discover_report(DiscoveryOptions(...))`. Open TCP ports and
  advertised print services can appear without an identified model.
- `status()` returns `PrinterStatus` with one of `READY`, `BUSY`, `FAULT`,
  `OFFLINE`, or `UNKNOWN`. It also exposes `PrinterCondition` records with
  `kind`, and `field` and `mask` for unknown bits. See
  [transport requirements](supported-printers-and-media.md#status-and-completion).

`PrintOutcome` has `SENT`, `PRINTED`, `FAILED`, and `UNKNOWN`. A TCP
`SENT` result means the local transport stack accepted all bytes. For
`FAILED` and `UNKNOWN`, inspect `PrintResult.detail`. The SDK never
automatically replays an ambiguous job.

Catch `PrentError` or a specific subclass such as `ConfigurationError`,
`UnsupportedModelError`, `UnsupportedMediaError`,
`UnsupportedCapabilityError`, `ImageValidationError`, `PreparedJobError`,
`TransportError`, `TransportTimeoutError`, `ProtocolError`, or
`StatusUnavailableError`. An ambiguous result can carry
`AmbiguousSubmissionError` with its underlying exception as `__cause__`.

The binding stubs describe the full signatures and enum members.
[Type stubs](../../src/prent/_native.pyi)
