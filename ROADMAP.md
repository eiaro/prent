# Roadmap

This roadmap lists Prent's release milestones and the implementation phases toward `v0.1.0`.
It is a plan, not a commitment: work becomes GitHub issues before implementation, and scope is
settled per issue. Later releases are listed so the architecture leaves room for them; they are
not implemented before the releases ahead of them are complete.

The guiding objective (AGENTS.md §27):

> Accept a prepared print job, validate it against the selected printer, encode it using the
> appropriate protocol, transmit it through the selected transport and report the outcome
> accurately.

## Release milestones

| Release | Theme | Summary |
|---|---|---|
| v0.1.0 | Brother QL | Core SDK, transports, Brother QL raster driver; replaces `brother-ql-next` in Tusj |
| v0.2.0 | Zebra | Zebra driver (ZPL; EPL to be assessed) |
| v0.3.0 | Intermec / Honeywell | IPL, Fingerprint and/or Direct Protocol driver |
| v0.4.0 | Discovery & Diagnostics | Printer discovery and diagnostics; possibly a small diagnostic CLI |
| v1.0.0 | Stable SDK | Stable public API and driver/transport contracts with a compatibility policy |

Before v1.0.0, minor releases may change the public API; such changes are recorded in
`CHANGELOG.md`.

## v0.1.0 — Brother QL

