# Prent — Engineering and Agent Guidelines

## 1. Project identity

**Prent** is an extensible, vendor-independent Python SDK for thermal label printers.

Prent provides a consistent programmatic interface for encoding, transmitting and monitoring print jobs across different printer manufacturers, models, communication protocols and transport mechanisms.

The project is independently maintained and licensed under MIT.

Tusj (`https://github.com/eiaro/tusj`) is the initial consumer, but Prent must remain a standalone library without dependencies on Tusj.

### Initial scope

- Brother QL thermal label printers.
- Raster image printing.
- Continuous and die-cut media.
- Monochrome and supported two-color printing.
- Network, USB and Linux printer-device communication.
- Model-specific capabilities.
- Printer status and error reporting.
- Extensible driver architecture.

### Future scope

- Zebra ZPL and EPL.
- Intermec and Honeywell IPL, Fingerprint and Direct Protocol.
- TSC TSPL.
- Additional printer manufacturers and protocols.
- Native printer commands.
- Printer discovery and diagnostics.
- Independently distributed third-party drivers.

Future requirements should inform architectural decisions without causing premature implementation.

---

## 2. Engineering principles

The following requirements are fundamental:

- Correctness before convenience.
- Explicit behavior before implicit assumptions.
- Composition before inheritance.
- Small, cohesive modules.
- Stable, typed public interfaces.
- Minimal runtime dependencies.
- Deterministic protocol encoding.
- Hardware-independent automated testing.
- Backward compatibility where practical.
- Capability-driven behavior.
- Clear separation of responsibilities.
- Documented architectural decisions.
- No unnecessary abstractions.

Do not introduce complexity solely to accommodate hypothetical future requirements.

Prefer simple, extensible implementations over elaborate frameworks.

---

## 3. Licensing and source provenance

Prent is licensed under the MIT License.

All contributions must be compatible with this licensing model.

### Mandatory requirements

- Implement printer protocols using official manufacturer documentation and independently obtained factual specifications.
- Document protocol references, document revisions and applicable printer models.
- Preserve applicable third-party copyright and license notices.
- Verify the provenance and licensing of any externally sourced implementation before incorporating it.
- Maintain `docs/provenance.md`.
- Maintain third-party notices where applicable.

### Prohibited practices

- Copying GPL implementation code into Prent.
- Translating GPL code into another language and treating it as independently licensed.
- Mechanically restructuring GPL code to avoid its licensing requirements.
- Using GPL implementations as implementation templates.
- Removing or modifying upstream copyright notices.
- Assuming that publicly accessible source code is permissively licensed.

Existing projects such as `brother-ql`, `brother-ql-next` and `ohbrother` may establish interoperability requirements or identify functionality that users expect. Their implementation code must not be incorporated without a documented and approved provenance assessment.

Prefer independently derived protocol fixtures based on manufacturer documentation.

If licensing or provenance is uncertain, stop the affected implementation and document the uncertainty.

Do not claim legal compliance or independent implementation unless supported by evidence.

---

## 4. Supported development environment

### Language

- Python 3.11 or newer.
- Support currently maintained Python versions where practical.
- Use modern Python typing.
- Use `pathlib` for filesystem paths.
- Use dataclasses for suitable immutable domain objects.
- Use standard-library functionality where practical.

### Toolchain

- Hatchling for package builds.
- pytest for testing.
- Ruff for linting and formatting.
- mypy for static type checking.
- GitHub Actions for continuous integration.
- PyPI for release distribution.

### Platform targets

- Linux amd64.
- Linux arm64.
- Raspberry Pi.
- Windows.
- macOS where transport support permits.

Platform-specific functionality must be isolated and explicitly documented.

Importing Prent must not require connected hardware, elevated privileges or installed USB drivers.

---

## 5. Architecture

Prent consists of four principal architectural layers:

1. Public SDK and domain model.
2. Driver and printer-protocol implementations.
3. Transport implementations.
4. Optional printer-specific discovery and diagnostics.

Dependencies must flow toward stable core interfaces.

The core must not import manufacturer-specific implementations.

