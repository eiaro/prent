# Hardware verification

These records describe specific physical observations. The maintainer accepted the existing evidence for the v0.1.0 scope.
Each result applies only to the listed build and configuration.

## PT-P300BT over Windows Bluetooth SPP

**Physically verified on 2026-12-20.** Prent `90abb50` submitted one label
through the native Rust driver and a paired Windows Bluetooth Classic SPP
port. The initial status and both preflight replies indicated Ready, model
0x72, 9 mm laminated tape (kind 0x01) and no errors. Firmware was not recorded.

The 160 x 50 RGB source matched the private capture 02 PNG pixel for pixel.
With trim marks and final feed enabled, the prepared job matched all 2,334
OEM bytes before transmission. There was one submission and no retry.

| Time from first job write | Event | Status bytes 18-21 (hex) |
| --- | --- | --- |
| 0.172 s | Printing phase | `06 01 00 00` |
| 3.575 s | Printing completed | `01 01 00 00` |
| 3.582 s | Reception ready | `06 00 00 00` |

The driver returned `Printed` without an error. Submission took 5.405 s
including connection, preflight and cleanup. The maintainer compared the
label with the OEM print and confirmed a complete frame and diagonal,
distinct single-pixel lines, clearance at both tape edges, correct trim
marks and final feed, and no visible clipping or raster displacement.

This result covers only the tested configuration. The [other P-touch
profiles and configurations](brother-ptouch.md) remain experimental.

## Earlier Brother QL observations

| Model and transport | Observed | Scope |
|---|---|---|
| QL-820NWB, TCP | Printed orientation diagnostics on 62 mm continuous media on 2026-12-05 | Diagnostic payloads, equal margins. Firmware and measurements were not recorded. |
| QL-700, USB | Printed selected single- and multi-page jobs, including copies and selected cuts, on 62 mm continuous and 29 × 90 mm die-cut media. Captured status observations including cover-open and media-mismatch reports. | Selected configurations on earlier builds. Completion evidence was incomplete for one interval-cut job. See the [completion qualification](#ql-700-usb-completion) for the later smoke test. |

The [archived verification records](../archive/brother-ql/hardware-investigations.md#verification-records)
preserve the raw observations, configurations, and limits. See the archived
[QL-700 captures](../archive/brother-ql/hardware-investigations.md#ql-700-status-observations-issue-46)
and [completion investigation](../archive/brother-ql/hardware-investigations.md#incomplete-completion-evidence-on-ql-700-issue-47)
for the test setups and packet sequences. Captured fixture packets and synthesized
protocol tests are described in the [fixture README](../../tests/fixtures/brother_ql/status/README.md).

## QL-700 USB completion

The maintainer qualified [completion reporting over bidirectional USB](brother-ql/status-and-transports.md#usb-completion-evidence)
for QL-700 using the following physical evidence.

- Earlier USB runs on `47f9eb85eada` matched completion reports to printed
  single-page jobs, copies, and multi-page jobs on 62 mm continuous and
  29 × 90 mm die-cut media. The runs included end-of-job cutting and no
  cutting. One three-page interval-cut job printed the expected labels but
  yielded only one completion packet when status was read after transmission.
  See the [earlier print and status observations](../archive/brother-ql/hardware-investigations.md#incomplete-completion-evidence-on-ql-700-issue-47).
- On 2026-12-07, the maintainer ran the smoke test on QL-700 serial
  `000A6G808554` via USB from a Raspberry Pi (Linux ARM64, Python 3.13.5).
  The bundle at `ea1e35005d48` sent 111,926 bytes for four distinct labels on
  62 mm continuous media, with a cut every two labels. It read status between
  16 KiB writes. All four completion reports arrived, followed by a return to
  receiving. The full payload was transmitted, no printer error was reported,
  and the post-job status check passed. The smoke run passed in 6.75 seconds.
  That bundle expected `sent`. The test established the packet evidence used
  for the new `printed` outcome.

The later run covered one printer and one roll. Firmware and roll product
code were not recorded. The smoke test inspected neither label geometry nor
cut output, and physical fault injection was not repeated. Regression tests
use [captured cover-open and media-mismatch packets](../../tests/fixtures/brother_ql/status/README.md)
alongside synthesized phase and completion packets.

The reason packets were missing in the earlier run remains unknown. The driver
does not establish what the printer retains after an interrupted job. A later
error, such as a cutter jam after completion evidence settles, can escape
job monitoring. No such error was observed in the smoke run.