The release target is the functionality Tusj needs to drop `brother-ql-next`
([eiaro/tusj#14](https://github.com/eiaro/tusj/issues/14)).

Implementation phases M0–M6 are internal to v0.1.0.

### M0 — Project foundation *(this change)*

- Packaging (Hatchling), typed package, version `0.1.0.dev0`.
- uv-managed development environment with committed `uv.lock`.
- pytest, Ruff, mypy (strict), GitHub Actions CI with locked dependency resolution.
- Architecture, provenance, protocol-reference and hardware-verification documents.

### M1 — Tusj interoperability inventory and protocol sources

Done before any protocol code, because it determines what "compatible" means.

- Inventory the model identifiers, media identifiers, connection URIs, raster dimensions,
  preview geometry, cut/copy options and error semantics that Tusj relies on today — recorded
  as *requirements* from Tusj's own code and configuration, not from `brother-ql-next` source.
- Obtain official Brother raster command references for the candidate models; record title,
  revision and covered models in `docs/protocol-references.md`.
- Apply the approved identifier rule (`docs/provenance.md`): keep the identifier names Tusj
  needs, and derive all technical specifications from manufacturer documentation.

### M2 — Core SDK

The domain model (exceptions, capabilities, media, conversion, options, outcomes) is
implemented (issue #7). The driver contract, the registry and the `Printer` facade are
implemented and tested with fake drivers (issue #9). See [docs/api.md](docs/api.md).

- Exception hierarchy.
- Capability model with explicit *supported / unsupported / unknown* states.
- Media model (millimetres) and resolution-aware dot conversion with documented rounding.
- Print job options and print outcomes (`sent`, `printed`, `failed`, `unknown`).
- Driver contract and registry (explicit registration plus `prent.drivers` entry points,
  duplicate detection).
- Minimal `Printer` facade, shaped by M1 rather than designed speculatively.

### M3 — Transports

The transport contract, connection-identifier parsing, job transmission tracking and the mock
transport are implemented and tested in simulation (issue #11). See
[docs/transport-development.md](docs/transport-development.md). The TCP transport is
implemented and loopback-tested (issue #13). The Linux device-file transport is implemented and
tested with operating-system doubles and a local named pipe (issue #15). The USB transport is
implemented and tested with a fake PyUSB (issue #17).

- Transport contract: single-use lifecycle, partial writes and reads, read-capable versus
  write-only transports, connection-scoped errors, job-level submission state, factories for
  dependency injection. *(Done, #11.)*
- Timeout settings: per-operation `connect`, `write` and `read` limits, validated, with finite
  defaults (TC-CN-08, architectural part). *(Done, #11; enforcement per transport below.)*
- Connection-identifier parsing (`tcp://`, `usb://vid:pid[/serial]`, `file://`). *(Done, #11.)*
- Mock transport for deterministic tests. *(Done, #11.)*
- TCP transport with explicit timeouts and partial-write handling. *(Done, #13; name
  resolution of host names is not bounded, decision 41.)*
- Linux device-file transport. *(Done, #15; Linux only, write-only, system calls not bounded,
  not verified with `usblp`, decision 42.)*
- USB transport via optional PyUSB extra (`prent[usb]`). *(Done, #17; interface and endpoints
  selected from USB Printer Class descriptors, not supplied by the driver; `reading` refined
  once by `open()`; enumeration and claiming not bounded; not verified on hardware, decisions
  43 and 44.)*
- No automatic reconnect or retransmission after submission may have begun.

### M4 — Brother QL driver

The model and media registry is implemented as data for QL-700 and QL-820NWB with the media
`12`, `29`, `38`, `50`, `54`, `62` and `62x29` (issue #19), and extended to the 12 models of the
black-box reference dataset with 25 media and 233 supported combinations (issue #29). Monochrome image preparation and
Brother geometry validation and padding are implemented (issue #21). Uncompressed single-page
raster encoding for continuous media, with explicit orientation hypotheses and BR-HW01
diagnostic payloads, is implemented (issue #23), and covers all 12 catalogued models with
model-specific cutter commands and the catalogued `H-RLM` orientation (issue #31), with
PackBits compression where the model documents it (issue #33), and die-cut and round labels on
all 12 models (issue #35). The production `brother_ql_raster` driver is registered and prints
through `Printer` in simulation (issue #41).

- Model profiles and media tables for the models confirmed in M1. *(Initial scope done, #19:
  two models, seven monochrome media, a status for all 47 compatibility identifiers and
  dispositions of all 28 media on both models;
  `62red` and other models and media deferred.)*
- Image validation, padding, alignment, monochrome conversion (threshold, optional dither).
  *(Done, #21, except alignment and dithering: optional Pillow extra `prent[image]`;
  transparency over white, Pillow `"L"` luminance, exact threshold, no dithering; width,
  die-cut length and maximum length validated; short continuous labels centred in white
  padding, as Tusj does. Print-head alignment waits for BR-HW01 and belongs to encoding; dithering is
  deferred.)*
- Raster command encoding, compression where supported, two-colour where supported.
  *(Started, #23: uncompressed, single-page, continuous media, QL-700 and QL-820NWB;
  full-head lines under an explicit, unverified orientation hypothesis; BR-HW01 diagnostic
  payloads and procedure prepared. BR-HW01 partly resolved (#25): `H-LLM` approved for
  QL-820NWB (62 mm print-verified, margin side mechanically derived); `M 00` sent explicitly
  on QL-820NWB. PackBits compression done (#33) on the seven models that document it.
  Die-cut and round labels done (#35) on all 12 models. Multi-page framing and copies done
  (#37) on all 12 models. Speed and quality priority done (#39) on all 12 models. Two-colour
  framing is not started.)*
- Cut, feed, multi-page and multi-copy jobs.
  *(Encoding done: cutter and feed (#31), multi-page jobs and copies (#37). Driver mapping of
  `PrintOptions` done (#41). Hardware verification (BR-HW05, BR-HW06) is open.)*
- Driver registration, option mapping, job execution and outcome reporting. *(Done, #41:
  `SENT` and `UNKNOWN` only, no status read.)*
- Status packet decoding and error translation. *(Not started; TC-ST-03 and TC-ST-06 are the
  two mandatory Tusj requirements still missing, tusj-compatibility.md §13.)*
- Byte-level protocol tests with fixtures derived from the manufacturer documentation.
  *(Started, #23: hand-derived bytes for commands, framing and lines under named hypotheses.)*

### M5 — Integration and hardware verification

- End-to-end tests through mock transports and local test servers. *(Done for the Brother
  driver, #41: every supported combination through `Printer`, and a loopback TCP job.)*
- BR-HW01 orientation labels on QL-700 and QL-820NWB with the #23 payloads, then a maintainer
  decision on the production orientation. *(Started, #25: QL-820NWB 62 mm continuous done,
  `H-LLM` approved for it, margin side derived from the shared DK mechanics; QL-700 open;
  a narrow-tape `ALN-1` label stays a future validation task.)*
- Opt-in hardware tests; physical verification of at least QL-700 (USB) and QL-820NWB
  (network) if available, with endless and die-cut media, copies, cutting and error cases.
- Record results in `docs/hardware-verification.md`; list unverified models explicitly.

### M6 — Release preparation

- Tusj integration trial against a pinned Prent build.
- Release checklist from AGENTS.md §22; known limitations documented.
- Tag and publish **only with explicit approval**.

## v0.2.0 — Zebra

- ZPL bitmap printing through the same public API; EPL to be assessed.
- Variable resolution, gap and black-mark sensing, calibration and status queries as
  capabilities.
- Protocol references and provenance recorded before implementation.

## v0.3.0 — Intermec / Honeywell

- Selection of IPL, Fingerprint and/or Direct Protocol based on target models.
- Command language chosen per model and firmware, separately from the manufacturer.

## v0.4.0 — Discovery & Diagnostics

- Operator-initiated printer discovery per transport (no automatic network scanning).
- Driver-specific diagnostics and status reporting.
- Small diagnostic CLI, if justified.

## v1.0.0 — Stable SDK

- Stable public API, driver contract and transport contract.
- Documented compatibility and deprecation policy for third-party drivers.
- Hardware verification status documented for every model advertised as supported.

## Not yet scheduled

- TSC TSPL.
- Serial transport.
- Additional manufacturers and protocols.