Printer drivers may depend on the core and transport interfaces.

Transports must not contain printer-protocol encoding logic.

### Suggested repository structure

```text
prent/
├── AGENTS.md
├── CLAUDE.md
├── README.md
├── ROADMAP.md
├── CHANGELOG.md
├── LICENSE
├── pyproject.toml
├── docs/
│   ├── architecture.md
│   ├── driver-development.md
│   ├── transport-development.md
│   ├── protocol-references.md
│   ├── provenance.md
│   └── hardware-verification.md
├── src/
│   └── prent/
│       ├── __init__.py
│       ├── py.typed
│       ├── core/
│       │   ├── driver.py
│       │   ├── printer.py
│       │   ├── capabilities.py
│       │   ├── media.py
│       │   ├── jobs.py
│       │   ├── status.py
│       │   ├── registry.py
│       │   └── exceptions.py
│       ├── imaging.py
│       ├── transports/
│       │   ├── base.py
│       │   ├── tcp.py
│       │   ├── usb.py
│       │   ├── device_file.py
│       │   └── mock.py
│       └── drivers/
│           └── brother_ql_raster/
│               ├── driver.py
│               ├── models.py
│               ├── media.py
│               ├── geometry.py
│               ├── preparation.py
│               ├── raster.py
│               ├── compression.py
│               └── status.py
└── tests/
    ├── unit/
    ├── integration/
    ├── protocol/
    ├── hardware/
    └── fixtures/
```

This structure is a target architecture, not a requirement to create empty modules prematurely.
Driver packages are named after the driver identifier, one package per command language
(`docs/archive/architecture-decisions.md`, decisions 31 and 45). Reusable, printer-independent image operations
live in `prent.imaging`, outside `prent.core` (decision 48).

---

## 6. Public SDK

The public API must provide a consistent interface across printer manufacturers.

Illustrative usage:

```python
from prent import Printer

with Printer(
    driver="brother_ql_raster",
    model="QL-820NWB",
    connection="tcp://192.168.1.100:9100",
    media="62",
) as printer:
    result = printer.print_image(image, copies=2)
```

A future ZPL driver (for example for Zebra printers) should use the same high-level interface:

```python
with Printer(
    driver="zpl",
    model="ZD421",
    connection="tcp://192.168.1.101:9100",
    media="50x30",
) as printer:
    result = printer.print_image(image)
```

These examples describe the intended API direction. They are not an already approved implementation contract.

The public API should expose:

- Printer configuration.
- Driver selection.
- Model selection.
- Media selection.
- Capability inspection.
- Image preparation.
- Print submission.
- Print results.
- Status retrieval.
- Connection testing.
- Supported model enumeration.
- Supported media enumeration.

Public interfaces must not expose Brother-specific implementation details.

Prefer synchronous APIs initially. Do not introduce asynchronous programming unless justified by an approved requirement.

---

## 7. Driver architecture

Printer drivers are responsible for printer-specific behavior.

A driver should implement or expose:

- Stable driver identifier.
- Supported models.
- Model capabilities.
- Supported media.
- Print-option validation.
- Image preparation.
- Print-job encoding.
- Job execution.
- Status interpretation.
- Printer-specific error translation.

The driver contract must permit both stateless raster submission and stateful printer-protocol interactions.

Do not assume all printer languages operate identically.

### Plugin discovery

Use Python package entry points for independently distributed drivers.

Proposed entry-point group:

```toml
[project.entry-points."prent.drivers"]
brother_ql_raster = "prent.drivers.brother_ql_raster:BrotherQLRasterDriver"
```

Future external packages may register additional drivers:

```toml
[project.entry-points."prent.drivers"]
zpl = "prent_zpl:ZplDriver"
```

Requirements:

- Stable driver identifiers.
- Deterministic discovery.
- Explicit registration for tests and embedded applications.
- Detection of duplicate identifiers.
- Clear errors for unavailable drivers.
- Documented plugin API compatibility.
- No automatic installation of missing plugins.
- No remote plugin downloading.
- No arbitrary filesystem scanning for executable Python modules.

External drivers are trusted executable code installed by the application operator.

