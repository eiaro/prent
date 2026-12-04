# Source provenance

Prent is MIT-licensed. Every piece of code, data and test fixture must be something the
project has the right to distribute under that licence. This document records where things
came from. It is maintained alongside the code (AGENTS.md §3).

This document records facts and process. It is not a legal opinion, and nothing here claims
legal compliance beyond what the recorded evidence supports.

## Policy summary

- Protocol implementations are written from official manufacturer documentation and other
  independently obtained factual specifications, listed in
  [protocol-references.md](protocol-references.md).
- Code from GPL-licensed projects is never copied, translated, mechanically restructured or
  used as an implementation template. This includes `brother_ql`, `brother-ql-next` and
  `ohbrother`.
- Those projects may be consulted only to learn *what users expect* (for example, which model
  or media identifiers Tusj users already configure). Any such use is recorded below, and any
  use beyond that requires a documented, approved assessment first.
- Third-party copyright and licence notices are preserved, and listed in a `NOTICE`/third-party
  file when the first third-party material is added.
- If provenance or licensing is uncertain, the affected work stops and the uncertainty is
  recorded under *Open questions*.

## Approved decisions

Approved by the project maintainer on 2026-12-04.

### 1. Model and media identifiers

Existing model and media identifiers that Tusj needs for interoperability are preserved, so
users do not have to reconfigure printers. Identifier *names* are interface conventions.

All technical specifications behind an identifier (print-head width, printable area, dot
dimensions, margins, feed, colour support, media codes and similar) are derived independently
from official manufacturer documentation and recorded in
[protocol-references.md](protocol-references.md). GPL implementation tables are never copied,
transcribed or used as a checklist to fill in values.

Where an identifier cannot be mapped to manufacturer documentation, it is recorded as unknown
or unsupported rather than filled from a GPL source.

### 2. Review and approval

- The agent or contributor adding a source documents it here and performs an initial
  provenance review: what was used, from where, under what terms, and how it shaped the code
  or data.
- The **project maintainer** gives final provenance approval. A record is not final until the
  *Approved by* column is filled in by the maintainer.

### 3. Captured protocol traffic as test fixtures

Independently captured traffic between a host and a printer may be committed as a test
fixture when all of the following are documented alongside it (in this file and/or a sidecar
file next to the fixture):

| Field | Required content |
|---|---|
| Origin | Who captured it and when |
| Capture method | Tool and set-up (e.g. USB or network capture), and what produced the traffic |
| Applicable rights | Why the project may redistribute the captured bytes |
| Printer model | Exact model |
| Firmware | Firmware version, or "unknown" with the reason |
| Content | Description of the printed content, confirming it is a synthetic test pattern |

Captured fixtures must not contain:

- sensitive information (personal data, real addresses, credentials, network identifiers that
  identify a private installation, or real label contents);
- proprietary driver binaries, or extracted fragments of them.

Fixtures derived by hand from manufacturer documentation remain the preferred source;
captures supplement them, for example to confirm real device behaviour.

## Current state (0.1.0.dev0)

The repository contains only original project scaffolding written for Prent: packaging
configuration, CI configuration, documentation and a package-level smoke test. No printer
protocol code, protocol data, fixtures or third-party code is included. No runtime
dependencies are declared. `uv.lock` pins development tools only; none of them is distributed
in the sdist or wheel.

## Records

Add one row per external source that influenced code, data or fixtures.

| Date | Artefact in Prent | Source | Licence / terms | How it was used | Initial review | Approved by |
|---|---|---|---|---|---|---|
| — | — | — | — | — | — | — |

## Build and development tools

These are used to develop Prent and are not distributed with it. Exact versions are pinned in
`uv.lock`.

| Tool | Licence | Use |
|---|---|---|
| uv | MIT or Apache-2.0 | environment and lockfile management |
| Hatchling | MIT | build backend |
| pytest | MIT | tests |
| Ruff | MIT | lint and format |
| mypy | MIT | type checking |

## Open questions

None at present. Record new uncertainties here and stop the affected work until they are
resolved.
