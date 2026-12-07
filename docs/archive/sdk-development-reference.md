# Public API: core SDK

> **Archived historical record.** This snapshot preserves the development record.
> See the [documentation index](../README.md) for current behavior.

Status: **implemented, tested in simulation (unit tests with fake drivers only)**. The domain
model is from issue [#7](https://github.com/eiaro/prent/issues/7); the driver contract, the
driver registry and the `Printer` facade are from issue
[#9](https://github.com/eiaro/prent/issues/9). The transport contract, connection parsing and
the mock transport are from issue [#11](https://github.com/eiaro/prent/issues/11). These are the
protocol-independent types a driver, a transport and an application share. The Brother QL
model and media catalogue is from issue [#19](https://github.com/eiaro/prent/issues/19), and
monochrome image preparation with Brother geometry validation from issue
[#21](https://github.com/eiaro/prent/issues/21), and the uncompressed Brother QL raster encoder
with orientation diagnostics from issue [#23](https://github.com/eiaro/prent/issues/23). The
`brother_ql_raster` driver, which makes them printable through `Printer`, is from issue
[#41](https://github.com/eiaro/prent/issues/41) ([Brother QL raster driver](#brother-ql-raster-driver)).
It is tested in simulation; on hardware only the 62 mm QL-820NWB orientation labels have been
printed. The API is pre-1.0 and may change; changes are recorded in
[CHANGELOG.md](../../CHANGELOG.md).

Every name below is importable from `prent`, except those in [Transports](#transports), which
are imported from `prent.transports` and `prent.transports.mock`, those in
[Brother QL raster catalogue](#brother-ql-raster-catalogue), which are imported from
`prent.drivers.brother_ql_raster`, those in [Image preparation](#image-preparation), which
are imported from `prent.imaging` and `prent.drivers.brother_ql_raster`, and those in
[Brother QL raster encoding](#brother-ql-raster-encoding), which are imported from
`prent.drivers.brother_ql_raster` and its `commands`, `raster` and `diagnostics` modules, and
those in [Brother QL raster driver](#brother-ql-raster-driver), which are imported from
`prent.drivers.brother_ql_raster`. The core is in `prent.core`, which imports only the standard
library ([architecture.md](architecture-decisions.md)).

```python
from prent import (
    CompressionMode,
    CutMode,
    PrintOptions,
    PrinterConfig,
    Resolution,
    Rounding,
    Support,
    Threshold,
    resolve_compression,
)

config = PrinterConfig(
    driver="brother_ql_raster",
    model="QL-820NWB",
    media="62",
    connection="tcp://192.168.1.100:9100",
)
options = PrintOptions(
    copies=2,
    cut=CutMode.EACH_LABEL,
    compression=CompressionMode.PREFERRED,
    threshold=Threshold.from_luminance(180),  # tau = 180/255
)
Resolution(300, 300).width_mm_to_dots(25.4, rounding=Rounding.FLOOR)  # 300
resolve_compression(CompressionMode.PREFERRED, Support.UNKNOWN)  # False: uncompressed
```

The `brother_ql_raster` driver accepts these values; see
[Brother QL raster driver](#brother-ql-raster-driver) for printing with it.

With any driver installed or registered, the facade looks like this:

```python
from prent import Printer, PrintOptions, list_media, list_models

list_models("example_raster")  # supported models, driver order; no hardware
list_media("example_raster", "EX-1")  # media usable on EX-1; no hardware

printer = Printer(  # validates driver, model and media; no hardware
    driver="example_raster",
    model="EX-1",
    media="50x30",
    connection="tcp://192.0.2.10:9100",
)
printer.printable_area  # PrintableArea in dots
job = printer.prepare(image, PrintOptions(copies=2))  # no hardware; job.image for previews
result = printer.print(job)  # transmits once; returns a PrintResult
if result.may_have_printed:
    ...  # never retry automatically
```

`example_raster`, `EX-1` and `image` stand for a third-party driver, one of its models and an
image in the form that driver accepts.

## Conventions

- **Immutable.** All domain objects are frozen dataclasses. They are validated when they are
  constructed, and an invalid value raises a `PrentError` subclass. Nothing is corrected or
  normalised silently.
- **Identifiers are exact.** Model, media and condition identifiers are kept exactly as given
  and compared case-sensitively. Leading, trailing or embedded whitespace is rejected.
- **Axes.** *Horizontal* is across the print head (the label's width). *Vertical* is along the
  feed (the label's length).
- **Units.** Physical dimensions are in millimetres, stored as exact `Fraction`s. Raster
  dimensions are integer dots. Prent has no global DPI.
- **Floats.** Where a `float` is accepted for an exact quantity (millimetres, `Threshold.from_float`),
  it is read by its shortest decimal representation: `25.4` is exactly 127/5, not the nearest
  binary value.
- **`bool` is not an integer** anywhere a count, a dimension or a resolution is expected.

## Capabilities

| Name | Kind | Purpose |
|---|---|---|
| `Support` | enum | `SUPPORTED`, `UNSUPPORTED`, `UNKNOWN`. `is_supported` is true only for `SUPPORTED` |
| `ModelCapabilities` | frozen, keyword-only | `resolution`, `max_print_width_dots`, `min_length_dots`, `max_length_dots`; three-state `continuous_media`, `die_cut_media`, `automatic_cutting`, `two_color`, `compression`, `quality_priority` (added in #39), `status_reporting` |
| `ModelProfile` | frozen | `identifier` and `capabilities` of a model a driver offers |
| `require_supported(support, *, capability)` | function | Raises `UnsupportedCapabilityError` for `UNSUPPORTED` and for `UNKNOWN` |

Each three-state capability defaults to `UNKNOWN`, so a driver that does not state a
capability never makes it look supported. The length limits are for continuous media along the
feed, in dots at the model's resolution. `min_length_dots` must not exceed `max_length_dots`.
Capabilities are added only when a real driver needs them (AGENTS.md §9). Gap and black-mark
sensing, partial cutting, native copies and supported transports are not modelled yet.
`quality_priority` says whether the printer can be asked to favour print quality over speed; it
is independent of resolution (issue #39).

## Geometry

| Name | Kind | Purpose |
|---|---|---|
| `Resolution(horizontal_dpi, vertical_dpi)` | frozen | Independent positive integer DPI per axis. `width_mm_to_dots`, `length_mm_to_dots`, `width_dots_to_mm`, `length_dots_to_mm` |
| `Rounding` | enum | `FLOOR`, `CEILING`, `HALF_UP` (nearest; exact halves round up) |
| `mm_to_dots(mm, dpi, *, rounding)` | function | `mm × dpi / 25.4`, computed exactly, then rounded by the rule you pass |
| `dots_to_mm(dots, dpi)` | function | `dots × 25.4 / dpi` as a `float`, not rounded. Display rounding is up to the caller |
| `PrintableArea(width_dots, length_dots=None)` | frozen | Raster area a model can print on a media. `length_dots` is `None` for continuous media |
| `MM_PER_INCH` | constant | `Fraction(254, 10)` |

The rounding rule is always an explicit argument. Drivers should use documented dot values
for printable areas instead of recomputing them from millimetres (TC-MD-05).

## Media

| Name | Kind | Purpose |
|---|---|---|
| `MediaForm` | enum | `CONTINUOUS`, `DIE_CUT`, `ROUND`. `has_fixed_length` is true for the last two |
| `Color` | enum | `BLACK`, `RED` |
| `Media` | frozen, keyword-only | `identifier`, `form`, `width_mm`, `length_mm`, `colors` (default `(BLACK,)`). `is_continuous`, `is_multicolor` |
| `require_media_compatible(*, model, media, support)` | function | Applies the model/media compatibility rule below |

`length_mm` is required for die-cut and round media and must be absent for continuous media.
A round media has equal width and length (its diameter). `colors` is a non-empty tuple with no
duplicates.

`Media` is the physical stock only. Printable raster dimensions depend on the model as well,
so drivers give them per model and media as a `PrintableArea`.

### Model/media compatibility (BR-Q05 decision)

Maintainer decision, 2026-12-05 (issue #7):

| Disposition of the combination | Result |
|---|---|
| `Support.SUPPORTED` | accepted |
| `Support.UNSUPPORTED` | rejected: `IncompatibleMediaError`, `support = UNSUPPORTED` |
| `Support.UNKNOWN` | rejected by default: `IncompatibleMediaError`, `support = UNKNOWN` |

There is no override. A future *explicit* override for unknown combinations may be added. It
must never bypass known physical constraints or missing critical protocol parameters. An
identifier the driver does not know at all is a different case. The driver raises
`UnknownModelError` or `UnknownMediaError` before it applies this rule (TC-ID-05, TC-ID-08).

## Print options

| Name | Kind | Purpose |
|---|---|---|
| `PrintOptions` | frozen, keyword-only | `copies` (≥ 1, default 1), `cut` (default `CutMode.NONE`), `compression` (default `PREFERRED`), `threshold` (default τ = 1/2), `priority` (default `PrintPriority.SPEED`; #41), `cut_interval` (≥ 1, only and required with `CutMode.INTERVAL`; #41), `feed_margin_dots` (≥ 0 or `None`, the driver's documented default; #41) |
| `CutMode` | enum | `NONE`; `EACH_LABEL` (cut after every label and every copy); `INTERVAL` (cut after every `cut_interval` labels and after the last; #41); `END_OF_JOB` (cut once, after the last label; #41) |
| `CompressionMode` | enum | `DISABLED`, `PREFERRED`, `REQUIRED` |
| `resolve_compression(mode, support)` | function | Returns whether to compress, or raises |
| `PrintPriority` | enum | `SPEED` (the printer's default), `QUALITY`; a priority, not a resolution (issue #39). `PrintOptions.priority` since #41 |
| `Threshold` | frozen | Normalised luminance threshold τ in [0, 1], held as an exact `Fraction` |

The defaults were approved by the maintainer on 2026-12-05. τ = 1/2 is exactly `Fraction(1, 2)`.
`NONE` is the default cut mode, so the default works on printers without a cutter. Tusj
requests `CutMode.EACH_LABEL` and `Threshold.from_luminance(180)` explicitly. Issue #41 added
`priority`, `cut_interval`, `feed_margin_dots` and the cut modes `INTERVAL` and `END_OF_JOB`,
each with a default that keeps existing calls valid and unchanged, so that every feature of the
Brother encoder is reachable through `PrintOptions` (architecture decision 57). Labels are
counted as printed: every copy is a label. `feed_margin_dots` is a request, not a universal
media property (decision 21): its meaning and accepted values are the driver's, and a driver
rejects a value it cannot honour exactly. Rotation, dithering and colour mode are deferred to
their own implementation issues.

`PrintOptions` validates each value on its own. Drivers check the options against the
model's capabilities and reject what the model cannot do. For example, a cut on a model whose
`automatic_cutting` is not `SUPPORTED` is rejected, not ignored (TC-PJ-03).

**Compression** (D4-CMP, TC-PJ-08):

| Mode | `SUPPORTED` | `UNSUPPORTED` | `UNKNOWN` |
|---|---|---|---|
| `DISABLED` | uncompressed | uncompressed | uncompressed |
| `PREFERRED` | compressed | uncompressed | uncompressed |
| `REQUIRED` | compressed | `UnsupportedCapabilityError` | `UnsupportedCapabilityError` |

A capability whose documentation conflicts is recorded by the driver as `UNKNOWN` (D4-CONF).

**Threshold** (D-Q05, D-Q17, D-T180, TC-IM-04, TC-IM-12). A pixel is black when
*L* / 255 < τ. *L* is the integer greyscale intensity (0 to 255) that Pillow's documented `"L"`
mode conversion produces. `Threshold.is_black(L)` evaluates this in exact integer arithmetic.

| Constructor | τ | Notes |
|---|---|---|
| `Threshold(Fraction(n, d))` | n/d | Must be a `Fraction` in [0, 1] |
| `Threshold.from_luminance(level)` | level/255 | `level` 0 to 255 is the lowest luminance that prints white. **Use this for exact boundaries** |
| `Threshold.from_float(x)` | decimal value of `x` | `0.7` is exactly 7/10 |

`Threshold.from_luminance(180)` (τ = 180/255) prints *L* ≤ 179 black and *L* ≥ 180 white,
which is the Tusj-compatible setting. τ = 0.7 is **not** equivalent: it prints *L* = 179 white.
A float cannot express 180/255 exactly, so `from_float(180 / 255)` is not guaranteed to give the
same boundary.

The threshold is defined and validated here. Image conversion (compositing transparency
against white, converting to `"L"`, applying τ) is in `prent.imaging`; see
[Image preparation](#image-preparation).

## Outcomes and results

| Name | Kind | Purpose |
|---|---|---|
| `PrintOutcome` | enum | `SENT`, `PRINTED`, `FAILED`, `UNKNOWN` (AGENTS.md §11) |
| `SubmissionState` | enum | `NOT_STARTED`, `INTERRUPTED`, `COMPLETED`. `may_have_reached_printer` is false only for `NOT_STARTED` |
| `PrintResult(outcome, submission, error=None)` | frozen | One job's outcome. `may_have_printed` |
| `PrinterCondition(code, description)` | frozen | A printer-reported condition: a stable code defined by the driver, and human-readable text |

`SubmissionState` records how far transmission got:

- `NOT_STARTED`: nothing was transmitted, so the job did not print.
- `INTERRUPTED`: transmission may have begun but was not confirmed complete.
- `COMPLETED`: every byte was transmitted.

`PrintResult` enforces these rules. A violation, or a value of the wrong type, raises
`InvalidPrintResultError`:

| Outcome | Allowed submission | Error |
|---|---|---|
| `SENT` | `COMPLETED` | none |
| `PRINTED` | `COMPLETED` | none |
| `FAILED` | any | required |
| `UNKNOWN` | `INTERRUPTED`, `COMPLETED` | optional |

When an error is given, its `submission` must equal the result's. Neither `SENT` nor a
completed transmission is evidence of physical printing (D4-PRT, MG-05). `FAILED` after data
was transmitted may still mean that some labels were printed.

`InvalidPrintResultError` derives from both `PrentError` and `ValueError`. It signals a
programming error in the code that builds the result, normally a driver. It is not an
operational printer failure.

When the facade raises and when it returns a `PrintResult` is described under
[Execution](#execution).

**Stored errors are shared objects** (decision 30, a [known limitation](#known-limitations)).
`PrintResult` is frozen, but `error` is an ordinary exception object: the freeze is shallow. Do
not change its attributes. It keeps its traceback alive as long as the result exists, and
raising it again updates its traceback. Two results compare equal only if they hold the same
error object.

## Configuration

`PrinterConfig(*, driver, model, media, connection)` is frozen and keyword-only. It checks only
the form of each value:

- `driver` must match `[a-z][a-z0-9_]*`.
- The other values must be non-empty strings without whitespace.

It keeps every value verbatim (TC-CN-04). The driver decides whether the model and media exist
and whether they are compatible; `Printer` asks it when it is constructed. The connection string
is passed to the driver unchanged. The driver parses it with
[`parse_connection`](#connection-identifiers) when it needs a connection, so a malformed string is
reported by the first hardware operation, before anything is sent (decision 40).

## Printer facade

`Printer(*, driver, model, media, connection, registry=None)` and
`Printer.from_config(config, *, registry=None)`.

Construction selects the driver from the registry (importing its plugin if needed) and asks it
to resolve the model and media. It **never connects to the printer**. Errors are raised at once:
`ConfigurationError` for an invalid form, the registry errors below, `UnknownModelError`,
`UnsupportedModelError`, `UnknownMediaError` or `IncompatibleMediaError`. A `Printer` holds no
connection and no mutable state, so it can be shared between threads (TC-CN-10).

| Member | Hardware | Purpose |
|---|---|---|
| `config` | no | The validated `PrinterConfig` |
| `target` | no | The `PrintTarget`: driver, model profile, media and printable area |
| `model`, `media`, `capabilities`, `printable_area` | no | Shortcuts into `target` |
| `prepare(image, options=None)` | no | Validate, prepare and encode; returns a `PreparedJob` |
| `print(job)` | yes | Submit a prepared job once; returns a `PrintResult` |
| `print_image(image, options=None)` | yes | `prepare` then `print` |
| `test_connection()` | yes | Check reachability without printing; raises on failure |
| `status()` | yes | Read the printer's status without printing; returns a `PrinterStatus` |
| `status_capabilities()` | no | Effective status support of this model, driver and connection: a `StatusCapabilities` (TC-ST-08, issue #43) |

Module functions for enumeration, none of which touch hardware:

| Function | Returns |
|---|---|
| `list_drivers(*, registry=None)` | Driver identifiers, sorted. Imports no plugin |
| `list_models(driver, *, registry=None)` | The driver's supported `ModelProfile`s, in the driver's order (TC-ID-06) |
| `list_media(driver, model=None, *, registry=None)` | The driver's `Media`, in the driver's order. With `model`, only those the driver accepts for that model; known-but-incompatible media are left out (TC-ID-07) |

`options=None` means `PrintOptions()` defaults. A driver that lists duplicate or wrongly typed
models or media raises `DriverContractError`.

### Preparation

`prepare` does everything that needs no printer: option validation against the model, image
validation, transformation and encoding. Its errors are raised before anything is sent
(TC-ST-05). It returns a `PreparedJob`:

| Field | Meaning |
|---|---|
| `target` | The `PrintTarget` it was prepared for |
| `options` | The `PrintOptions` it was prepared with |
| `geometry` | `JobGeometry(width_dots, length_dots)`: the effective raster size of one label, after padding, at the model's resolution |
| `image` | The prepared image as it will be printed, for previews only (TC-IM-08). Its type is defined by the driver and may be mutable. Always a new object, never the image you passed in |
| `payload` | The complete encoded job, exactly `bytes`. The only input to submission. Opaque to applications |

A prepared job compares by identity. Its fields cannot be reassigned. Its geometry is checked against the
target: not wider than the printable width, not longer than a fixed-length label, and within the
model's minimum and maximum length on continuous media (`ImageValidationError` otherwise).

Ownership rules (TC-IM-10):

- `prepare(job)` with a `PreparedJob` raises `PreparedJobError`: no double preparation.
- `print(job)` takes only a `PreparedJob` and never transforms it again. Anything else raises
  `PreparedJobError`.
- `print(job)` raises `PreparedJobError` if the job's target differs from the printer's:
  another driver, model, model capabilities (including resolution), media or printable area. A
  job prepared by another `Printer` with the same configuration is accepted.
- To print a previewed image, print the job. Passing `job.image` to `print_image` would prepare
  it a second time.

Integrity (decision 32):

- The encoding is fixed at `prepare`. Changing the image you passed in afterwards, or changing
  the preview `job.image`, does not change what `print(job)` transmits: submission uses only
  `payload`, whose content cannot change.
- `print(job)` never prepares or encodes again.
- **Shallow and deep immutability differ.** The job object is shallowly immutable: its fields
  cannot be reassigned. The payload is deeply immutable (`bytes`). The preview image may be a
  mutable object, such as a Pillow image, and can be changed in place; that changes only the
  preview, so a changed preview no longer shows what will be printed.

There is no universal feed or margin option. Feed and margins are resolved by the driver and
reflected in the job's geometry and payload (decision 21). TC-MD-02 is still open.

### Execution

`print` hands the job to the driver **once** and never retransmits (TC-CN-09, MG-06):

| What happened | `print` does |
|---|---|
| Known failure before anything was sent (invalid job, connection refused, ...) | Raises the `PrentError`; `submission` is `NOT_STARTED` |
| All data sent, no completion evidence | Returns `SENT` / `COMPLETED` (TC-ST-01) |
| All data sent and the printer confirmed completion | Returns `PRINTED` / `COMPLETED` (TC-ST-02) |
| Printer reported an error during or after transmission | Returns `FAILED` with the `PrinterError` and its `conditions` (TC-ST-03); partial output is possible. `submission` is `COMPLETED` after transmission, `INTERRUPTED` when the error stopped it (the Brother driver over USB, issue #47) |
| Transmission interrupted, or the outcome could not be read | Returns `UNKNOWN` with the error (TC-ST-04) |
| Driver programming error | Raised. `InvalidPrintResultError` from the driver, a non-`PrintResult` return value, and `PRINTED` for a model without `status_reporting` become `DriverContractError` with `submission` at least `INTERRUPTED`. Other exceptions (`TypeError`, ...) propagate unchanged and do **not** establish that nothing printed |

A failure during the first write counts as `INTERRUPTED` unless the transport can establish that
nothing was transmitted. Always check `result.may_have_printed` (or `error.submission`) before
printing again.

An unexpected programming exception from `print` (anything that is not a `PrentError`, such as
`TypeError`) propagates unchanged. It reports a defect, not an outcome: the driver had already
been asked to transmit the job, so it does **not** establish that no physical printing
occurred. Treat the outcome as unknown and do not retry automatically. Prent itself never
retries. Per-copy outcomes are not reported; a failed multi-copy job may have printed
some labels.

`status()` raises `UnsupportedCapabilityError` before contacting the printer if the model's
`status_reporting` is not `SUPPORTED`; the driver may also raise it when the connection cannot
carry status (TC-ST-08). `PrinterStatus(errors=())` holds the printer's error conditions;
`has_errors` is true when there is at least one.

### Status types (issue #43)

| Name | Kind | Purpose |
|---|---|---|
| `PrinterStatus(errors=(), *, state, media, notices, raw)` | frozen | A status reading. `errors` stays the only positional field; the keyword-only fields default to `UNKNOWN`, `None`, `()` and `b""`, so earlier construction is unchanged |
| `PrinterState` | `StrEnum` | `IDLE` (waiting for data), `PRINTING`, `UNKNOWN` (not reported or not recognised). Independent of `errors` |
| `ReportedMedia(*, form, width_mm, length_mm)` | frozen | The loaded media as the printer reports it: `MediaForm` or `None` if not recognised, whole millimetres, `0` where none is reported. Not mapped to media identifiers |
| `PrinterCondition(code, description)` | frozen | One error or notice: a stable machine-readable `code` and a human-readable `description` |
| `StatusCapabilities(*, query, job_errors, completion, description)` | frozen | Effective support, three-state, each `UNKNOWN` by default |

**Model capability versus effective support.** `capabilities.status_reporting` says whether the
printer **model** can report status. `Printer.status_capabilities()` says what Prent can do with
this model, driver **and connection**: `query` (`status()` works), `job_errors` (a job can be
`FAILED` on the printer's evidence) and `completion` (a job can be `PRINTED`). Each is
`SUPPORTED` only where all three establish it. It does not contact the printer. A driver states
it through the optional member `status_capabilities(target, connection)`; for a driver without
it every value is `UNKNOWN` (or `UNSUPPORTED` when the model's `status_reporting` is), and a
driver claiming support its model lacks raises `DriverContractError`. Driver contract version 1
is unchanged.

```python
from prent import Printer, PrintOutcome, PrinterError

printer = Printer(
    driver="brother_ql_raster", model="QL-700", media="62", connection="usb://0x04f9:0x2042"
)
effective = printer.status_capabilities()  # no I/O
status = printer.status()  # ESC i S over USB
if status.has_errors:
    print([error.code for error in status.errors])  # e.g. ["no_media"]
try:
    result = printer.print_image(image)
except PrinterError as error:  # a problem before the job: nothing was sent
    print([condition.code for condition in error.conditions])
else:
    if result.outcome is PrintOutcome.FAILED:  # the printer reported an error after the job
        print(result.error)
```

## Driver contract

`Driver` is a structural `typing.Protocol`; a driver need not inherit from it. The full contract
and the rules for driver authors are in [driver-development.md](../developer/driver-development.md).

| Name | Kind | Purpose |
|---|---|---|
| `Driver` | protocol | `identifier`, `contract_version`, `models()`, `media()`, `resolve()`, `prepare()`, `submit()`, `test_connection()`, `query_status()` |
| `DRIVER_CONTRACT_VERSION` | constant | `1`. A driver must declare exactly this version before v1.0.0 |
| `PrintTarget(driver, model, media, printable_area)` | frozen | A validated driver, model and media combination. Equal by value |
| `JobGeometry(width_dots, length_dots)` | frozen | Effective raster size of one label |
| `PreparedJob(*, target, options, geometry, image, payload)` | frozen, identity equality | A prepared, encoded job. `payload` must be exactly `bytes` |
| `PrinterStatus(errors=(), *, state, media, notices, raw)` | frozen | Result of a status query |
| `StatusCapabilities` | frozen | Returned by the optional driver member `status_capabilities(target, connection)` |

A driver identifier names a command-language implementation, not a manufacturer: a model may
appear in several drivers, and a driver may serve several manufacturers' models (decision 31).
The Brother QL raster driver will be `brother_ql_raster`. It is not implemented yet.

## Driver registry

| Name | Kind | Purpose |
|---|---|---|
| `DriverRegistry(entry_points=())` | class | Explicit registrations plus the given entry points. Empty by default |
| `DriverRegistry.from_installed()` | classmethod | A registry of the installed `prent.drivers` entry points |
| `register(driver)` | method | Register a driver object; checks the contract and rejects duplicates |
| `identifiers()` | method | Sorted identifiers. Imports no plugin |
| `get(identifier)` | method | The driver, imported on first use and then cached |
| `default_registry()` | function | The process-wide registry of installed plugins, created on first use. `Printer` and the `list_*` functions use it when no registry is passed |
| `ENTRY_POINT_GROUP` | constant | `"prent.drivers"` |

| Problem | Error |
|---|---|
| Nothing provides the identifier | `DriverNotFoundError` (`.available` lists what exists) |
| Several sources provide it | `DuplicateDriverError` (`.sources`) |
| Importing the plugin or calling its factory failed | `DriverLoadError`, original exception as `__cause__` |
| The plugin does not satisfy the contract (members, version, identifier) | `IncompatibleDriverError` |

Plugins are imported only when their identifier is requested. Failed loads are not cached.
Registration in `default_registry()` affects the whole process; tests should use their own
`DriverRegistry`. Prent never installs or downloads drivers and never scans the filesystem.

## Transports

Imported from `prent.transports`; the mock from `prent.transports.mock`. `prent.transports`
imports only the standard library and `prent.core`. The full contract and its rules are in
[transport-development.md](../developer/transport-development.md). The concrete transports are TCP
([issue #13](https://github.com/eiaro/prent/issues/13)), the Linux device file
([issue #15](https://github.com/eiaro/prent/issues/15)) and USB
([issue #17](https://github.com/eiaro/prent/issues/17)). The USB transport needs the optional
PyUSB package (`pip install "prent[usb]"`), which is imported only when a USB transport is
constructed.

| Name | Kind | Purpose |
|---|---|---|
| `Transport` | protocol | `capabilities`, `open()`, `write(data) -> int`, `close()`, context manager. Single use. `capabilities` is constant, except that `reading` may change once from `UNKNOWN` when `open()` succeeds (decision 43) |
| `ReadableTransport` | protocol | `Transport` plus `read(max_bytes) -> bytes` |
| `PollableTransport` | protocol | Optional: `ReadableTransport` plus `poll(max_bytes, timeout) -> bytes`, which waits at most `timeout` seconds and returns `b""` when nothing arrived (decision 59). Implemented by `UsbTransport` and `MockTransport` |
| `TransportCapabilities(*, reading, timeouts)` | frozen | Three-state `Support`, each `UNKNOWN` by default. `reading` is transport-level byte reception, not printer status support |
| `TransportTimeouts(*, connect=5.0, write=10.0, read=5.0)` | frozen | Per-operation limits in seconds; finite and positive |
| `DEFAULT_CONNECT_TIMEOUT`, `DEFAULT_WRITE_TIMEOUT`, `DEFAULT_READ_TIMEOUT` | constants | 5.0, 10.0, 5.0 |
| `TransportFactory` | protocol | `(address, timeouts) -> Transport`, without I/O; injected into drivers |
| `require_readable(transport)` | function | The transport as `ReadableTransport`, or `UnsupportedCapabilityError` |
| `Transmission(transport, payload)` | class | Sends one job's payload once and keeps its `SubmissionState`: `send`, `read`, `poll` and `can_poll` (decision 59), `classify`, `state` |
| `parse_connection(identifier)` | function | A typed address, without I/O, or `ConfigurationError` |
| `TcpAddress`, `UsbAddress`, `DeviceFileAddress` | frozen | Parsed addresses; built from the identifier alone, which they keep verbatim |
| `ConnectionAddress` | type alias | The union of the three |
| `ConnectionScheme` | enum | `TCP`, `USB`, `FILE` |
| `DEFAULT_TCP_PORT` | constant | 9100, a compatibility default (D4-9100) |
| `TcpTransport(address, timeouts=None)` | class | Raw TCP `ReadableTransport` for a `TcpAddress`; see [TCP transport](../developer/transport-development.md#tcp-transport) |
| `tcp_transport_factory(address, timeouts)` | function | `TransportFactory` for `tcp://` addresses; other schemes raise `ConfigurationError` |
| `DeviceFileTransport(address, timeouts=None)` | class | Write-only Linux `Transport` for a `DeviceFileAddress`; `ConfigurationError` on other operating systems; see [device-file transport](../developer/transport-development.md#device-file-transport) |
| `device_file_transport_factory(address, timeouts)` | function | `TransportFactory` for `file://` addresses; other schemes, and other operating systems, raise `ConfigurationError` |
| `UsbTransport(address, timeouts=None)` | class | USB `PollableTransport` for a `UsbAddress` over PyUSB; `ConfigurationError` without PyUSB; `reading` is `UNKNOWN` until `open()` succeeds; see [USB transport](../developer/transport-development.md#usb-transport) |
| `usb_transport_factory(address, timeouts)` | function | `TransportFactory` for `usb://` addresses; other schemes, and a missing PyUSB, raise `ConfigurationError` |
| `default_transport_factory(address, timeouts)` | function | `TransportFactory` that selects the TCP, USB or device-file factory from the address's scheme, without I/O (#41); the Brother driver's default |
| `MAX_TRANSFER_SIZE` | constant | `prent.transports.usb`: 16384, the most bytes one USB `write()` or `read()` transfers |
| `MockTransport`, `MockFailure`, `MockTransportFactory`, `TransportRequest` | classes | `prent.transports.mock`: scriptable in-memory transport for tests |

### Connection identifiers

| Identifier | Parsed as |
|---|---|
| `tcp://HOST` | `TcpAddress`: `host`, `port` = 9100 |
| `tcp://HOST:PORT` | `TcpAddress`: `host`, `port` (1–65535) |
| `usb://0xVVVV:0xPPPP` | `UsbAddress`: `vendor_id`, `product_id`, `serial = None` |
| `usb://0xVVVV:0xPPPP/SERIAL` | `UsbAddress` with `serial` |
| `file:///dev/usb/lpN` | `DeviceFileAddress`: `path` (`PurePosixPath`) |

`HOST` is an IPv4 address or an RFC 1123 host name; it is not resolved. Every parsed address
keeps the original string as `identifier` and compares by it. `tcp://HOST:` (empty port) means
port 9100, as in Tusj. The exact rules, and the three lenient Tusj forms that Prent rejects
(approved exceptions to TC-CN-04), are in
[transport-development.md](../developer/transport-development.md#connection-identifiers).

```python
from prent.transports import parse_connection

address = parse_connection("tcp://192.0.2.10")
address.host, address.port  # ("192.0.2.10", 9100); no DNS, no network
address.identifier  # "tcp://192.0.2.10", unchanged
```

### Timeouts

Each limit bounds one call: `connect` one `open()`, `write` how long one `write()` may wait
without accepting a byte, `read` how long one `read()` waits for its first byte. There is no
whole-job deadline. The defaults are provisional, general-purpose values: not printer
specifications and not verified on hardware. Drivers receive timeouts with their transport factory at construction; `Printer`
has no timeout argument (decision 37).

### Submission certainty

A transport's errors describe its connection; a `Transmission` gives the job's state:

| Job state | Meaning |
|---|---|
| `NOT_STARTED` | Failure before any job data could have been transmitted |
| `INTERRUPTED` | None, some or all of the job may have been transmitted |
| `COMPLETED` | All job data was transmitted; not evidence of printing |

A failed transmission is never resumed, a partial write is continued only with the bytes not
accepted, and a read failure keeps the job's state. Nothing reconnects.

## Brother QL raster driver

Status: **implemented, tested in simulation; not verified on hardware** beyond the 62 mm
QL-820NWB orientation labels (issue [#41](https://github.com/eiaro/prent/issues/41),
architecture decision 57). `BrotherQLRasterDriver` is registered under the `prent.drivers`
entry point `brother_ql_raster` and used through `Printer`. It composes the catalogue, image
preparation, the raster encoder and the transports; it adds no protocol logic of its own.
Install `prent[image]` to prepare jobs, and `prent[usb]` for `usb://` connections.

```python
from PIL import Image

from prent import CutMode, Printer, PrintOptions, PrintOutcome, Threshold, list_media, list_models

list_models("brother_ql_raster")  # the 12 models, inventory order; no hardware
list_media("brother_ql_raster", "QL-700")  # the 17 media QL-700 can use

printer = Printer(  # validates driver, model and media; no hardware
    driver="brother_ql_raster",
    model="QL-820NWB",
    media="62",
    connection="tcp://192.168.1.100:9100",  # or usb://0x04f9:0x209d[/SERIAL], file:///dev/usb/lp0
)
width = printer.printable_area.width_dots  # 696 dots across 62 mm tape
image = Image.new("RGB", (width, 300), "white")  # already in feed orientation

options = PrintOptions(
    copies=2,
    cut=CutMode.EACH_LABEL,
    threshold=Threshold.from_luminance(180),  # Tusj-compatible (D-T180)
)
job = printer.prepare(image, options)  # validated and encoded; nothing is sent
job.image  # the prepared mode "1" label, for previews
result = printer.print(job)  # transmitted once
result.outcome  # PrintOutcome.SENT: transmitted, not confirmed printed
if result.may_have_printed and result.outcome is not PrintOutcome.SENT:
    ...  # UNKNOWN: never retry automatically
```

**Models** (12, in this order): `QL-550`, `QL-570`, `QL-580N`, `QL-650TD`, `QL-700`, `QL-800`,
`QL-810W`, `QL-820NWB`, `QL-1050`, `QL-1060N`, `QL-1100`, `QL-1110NWB`. All are 300 × 300 dpi,
black only.

**Media** (25): `12`, `29`, `38`, `50`, `54`, `62`, `102`, `103` (continuous); `17x54`, `17x87`,
`23x23`, `29x42`, `29x90`, `39x48`, `52x29`, `54x29`, `60x86`, `62x29`, `62x100`, `102x51`,
`102x152`, `103x164` (die-cut); `d12`, `d24`, `d58` (round). **233** model/media combinations
are supported: 17 on each of QL-550, QL-570, QL-580N, QL-650TD and QL-700; 20 on each of QL-800,
QL-810W, QL-820NWB, QL-1050 and QL-1060N; 24 on QL-1100 and QL-1110NWB. Every other combination
is rejected at `Printer` construction (D7-Q05): `IncompatibleMediaError` with `support`
`UNSUPPORTED` where Brother excludes it, `UNKNOWN` otherwise. The seven other inventory models
raise `UnsupportedModelError`; identifiers outside the inventory raise `UnknownModelError` or
`UnknownMediaError`.

**Images.** `prepare` takes one Pillow image, or a non-empty list or tuple of them for a job of
several labels. Each must have the printable width and, on die-cut and round media, the
printable length; continuous labels longer than the model maximum are rejected and shorter ones
centred in white padding up to the minimum ([Brother QL preparation](#brother-ql-preparation-prentdriversbrother_ql_raster)).
The preview `job.image` has the same shape as the input: one mode `"1"` image, or a tuple. A
job's `geometry` is that of its longest label.

**Options** map onto `RasterJobSettings` with `job_settings(options)`:

| `PrintOptions` | Raster job | Rejected before anything is sent |
|---|---|---|
| `copies` | Consecutive pages of one job, label by label (`AABB`) | — |
| `cut=NONE` | No auto cut, no cut at end | — |
| `cut=EACH_LABEL` | Auto cut after every label, and at the end | — (every model has auto cut) |
| `cut=INTERVAL`, `cut_interval=n` | Auto cut every *n* labels (`ESC i A n`), and at the end | *n* > 255 (`InvalidPrintOptionsError`); *n* > 1 on QL-550 and QL-650TD, which have no `ESC i A` (`UnsupportedCapabilityError`) |
| `cut=END_OF_JOB` | Cut at the end only (`ESC i K`) | On QL-550, which has no `ESC i K` (`UnsupportedCapabilityError`) |
| `feed_margin_dots` | `ESC i d`; `None`: 35 dots on continuous tape, 0 on die-cut and round labels (D4-FEED) | Continuous: outside 35 to 1500; labels: anything but 0 (`InvalidPrintOptionsError`); never clamped |
| `compression` | `PREFERRED` (default): TIFF on QL-580N, QL-810W, QL-820NWB, QL-1050, QL-1060N, QL-1100 and QL-1110NWB, uncompressed elsewhere; `DISABLED`: uncompressed | `REQUIRED` on the other five models (`UnsupportedCapabilityError`) |
| `priority` | `QUALITY` sets `ESC i z` n1 bit 6 on every page; `SPEED` (default) leaves it clear | — (all 12 models support it) |
| `threshold` | The monochrome threshold of preparation | — |

Every job also uses the catalogued raster orientation (`H-RLM`, D27-ORI) and sets the
`printer recovery` flag, `PRINTER_RECOVERY = True` (P23-REC, provisional, BR-C11).

**Transports and outcomes.** The driver parses the connection and opens one transport per
operation through `default_transport_factory` (or an injected factory):

| Connection | Transport | Reading (transport) | Status read by the driver (issue #43) | Outcome when every byte is sent |
|---|---|---|---|---|
| `tcp://host[:port]` | `TcpTransport` | `SUPPORTED` | No: no documented channel (BR-HW08). Effective support `UNKNOWN` | `SENT` |
| `usb://0xVVVV:0xPPPP[/SERIAL]` | `UsbTransport` (`prent[usb]`) | `UNKNOWN` until opened | Yes, when the opened interface is bidirectional. `query` and `job_errors` `SUPPORTED`, `completion` `UNKNOWN` | `SENT`; `FAILED` on a reported printer error; `UNKNOWN` if the status channel fails |
| `file:///dev/usb/lpN` | `DeviceFileTransport` (Linux) | `UNSUPPORTED` | No (D4-DEV). Effective support `UNSUPPORTED` | `SENT` |

| Failure | Result |
|---|---|
| Invalid connection string, missing PyUSB, device file outside Linux | `ConfigurationError` raised, `NOT_STARTED` |
| Connection refused, or a write confirmed to have transferred nothing | `TransportError` raised, `NOT_STARTED`: the job did not print |
| A write failed after part of the job, or without establishing zero transfer | `PrintResult(UNKNOWN, INTERRUPTED, error)` |
| Everything written, then closing failed | `PrintResult(UNKNOWN, COMPLETED, error)` |

A job is transmitted once; the driver never retries, reconnects or resends. `test_connection()`
opens and closes the transport and sends nothing.

**Status over USB (issue #43, architecture decision 58).** `status()` sends `ESC i S` and
decodes the 32-byte reply; packets queued before the reply are discarded. A printer with an
error may answer with an "error occurred" packet instead of a reply (a QL-700 with its cover
open, issue #46): when no reply arrives within the `read` timeout, the last such packet is
decoded and returned; a reply, when one arrives, always takes precedence. Such an answer
therefore takes about one `read` timeout (5 s by default), even though the QL-700's error report
arrives within milliseconds; lowering `TransportTimeouts.read` shortens it (see
[hardware-verification.md](brother-ql/hardware-investigations.md#ql-700-status-observations-issue-46)). A print is one
connection in three steps:

| Step | What happens | Result |
|---|---|---|
| Before the job | `ESC i S`, then packets are read until its reply, within the `read` timeout; without a reply, an "error occurred" packet received is the answer | An answer with an error, or showing the printer printing, raises `PrinterError` (`NOT_STARTED`, `conditions`): nothing of the job is sent. No reply: the job is sent without status and is `SENT`. A malformed or truncated reply, or a failed request, raises `ProtocolError` or `TransportError` (`NOT_STARTED`) |
| The job | The payload, unchanged and once. Over a transport that can poll (`PollableTransport`, the USB transport), it is written in consecutive parts of at most 16 KiB, and the status packets that arrived meanwhile are read between the parts, each read waiting at most 10 ms (issue #47, decision 59); they count towards the job's evidence, in order | A printer error read between parts stops the transmission: the rest is not sent, and the result is `FAILED` with `INTERRUPTED` and a `PrinterError` (pages may have printed). What the printer kept of the job, and how it recovers, is not established: check `status()` before printing again. A lost connection or malformed packets between parts stop only the reading: the job is sent completely and is `UNKNOWN` with `COMPLETED`. Otherwise as before |
| After the job | Packets are read until they settle the job's evidence, or `completion_timeout` (default 30 s) expires | A printer error: `FAILED` with `COMPLETED` and a `PrinterError` (pages may have printed). Completion of every page: `PRINTED` only for a model whose evidence rule is verified on hardware, none yet (D4-PRT, BR-HW06), so `SENT`. Silence until the deadline: `SENT`. Lost connection, malformed or truncated packets: `UNKNOWN` with `COMPLETED` |

Error conditions (`PrinterCondition.code`), per the model's reference: `no_media`,
`end_of_media`, `cutter_jam`, `printer_in_use`, `printer_turned_off`, `fan_error`,
`replace_media`, `expansion_buffer_full`, `communication_error`, `cover_open`, `feed_error`,
`system_error`, `unspecified_error` (an error status without a bit), `printer_busy` (printing
before the job), and `unknown_error_<byte>_bit_<bit>` for a set bit the reference does not
define. Hardware observations refine this per model only (issue #46): on QL-700, error 2 bit 0
is `replace_media`, and a status reply with media type, width and length all 0 is `no_media`
even without an error bit. On every other model the reference meanings apply. `media` is `None`
only for that absent-media signature; media the driver cannot identify (including type `00h`
with a size) is reported with `form=None`. Notices: `cooling`, `cooling_finished`, `unknown_notification_<hex>`. The decoder,
packet reader and evidence collector are in `prent.drivers.brother_ql_raster.status`.

**Delivery certainty of the job.** The status request is not job data. The job's own bytes
are tracked separately (`Transmission`): if the transport establishes that the job's first
write transferred nothing (`TransportError.call_transferred_nothing`), a `TransportError` with
`NOT_STARTED` is raised, as before #43; if any job byte may have been transferred, the result is
`UNKNOWN` with `INTERRUPTED`. Never retried.

**Latency.** The wait after the job ends as soon as the completion sequence of the last page,
or an error, arrives, whether or not the model's completion is verified: verification decides
only `PRINTED` versus `SENT`. Without such evidence (a silent printer, or a page's completion
missing), a USB print returns about `completion_timeout` after transmission plus at most one
`read` timeout: about **35 s** with the defaults (30 s + 5 s). A printer that does not reply to
the status request adds at most one `read` timeout (5 s) before the job and no wait after it.
Reading between parts adds at most 10 ms per 16 KiB part while the printer is silent.
TCP and device-file prints do not wait.

| Name | Kind | Purpose |
|---|---|---|
| `BrotherQLRasterDriver(transport_factory=None, timeouts=None)` | class | The driver (contract version 1); defaults to `default_transport_factory` and `TransportTimeouts()`. Register a configured object explicitly for other timeouts or a mock factory |
| `job_settings(options)` | function | The `RasterJobSettings` the driver encodes `options` with |
| `PRINTER_RECOVERY` | constant | `True`: the provisional `printer recovery` flag of every job (P23-REC) |

## Brother QL raster catalogue

Status: **implemented, unit-tested; not verified on hardware** (issues #19 and
#29, decisions D19-SCOPE to D19-GEO in
[findings.md §0](brother-ql/findings.md#0-maintainer-decisions-2026-12-05), architecture
decisions 45 to 47). `prent.drivers.brother_ql_raster` holds the factual model and media data
that the `brother_ql_raster` driver ([below](#brother-ql-raster-driver)) resolves with. The
catalogue itself encodes nothing, opens no transport and prints nothing. Every lookup works
on constant data, without hardware. Values come from Brother's raster references as summarised
in [protocols/brother/](../reference/brother-ql/README.md); each one cites its reference and page in
the source.

```python
from prent.drivers.brother_ql_raster import media_support, resolve

combination = resolve("QL-820NWB", "62x29")
combination.printable_area  # PrintableArea(width_dots=696, length_dots=271)
combination.geometry.length_offset_dots  # 35
media_support("QL-700", "102")  # Support.UNSUPPORTED
```

| Name | Kind | Purpose |
|---|---|---|
| `DRIVER_IDENTIFIER` | constant | `"brother_ql_raster"` (decision 31), the identifier the driver is registered under (#41) |
| `MODEL_IDENTIFIERS`, `MEDIA_IDENTIFIERS` | tuples of `CompatibilityIdentifier` | The complete inventory, 19 models and 28 media, in inventory order (tusj-compatibility.md §3.5), each with an `IdentifierStatus`, the `references` that list it and, when undocumented, the open `finding` |
| `IdentifierStatus` | enum | `IMPLEMENTED`, `DOCUMENTED` (a reference specifies it; not implemented), `UNDOCUMENTED` (no specification; no alias assumed) |
| `list_models()`, `list_media()` | functions | The 12 implemented models and 25 implemented media (below), in inventory order (TC-ID-06) |
| `model_identifier(id)`, `media_identifier(id)` | functions | Inventory entry of a known identifier; `UnknownModelError` / `UnknownMediaError` otherwise |
| `get_model(id)` | function | `BrotherModel` of an implemented model. A known but unimplemented model raises `UnsupportedModelError`, never `UnknownModelError` |
| `get_media(id)` | function | Physical `Media` of an implemented media. A known but unimplemented media raises `UnsupportedMediaError`, never `UnknownMediaError` |
| `media_support(model, media)` | function | D7-Q05 disposition (`Support`) of an implemented model with a known media |
| `resolve(model, media)` | function | `ResolvedCombination` (`model`, `media`, `geometry`, `printable_area`) for a supported combination; raises as described below |
| `BrotherModel` | frozen | `profile` (core `ModelProfile`), `family`, `continuous_margin_min_dots` / `_max_dots`, `die_cut_margin_dots` (`int` or `Unresolved`), `documented_media`, `excluded_media`, `commands`, `raster_orientation` (`H-RLM` for every implemented model, D27-ORI; `None` default, added in #29); `media_documentation(media)` |
| `HeadFamily` | frozen | `name`, `reference`, `head_pins`, `raster_line_bytes`, `media_geometry`, `observed_geometry` (media whose raster geometry follows the drivers' output instead of conflicting documentation, D29-OEM, mapped to the finding that records the documented value; empty default, added in #29) |
| `MediaGeometry`, `PinLayout` | frozen | Documented dots per media and head family: tape width, width offset, pins (left margin, print area, right margin), printable area, die-cut label length and length offset, and `print_information_width_mm` (the `ESC i z` width where it differs from the nominal width: 104 for 103 mm media; `None` default, added in #29) |
| `MediaDocumentation` | enum | `DOCUMENTED`, `EXCLUDED`, `NOT_DOCUMENTED`: what the model's reference says about a media |
| `Unresolved` | frozen | Stands in for a value the references do not establish: `finding`, `verification` |

**Models.** The 12 models of the black-box reference dataset (issue #29). All are 300 × 300
dpi (the 600 dpi mode is out of scope); `max_print_width_dots` is the head's pin count, and
printable widths are per media and narrower. Every model supports continuous and die-cut media,
automatic cutting (cutter behaviour: BR-HW05) and status reporting over USB, with a continuous
feed margin of 35 to 1500 dots.

| Model | Family (reference) | Head pins / line bytes | Length, dots | `compression` | `two_color` | Die-cut margin value |
|---|---|---|---|---|---|---|
| QL-550 | V6-720 (`BRO-QL-V6`) | 720 / 90 | 295–11811 | unsupported | unsupported | 0 (D35-FEED, driver output [B]) |
| QL-570 | V6-720 | 720 / 90 | 150–11811 | **unknown** (BR-C13) | unsupported | 0 (D35-FEED, driver output [B]) |
| QL-580N | V6-720 | 720 / 90 | 150–11811 | supported | unsupported | 0 (D35-FEED, driver output [B]) |
| QL-650TD | V6-720 | 720 / 90 | 295–11811 | **unknown** (serial only) | unsupported | 0 |
| QL-700 | V6-720 | 720 / 90 | 150–11811 | unsupported | unsupported | 0 (D35-FEED, driver output [B]) |
| QL-800 | R101-720 (`BRO-QL800-R101`) | 720 / 90 | 150–11811 | unsupported | **unknown** (BR-Q04) | 0 |
| QL-810W, QL-820NWB | R101-720 | 720 / 90 | 150–11811 | supported | **unknown** (BR-Q04) | 0 |
| QL-1050, QL-1060N | V6-1296 (`BRO-QL-V6`) | 1296 / 162 | 295–35433 | supported | unsupported | 0 |
| QL-1100, QL-1110NWB | R100-1296 (`BRO-QL1100-R100`) | 1296 / 162 | 301–35434 | supported | unsupported | 0 |

**Media.** Physical sizes are the nominal sizes the references name the media by, all black
only: continuous `12`, `29`, `38`, `50`, `54`, `62`, `102`, `103`; die-cut `17x54`, `17x87`,
`23x23`, `29x42`, `29x90`, `39x48`, `52x29`, `54x29`, `60x86`, `62x29`, `62x100`, `102x51`,
`102x152`, `103x164`; round `d12`, `d24`, `d58`. Their dot geometry is per head family; the
tables, the 233 supported combinations and the geometry taken from the drivers' output
(D29-OEM) are in
[models-and-media.md §6 and §9](brother-ql/model-and-media-investigation.md#9-catalogue-issue-29).
The seven media of issue #19 on the 720-pin head:

| Media | Printable width, dots | Pins left / print / right | Tape width / width offset | Die-cut |
|---|---|---|---|---|
| `12` | 106 | 585 / 106 / 29 | 142 / 18 | — |
| `29` | 306 | 408 / 306 / 6 | 342 / 18 | — |
| `38` | 413 | 295 / 413 / 12 | 449 / 18 | — |
| `50` | 554 | 154 / 554 / 12 | 590 / 18 | — |
| `54` | 590 | 130 / 590 / 0 | 636 / 23 | — |
| `62` | 696 | 12 / 696 / 12 | 732 / 18 | — |
| `62x29` | 696 × 271 | 12 / 696 / 12 | 732 / 18 | label 341, length offset 35 |

"Left" and "right" are the references' names. In raster data Brother's "right" margin lies at
the first data byte under `H-RLM` (D27-ORI), which reproduces the official drivers' output;
the physical side is not recorded (D27-BITPOS).

**Resolution order and errors** (`resolve`):

| Case | Result |
|---|---|
| Model not in the inventory | `UnknownModelError` |
| Model known, not implemented (for example `QL-500`, `QL-1100NWB`) | `UnsupportedModelError` |
| Media not in the inventory | `UnknownMediaError` |
| Media excluded by the model's reference (`QL-700` + `102`, `102x51`, `102x152`) | `IncompatibleMediaError`, `support = UNSUPPORTED` |
| Media not listed for the model, or undocumented (`QL-820NWB` + `102`; `QL-1050` + `103`, BR-C26; `18`, `39x90`, `62red`) | `IncompatibleMediaError`, `support = UNKNOWN` |
| Media listed for the model but not implemented | `IncompatibleMediaError`, `support = UNKNOWN` |
| Media listed and implemented | `ResolvedCombination` |

Every `IncompatibleMediaError` from `resolve` carries a note (`__notes__`) with the documented
reason. A supported combination means that the model's reference identifies the media and its
raster geometry is established (documented and reproduced by the model's official driver output
[B], or taken from that output where the two conflict, D29-OEM), not that Prent can print it.

## Image preparation

Status: **implemented, unit-tested with synthetic images; not a driver, not verified on
hardware** (issue [#21](https://github.com/eiaro/prent/issues/21), architecture decisions 48
and 49). Needs Pillow 10.4.0 or newer: `pip install "prent[image]"`. Pillow is imported only
when an image is converted, so `import prent`, `import prent.imaging` and the Brother catalogue
work without it; converting without Pillow raises `ConfigurationError` naming `prent[image]`.
`prent.core` never imports Pillow.

```python
from PIL import Image

from prent import Threshold
from prent.drivers.brother_ql_raster import prepare_image, resolve

label = Image.new("RGB", (696, 100), "white")  # 696 dots: the printable width of 62 mm tape
prepared = prepare_image(label, resolve("QL-820NWB", "62"), threshold=Threshold.from_luminance(180))
prepared.geometry  # JobGeometry(width_dots=696, length_dots=150): padded to the minimum
prepared.padding_dots  # 50 white rows: 25 above (top_padding_dots), 25 below (bottom_padding_dots)
preview = prepared.to_image()  # a new mode "1" Pillow image, for previews
```

### Monochrome conversion (`prent.imaging`)

Printer-independent; drivers reuse it.

| Name | Kind | Purpose |
|---|---|---|
| `to_monochrome(image, threshold=DEFAULT_THRESHOLD)` | function | A new mode `"1"` image of the same size |
| `check_image(image)` | function | Validates an input and returns it unchanged |
| `pad_centred(image, length)` | function | A new mode `"1"` image with *image* centred in white rows up to *length*; an odd extra row goes at the bottom |
| `centred_padding(content_length, length)` | function | The `(top, bottom)` white rows of that layout: `top = missing // 2`, `bottom = missing - top` |
| `threshold_table(threshold)` | function | The 256-entry lookup table of a threshold (`BLACK` or `WHITE` per luminance) |
| `SUPPORTED_MODES` | constant | `("1", "L", "LA", "RGB", "RGBA", "P")` |
| `DEFAULT_THRESHOLD` | constant | τ = 1/2 exactly, equal to `PrintOptions().threshold` |
| `BLACK`, `WHITE` | constants | 0 and 255, the pixel values of a mode `"1"` image |

`to_monochrome` works in this order (D-Q05, D-Q17, TC-IM-04, TC-IM-11):

1. **Validate.** The input must be a `PIL.Image.Image` with a mode in `SUPPORTED_MODES`, one
   frame and at least one pixel. Other modes (`I`, `I;16`, `F`, `CMYK`, `YCbCr`, `LAB`, `HSV`,
   `RGBX`, `RGBa`, `La`, `PA`, ...) are rejected with `ImageValidationError` rather than
   converted in an undocumented way; convert them explicitly first. So are multi-frame images
   (select and copy a frame first) and images whose data Pillow cannot load (cause chained).
2. **Transparency.** If Pillow's `Image.has_transparency_data` is true (an `LA` or `RGBA` alpha
   channel, a palette with alpha, or a `"transparency"` key in `image.info` on `1`, `L`, `RGB`
   or `P` images), the image is converted to `RGBA` and alpha-composited over opaque white with
   `Image.alpha_composite`. Fully transparent pixels become white whatever their colour.
3. **Luminance.** *L* is Pillow's documented `"L"` conversion (ITU-R 601-2 luma). Palette images
   go through `RGB` first. Mode `"1"` pixels are *L* = 0 or 255 and pass through the same rule.
4. **Threshold.** Black when *L* / 255 < τ (`Threshold.is_black`), applied with
   `Image.point` and the 256-entry table: no per-pixel Python code and **no dithering**.

The result is a new image with an empty `info`; the input is never modified and shares no
pixels with it. Nothing is resized, rotated or cropped.

### Brother QL preparation (`prent.drivers.brother_ql_raster`)

| Name | Kind | Purpose |
|---|---|---|
| `prepare_image(image, combination, *, threshold=DEFAULT_THRESHOLD)` | function | Validates the image against a `ResolvedCombination` from `resolve`, converts it and pads it; returns a `PreparedImage` |
| `PreparedImage` | read-only | `combination`, `model`, `media`, `threshold`, `width_dots`, `length_dots`, `content_length_dots`, `padding_dots`, `top_padding_dots`, `bottom_padding_dots`, `geometry` (a core `JobGeometry`), `to_image()` |

Geometry rules, checked on the input's size before any pixel is converted (TC-IM-03):

| Media | Width | Length |
|---|---|---|
| Continuous (`12` to `62`) | Must equal the documented printable width (106, 306, 413, 554, 590, 696 dots) | Above the model's maximum (11811 dots): rejected. Below the minimum (150 dots): centred: `top = missing // 2`, `bottom = missing - top`, so an odd extra row goes at the bottom (TC-IM-05, as Tusj does today). At or above the minimum: unchanged in size and placement |
| Die-cut (`62x29`) | Must equal 696 dots | Must equal the printable length, 271 dots (not the 341-dot label) |

A wrong size raises `ImageValidationError` naming the expected dots. The head width (720) and
the tape width (732) are not printable widths. An image in the wrong orientation is rejected,
never rotated (TC-IM-02).

**Prepared content.** `PreparedImage` is the authoritative logical raster content of one label
for preview and for later encoding. It holds its own copy of the pixels: changing the caller's
image afterwards, or an image returned by `to_image()`, does not change it, and `to_image()`
returns a new copy on every call. Its attributes cannot be reassigned. It is *logical* content:
column 0 is the first printable column as the caller drew it. It is **not** placed on the print
head: the documented left and right pin margins are not applied and no raster byte or bit order
is derived, because their orientation is unresolved (BR-C03, BR-HW01). That alignment
(TC-IM-13) belongs to the raster encoder, which applies it only under an explicit hypothesis
([Brother QL raster encoding](#brother-ql-raster-encoding)).

`prepare_image` does not build a `PreparedJob`: that needs the encoded payload, which belongs
to the encoder. The driver builds it (#41).

QL-700 with `62x29` is prepared and, since issue #35, encoded like any other die-cut label.

## Brother QL raster encoding

Status: **implemented, unit-tested; not a driver, not verified on hardware** (issues
[#23](https://github.com/eiaro/prent/issues/23), [#31](https://github.com/eiaro/prent/issues/31)
[#33](https://github.com/eiaro/prent/issues/33), [#35](https://github.com/eiaro/prent/issues/35)
[#37](https://github.com/eiaro/prent/issues/37) and [#39](https://github.com/eiaro/prent/issues/39),
architecture decisions 50 to 56). The
encoder turns a `PreparedImage` into the complete bytes of one single-page raster job on
continuous media for all 12 catalogued models, and on die-cut and round media for all 12
([below](#die-cut-and-round-labels-issue-35)), uncompressed or, where the model documents it,
PackBits-compressed. Several labels and copies encode as one multi-page job
([below](#multi-page-jobs-and-copies-issue-37)). It performs no I/O and opens no transport. Values come from
[raster-protocol.md](../reference/brother-ql/raster-protocol.md); the provisional choices it needs are
listed in [findings.md §0](brother-ql/findings.md#0-maintainer-decisions-2026-12-05)
(issue #23 provisional choices).

```python
from PIL import Image

from prent.drivers.brother_ql_raster import (
    CUT_EACH_LABEL,
    RasterJobSettings,
    encode_prepared_image,
    orientation_hypothesis,
    prepare_image,
    resolve,
)

prepared = prepare_image(Image.new("1", (696, 300), 1), resolve("QL-820NWB", "62"))
settings = RasterJobSettings(
    cutter=CUT_EACH_LABEL,  # the encoder sends the cutter commands the model defines
    printer_recovery=True,  # explicit provisional choice (BR-C11)
)  # orientation=None: the model's catalogued rule, H-RLM (D27-ORI)
data = encode_prepared_image(prepared, settings)  # bytes; nothing is sent

# Diagnostics name a hypothesis explicitly (BR-HW01):
diagnostic = RasterJobSettings(
    orientation=orientation_hypothesis("H-LFM"), cutter=CUT_EACH_LABEL, printer_recovery=True
)
```

### Orientation hypotheses (`raster`)

The maintainer has decided the orientation rule `H-RLM` (D27-ORI): the official drivers' raster
output is the reference, and the 62 mm QL-820NWB prints are consistent with it. Each catalogued
model carries it as `BrotherModel.raster_orientation`, and the job encoder applies it when
`RasterJobSettings.orientation` is `None` (issue #31). The packing functions below still take
an explicit `RasterOrientation`, and the diagnostics name every hypothesis they encode.

| Name | Kind | Purpose |
|---|---|---|
| `RasterOrientation` | frozen dataclass | `first_byte_margin` (`MarginSide.LEFT`/`RIGHT`: the documented margin at the first data byte), `column_zero` (`LineEnd.FIRST_BYTE`/`LAST_BYTE`: where logical column 0 lies in the print area), `bit_order` (`BitOrder.MSB_FIRST`/`LSB_FIRST`); `name` such as `H-LFM`; `description` |
| `ORIENTATION_HYPOTHESES` | tuple | All eight hypotheses; none is established |
| `orientation_hypothesis(name)` | function | The hypothesis named `H-` + margin (`L`/`R`) + column-0 end (`F`/`L`) + bits (`M`/`L`) |
| `raster.pack_raster_line(row, *, layout, family, orientation)` | function | One full-head line: `family.raster_line_bytes` (90) bytes, print area placed under the hypothesis, every margin pin 0 |
| `raster.raster_rows(prepared)` | function | The prepared image's logical rows in feed order, one byte per column, 1 black and 0 white; no thresholding or padding |
| `raster.line_position`, `raster.logical_column`, `raster.position_mask`, `raster.print_area_start` | functions | The arithmetic of a hypothesis: column to line position and back, position to byte and bit mask |

A line position is counted from the first data byte: position *p* is byte `p // 8`, bit
`0x80 >> (p % 8)` (MSB first) or `1 << (p % 8)` (LSB first). A data bit of 1 prints [M].

### Job framing (`job`)

| Name | Kind | Purpose |
|---|---|---|
| `encode_prepared_image(prepared, settings)` | function | The complete job for a `PreparedImage` |
| `encode_raster_job(combination, rows, settings)` | function | The same for logical rows that already have the prepared geometry; the diagnostics use it. It never pads |
| `encode_prepared_images(prepared, settings, *, copies=1)` | function | One multi-page job for a sequence of `PreparedImage` of one model and media, `copies` of each (issue #37) |
| `encode_raster_labels(combination, labels, settings, *, copies=1)` | function | The same for labels given as logical rows (issue #37) |
| `RasterJobSettings` | frozen dataclass | `cutter`, `printer_recovery` (required, no default), `orientation` (`None`: the model's catalogued rule, `H-RLM`; added in #31), `margin_dots` (`None`: the model's documented value for the media: 35, the continuous minimum, or 0 on die-cut and round media) and `compression` (a `CompressionMode`, `DISABLED` by default; added in #33) and `priority` (a `PrintPriority`, `SPEED` by default; added in #39) |
| `CutterSettings` | frozen dataclass | The requested cutter behaviour: `auto_cut`, `cut_every` (1–255, only with auto cut), `cut_at_end`. The encoder sends only the commands the model defines (below) |
| `CUT_EACH_LABEL`, `NO_CUT` | constants | Auto cut every label with cut at end; no cutting |
| `RasterCommandSet` | frozen dataclass | Per-model framing data on `BrotherModel.commands`: `invalidate_bytes`, `command_mode_switch`, `status_notification`, `cut_every`, `expanded_mode`, `select_compression` |

The job, per model ([raster-protocol.md §1, §9](../reference/brother-ql/raster-protocol.md#9-reference-per-page-sequence-q-15)):

| Part | QL-700 | QL-820NWB |
|---|---|---|
| Invalidate | 200 × `00` (V6 USB flow charts) | 400 × `00` (QL800 §2.1) |
| Initialise | `1B 40` | `1B 40` |
| Command mode | not defined for QL-700, not sent | `1B 69 61 01` (raster) |
| Status notification | not defined, not sent | `1B 69 21 00` (on, BR-Q17 proposal) |
| Print information | `1B 69 7A` flags, `0A`, width mm, `00`, line count (32-bit LE), `00`, `00` | same |
| Various mode | `1B 69 4D 40` (auto cut) or `00` | same |
| Cut every *n* | `1B 69 41 n`, only with auto cut | same |
| Expanded mode | `1B 69 4B 08` (cut at end) or `00` | same |

The other ten models follow their own reference in the same order: invalidate count (200, 350 for
QL-1050 and the QL-1100 family, 400 for the QL-800 family), `ESC i a 01` where defined
(QL-580N, QL-650TD, QL-1050, QL-1060N and every QL-800/QL-1100 model), `ESC i ! 00` on the
QL-800 and QL-1100 families, and `M 00` where `M` is defined (QL-580N, QL-810W, QL-820NWB,
QL-1050, QL-1060N, QL-1100, QL-1110NWB).

Cutter commands per model (raster-protocol.md §6; issue #31):

| Model | `ESC i M` | `ESC i A` | `ESC i K` | Cutter settings that encode |
|---|---|---|---|---|
| QL-550 | sent | not defined, not sent | not defined, not sent | `NO_CUT`; auto cut after every label (`cut_every=1`, with or without `cut_at_end`) |
| QL-650TD | sent | not defined, not sent | sent | `NO_CUT`, `CUT_EACH_LABEL`, cut at end only; auto cut only with `cut_every=1` |
| the other 10 | sent | sent with auto cut | sent | every valid `CutterSettings` |

Auto cut after every label needs no `ESC i A` (1 is its documented default) and, on a single
page, gives the cut at the end, so it needs no `ESC i K` either [D]. Physical cutter behaviour
is BR-HW05; QL-650TD cut at end is not available on early firmware.

The feed margin is only the `ESC i d` value: it never adds, removes or changes a raster line
or the `ESC i z` line count (D27-NOFEED), and is tested on all 12 models.
| Margin | `1B 69 64` + dots (16-bit LE), 35 by default | same |
| Compression | `M` not defined for QL-700, not sent | `4D 00` (no compression, P25-CMP) |
| Raster lines | `67 00 5A` + 90 bytes, one per row; blank lines too (no `Z`) | same |
| End | `1A` | `1A` |

Print-information flags: media type (`02h`) and width (`04h`); the length flag is not set
because continuous tape has no length (n4 = 0) [D]; `80h` only when `printer_recovery` is true.
Compression is never selected (PackBits is not implemented). QL-820NWB jobs send `M 00`
explicitly, because neither `M` nor `ESC @` documents the compression mode the printer is in
after initialisation (P25-CMP); QL-700 has no `M`.

Rejected before any byte is produced:

| Case | Error |
|---|---|
| Die-cut or round media on a model whose die-cut margin is `Unresolved` (none is catalogued since D35-FEED) | `UnsupportedCapabilityError`, `UNKNOWN` |
| Non-black media (two-colour) | `UnsupportedCapabilityError`, `UNKNOWN` |
| Continuous margin outside the model's documented 35–1500 dots (never clamped) | `InvalidPrintOptionsError` |
| Die-cut or round margin other than the documented 0 | `InvalidPrintOptionsError` |
| `cut_every` other than 1 on QL-550 or QL-650TD (no `ESC i A`) | `UnsupportedCapabilityError` (`cut every n labels`), `UNSUPPORTED` |
| Cut at end without auto cut after every label on QL-550 (no `ESC i K`) | `UnsupportedCapabilityError` (`cut at end`), `UNSUPPORTED` |
| No orientation given for a model with no catalogued rule | `ConfigurationError` |
| Rows not of the printable width, or fewer than the minimum / more than the maximum length; on die-cut and round media, any length other than the printable length | `ImageValidationError` (the encoder never pads or crops) |
| Missing cutter or recovery choice, or a mistyped orientation, cutter or recovery choice | `TypeError` (missing) or `ConfigurationError` / `InvalidPrintOptionsError` |

Not implemented, and not offered as options: two-colour output and 600 dpi mode. Encoding is
deterministic: identical inputs give identical bytes. The driver (#41) builds the
`PreparedJob` from these bytes.

### Die-cut and round labels (issue #35)

A die-cut or round label is one page of fixed length (architecture decision 54;
[raster-protocol.md §2, §9](../reference/brother-ql/raster-protocol.md#2-print-information-command-esc-i-z);
[models-and-media.md §6.3, §6.4](brother-ql/model-and-media-investigation.md#64-feed-margin-on-continuous-tape)):

| Part | Continuous | Die-cut and round |
|---|---|---|
| `ESC i z` flags | `06h` (type, width), `+80h` with recovery | `0Eh` (type, width, length), `+80h` with recovery |
| `ESC i z` media type | `0A` | `0B` (round labels too) |
| `ESC i z` width, length | width mm, `00` | width mm, length mm; the diameter twice for round labels |
| `ESC i z` line count | the prepared length (minimum to maximum) | exactly the printable length; never padded, never with the length offsets |
| `ESC i d` | 35 by default, 35–1500 | 0, the only value accepted; the label's length offset is the blank (D4-FEED, D35-FEED) |
| Cutter, `M`, raster lines | as above | the same |

Width and length are the nominal millimetres, as the official drivers send them (D35-LEN):
`102x152` is 102 × 152 and `60x86` is 60 × 86 on every model, whatever the status tables report
(BR-C17, BR-C18). The only exception is width 104 for 103 mm media, from QL1100's `ESC i z`
example [M] and confirmed by the drivers' output [B] for `103` and `103x164` (D35-W104).

Encoded on all 12 catalogued models, for every die-cut and round media the catalogue supports
(155 combinations). QL-550, QL-570, QL-580N and QL-700 send `ESC i d` 0 as their drivers do
(D35-FEED). The image must already be the
label's printable width and length: nothing is scaled, cropped, padded or masked, and round
labels are encoded as the square printable area the catalogue gives.

### Multi-page jobs and copies (issue #37)

`encode_prepared_images(prepared, settings, *, copies=1)` and
`encode_raster_labels(combination, labels, settings, *, copies=1)` encode several labels, each
`copies` times, as one job (architecture decision 55; P37-PAGE;
[raster-protocol.md §1, §8](../reference/brother-ql/raster-protocol.md#8-multi-page-jobs-and-copies)):

```python
from prent.drivers.brother_ql_raster import encode_prepared_images

data = encode_prepared_images([label_a, label_b, label_c], settings, copies=2)
# 6 pages: A A B B C C; nothing is sent
```

| Part | Sent |
|---|---|
| Invalidate, `ESC @` | once per job |
| Control codes | on every page, the same as a single-page job of the model; `ESC i z` n9 is `00` on the first page and `01` on every later page, with the page's own line count |
| Raster lines | the label's lines; a copy reuses its label's bytes |
| End of page | `0C` after every page except the last; `1A` after the last |

- **Order.** Label order, each label's copies consecutive: labels A, B, C with two copies are
  `AABBCC`, as every multi-page capture of the official drivers shows. The number of pages is
  always `len(labels) * copies`. No native copy command is sent: no reference defines one.
- **Reuse.** Each label is rasterized and packed (and compressed) once, whatever `copies` is; a
  label listed more than once is also packed once.
- **Media.** Every label must have the same model and media (`ResolvedCombination`); mixed
  media are rejected. Continuous labels may differ in length; die-cut and round labels must
  each be the printable length.
- **Cutter.** The cutter commands go on every page. `ESC i A n` counts the pages of the whole
  expanded job, copies included. What the model's commands cannot carry is rejected, as for one
  page. Physical cut behaviour across pages is BR-HW05.
- **Validation.** Everything is checked, and every line packed, before the bytes are assembled:
  an invalid label anywhere rejects the whole job.
- **Compatibility.** One label with one copy gives exactly the bytes of
  `encode_prepared_image` and `encode_raster_job`.

| Case | Error |
|---|---|
| `copies` not an int, or less than 1 | `InvalidPrintOptionsError` |
| An empty label list, or not a sequence | `ConfigurationError` |
| Labels of different models or media | `ConfigurationError` |
| A label of the wrong length or width | `ImageValidationError`, naming the label's index |

Whether a whole multi-page job may be written over USB in one burst is BR-Q11 (BR-HW06).

### Compression (`compression`, issue #33)

`RasterJobSettings.compression` follows D4-CMP through `resolve_compression` and the model's
`compression` capability:

| Model | Capability | `DISABLED` (default) | `PREFERRED` | `REQUIRED` |
|---|---|---|---|---|
| QL-580N, QL-810W, QL-820NWB, QL-1050, QL-1060N, QL-1100, QL-1110NWB | `SUPPORTED` | uncompressed | compressed | compressed |
| QL-550, QL-700, QL-800 | `UNSUPPORTED` | uncompressed | uncompressed | `UnsupportedCapabilityError`, `UNSUPPORTED` |
| QL-570 (BR-C13), QL-650TD (serial only) | `UNKNOWN` | uncompressed | uncompressed | `UnsupportedCapabilityError`, `UNKNOWN` |

An uncompressed job is byte-identical to the job before issue #33. A compressed job differs
only in `M 02` (TIFF) in place of `M 00` and in its raster lines: each full-head line (90 or
162 bytes) is encoded on its own as `g 00 n` + PackBits data, and an all-zero line as `Z`
(`5A`). The `ESC i z` line count and the decoded raster are unchanged.

| Name | Kind | Purpose |
|---|---|---|
| `compression.packbits_encode(data)` | function | PackBits runs: repeat runs for 3–128 identical bytes, literal runs of 1–128 bytes; never the undefined count byte `80h` (BR-Q08) |
| `compression.packbits_literal(data)` | function | The same data as literal runs only |
| `compression.compress_raster_line(line)` | function | `packbits_encode`, or the literal form if that would be longer than the line: 91 bytes for a 90-byte line, 164 for a 162-byte line (BR-C27) |
| `compression.MAX_RUN` | constant | 128 |

The compressed bytes are Prent's own and are not expected to match an official driver's; every
line is tested to decode, with an independent decoder, to the uncompressed line. Not verified
on hardware (BR-HW11).

### Speed and quality priority (`priority`, issue #39)

`RasterJobSettings.priority` is a `PrintPriority`. `SPEED`, the default, leaves bit 6 of
`ESC i z` n1 clear: the job is byte-identical to the job before issue #39. `QUALITY` sets that
bit (`40h`, `PRINT_INFORMATION_QUALITY_PRIORITY`) on every page and keeps every other flag:

| Media | Printer recovery | `SPEED` n1 | `QUALITY` n1 |
|---|---|---|---|
| continuous | on | `86h` | `C6h` |
| continuous | off | `06h` | `46h` |
| die-cut, round | on | `8Eh` | `CEh` |
| die-cut, round | off | `0Eh` | `4Eh` |

Nothing else changes: no other command, raster line, line count, dimension, orientation or
compression choice. Quality priority is not high resolution (`ESC i K` bit 6 stays off). It
works with single- and multi-page jobs, compressed and uncompressed, on all 233 supported
combinations.

| Model | `quality_priority` | `SPEED` | `QUALITY` |
|---|---|---|---|
| All 12 catalogued models | `SUPPORTED` (V6 p.20, QL800 p.36, QL1100 p.37) | flag clear | flag set |
| A model whose capability is `UNSUPPORTED` or `UNKNOWN` | — | flag clear | `UnsupportedCapabilityError`, before any byte |

A value that is not a `PrintPriority` raises `InvalidPrintOptionsError`. What the flag changes
physically is not documented and not verified on hardware.

### Command primitives (`commands`)

`invalidate(count)`, `initialize()`, `switch_to_raster_mode()`,
`automatic_status_notification(*, enabled)`, `print_information(*, media_type, width_mm,
length_mm, raster_lines, first_page, flags)`, `various_mode(*, auto_cut)`,
`cut_every(labels)`, `expanded_mode(*, cut_at_end)`, `margin(dots)`,
`select_no_compression()` (`4D 00`), `select_tiff_compression()` (`4D 02`),
`raster_graphics(data)`, `zero_raster_graphics()` (`5A`) and `print_with_feeding()` each return the exact bytes of one documented command, with
`MediaTypeCode` and the `PRINT_INFORMATION_*` flag constants. They validate field ranges
(`ConfigurationError`) and know no model or job.

### Orientation diagnostics (`diagnostics`)

Independently designed, asymmetric test patterns for BR-HW01, encoded with the production
encoder under a named hypothesis. Generating a payload sends nothing; the maintainer's
procedure is in [hardware-verification.md](brother-ql/hardware-investigations.md#br-hw01-raster-orientation-diagnostics).

| Name | Kind | Purpose |
|---|---|---|
| `diagnostic_payload(model, media, pattern, *, orientation, cutter, printer_recovery, margin_dots=None)` | function | A `DiagnosticPayload`: `identifier`, `pattern`, `settings`, `data` (bytes), `sha256` |
| `ORIENTATION_PATTERN` | constant | `"BR-HW01-ORI-1"`: frame, chiral "F", first/last-byte blocks, byte ruler, MSB and LSB combs, diagonal hatch. Only for media with equal pin margins (`62`) |
| `ALIGNMENT_PATTERN` | constant | `"BR-HW01-ALN-1"`: frame and "F" for any continuous media; intended for narrow tape (`29`) |
| `orientation_pattern(combination, orientation)`, `alignment_pattern(combination, orientation)` | functions | The `DiagnosticPattern` (logical rows) alone |

```python
from prent.drivers.brother_ql_raster import CUT_EACH_LABEL, orientation_hypothesis
from prent.drivers.brother_ql_raster.diagnostics import ORIENTATION_PATTERN, diagnostic_payload

payload = diagnostic_payload(
    "QL-820NWB",
    "62",
    ORIENTATION_PATTERN,
    orientation=orientation_hypothesis("H-LFM"),
    cutter=CUT_EACH_LABEL,
    printer_recovery=True,
)
payload.identifier  # 'BR-HW01-ORI-1/QL-820NWB/62/H-LFM/recovery-on/cut-auto1-end/margin-35'
```

Generating a payload needs no Pillow and imports no transport.

Unit tests check the payloads' bytes under named hypotheses. Those are arithmetic
expectations, **not** verified Brother physical orientation.

## Exceptions

```text
PrentError                        .submission is always NOT_STARTED for the classes in this block
├── ConfigurationError            invalid configuration or invalid domain-object definition
│   ├── DriverNotFoundError       .driver, .available
│   ├── DriverLoadError           .driver; plugin import or factory failed (cause chained)
│   │   └── IncompatibleDriverError  plugin does not satisfy the driver contract
│   ├── DuplicateDriverError      .driver, .sources
│   ├── UnsupportedModelError     .model
│   │   └── UnknownModelError     identifier unknown to the driver
│   └── UnsupportedMediaError     .media
│       ├── UnknownMediaError     identifier unknown to the driver
│       └── IncompatibleMediaError  .model, .support (UNSUPPORTED or UNKNOWN)
├── UnsupportedCapabilityError    .capability, .support (UNSUPPORTED or UNKNOWN)
├── InvalidPrintOptionsError
├── ImageValidationError
├── InvalidPrintResultError       also a ValueError: invalid PrintResult construction
├── PreparedJobError              prepared job re-prepared or submitted to another target
├── DriverContractError           .submission given explicitly: a driver broke the contract
├── TransportError                .submission given explicitly by the raiser; .call_transferred_nothing (#43)
│   ├── TransportConnectionError
│   ├── TransportTimeoutError
│   └── TransportContractError    a transport broke its contract (impossible byte count, ...)
├── ProtocolError                 .submission given explicitly
└── PrinterError                  .submission given explicitly, .conditions
```

- **One base class.** Every Prent exception derives from `PrentError`, and underlying
  exceptions are chained (TC-ST-07).
- **Raised before anything is sent.** Validation, configuration and capability errors happen
  before transmission. Their `submission` is always `NOT_STARTED` (TC-ST-05).
- **Explicit submission state.** `TransportError`, `ProtocolError`, `PrinterError` and
  `DriverContractError` need a keyword-only `submission`. Omitting it, or passing something that is not a
  `SubmissionState`, raises `TypeError`. A caller can therefore always tell whether the job may
  have printed (TC-ST-04, MG-04).
- **Distinct failures.** Printer errors and transport errors are separate branches.
- **Naming.** The connection error is called `TransportConnectionError` so that it does not
  shadow the built-in `ConnectionError`. The maintainer approved this name on 2026-12-05.
- **Driver defects.** `DriverContractError` reports a programming error in a driver, detected
  by the facade. Its `submission` says whether the job may have printed. It is raised, never
  returned in a result.
- **`InvalidPrintResultError` is not a pre-submission error during printing.** Raised by a
  driver inside `submit`, it is re-raised as `DriverContractError` with `INTERRUPTED`.
- **Misuse of the constructors.** Passing `Support.SUPPORTED` to `IncompatibleMediaError` or
  `UnsupportedCapabilityError` is a programming error and raises `ValueError`.

## Known limitations

- **Brother status: USB only, unverified, no `printed`.** Status is read over USB only;
  over TCP (no documented channel, BR-HW08) and the device file (D4-DEV) jobs are `sent` and
  `status()` is rejected. Status decoding is verified in simulation only (BR-HW03). No model's
  completion evidence is verified on hardware (BR-HW06), so no job is `printed`; "printing
  completed" can precede physical completion and a later cutter jam (R-18). Errors after the
  job's evidence is settled, and after `completion_timeout`, are not seen. A reply to a status
  request read by another host, or left from an earlier connection, could be taken for the
  current reply; packets are assumed in order. Status packets produced while a job is being
  sent are read between its parts (issue #47); whether a printer drops packets left unread in
  the meantime, and so whether this receives every completion, is not established on
  hardware. Missing completions leave the job `sent`, never `printed`. Bytes 3 and 4 are not compared with the
  configured model (BR-Q16), nor the reported media with the configured media.
- **Six documented Brother models are not implemented.** `QL-500`, `QL-560`, `QL-600`,
  `QL-710W`, `QL-720NW` and `QL-1115NWB` raise `UnsupportedModelError`; `QL-1100NWB` is
  unresolved (TC-ID-07).
- **Raster orientation.** The driver applies the catalogued rule (`H-RLM`, D27-ORI, from the
  official drivers' raster output); only the 62 mm QL-820NWB labels are print-verified. The
  `printer recovery` flag is set in every job, a provisional choice (P23-REC, BR-C11), and the
  35-dot margin and cutter commands are unverified (BR-HW10, BR-HW05).
- **Raster encoding scope.** 300 × 300 dpi, black only, one model and media per job. No
  die-cut or multi-page job is verified on hardware (BR-HW10, BR-HW05, BR-HW06). No two-colour or
  high-resolution encoding. PackBits compression only on the seven models that document it, and not verified on
  hardware (BR-HW11). The concrete
  transports are TCP, tested with socket doubles and loopback servers, the Linux device
  file, tested with operating-system doubles and a local named pipe, and USB, tested with a
  fake PyUSB; none was tested with a printer. Everything else is tested with fake drivers and the mock transport.
- **Shallow immutability of results.** `PrintResult` is frozen, but its `error` is a mutable
  exception object (decision 30). Do not mutate it; it keeps its traceback alive.
- **Shallow immutability of prepared jobs.** `PreparedJob.payload` is immutable `bytes`, but
  `PreparedJob.image` may be a mutable object. Changing it changes only the preview
  (decision 32).
- **Image type.** The type of `PreparedJob.image` is defined by each driver. The Brother driver
  uses a mode `"1"` Pillow image, or a tuple of them for a job of several labels.
- **Image preparation is logical content only.** No print-head alignment, raster byte or bit
  order (those are the encoder's, under a hypothesis), rotation, dithering or two-colour
  separation. Inputs in modes other
  than `1`, `L`, `LA`, `RGB`, `RGBA` and `P` are rejected.
- **Minimum-length padding is unverified.** Short continuous labels are padded to the model's
  documented minimum of 150 dots. Whether that minimum includes the feed margins is not
  documented (BR-Q07) and needs BR-HW10. Padding is centred, as Tusj does today (TC-IM-05).
- **Programming exceptions say nothing about the outcome.** An exception other than a
  `PrentError` raised during `print` does not establish that nothing printed.
- **No per-copy outcomes.** A failed multi-copy job may have printed some labels.
- **Timeouts are not fully enforced.** TCP does not bound name resolution: a `tcp://HOST`
  with a host name can block in the operating system's resolver beyond `connect`, and reports
  `capabilities.timeouts` as `UNSUPPORTED` (decision 41). The device-file transport bounds its
  readiness waits but not the `open`, `write` and `close` system calls, and always reports
  `UNSUPPORTED` (decision 42). The USB transport bounds its transfers but not enumeration,
  claiming or cleanup, and always reports `UNSUPPORTED` (decision 44). Timeouts are set per
  driver object, not per `Printer` (decision 37).
- **Device file: Linux only, write-only, unverified with `usblp`.** Other operating systems are
  rejected with `ConfigurationError`. No status can be read, so the outcome is `SENT`
  (TC-ST-09). Closing is not a delivery guarantee: whether the kernel driver completes a
  transfer still in progress at close is not verified.
- **USB: tested only with a fake PyUSB.** Not verified with libusb, any operating system's USB
  stack or any printer. Enumeration, descriptor access, claiming and cleanup are not bounded
  (`timeouts=UNSUPPORTED`). Only one raw USB Printer Class interface (protocol 1 or 2) is used;
  vendor-specific and IEEE 1284.4 interfaces, unconfigured devices and devices with several
  printer interfaces are rejected. A missing libusb backend raises `TransportConnectionError`,
  like a missing device; the message and the chained `NoBackendError` tell them apart
  (TC-CN-12, partly met). `reading` is known only after `open()` (decision 43).
- **TCP close is not a delivery guarantee.** Queued bytes are sent after `close()`, and unread
  received bytes can make the operating system reset the connection and discard them.
- **Connection strings are checked late.** `Printer` does not parse the connection; the driver
  does, at the first hardware operation, before anything is sent (decision 40).
- **Conservative state after pre-job bytes.** Bytes a driver writes outside its `Transmission`
  on the same connection make a later zero-transfer failure count as `INTERRUPTED`
  (decision 35).
- **No effective feed information.** The feed margin can be requested
  (`PrintOptions.feed_margin_dots`), and the Brother catalogue exposes the documented range and
  the die-cut value per model (0 on all 12; D35-FEED). No prepared job reports the effective
  feed in a driver-neutral way; TC-MD-02 is partly met (decision 21).

## Requirement traceability

**Superseded for end-to-end status.** Since issue #41 the Brother driver exists: the
end-to-end status of every mandatory Tusj requirement through `Printer` is in
[tusj-compatibility.md §13](tusj-compatibility.md#13-issue-41-review-mandatory-requirements-against-the-production-driver).
"Brother driver" in the last column below is done; the other entries still apply.

Status in this table means *what the core now provides*. Every requirement listed here also
needs drivers, transports or image preparation before it is satisfied end to end. **None of
these requirements is fully satisfied yet.** "Contract tested" means tested with fake drivers
only: it establishes the architectural part of the requirement, not its function on a real
printer. "Simulated" means tested through the mock transport. Tests name the IDs in their
docstrings (`tests/unit/test_core_*.py`, `test_driver_contract.py`, `test_registry.py`,
`test_printer.py`, `test_transport_*.py`, `test_transmission.py`, `test_brother_ql_raster_*.py`,
`test_imaging.py`,
`tests/integration/test_transport_submission.py`, `test_transport_tcp_loopback.py`,
`test_transport_device_file_fifo.py`).
"Fake-PyUSB-tested" means tested with fake PyUSB devices, descriptors and backend: not with a
USB device, libusb or a printer.
"Loopback-tested" means tested against local servers on 127.0.0.1: not with a printer.
"FIFO-tested" means tested on Linux against a local named pipe in place of `/dev/usb/lpN`: not
with a printer or the `usblp` driver.

| Requirement | Core types and rules | Core status | Still needed end to end |
|---|---|---|---|
| TC-ID-01 | Exact identifier validation (`ModelProfile`, `PrinterConfig`); exact, case-sensitive Brother model lookup | Domain rule and Brother catalogue implemented and tested | Brother driver |
| TC-ID-03 | Exact identifier validation (`Media`, `PrinterConfig`); exact, case-sensitive Brother media lookup | Domain rule and Brother catalogue implemented and tested | Brother driver |
| TC-ID-05 | `UnknownModelError`, `UnknownMediaError`; `Printer` and `list_media` raise the driver's errors; the Brother catalogue raises them only for identifiers outside the inventory | Exceptions implemented; facade contract tested; Brother catalogue tested | Brother driver |
| TC-ID-06 | `list_models`, `list_media` keep the driver's order; `list_drivers` sorted; the Brother catalogue lists in inventory order | Contract tested; Brother catalogue tested | Brother driver |
| TC-ID-07 | `Support` per combination; `list_media(driver, model)` lists accepted media; Brother inventory of 19 models and 28 media with `IdentifierStatus`, and dispositions of all 28 media for the 12 implemented models | Contract tested; Brother catalogue tested | Brother driver; the other 7 models when implemented |
| TC-ID-08 | `IncompatibleMediaError.support` vs `UnknownMediaError`, raised by `Printer` construction and by the Brother catalogue's `resolve` | Implemented; contract tested; Brother catalogue tested | Brother driver |
| TC-CN-01 | `parse_connection`, `TcpAddress` (IPv4 and host names, default port); `TcpTransport` connects to them | Implemented and tested; TCP loopback-tested | Brother driver |
| TC-CN-02 | `UsbAddress` (IDs and serial); `UsbTransport`, `usb_transport_factory` open the device it names (decision 44) | Implemented and tested; USB fake-PyUSB-tested | Brother driver; hardware verification |
| TC-CN-03 | `DeviceFileAddress` (`/dev/usb/lpN` only); `DeviceFileTransport`, `device_file_transport_factory` write to it on Linux (decision 42) | Implemented; tested with OS doubles; FIFO-tested | Brother driver; hardware verification with `usblp` |
| TC-CN-04 | `PrinterConfig.connection` kept verbatim; parsed addresses keep the identifier; every Tusj form parses, `tcp://HOST:` included, except three lenient ones approved as exceptions (decision 38, D11-STRICT) | Implemented and tested | Concrete transports that receive the parsed address |
| TC-CN-05 | Serial selection in `UsbTransport.open()`: exact serial match, unreadable serials never match, several candidates rejected with `ConfigurationError` | Implemented; fake-PyUSB-tested | Hardware verification with two identical printers |
| TC-CN-07 | `prent[usb]` extra; PyUSB imported only when a `UsbTransport` is constructed; `import prent` and `prent.transports` need neither PyUSB nor libusb; clean installs with and without the extra in CI | Implemented and tested | — |
| TC-CN-12 | Missing PyUSB: `ConfigurationError`. Missing libusb backend: `TransportConnectionError` with `NoBackendError` chained, distinct by message and cause, not by class, from a missing device | Partly met; tested | Tusj maps the chained cause, or a distinct class later if needed |
| TC-CN-13 | A device with no raw USB Printer Class interface raises `ConfigurationError` naming the problem | Transport part implemented; fake-PyUSB-tested | Mode-specific guidance (for example Editor Lite) in the Brother driver; hardware |
| TC-CN-06 | `TcpTransport`, `tcp_transport_factory`: raw TCP, configurable port | Implemented; loopback-tested | Brother driver; hardware verification |
| TC-CN-08 | `TransportTimeouts`: per-operation, validated, finite defaults; delivered to the factory. `TcpTransport` enforces them, except name resolution of host names (decision 41). `DeviceFileTransport` bounds readiness waits with one deadline per write but not its system calls, and reports `timeouts=UNSUPPORTED` (decision 42). `UsbTransport` applies them to bulk transfers in whole milliseconds rounded up, never 0, but not to enumeration, claiming or cleanup, and reports `timeouts=UNSUPPORTED` (decision 44) | Implemented and tested; TCP loopback-tested; device file FIFO-tested; USB fake-PyUSB-tested | `usblp` and libusb behaviour on hardware; defaults are provisional (approved 2026-12-05), not hardware-verified |
| TC-CN-14 | `DEFAULT_TCP_PORT` = 9100, configurable per identifier, documented as a compatibility default; used by `TcpTransport` | Implemented and tested | — |
| TC-PK-06 | `prent.transports.mock` with a documented test pattern | Implemented and tested | Tusj adoption |
| TC-MD-01 | `Media`, `PrintableArea`, `Color`; `PrintTarget`, `Printer.printable_area`; Brother media definitions and `MediaGeometry` for 25 media on four head families | Types implemented; contract tested; Brother values tested | Brother driver; other media |
| TC-MD-02 | Partly: the Brother catalogue exposes the documented continuous margin range (35 to 1500 dots), the die-cut margin value (0 on all 12 models; D35-FEED for the four BR-C07 models) and the die-cut length offset. The #23 encoder sends a continuous margin of 35 dots by default (`RasterJobSettings.margin_dots`); die-cut and round jobs send 0 and accept no other value (#35). Decision 21: no universal field | Brother values tested; margin command byte-tested | Effective feed per job in the Brother driver (D4-FEED); BR-HW10 |
| TC-MD-03 | `Resolution`, `ModelCapabilities.resolution`, conversions; 300 × 300 dpi for the 12 implemented Brother models | Implemented and tested | Brother driver |
| TC-MD-04 | `ModelCapabilities.min_length_dots`, `max_length_dots`; `PreparedJob` enforces them on continuous media; Brother limits per model (for example 150 and 11811 dots for QL-700 and QL-820NWB) | Implemented and tested | Brother driver |
| TC-MD-05 | `Rounding`, exact `mm_to_dots`, `PrintableArea` in documented dots; Brother dot tables taken as documented, never recomputed from millimetres | Implemented and tested | — for the implemented media; other media when implemented |
| TC-MD-06 | `require_media_compatible`, BR-Q05 rule; enforced at `Printer` construction; Brother `media_support` and `resolve` for the 12 implemented models | Implemented; contract tested; Brother catalogue tested | Brother driver |
| TC-IM-01 | `prent.imaging.to_monochrome` accepts `1`, `L`, `LA`, `RGB`, `RGBA` and `P` Pillow images; `prepare_image` requires the documented printable width for every implemented combination | Implemented; unit-tested on both models and all seven media | Brother driver |
| TC-IM-02 | Nothing is rotated; wrongly oriented images are rejected | Implemented and tested | Brother driver |
| TC-IM-03 | Width, die-cut length and continuous maximum validated with `ImageValidationError`; never resized or cropped | Implemented; tested on both models and all seven media | Brother driver |
| TC-IM-04 | `Threshold` semantics (*L*/255 < τ, exact); `to_monochrome` applies them with Pillow's `"L"` conversion and a lookup table, without dithering | Implemented; every grey level 0 to 255 tested against hand-derived boundaries | Brother driver |
| TC-IM-05 | `prepare_image` centres continuous labels shorter than the model's minimum in white rows (odd extra row at the bottom); `PreparedImage.padding_dots`, `top_padding_dots` and `bottom_padding_dots` show it; labels already at the minimum, including ones Tusj has padded, are unchanged | Implemented; even and odd splits tested on both models and all six continuous media | BR-Q07 / BR-HW10 (does the minimum include feed?) |
| TC-IM-06 | `to_monochrome` and `prepare_image` are deterministic; `Driver.prepare` must be | Implemented and tested; contract tested with a fake driver | Brother driver encoding |
| TC-IM-08 | `PreparedImage.to_image()` returns the exact prepared content (after padding and thresholding) as a new image; `Printer.prepare` returns `PreparedJob.image` and `geometry` | Implemented and tested; contract tested | Brother driver puts it in `PreparedJob`; alignment (TC-IM-13) is not part of it |
| TC-IM-11 | Transparency composited over opaque white with `Image.alpha_composite` | Implemented; tested for all 256 alpha levels and palette, `LA`, `RGBA` and transparency-key inputs | — |
| TC-IM-12 | `Threshold.from_luminance(180)`: *L* ≤ 179 black, *L* ≥ 180 white | Implemented; tested on every grey level, a 696-dot gradient and colours | Tusj passes it |
| TC-PK-03 | `prent[image]` requires `pillow>=10.4.0`; CI runs the image tests against the wheel with Pillow 10.4.0 | Implemented and tested | — |
| TC-PJ-01 | `PrintOptions.copies`; one `submit` call per job; Brother `encode_prepared_images(..., copies=n)` encodes *n* copies as *n* pages of one job (#37) | Option implemented; single submission contract tested; copies encoded and tested on all 233 combinations | Mapping `PrintOptions.copies` in the driver; BR-Q11 (USB pacing) |
| TC-PJ-02 | `CutMode.EACH_LABEL`; Brother `CUT_EACH_LABEL` encodes auto cut, cut every 1 and cut at end where each command is defined (#23, #31), on every page of a multi-copy job (#37) | Option implemented; Brother cutter commands encoded and byte-tested on all 12 models, for one page and for multi-page jobs | Mapping `CutMode` in the driver; hardware (BR-HW05) |
| TC-PJ-05 | Brother `commands`, `raster` and `job` encode single-page and multi-page jobs from the documented commands, uncompressed or compressed (#23, #33, #37); tests use hand-derived bytes | Implemented and byte-tested | Brother driver |
| TC-PJ-07 | Brother `NO_CUT` and explicit `CutterSettings` (#23) | Encoded and byte-tested | BR-Q10 / BR-HW05; driver options |
| TC-IM-13 | Brother `pack_raster_line` places the printable-width image between the documented pin margins, under an explicit `RasterOrientation` hypothesis; diagnostics for BR-HW01 (#23) | Implemented and tested as arithmetic; **orientation not established** | BR-HW01 hardware result and a maintainer decision on the production orientation |
| TC-PJ-03 | `ModelCapabilities.automatic_cutting`, `require_supported`; rejection before submission | Building blocks tested; contract tested with a fake driver | Brother driver validation |
| TC-PJ-04, TC-PJ-08 | `CompressionMode`, `resolve_compression` | Implemented and tested | PackBits encoder (the #23 encoder is uncompressed only) |
| TC-ST-01 | `PrintOutcome.SENT` with `COMPLETED`; passed through by `Printer.print`; `Transmission` reports `COMPLETED` only when every byte was accepted | Contract tested; simulated | Concrete transports |
| TC-ST-02 | `PRINTED` only with `COMPLETED`, no error, and a model with `status_reporting` (decision 29) | Invariants and contract tested | Evidence rule (BR-HW06) |
| TC-ST-03 | `PrinterError.conditions`, `PrinterCondition`; kept in `FAILED` results | Implemented; contract tested | Brother decoding implemented in #43 (simulation); hardware BR-HW03 |
| TC-ST-04 | `SubmissionState`; post-submission failures returned as `UNKNOWN` or `FAILED`; never resubmitted; connection-scoped transport errors and job-level `Transmission` classification, including the first-write rule; `TcpTransport` reports `NOT_STARTED` only before the first `send()` call (decision 41); `DeviceFileTransport` keeps the connection's state across `EAGAIN` and reports any other `os.write()` failure as `INTERRUPTED` (decision 42); `UsbTransport` reports `INTERRUPTED` from the first bulk OUT transfer, because a failed PyUSB transfer reports no count (decision 44) | Contract tested; simulated; TCP loopback-tested; device file FIFO-tested; USB fake-PyUSB-tested | Brother driver |
| TC-ST-05 | Pre-submission errors are `NOT_STARTED` and raised before `submit` | Contract tested | Brother driver raises them before sending |
| TC-ST-07 | `PrentError` base, chaining | Implemented and tested | — (holds for all later code) |
| TC-ST-08 | `ModelCapabilities.status_reporting`; `Printer.status()` rejects unsupported and unknown; `TransportCapabilities.reading`, `require_readable`; TCP reports `reading=SUPPORTED`, the device file `UNSUPPORTED`; USB `UNKNOWN` until `open()` succeeds, then `SUPPORTED` for a bidirectional printer interface and `UNSUPPORTED` for a unidirectional one (decision 43) | Contract tested; transports tested. `Printer.status_capabilities()` and `StatusCapabilities` (#43) | USB status on hardware (TC-ST-06, BR-HW03) |
| TC-ST-09 | `DeviceFileTransport` is write-only (`reading=UNSUPPORTED`, no `read`), so device-file status is not read (D4-DEV) | Implemented and tested | Brother driver reports `SENT` over it; BR-HW09 stays a future improvement |
| TC-CN-09 | `Printer.print` calls `submit` once and never retries; single-use transports; `Transmission` never resumes after a failed write; `TcpTransport`, `DeviceFileTransport` and `UsbTransport` never reconnect, reopen, reset or repeat a write | Contract tested; simulated; TCP loopback-tested; device file FIFO-tested; USB fake-PyUSB-tested | Brother driver |
| TC-CN-10 | Immutable `Printer`, thread-safe registry, stateless driver contract | Contract tested (threads) | Thread-safe transports and drivers |
| TC-CN-11 | `Printer.test_connection()`, `Driver.test_connection`; a TCP connection test is `TcpTransport.open()` then `close()`; a device-file test (presence and write access) is `DeviceFileTransport.open()` then `close()`; a USB test (selection, interface and claim, serial included) is `UsbTransport.open()` then `close()` | Contract tested; TCP loopback-tested; device file FIFO-tested; USB fake-PyUSB-tested | Driver implementation |
| TC-IM-10 | `PreparedJobError` for double preparation; `print` takes only prepared jobs; immutable `bytes` payload is the only input to submission; preview is a new object (decision 32); `PreparedImage` keeps its own pixels | Contract tested; `PreparedImage` tested | Brother driver |
| TC-ST-10 | `Printer.status()`, `PrinterStatus` | Contract tested; Brother over USB in simulation (#43) | Network status query (BR-HW08); hardware |
| TC-PK-05 | Core imports only the standard library; transports import PyUSB only lazily | Tested | — |