The driver registry should remain simple.

---

## 8. Transport architecture

Transports provide communication primitives without interpreting printer commands.

Initial transports:

| Transport | Purpose |
|---|---|
| TCP | Raw network printer communication |
| USB | Direct USB communication using PyUSB |
| Device file | Linux printer devices |
| Mock | Deterministic automated testing |

Future transports may include serial communication and additional operating-system printing interfaces.

### Connection identifiers

Preserve established connection conventions where practical:

```text
tcp://192.168.1.100:9100
tcp://printer.example.local:9100
usb://0x04f9:0x209d
usb://0x04f9:0x209d/SERIALNUMBER
file:///dev/usb/lp0
```

Connection parsing must be independently testable.

Transport capabilities must distinguish between:

- Write-only communication.
- Bidirectional communication.
- Timeout support.
- Device discovery.
- Connection persistence.
- Status availability.

### Transport responsibilities

- Connection lifecycle.
- Resource ownership.
- Read and write operations.
- Timeout enforcement.
- Partial-write handling.
- Transport error reporting.
- Resource cleanup.

The USB transport selects its interface and endpoints from standard USB Printer Class descriptors, not from driver-supplied, device-specific rules (`docs/archive/architecture-decisions.md`, decision 44).

Do not force printer-specific USB behavior into a generic transport.

Never silently ignore incomplete writes.

Never automatically reconnect and retransmit an ambiguous print submission.

---

## 9. Capability-driven design

Printer behavior must be determined by explicit model capabilities rather than manufacturer-wide assumptions.

Relevant capabilities include:

- Horizontal and vertical resolution.
- Printable width.
- Minimum and maximum print length.
- Continuous media.
- Die-cut media.
- Gap sensing.
- Black-mark sensing.
- Automatic cutting.
- Partial cutting.
- Two-color printing.
- Compression.
- Bidirectional status reporting.
- Native copy handling.
- Supported transports.
- Supported print-quality modes.

Additional capabilities should be introduced when needed by actual drivers.

Unknown capabilities must not be represented as supported.

Distinguish:

- Supported.
- Unsupported.
- Unknown or unverified.

Do not assume:

- All printers use 300 DPI.
- All Brother QL printers have 720-dot print heads.
- Every printer supports cutting.
- Every transport provides status.
- Every printer supports the same media.
- Every printer supports compression.

Use model-specific profiles to represent differences.

---

## 10. Media model

Media and printer models are separate concepts.

The media model should support:

- Stable media identifier.
- Physical width.
- Physical length, where applicable.
- Printable width and height.
- Continuous media.
- Die-cut media.
- Round labels.
- Media-specific margins.
- Feed requirements.
- Supported colors.
- Sensor requirements.

Physical dimensions should use millimeters.

Raster dimensions should use integer dots.

Conversion between physical dimensions and raster dimensions must use the selected printer's resolution and documented rounding rules.

Do not embed a global DPI assumption into the core media model.

Printer-specific media compatibility must be validated by the driver.

Brother-specific media identifiers should be preserved where practical for migration compatibility with Tusj.

---

## 11. Print jobs and outcomes

Print jobs must have explicit options.

Potential options include:

- Number of copies.
- Cutting behavior.
- Image rotation.
- Print quality.
- Thresholding.
- Dithering.
- Color mode.
- Compression preference.

Drivers must validate requested options against capabilities.

Unsupported options must not be silently accepted.

### Print outcomes

Distinguish between:

| Outcome | Meaning |
|---|---|
| `sent` | Data transmission completed, physical printing unconfirmed |
| `printed` | Printer provided sufficient evidence of completion |
| `failed` | A known failure occurred |
| `unknown` | Physical outcome cannot be determined reliably |

Successful transport transmission is not evidence that a label was physically printed.

A timeout after transmission may represent an ambiguous outcome rather than a failed print.

Error information should preserve the underlying context without exposing unnecessary sensitive information.

### Retry policy

Never automatically retry a print job after physical submission may have begun.

Automatic retries can produce duplicate labels.

Connection attempts before submission may be retried only under an explicit, bounded policy.

