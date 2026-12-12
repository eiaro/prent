# Roadmap

The Rust MVP has six work packages.

| Work package | Scope |
| --- | --- |
| 1. Core API & Architecture | Synchronous SDK, driver and transport contracts, offline job preparation and mock verification |
| 2. OEM Reference Lab | Completed. Private Brother QL reference captures for protocol comparison |
| 3. Brother QL Implementation | Implement the four documented raster families behind one public driver |
| 4. OEM Conformance Testing | Compare Rust-generated jobs with OEM reference output |
| 5. Transport & Discovery | Implement TCP, USB and Linux device-file transports and discovery mechanisms |
| 6. Python & Distribution | Add thin PyO3 bindings and migrate packaging while preserving the existing PyPI project |

See the [Rust core guide](crates/prent/README.md) for the WP1 interfaces and [AGENTS.md](AGENTS.md) for the implementation scope.

Prent v0.1.0 remains available as the Python reference implementation. Its [user guide](docs/user/user-guide.md) describes the released feature set. The [historical development roadmap](docs/archive/v0.1.0-development-roadmap.md) records the original milestones.
