# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- Brother QL-700 over USB now reports `printed` (issue #49, architecture decision 60). A job
  whose status evidence is complete and consistent (one "printing completed" per page, then
  the return to receiving) without a printer error is `PRINTED`, and
  `Printer.status_capabilities().completion` is `SUPPORTED` for QL-700 over USB. Qualified by
  a passing hardware smoke test on 2026-12-07 (four labels, interval cutting, all four
  completion reports, no error) and the earlier QL-700 runs. Incomplete or surplus evidence
  stays `sent`, printer errors `failed`, a broken status channel `unknown`; every other model,
  and every other transport, is unchanged. The `JobEvidence` documentation no longer states
  that the printer clears the rest of a job after an error, which is not established. The
  hardware suite now expects `printed` for a model whose completion is verified.

### Fixed

- Brother QL status during USB job transmission (issue #47, architecture decision 59). A
  physical three-page QL-700 job printed correctly but received only one of its three
  "printing completed" packets, because status was read only after the whole job was written
  while the printer reports pages as it prints them. Over USB, a job larger than 16 KiB is now
  written in consecutive parts, and the status packets that arrived meanwhile are read between
  them (at most 10 ms per read), in order. A printer error read between parts stops the job:
  the rest is not sent, and the result is `FAILED` with `INTERRUPTED` submission. A broken
  status channel between parts stops only the reading (`UNKNOWN`, `COMPLETED`). Evidence
  rules, payloads, TCP and device-file behaviour are unchanged; incomplete evidence stays
  `sent`, and no model reports `printed`. New optional transport protocol `PollableTransport`
  (`poll(max_bytes, timeout)`), implemented by `UsbTransport` and `MockTransport`, with
  `Transmission.poll` and `Transmission.can_poll`; `job_result` accepts a `submission`
  keyword. Verified in simulation only: whether the printer drops unread packets, and whether
  this receives them all, awaits a physical retest.
- Brother QL status handling after physical QL-700 USB testing (issue #46). An "error occurred"
  packet answering `ESC i S` without a reply (the cover open) is now the status answer instead
  of being discarded until a timeout: `Printer.status()` returns the error and a print raises
  `PrinterError` with nothing sent. A reply still takes precedence over earlier packets. On
  QL-700 a reply with media type, width and length all 0 is now `no_media`, and error
  information 2 bit 0 is `replace_media` instead of `unknown_error_2_bit_0`; other models are
  unchanged. Reported media of type `00h` with a non-zero size is now unknown media
  (`form=None`) rather than no media. Regression tests replay the four status packets captured
  from the QL-700 (`tests/fixtures/brother_ql/status/`). An error-report answer still takes
  about one `read` timeout. Verified in simulation only; the corrected handling has not yet
  been retested on the printer.

### Added

- Automated Brother QL hardware smoke test, the normal hardware acceptance procedure:
  `sh run.sh smoke` in the hardware bundle (marker `smoke`). It queries the configured printer,
  submits one 4-page job with interval cutting and decides PASS or FAIL from the transmission,
  status packets and completion evidence alone, with no operator interaction; invoking it
  authorises the print. Any verdict other than pass is FAIL, and the complete diagnostic log is
  saved in `results/smoke-<time>/`. The interactive retest and diagnostics remain available
  separately. Test infrastructure only; no production code changed. Not yet run on hardware.
- Brother QL hardware acceptance suite and portable bundle (issues #25 and #48), test tooling
  only; no production code changed. The suite prepared for #25 is corrected after the first
  physical session. Its recording transport now implements exactly the protocols of the
  transport it wraps, so the USB transport stays pollable and the driver keeps reading status
  between a job's parts (decision 59). It records polls, received packets with timestamps, and
  accepted byte counts in memory during a print, and tags each status packet as received before,
  during or after transmission. Every print attempt ends with a durable result, including
  refusals before submission and exceptions, separating confirmed non-submission from uncertain
  submission. Wrong-media instructions name the loaded roll, not the job's media. The test
  motif's frame is closed as its visual criteria require (its text no longer erased the
  right-hand frame). Routine tests ask for visual pass/fail only; measurements remain in an
  opt-in diagnostics batch. Tests are grouped in batches by loaded roll and approved once per
  batch after a list of every print. Fault injection uses a configurable countdown and a long
  job, and a fault that did not occur is inconclusive rather than a driver failure. Each run
  ends with a verdict, and the report summarises driver failures, harness failures and
  inconclusive runs separately. A targeted retest sequence (`sh run.sh retest`) covers status
  and refused prints, printing and cutting, media mismatch, interruption and recovery, and
  die-cut media. The harness is regression-tested in CI against mock transports; nothing in
  it has been run on a printer since these corrections.
- Brother QL status reporting and print-outcome verification (issue #43, architecture
  decision 58). Over USB the `brother_ql_raster` driver decodes the documented 32-byte status
  packet: `Printer.status()` sends `ESC i S` and returns errors, state, loaded media, notices and
  the raw packet; a print sends a status request first (a printer error then raises
  `PrinterError` with nothing sent) and reads the status after the job within a bounded
  `completion_timeout` (a printer error is `FAILED`; a broken status channel `UNKNOWN`). Stale
  packets before the reply are never attributed to the job. Completion evidence is collected
  but gives `printed` for no model until BR-HW06 (D4-PRT). TCP and the device file still read
  no status (`sent`). New core types `PrinterState`, `ReportedMedia` and `StatusCapabilities`,
  keyword-only `PrinterStatus` fields, and `Printer.status_capabilities()` for effective status
  support per model, driver and connection (TC-ST-08), through an optional driver member; driver
  contract version 1 and every job payload are unchanged. `TransportError` gains a per-call
  indicator, `call_transferred_nothing`, so the status request never counts as job data: a job
  write confirmed to have transferred nothing still raises `NOT_STARTED`. The wait after a job
  ends at the completion sequence or an error, verified model or not; without such evidence a
  USB print returns after about 35 s with the defaults. Verified in simulation only.
- Project scaffolding: Hatchling packaging, typed `prent` package (`py.typed`), version
  `0.1.0.dev0`.
- Development tooling configuration for pytest, Ruff (including security rules) and mypy
  (strict).
- uv-managed development environment with a committed `uv.lock`.
- GitHub Actions CI using locked uv environments: linting, formatting, type checking, tests on
  Linux (amd64, arm64), Windows and macOS with Python 3.11–3.14, distribution builds, metadata
  checks and a clean wheel install with pip.
- Initial documentation: architecture, roadmap with release milestones (v0.1.0–v1.0.0),
  source provenance policy with approved decisions, protocol references and hardware
  verification policy.
- Tusj compatibility requirements (`docs/tusj-compatibility.md`): numbered, traceable
  requirements for replacing `brother-ql-next` in Tusj v0.4.0, maintainer decisions, a
  black-box inventory of user-visible model and media identifiers, threshold behaviour
  observations, migration risks and open questions for the Brother protocol documentation work.
- Provenance: approved decision on using `brother-ql-next` only as a black-box compatibility
  reference, and records for the Tusj review and the black-box inventory.
- Candidate model list (AGENTS.md §13, protocol references) extended with QL-1100NWB and
  QL-1115NWB. These are candidates only, not supported models.
- Brother QL protocol documentation foundation (`docs/protocols/brother/`, issue #4). It covers model and media applicability matrices for the 19 model and 28
  media compatibility identifiers; geometry, length and feed facts per head family; the raster
  command sequence, row encoding, compression, two-colour and cutting commands; the status
  packet and print-completion evidence; USB identifiers, endpoints and mass-storage mode;
  network and Linux device-file limitations; conflicts found in the references; open questions;
  and the specifications that still need physical verification. It also records the
  maintainer's technical decisions (compression settings, `printed` evidence, `sent` for
  write-only transports, orientation by hardware test pattern, port 9100 as a configurable
  default, optional device-file status, feed semantics, no guessing on conflicts) and classifies
  the remaining gaps into core, model/media, hardware and future items. Documentation only: no
  protocol code, data or fixtures.
- Protocol references: register of four primary Brother QL raster references (V6.0, QL-600
  1.02, QL-800 1.01, QL-1100 1.00) and three future references (ESC/P, P-touch Template,
  TD-4000D), with revisions, URLs, retrieval date and SHA-256 hashes, and four supplementary
  Brother support pages (QL-800 consumables, two FAQs, QL-820NWB specifications).
- Provenance: approved decision 5 (independent implementation of functional printer interfaces
  from public manufacturer documentation; residual contractual uncertainty accepted as project
  risk, no Brother licence or legal clearance claimed), resolving PV-01 to PV-04, and records
  for the Brother documentation review and the supplementary pages.
- Tusj compatibility: outcomes for the open manufacturer-documentation questions, issue #4
  decisions, requirements TC-CN-14 (configurable port 9100 default) and TC-PJ-08 (three-valued
  compression), risks R-17 to R-20, questions Q-18 to Q-22, and §12 summarising the issue #4
  results.
- Core SDK domain model (`prent.core`, issue #7), exported from `prent`. These are
  protocol-independent, immutable, validated types and rules:
  - three-state capability support (`Support`), `ModelCapabilities` and `ModelProfile`;
  - `Resolution` with independent horizontal and vertical DPI, exact millimetre-to-dot
    conversion with an explicit `Rounding` rule, and `PrintableArea` in dots;
  - physical `Media` in millimetres (`MediaForm`, `Color`) and the model/media compatibility rule
    `require_media_compatible`;
  - `PrintOptions` (copies, `CutMode`, `CompressionMode`, `Threshold`) and
    `resolve_compression` (disabled, preferred, required);
  - `PrintOutcome` (`sent`, `printed`, `failed`, `unknown`), `SubmissionState`, `PrintResult`
    with enforced invariants, and `PrinterCondition`;
  - `PrinterConfig`;
  - the public exception hierarchy rooted at `PrentError`. Every error carries an explicit
    submission state. Invalid or inconsistent `PrintResult` construction raises
    `InvalidPrintResultError`, which is both a `PrentError` and a `ValueError`.

  Only the domain model exists. There is still no driver, transport, image preparation or
  printing API.
- Public API documentation (`docs/api.md`), with traceability to the TC requirement IDs. Unit
  tests name these IDs in their docstrings.
- Maintainer decision D7-Q05 (BR-Q05), recorded in the architecture, Brother findings,
  models-and-media and Tusj compatibility documents. Supported model/media combinations are
  accepted. Unsupported and unknown combinations are rejected. There is no override in v0.1.0.
- Maintainer decisions for issue #7, recorded in `docs/architecture.md` (decisions 17 to 21):
  - Default threshold τ = 1/2 and default cut mode `NONE`. Tusj passes τ = 180/255 and
    `EACH_LABEL` explicitly.
  - Cut-at-end, rotation, dithering, colour mode and quality are deferred.
  - The connection error is named `TransportConnectionError`.
  - Invalid `PrintResult` construction raises `InvalidPrintResultError`.
  - The print execution contract direction is recorded for the driver contract issue. It is not
    implemented.
  - Feed and margin are resolved by the driver, not by a universal field. TC-MD-02 stays
    open.
- Driver contract, driver registry and `Printer` facade (issue #9), exported from `prent`.
  Tested in simulation with fake drivers only; Prent still ships no driver or transport.
  - `Driver`, a structural protocol, with contract version `DRIVER_CONTRACT_VERSION = 1`:
    `models()`, `media()`, `resolve()`, `prepare()`, `submit()`, `test_connection()` and
    `query_status()`. A driver identifier names a command-language implementation, not a
    manufacturer.
  - `PrintTarget` (driver, model, media and printable area), `JobGeometry` (effective raster
    size) and `PreparedJob` (bound target and options, a preview image that is always a new
    object, and the complete encoded job as an immutable `bytes` payload, which is the only
    input to submission).
  - `DriverRegistry` with explicit registration and lazy discovery through the `prent.drivers`
    entry-point group, `default_registry()` and `ENTRY_POINT_GROUP`. Duplicate identifiers are
    rejected. Missing, broken and incompatible plugins raise distinct errors, with the cause
    chained. Entry points with invalid identifiers are skipped with an actionable warning.
  - `Printer` facade: driver, model and media validation at construction without hardware
    access; capabilities and printable geometry; `prepare`, `print`, `print_image`,
    `test_connection` and `status`. `list_drivers`, `list_models` and `list_media` enumerate
    without hardware access, in a deterministic order.
  - Execution semantics of architecture decision 20: failures before submission are raised;
    operational failures once submission may have begun are returned as `FAILED` or
    `UNKNOWN` results; a job is submitted once and never retransmitted; driver programming
    errors propagate and do not establish that nothing printed.
  - `PrinterStatus` for status queries.
  - Exceptions `DriverLoadError`, `IncompatibleDriverError`, `DuplicateDriverError`,
    `PreparedJobError` and `DriverContractError`.
- `docs/driver-development.md`: the driver contract, the submission rules, plugin registration
  and contract versions.
- Maintainer-approved architecture decisions 22 to 32 (2026-12-05, issue #9): driver protocol,
  exact contract versioning, registry rules, lock-protected default registry with explicit
  injection, connection per operation, prepared-job ownership, execution normalisation, the
  `printed` capability check, exception objects in `PrintResult` (shallow immutability recorded
  as a known API limitation), protocol-oriented driver identifiers (the Brother QL raster driver
  will be `brother_ql_raster`; no other driver is registered or implemented) and prepared-job
  integrity.
- `docs/api.md`: a known-limitations section.
- Transport contract, connection parsing and mock transport (issue #11), in `prent.transports`.
  Tested in simulation only; Prent still ships no TCP, USB or device-file transport.
  - `Transport` and `ReadableTransport`, structural protocols: single-use lifecycle (`open`,
    `write`, `close`, context manager), partial writes, optional reading with partial reads.
    Transport errors state the connection's submission state, conservatively.
  - `TransportCapabilities` (`reading`, `timeouts`, three-state) and `require_readable`.
  - `TransportTimeouts`: per-operation `connect`, `write` and `read` limits in seconds, finite
    and positive, with provisional, general-purpose defaults of 5, 10 and 5 that are not
    hardware-verified (TC-CN-08, architectural part).
  - `TransportFactory` for dependency injection into drivers.
  - `Transmission`: sends one job's payload once over a transport and keeps the job's
    `SubmissionState`. It continues partial writes, never resumes a failed transmission, keeps
    the job state across read failures and classifies open and close failures. Cleanup
    failures never erase or downgrade the job's state.
  - `TransportContractError`, a `TransportError` subclass exported from `prent`, for a transport
    that breaks its contract (for example `write` reporting zero, negative, too many or
    non-integer bytes). It is never looped on, never counts towards completion and leaves the
    job at least `INTERRUPTED`.
  - `parse_connection`, `TcpAddress`, `UsbAddress`, `DeviceFileAddress`, `ConnectionScheme` and
    `DEFAULT_TCP_PORT` (9100): Tusj-compatible `tcp://`, `usb://` and `file:///dev/usb/lpN`
    identifiers, parsed without I/O and kept verbatim (TC-CN-01 to TC-CN-04, TC-CN-14).
    `tcp://host:` means the default port, as in Tusj. Non-ASCII digits in ports and device
    numbers, and host name labels over 63 characters, are rejected as approved exceptions to
    TC-CN-04. IPv6 is not supported yet.
  - `prent.transports.mock`: `MockTransport`, `MockFailure`, `MockTransportFactory` and
    `TransportRequest`, a deterministic, scriptable transport for driver tests (TC-PK-06).
- `docs/transport-development.md`: the transport contract, connection identifiers, timeouts,
  submission certainty and the mock transport.
- Maintainer-approved architecture decisions 33 to 40 (2026-12-05, issue #11): transport
  protocols, single-use lifecycle, connection-scoped errors, job transmission, per-operation
  timeouts set at driver construction, connection identifiers, the public mock in the wheel and
  connection parsing in the driver. Driver contract version 1 is unchanged.
- `docs/tusj-compatibility.md`: decisions D11-PORT, D11-STRICT, D11-CERT and D11-TMO, and the
  wording of TC-CN-04 with its approved exceptions.
- TCP transport (issue #13), in `prent.transports`: `TcpTransport` and `tcp_transport_factory`,
  using only the standard library. Tested with socket doubles and local loopback servers; not
  verified with any printer.
  - One connection per transport, opened only by `open()`; no reconnect, retry or user-space
    buffering; idempotent `close()` without lingering.
  - `write()` makes one `send()` call and returns the bytes the operating system accepted (no
    `sendall()`); `read()` returns 1 to `max_bytes` bytes and raises on end of stream.
  - `connect` is one deadline shared by every resolved address; `write` and `read` limits are
    applied per call. Name resolution of host names is not bounded, so a host-name transport
    reports `capabilities.timeouts` as `UNSUPPORTED`; IPv4 addresses are never looked up.
  - Socket failures map to `TransportConnectionError`, `TransportTimeoutError` (Python
    timeouts and operating-system `ETIMEDOUT`) or `TransportError`, chained; `send()` returning
    zero is a `TransportConnectionError` and an impossible return value a
    `TransportContractError`. Errors are `NOT_STARTED` only before the first `send()` call on
    the connection, `INTERRUPTED` afterwards (D11-CERT).
- `docs/transport-development.md`: a TCP transport section with lifecycle, timeouts, error
  mapping, submission state and limitations. Architecture decision 41.
- Linux device-file transport (issue #15), in `prent.transports`: `DeviceFileTransport` and
  `device_file_transport_factory`, using only the standard library. Tested with
  operating-system doubles on every platform and with a local named pipe on Linux; not verified
  with the `usblp` driver or any printer.
  - Linux only: importing works everywhere; constructing a transport on another operating system
    raises `ConfigurationError` (`NOT_STARTED`) before any device I/O.
  - One write-only, non-blocking descriptor per transport (`os.open()` with
    `O_WRONLY | O_NONBLOCK | O_NOCTTY | O_CLOEXEC`, never creating the path), released with
    `os.close()`; single use, no reopen, reconnect, retry or user-space buffering.
  - `write()` calls `os.write()` and returns the accepted count at once, partial counts included.
    `EAGAIN`/`EWOULDBLOCK` wait for readiness with `poll()` within one monotonic deadline per
    `write()` call, never restarted, and keep the connection's submission state.
  - `capabilities.reading` and `capabilities.timeouts` are `UNSUPPORTED`: there is no `read()`,
    and the `open`, `write` and `close` system calls are not bounded.
  - Open failures are `TransportConnectionError` (`NOT_STARTED`); a timeout before any possible
    transfer is `NOT_STARTED`; disconnection, other `os.write()` failures, zero returned and
    impossible return values (`TransportContractError`) are `INTERRUPTED` (D11-CERT).
- `docs/transport-development.md`: a device-file transport section with platform, lifecycle,
  timeouts, error mapping, submission state and limitations. Architecture decision 42, approved
  before implementation. `docs/hardware-verification.md` lists what remains to verify with
  `usblp`.
- USB transport (issue #17), in `prent.transports`: `UsbTransport` and `usb_transport_factory`
  (and `prent.transports.usb.MAX_TRANSFER_SIZE`). Tested with a fake PyUSB only; not verified
  with libusb, a USB device or a printer.
  - Optional dependency: `pip install "prent[usb]"` installs PyUSB (`pyusb>=1.2.1`). PyUSB is
    imported only when a transport is constructed; without it construction raises
    `ConfigurationError`. A missing native backend is a `TransportConnectionError` from
    `open()`.
  - `open()` enumerates by vendor and product ID, matches serials exactly (an unreadable serial
    never matches) and rejects several candidates with `ConfigurationError`.
  - Interface and endpoints come from USB Printer Class descriptors of the active configuration
    (class 07h, subclass 01h, protocol 01h or 02h; exactly one bulk OUT, plus one bulk IN for
    bidirectional). Ambiguous, inconsistent or missing printer interfaces are rejected;
    vendor-specific and IEEE 1284.4 interfaces are never selected; no manufacturer rules.
  - Claims only the selected interface; detaches a kernel driver only when one is active and
    the platform supports it, and reattaches only what it detached; releases and disposes on
    success and failure, keeping the original error. Never resets, reconfigures, reconnects or
    retransmits.
  - Bulk transfers of at most 16384 bytes with confirmed partial counts; reads skip zero-length
    packets within one deadline. Timeouts in whole milliseconds rounded up, never 0;
    `capabilities.timeouts` is `UNSUPPORTED`.
  - Errors are `NOT_STARTED` until the first bulk OUT transfer and `INTERRUPTED` from then on,
    because a failed PyUSB transfer reports no count (D11-CERT).
- `docs/transport-development.md`: a USB transport section. Architecture decisions 43 and 44.
  `docs/protocol-references.md` registers the USB-IF Printer Class definition 1.1;
  `docs/provenance.md` records it and the PyUSB dependency review.
- CI installs the wheel in clean environments both without and with the `usb` extra.
- Brother QL raster model and media catalogue (issue #19), in
  `prent.drivers.brother_ql_raster`. Data and validation only: no driver is implemented or
  registered, and there is no image preparation, raster encoding, status decoding or printing.
  Unit-tested against the documented values; not verified on hardware.
  - The complete compatibility inventory (19 models, 28 media) in inventory order, with an
    `IdentifierStatus` (`IMPLEMENTED`, `DOCUMENTED`, `UNDOCUMENTED`) and the references that list
    each identifier. Known identifiers are never reported as unknown: unimplemented models raise
    `UnsupportedModelError`, unimplemented media `UnsupportedMediaError`.
  - Model profiles for QL-700 (`BRO-QL-V6`) and QL-820NWB (`BRO-QL800-R101`): 300 × 300 dpi,
    720-pin head, 90-byte raster lines, continuous lengths of 150 to 11811 dots, three-state
    capabilities (compression supported on QL-820NWB only; two-colour unsupported on QL-700
    and unknown on QL-820NWB), the continuous feed-margin range of 35 to 1500 dots and the
    die-cut margin value (0 on QL-820NWB, `Unresolved("BR-C07", "BR-HW10")` on QL-700).
  - Physical media `12`, `29`, `38`, `50`, `54`, `62` (continuous) and `62x29` (die-cut), black
    only, and their documented dot geometry per head family: tape width, width offset, pin
    layout, printable area, die-cut label length and length offset. Margin sides are kept as
    documented, with orientation unresolved (BR-C03, BR-HW01).
  - `media_support` and `resolve` apply D7-Q05 for all 28 media on both models: documented and
    implemented media are supported; `QL-700` + `102`, `102x51` and `102x152` are unsupported;
    everything else, including `QL-820NWB` + `102`, `18`, `39x90`, `62red` and documented media
    not implemented yet, is unknown and rejected with `IncompatibleMediaError` and a note giving
    the reason.
- Maintainer decisions D19-SCOPE, D19-IDS, D19-102, D19-Q02, D19-GEO and D19-PV, recorded in
  the Brother findings and the Tusj compatibility document; architecture decisions 45 to 47;
  `docs/api.md` documents the catalogue.
- CI checks that the wheel contains the Brother catalogue.
- Monochrome image preparation (issue #21), with Pillow as the optional extra `prent[image]`
  (`pillow>=10.4.0`). Unit-tested with synthetic images; not verified on hardware.
  - `prent.imaging`: `to_monochrome` converts `1`, `L`, `LA`, `RGB`, `RGBA` and palette images
    (with or without transparency) to a new mode `"1"` image: transparency composited over
    white, Pillow's `"L"` luminance, black when *L* / 255 < τ exactly as `Threshold`, applied
    with a lookup table, no dithering. Other modes, multi-frame and empty images are rejected
    with `ImageValidationError`. Also `check_image`, `pad_centred`, `centred_padding`, `threshold_table`,
    `SUPPORTED_MODES`, `DEFAULT_THRESHOLD` (τ = 1/2), `BLACK` and `WHITE`. Pillow is imported
    lazily; without it, conversion raises `ConfigurationError` naming `prent[image]`.
  - `prent.drivers.brother_ql_raster.prepare_image` and `PreparedImage`: the image width must
    equal the documented printable width; die-cut images must match the printable length;
    continuous images over the model's maximum are rejected and those under the minimum are
    centred in white padding as Tusj does (`top = missing // 2`, odd extra row at the bottom);
    images already at the minimum are unchanged. `PreparedImage` owns its pixels, reports the
    effective `JobGeometry` and the top and bottom padding, and returns new copies for previews. No head
    alignment, byte order, encoding or driver registration.
  - Tests cover every grey level 0 to 255 against hand-derived boundaries, every alpha level,
    the supported and rejected modes, immutability, both models and all seven media.
- Architecture decisions 48 (monochrome conversion) and 49 (Brother image preparation).
- CI installs the wheel in a clean environment with the `image` extra, checks that Pillow is
  absent without it, and runs the image tests against the wheel with Pillow 10.4.0.
- Uncompressed Brother QL raster encoding and orientation diagnostics (issue #23), in
  `prent.drivers.brother_ql_raster`. Byte-tested with hand-derived values under named
  orientation hypotheses; the physical orientation is **not** established and nothing was
  printed. Not a driver: no `PreparedJob`, no registration, no transport use.
  - `commands`: documented raster commands as pure byte primitives (`invalidate`, `initialize`,
    `switch_to_raster_mode`, `automatic_status_notification`, `print_information`,
    `various_mode`, `cut_every`, `expanded_mode`, `margin`, `raster_graphics`,
    `print_with_feeding`), `MediaTypeCode` and the print-information flag constants.
  - `raster`: `RasterOrientation` with `MarginSide`, `LineEnd` and `BitOrder`, the eight named
    `ORIENTATION_HYPOTHESES` (`H-LFM` … `H-RLL`) and `orientation_hypothesis`, with no default;
    `pack_raster_line` builds 90-byte full-head lines with blank margin pins, black as 1;
    `raster_rows` reads a `PreparedImage` without thresholding or padding again.
  - `job`: `encode_prepared_image` and `encode_raster_job` build one uncompressed, single-page
    job on continuous media with the documented per-model framing (QL-700: 200 invalidate
    bytes, no `ESC i a` or `ESC i !`; QL-820NWB: 400 invalidate bytes, `ESC i a 01`,
    `ESC i ! 00`). `RasterJobSettings` requires an orientation, explicit `CutterSettings`
    (`CUT_EACH_LABEL`, `NO_CUT`) and an explicit printer-recovery choice (BR-C11); the margin
    defaults to the documented minimum of 35 dots. Die-cut media (QL-700: BR-C07), non-black
    media and out-of-range margins are rejected. No compression, two-colour, 600 dpi or
    multi-page encoding.
  - `diagnostics`: original asymmetric test patterns `BR-HW01-ORI-1` (62 mm: frame, chiral "F",
    first/last-byte blocks, byte ruler, MSB and LSB combs, diagonal hatch) and `BR-HW01-ALN-1`
    (narrow-media alignment), and `diagnostic_payload`, which encodes them with the production
    encoder and names every setting in the payload identifier. Nothing is sent.
  - `RasterCommandSet` on `BrotherModel.commands`: the documented framing per model.
- `docs/hardware-verification.md`: the BR-HW01 procedure (select the printer and media,
  generate one identified payload, send it once with the existing transport, inspect, record)
  and how each observation establishes or rejects a hypothesis.
- Architecture decision 50 (proposed, awaiting review); issue #23 provisional choices P23-ORI to
  P23-DIE in the Brother findings; a provenance record awaiting review.
- CI checks that the wheel contains the encoder modules and runs the encoder and diagnostics
  tests against the wheel with Pillow 10.4.0.
- First physical Prent prints (issue #25): two BR-HW01 orientation labels on a QL-820NWB over
  TCP with 62 mm continuous tape, recorded in `docs/hardware-verification.md`. The maintainer
  approved `H-LLM` as the QL-820NWB production orientation (D25-ORI), a partial resolution of
  BR-HW01: print-verified on 62 mm; the asymmetric margin side is mechanically derived from the
  shared DK roll registration and label exit (D25-MECH), with conflicting external reports kept
  as [X]. QL-700 stays open, and the encoder is unchanged.
- Provenance decision 6: reviewed, permissively licensed implementations may be used as
  technical references, with evidence tags [E] (external implementation reference) and [X]
  (external hardware observation); corroborated external evidence may inform provisional
  decisions; code, tables and output are never copied. A review of `thermal-label/brother-ql`
  and its harness keeps that project to [X] hardware reports only.
- `br_hw01_send.py` writes and flushes a `send-intent` event before transmitting and refuses a
  payload with an unmatched intent, treating it as possibly transmitted.
- Manual BR-HW01 scripts `tests/hardware/br_hw01_generate.py` and `br_hw01_send.py`: generate
  one payload with its SHA-256, and send it once through an existing transport, refusing a
  payload that was already sent. Not collected by pytest; never run in CI.
- Brother QL black-box reference dataset (issue #27): 624 observations [B] of 12 official
  Brother Linux driver sets as a test fixture, with its provenance, regeneration procedure and a
  review of every observation (`docs/protocols/brother/blackbox-reference.md`): 50 applicable,
  47 conflicting, 491 deferred, 36 excluded. New findings BR-C21 to BR-C26 and questions BR-Q18
  to BR-Q21, decided by the maintainer: the [B] evidence class and the provenance record are
  approved (D27-BB); the laboratory's bit numbering is confirmed (D27-COORD); BR-C02 and BR-C04
  stay unresolved (D27-C02). The driver licence review (PV-05) stays open. The dataset keeps
  `review_required: true`. Regression tests in `tests/protocol/` check the dataset's structure
  and dispositions, and that Prent's catalogue, preparation and encoder reproduce the
  applicable geometry and leave the raster unchanged under the cutter and feed settings. The
  issue #27 design decisions for copies, feed, padding and driver equivalence (D27-COPY to
  D27-NOINFER) are recorded. No runtime code changes.
- Brother QL catalogue expansion (issue #29): model profiles for the 12 models of the black-box
  reference dataset (QL-550, QL-570, QL-580N, QL-650TD, QL-700, QL-800, QL-810W, QL-820NWB,
  QL-1050, QL-1060N, QL-1100, QL-1110NWB), each from its own reference, and all 25 documented
  media (adding `102`, `103`, `17x54`, `17x87`, `23x23`, `29x42`, `29x90`, `39x48`, `52x29`,
  `54x29`, `60x86`, `62x100`, `102x51`, `102x152`, `103x164`, `d12`, `d24`, `d58`). 233
  supported model/media combinations, up from 14. Per-family geometry tables for V6-720,
  R101-720, V6-1296 and R100-1296. Maintainer decisions D29-Q02 (name correspondence approved)
  and D29-OEM (consistent model-specific driver output takes precedence over conflicting
  documentation for raster geometry; media identification stays with the documentation).
  - `BrotherModel.raster_orientation`: `H-RLM`, the D27-ORI rule, on every implemented model.
  - `HeadFamily.observed_geometry`: BR-C02, BR-C04 and BR-C22 to BR-C25 resolved from the
    drivers' output, each media mapped to the finding that keeps its documented value on
    record. BR-C26 (103 mm on QL-1050/1060N) stays unknown.
  - `MediaGeometry.print_information_width_mm`: `ESC i z` width 104 for 103 mm media, used by
    the encoder.
  - Black-box review: 396 observations activated as regression tests (446 applicable,
    0 conflicting, 142 deferred, 36 excluded), with tests that the catalogue supports exactly
    the combinations the model's reference identifies. The 47 documentation discrepancies stay
    on record. The dataset is unchanged.
  - The QL-550 (no `ESC i K`) and QL-650TD (no `ESC i A`) encoder limitations are recorded for
    subsequent encoder work.
  - Documentation: models-and-media.md §9 (catalogue, evidence per property, unresolved
    geometry), blackbox-reference.md §12 and §13.
- Brother QL multi-page jobs and copies (issue #37, architecture decision 55).
  - `encode_prepared_images(prepared, settings, *, copies=1)` and
    `encode_raster_labels(combination, labels, settings, *, copies=1)`: several labels of one
    model and media, each `copies` times, as one job of `len(labels) * copies` pages, in label
    order with each label's copies consecutive (`AABBCC`).
  - Initialisation once per job; every page carries the model's control codes, with `ESC i z`
    n9 0 on the first page and 1 on later pages and its own line count; `0C` ends every page but
    the last, `1A` the last. New command primitive `print_page()` (`0C`).
  - Copies are repeated raster data (D27-COPY): each label is packed and compressed once and
    its copies reuse the bytes. No printer copy command is sent.
  - The cutter commands go on every page; `ESC i A n` counts the pages of the expanded job.
    Continuous, die-cut and round media, compressed and uncompressed, on all 233 supported
    combinations. Mixed media, empty label lists and invalid copy counts are rejected before
    any byte; an invalid label anywhere rejects the whole job.
  - Black-box review: the 54 multipage observations are activated (524 applicable, 64
    deferred, 36 excluded): Prent reproduces each observed page sequence (`ABC`, `AAA`,
    `AABBCC`) on all 12 models. The dataset is unchanged.
  - Single-page output is byte-for-byte unchanged.
- Brother QL speed and quality priority (issue #39, architecture decision 56).
  - `PrintPriority` (`SPEED`, `QUALITY`) and the three-state capability
    `ModelCapabilities.quality_priority` (default `UNKNOWN`) in the core; both additive.
  - `RasterJobSettings.priority`, `SPEED` by default: default output is byte-for-byte
    unchanged. `QUALITY` sets bit 6 (`40h`) of `ESC i z` n1 on every page and keeps every other
    flag (`86h` → `C6h` on continuous tape with printer recovery; `0Eh`/`8Eh` → `4Eh`/`CEh` on
    die-cut and round media). Raster content, line count, dimensions, orientation and
    resolution are unchanged. New constant `commands.PRINT_INFORMATION_QUALITY_PRIORITY`;
    `print_information` accepts the flag.
  - All 12 catalogued models support quality priority (V6, QL800 and QL1100 define the flag);
    `QUALITY` on a model whose support is not established raises
    `UnsupportedCapabilityError` before any byte is produced.
  - Continuous, die-cut and round media, single- and multi-page jobs, compressed and
    uncompressed, on all 233 supported combinations.
  - Black-box review: the 36 quality observations are activated (560 applicable, 28 deferred,
    36 excluded). The dataset is unchanged.
- Brother QL die-cut and round label encoding (issue #35, architecture decision 54).
  - Single-page jobs on die-cut and round media: `ESC i z` type `0Bh` with width, length and
    their validity flags, exactly the printable length in raster lines, `ESC i d 00 00`;
    cutter and compression as for continuous media. All 155 catalogued combinations on the
    12 models.
  - D35-FEED: the die-cut margin of QL-550, QL-570, QL-580N and QL-700 is 0, from 50 official
    driver observations [B]; BR-C07 is resolved for implementation (supersedes the BR-C07
    clause of D4-FEED).
  - `RasterJobSettings.margin_dots`: `None` now means the documented value for the media (0 on
    die-cut and round media); any other die-cut margin raises `InvalidPrintOptionsError`.
  - D35-LEN: `ESC i z` sends the nominal size, as the official drivers do (`102x152` as
    102 × 152, `60x86` as 60 × 86), not the status-table lengths (BR-C17, BR-C18). The 103 mm
    width 104 (QL1100's example) is confirmed by eight driver captures (D35-W104); no runtime
    change.
  - Black-box review: the end-to-end encoder regression test covers all 155 die-cut and round
    observations (389 cases). No disposition changes; the dataset is unchanged.
  - Continuous-media output is byte-for-byte unchanged.
- Brother QL PackBits raster compression (issue #33, architecture decision 53).
  - `prent.drivers.brother_ql_raster.compression`: a pure, deterministic PackBits encoder
    (repeat runs of 3–128 bytes, literal runs of 1–128, never `80h`) and per-line compression
    with a literal fallback for lines that would grow, for 90- and 162-byte lines.
  - `RasterJobSettings.compression` (`CompressionMode`, `DISABLED` by default): `PREFERRED`
    and `REQUIRED` compress on QL-580N, QL-810W, QL-820NWB, QL-1050, QL-1060N, QL-1100 and
    QL-1110NWB with `M 02`, PackBits lines and `Z` for blank lines; elsewhere `PREFERRED` falls
    back to uncompressed and `REQUIRED` raises `UnsupportedCapabilityError`.
  - Command primitives `select_tiff_compression()` (`4D 02`) and `zero_raster_graphics()`
    (`5A`).
  - Black-box review: the 21 `compressed` observations are activated (470 applicable,
    118 deferred, 36 excluded), checked with an independent test decoder. Finding BR-C27
    records that a 162-byte line cannot be one literal run.
- Model-specific Brother QL command generation and cutter control (issue #31, architecture
  decision 52): single-page, uncompressed continuous-media jobs encode on all 12 catalogued
  models.
  - Cutter commands follow each model's reference: `ESC i M` on every model, `ESC i A` and
    `ESC i K` only where defined. Auto cut after every label is encoded on QL-550 and QL-650TD
    without `ESC i A`; QL-550 needs no `ESC i K` for it. A requested interval other than 1
    without `ESC i A`, or a cut at end without auto cut on QL-550, raises
    `UnsupportedCapabilityError` (`UNSUPPORTED`).
  - `RasterJobSettings.orientation` is optional: `None` applies the model's catalogued rule,
    `H-RLM` (D27-ORI). An explicit hypothesis still overrides it.
  - The feed margin is tested as non-destructive on all 12 models: it changes only `ESC i d`,
    never a raster line or the `ESC i z` line count, and out-of-range values are rejected,
    never clamped (D27-NOFEED).
  - Black-box review: the 3 QL-550 `no-cut` observations are activated (449 applicable,
    139 deferred, 36 excluded); the end-to-end encoder test covers 234 continuous
    observations, up from 216, and also checks the default orientation.
- Production Brother QL raster driver (issue #41, architecture decision 57):
  `BrotherQLRasterDriver`, registered as the `prent.drivers` entry point `brother_ql_raster`,
  so that `Printer(driver="brother_ql_raster", ...)` prints the 12 catalogued models and 233
  model/media combinations (continuous, die-cut and round) over TCP, USB and the Linux device
  file. It composes the catalogue, image preparation, the raster encoder and the transports;
  no protocol logic is added. One image or a list of images per job, copies as pages of one
  job, one transmission, never retried; a completed transmission is `sent` (no status is read
  yet, so never `printed`), a failure that may have reached the printer `unknown`.
- `PrintOptions.priority` (`PrintPriority`, default `SPEED`), `PrintOptions.cut_interval` with
  the new `CutMode.INTERVAL`, `CutMode.END_OF_JOB`, and `PrintOptions.feed_margin_dots`
  (default `None`: the driver's documented margin) (issue #41). All are additive: existing
  calls are unchanged.
- `prent.transports.default_transport_factory`: selects the TCP, USB or device-file transport
  from the connection scheme, without I/O (issue #41).
- Tusj compatibility review of every mandatory requirement against the public API
  (`docs/tusj-compatibility.md` §13): 46 implemented, 9 partial, 2 missing (status decoding,
  TC-ST-03 and TC-ST-06).

### Changed

- Brother QL job encoding (issue #31): QL-550 jobs are no longer rejected, and QL-650TD
  accepts `CUT_EACH_LABEL`. Every job that encoded before encodes to the same bytes.
- Brother QL raster orientation decided (D27-ORI, issue #27): `H-RLM` is the implementation
  rule, with the official drivers' raster output as the reference, on the evidence of 311
  consistent asymmetric black-box observations. It supersedes the margin letter of D25-ORI and
  its mechanical deduction (D25-MECH); the 62 mm QL-820NWB prints are consistent with it.
  Physical prints are ordinary integration tests, not an approval gate. No runtime code
  changes: the encoder still takes an explicit orientation. *(Issue #31: the encoder applies
  the catalogued rule when none is given.)*
- Brother QL raster jobs for QL-820NWB now select no compression explicitly (`M 00`, after
  `ESC i d`), because the reference documents no default compression mode and does not say that
  `ESC @` resets it (P25-CMP, issue #25). `RasterCommandSet` gains
  `select_compression`. QL-700 jobs are unchanged. The QL-820NWB BR-HW01 payloads change size
  (+2 bytes) and SHA-256.
- Architecture decision 50 and the issue #23 provenance record are approved; decision 51
  (explicit `M 00`) is added and adopted, with its provenance record (issue #25).
- The BR-HW01 procedure in `docs/hardware-verification.md` points to the manual scripts and
  classifies errors from opening and closing the transport with `Transmission.classify`.
- License copyright holder set to Ronny Eia.
- `docs/architecture.md`: the core is marked as implemented, and architectural decisions 11 to
  21 are added.
- AGENTS.md §15: the exception list names `TransportConnectionError` instead of
  `ConnectionError`, and adds `InvalidPrintResultError`.
- `docs/provenance.md`: the current state now describes the core source code, including the
  driver contract, registry, facade and fake test drivers.
- `DriverNotFoundError` accepts and reports the available driver identifiers (`.available`).
- `docs/architecture.md`: decisions 5 to 8 are marked implemented; decision 7 is revised so that
  the driver opens its transport per operation. The open questions on the contract shape and on
  when media is validated are resolved.
- pytest imports shared test helpers from `tests/support`.
- AGENTS.md §15 lists `TransportContractError`.
- AGENTS.md and `docs/tusj-compatibility.md`: the illustrative driver identifiers are now
  `brother_ql_raster` and `zpl`. Mapping Tusj's `brother_ql` configuration value stays in Tusj.
- `docs/architecture.md`, `docs/api.md`, `docs/driver-development.md`, README, ROADMAP and
  `docs/provenance.md` describe the transport layer; the open question on timeouts is replaced
  by decision 37 and a narrower question on per-printer timeouts.
- Transport contract (decision 43, amending decision 33): `TransportCapabilities.reading` may
  change once, from `UNKNOWN` to `SUPPORTED` or `UNSUPPORTED`, when `open()` succeeds; a failed
  `open()` publishes nothing, the value is kept after `close()`, `timeouts` never changes and
  capability objects stay immutable. `reading` describes byte reception only. Drivers check
  readability after `open()`. Driver contract version 1 is unchanged.
- USB interface and endpoint selection is made by the transport from standard descriptors
  (decision 44), instead of being supplied by the driver as previously planned.
- PyUSB is added to the `dev` dependency group so that tests check the real PyUSB API.
- `docs/provenance.md`: the USB-IF Printer Class 1.1 and PyUSB records from issue #17 are approved
  by the maintainer (D19-PV), the USB record is back inside the records table, and a record for
  the Brother catalogue awaits review.
- BR-Q02 and Q-21 are partly resolved; `docs/protocols/brother/`, `docs/protocol-references.md`,
  `docs/hardware-verification.md`, README and ROADMAP describe what the catalogue implements.
- `docs/api.md`: the introduction no longer says that Prent ships no concrete transport.
- Architecture decisions 45 to 47 and the provenance record of the Brother catalogue are
  approved by the maintainer (issue #21).
- AGENTS.md §5, §7 and §8 match the adopted architecture: the Brother package is
  `prent.drivers.brother_ql_raster`, `prent.imaging` is listed, the device-file module is
  `device_file`, and the USB transport selects interfaces from descriptors (decision 44).
- Pillow is added to the `dev` dependency group so that tests use the real Pillow API.
- `docs/api.md`, `docs/architecture.md`, `docs/protocols/brother/`, `docs/protocol-references.md`,
  `docs/provenance.md`, README and ROADMAP describe the raster encoder and state that the
  raster orientation (BR-HW01), BR-C11, BR-Q07/BR-HW10 and BR-HW05 remain open.
- The Brother package boundary test allows typing-only imports of the package's own modules.
- `docs/tusj-compatibility.md`: TC-IM-05 keeps Tusj's centred minimum-length padding and records
  the split of an odd extra row (bottom); risk R-21, raised against a withdrawn bottom-padding
  specification, is resolved. D21-GEO and architecture decision 49 are amended accordingly.

[Unreleased]: https://github.com/eiaro/prent/commits/main