Prent must not maintain persistent print history or automatically replay interrupted jobs.

These responsibilities belong to the consuming application.

---

## 12. Image handling and rasterization

Prent is primarily a printer SDK, not an image-design application.

Accept pre-rendered Pillow images or another explicitly documented image representation.

Responsibilities include:

- Resolution-aware image validation.
- Printer-specific padding.
- Raster alignment.
- Orientation.
- Monochrome conversion.
- Thresholding and optional dithering.
- Supported color-plane separation.
- Row encoding.
- Printer-specific compression.
- Print-command generation.

The driver must not unexpectedly crop, stretch or rotate an image.

Any transformation affecting physical output must be documented and testable.

Preview preparation and actual print preparation should share the same transformation logic.

Raster encoding must be deterministic for identical inputs and options.

---

## 13. Brother QL driver

Brother QL is the initial driver family.

Implementation must be based on official Brother raster-command documentation.

Initial targets should prioritize the models and behavior required by Tusj.

Relevant model families include:

- QL-500/550/560/570.
- QL-580N.
- QL-600/650TD.
- QL-700.
- QL-710W/720NW.
- QL-800.
- QL-810W.
- QL-820NWB.
- QL-1050/1060N.
- QL-1100/1110NWB.
- QL-1100NWB.
- QL-1115NWB.

This is a candidate model list, not a declaration that every model is supported.

Each model must have independently verified protocol specifications.

Do not advertise model support before its relevant capabilities and encoding behavior are established.

### Brother-specific requirements

- Model-dependent raster width.
- Minimum and maximum raster length.
- Continuous and die-cut media.
- Correct raster alignment.
- Documented initialization commands.
- Media and print-information commands.
- Feed and cutting commands.
- Multiple-page and multiple-copy jobs.
- Supported compression modes.
- Two-color raster encoding where available.
- Status packet decoding.
- USB device identification.
- Network submission.
- Linux device-file submission.

QL-800-series USB behavior, including Editor Lite modes and status-response quirks, must be investigated and documented independently.

Never assume protocol compatibility solely from similar printer model names.

---

## 14. Future drivers

Zebra and Intermec/Honeywell must influence the architectural boundaries but must not be implemented as part of the initial Brother release.

### Zebra considerations

- ZPL bitmap encoding.
- Native commands.
- Variable printer resolution.
- Media calibration.
- Gap and black-mark sensing.
- Printer status queries.
- Optional cutter and RFID capabilities.

### Intermec/Honeywell considerations

- IPL.
- Fingerprint.
- Direct Protocol.
- Model- and firmware-specific command support.
- Industrial media handling.
- Printer status and diagnostics.

The architecture must allow protocol selection without assuming that manufacturer and command language are interchangeable.

A single printer model may support multiple command languages.

Do not implement speculative future-driver abstractions without demonstrated requirements.

---

## 15. Error handling

Use a consistent exception hierarchy.

Potential categories:

- `PrentError`
- `ConfigurationError`
- `DriverNotFoundError`
- `UnsupportedModelError`
- `UnsupportedMediaError`
- `UnsupportedCapabilityError`
- `InvalidPrintOptionsError`
- `ImageValidationError`
- `TransportError`
- `TransportConnectionError` (not `ConnectionError`, which would shadow the Python built-in)
- `TransportTimeoutError`
- `TransportContractError` (a transport broke the transport contract; distinct from operational transport failures)
- `ProtocolError`
- `PrinterError`
- `InvalidPrintResultError` (also a `ValueError`; invalid or inconsistent `PrintResult` construction)

The implemented hierarchy is documented in `docs/user/api.md`.

Preserve original exceptions using exception chaining where appropriate.

Do not swallow exceptions silently.

Printer status errors and transport failures must remain distinguishable.

Error messages should be actionable.

Avoid unnecessary sensitive data in exception messages and logs.

---

## 16. Dependencies

Keep runtime dependencies minimal.

Preferred initial dependencies:

- Pillow for image handling.
- PyUSB as an optional USB transport dependency.

Use the Python standard library for TCP networking, binary encoding and filesystem access.

