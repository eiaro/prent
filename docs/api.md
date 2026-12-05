# Public API: core domain model

Status: **implemented, tested in simulation (unit tests only)**, issue
[#7](https://github.com/eiaro/prent/issues/7). These are the protocol-independent types a
driver, a transport and an application share. There is still no `Printer` facade, no driver,
no transport and no image preparation, so **Prent cannot print yet**. The API is pre-1.0 and
may change; changes are recorded in [CHANGELOG.md](../CHANGELOG.md).

Every name below is importable from `prent`. The implementation is in `prent.core`, which
imports only the standard library ([architecture.md](architecture.md)).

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
    driver="brother", model="QL-820NWB", media="62", connection="tcp://192.168.1.100:9100"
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

The model, media and connection values above are examples of the identifier *forms* only.
No driver exists yet that accepts them.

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
| `ModelCapabilities` | frozen, keyword-only | `resolution`, `max_print_width_dots`, `min_length_dots`, `max_length_dots`; three-state `continuous_media`, `die_cut_media`, `automatic_cutting`, `two_color`, `compression`, `status_reporting` |
| `ModelProfile` | frozen | `identifier` and `capabilities` of a model a driver offers |
| `require_supported(support, *, capability)` | function | Raises `UnsupportedCapabilityError` for `UNSUPPORTED` and for `UNKNOWN` |

Each three-state capability defaults to `UNKNOWN`, so a driver that does not state a
capability never makes it look supported. The length limits are for continuous media along the
feed, in dots at the model's resolution. `min_length_dots` must not exceed `max_length_dots`.
Capabilities are added only when a real driver needs them (AGENTS.md §9). Gap and black-mark
sensing, partial cutting, native copies, print-quality modes and supported transports are not
modelled yet.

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
| `PrintOptions` | frozen, keyword-only | `copies` (≥ 1, default 1), `cut` (default `CutMode.NONE`), `compression` (default `PREFERRED`), `threshold` (default τ = 1/2) |
| `CutMode` | enum | `NONE`, `EACH_LABEL` (cut after every label and every copy) |
| `CompressionMode` | enum | `DISABLED`, `PREFERRED`, `REQUIRED` |
| `resolve_compression(mode, support)` | function | Returns whether to compress, or raises |
| `Threshold` | frozen | Normalised luminance threshold τ in [0, 1], held as an exact `Fraction` |

The defaults were approved by the maintainer on 2026-12-05. τ = 1/2 is exactly `Fraction(1, 2)`.
`NONE` is the default cut mode, so the default works on printers without a cutter. Tusj
requests `CutMode.EACH_LABEL` and `Threshold.from_luminance(180)` explicitly. Cut at end of
job, rotation, dithering, colour mode and print quality are deferred to their own
implementation issues. They are not options yet.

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

The threshold is only defined and validated here. Image conversion (compositing transparency
against white, converting to `"L"`, applying τ) belongs to image preparation, which is not
implemented yet.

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

The print execution contract (when a driver raises and when it returns a `PrintResult`) is a
recorded direction for the driver contract issue, not an implemented API. See
[architecture.md](architecture.md#print-execution-contract-decision-20).

## Configuration

`PrinterConfig(*, driver, model, media, connection)` is frozen and keyword-only. It checks only
the form of each value:

- `driver` must match `[a-z][a-z0-9_]*`.
- The other values must be non-empty strings without whitespace.

It keeps every value verbatim (TC-CN-04). The driver decides whether the model and media exist
and whether they are compatible. The transport layer parses the connection string. Neither the
driver nor the transport layer exists yet.

## Exceptions

```text
PrentError                        .submission is always NOT_STARTED for the classes in this block
├── ConfigurationError            invalid configuration or invalid domain-object definition
│   ├── DriverNotFoundError       .driver
│   ├── UnsupportedModelError     .model
│   │   └── UnknownModelError     identifier unknown to the driver
│   └── UnsupportedMediaError     .media
│       ├── UnknownMediaError     identifier unknown to the driver
│       └── IncompatibleMediaError  .model, .support (UNSUPPORTED or UNKNOWN)
├── UnsupportedCapabilityError    .capability, .support (UNSUPPORTED or UNKNOWN)
├── InvalidPrintOptionsError
├── ImageValidationError
├── InvalidPrintResultError       also a ValueError: invalid PrintResult construction
├── TransportError                .submission given explicitly by the raiser
│   ├── TransportConnectionError
│   └── TransportTimeoutError
├── ProtocolError                 .submission given explicitly
└── PrinterError                  .submission given explicitly, .conditions
```

- **One base class.** Every Prent exception derives from `PrentError`, and underlying
  exceptions are chained (TC-ST-07).
- **Raised before anything is sent.** Validation, configuration and capability errors happen
  before transmission. Their `submission` is always `NOT_STARTED` (TC-ST-05).
- **Explicit submission state.** `TransportError`, `ProtocolError` and `PrinterError` need a
  keyword-only `submission`. Omitting it, or passing something that is not a
  `SubmissionState`, raises `TypeError`. A caller can therefore always tell whether the job may
  have printed (TC-ST-04, MG-04).
- **Distinct failures.** Printer errors and transport errors are separate branches.
- **Naming.** The connection error is called `TransportConnectionError` so that it does not
  shadow the built-in `ConnectionError`. The maintainer approved this name on 2026-12-05.
- **Misuse of the constructors.** Passing `Support.SUPPORTED` to `IncompatibleMediaError` or
  `UnsupportedCapabilityError` is a programming error and raises `ValueError`.

## Requirement traceability

Status in this table means *what the core now provides*. Every requirement listed here also
needs drivers, transports or image preparation before it is satisfied end to end. **None of
these requirements is fully satisfied yet.** Tests name the IDs in their docstrings
(`tests/unit/test_core_*.py`).

| Requirement | Core types and rules | Core status | Still needed end to end |
|---|---|---|---|
| TC-ID-01 | Exact identifier validation (`ModelProfile`, `PrinterConfig`) | Domain rule implemented and tested | Brother model registry |
| TC-ID-03 | Exact identifier validation (`Media`, `PrinterConfig`) | Domain rule implemented and tested | Brother media registry |
| TC-ID-05 | `UnknownModelError`, `UnknownMediaError` | Exceptions implemented and tested | Driver lookups that raise them |
| TC-ID-06 | `ModelProfile` | Type only | Driver enumeration in a deterministic order |
| TC-ID-07 | `Support` per combination | Type only | Per-identifier dispositions from #4 (Q-21) |
| TC-ID-08 | `IncompatibleMediaError.support` vs `UnknownMediaError` | Implemented and tested | Driver dispositions |
| TC-CN-04 | `PrinterConfig.connection` kept verbatim | Implemented and tested | Connection parsing (M3) |
| TC-MD-01 | `Media`, `PrintableArea`, `Color` | Types implemented and tested | Documented values per model and media |
| TC-MD-02 | Not covered. Open: decision 21 assigns feed and margin to the driver, not to a universal field | — | Driver and media implementation issues (D4-FEED) |
| TC-MD-03 | `Resolution`, `ModelCapabilities.resolution`, conversions | Implemented and tested | Per-model values |
| TC-MD-04 | `ModelCapabilities.min_length_dots`, `max_length_dots` | Implemented and tested | Per-model values |
| TC-MD-05 | `Rounding`, exact `mm_to_dots`, `PrintableArea` in documented dots | Implemented and tested | Documented dot tables |
| TC-MD-06 | `require_media_compatible`, BR-Q05 rule | Implemented and tested | Driver dispositions |
| TC-IM-04 | `Threshold` semantics (*L*/255 < τ, exact) | Option defined and tested | Image conversion with Pillow `"L"` and compositing (TC-IM-11) |
| TC-IM-12 | `Threshold.from_luminance(180)` boundary | Option boundary tested | Conversion on synthetic images |
| TC-PJ-01 | `PrintOptions.copies` | Option implemented and tested | One-submission encoding |
| TC-PJ-02 | `CutMode.EACH_LABEL` | Option implemented | Encoding and hardware (BR-HW05) |
| TC-PJ-03 | `ModelCapabilities.automatic_cutting`, `require_supported` | Building blocks tested | Driver validation |
| TC-PJ-04, TC-PJ-08 | `CompressionMode`, `resolve_compression` | Implemented and tested | Encoder |
| TC-ST-01 | `PrintOutcome.SENT` with `COMPLETED` | Implemented and tested | Transports |
| TC-ST-02 | `PRINTED` only with `COMPLETED` and no error | Invariant tested | Evidence rule (BR-HW06) |
| TC-ST-03 | `PrinterError.conditions`, `PrinterCondition` | Implemented and tested | Status decoding |
| TC-ST-04 | `SubmissionState`, explicit `submission` on transport, protocol and printer errors, `PrintResult` invariants | Implemented and tested | Transports that set it correctly |
| TC-ST-05 | Pre-submission errors are `NOT_STARTED` | Implemented and tested | Driver raises them before sending |
| TC-ST-07 | `PrentError` base, chaining | Implemented and tested | — (holds for all later code) |
| TC-ST-08 | `ModelCapabilities.status_reporting` | Per-model field only | Per-transport status availability (M3) |
| TC-PK-05 | Core imports only the standard library | Tested | — |
