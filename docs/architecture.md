# Architecture

Status: **partly implemented**. The protocol-independent core domain model (issue
[#7](https://github.com/eiaro/prent/issues/7)) and the driver contract, driver registry and
`Printer` facade (issue [#9](https://github.com/eiaro/prent/issues/9)) are implemented and
tested in simulation with fake drivers. The transport contract, connection parsing, job
transmission tracking and the mock transport (issue
[#11](https://github.com/eiaro/prent/issues/11)) are implemented and tested in simulation. Their
public API is documented in [api.md](api.md), the driver contract in
[driver-development.md](driver-development.md) and the transport contract in
[transport-development.md](transport-development.md). The TCP, Linux device-file and USB
transports are implemented (issues #13, #15, #17). The Brother QL raster model and media
catalogue is implemented as data (issue [#19](https://github.com/eiaro/prent/issues/19),
decisions 45 to 47). Monochrome image preparation (`prent.imaging`, optional Pillow) and Brother
geometry validation and padding are implemented (issue
[#21](https://github.com/eiaro/prent/issues/21), decisions 48 and 49). Uncompressed Brother QL
raster encoding with explicit orientation hypotheses and BR-HW01 diagnostics is implemented
(issue [#23](https://github.com/eiaro/prent/issues/23), decision 50, proposed). The production
`brother_ql_raster` driver composes these parts and is registered as an entry point (issue
[#41](https://github.com/eiaro/prent/issues/41), decision 57); it is tested in simulation and
does not yet decode printer status.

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
       │ prent.drivers.        │─────▶│ prent.transports            │
       │   brother_ql_raster   │      │ tcp, usb, device, mock      │
       │ (later: zebra, …)     │      │                             │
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
`prent.core` imports only the standard library and other `prent.core` modules. The USB
transport imports the optional PyUSB package only when a USB transport is constructed
(decision 44).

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
- **Job options** — copies, cut behaviour (each label, every *n* labels, end of job),
  threshold, compression preference, speed or quality priority and a requested feed margin are
  implemented (the last four in #41, decision 57). Rotation, dithering and colour mode are
  deferred to their own issues (decision 18). Drivers reject what the model cannot do; nothing
  is silently ignored.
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

Implemented (issue #19): `prent.drivers.brother_ql_raster`, the factual model and media
catalogue for the future `brother_ql_raster` driver (decisions 45 to 47). Modules: `identifiers`
(the 19-model and 28-media compatibility inventory with its documentation status), `media`
(physical media in millimetres), `geometry` (documented dot geometry per head family),
`models` (core `ModelProfile` plus Brother protocol parameters), `catalog` (lookups and
model/media validation) and `evidence` (`Unresolved`). It imports only the standard library and
`prent.core`. See [api.md](api.md#brother-ql-raster-catalogue).

Implemented (issue #21): `prent.imaging`, the printer-independent monochrome conversion of a
Pillow image (decision 48), and `prent.drivers.brother_ql_raster.preparation`, which validates
an image against the documented Brother geometry, pads short continuous labels and returns a
`PreparedImage` (decision 49). The Brother package now also imports `prent.imaging`. There is
still no driver class, no registration, no encoding, status decoding or execution. See
[api.md](api.md#image-preparation).

Implemented (issue #23): `commands` (documented raster commands as byte primitives), `raster`
(full-head raster lines under an explicit `RasterOrientation` hypothesis), `job` (framing of
one uncompressed, single-page job on continuous media, per model) and `diagnostics`
(asymmetric BR-HW01 test patterns and identified payloads), all in the Brother package
(decision 50). The encoder is pure: it reads a `PreparedImage`, returns `bytes`, and imports no
transport. There is still no driver class, no registration, no production orientation, no
status decoding and no execution. See [api.md](api.md#brother-ql-raster-encoding).

```text
encode_prepared_image(prepared, RasterJobSettings(orientation=H, cutter=..., printer_recovery=...))
  ├─ _check_job(...)               continuous, black-only, margin range, cutter commands
  ├─ raster_rows(prepared)         logical rows, 1 black / 0 white; no threshold, no padding
  ├─ pack_raster_line(row, H)      90 bytes: margins blank, print area placed under H
  └─ job framing                   invalidate, ESC @, [ESC i a], [ESC i !], ESC i z, ESC i M,
                                   [ESC i A], ESC i K, ESC i d, [M 00], g lines, 1A
diagnostic_payload(model, media, pattern, orientation=H, ...)
  └─ pattern rows → encode_raster_job(...)   the same encoder; nothing is sent
```

```text
prepare_image(image, resolve(model, media), threshold=...)
  ├─ check_image(image)            prent.imaging: type, mode, frames, not empty
  ├─ _target_length(...)           Brother geometry: width, die-cut length, continuous max/min
  ├─ to_monochrome(image, τ)       prent.imaging: alpha over white → "L" → lookup table → "1"
  ├─ pad_centred(..., minimum)     prent.imaging: centred in white rows, if short
  └─ PreparedImage                 own copy of the pixels; geometry; to_image() for previews
```

### Transports (`prent.transports`)

Implemented (issue #11): the contract, connection parsing, job transmission tracking and a mock
transport. Implemented (issue #13): the TCP transport, module `tcp` (decision 41).
Implemented (issue #15): the Linux device-file transport, module `device_file` (decision 42).
Implemented (issue #17): the USB transport over optional PyUSB, module `usb` (decisions 43
and 44).
The contract is in [transport-development.md](transport-development.md).

Byte pipes with an explicit, single-use lifecycle and per-operation timeouts. They report what
they can do (`reading`, `timeouts`), report partial writes and partial reads, and never
reconnect or resend. They know no manufacturer, model, media or command language. The USB
transport selects its interface and endpoints from standard USB Printer Class descriptors, with
no manufacturer rules (decision 44; this replaces the earlier plan of driver-supplied
selection).

Modules: `base` (the `Transport` and `ReadableTransport` protocols, `TransportCapabilities`,
`TransportTimeouts`, the `TransportFactory` protocol, `require_readable`), `connection`
(`parse_connection` and the typed addresses), `transmission` (`Transmission`, the job-level
tracker), `tcp` (`TcpTransport`, `tcp_transport_factory`), `device_file`
(`DeviceFileTransport`, `device_file_transport_factory`), `usb` (`UsbTransport`,
`usb_transport_factory`) and `mock` (the scriptable mock transport and factory).
`prent.transports` imports only the standard library and `prent.core`, apart from the lazy
import of the optional PyUSB package in `usb`; the core never imports it.

```text
Printer.print(job)                      prent.core: hands the job to the driver once
  └─ driver.submit(job, connection)     the driver owns the connection lifecycle
       ├─ parse_connection(connection)  pure; ConfigurationError, NOT_STARTED
       ├─ factory(address, timeouts)    no I/O; injected into the driver
       ├─ Transmission(transport, payload)
       └─ with transport:               open → send / read → close (single use)
            transmission.send()         job state: NOT_STARTED / INTERRUPTED / COMPLETED
            transmission.read(n)        read failures keep the job state
```

Connection identifiers keep the conventions Tusj already uses:

```text
tcp://192.168.1.100:9100
tcp://printer.example.local          (port 9100)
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
| Pillow (`pillow>=10.4.0`, MIT-CMU) | image input and monochrome conversion | optional extra `image` | added in #21 (decision 48); also in the `dev` group so tests use the real Pillow API |
| PyUSB (`pyusb>=1.2.1`, BSD-3-Clause) | USB transport | optional extra `usb` | added in #17 (decision 44); also in the `dev` group so tests check the real API |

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
| 33 | The transport contract is two structural protocols, `Transport` (write) and `ReadableTransport` (adds `read`), in `prent.transports`, which depends only on the core. Reading is optional; `TransportCapabilities.reading` says whether it may be used. Transport names are imported from `prent.transports`, not re-exported from `prent`. Capabilities are constant for a transport's lifetime, except as amended by decision 43 | Adopted (maintainer decision, 2026-12-05, #11); amended by decision 43 (#17) |
| 34 | Transports are single-use: open once, close once, never reopen. `close` is idempotent; `__exit__` never replaces a propagating exception with a close error, it adds a note (below) | Adopted (maintainer decision, 2026-12-05, #11) |
| 35 | Transport errors state the **connection's** submission state: `NOT_STARTED` only when zero transfer on the connection is established, otherwise `INTERRUPTED`, never `COMPLETED` (below) | Adopted (maintainer decision, 2026-12-05, #11) |
| 36 | Job-level submission state is kept by `Transmission`, a driver-side helper: partial writes are continued, a failed transmission is never resumed, reads never change the job state, transport contract violations raise `TransportContractError` and count as ambiguous (below) | Adopted (maintainer decision, 2026-12-05, #11) |
| 37 | Timeouts are per operation (`connect`, `write` as a stall limit, `read`), finite and positive, defaulting to 5 s, 10 s and 5 s. Drivers receive a transport factory and timeouts at construction (dependency injection); driver contract version 1 is unchanged (below) | Adopted (maintainer decision, 2026-12-05, #11) |
| 38 | Connection parsing accepts Tusj's forms, verbatim, including `tcp://HOST:` as the default port; three lenient Tusj cases are rejected as approved exceptions to TC-CN-04 (below) | Adopted (maintainer decision, 2026-12-05, #11) |
| 39 | The mock transport ships in the wheel as `prent.transports.mock`, a public test helper (TC-PK-06) | Adopted (maintainer decision, 2026-12-05, #11) |
| 40 | The driver, not the `Printer` facade, parses the connection string, because the core must not import transports and a future driver may accept other schemes. An invalid connection string is therefore detected at the first hardware operation, still before anything is sent | Adopted (maintainer decision, 2026-12-05, #11) |
| 41 | TCP transport (below): standard-library sockets, one `send()` per `write()`, a shared connect deadline across resolved addresses, unbounded name resolution for host names reported as `timeouts=UNSUPPORTED`, `NOT_STARTED` only before the first `send()` call | Adopted (issue #13, 2026-12-05) |
| 42 | Linux device-file transport (below): Linux only, rejected elsewhere at construction; one non-blocking write-only descriptor from `os.open()`; `os.write()` with `poll()` readiness waits inside one deadline per `write()`; `EAGAIN` keeps the connection's state; `reading` and `timeouts` `UNSUPPORTED` | Adopted (maintainer decision before implementation, 2026-12-05, #15) |
| 43 | One-way refinement of `TransportCapabilities.reading` (below): `UNKNOWN` may become `SUPPORTED` or `UNSUPPORTED` exactly once, when `open()` succeeds; a new immutable snapshot replaces the old one; a failed `open()` publishes nothing; the value is kept after `close()`; `timeouts` never changes. Driver contract version 1 unchanged | Adopted (maintainer decision, 2026-12-05, #17) |
| 44 | USB transport over optional PyUSB (below): `prent[usb]`, lazy import, enumeration and exact serial selection in `open()`, ambiguity rejected, raw USB Printer Class interface chosen from descriptors, only the selected interface claimed, kernel driver restored only if this transport detached it, bounded bulk transfers, `timeouts=UNSUPPORTED`, `INTERRUPTED` from the first bulk OUT transfer | Adopted (maintainer decision before implementation, 2026-12-05, #17) |
| 45 | Brother QL raster package (below): `prent.drivers.brother_ql_raster` holds factual model and media data, separate from future encoding and execution; no `Driver` is implemented or registered until printing works. The package name follows the driver identifier (decision 31) instead of the `drivers/brother/` path first suggested in AGENTS.md §5 (now aligned) | Adopted (maintainer approval, 2026-12-05, #21); implemented in #19 within D19-SCOPE and D19-GEO |
| 46 | Identifier dispositions (below): the complete inventory with `IMPLEMENTED`, `DOCUMENTED` and `UNDOCUMENTED` statuses; known identifiers never raise `UnknownModelError` or `UnknownMediaError`; a media listed but not implemented is an `UNKNOWN` combination | Adopted (maintainer approval, 2026-12-05, #21); implemented in #19 within D19-IDS and D7-Q05 |
| 47 | Brother geometry and parameters (below): nominal physical sizes in `Media`; documented dots per head family; `max_print_width_dots` is the head's pin count; Brother protocol parameters in the Brother package; unresolved values as `Unresolved`; margin names kept without orientation | Adopted (maintainer approval, 2026-12-05, #21); implemented in #19 within D19-GEO |
| 48 | Monochrome conversion (below): Pillow `>=10.4.0` as the optional extra `prent[image]`, imported lazily and never by `prent.core`; reusable conversion in `prent.imaging`, separate from driver geometry; documented modes only; alpha composited over white, Pillow `"L"` luma, the exact `Threshold` rule as a lookup table, mode `"1"` output, no dithering, no resizing, rotation or cropping | Adopted (maintainer decision before implementation, 2026-12-05, #21); implementation approved in the PR #22 review |
| 49 | Brother image preparation (below): the image width must equal the printable width; die-cut length must equal the printable length; continuous length above the maximum is rejected and below the minimum centred in white padding (odd extra row at the bottom), as Tusj does (amended 2026-12-05 in #21; first specified as bottom padding); the result is a `PreparedImage` that owns its pixels and is the authoritative logical content for preview and encoding; no head alignment or byte order (BR-HW01); BR-C07 does not block preparation; no `PreparedJob` and no driver registration; driver contract version 1 unchanged | Adopted (maintainer decision before implementation, 2026-12-05, #21); padding amended and implementation approved in the PR #22 review |
| 50 | Brother raster encoding and orientation diagnostics (below): pure command primitives, full-head lines and per-model single-page framing in the Brother package; orientation as one of eight named, explicit `RasterOrientation` hypotheses with no default; printer-recovery flag and cutter commands as explicit settings; continuous media only; BR-HW01 payloads built with the production encoder; no compression, two-colour, high resolution, multi-page, `PreparedJob` or driver registration | Adopted (maintainer decision, 2026-12-05, #23); amended by decision 51 |
| 53 | PackBits compression (below): `RasterJobSettings.compression` (`CompressionMode`, `DISABLED` by default) resolved against the model's `compression` capability (D4-CMP); `M 02`, per-line PackBits in `compression.py` and `Z` for blank lines; required compression rejected before any byte where support is not `SUPPORTED` | Introduced in issue #33; subject to maintainer review of its pull request |
| 54 | Die-cut and round label encoding (below): a fixed-length page with `ESC i z` type `0Bh`, width, length and their validity flags, exactly the printable length in lines, and `ESC i d` 0, the only margin accepted; `ESC i z` sizes as the official drivers send them (D35-LEN); all 12 catalogued models (D35-FEED), with a rejection kept for any `Unresolved` die-cut margin; continuous output byte-identical | Introduced in issue #35; subject to maintainer review of its pull request |
| 55 | Multi-page jobs and copies (below): `encode_prepared_images` and `encode_raster_labels` encode *L* labels with *c* copies as *L* × *c* pages of one job; initialisation once, every page with its own control codes (`ESC i z` n9 0 then 1), `0C` between pages and `1A` at the end; copies are repeated raster data in label-major order (`AABBCC`), each label packed once (D27-COPY); one model and media per job; the cut interval counts expanded pages; single-page output byte-identical | Introduced in issue #37; subject to maintainer review of its pull request |
| 56 | Speed and quality priority (below): a protocol-independent `PrintPriority` (`SPEED`, `QUALITY`) and a three-state `ModelCapabilities.quality_priority` in the core; `RasterJobSettings.priority`, `SPEED` by default, sets bit 6 (`40h`) of `ESC i z` n1 on every page for `QUALITY` and changes nothing else; quality rejected before any byte where the capability is not `SUPPORTED`; all 12 catalogued models supported; independent of resolution | Introduced in issue #39; subject to maintainer review of its pull request |
| 57 | Production Brother QL driver (below): `BrotherQLRasterDriver` registered as the `prent.drivers` entry point `brother_ql_raster`; composes catalogue, preparation, encoder and transports without new protocol logic; `PrintOptions` gains `priority`, `cut_interval`, `feed_margin_dots` and the cut modes `INTERVAL` and `END_OF_JOB`, all additive; one image or a sequence of images per job; one transmission, `SENT` on completion, no status read; `default_transport_factory` in `prent.transports` | Introduced in issue #41; subject to maintainer review of its pull request |
| 58 | Brother QL status and outcome verification (below): status read over USB only; `ESC i S` before each USB job, with everything queued before its reply discarded; printer errors before the job raised `NOT_STARTED`, after it `FAILED`; completion evidence per page counted from the payload, `PRINTED` only for models verified by BR-HW06 (none); bounded waits; a broken status channel `UNKNOWN`. Core: additive `PrinterStatus` fields, `StatusCapabilities`, `Printer.status_capabilities()` through an optional driver member; driver contract version 1 unchanged | Introduced in issue #43; subject to maintainer review of its pull request |
| 51 | Explicit no compression (below): where the model's reference defines `M` (QL-820NWB), every raster job sends `M 00` after `ESC i d`, because neither `M` nor `ESC @` documents the compression mode after initialisation; recorded per model as `RasterCommandSet.select_compression` | Adopted (maintainer decision, 2026-12-06, #25) |
| 59 | Status during job transmission (below): an optional `PollableTransport` protocol (`poll(max_bytes, timeout)`, `b""` when nothing arrived) implemented by the USB and mock transports, with `Transmission.poll` and `can_poll`; over USB the Brother driver writes a monitored job in consecutive parts of at most 16 KiB and reads status between them, in order; a printer error read between parts stops the transmission (`FAILED`, `INTERRUPTED`); a broken status channel stops only the reading (`UNKNOWN`, `COMPLETED`). Single-threaded; no retry; payload, TCP and device-file behaviour and driver contract version 1 unchanged | Introduced in issue #47; subject to maintainer review of its pull request and to physical retesting |
| 60 | QL-700 completion qualified over USB (issue #49): `COMPLETION_VERIFIED_MODELS = {"QL-700"}`, so complete, consistent evidence without an error is `PRINTED` and effective `completion` is `SUPPORTED` for QL-700 over USB. Evidence rule, waits, error handling and every other model and transport unchanged; incomplete or surplus evidence `SENT`, errors `FAILED`, a broken channel `UNKNOWN`. Physical basis: issue #25/#47 runs and the smoke test PASS of 2026-12-07 (hardware-verification.md); fault injection not repeated | Maintainer decision in issue #49; subject to review of its pull request |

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

### Transport lifecycle (decision 34)

- A transport object serves one connection. Construction (by a `TransportFactory`) performs no
  I/O. `open()` establishes the connection; if it fails, the transport holds nothing and counts
  as closed.
- `open()` a second time, or after `close()`, raises `RuntimeError`. A closed transport cannot
  reconnect, so a reconnect-and-resend cannot happen by accident inside a transport (TC-CN-09).
  Each hardware operation creates a new transport (decision 26).
- `close()` is idempotent and does not transmit: writes are not buffered in user space.
- `with transport:` opens and closes. If an exception is propagating and closing also fails, the
  close error is added as a note to the propagating exception. Replacing it would lose the
  original error's type and submission state.

### Connection-scoped transport errors (decision 35)

A transport cannot tell job bytes from other bytes, and an error that escapes a driver
unclassified is handled by the facade as it stands. Transport errors therefore describe the
connection: `NOT_STARTED` only when the transport establishes that no byte written on this
connection, including by the failing call, can have been transferred; otherwise `INTERRUPTED`.
A transport never reports `COMPLETED`.

The alternative, errors that describe only the failing call, is more precise but unsafe by
default: a driver that writes a job in two calls and lets a "nothing sent by this call" error
escape would make a half-sent job look `NOT_STARTED`, and an application might print it again.

Cost: if a driver writes other bytes before the job on the same connection (for example a status
request), and the job's first write then fails with zero transfer established, the
connection-scoped `submission` says `INTERRUPTED` although the job cannot have printed.

*Amended in issue #43 (decision 58).* The Brother driver needs exactly that case, so
`TransportError` gains a per-call indicator, `call_transferred_nothing` (default `False`,
claiming nothing), alongside the unchanged connection-scoped `submission`. A transport sets it
only when it establishes that the failing call itself transferred no byte; the mock transport
sets it for every confirmed (non-ambiguous) write failure. The TCP, USB and device-file
transports leave it `False` (conservative): TCP and USB cannot establish zero transfer once a
transfer was invoked (decisions 41, 44), and the device file carries no status request.
`Transmission` uses it: a job is `NOT_STARTED` when none of its bytes were accepted and no
write of it failed without the indicator. An error escaping a driver unclassified still says
`INTERRUPTED`, so the safe default of this decision is kept.

### Job transmission (decision 36)

`Transmission(transport, payload)` records which payload bytes the transport accepted and
classifies every failure during a submission by the **job's** state:

| Job state | When |
|---|---|
| `NOT_STARTED` | No payload byte accepted and no ambiguous payload write |
| `INTERRUPTED` | Some payload bytes accepted, or a payload write failed without establishing zero transfer, and not all confirmed |
| `COMPLETED` | All payload bytes accepted; not evidence of printing |

- A partial write is continued with the bytes not accepted: that is not a retransmission.
- After any failed write the transmission never writes again (`RuntimeError`), even when the
  failure established zero transfer. Retrying is the application's decision, through a new
  `print` call.
- A read never changes the job state: a status read that fails after the whole job was sent is
  `COMPLETED`, not `NOT_STARTED` or `INTERRUPTED`.
- An error whose state differs from the job's is re-raised as a new error of the same kind
  (`TransportTimeoutError`, `TransportConnectionError`, `TransportError`) with the transport's
  error as `__cause__`; otherwise the same object is raised.
- A transport that breaks the contract during a write leaves the job `INTERRUPTED` and the
  transmission finished. An impossible byte count (zero for non-empty data, negative, more than
  offered, or not an `int`, `bool` included) raises `TransportContractError`, a
  `TransportError` subclass that tells a transport defect apart from expected operational
  failures; it is never looped on, never counted towards completion and never followed by
  another write. An unexpected exception from `write` propagates unchanged. Reading a
  transport that cannot be read after job data was sent raises `DriverContractError` with the
  job's state.

`Transmission` is a helper, not a requirement of driver contract version 1; drivers are
documented to use it ([driver-development.md](driver-development.md#using-transports-in-submit)).

### Timeouts (decision 37, TC-CN-08)

- `TransportTimeouts(connect, write, read)` in seconds; each must be finite and positive. There
  is no "wait forever".
- Each limit bounds **one call**: `connect` bounds one `open()`; `write` bounds how long one
  `write()` may wait without accepting a byte (a stall limit, since progress returns a partial
  write); `read` bounds how long one `read()` waits for its first byte.
- There is no whole-job deadline in the transport contract. A long job that keeps making
  progress is not a failure. A driver that needs a limit across operations keeps its own
  monotonic deadline.
- Defaults are 5 s, 10 s and 5 s: **provisional, general-purpose** values chosen to fit a
  blocking web request (approved 2026-12-05). They are not printer-specific and not verified on
  hardware.
- Transport I/O timeouts are separate from printer processing deadlines (for example how long a
  printer may take to report completion). Those belong to the driver.
- Timeouts reach the transport through the driver: a driver is constructed with a
  `TransportFactory` and `TransportTimeouts`, and passes both on each hardware operation. This
  keeps driver contract version 1 unchanged. Installed plugins are constructed without
  arguments and therefore use the defaults; an application that needs other values registers a
  configured driver object explicitly. Per-printer or per-call timeouts through `Printer` would
  change the driver contract; the maintainer decided not to introduce them in #11.
- Enforcement belongs to the concrete transports' issues. A transport that cannot enforce a
  limit reports `timeouts` as not `SUPPORTED`.

### Connection identifiers (decision 38)

- Accepted: `tcp://HOST[:PORT]` (IPv4 or RFC 1123 host name; port 1–65535, default 9100;
  an empty port, `tcp://HOST:`, also means 9100, as in Tusj),
  `usb://0xVVVV:0xPPPP[/SERIAL]` (serial `[\w.-]+`), `file:///dev/usb/lpN`. These are Tusj's
  forms (tusj-compatibility.md §3.4), checked against Tusj `release/v0.4.0`.
- The identifier is kept verbatim in the parsed address; nothing is normalised and no default
  port is written into it. `PrinterConfig.connection` is unchanged.
- Parsing performs no I/O.
- Approved exceptions to "anything Tusj accepts still parses" (TC-CN-04), recorded as
  intentional validation improvements (MG-07): non-ASCII digits in the TCP port, non-ASCII
  digits in `lpN`, and host name labels longer than 63 characters. They are rejected.
- IPv6 is not accepted in #11. `TcpAddress.host` is a plain string, so a bracketed form can be
  added later without changing the type. No other scheme (serial, `socket://`, ...) is accepted
  until the roadmap needs it.

### TCP transport (decision 41)

- **Standard library only.** `socket.getaddrinfo`, `socket.socket`, `settimeout`. No runtime
  dependency, no thread or process to bound name resolution.
- **Partial writes are visible.** `write()` is one `send()` call; `sendall()` is not used,
  because when it fails it does not say how much was accepted.
- **One connect deadline.** Resolution and every connection attempt share one monotonic
  deadline equal to `connect`; it is never multiplied by the number of addresses. Attempts are
  sequential in the resolver's order.
- **Name resolution is not bounded.** Socket timeouts do not apply to `getaddrinfo` and the
  standard library cannot cancel it portably. IPv4 addresses skip the lookup
  (`AI_NUMERICHOST`) and are fully bounded (`timeouts=SUPPORTED`); host names report
  `timeouts=UNSUPPORTED`, and a lookup that outlasts the deadline fails as a timeout without
  connecting. Bounding resolution with a background thread was rejected: the lookup cannot be
  cancelled, so the thread would leak and the work would continue.
- **Zero transfer.** `NOT_STARTED` only for failures established to happen before `send()` was
  first invoked on the connection. Once `send()` has been invoked, every error on the connection
  is `INTERRUPTED`, including a generic `OSError` or timeout from the first `send()`: the
  transport cannot know what the operating system queued or transmitted. (The maintainer
  rejected treating a failing first `send()` as `NOT_STARTED`.)
- **Error mapping.** Python `TimeoutError` and operating-system `ETIMEDOUT` give
  `TransportTimeoutError`. Resets, broken pipes, unreachable networks and end of stream give
  `TransportConnectionError`, as does `send()` returning zero. An impossible `send()` return
  value (not an `int`, negative, more than offered) gives `TransportContractError`. Every write
  failure after `send()` was invoked is `INTERRUPTED`.
- **Exports.** `TcpTransport` and `tcp_transport_factory` are exported from `prent.transports`.
- **Closing** does not linger and is not a delivery guarantee (see
  [transport-development.md](transport-development.md#tcp-transport)).

### Device-file transport (decision 42)

Approved by the maintainer before implementation as normative requirements (2026-12-05).

- **Public API.** `DeviceFileTransport(address, timeouts=None)` and
  `device_file_transport_factory(address, timeouts)` in `prent.transports.device_file`, exported
  from `prent.transports`. They use the existing `DeviceFileAddress`, `TransportTimeouts` and
  `TransportCapabilities` (the approval called the address type "FileAddress"; the existing type
  is `DeviceFileAddress`). Driver contract version 1 is unchanged.
- **Platform.** Linux only. Importing works everywhere; construction elsewhere raises
  `ConfigurationError` (`NOT_STARTED`) before any device I/O. Rejecting at construction, not in
  `open()`, makes the factory fail first, as the `TransportFactory` contract expects for an
  address it cannot serve.
- **Lifecycle.** Construction performs no I/O. `open()` opens the existing validated path with
  `os.open()`, write-only and non-blocking (`O_WRONLY | O_NONBLOCK | O_NOCTTY | O_CLOEXEC`),
  one descriptor per transport, closed with `os.close()`. Single use, idempotent close, resources
  released on failure, the original error kept when cleanup also fails (as a note). Never
  reopened or reconnected. No permission changes, udev rules, kernel-driver detaching or USB
  enumeration.
- **Capabilities.** `reading` is `UNSUPPORTED` and there is no `read()`. `timeouts` is
  `UNSUPPORTED`: readiness waits are bounded with `poll()` and one monotonic deadline per write,
  without threads or processes, but `open`, `write` and `close` are system calls whose blocking
  behaviour Linux leaves to the device driver. Physical `usblp` timeout behaviour is not claimed.
- **Writes.** `os.write()`; confirmed counts returned at once, partial ones included. `EAGAIN`
  and `EWOULDBLOCK` (and `EINTR` before any byte) are documented zero-transfer failures: the
  transport waits within the same deadline, never restarting it, and continuing is not
  retransmission. Ambiguous writes are never repeated.
- **Classification (D11-CERT).** Open failures (missing, permission denied, busy):
  `TransportConnectionError`, `NOT_STARTED`. A timeout before any possible transfer:
  `TransportTimeoutError`, `NOT_STARTED`. `EAGAIN` keeps the existing certainty. Other `os.write()`
  failures: `INTERRUPTED`; disconnection is a `TransportConnectionError`. Zero returned:
  `TransportConnectionError`, `INTERRUPTED`. Impossible return values: `TransportContractError`,
  `INTERRUPTED`. Certainty is never downgraded; `COMPLETED` is never reported.
- **Closing** is not a delivery guarantee: whether the device driver completes or discards a
  transfer still in progress at close is unverified (see
  [transport-development.md](transport-development.md#device-file-transport)).

### Capability refinement (decision 43)

Approved by the maintainer on 2026-12-05 for issue #17, amending decision 33.

The conflict: decision 33 and `Transport.capabilities` required capabilities to be constant for
a transport's lifetime, and construction may not perform I/O. A USB transport knows whether it
can read (a bulk IN endpoint on the selected printer interface) only from the device's
descriptors, which it reads in `open()`.

- `reading` may change from `UNKNOWN` to `SUPPORTED` or `UNSUPPORTED` exactly once, when
  `open()` succeeds. It never changes in any other way.
- A failed `open()` does not publish partially established capabilities: the transport keeps
  the object it had.
- Once established, `reading` keeps its value, including after `close()`.
- `timeouts` stays constant for the whole lifetime.
- `TransportCapabilities` stays immutable: the transport replaces its snapshot, never mutates
  it.
- `reading` describes transport-level byte reception, not printer protocol or status support.
- Drivers check readability after `open()` (`require_readable`); `Transmission.read` already
  reads the capability at call time. The `Transport` protocol, `TransportCapabilities` and
  driver contract version 1 are unchanged; only the documented rule changes.

Rejected: reporting `UNKNOWN` permanently (status over USB would be impossible), and a
caller-declared `reading` argument (new API and a default to choose).

### USB transport (decision 44)

Approved by the maintainer before implementation as normative requirements (2026-12-05).

- **Public API and packaging.** `UsbTransport(address, timeouts=None)` and
  `usb_transport_factory(address, timeouts)` in `prent.transports.usb`, exported from
  `prent.transports`, using the existing `UsbAddress` and `TransportTimeouts`. PyUSB is the
  optional extra `prent[usb]`; the base installation has no mandatory runtime dependency.
  PyUSB is imported only when a transport is constructed. `Printer` and driver contract
  version 1 are unchanged.
- **Device selection.** No I/O at construction. `open()` enumerates by vendor and product ID.
  A serial must match exactly; an unreadable serial never matches. Several candidates are a
  `ConfigurationError`, never an arbitrary choice. Missing PyUSB (`ConfigurationError`),
  missing native backend, missing or inaccessible devices (`TransportConnectionError`) and
  ambiguity (`ConfigurationError`) are distinct, all `NOT_STARTED`.
- **Interface and endpoint selection.** From descriptors of the active configuration only: USB
  Printer Class (07h/01h) with protocol 01h or 02h; exactly one bulk OUT, and for 02h exactly
  one bulk IN. Ambiguous or inconsistent printer interfaces, several printer interfaces, and the
  absence of one are rejected. Bidirectional preferred, then the lowest alternate setting;
  `SET_INTERFACE` only when the interface has several alternate settings. No vendor-specific
  interface is selected and there is no mechanism to select one. No manufacturer rules. The
  configuration is never changed and the device never reset.
- **Resources.** Single use. Only the selected interface is claimed. A kernel driver is detached
  only when one is active and the platform supports it, and reattached only if this transport
  detached it. Cleanup releases what was acquired, in reverse order, on success and failure,
  attempts every step, and keeps the original error (cleanup failures become notes). No reset,
  reconnect or retransmission.
- **Transfers.** PyUSB bulk transfers of at most 16384 bytes (`MAX_TRANSFER_SIZE`), returning
  confirmed partial counts; reads return the first non-empty transfer within one deadline,
  skipping zero-length packets. No printer command or status is interpreted.
- **Timeouts.** Seconds become whole milliseconds rounded up, never 0 (PyUSB's "forever").
  Applied to transfers and to PyUSB's requests in `open()`; the `connect` limit is checked
  after `open()`'s steps. `timeouts=UNSUPPORTED`: enumeration, descriptor access, claiming
  and cleanup are not claimed to be bounded. No threads or processes.
- **Classification (D11-CERT).** As listed in the maintainer's requirements: timeout during a
  write `TransportTimeoutError`, disconnection `TransportConnectionError`, other failures
  `TransportError`, zero bytes `TransportConnectionError`, impossible counts
  `TransportContractError`, all `INTERRUPTED` once a bulk OUT transfer was invoked, because a
  failed PyUSB transfer reports no count. Read and cleanup failures keep the connection's
  state. `COMPLETED` is never reported.

### Brother QL raster package (decision 45)

- One package per command language: `prent.drivers.brother_ql_raster` (decision 31). Factual
  data (`identifiers`, `media`, `geometry`, `models`) is separate from lookup and validation
  (`catalog`), and both are separate from the future preparation, encoding, status and
  execution modules.
- No `Driver` object exists and no `prent.drivers` entry point is declared. A driver that
  could not print would falsely advertise printing support, and placeholder encoders or
  transports are not created to satisfy the protocol (D19-SCOPE).
- The package imports only the standard library and `prent.core`; it never touches hardware.
  `import prent` does not import it.

### Identifier dispositions (decision 46)

- `MODEL_IDENTIFIERS` and `MEDIA_IDENTIFIERS` keep all 47 compatibility identifiers in
  inventory order. Each has an `IdentifierStatus`: `IMPLEMENTED`, `DOCUMENTED` (a Brother
  reference specifies it; not implemented) or `UNDOCUMENTED` (`QL-1100NWB`, `18`, `39x90`,
  `62red`; no alias, D19-Q02).
- Unknown identifiers raise `UnknownModelError` / `UnknownMediaError`. Known but unimplemented
  models raise `UnsupportedModelError`; known but unimplemented media raise
  `UnsupportedMediaError` from `get_media`.
- For an implemented model, each of the 28 media has a documentation state from the model's
  reference (`DOCUMENTED`, `EXCLUDED`, `NOT_DOCUMENTED`). D7-Q05 then gives `SUPPORTED` only
  for documented **and** implemented media; `EXCLUDED` is `UNSUPPORTED`; everything else,
  including documented media that Prent does not implement yet, is `UNKNOWN`. `resolve` raises
  `IncompatibleMediaError` with that `support` and adds a note with the documented reason, so
  the driver contract's error types are kept without changing the core.

### Brother geometry and parameters (decision 47)

- `Media` holds the nominal size the references name the media by, in millimetres. Dot values
  are the documented ones, per head family, and are never recomputed from millimetres
  (TC-MD-05). The seven initial media have identical values on V6-720 and R101-720.
- `ModelCapabilities.max_print_width_dots` is the head's pin count (720), matching the core
  definition. It is not a printable width: printable widths come per media from
  `MediaGeometry.printable_area`.
- Brother-only parameters (head family, raster line bytes, feed-margin range, die-cut margin
  value, pin layout, width and length offsets, per-model media documentation) stay in the
  Brother package (D19-GEO).
- A value the references do not establish is an `Unresolved(finding, verification)`, not a
  number. QL-700's die-cut margin was `Unresolved("BR-C07", "BR-HW10")` until D35-FEED
  (issue #35) set it to 0 from driver output [B]; no catalogued value is unresolved now. Its
  printable geometry was implemented first, because it does not depend on the feed (D19-GEO).
- Pin layouts keep the references' "left" and "right" names. Their physical side and raster
  byte order are unresolved (BR-C03) until BR-HW01 (D4-ORI).
- Capability states follow the evidence: QL-820NWB `two_color` is `UNKNOWN` because the media,
  plane mapping and black-only printing are undocumented (BR-Q04); QL-700 `two_color` and
  `compression` are `UNSUPPORTED` because its reference defines neither for it.

### Monochrome conversion (decision 48)

- **Optional dependency.** Pillow is the `image` extra (`pillow>=10.4.0`, the version Tusj pins,
  TC-PK-03). `prent.imaging` imports `PIL.Image` only when a function is called, through one
  indirection that turns a missing installation into `ConfigurationError` naming
  `prent[image]`. `import prent`, `import prent.imaging` and the Brother catalogue need no
  Pillow; `prent.core` never imports it (tested).
- **Separation.** `prent.imaging` knows no printer, model or media: it validates, composites,
  computes luminance, thresholds and pads. Geometry rules belong to drivers.
- **Explicit modes.** `1`, `L`, `LA`, `RGB`, `RGBA` and `P` are accepted. Every other mode, a
  multi-frame image and an empty image are rejected with `ImageValidationError` rather than
  converted by an undocumented rule.
- **Rule.** Transparency (Pillow's `has_transparency_data`) is composited over opaque white with
  `Image.alpha_composite`; luminance is Pillow's documented `"L"` conversion (D-Q17), palette
  images through `RGB`; a pixel is black when *L* / 255 < τ, exactly `Threshold.is_black`
  (decision 16), applied with a 256-entry table and `Image.point(table, "1")`. Output is a new
  mode `"1"` image with empty `info`. No dithering.
- **Default.** τ = 1/2 exactly (`DEFAULT_THRESHOLD`, equal to `PrintOptions().threshold`);
  Tusj passes `Threshold.from_luminance(180)` (D-T180).

### Brother image preparation (decision 49)

- **Geometry from the registry.** `prepare_image` takes a `ResolvedCombination` from `resolve`
  and checks the input's size before converting any pixel: width equal to the documented
  printable width; die-cut length equal to the printable length; continuous length at most the
  model's `max_length_dots`. Nothing is resized, rotated or cropped (TC-IM-02, TC-IM-03).
- **Padding.** A continuous image shorter than the model's `min_length_dots` is centred in
  white rows up to the minimum: `missing = minimum - length`, `top = missing // 2`,
  `bottom = missing - top`, so an odd extra row goes at the bottom. This preserves Tusj's
  existing behaviour (TC-IM-05). An image at or above the minimum keeps its size and placement,
  so an image Tusj has already padded is not moved. There is no padding option or strategy.
  `padding_dots`, `top_padding_dots` and `bottom_padding_dots` report it. Amendment
  (maintainer, 2026-12-05, #21): the first #21 specification put all padding at the bottom;
  the maintainer withdrew that as a specification error. Whether the minimum includes the
  feed is BR-Q07, verified by BR-HW10.
- **Authoritative content.** `PreparedImage` copies the pixels it is given, exposes them only
  as new copies (`to_image()`) and cannot be reassigned, so the original input and any preview
  copy can change without affecting it. It reports the effective raster size as a core
  `JobGeometry`.
- **Not yet raster lines.** No full-head alignment, pin margins, byte or bit order: raster
  orientation is unresolved until BR-HW01 (D4-ORI). The die-cut margin concerns only the
  encoding and execution that use it (BR-C07, resolved by D35-FEED in #35).
- **No partial driver.** `PreparedJob` is not constructed (it needs the encoded payload), no
  driver is registered, and driver contract version 1 is unchanged.

### Brother raster encoding and orientation diagnostics (decision 50)

Adopted (maintainer decision, 2026-12-05). Amended by decision 51 (`M 00`) and decision 52
(model-specific cutter commands, orientation default).

- **Layering.** `commands` returns the bytes of single commands and knows no model; `raster`
  packs one logical row into one full-head line; `job` decides which commands a model's job
  sends and in what order; `diagnostics` generates patterns and payloads and calls `job`. None
  imports a transport, and nothing performs I/O. Per-model framing data
  (`RasterCommandSet`: invalidate count, `ESC i a`, `ESC i !`, `ESC i A`, `ESC i K`) is a field
  of `BrotherModel`, beside the other Brother protocol parameters (decision 47).
- **Orientation (D4-ORI).** The mapping from a logical column to a head pin has three open
  parts: which documented margin is at the first data byte, which end of the print area
  holds column 0, and the bit order within a byte. `RasterOrientation` names one answer to
  all three (`H-LFM` and so on). Every packing function and `RasterJobSettings` require one;
  there is no default, and the package defines no production orientation. Choosing one is a
  maintainer decision after BR-HW01. *2026-12-06:* `H-LLM` is approved for QL-820NWB (D25-ORI):
  print-verified on 62 mm continuous media, with the asymmetric margin side mechanically
  derived from the shared DK geometry (D25-MECH). The encoder is unchanged and still requires
  an explicit hypothesis, so wiring it into a driver is later work.
- **One encoder.** Diagnostic payloads go through `encode_raster_job`, which
  `encode_prepared_image` also uses; a pattern drawn as an image and prepared like any label
  encodes to the same bytes (tested). There is no second raster implementation.
- **Prepared content is authoritative.** The encoder reads the `PreparedImage` pixels as black
  (0) and white (255) only; anything else is an error. It never thresholds, pads, resizes or
  rotates again, and never changes the prepared image.
- **Explicit provisional values.** The `printer recovery` flag of `ESC i z` (BR-C11) has no
  default. The continuous margin defaults to the documented minimum, 35 dots (D4-FEED); BR-Q07
  and BR-HW10 stay open. Cutter commands are explicit `CutterSettings`; physical behaviour is
  BR-HW05. Validity flags for continuous media are type and width only [D].
- **Scope limits as rejections.** Die-cut jobs (QL-700: BR-C07; all die-cut jobs until
  decision 54), non-black media and margins outside the documented range raise before any byte
  is produced. Compression, two-colour,
  600 dpi and multi-page encoding are not implemented and not offered (compression and
  multi-page jobs were added later: decisions 53 and 55).
- **No partial driver.** No `PreparedJob` is built with these payloads, no driver is
  registered, and driver contract version 1 is unchanged (decisions 45 and 49).

### Explicit no compression (decision 51)

Adopted in issue #25, before the first physical print.

- **Why.** `M` lists 0 (none), 1 (reserved) and 2 (TIFF) without marking a default, and its
  duration is not stated; `ESC @` "initializes mode settings" without naming them (QL800 p.28,
  p.33). A TIFF mode set by another host could otherwise make the printer read uncompressed
  90-byte lines as PackBits (P25-CMP).
- **What.** `commands.select_no_compression()` returns `4D 00`. `RasterCommandSet` records per
  model whether the reference defines `M` (`select_compression`): QL-820NWB yes, QL-700 no
  (V6 job data). Where it does, `M 00` follows `ESC i d`, the reference's control-code order.
- **Not changed.** Compression is still never selected; QL-700 jobs are byte-identical to
  before.

### Model-specific command generation (decision 52)

Introduced in issue #31; subject to maintainer review of its pull request.

- **Commands per model.** `job` sends a command only where the model's reference defines it,
  as recorded in `RasterCommandSet`; nothing is sent just to match an official driver's bytes
  (D27-NOREDUNDANT). `ESC i M` goes to every model. `ESC i A` is not defined for QL-550 and
  QL-650TD, and `ESC i K` is not defined for QL-550 (V6 p.5, p.20-21).
- **Settings, not commands, are validated.** `CutterSettings` states the requested behaviour.
  A missing command is left out when the behaviour does not need it: auto cut after every label
  needs no `ESC i A` (1 is its documented default), and on a single page it also gives the cut
  at the end, so it needs no `ESC i K` [D]. A setting that would need a missing command (any
  other interval, or a cut at end without auto cut on QL-550) raises
  `UnsupportedCapabilityError` with `UNSUPPORTED`. Nothing requested is dropped. Physical
  behaviour stays BR-HW05; QL-650TD cut at end is not available on early firmware, which the
  encoder cannot detect.
- **Orientation default.** `RasterJobSettings.orientation` may be `None`, which applies
  `BrotherModel.raster_orientation`: `H-RLM` on every implemented model (D27-ORI). Callers such
  as Tusj need not know it. An explicit hypothesis overrides it for the BR-HW01 diagnostics. A
  model without a catalogued rule needs an explicit one. This amends decision 50's "no
  default"; the packing functions in `raster` still take an explicit orientation.
- **Non-destructive feed.** The continuous margin is only the `ESC i d` value. It never adds,
  removes or changes raster lines or the `ESC i z` line count, and values outside the model's
  documented range are rejected, not clamped (D27-NOFEED, D27-NOPAD).
- **Compatibility.** Existing calls keep working: every job that encoded before encodes to the
  same bytes. QL-550 jobs and QL-650TD auto cut are new.

### PackBits compression (decision 53)

Introduced in issue #33; subject to maintainer review of its pull request.

- **Layering.** `compression.py` is pure: PackBits of one byte string, with no model, job or
  transport. `commands` gains `M 02` and `Z`. `job` decides whether to compress and frames the
  lines. No dependency is added.
- **Policy.** D4-CMP through the core's `resolve_compression` and the model's `compression`
  capability. Compression is never assumed from a model name or a driver's option list
  (D27-NOINFER): it is `SUPPORTED` on the seven models whose reference documents TIFF on every
  interface, and every one of them defines `M` (tested). `REQUIRED` on an `UNSUPPORTED` or
  `UNKNOWN` model raises `UnsupportedCapabilityError` before any byte is produced; `PREFERRED`
  falls back to the unchanged uncompressed job.
- **Default.** `RasterJobSettings.compression` defaults to `DISABLED`, so every job that encoded
  before encodes to the same bytes. The core's `PrintOptions` default, `PREFERRED`, will reach
  the encoder through the future driver; mapping it is driver registration, out of scope here.
- **Encoding.** Each full-head line on its own; repeat runs for three or more identical bytes,
  runs of at most 128, never `80h` (BR-Q08); a line that would grow goes as literal runs (BR-C27
  for 162-byte lines). All-zero lines are `Z`, the references' blank line in TIFF mode; it is
  defined for every compressing model and only sent after `M 02`. Output need not match an
  official driver's bytes; the decoded raster must match exactly.
- **Not changed.** Orientation, geometry, cutter and margin handling. Hardware: BR-HW11.

### Die-cut and round labels (decision 54)

Introduced in issue #35; subject to maintainer review of its pull request.

- **Framing.** A die-cut or round label is one page of the references' die-cut form
  (raster-protocol.md §2, §9): `ESC i z` with type `0Bh`, width and length in millimetres and
  the type, width and length flags (`0Eh`, V6's 29 x 90 mm example), and `ESC i d` 0
  (D4-FEED, D35-FEED). Round labels are "round die-cut" media: type `0Bh`, the diameter as both width and
  length, as the status packet reports them [D]. Cutter, compression and raster lines are
  those of continuous jobs; nothing else is added (D27-NOREDUNDANT).
- **Geometry.** The line count is exactly the catalogued printable length, D29-OEM included
  (`29x42` 426 and `60x86` 944 lines on the QL-800 and QL-1100 families). Rows of another length
  are rejected; the encoder never pads to the continuous minimum or adds the length offsets as
  blank lines (D27-NOPAD, D27-NOFEED). Placement and bit order are the catalogued `H-RLM`
  (D27-ORI), unchanged. No scaling, cropping or circular masking.
- **Feed.** `margin_dots` must be `None` or the model's documented die-cut value (0); any other
  value raises `InvalidPrintOptionsError` instead of being ignored or clamped.
- **Sizes in `ESC i z`.** Width and length are the nominal millimetres, as the official
  drivers send them (D35-LEN): `102x152` is 102 × 152 on QL-1050/1060N and `60x86` is 60 × 86 on
  QL-1100/1110NWB, not the status tables' 153 (BR-C17) and 87 (BR-C18). Status-table values are
  not assumed to apply to print information. 103 mm media send width 104 from QL1100's
  `ESC i z` example [M], confirmed by the drivers' output [B] (D35-W104).
- **Margins on all 12 models.** QL-550, QL-570, QL-580N and QL-700 use 0 from their drivers'
  output (D35-FEED, superseding the BR-C07 clause of D4-FEED). A model whose
  `die_cut_margin_dots` is `Unresolved` would still be rejected with `UnsupportedCapabilityError`
  (`UNKNOWN`) before any byte, but no catalogued model has one. Physical prints are integration
  tests (BR-HW10), not an implementation gate.
- **Compatibility.** No public name is removed or changed; `RasterJobSettings.margin_dots`
  keeps its type and its continuous meaning. Every continuous job encodes to the same bytes as
  before (the existing hand-typed byte tests are unchanged). Hardware: BR-HW10.

### Multi-page jobs and copies (decision 55)

Introduced in issue #37; subject to maintainer review of its pull request.

- **Framing.** The references repeat control codes, raster data and print command for every
  page and define no native copy count (raster-protocol.md §1, §8) [M]. The invalidate run and
  `ESC @` are sent once per job. Every page carries every control code a single-page job of
  the model sends, in the same order; between pages only `ESC i z` n9 (0 on the first page, 1
  on later ones) and the line count differ. `0C` ends every page but the last; `1A` ends the
  last (P37-PAGE).
- **Copies (D27-COPY).** Copies are repeated pages, never a printer-specific command. A job of
  *L* labels and *c* copies is *L* × *c* pages in label-major order: each label's copies are
  consecutive (`AABBCC`), as in all 54 exported driver sequences. Collated orders and driver
  quirks are not reproduced. One `copies` value applies to every label.
- **Raster reuse.** Each label is packed and, where chosen, compressed once; its copies reuse
  the same bytes, and a label listed twice is packed once. `encode_prepared_images` reads each
  `PreparedImage` once. No cache outlives the call.
- **Validation.** Settings, copies (an int of at least 1), the label list (non-empty), each
  label's geometry and every line are checked before the job's bytes are assembled: one invalid
  label rejects the whole job and nothing is returned. All labels share one
  `ResolvedCombination`; mixed media or models raise `ConfigurationError`. Continuous labels may
  differ in length.
- **Cutter.** The model's cutter commands are sent on every page, unchanged. `ESC i A n` counts
  pages of the expanded job, copies included. Settings that need a command the model lacks are
  rejected as for one page; auto cut after every label also cuts after the last label, so
  QL-550 needs no `ESC i K` for it. Whether a repeated `ESC i A` restarts the printer's count
  is not documented [U] (BR-HW05).
- **Compatibility.** `encode_prepared_image` and `encode_raster_job` are unchanged and share
  the implementation: one label with one copy gives exactly their bytes, checked for all 233
  supported combinations. `commands.print_page()` (`0C`) is new. No driver is registered;
  mapping `PrintOptions.copies` and `CutMode` onto these settings is driver work.

### Speed and quality priority (decision 56)

Introduced in issue #39; subject to maintainer review of its pull request.

- **Core.** `PrintPriority` (`SPEED`, `QUALITY`) names the choice without a protocol detail;
  `ModelCapabilities.quality_priority` is a three-state capability, `UNKNOWN` by default like
  the others (AGENTS.md §9). Both are additive: no existing field, default or signature
  changes. `PrintOptions` does not carry a priority yet: mapping options onto driver settings
  is production-driver work, and an option no driver reads would be silently accepted.
  *(Issue #41 added `PrintOptions.priority`, with the driver that maps it: decision 57.)*
- **Encoding.** `RasterJobSettings.priority` defaults to `SPEED`, which leaves bit 6 of `ESC i z`
  n1 clear: default output is byte-identical to before. `QUALITY` ORs `40h` into the flags the
  page already has (`86h` → `C6h` on continuous tape with printer recovery, `8Eh` → `CEh` on
  die-cut and round media), on every page of a multi-page job, compressed or not. The full flag
  value is never hard-coded. No other command, raster line, line count, dimension or
  orientation changes.
- **Not resolution.** Quality priority is a flag of the print information command, documented
  next to the media flags (raster-protocol.md §2); high resolution is `ESC i K` bit 6 (§6),
  which stays off. The prepared raster is 300 × 300 dpi either way.
- **Capability.** All 12 catalogued models are `SUPPORTED`: V6, QL800 and QL1100 define the flag
  for every model they cover [M], and every driver set offers the option [B]. `QUALITY` on a
  model whose support is `UNSUPPORTED` or `UNKNOWN` raises `UnsupportedCapabilityError` before
  any byte is produced; `SPEED` needs no capability.
- **Two colour.** The flag is not valid for two-colour printing (QL800 p.36). Two-colour media
  are already rejected before encoding; whichever issue adds two-colour output must reject
  quality priority there.

### Production Brother QL driver (decision 57)

Introduced in issue #41; subject to maintainer review of its pull request.

- **Composition only.** `prent.drivers.brother_ql_raster.driver.BrotherQLRasterDriver`
  implements driver contract version 1 with the existing parts: `catalog.resolve` for targets,
  `prepare_image` for every label, `encode_prepared_images` for the payload, and
  `Transmission` over a transport for submission. It adds no command, raster, geometry or
  orientation logic. It is the only module of the Brother package that imports
  `prent.transports`.
- **Registration.** Built-in, but registered like a plugin, through the `prent.drivers` entry
  point `brother_ql_raster` in Prent's own metadata (decision 24). It is constructed with no
  arguments and imports neither Pillow nor PyUSB; `import prent` still imports no driver.
  Tests and applications register a configured object explicitly (decision 37).
- **Options.** Every encoder feature is reachable through `PrintOptions`, without exposing a
  Brother detail. New fields are additive and default to the previous behaviour:
  `priority` (`SPEED`), `cut_interval` (`None`, required with the new `CutMode.INTERVAL`) and
  `feed_margin_dots` (`None`, the driver's documented default). `CutMode` gains `INTERVAL`
  (auto cut every *n* labels and at the end) and `END_OF_JOB` (cut at the end only). Labels
  are counted as printed, copies included, as the encoder counts pages. Auto cut every *n*
  labels *without* a cut at the end is not offered: it would leave the job's last labels
  attached without a request to do so. `feed_margin_dots` is an option, not a media or model
  property, so decision 21 holds: the driver gives it meaning and rejects values it cannot
  honour, never clamping. The driver does not repeat the encoder's checks; the encoder rejects
  what a model cannot carry.
- **Fixed choices.** Every job uses the catalogued orientation (`H-RLM`, D27-ORI) and sets the
  `printer recovery` flag (P23-REC, as the official drivers send it and as the BR-HW01 prints
  used); BR-C11 stays open.
- **Images.** One Pillow image, or a non-empty list or tuple of them for a job of several
  labels (issue #37's multi-label encoding). The preview has the input's shape, as new mode
  `"1"` images; `PreparedJob.geometry` is the longest label's, because contract version 1
  has one geometry per job. Every label is validated and the whole job
  encoded before `prepare` returns, so an invalid label rejects the whole job and nothing can
  be transmitted.
- **Execution.** `submit` parses the connection, creates one transport through the injected
  factory (default `prent.transports.default_transport_factory`, which dispatches on the
  scheme), writes the payload once through `Transmission` and closes it. A completed
  transmission is `SENT`; a failure that may have reached the printer is `UNKNOWN` with the
  job's submission state; a failure that did not is raised. The driver reads nothing, on any
  transport, so it never reports `PRINTED` (D4-SENT, D4-PRT) and `query_status` raises
  `UnsupportedCapabilityError` (`UNSUPPORTED`). The model profiles keep
  `status_reporting=SUPPORTED`, a fact about the model's status packet (decision 29 uses it);
  status decoding is a separate, open piece of work (TC-ST-03, TC-ST-06).
- **Not changed.** Driver contract version 1, the core facade, the catalogue data, the encoder
  and the black-box dataset.

*Status is no longer "not read": see decision 58.*

### Brother QL status and outcome verification (decision 58)

Introduced in issue #43; subject to maintainer review of its pull request.

- **Model, driver, transport.** `ModelCapabilities.status_reporting` stays a fact about the
  model. Effective support is a new core value, `StatusCapabilities` (`query`, `job_errors`,
  `completion`, `description`), returned by `Printer.status_capabilities()` without I/O. A
  driver supplies it through an optional member `status_capabilities(target, connection)`;
  making it a required `Driver` member would break every contract-version-1 driver, so the
  facade falls back to `UNKNOWN` (or `UNSUPPORTED` when the model says so) and rejects support
  the model lacks with `DriverContractError`.
- **Channels.** The Brother driver reads status over USB only (the documented bulk IN
  endpoint, status-and-transports.md §3.2), and only when the opened interface is readable
  (decision 43). TCP has no documented status channel (§4, BR-HW08): `UNKNOWN`, nothing read,
  `SENT`. The device file is write-only (D4-DEV): `UNSUPPORTED`, `SENT` (D4-SENT).
- **Before the job (P43-REQ).** `ESC i S` is sent on its own and packets are read until a
  reply (status type `00h`) within the `read` timeout; everything before it is earlier
  activity and is discarded, which is how stale messages are kept from the job. The references
  advise one status request before print data (raster-protocol.md §9). A reply with an error,
  or one showing the printer printing, raises `PrinterError` with `NOT_STARTED`: nothing of the
  job is sent. No reply at all: the job is sent without status (`SENT`), as before #43, so a
  printer that does not answer still prints. Failures of the request are re-labelled
  `NOT_STARTED` for the job: `ESC i S` cannot print. The payload and its command sequence are
  unchanged.
- **Error report as the answer (amended in issue #46).** A QL-700 with its cover open answers
  `ESC i S` with an "error occurred" packet (`02h`) and no reply. Such packets are kept while
  reading continues; when no reply arrives before the reading ends, the last of them is the
  answer. A reply always takes precedence, so a stale error report followed by a reply cannot
  block a job. An error report always yields at least one condition, so a job never follows
  one. Nothing is re-requested or retried. Accepted risk: a stale error report followed by
  silence blocks the job (`NOT_STARTED`), which never duplicates or loses a label. Accepted
  cost: an error-report answer takes about one `read` timeout, although the QL-700's report
  arrived after about 2.7 ms. A shorter follow-up window would need evidence of how soon a
  superseding reply can follow a stale report, and none exists (reviewed with the captures on
  PR #50).
- **After the job.** Packets are assembled from reads of any size; a stream that does not start
  with `80 20 42` is rejected, never resynchronised (P43-NOSYNC). The page count is taken from
  the transmitted payload by walking its documented command lengths, so completion is
  associated with what was actually sent. The evidence ends at the first packet with an error
  condition (`FAILED`, P43-ERR: any set error bit, or status type `02h`/`04h`), at completion
  (one "printing completed" per page, then the phase change to receiving), or when more
  completions than pages arrive (inconsistent: `SENT`). A read timeout is silence, not
  failure; the whole wait is bounded by `completion_timeout` (default 30 s, provisional,
  checked before each read, so at most one `read` timeout longer). A lost connection or a
  malformed or truncated packet is `UNKNOWN` with `COMPLETED`.
- **`PRINTED` (D4-PRT).** Completion evidence gives `PRINTED` only for a model listed in
  `COMPLETION_VERIFIED_MODELS`; for any other model it gives `SENT`, and effective
  `completion` is `UNKNOWN`. Enabling a model is a data change backed by a recorded result.
  The set was empty until decision 60 added the QL-700 (issue #49).
- **Close failures.** A close failure after the printer's evidence established `FAILED` keeps
  that result, with a note; after `SENT` it stays `UNKNOWN` with `COMPLETED` (as in #41).
- **Delivery certainty.** The status request is not job data. `Transmission` tracks the job's
  own bytes with the per-call indicator `call_transferred_nothing` (decision 35, amended): a
  job write confirmed to have transferred nothing still raises `NOT_STARTED`, and any job byte
  that may have been transferred gives `UNKNOWN`, as before #43.
- **Latency.** The wait ends at once when the evidence is settled (completion of the last page
  or an error), whatever the verification: verification decides `PRINTED` versus `SENT`, not
  how long to wait. Without settling evidence a USB print returns after about
  `completion_timeout` plus one `read` timeout (about 35 s by default).
- **Not changed.** Driver contract version 1, the payload of every job, the black-box dataset,
  the transports' connection-scoped `submission`.

### Status during job transmission (decision 59)

Introduced in issue #47; subject to maintainer review of its pull request. Verified in
simulation only.

- **Problem.** Physical QL-700 testing (issue #25, BR-HW05-INTERVAL) produced a three-page
  interval-cut job whose three labels were all printed and cut correctly, while only one
  "printing completed" packet was received; the first packet read after transmission was a phase
  change to receiving, and the job ended `SENT` with incomplete evidence after the completion
  deadline. Two-page jobs, including die-cut jobs whose transmission took over four seconds,
  received complete evidence. Until #47 the driver read nothing until the whole payload was
  written. Over USB the host must request IN data: packets the printer produces while it is
  receiving stay in the device until read. The QL-700 prints while it receives (USB sequential
  printing, status-and-transports.md §3.4), so the first pages of a job report completion while
  later pages are still being sent. If the device keeps only a limited number of unread
  packets, earlier ones are lost. This is the leading hypothesis (H1); it is **not established**
  (see [hardware-verification.md](hardware-verification.md#incomplete-completion-evidence-on-ql-700-issue-47)).
- **Interleaved, not concurrent.** Status is read between the parts of the job on the same
  thread. A concurrent reader would keep an IN transfer pending all the time, but it would need
  threads around a transport documented as single-threaded (decision 34) and a concurrent
  `Transmission`; that is not justified while H1 is unconfirmed. Interleaving is the smaller
  change, and it is enough if the printer keeps the packets it produces during one part. If
  physical retesting shows it is not, a concurrent reader (or smaller parts) is the next
  candidate, and needs its own decision.
- **Transport contract.** `PollableTransport` adds `poll(max_bytes, timeout)` to
  `ReadableTransport`: the caller's wait instead of the `read` timeout, and `b""` instead of
  `TransportTimeoutError` when nothing arrived. Optional and additive: `ReadableTransport` is
  unchanged, so transports outside Prent stay valid, and a driver falls back to reading after
  the job. `Transmission.poll` keeps the job's submission state (decision 36) and
  `Transmission.can_poll` says whether polling is possible. The USB transport shares its bounded
  bulk-IN loop between `read` and `poll`; `read` is unchanged. TCP and the device file do not
  implement it.
- **Driver.** Only a monitored USB job (decision 58: a reply to the status request was received)
  is sent in parts. Parts are consecutive slices of the unchanged payload, at most 16 KiB (the
  USB transport's largest transfer); after each part except the last, status is polled with a
  10 ms wait until a poll finds nothing, the evidence is settled, or 8 reads were made (so a
  stream of packets cannot hold the job back). Packets read between parts are observed by the
  same `JobEvidence`, in the order received, after the packets that followed the reply. A job of
  one part (most single labels) is written as before. The part size, wait and read bound are
  provisional constants of the driver, not printer specifications.
- **Errors between parts.** A printer error ends the transmission before the next part. The
  result is `FAILED` with `INTERRUPTED` and a `PrinterError`; pages may have printed. Nothing
  is resent. Stopping does **not** assume that the printer has cleared its buffer: the
  references' error flow charts show the printer discarding received data and the host
  resending from a page (status-and-transports.md §2, V6 §6.2-6.3), but only for the
  examples they give (cutter jam, end of tape), not for every error or model, and it is not
  observed on hardware. Sending the rest after a reported error has no documented meaning,
  so the driver stops. **Open:** what the printer holds afterwards (part of a page, the rest
  of the job, nothing), whether it resumes printing by itself once the error is cleared (for
  example when the cover is closed), and what recovery it needs (operator action, a new job,
  power cycle). The next job begins with the invalidate run and `ESC @`, and its status
  request raises any error still reported; whether that is enough is to be observed
  (hardware-verification.md, retest 5). A failure of the status channel
  (a transport error, or bytes that are not a status packet) ends only the reading: the job is
  sent completely, and is `UNKNOWN` with `COMPLETED`, as for the same failure after the job. A
  later write failure is `UNKNOWN` with `INTERRUPTED`, with the status failure as a note.
- **Evidence rules unchanged.** Intermediate phase changes to receiving do not complete a job;
  completion still needs one "printing completed" per page, then the return to receiving.
  Receiving alone is never completion. Incomplete evidence is `SENT`, never `PRINTED`, and
  `COMPLETION_VERIFIED_MODELS` stayed empty in #47 (D4-PRT; the QL-700 was added in #49,
  decision 60, after a four-page interval-cut job received complete evidence on hardware).
- **Cost.** At most 10 ms per part while the printer is silent, plus the reads of the packets
  that arrive. Whether such gaps affect print quality in sequential printing is to be checked
  on hardware.
- **Not changed.** Driver contract version 1, every payload, raster encoding and cutting
  commands, the status request before the job, the wait after it, TCP and device-file
  behaviour, no automatic retry.

## Open questions

- How Tusj's preview geometry maps onto the media model: the required media properties are
  recorded in [tusj-compatibility.md](tusj-compatibility.md) (§5, TC-MD-01 to TC-MD-06). Their
  values still depend on issue #4.
- How TC-MD-02 (feed before and after an endless label) is exposed: per decision 21 it must not
  be a universal field. Since #41 a feed margin can be requested per job
  (`PrintOptions.feed_margin_dots`); the effective value is not reported back. The Brother
  catalogue exposes the documented margin range and
  die-cut margin value (decision 47); the effective feed of a job may become driver-specific
  information on the target or the prepared job when the Brother driver needs it.
- Per-printer or per-call timeouts through `Printer` (TC-CN-08). Not introduced in #11
  (maintainer decision): decision 37 gives timeouts to the driver at construction, so an
  installed plugin uses the defaults unless the application registers a configured driver.
  Passing them through `Printer` would need driver contract version 2; revisit only with a
  concrete requirement.
- Whether `Printer` should validate the connection string at construction (decision 40). That
  would need a driver hook (contract version 2), because the core must not import transports.

Resolved in #9: the driver contract is a protocol class (decision 22), `Printer` validates the
media at construction (decision 26), and the Brother QL raster driver identifier is
`brother_ql_raster` (decision 31).

Resolved in #11 (maintainer approval, 2026-12-05): the transport contract and timeouts
(decisions 33 to 40), with these qualifications: `tcp://HOST:` is accepted as the default port;
three lenient Tusj forms are rejected as approved exceptions to TC-CN-04; connection-scoped
errors stay, with no per-call transfer metadata unless a concrete driver needs it; the timeout
defaults are provisional; no driver contract version 2.

Resolved in #17 (maintainer approval, 2026-12-05): how a transport reports `reading` when it is
known only after `open()` (decision 43), and USB interface and endpoint selection from
descriptors rather than from the driver (decision 44).

Resolved in #21 (maintainer approval, 2026-12-05): decisions 45 to 47 are adopted; image
preparation follows decisions 48 and 49.

Proposed in #23 (awaiting maintainer review): decision 50. The production raster orientation
stays open until BR-HW01 is recorded.
