# Brother P-touch raster

**Physically verified** for one PT-P300BT label on 9 mm laminated tape over
Windows Bluetooth SPP with trim marks and final feed enabled. See the
[hardware record](hardware-verification.md#pt-p300bt-over-windows-bluetooth-spp).
The ten manual-derived models and all other untested media, finishing and
transport combinations remain experimental. Unsupported options still fail
validation.

Register `prent::drivers::brother_ptouch::BrotherPtouchRasterDriver` in a Rust
registry. Python registers `brother_ptouch_raster` by default. Preparation is
offline. Supply a single RGB canvas, with columns in feed order and rows
covering the entire printable height. Include any desired blank rows yourself.

```python
from PIL import Image
import prent

printer = prent.Printer(model="PT-P300BT", media="9")
canvas = Image.new("RGB", (160, 50), "white")
canvas.putpixel((0, 0), (0, 0, 0))
job = printer.prepare(canvas, prent.PrintOptions(trim_marks=True, final_feed=True))
print(len(job.payload))
```

## Supported normal tape

Catalog IDs are nominal millimetres, including `3.5` (protocol width code 4).
The table gives **required image heights in pixels**. The full transmitted
head is wider on many tapes. Input width is the number of raster columns.

| Models | 3.5 | 6 | 9 | 12 | 18 | 24 | 36 | Columns |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| PT-H500, P700, E500 | 24 | 32 | 50 | 70 | 112 | 128 | - | 3-7058 |
| PT-E550W, P750W, P710BT | 24 | 32 | 50 | 70 | 112 | 128 | - | 3-7058 |
| PT-P900, P900W, P950NW, P910BT | 48 | 64 | 106 | 150 | 234 | 320 | 454 | 29-14145 |
| PT-P300BT | - | - | 50 | - | - | - | - | 160 and 174 observed |

The first three rows are [manual-derived](protocol-references.md#brother-p-touch).
Lengths subtract two 14-dot margins from the normal-resolution limits.
The 180 dpi families transfer 128 bits per column using lowercase g (H500)
or uppercase G (E550). The 360 dpi family uses 560 bits, starting from
the right margin in the pin diagram, 200 invalidate bytes and page flag 2
for a single page. The detailed P900 command definitions take precedence
over the conflicting opcode summary and generic 180 dpi example.
The manual cross-check covered both families' printed pages 5, 17-20
and 24. H500 uses 100 invalidate bytes, page flag 0 and 16-byte expanded
columns (pp. 32, 37). P900 uses 70-byte expanded columns. Its detailed
G command on p. 40 gives 0x47 despite 0x67 on p. 22. Page 34 explicitly
selects flag 2 for one page. The first byte is on the right in the p. 20
diagram, so the 3.5 mm profile starts at bit 264, leaving 248 bits after
the 48 printable dots. Both families use little-endian transfer lengths.
The 14-dot margin corresponds to about 2 mm at 180 dpi and 1 mm at
360 dpi. P900 status byte 7 is an extended error code (pp. 24, 31).
No OEM or physical verification is claimed for these ten models.

Only single-page monochrome PackBits jobs are enabled. The default luminance
threshold is 128. Explicit resolution is limited to the normal square dpi of
the documented families. Custom margins, special media, high resolution,
draft mode and multiple copies are outside this implementation.

Motor cutting defaults off. Select end-of-job or each-label cutting for a
single full cut. Half cut is available on E550W, P750W and the P900 family.
P710BT omits the interval command and half cut. Chain printing (final feed
off) is independent of the motor and half-cut flags. Chaining suppresses
the final feed and cut even with cutting enabled.

## PT-P300BT observations

The 9 mm laminated profile uses the two status probes and 100-byte reset
prefix observed in the OEM sessions. Raster mode precedes initialization.
Print information uses flags 0x84, kind 1, width 9, zero length, a little-endian
column count and two zero page fields. Advanced mode precedes mode, followed
by a 28-dot margin and compression 2. Each G record has a little-endian
16-bit size. MSB-first bits 39 through 88 carry the 50 rows. The job ends
in 0x1A. P-touch PackBits encodes pairs as repeats. Using the QL minimum
of three produced 40 different records and a 36-byte shortfall in capture 02.

Both `trim_marks` and `final_feed` default on. The former controls firmware
marks (mode bit 6), the latter advances tape (advanced bit 3). Either can
be disabled separately. Both off together is unverified and rejected.
There is no motor cut or image overlay. No general length limit is inferred
from the captures. The [Brother catalogue](protocol-references.md#bro-pt-speed)
establishes the single 180 dpi resolution.

## Submission and evidence

On Windows use `rfcomm://COM6` if COM6 is the outgoing port assigned by
Windows to the paired Bluetooth Classic SPP device. Pairing, port selection
and service discovery are external. There is no native RFCOMM backend on
other platforms. A Rust transport factory can provide a bidirectional stream.
USB and TCP remain available for printers exposing those interfaces.

On an open timeout Prent requests [cancellation of the Windows worker's synchronous I/O](https://learn.microsoft.com/en-us/windows/win32/api/ioapiset/nf-ioapiset-cancelsynchronousio).
Windows may finish the open later. The worker drops any late handle without
writing. An immediate retry may see a busy port until Windows releases it.
DTR and RTS were off during the successful Windows SPP test.

Readable sessions check status and cassette before sending where supported.
BRO-PT-E550 p. 22 excludes the status request on E550W and P750W.
Their status capability is false. They skip preflight and can still report
completion or faults on readable transports. Page 5 separately excludes
the automatic notification command on both. Only P710BT and P910BT
receive an explicit notification enable command (BRO-PT-P900 pp. 5, 33).

The P710BT manual omits its model byte. The driver rejects zero and known other model
codes but cannot positively identify it. For P900W the manual pairs the
character o (0x6F) with 0x69. The driver accepts either for a selected
P900W and excludes both from the P710BT fallback. Which byte the printer
returns remains unverified.
Unknown error flags are preserved. Write-only documented endpoints return
Sent. P300BT requires bidirectional I/O, a printing phase and a completion
event. After completion it waits for reception-ready and sends the observed
mode 0xFF trailer, whose further effect is unknown. Cleanup errors remain
in the Printed result. Explicit faults during printing yield Failed.
Communication loss before completion yields Unknown with its cause.
Never automatically retry an uncertain submission.

After transmission the completion deadline allows 30 seconds for startup
and pauses plus three times the nominal travel time. Travel includes the
raster columns and both margins at the model's normal dpi and
[maximum normal speed](protocol-references.md#bro-pt-speed). The factor of
three accounts for the P900 family's 60 to 20 mm/s power-source variation
and provides headroom on other models. A maximum-length H500 job gets
about 130 seconds. Notifications do not renew the deadline. Individual
reads remain bounded by the configured I/O timeout.

### Verification on 2026-12-20

Run `python tests/ptouch_conformance.py PATH_TO_PRIVATE_V2_ZIP` with the
local extension and Pillow. The script reads the archive in memory and
uses localhost for replay. It never opens a printer.

- Capture 01 decoded to 174 columns and 1,376 black dots. The original
  rendered bitmap is unavailable, so no source comparison is possible.
- Captures 02, 03A and 03B each matched all 2,334 bytes. Independent
  decoding checked all 8,000 pixels and all unused head bits per job.
  All three bidirectional exchanges matched in replay.
- The maintainer's [OEM prints](https://github.com/eiaro/prent/issues/62)
  establish frame clearance, trim marks and the effect of disabling feed.
  Printing can complete while the tape is still behind the cutter.
- The [native Rust print](hardware-verification.md#pt-p300bt-over-windows-bluetooth-spp)
  matched capture 02 in both the byte comparison and visual inspection.
  The 03A and 03B variants have OEM and replay evidence only for Prent.
- Rust workspace tests passed (60 passed, 4 ignored), as did formatting,
  check, Clippy with warnings denied, Python (20 passed), Ruff and mypy.
  The Windows wheel and source distribution passed the archive allowlist.
- The QL comparison processed 562 references with zero unresolved discrepancies. The existing classifications
  were 172 exact, 72 equivalent, 288 intentional deviations, 18 non-comparable
  and 12 without a job. Only the exact group was binary-identical.
