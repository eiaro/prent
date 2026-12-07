# Public API

Import the application-facing types and functions from `prent`. This reference describes the
SDK contract across drivers. See the [user guide](user-guide.md) for Brother QL behavior
and [driver development](../developer/driver-development.md) for the extension contract.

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
| `ModelCapabilities` | frozen, keyword-only | `resolution`, `max_print_width_dots`, `min_length_dots`, `max_length_dots`; three-state `continuous_media`, `die_cut_media`, `automatic_cutting`, `two_color`, `compression`, `quality_priority`, `status_reporting` |
| `ModelProfile` | frozen | `identifier` and `capabilities` of a model a driver offers |
| `require_supported(support, *, capability)` | function | Raises `UnsupportedCapabilityError` for `UNSUPPORTED` and for `UNKNOWN` |

Each three-state capability defaults to `UNKNOWN`, so a driver that does not state a
capability never makes it look supported. The length limits are for continuous media along the
feed, in dots at the model's resolution. `min_length_dots` must not exceed `max_length_dots`.
Capabilities are added only when a real driver needs them (AGENTS.md §9). Gap and black-mark
sensing, partial cutting, native copies and supported transports are not modelled yet.
`quality_priority` says whether the printer can be asked to favour print quality over speed; it
is independent of resolution.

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
for printable areas instead of recomputing them from millimetres.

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

### Model/media compatibility

Maintainer decision, 2026-12-05:

| Disposition of the combination | Result |
|---|---|
| `Support.SUPPORTED` | accepted |
| `Support.UNSUPPORTED` | rejected: `IncompatibleMediaError`, `support = UNSUPPORTED` |
| `Support.UNKNOWN` | rejected by default: `IncompatibleMediaError`, `support = UNKNOWN` |

There is no override. A future *explicit* override for unknown combinations may be added. It
must never bypass known physical constraints or missing critical protocol parameters. An
identifier the driver does not know at all is a different case. The driver raises
`UnknownModelError` or `UnknownMediaError` before it applies this rule.

## Print options

