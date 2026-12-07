# Architecture

Prent is a synchronous Python SDK. It prepares a job independently of printer
I/O and submits the encoded payload once through a driver-selected transport.

| Component | Responsibility |
|---|---|
| `prent.core` | Typed configuration, capabilities, media, geometry, print options, results, and exceptions. `Printer` resolves the target through the driver registry and validates the application-facing contract. |
| `prent.imaging` | Printer-independent Pillow validation and monochrome transformations. |
| Driver plugin | Resolves a model and media, validates options, prepares and encodes the job, submits it, and interprets printer responses. |
| `prent.transports` | Connection parsing and lifecycle, reads and writes, partial-write handling, timeouts, and submission accounting. |

The core depends on stable interfaces and imports no manufacturer-specific
implementation. Drivers compose core and transport primitives. Protocol
commands and status decoding stay in the driver. USB interface and endpoint
selection uses standard Printer Class descriptors in the transport.

The registry discovers installed drivers through the `prent.drivers` entry
point group and supports explicit registration for embedded applications and
tests. Installed drivers run as trusted Python code.

## Job flow

1. `Printer` resolves the selected driver, model, and media without I/O.
2. `prepare()` validates options and image geometry and returns a target-bound
   `PreparedJob` with a preview and an immutable byte payload.
3. `print()` checks the target and calls the driver once. The driver manages the
   connection lifecycle and any protocol exchange.
4. The result distinguishes submission state and print outcome. A driver can
   use status evidence to report a known error or confirmed completion.

See [driver development](driver-development.md),
[transport development](transport-development.md), and the
[Brother QL implementation](../reference/brother-ql/README.md).
The [decision archive](../archive/architecture-decisions.md) records the design history.