Future serial support may use an optional dependency.

Do not introduce dependencies for:

- Web frameworks.
- Databases.
- Address formatting.
- Font rendering.
- QR generation.
- Barcode generation.
- Application-level job queues.
- Cloud printing services.

Optional dependency groups should be used where appropriate.

Importing the core must not require optional transport dependencies.

Every new dependency requires:

- Technical justification.
- License review.
- Maintenance assessment.
- Compatibility review.

Do not replace one unnecessary dependency with several unnecessary dependencies.

---

## 17. Testing strategy

Every implementation must include appropriate tests.

### Unit tests

Cover:

- Connection parsing.
- Model lookup.
- Capability validation.
- Media lookup.
- Dimension conversion.
- Image transformations.
- Driver registration.
- Plugin discovery.
- Error translation.
- Status decoding.
- Print-option validation.

### Protocol tests

Cover:

- Exact command bytes.
- Header generation.
- Raster-row encoding.
- Bit ordering.
- Raster alignment.
- Compression.
- Color-plane encoding.
- Multiple pages.
- Feed and cutting commands.
- Status packet interpretation.

Protocol fixtures must have documented provenance.

Prefer fixtures derived independently from manufacturer documentation.

### Transport tests

Cover:

- Connection failure.
- Read and write timeouts.
- Partial writes.
- Interrupted communication.
- Resource cleanup.
- Device selection.
- Multiple USB devices.
- Ambiguous submission outcomes.

Use mock transports and local test servers.

### Integration tests

Exercise complete print-job generation and submission using controlled test transports.

Tests must not require physical printers by default.

### Hardware tests

Hardware tests must be explicitly enabled.

Never automatically discover and submit print jobs to real printers during ordinary test execution.

Hardware tests must require explicit printer selection.

Record:

- Printer model.
- Firmware version where available.
- Transport.
- Media.
- Print options.
- Expected behavior.
- Observed behavior.
- Test date.
- Known limitations.

Distinguish simulated verification from physical verification.

Never claim hardware testing that has not been performed.

---

## 18. Tusj interoperability

Tusj issue #14 is the initial integration target:

https://github.com/eiaro/tusj/issues/14

Prent must provide the functionality required to replace `brother-ql-next` without unnecessary changes to Tusj's application architecture.

Preserve interoperability with:

- Existing model identifiers.
- Existing media identifiers.
- Existing connection URI conventions.
- Existing raster image dimensions where appropriate.
- Network printing.
- USB printing.
- Linux printer devices.
- Multiple copies.
- Cutting behavior.
- Preview preparation.
- Printer error reporting.

Tusj-specific adaptation must remain in Tusj.

Do not import Tusj modules into Prent.

Do not modify the Tusj repository unless explicitly authorized.

Any integration gaps must be documented and resolved through a deliberate public API decision.

---

## 19. Project boundaries

Prent must not become:

- A label-design application.
- A web server.
- A printer-management daemon.
- A print-history database.
- A persistent print queue.
- An inventory-management integration.
- A font or text-rendering engine.
- A barcode or QR-code design library.
- An application-specific plugin framework.

Prent is a focused SDK for printer communication and print execution.

A small diagnostic CLI may be considered later if justified, but it is not an initial release requirement.

---

## 20. Security and operational safety

Validate all externally supplied configuration.

Use explicit connection and operation timeouts.

Avoid shell execution for printer communication.

Do not require root privileges as a default operating mode.

Do not automatically modify system permissions, udev rules or installed drivers.

Document any necessary operating-system setup.

Do not automatically scan entire networks or submit printer commands without operator authorization.

Do not log:

- Complete label contents.
- Raster payloads by default.
- Credentials.
- Sensitive application data.

Document when raw network printing does not provide authentication or encryption.

Treat external driver plugins as trusted local software.

---

## 21. Documentation

Documentation must be maintained alongside implementation.

Required documentation areas:

- Installation.
- Public API.
- Driver capabilities.
- Supported models.
- Supported media.
- Connection identifiers.
- Driver development.
- Transport development.
- Protocol references.
- Source provenance.
- Hardware verification.
- Known limitations.

