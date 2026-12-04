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

### 4. `brother-ql-next` as a black-box compatibility reference

Approved by the project maintainer on 2026-12-04 (issue #3, decisions D-Q01 and D-Q05 in
[tusj-compatibility.md](tusj-compatibility.md#14-maintainer-decisions-2026-12-04)).

The installed `brother-ql-next` package (GPL-3.0-only) may be used as a black box, only through
the public calls Tusj makes, to establish **what existing Tusj users see and get**:

- the model and media identifier *strings* it offers;
- input/output behaviour, observed only by comparing whether different inputs give identical
  output (for example the threshold behaviour).

Not permitted: opening or reading the package's source, internal definition tables or
technical specification tables; decoding its output to learn protocol details; committing its
output as fixtures or expected values; and copying, translating or modelling implementation
logic on it. Every implementation specification comes from manufacturer documentation (#4).
Black-box work runs in an isolated environment outside the repository. Its scripts are
temporary and not committed. Each use is recorded under *Records* with the package version.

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
| 2026-12-04 | `docs/tusj-compatibility.md` (requirements only; no code, data or fixtures) | Tusj source, docs and tests at `release/v0.4.0` `8c04d1f` and `main` `06f75a5` (`github.com/eiaro/tusj`) | MIT (Tusj's own code) | Read to establish what Tusj requires: identifiers it references, URI forms, call parameters, preview geometry and error semantics. `brother-ql-next` itself was not inspected. A few numeric assertions from Tusj's tests are recorded as regression observations only, explicitly not as specifications (see that document, §1.3 and §5.4) | Agent, 2026-12-04 | Project maintainer, 2026-12-04. Scope: reading Tusj's MIT source, docs and tests at the listed revisions to derive compatibility requirements, and recording Tusj's own test assertions as regression observations, not specifications. It does not cover any Prent code, data or fixtures |
| 2026-12-04 | `docs/tusj-compatibility.md` §3.5 (identifier inventory) and §5.5 (threshold observations); no code, data or fixtures | Installed `brother-ql-next` 0.12.0 from PyPI, with Pillow 10.4.0 and Python 3.12, in an isolated environment outside the repository | GPL-3.0-only | Black box under approved decision 4. `ModelsManager().iter_elements()` / `LabelsManager().iter_elements()` → `identifier` strings only (19 models, 28 media). Public `convert()` with Tusj's arguments on synthetic grey, gradient, anti-aliased text, colour and RGBA images; outputs compared for equality only, never decoded or kept. Package source not opened. Temporary scripts not committed | Agent, 2026-12-04 | Project maintainer, 2026-12-04 (procedure: D-Q01, D-Q05; results: D-BB, with PR #5). Scope: the 19 model and 28 media identifier strings as compatibility targets only, and the threshold observations in §5.5 as compatibility requirements. It does not approve any specification value, implementation logic or fixture derived from the package |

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

The earlier question about the complete Tusj identifier set (tusj-compatibility.md Q-01) was
resolved on 2026-12-04 by approved decision 4.
