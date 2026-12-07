# Hardware verification

These records describe specific physical observations. The maintainer accepted the existing evidence for the v0.1.0 scope.
See [testing](../developer/testing.md) for opt-in procedures.

| Model and transport | Observed | Scope |
|---|---|---|
| QL-820NWB, TCP | Printed orientation diagnostics on 62 mm continuous media on 2026-12-05 | Diagnostic payloads, equal margins. Firmware and measurements were not recorded. |
| QL-700, USB | Printed selected single- and multi-page jobs, including copies and selected cuts, on 62 mm continuous and 29?90 mm die-cut media. Captured status observations including cover-open and media-mismatch reports. | Selected configurations on earlier builds. Completion evidence was incomplete for one interval-cut job. The released baseline does not report `printed`. |

The [archived verification records](../archive/brother-ql/hardware-investigations.md#verification-records)
preserve the raw observations, configurations, and limits. See the archived
[QL-700 captures](../archive/brother-ql/hardware-investigations.md#ql-700-status-observations-issue-46)
and [completion investigation](../archive/brother-ql/hardware-investigations.md#incomplete-completion-evidence-on-ql-700-issue-47)
for the test setups and packet sequences. Captured fixture packets and synthesized
protocol tests are described in the [fixture README](../../tests/fixtures/brother_ql/status/README.md).