| Name | Kind | Purpose |
|---|---|---|
| `PrintOptions` | frozen, keyword-only | `copies` (≥ 1, default 1), `cut` (default `CutMode.NONE`), `compression` (default `PREFERRED`), `threshold` (default τ = 1/2), `priority` (default `PrintPriority.SPEED`), `cut_interval` (≥ 1, only and required with `CutMode.INTERVAL`), `feed_margin_dots` (≥ 0 or `None`, the driver's documented default) |
| `CutMode` | enum | `NONE`; `EACH_LABEL` (cut after every label and every copy); `INTERVAL` (cut after every `cut_interval` labels and after the last); `END_OF_JOB` (cut once, after the last label) |
| `CompressionMode` | enum | `DISABLED`, `PREFERRED`, `REQUIRED` |
| `resolve_compression(mode, support)` | function | Returns whether to compress, or raises |
| `PrintPriority` | enum | `SPEED` (the printer's default), `QUALITY`; a priority, not a resolution. |
| `Threshold` | frozen | Normalised luminance threshold τ in [0, 1], held as an exact `Fraction` |

The default threshold is exactly `Fraction(1, 2)`. Each copy counts as a label
for cutting. The driver defines the accepted values for `feed_margin_dots`.

`PrintOptions` validates each value on its own. Drivers check the options against the
model's capabilities and reject what the model cannot do. For example, a cut on a model whose
`automatic_cutting` is not `SUPPORTED` is rejected, not ignored.

### Compression

| Mode | `SUPPORTED` | `UNSUPPORTED` | `UNKNOWN` |
|---|---|---|---|
| `DISABLED` | uncompressed | uncompressed | uncompressed |
| `PREFERRED` | compressed | uncompressed | uncompressed |
| `REQUIRED` | compressed | `UnsupportedCapabilityError` | `UnsupportedCapabilityError` |

A capability whose documentation conflicts is recorded by the driver as `UNKNOWN`.

A pixel is black when
*L* / 255 < τ. *L* is the integer greyscale intensity (0 to 255) that Pillow's documented `"L"`
mode conversion produces. `Threshold.is_black(L)` evaluates this in exact integer arithmetic.

| Constructor | τ | Notes |
|---|---|---|
| `Threshold(Fraction(n, d))` | n/d | Must be a `Fraction` in [0, 1] |
| `Threshold.from_luminance(level)` | level/255 | `level` 0 to 255 is the lowest luminance that prints white. **Use this for exact boundaries** |
| `Threshold.from_float(x)` | decimal value of `x` | `0.7` is exactly 7/10 |

`Threshold.from_luminance(180)` (τ = 180/255) prints *L* ≤ 179 black and *L* ≥ 180 white.

The threshold is defined and validated here. Image conversion (compositing transparency
against white, converting to `"L"`, applying τ) is in `prent.imaging`; see
[Image preparation](user-guide.md#prepare-the-image).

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

**Stored errors are shared objects**.
`PrintResult` is frozen, but `error` is an ordinary exception object: the freeze is shallow. Do
not change its attributes. It keeps its traceback alive as long as the result exists, and
raising it again updates its traceback. Two results compare equal only if they hold the same
error object.

## Configuration

`PrinterConfig(*, driver, model, media, connection)` is frozen and keyword-only. It checks only
the form of each value:

- `driver` must match `[a-z][a-z0-9_]*`.
- The other values must be non-empty strings without whitespace.

It keeps every value verbatim. The driver decides whether the model and media exist
and whether they are compatible; `Printer` asks it when it is constructed. The connection string
is passed to the driver unchanged. The driver parses it with
the connection parser when it needs a connection, so a malformed string is
reported by the first hardware operation, before anything is sent.

## Printer facade

`Printer(*, driver, model, media, connection, registry=None)` and
`Printer.from_config(config, *, registry=None)`.

Construction selects the driver from the registry (importing its plugin if needed) and asks it
to resolve the model and media. It **never connects to the printer**. Errors are raised at once:
`ConfigurationError` for an invalid form, driver registry errors, `UnknownModelError`,
`UnsupportedModelError`, `UnknownMediaError` or `IncompatibleMediaError`. A `Printer` holds no
connection and no mutable state, so it can be shared between threads.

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
| `status_capabilities()` | no | Effective status support of this model, driver and connection: a `StatusCapabilities` |

Module functions for enumeration, none of which touch hardware:

| Function | Returns |
|---|---|
| `list_drivers(*, registry=None)` | Driver identifiers, sorted. Imports no plugin |
| `list_models(driver, *, registry=None)` | The driver's supported `ModelProfile`s, in the driver's order |
| `list_media(driver, model=None, *, registry=None)` | The driver's `Media`, in the driver's order. With `model`, only those the driver accepts for that model; known-but-incompatible media are left out |

`options=None` means `PrintOptions()` defaults. A driver that lists duplicate or wrongly typed
models or media raises `DriverContractError`.

### Preparation

`prepare` does everything that needs no printer: option validation against the model, image
validation, transformation and encoding. Its errors are raised before anything is sent. It returns a `PreparedJob`:

| Field | Meaning |
|---|---|
| `target` | The `PrintTarget` it was prepared for |
| `options` | The `PrintOptions` it was prepared with |
| `geometry` | `JobGeometry(width_dots, length_dots)`: the effective raster size after padding. For Brother multi-image jobs, the length is that of the longest label |
| `image` | The prepared logical image for previews. Its type is defined by the driver and may be mutable. Always a new object, never the image you passed in |
| `payload` | The complete encoded job, exactly `bytes`. The only input to submission. Opaque to applications |

A prepared job compares by identity. Its fields cannot be reassigned. Its geometry is checked against the
target: not wider than the printable width, not longer than a fixed-length label, and within the
model's minimum and maximum length on continuous media (`ImageValidationError` otherwise).

Ownership rules:

- `prepare(job)` with a `PreparedJob` raises `PreparedJobError`: no double preparation.
- `print(job)` takes only a `PreparedJob` and never transforms it again. Anything else raises
  `PreparedJobError`.
- `print(job)` raises `PreparedJobError` if the job's target differs from the printer's:
  another driver, model, model capabilities (including resolution), media or printable area. A
  job prepared by another `Printer` with the same configuration is accepted.
- To print a previewed image, print the job. Passing `job.image` to `print_image` would prepare
  it a second time.

Integrity:

- The encoding is fixed at `prepare`. Changing the image you passed in afterwards, or changing
  the preview `job.image`, does not change what `print(job)` transmits: submission uses only
  `payload`, whose content cannot change.
- `print(job)` never prepares or encodes again.
- **Shallow and deep immutability differ.** The job object is shallowly immutable: its fields
  cannot be reassigned. The payload is deeply immutable (`bytes`). The preview image may be a
  mutable object, such as a Pillow image, and can be changed in place; that changes only the
  preview, so a changed preview no longer shows what will be printed.

There is no universal feed or margin option. Feed and margins are resolved by the driver and
reflected in the job's geometry and payload.

### Execution

`print` hands the job to the driver **once** and never retransmits:

| What happened | `print` does |
|---|---|
| Known failure before anything was sent (invalid job, connection refused, ...) | Raises the `PrentError`; `submission` is `NOT_STARTED` |
| All data sent, no completion evidence | Returns `SENT` / `COMPLETED` |
| All data sent and the printer confirmed completion | Returns `PRINTED` / `COMPLETED` |
| Printer reported an error during or after transmission | Returns `FAILED` with the `PrinterError` and its `conditions`; partial output is possible. `submission` is `COMPLETED` after transmission, `INTERRUPTED` when the error stopped it on bidirectional Brother USB |
| Transmission interrupted, or the outcome could not be read | Returns `UNKNOWN` with the error |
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
carry status. `PrinterStatus(errors=())` holds the printer's error conditions;
`has_errors` is true when there is at least one.

### Status types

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
├── TransportError                .submission given explicitly by the raiser; .call_transferred_nothing
│   ├── TransportConnectionError
│   ├── TransportTimeoutError
│   └── TransportContractError    a transport broke its contract (impossible byte count, ...)
├── ProtocolError                 .submission given explicitly
└── PrinterError                  .submission given explicitly, .conditions
```

- **One base class.** Every Prent exception derives from `PrentError`, and underlying
  exceptions are chained.
- **Raised before anything is sent.** Validation, configuration and capability errors happen
  before transmission. Their `submission` is always `NOT_STARTED`.
- **Explicit submission state.** `TransportError`, `ProtocolError`, `PrinterError` and
  `DriverContractError` need a keyword-only `submission`. Omitting it, or passing something that is not a
  `SubmissionState`, raises `TypeError`. A caller can therefore always tell whether the job may
  have printed.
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
