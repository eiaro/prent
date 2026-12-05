# Architecture

Status: **partly implemented**. The protocol-independent core domain model (issue
[#7](https://github.com/eiaro/prent/issues/7)) and the driver contract, driver registry and
`Printer` facade (issue [#9](https://github.com/eiaro/prent/issues/9)) are implemented and
tested in simulation with fake drivers. Their public API is documented in [api.md](api.md), the
driver contract in [driver-development.md](driver-development.md). Transports and drivers are
still **proposed**: they are named here to show responsibilities and boundaries, not to fix
signatures, and each will be decided in its own issue with tests.

## Goals

Prent turns a prepared image into printer commands for a selected model and media, sends them
over a selected transport, and reports the outcome honestly. It must:

- support several manufacturers and command languages without the core knowing any of them;
- describe model differences as explicit capabilities, never as manufacturer-wide assumptions;
- produce deterministic bytes that can be tested without hardware;
- never claim a label was printed without evidence, and never retry an ambiguous submission.

## Layers

```text
            ┌──────────────────────────────────────────────┐
            │ 1. Public SDK and domain model (prent.core)  │
            │    Printer facade, capabilities, media,      │
            │    job options, outcomes, status, errors,    │
            │    driver registry                           │
            └──────────────▲───────────────▲───────────────┘
                           │ depends on    │ depends on
       ┌───────────────────┴───┐      ┌────┴────────────────────────┐
       │ 2. Drivers            │ uses │ 3. Transports               │
       │ prent.drivers.brother │─────▶│ prent.transports            │
       │ (later: zebra, …)     │      │ tcp, usb, device, mock      │
       └───────────────────────┘      └─────────────────────────────┘
       4. Optional discovery and diagnostics (driver-specific, later)
```

Dependency rules:

| From | May import | Must not import |
|---|---|---|
| `prent.core` | standard library | drivers, transports' optional dependencies |
| `prent.transports` | `prent.core` | drivers; any printer command logic |
| `prent.drivers.<x>` | `prent.core`, `prent.transports` (interfaces) | other drivers |
| Third-party drivers | public `prent` API | private modules |

`import prent` must succeed with no hardware, no privileges and no optional dependencies
installed. Unit tests enforce that `usb`, `PIL` and `serial` are not imported, and that
`prent.core` imports only the standard library and other `prent.core` modules.

## Responsibilities

### Core (`prent.core`)

Implemented (issue #7): configuration, capabilities, media, geometry, job options, outcomes and
errors, as immutable, validated types. Implemented (issue #9): the driver contract, the driver
registry and the `Printer` facade. See [api.md](api.md).

Modules: `support` (three-state `Support`), `capabilities`, `geometry` (resolution, rounding,
printable area), `media`, `jobs` (options, compression, threshold, result), `outcomes` (outcome
and submission enums), `status` (printer conditions and status), `config`, `exceptions`,
`driver` (driver protocol, print target, prepared job), `registry` (explicit registration and
entry points) and `printer` (facade and enumeration). `support` and `outcomes` have no imports,
so that the exception hierarchy can use them without import cycles. The core imports only the
standard library; `registry` uses `importlib.metadata` for entry points.

- **Configuration** — driver, model, connection identifier, media; validated at construction.
- **Capabilities** — per model: resolution (x/y), printable width in dots, min/max length,
  continuous/die-cut, sensing, cutting, two-colour, compression, status reporting, native
  copies, supported transports, quality modes. Each is *supported*, *unsupported* or
  *unknown*; unknown is never treated as supported. Capabilities are added only when a real
  driver needs them.
- **Media** — stable identifier, physical size in millimetres, continuous vs die-cut vs round,
  colours. Printable raster area is per model *and* media (`PrintableArea`, in dots), supplied
  by the driver. Margins, feed and sensor needs are not modelled yet. No global DPI:
  conversion to dots takes the printer's resolution and an explicit rounding rule.
- **Model/media compatibility** — supported combinations are accepted; unsupported and unknown
  combinations are rejected (BR-Q05 decision, below).
- **Job options** — copies, cut behaviour, threshold and compression preference are
  implemented. Rotation, quality, dithering, colour mode and cut-at-end are deferred to their
  own issues (decision 18). Drivers reject what the model cannot do; nothing is silently
  ignored.
- **Outcomes** — `sent`, `printed`, `failed`, `unknown`, with preserved error context and an
  explicit submission state (`not_started`, `interrupted`, `completed`) that tells whether the
  job may have reached the printer.
- **Errors** — one hierarchy rooted at `PrentError`, keeping transport failures and printer
  status errors distinguishable (AGENTS.md §15).
- **Registry** — explicit registration (tests, embedded use) plus discovery via the
  `prent.drivers` entry-point group; plugins imported lazily; deterministic order; duplicate
  identifiers are an error; missing, broken and incompatible plugins raise distinct errors
  (decisions 24, 25).
- **Printer facade** — validates the configuration with the driver at construction without
  touching hardware, exposes the target geometry and capabilities, separates preparation from
  submission and normalises execution outcomes (decisions 26 to 29).

### Drivers (`prent.drivers.*`)

A driver owns everything printer-specific: models and their capabilities, supported media,
option validation, image preparation, command encoding, job execution, status interpretation
and error translation. The contract allows both a stateless "encode then write" flow and a
stateful exchange (query status, send, read status) inside one `submit` call, because printer
languages differ. A driver identifier names a command-language implementation, not a
manufacturer (decision 22). The contract is in [driver-development.md](driver-development.md).

Encoding is a pure function of (image, model, media, options) → bytes. Execution is the only
part that touches a transport. Preview and print share the same preparation code so a preview
shows exactly what will be printed.

### Transports (`prent.transports`)

Byte pipes with explicit lifecycle and timeouts. They report what they can do (write-only vs
bidirectional, timeouts, discovery, persistence, status availability), detect and report
partial writes, and never reconnect-and-resend after a submission may have started. USB
interface/endpoint selection is supplied by the driver, not hard-coded in the transport.

Connection identifiers keep the conventions Tusj already uses:

```text
tcp://192.168.1.100:9100
usb://0x04f9:0x209d
usb://0x04f9:0x209d/SERIALNUMBER
file:///dev/usb/lp0
```

## Planned module layout

The target layout is in AGENTS.md §5. Modules are created when an issue needs them; the
scaffold deliberately contains only `prent/__init__.py` and `prent/py.typed`.

## Dependencies

| Dependency | Use | Kind | Status |
|---|---|---|---|
| Pillow | image input and conversion | runtime | planned for M4 (or M2 if the job model needs it) |
| PyUSB | USB transport | optional extra `usb` | planned for M3 |

Each new dependency needs a technical justification, licence review, maintenance assessment
and compatibility review before it is added (AGENTS.md §16).

## Architectural decisions

| # | Decision | Status |
|---|---|---|
| 1 | `src/` layout, Hatchling, version single-sourced from `prent/__init__.py` | Adopted (M0) |
| 2 | Python ≥ 3.11; CI on 3.11–3.14, Linux amd64/arm64, Windows, macOS | Adopted (M0) |
| 3 | mypy `strict`; Ruff lint + format including security rules; line length 100 | Adopted (M0) |
| 4 | uv manages development; dev tools in a PEP 735 `dev` group; `uv.lock` committed and CI uses `--locked`. Published library stays installable with plain pip | Adopted (M0) |
| 5 | Synchronous API first; no asyncio without an approved requirement | Implemented (#9): the facade and driver contract are synchronous |
| 6 | Drivers discovered via `prent.drivers` entry points plus explicit registration | Implemented (#9), detailed in decision 24 |
| 7 | Composition: `Printer` holds a driver and a transport; no inheritance tree of printers | Revised in #9 (decision 26): `Printer` holds a driver and a target; the driver opens its transport per operation. No inheritance tree |
| 8 | Command language is a driver concern, separate from manufacturer, so one model may expose several languages later | Implemented (#9), detailed in decision 22 |
| 9 | Preserve Tusj model and media identifier names; derive all specifications from manufacturer documentation (see provenance.md) | Adopted |
| 10 | Captured protocol traffic allowed as fixtures with documented origin, method, rights, model and firmware | Adopted |
| 11 | Core domain objects are frozen dataclasses validated at construction; invalid values raise `PrentError` subclasses, never silently corrected | Adopted (#7) |
| 12 | Three-state capabilities (`Support`) default to `UNKNOWN`; `UNKNOWN` is never treated as supported | Adopted (#7) |
| 13 | Physical dimensions in millimetres as exact `Fraction`s; raster dimensions in integer dots; independent horizontal (across the head) and vertical (along the feed) resolution; rounding is always an explicit argument | Adopted (#7) |
| 14 | Every `PrentError` has a `submission` state: fixed `NOT_STARTED` for validation errors, mandatory for transport, protocol and printer errors. `PrintResult` enforces which outcomes are possible for each submission state | Adopted (#7) |
| 15 | Model/media compatibility (BR-Q05): supported accepted, unsupported rejected, unknown rejected by default. No override in v0.1.0. A future explicit override must never bypass known physical constraints or missing critical protocol parameters | Adopted (maintainer decision, 2026-12-05, #7) |
| 16 | Threshold held as an exact `Fraction`, black when *L*/255 < τ, evaluated in integer arithmetic so that boundaries such as 180/255 are exact | Adopted (#7) |
| 17 | The connection error is named `TransportConnectionError`, not `ConnectionError`, to avoid shadowing the built-in | Adopted (maintainer decision, 2026-12-05, #7) |
| 18 | Approved defaults: threshold τ = 1/2 exactly; cut mode `NONE`. The Tusj-compatible threshold is exactly 180/255, and Tusj requests `EACH_LABEL` explicitly. Cut-at-end, rotation, dithering, colour mode and quality are deferred to their own implementation issues | Adopted (maintainer decision, 2026-12-05, #7) |
| 19 | Invalid or inconsistent `PrintResult` construction raises `InvalidPrintResultError` (a `PrentError` and a `ValueError`): it is a programming error, not an operational printer failure | Adopted (maintainer decision, 2026-12-05, #7) |
| 20 | Print execution contract direction (below). Recorded for the driver contract issue; not implemented in #7 | Adopted as direction (maintainer decision, 2026-12-05, #7) |
| 21 | Feed and margin (below). TC-MD-02 stays open for the driver and media issues | Adopted (maintainer decision, 2026-12-05, #7) |
| 22 | The driver contract is one structural `typing.Protocol` (`prent.Driver`), not an abstract base class. A driver identifier names a command-language implementation, not a manufacturer | Adopted (maintainer decision, 2026-12-05, #9) |
| 23 | Driver contract versioning: an integer `DRIVER_CONTRACT_VERSION` (now 1). Before v1.0.0 a driver must declare exactly this version | Adopted (maintainer decision, 2026-12-05, #9) |
| 24 | Registry rules (below). Invalid entry-point identifiers are skipped with an actionable warning | Adopted (maintainer decision, 2026-12-05, #9) |
| 25 | A lazily created, lock-protected, process-wide default registry of installed plugins, used when no registry is passed; explicit registry injection is always available | Adopted (maintainer decision, 2026-12-05, #9) |
| 26 | `Printer` resolves driver, model and media at construction, holds no connection and no mutable state, and lets the driver open a connection per hardware operation. The transport contract is left to M3 | Adopted (maintainer decision, 2026-12-05, #9) |
| 27 | Prepared-job ownership (below) | Adopted (maintainer decision, 2026-12-05, #9) |
| 28 | Execution normalisation in the facade (below), implementing decision 20 | Adopted (maintainer decision, 2026-12-05, #9) |
| 29 | `PRINTED` from a driver is accepted only for a model whose `status_reporting` is `SUPPORTED`; otherwise `DriverContractError` | Adopted (maintainer decision, 2026-12-05, #9) |
| 30 | `PrintResult` keeps storing the exception object for now; its shallow immutability is a documented known API limitation (below) | Adopted (maintainer decision, 2026-12-05, #9) |
| 31 | Driver identifiers are protocol-oriented (below). The Brother QL raster driver will be `brother_ql_raster` | Adopted (maintainer decision, 2026-12-05, #9) |
| 32 | Prepared-job integrity: the payload is exactly `bytes` and is the only input to submission; the preview image is a new object (below) | Adopted (maintainer decision, 2026-12-05, #9) |

### Print execution contract (decision 20)

Direction recorded in #7, implemented in #9 by the driver contract and the facade (decision 28).

- Validation, configuration, preparation and connection failures known to occur **before**
  physical submission may raise `PrentError` subclasses. Their `submission` is `NOT_STARTED`.
- Expected operational failures **after** physical submission may have begun should normally
  **return** a structured `PrintResult` (outcome `failed` or `unknown`), not raise.
- Structured error details (for example `PrinterError.conditions`) and the submission state are
  preserved.
- A failed multi-copy job does not necessarily mean that no labels were printed.
- Physical completion (`printed`) is never claimed without sufficient printer evidence.
- Ambiguous submissions are never retransmitted automatically.
- Programming errors are not converted into operational printer failures. They propagate as
  exceptions (for example `InvalidPrintResultError`, `TypeError`).

### Feed and margin (decision 21)

- `Media` describes physical media properties.
- Model capabilities and profiles describe printer-specific constraints.
- Print options may express requested feed or margin behaviour.
- The driver resolves and validates the effective geometry.
- Prepared job geometry reflects the actual intended output.

There is no universal feed-margin field. Such a field would conflate different printer
mechanisms: for example, a configurable margin on continuous tape versus a fixed length offset
on die-cut labels (D4-FEED). TC-MD-02 stays open for the driver and media implementation
issues.

### Registry (decision 24)

- Two sources only: explicit registration of a driver object, and entry points in the
  `prent.drivers` group. No filesystem scanning, remote discovery or installation.
- The entry-point name is the driver identifier. The object reference is a zero-argument
  callable that returns the driver. It is imported when the identifier is first requested, not
  when drivers are listed.
- Every identifier has exactly one source. Explicit registration that collides with another
  registration or an entry point is rejected at once. Entry points with the same name but
  different object references raise `DuplicateDriverError` when that identifier is requested;
  other drivers are unaffected. Identical name and reference pairs count once.
- Errors are distinct: `DriverNotFoundError` (nothing provides it), `DriverLoadError` (import or
  factory failed; cause chained), `IncompatibleDriverError` (contract version, members or
  identifier wrong), `DuplicateDriverError`.
- Members are checked statically (`inspect.getattr_static`), so that no plugin property runs
  during the structural check on any supported Python version.
- Loaded drivers are cached per registry; failed loads are not. Lookups are thread-safe.
- Entry-point names that are not valid identifiers are skipped with a warning on the
  `prent.core.registry` logger, because no configuration could select them. The warning names
  the entry point (name and object reference) and the identifier rule it breaks, so that the
  plugin author can rename it.

### Driver identifiers (decision 31)

Driver identifiers name the printer command language or protocol a driver implements, not the
manufacturer. The Brother QL raster driver will be registered as `brother_ql_raster`.

Possible future identifiers include `zpl`, `epl`, `ipl`, `fingerprint`, `tspl`, `brother_escp`
and `brother_ptemplate`. They are recorded to illustrate the naming rule only: none of these
drivers is registered or implemented, and none is reserved by code.

Tusj's existing configuration value `brother_ql` is a Tusj key. Mapping it to
`brother_ql_raster` belongs to the Tusj integration layer, not to Prent (AGENTS.md §18).

### Prepared-job ownership (decision 27)

- `Driver.resolve` returns a `PrintTarget`: driver identifier, model profile (with capabilities
  and resolution), media and printable area. Targets compare by value.
- `Driver.prepare` returns a `PreparedJob` bound to that target and the options. It holds the
  effective geometry, the exact prepared image (for previews) and the driver's encoded payload.
  Prepared jobs compare by identity.
- The facade refuses to prepare a `PreparedJob` again (`PreparedJobError`), and refuses to
  submit a job whose target differs from the printer's (`PreparedJobError`, naming the
  difference). Equal targets are compatible, so a job prepared by one `Printer` can be printed
  by another with the same configuration, for example in a later request.
- `Printer.print` takes only a `PreparedJob` and uses its options. `print_image` prepares and
  prints in one call.
- The core cannot stop a caller from passing `job.image` back to `print_image`; that would
  prepare it again. The documentation says to print the job instead.

### Prepared-job integrity (decision 32)

- `PreparedJob.payload` is the complete encoded job and must be exactly `bytes`. `bytearray`,
  `memoryview`, `bytes` subclasses and other types are rejected when the job is constructed
  (`ConfigurationError`). Its content therefore cannot change after preparation.
- The payload is authoritative: `Driver.submit` transmits it and never reads `job.image`,
  prepares or encodes again. Changing the caller's original image after `prepare`, or changing
  the preview image, does not change what is printed.
- `job.image` is for previews only. It must be a new object, not the caller's input; the facade
  rejects a driver that returns the input object (`DriverContractError`, `NOT_STARTED`). It may
  be a mutable type such as a Pillow image.
- Immutability is **shallow** for the job object and **deep** for the payload. The job's
  fields cannot be reassigned and the payload content cannot change, but a mutable preview image
  can be changed in place, which changes only the preview.
- The prepared job stays bound to its target and options (decision 27).

### Execution normalisation (decision 28)

`Printer.print` hands a job to the driver exactly once, then:

| Driver behaviour | Facade result |
|---|---|
| Returns a `PrintResult` with `INTERRUPTED` or `COMPLETED` submission | Returned unchanged (subject to decision 29) |
| Returns `FAILED` with `NOT_STARTED` | The result's error is raised |
| Raises a `PrentError` with `NOT_STARTED` | Propagates |
| Raises `TransportError`, `ProtocolError` or `PrinterError` with `INTERRUPTED` or `COMPLETED` | Returned as a result: `FAILED` for `PrinterError`, `UNKNOWN` otherwise |
| Raises `InvalidPrintResultError` | `DriverContractError(submission=INTERRUPTED)`, chained |
| Returns something other than a `PrintResult` | `DriverContractError(submission=INTERRUPTED)` |
| Raises any other exception | Propagates unchanged |

`InvalidPrintResultError` carries `NOT_STARTED` because it is normally raised before anything is
sent. Inside `submit` that state cannot be trusted, so it is not passed on as a pre-submission
error. `DriverContractError` is a `PrentError` with an explicit submission state, so an
application that handles `PrentError` by its `submission` treats a driver defect during
submission as "may have printed" and does not retry. Other programming errors keep their own
type, as decision 20 requires.

A programming exception that propagates from `submit` (for example `TypeError`) says nothing
about the physical outcome. The driver had already been asked to transmit the job, so the
exception does **not** establish that nothing was printed. Applications should treat it as an
unknown outcome and must not retry automatically. Prent never retries.

Per-copy outcome reporting is out of scope for contract version 1. A failed multi-copy job
reports `may_have_printed` from its submission state.

### Exception objects in `PrintResult` (decision 30)

`PrintResult` is a frozen dataclass, but the exception it stores is a mutable object: Python
sets `__traceback__`, `__context__` and `__cause__` when it is raised, and code may add notes or
attributes. The freeze is therefore shallow. Keeping the exception object is still the right
choice for v0.1.0:

- it preserves the exception type for `isinstance` checks, chaining and structured details such
  as `PrinterError.conditions`, which a copy or a string would lose;
- `PrentError` subclasses set their fields once in `__init__`, and Prent never changes them
  afterwards;
- equality and hashing of a result follow the identity of its error, which is correct: two
  separate failures are not the same result.

This is a **known API limitation** (maintainer decision, 2026-12-05): the result is immutable,
the stored exception is not. Consequences, documented in [api.md](api.md): do not mutate the
stored error; a stored error
keeps its traceback (and the frames it references) alive as long as the result; re-raising it
updates its traceback. No refactoring is planned. A serialisable error summary can be added
later if an application needs one.

## Open questions

- How Tusj's preview geometry maps onto the media model: the required media properties are
  recorded in [tusj-compatibility.md](tusj-compatibility.md) (§5, TC-MD-01 to TC-MD-06). Their
  values still depend on issue #4.
- How TC-MD-02 (feed before and after an endless label) is exposed: per decision 21 it must not
  be a universal field. It may become driver-specific information on the target or the prepared
  job when the Brother driver needs it.
- Connection and operation timeouts (TC-CN-08) are not part of driver contract version 1. They
  belong to the transport contract (M3) and may add an argument to the hardware operations.

Resolved in #9: the driver contract is a protocol class (decision 22), `Printer` validates the
media at construction (decision 26), and the Brother QL raster driver identifier is
`brother_ql_raster` (decision 31).
