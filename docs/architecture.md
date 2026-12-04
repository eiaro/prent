# Architecture

Status: **proposed**. Nothing below beyond the package skeleton is implemented. Interfaces are
named to show responsibilities and boundaries, not to fix signatures; each will be decided in
its own issue with tests.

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
installed. A unit test already enforces that `usb`, `PIL` and `serial` are not imported.

## Responsibilities

### Core (`prent.core`)

- **Configuration** — driver, model, connection identifier, media; validated at construction.
- **Capabilities** — per model: resolution (x/y), printable width in dots, min/max length,
  continuous/die-cut, sensing, cutting, two-colour, compression, status reporting, native
  copies, supported transports, quality modes. Each is *supported*, *unsupported* or
  *unknown*; unknown is never treated as supported. Capabilities are added only when a real
  driver needs them.
- **Media** — stable identifier, physical size in millimetres, printable area, continuous vs
  die-cut vs round, margins, feed, colours, sensor needs. No global DPI: conversion to dots
  takes the printer's resolution and a documented rounding rule.
- **Job options** — copies, cut behaviour, rotation, quality, threshold/dither, colour mode,
  compression preference. Drivers reject what the model cannot do; nothing is silently
  ignored.
- **Outcomes** — `sent`, `printed`, `failed`, `unknown`, with preserved error context.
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

## Open questions

- Exact shape of the driver contract (protocol class vs. abstract base) — decide in M2 with the
  Brother driver as the concrete consumer.
- Whether `Printer` validates media at construction or at first job.
- How Tusj's preview geometry maps onto the media model: the required media properties are
  recorded in [tusj-compatibility.md](tusj-compatibility.md) (§5, TC-MD-01 to TC-MD-06). Their
  values still depend on issue #4.
