# Changelog

This project follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and [Semantic Versioning](https://semver.org/).

## [Unreleased]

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

[Unreleased]: https://github.com/eiaro/prent/compare/v0.1.0...main
[0.1.0]: https://github.com/eiaro/prent/releases/tag/v0.1.0
