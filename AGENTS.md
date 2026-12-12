# Prent engineering guide

Prent is an MIT-licensed, manufacturer-independent thermal label printer SDK. Rust owns the implementation. Python is a thin binding to the Rust API.

The SDK must provide reliable printer communication, accurate protocol implementations and consistent public interfaces across printer manufacturers.

## Architecture and coding

- Keep the Cargo workspace to `crates/prent` and `crates/prent-python`. The native crate has no Python dependency.
- Use synchronous, manufacturer-independent public APIs, typed errors and explicit units.
- Use idiomatic Rust, keep dependencies minimal and document public contracts.
- Use explicit driver registration. Do not introduce dynamic plugins or an asynchronous runtime without an established technical requirement.
- Drivers own model and media support, option validation, encoding, submission and status.
- Transports own connection lifecycle, binary I/O, timeouts and cleanup.
- Discovery collects evidence and identifies devices without sending print jobs. An open TCP port supplies endpoint evidence only.
- Represent model differences with data where practical. Use separate implementations for distinct protocol families.
- Reject explicitly requested unsupported options and let drivers choose defaults for unspecified options.
- Prepare deterministic jobs offline and expose the payload for inspection.
- Check prepared-job compatibility before submission.
- Keep `Sent`, `Printed`, `Failed` and `Unknown` distinct. Require printer evidence for `Printed`.
- After ambiguous transmission, preserve the error context and never automatically resubmit.
- Do not silently resize, crop, rotate, mirror or discard input image data.

## Protocol implementation and verification

Prent follows an evidence-driven implementation process applicable to all printer manufacturers and protocol families.

### 1. Manufacturer documentation

Manufacturer documentation establishes the initial implementation of:

- Protocol commands and command sequences.
- Model capabilities.
- Supported media.
- Printable dimensions and raster geometry.
- Status communication.
- Printing and finishing options.

Implement documented functionality unless empirical evidence establishes that a correction is necessary.

Manufacturer documentation is the starting point, not an unquestionable source of truth.

### 2. OEM driver output

OEM driver output is the primary empirical reference for protocol verification.

For identical input images and equivalent printing settings, Prent must aim to generate binary-identical output to the OEM driver.

Where observed OEM behaviour differs from the manufacturer documentation, correct the implementation to match the OEM behaviour and document the reason.

Do not change empirically verified behaviour solely to match contradictory documentation.

Where OEM evidence is unavailable, retain the documented implementation.

### 3. Physical printer feedback

Physical printer observations may provide additional evidence requiring corrections to the implementation.

When credible physical evidence contradicts the documentation or OEM driver output, investigate the discrepancy and correct the implementation accordingly.

Document the correction and the evidence supporting it.

Physical printer feedback takes precedence when it establishes actual printer behaviour.

Extensive physical hardware qualification campaigns are not required. Targeted checks may be used to resolve specific uncertainties.

## OEM conformance testing

The primary verification procedure is straightforward:

1. Generate a deterministic test image.
2. Submit the exact image and equivalent printing settings through the OEM driver.
3. Capture the complete OEM binary output.
4. Prepare the same print job through Prent.
5. Compare the complete binary output.
6. Investigate and correct discrepancies.

Binary-identical output constitutes a successful comparison.

Any binary difference must be investigated before being accepted.

Differences may only be accepted when:

- Their irrelevance to actual printing behaviour is established; or
- Concrete evidence justifies an intentional deviation from OEM behaviour.

Examples of potentially irrelevant differences include equivalent compression encodings and non-functional job identifiers.

Differences in raster content, raster placement, alignment, feed, media dimensions, cutting, resolution or page count must not be assumed irrelevant.

An explained difference is not automatically a justified difference.

Do not classify an output difference as successful merely because both implementations preserve the source image.

Do not modify comparison expectations or introduce normalization rules to conceal implementation defects.

Do not reproduce confirmed OEM defects merely to achieve binary equality. Such deviations must have a specific technical justification supported by evidence.

## Reference input coverage

OEM reference inputs must exercise the functionality being verified.

Use manufacturer-documented dimensions and capabilities when defining reference inputs. Do not derive the entire test scope from the dimensions or options exposed by an OEM driver.

If the OEM driver does not accept or preserve a documented input, record the observed behaviour separately.

Distinguish between:

- Documented printable dimensions.
- OEM rendering dimensions.
- Transmitted raster dimensions.
- Physical printhead dimensions.
- Sensor dimensions.
- Print-information dimensions.

Do not assume that an observed OEM raster size establishes the maximum supported input size.

Verify documented input boundaries separately where existing OEM captures do not exercise them.

Do not claim verification of functionality that the reference inputs do not cover.

## Verification results

Report verification results accurately.

Distinguish between:

- Binary-identical output.
- Demonstrably functionally equivalent output.
- Technically justified deviations from OEM behaviour.
- Unresolved discrepancies.
- Unsupported or unavailable reference cases.

Keep printable content and commanded raster placement distinct.

A matching image does not establish identical placement, feed or other printer behaviour.

A rejected input does not constitute a successful OEM binary comparison.

Missing OEM references do not automatically exclude documented models or functionality from Prent.

Distinguish documented, OEM-verified and physically verified functionality. Do not claim a higher level of verification than the available evidence supports.

## Brother QL scope

Expose one public driver, `brother_ql_raster`.

Keep the four official raster command families separate, with family-specific initialization, geometry and command sequences.

Share low-level primitives where their behaviour agrees.

| Manual | Documented models |
| --- | --- |
| QL Series v6.0 | QL-500, QL-550, QL-560, QL-570, QL-580N, QL-650TD, QL-700, QL-1050, QL-1060N |
| QL-600 Series v1.02 | QL-600, QL-710W, QL-720NW |
| QL-800 Series v1.01 | QL-800, QL-810W, QL-820NWB |
| QL-1100 Series v1.00 | QL-1100, QL-1110NWB, QL-1115NWB |

The official manuals establish the implementation scope for these 18 models.

Apply the protocol implementation and verification principles above when documentation and empirical evidence disagree.

Consult the [protocol references](docs/reference/protocol-references.md) and [provenance notes](docs/provenance.md).

## Private OEM reference fixtures

The Brother QL reference dataset contains 562 verified OEM captures across 16 models under `tests/fixtures/brother_ql/`.

QL-500 and QL-560 currently rely on manufacturer documentation rather than independent OEM captures.

Preserve the original reference inputs, metadata and captured binary output.

- Do not modify captured OEM binaries.
- Do not regenerate valid references without a technical reason.
- Keep raw OEM binaries and excluded companion files private.
- Keep proprietary manuals, private laboratory files and generated comparison binaries out of commits, archives, packages, CI artifacts and logs.
- Preserve existing Git and distribution exclusions.

The private reference laboratory is independent of the Prent implementation.

Ordinary development and public CI must not require laboratory connectivity, private OEM captures or physical printers.

## Automated testing

Write focused tests for actual functionality and regressions.

Prioritize:

- Protocol correctness.
- Model and media geometry.
- Raster content and placement.
- Documented input boundaries.
- Transport and communication behaviour.
- Error handling.
- Public API contracts.

Use table-driven tests where appropriate.

Do not introduce arbitrary coverage targets or large numbers of repetitive tests.

An independent comparison tool must not reuse the production encoder to establish expected results.

Do not weaken existing regression tests to accommodate unexplained implementation differences.

Run the standard Rust checks:

```bash
cargo fmt --all -- --check
cargo check --locked --workspace
cargo clippy --locked --workspace --all-targets -- -D warnings
cargo test --locked --workspace
```

Run relevant Python binding tests when modifying the public Python API or packaging.

Run the complete local OEM comparison suite when modifying Brother QL protocol encoding, media geometry or related behaviour:

```bash
python tests/oem_conformance.py
```

Investigate and resolve actual regressions before declaring the work complete.

Downstream application integration, including Tusj, is not a Prent release acceptance gate.

## Python bindings and distribution

Python is an interface to Rust, not an alternative implementation.

Keep production protocol logic, model and media data, validation, image preparation, transport communication, status decoding and discovery in Rust.

Python may provide API conveniences, image interoperability and type information.

Python is also acceptable for tests, independent verification tools and development tooling.

- Preserve the existing PyPI project.
- Use PyO3 and Maturin.
- Maintain accurate type hints.
- Keep optional dependencies optional.
- Avoid unnecessary mandatory Python runtime dependencies.
- Preserve the existing Trusted Publishing configuration.
- Keep Cargo and Python package versions consistent.
- Verify distribution contents before release.

Publishing releases requires explicit approval.

## Documentation

Document behaviour, deviations and unresolved technical limitations where readers need them.

When correcting an implementation based on OEM output or physical printer feedback, document:

- What differs from the manufacturer documentation or previous implementation.
- Why the correction is necessary.
- What evidence supports the correction.

Keep explanations concise and close to the relevant implementation or technical reference.

Do not create unnecessary decision registers, procedural documentation, certification exercises or open-ended research projects.

Documentation must describe actual implementation behaviour, not intended behaviour that has not been implemented.

## Development workflow

Keep changes focused on the requested task.

Do not introduce unrelated features, dependencies, architectural changes or additional work packages.

Do not create branches, pull requests or releases unless requested.

Prefer correcting the implementation over introducing downstream workarounds.

Do not sacrifice supported functionality merely to simplify implementation or make tests pass.

Report actual defects, corrections, verification results and remaining limitations honestly.

The objective is a reliable printer SDK, not a collection of passing tests.
