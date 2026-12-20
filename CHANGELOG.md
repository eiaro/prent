# Changelog

This project follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and [Semantic Versioning](https://semver.org/).

## [Unreleased]

- Make Rust discovery configurable with `native-discovery`, `mdns` and `snmp`
  (#69). Default desktop and Python behavior is unchanged. Disabling all
  features removes native discovery types while preserving injected discovery
  and printing.

- Skip port 0 addresses in injected raw service evidence instead of panicking
  during discovery identification.

- Add Brother P-touch raster support and Windows Bluetooth SPP transport.
  The PT-P300BT passed physical verification with one 9 mm label, trim marks
  and final feed enabled. The ten manual-derived models and other untested
  configurations remain experimental.
- **Breaking Rust API change.** `PrintOptions` gains `trim_marks`, `final_feed`
  and `half_cut` (each `Option<bool>`). Existing exhaustive struct literals
  must set them to `None` or end with `..PrintOptions::default()`. Use `..`
  in destructuring patterns. Python's new keyword arguments are optional.

- Add experimental original DYMO Rhino 6000 support for 9 mm tape over
  bidirectional USB in Rust and Python. The independent OEM reference at
  origin 44 remains binary-identical to capture 19; physical testing supports
  production placement at origin 36, which therefore differs in raster
  placement. USB transfer boundaries differ because Prent splits the image
  at 160 columns or 1,024 bytes and sends the original 130-column trailer
  in one transfer. Add the development-only `tools/prent_cli.py` utility.
- Add optional USB Printer Class port status to `Transport` and a
  `MediaNotReady` condition for ambiguous cassette or cover states.

## [0.2.1]

- Accept 1164 columns on 102 mm rolls, 602 on 54 x 29 mm labels and
  954 rows on 60 x 86 mm labels. Preserve the OEM horizontal origins.
- Place short images immediately after fixed protocol padding and append
  remaining blanks. At 300 dpi the affected 12 mm round labels have 35
  leading rows, 29 x 42 mm labels have one and 60 x 86 mm labels have none.
  Bottom alignment in supplemental captures came from the PostScript test
  page. Physical printing beyond 944 rows on 60 x 86 mm stock is unverified.
- Correct Brother QL initialization, page controls and media validity flags.
  Monitored submission still checks the loaded stock and requests completion
  notifications. For most die-cuts, `0x84` disables media-type and length
  checking. Raw TCP and unmonitored usblp jobs may accept incorrect stock
  of the same width.
- Separate binary matches from equivalent encodings, intentional deviations,
  unresolved comparisons, non-comparable layouts and unsupported jobs in the
  offline OEM report.

## [0.2.0]

- Support all 18 documented Brother QL models through the Rust core.
- Add native USB and network printer discovery, with mDNS, bounded raw TCP
  probing, and optional read-only SNMP identification.
- Replace the Python protocol and transport implementation with typed PyO3
  bindings. The package builds with Maturin and uses CPython's stable ABI.
- Retire Python driver plugins, registry injection, and the PyUSB extra. Print
  options use the Rust defaults unless explicitly set. See the
  [migration notes](README.md#migration-from-v010).

## [0.1.0]

### Added

- Typed Python SDK for configuring printers, inspecting model and media
  capabilities, preparing jobs, and submitting them with explicit outcomes.
- Brother QL raster driver with supported combinations across 12 models, plus
  monochrome continuous, die-cut, and round labels at 300 × 300 dpi.
- Pillow image preparation and previews, multiple images and copies per job,
  cutting options, speed or quality priority, and model-dependent PackBits
  compression.
- Raw TCP, optional direct USB, and Linux printer device-file transports.
  Bidirectional Brother USB supports printer status and job error reporting.
  QL-700 over bidirectional USB can report `printed` when the printer supplies
  complete job evidence.
- Entry-point discovery for application-installed drivers and a mock transport
  for hardware-independent tests.

### Limitations

- Brother jobs with successful transmission and no confirmed completion report
  `sent`. TCP and Linux device-file connections provide no Brother status.
- Physical evidence is limited to recorded configurations. See
  [Supported printers and media](docs/user/supported-printers-and-media.md)
  and [Hardware verification](docs/reference/hardware-verification.md).
- Two-colour printing, higher-resolution raster modes, and printer discovery
  are outside this release.

[Unreleased]: https://github.com/eiaro/prent/compare/v0.2.1...main
[0.2.1]: https://github.com/eiaro/prent/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/eiaro/prent/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/eiaro/prent/releases/tag/v0.1.0
