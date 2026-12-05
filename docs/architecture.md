# Architecture

Status: **partly implemented**. The protocol-independent core domain model (`prent.core`) is
implemented and unit-tested (issue [#7](https://github.com/eiaro/prent/issues/7)); its public
API is documented in [api.md](api.md). The `Printer` facade, the driver contract and registry,
transports and drivers are still **proposed**: they are named here to show responsibilities and
boundaries, not to fix signatures, and each will be decided in its own issue with tests.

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
errors, as immutable, validated types. See [api.md](api.md). Still proposed: the `Printer`
facade, the driver contract and the registry.

Modules: `support` (three-state `Support`), `capabilities`, `geometry` (resolution, rounding,
printable area), `media`, `jobs` (options, compression, threshold, result), `outcomes` (outcome
and submission enums), `status` (printer conditions), `config` and `exceptions`. `support` and
`outcomes` have no imports, so that the exception hierarchy can use them without import
cycles.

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
  `prent.drivers` entry-point group; deterministic order; duplicate identifiers are an error.

### Drivers (`prent.drivers.*`)

A driver owns everything printer-specific: models and their capabilities, supported media,
option validation, image preparation, command encoding, job execution, status interpretation
and error translation. The contract must allow both a stateless "encode then write" flow and
a stateful exchange (query status, send, read status), because printer languages differ.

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
| 5 | Synchronous API first; no asyncio without an approved requirement | Proposed |
| 6 | Drivers discovered via `prent.drivers` entry points plus explicit registration | Proposed |
| 7 | Composition: `Printer` holds a driver and a transport; no inheritance tree of printers | Proposed |
| 8 | Command language is a driver concern, separate from manufacturer, so one model may expose several languages later | Proposed |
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

### Print execution contract (decision 20)

Direction for the driver contract issue. Nothing of it is implemented yet.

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

## Open questions

- Exact shape of the driver contract (protocol class vs. abstract base) — decide in M2 with the
  Brother driver as the concrete consumer.
- Whether `Printer` validates media at construction or at first job.
- How Tusj's preview geometry maps onto the media model: the required media properties are
  recorded in [tusj-compatibility.md](tusj-compatibility.md) (§5, TC-MD-01 to TC-MD-06). Their
  values still depend on issue #4.
