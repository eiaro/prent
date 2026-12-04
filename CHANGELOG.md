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
- Tusj compatibility requirements (`docs/tusj-compatibility.md`): numbered, traceable
  requirements for replacing `brother-ql-next` in Tusj v0.4.0, maintainer decisions, a
  black-box inventory of user-visible model and media identifiers, threshold behaviour
  observations, migration risks and open questions for the Brother protocol documentation work.
- Provenance: approved decision on using `brother-ql-next` only as a black-box compatibility
  reference, and records for the Tusj review and the black-box inventory.
- Candidate model list (AGENTS.md §13, protocol references) extended with QL-1100NWB and
  QL-1115NWB. These are candidates only, not supported models.

### Changed

- License copyright holder set to Ronny Eia.

[Unreleased]: https://github.com/eiaro/prent/commits/main
