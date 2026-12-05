# Hardware verification

This document records what has been verified on physical printers. It distinguishes simulated
verification (automated tests with mock transports and fixtures) from physical verification
(a real printer produced a real label).

## Status

**No physical hardware verification has been performed.** Prent `0.1.0.dev0` has no driver to
verify. The Brother QL model and media catalogue (issue #19) is unit-tested against the
documented values only. The uncompressed raster encoder (issue #23) is byte-tested under named
orientation hypotheses only, and its BR-HW01 diagnostic payloads are prepared but have **not**
been printed. BR-HW01 (raster orientation), BR-HW05 (cutting) and BR-HW10 (feed, including the
QL-700 die-cut margin, BR-C07) remain open.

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
  defined together with the first driver: no transport issue (TCP, device file, USB) added a
  hardware test. The mock transport (issue #11) is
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

## BR-HW01 raster orientation diagnostics

Prepared in issue #23; **not yet performed**. BR-HW01 stays open until the observations below
are recorded for each model and the maintainer decides the production orientation (D4-ORI).
Unit tests only show that each payload carries the intended bytes under a named hypothesis
(simulation); they say nothing about how a printer prints them.

### What is being tested

A raster line is 90 bytes for the 720 head pins, and a 1 bit prints [M]. Three things are
open (BR-C03, BR-C12), and a `RasterOrientation` hypothesis names one answer to each:

| Letter in `H-xyz` | Question | Settled by |
|---|---|---|
| x: `L` / `R` | Which documented margin ("left" or "right" in the pin tables) is at the first data byte | `BR-HW01-ALN-1` on narrow tape |
| y: `F` / `L` | Whether logical column 0 lies at the first-byte or the last-byte end of the print area | `BR-HW01-ORI-1` on 62 mm |
| z: `M` / `L` | Whether each byte's first pin is its MSB or its LSB | `BR-HW01-ORI-1` on 62 mm |

Production orientation must satisfy the **viewing convention** to be confirmed by the
maintainer with the result: with the printed side up and the first-fed edge (raster line 0)
at the top, the label shows the prepared image as previewed, logical column 0 on the left.

### The patterns

`BR-HW01-ORI-1` (62 mm continuous, 400 raster lines, about 34 mm plus feed). 62 mm has equal
documented margins (12 / 696 / 12 pins), so the print area is on the tape under every margin
hypothesis. From the first-fed end:

| Rows | Feature | Defined as | Reveals |
|---|---|---|---|
| all | 3-dot frame round the printable area | logical columns and rows | printable-area alignment |
| 12–131 | block letter "F" (96 × 120 dots) in the corner of logical column 0 and row 0 | logical | feed direction (top of the F = row 0) and mirror (the F is chiral) |
| 150–189 | one 24-dot block at the first-byte end; two 24-dot blocks at the last-byte end | whole data bytes `FFh` | which physical side the first data byte drives (independent of bit order) |
| 210–239 | ruler: data bytes 2, 4, …, 86 black (8-dot bars) | whole bytes | byte boundaries |
| 240–259 | data value `80h` in every whole byte | byte value | MSB position (thin lines) |
| 260–279 | data value `01h` in every whole byte | byte value | LSB position (thin lines) |
| 300–379 | row *r*: every whole byte `F0h` rotated right by *r* mod 8 | byte value | bit order (direction of the diagonal stripes) |

The blocks, ruler, combs and hatch are data byte values, so their bytes are identical under
every hypothesis; only the frame and the F move with the hypothesis.

`BR-HW01-ALN-1` (any continuous media, 200 raster lines; intended for `29`): the 3-dot frame and
a smaller "F", deliberately sparse. On 29 mm the documented margins are 408 / 306 / 6 pins, so
the two margin hypotheses use disjoint pins (408–713 or 6–311): only one of them puts the image
on the tape.

### Procedure

Run each step by hand. Nothing here is automated, and no automated test sends to a printer.

1. **Select the printer and media.** Choose one printer explicitly and record: model
   (`QL-820NWB` or `QL-700`), serial number, firmware version if the printer reports one, the
   connection identifier, the operating system, and the loaded roll (its product code from the
   box and its width). Load 62 mm continuous tape for `BR-HW01-ORI-1`. Check on the printer
   itself that it is ready (no error lamp, cover closed); Prent cannot read status yet. For
   QL-700, make sure Editor Lite is off (its lamp is not lit), so that it enumerates as a
   printer (`usb://0x04f9:0x2042`).
2. **Generate one explicitly identified payload.** Start with hypothesis `H-LFM` (the first
   in the list; the 62 mm result does not depend on the margin letter, and the column and bit
   letters are read from the label whatever was sent):

   ```python
   from pathlib import Path

   from prent.drivers.brother_ql_raster import CUT_EACH_LABEL, orientation_hypothesis
   from prent.drivers.brother_ql_raster.diagnostics import ORIENTATION_PATTERN, diagnostic_payload

   payload = diagnostic_payload(
       "QL-820NWB",
       "62",
       ORIENTATION_PATTERN,
       orientation=orientation_hypothesis("H-LFM"),
       cutter=CUT_EACH_LABEL,
       printer_recovery=True,  # provisional choice P23-REC (BR-C11)
   )
   print(payload.identifier, payload.sha256, len(payload.data))
   out = Path("tests/hardware/output")  # git-ignored
   out.mkdir(parents=True, exist_ok=True)
   (out / (payload.identifier.replace("/", "_") + ".bin")).write_bytes(payload.data)
   ```

   Record the identifier, SHA-256 and size. The generation sends nothing.
3. **Send it once with the existing transport.** One transport, one `Transmission`, one
   `send()`; never in a loop, never retried automatically:

   ```python
   from prent.transports import (
       Transmission,
       TransportTimeouts,
       parse_connection,
       tcp_transport_factory,
   )

   address = parse_connection("tcp://192.0.2.10:9100")  # the printer chosen in step 1
   transport = tcp_transport_factory(address, TransportTimeouts())
   transmission = Transmission(transport, payload.data)
   with transport:
       transmission.send()
   print(transmission.state)
   ```

   For QL-700 over USB use `usb_transport_factory` (`prent[usb]`) with
   `usb://0x04f9:0x2042[/SERIAL]`; on Linux `device_file_transport_factory` with
   `file:///dev/usb/lpN`. Record the transport and the final `transmission.state`. If sending
   fails, record the error and its submission state; do not resend until you have looked at
   the printer, because part of the job may have printed.
4. **Inspect the label.** As the label comes out, mark its **leading edge** (the end that
   left the printer first) with a pen. Then hold it printed side up with the leading edge at
   the top, and photograph it (with a scale) for the record. Use a magnifier for the combs.
5. **Record** the observations O1–O7 below in the verification records, with the payload
   identifier and SHA-256.

Then, for the margin side, load narrow tape (29 mm) and repeat steps 2–5 with
`ALIGNMENT_PATTERN`, media `"29"`, the column and bit letters established on 62 mm, and margin
letter `L` (for example `H-LFM`). Only if that label is blank, send it **once** more with
margin letter `R` to confirm. Under the wrong margin hypothesis the head heats pins that have
no tape beneath them; the pattern is sparse and short for this reason, and it is sent at most
once per hypothesis.

Repeat for each model. A result for one model is not evidence for another (AGENTS.md §13).

### Observations and how they decide each hypothesis

For `BR-HW01-ORI-1`, sent under `H-xyz`:

| # | Observe | Conclusion |
|---|---|---|
| O1 | The top of the F is at the leading edge | Raster line 0 is printed first, as documented [M]. If the F's top is at the trailing edge, the documented feed order is contradicted: stop and record |
| O2 | The side (left or right, in the reading position of step 4) of the single block, and of the two blocks | The single block's side is the head end the **first data byte** drives. Holds whatever the bit order |
| O3 | Whether the F reads normally or mirrored | Normal: logical column 0 appears on the left with column-0 letter `y` as sent, so `y` is the production column letter under the viewing convention. Mirrored: the other letter. Cross-check: with `y` = `F` the F is on the single block's side, with `y` = `L` on the two blocks' side |
| O4 | Following the hatch stripes from the leading edge downwards: do they step towards the two-block side or the single-block side? With a magnifier: does the `80h` comb (upper) sit on the single-block side of the `01h` comb (lower)? | Towards the two-block side, and `80h` on the single-block side: **MSB first** (`M`). Towards the single-block side, and `80h` on the two-block side: **LSB first** (`L`). If the two indications disagree, stop and record |
| O5 | The frame: complete on all four sides, 3 dots wide, and the blank between each tape edge and the frame (about 1.5 mm, 18 dots, on each side of 62 mm tape) | Printable-area alignment. Unequal gaps or a clipped frame contradict the documented geometry: record and stop |
| O6 | The blank before the F and after the frame (about 3 mm each for a 35-dot margin) | An observation for BR-HW10 only; it does not settle BR-Q07 |
| O7 | What the cutter did with `CUT_EACH_LABEL` (one cut after the label; any cut before it) | An observation for BR-HW05 only |

For `BR-HW01-ALN-1` on 29 mm, sent under `H-xyz` with `y` and `z` from O3 and O4:

| Observe | Conclusion |
|---|---|
| The whole pattern, frame about 1.5 mm from both tape edges | Margin letter `x` as sent is right: that margin is at the first data byte |
| A blank label (feed and cut only) | Margin letter `x` rejected; confirm with the other letter (one more label) |
| A clipped or offset pattern under both letters | Neither documented layout matches: stop and record (pin tables, tape guide or model differ) |

A hypothesis is **established** for a model only when O1–O5 and the alignment label agree with
it, and the maintainer approves it in a decision. Until then the encoder keeps requiring an
explicit hypothesis and BR-HW01 is open.

## Device-file transport

The Linux device-file transport (issue #15, decision 42) is tested with operating-system doubles
and a local named pipe only. Never verified with the `usblp` kernel driver or a printer. To
verify on hardware, recording kernel version, model and firmware:

- whether `open`, `write` and `close` on `/dev/usb/lpN` with `O_NONBLOCK` can block, for example
  while another process holds the device or the printer is busy or cooling;
- which errors a busy device, a disconnection during a job and printer faults (cover open,
  media empty) produce, and whether they fit the documented classification;
- whether `EAGAIN` and `poll()` readiness behave as expected while the printer is slow;
- whether closing the descriptor right after a non-blocking write completes or discards the
  transfer still in progress (the last part of a job).

## USB transport

The USB transport (issue #17, decisions 43 and 44) is tested with a fake PyUSB only: fake
devices, descriptors, configurations, interfaces, endpoints and backend. Never verified with
libusb, the USB stack of any operating system, or a printer. To verify on hardware, recording
operating system and version, libusb and PyUSB versions, model, firmware, and the descriptors
the transport selected (interface, alternate setting, endpoints):

- that enumeration, exact serial selection and the rejection of two identical printers without
  a serial behave as documented;
- which interface and endpoints are selected, and whether `reading` becomes `SUPPORTED`;
- on Linux with `usblp` bound: that the kernel driver is detached and reattached afterwards,
  and that `/dev/usb/lpN` returns; without permissions: that the error is actionable;
- on Windows and macOS: which driver binding (for example WinUSB) works, and that no detach is
  attempted;
- partial counts, write timeouts (for example with the cover open or while the printer is
  busy), disconnection during a job, and zero-length packets while reading status;
- how long enumeration, claiming and cleanup take in practice, including with an
  unresponsive device;
- whether closing right after the last transfer can lose data.

## Planned for v0.1.0

From [eiaro/tusj#14](https://github.com/eiaro/tusj/issues/14), if hardware is available:

- QL-700 over USB.
- QL-820NWB over the network.
- Continuous and die-cut media, multiple copies, cutting, and error handling (cover open,
  media empty, wrong media).
