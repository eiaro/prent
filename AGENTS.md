# Prent engineering guide

Prent is an MIT-licensed, manufacturer-independent thermal label printer SDK. Rust owns the implementation. Python is a thin binding to the Rust API. The existing Python v0.1.0 implementation, tests, releases and protocol research provide reference behavior.

## Rust MVP work packages

1. Core API & Architecture
2. OEM Reference Lab (completed)
3. Brother QL Implementation
4. OEM Conformance Testing
5. Transport & Discovery
6. Python & Distribution

Keep work within its package. Preserve the existing PyPI project and Trusted Publishing configuration. Migrate packaging and add PyO3 in WP6. Publishing releases requires explicit approval.

## Architecture and coding

- Keep the Cargo workspace to `crates/prent` and `crates/prent-python`. The native crate has no Python dependency.
- Use synchronous, manufacturer-independent public APIs, typed errors and explicit units. Use idiomatic Rust, keep dependencies minimal and document public contracts. Use explicit driver registration. Dynamic plugins and an async runtime are outside the MVP.
- Drivers own model and media support, option validation, encoding, submission and status. Transports own connection lifecycle, binary I/O, timeouts and cleanup. Discovery collects evidence and identifies devices without sending print jobs. An open TCP port supplies endpoint evidence only.
- Represent model differences with data where practical. Use separate implementations for distinct protocol families. Reject explicitly requested unsupported options and let drivers choose defaults for unspecified options.
- Prepare deterministic jobs offline and expose the payload for inspection. Check compatibility before submission. Keep Sent, Printed, Failed and Unknown distinct. Require printer evidence for Printed. After ambiguous transmission, preserve the error context and never automatically resubmit.

## Brother QL scope

Expose one public driver, `brother_ql_raster`. Keep the four official raster command families separate, with family-specific initialization, geometry and command sequences. Share low-level primitives where their behavior agrees.

| Manual | Documented models |
| --- | --- |
| QL Series v6.0 | QL-500, QL-550, QL-560, QL-570, QL-580N, QL-650TD, QL-700, QL-1050, QL-1060N |
| QL-600 Series v1.02 | QL-600, QL-710W, QL-720NW |
| QL-800 Series v1.01 | QL-800, QL-810W, QL-820NWB |
| QL-1100 Series v1.00 | QL-1100, QL-1110NWB, QL-1115NWB |

Use the official manuals as the normative source for these 18 models. Consult the [protocol references](docs/reference/protocol-references.md) and [provenance notes](docs/provenance.md). Document behavioral differences and advertise operational support only when verified.

## Verification and private fixtures

- Use OEM reference comparison as the primary protocol verification method. Preserve the 402 existing captures across 12 models under `tests/fixtures/brother_ql/`. Keep raw OEM binaries and excluded companion files private and out of commits, archives, packages, CI artifacts and logs. Use the existing exclusions.
- Write focused tests for new behavior and regressions. Routine CI uses public inputs and mock I/O and requires no lab or printers. Targeted physical checks can resolve specific uncertainties. Extensive hardware campaigns and downstream Tusj integration are outside the MVP acceptance gates.
- Run `cargo fmt --all -- --check`, `cargo check --workspace`, `cargo clippy --workspace --all-targets -- -D warnings` and `cargo test --workspace`.
- Document behavior and unresolved technical limitations where readers need them. Keep decision registers, procedural documentation and open-ended research projects out of routine work.
