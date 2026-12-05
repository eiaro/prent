# Hardware verification

This document records what has been verified on physical printers. It distinguishes simulated
verification (automated tests with mock transports and fixtures) from physical verification
(a real printer produced a real label).

## Status

**No physical hardware verification has been performed.** Prent `0.1.0.dev0` has no driver to
verify.

## Rules

- Hardware tests are opt-in. They are marked `@pytest.mark.hardware`, never run in CI, and
  must not run during an ordinary `pytest` invocation.
- A hardware test must name its printer explicitly (connection identifier, model). Tests never
  discover printers and submit jobs to whatever they find.
- Do not record a result that was not observed. A model with no entry below is unverified.
- Do not commit raster dumps or captured label contents unless they are synthetic test
  patterns. Local output belongs in `tests/hardware/output/`, which is git-ignored.
- Captures promoted to committed test fixtures must meet the fixture rules in
  [provenance.md](provenance.md#3-captured-protocol-traffic-as-test-fixtures).
- How hardware tests are enabled (environment variables, command-line options) will be
  defined together with the first concrete transport. The mock transport (issue #11) is
  simulation only: tests that use it are *tested in simulation*, never physical verification.

## Support levels

| Level | Meaning |
|---|---|
| Planned | Listed as a target; nothing implemented |
| Implemented | Code exists, covered by unit/protocol tests only |
| Tested in simulation | End-to-end tests pass through mock transports or local test servers |
| Tested on hardware | A recorded physical test below passed |
| Experimental | Implemented but known to be incomplete or unreliable |

## Verification records

One row per physical test session.

| Date | Model | Firmware | Transport | Media | Options | Expected | Observed | Tester | Limitations |
|---|---|---|---|---|---|---|---|---|---|
| — | — | — | — | — | — | — | — | — | — |

## Planned for v0.1.0

From [eiaro/tusj#14](https://github.com/eiaro/tusj/issues/14), if hardware is available:

- QL-700 over USB.
- QL-820NWB over the network.
- Continuous and die-cut media, multiple copies, cutting, and error handling (cover open,
  media empty, wrong media).
