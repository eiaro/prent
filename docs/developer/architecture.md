# Architecture

The Rust crate owns configuration, encoding and submission. `DriverRegistry`
resolves drivers and model profiles. A `PrinterBuilder` validates configuration
offline, and `Printer` coordinates a driver with the selected transport.
`PreparedJob` retains the driver, model, stock, options, payload and boundaries
for compatibility checks before sending bytes.

Drivers implement protocol behavior. Transports open a connection, return
partial binary I/O, and clean up. Discovery providers collect evidence without
sending print jobs. An endpoint alone does not identify a model.

The `prent-python` crate exposes native objects via PyO3. The Python layer
converts Pillow-compatible image inputs to pixels, then delegates the printer
operation to Rust. The native crate has no Python dependency.