README examples must reflect the actual implemented API.

Do not document planned functionality as implemented functionality.

Maintain a clear distinction between:

- Implemented.
- Tested in simulation.
- Tested on physical hardware.
- Experimental.
- Planned.

---

## 22. Versioning and releases

Use Semantic Versioning.

Initial release target: `v0.1.0`.

Maintain `CHANGELOG.md` using Keep a Changelog conventions.

Version identifiers must remain consistent across project metadata and documentation.

Before a release:

- Review completed milestone issues.
- Run all automated tests.
- Run linting and formatting checks.
- Run static type checks.
- Build source and wheel distributions.
- Verify package contents.
- Verify installation in a clean environment.
- Verify MIT and third-party license packaging.
- Review provenance documentation.
- Review hardware verification status.
- Document known limitations.
- Verify dependency metadata.

Do not create release tags, publish packages or publish GitHub releases without explicit approval.

---

## 23. Git workflow

Use focused branches associated with GitHub issues.

Suggested naming:

```text
feat/issue-2-core-api
feat/issue-3-transports
fix/issue-12-usb-timeout
docs/issue-15-protocol-references
release/v0.1.0
```

Keep commits focused and meaningful.

Do not mix unrelated refactoring with feature implementation.

Do not force-push, rewrite shared history or delete branches without explicit approval.

Do not modify `main` directly during ordinary development.

Do not merge pull requests without explicit approval.

When a task is complete, report:

- Implemented changes.
- Modified files.
- Test results.
- Architectural decisions.
- Known limitations.
- Outstanding issues.
- Commit and pull request information, if applicable.

---

## 24. Agent operating rules

Before implementing a task:

1. Read this file.
2. Review relevant documentation.
3. Inspect the current repository state.
4. Review the assigned GitHub issue.
5. Identify existing implementation patterns.
6. Establish a focused implementation plan.

During implementation:

- Remain within the assigned issue.
- Follow the established architectural boundaries.
- Add tests alongside implementation.
- Avoid speculative functionality.
- Preserve existing behavior.
- Avoid unrelated formatting changes.
- Do not invent hardware capabilities.
- Do not invent protocol details.
- Do not fabricate test results.
- Document unresolved technical uncertainties.

When encountering an unexpected problem:

- Investigate the cause.
- Prefer a small, correct solution.
- Do not conceal failures.
- Do not work around architectural constraints without documenting the decision.
- Request clarification when a consequential design or licensing decision cannot be established from the available requirements.

Do not interpret a feature request as authorization to redesign the entire project.

---

## 25. Definition of Done

An issue is complete only when:

- Its acceptance criteria are satisfied.
- Implementation remains within scope.
- Relevant automated tests pass.
- Existing tests continue to pass.
- Linting and type checks pass.
- Public interfaces are documented.
- Relevant protocol references are documented.
- Licensing and source provenance requirements are satisfied.
- Hardware verification claims are accurate.
- Known limitations are documented.
- No unrelated changes are included.
- The implementation is ready for independent review.

Passing tests alone does not establish completion.

---

## 26. Initial release priorities

Prent v0.1.0 must prioritize:

1. A small, extensible core SDK.
2. Stable driver and transport contracts.
3. Independently implemented Brother QL raster support.
4. Model-specific capabilities.
5. Media handling.
6. TCP, USB and Linux device-file transports.
7. Reliable print-outcome reporting.
8. Automated protocol tests.
9. Representative physical hardware verification.
10. Tusj integration compatibility.
11. Reproducible Python package builds.
12. Documented licensing and source provenance.

Do not implement Zebra, Intermec or other additional driver families before the initial Brother integration requirements are satisfied.

The architecture must support their future addition without requiring a redesign of the core.

---

## 27. Guiding objective

Prent should be a dependable, maintainable and extensible printer SDK.

Its purpose can be summarized as:

> Accept a prepared print job, validate it against the selected printer, encode it using the appropriate protocol, transmit it through the selected transport and report the outcome accurately.

Every architectural and implementation decision should support this objective.
