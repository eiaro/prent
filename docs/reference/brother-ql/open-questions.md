# Brother QL limitations and deferred investigations

The following questions are recorded for technical follow-up. Acceptance of
the v0.1.0 physical evidence does not resolve these questions.

| Area | Remaining uncertainty |
|---|---|
| Raster alignment and feed | Physical margin-side confirmation on narrow media, whether minimum length includes feed margins, fixed-length feed behavior beyond observed cases, and the effects of the recovery flag. |
| USB and status | Why earlier completion packets were missing, what remains buffered after interrupted submission, cooling pauses and long jobs, model-byte validation, and Editor Lite variants or USB interface behavior beyond tested setups. |
| TCP and Linux device file | Availability of a reliable TCP status channel and device-file status behavior. Linux printer device writes lack direct printer verification in the recorded cases. |
| Coverage | Verification beyond recorded models, media, firmware, transport, and options, including PackBits, quality priority, and further cutting cases. |
| Identifiers | The unresolved QL-1100NWB identifier and media outside the supported catalogue. |

See the [archived findings](../../archive/brother-ql/findings.md) for the
question IDs and reference conflicts, [hardware records](../hardware-verification.md)
for individual observations, and [source provenance](../../provenance.md) for
open licensing decisions.
