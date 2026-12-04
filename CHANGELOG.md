# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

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

### Changed

- License copyright holder set to Ronny Eia.

[Unreleased]: https://github.com/eiaro/prent/commits/main
