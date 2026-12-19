# Brother P-touch raster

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
job = printer.prepare(canvas, prent.PrintOptions(trim_marks=False))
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
No OEM or physical verification is claimed for these ten models.

Only single-page monochrome PackBits jobs are enabled. The default luminance
threshold is 128. Explicit resolution is limited to the normal square dpi of
the documented families. Custom margins, special media, high resolution,
draft mode and multiple copies are outside this implementation.

Motor cutting defaults off. Select end-of-job or each-label cutting for a
single full cut. Half cut is available on E550W, P750W and the P900 family.
P710BT omits the interval command and half cut. Disabling final feed requires
cutting off. Unsupported options are rejected.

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
There is no motor cut or image overlay. No general length limit or selectable
dpi is inferred from these observations.

## Submission and evidence

On Windows use `rfcomm://COM6` if COM6 is the outgoing port assigned by
Windows to the paired Bluetooth Classic SPP device. Pairing, port selection
and service discovery are external. There is no native RFCOMM backend on
other platforms. A Rust transport factory can provide a bidirectional stream.
USB and TCP remain available for printers exposing those interfaces.

Readable sessions check status and cassette before sending. The P710BT
manual omits its model byte. The driver rejects zero and known other model
codes but cannot positively identify it. For P900W the manual pairs the
character o with 0x69. The driver checks the numeric field pending evidence.
Unknown error flags are preserved. Write-only documented endpoints return
Sent. P300BT requires bidirectional I/O, a printing phase and a completion
event. After completion it waits for reception-ready and sends the observed
mode 0xFF trailer, whose further effect is unknown. Cleanup errors remain
in the Printed result. Explicit faults during printing yield Failed.
Communication loss before completion yields Unknown with its cause.
Never automatically retry an uncertain submission.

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
  **Native Windows SPP and physical Rust submission await code review.**
- Rust workspace tests passed (53 passed, 4 ignored), as did formatting,
  check, Clippy with warnings denied, Python (20 passed), Ruff and mypy.
  The Windows wheel and source distribution passed the archive allowlist.
- The QL comparison processed 562 references. The existing classifications
  were 172 exact, 72 equivalent, 288 intentional deviations, 18 non-comparable
  and 12 without a job. Only the exact group was binary-identical.
