# Hardware verification

This document records what has been verified on physical printers. It distinguishes simulated
verification (automated tests with mock transports and fixtures) from physical verification
(a real printer produced a real label).

## Status

**Only one feature is verified on hardware: completion reporting (`printed`) for QL-700 over
USB** (issue #49, [record](#completion-qualified-for-ql-700-over-usb-issue-49)). No other model,
media or feature is verified. The `brother_ql_raster` driver (issue #41) has printed on a QL-700
over USB (issues #25, #46, #47, #49); its other paths are tested in simulation only. The Brother QL model and media catalogue (issue #19) is unit-tested against the
documented values only. The uncompressed raster encoder (issue #23) is byte-tested under named
orientation hypotheses only. BR-HW01 diagnostics have started on a QL-820NWB with 62 mm
continuous tape (issue #25, records below). From them, and from the shared DK mechanical geometry
(D25-MECH), the maintainer first approved `H-LLM` for QL-820NWB (D25-ORI). On 2026-12-06 that
was superseded by D27-ORI (issue #27): `H-RLM` is the implementation rule, with the official
drivers' raster output [B] as the reference. The physical orientation of the head is irrelevant
to that decision. The 62 mm prints below are consistent with it, and further prints are
ordinary integration tests, not an approval gate. No record below changes. Since issue #31 the
encoder applies `H-RLM` by default, and since issue #41 the driver uses it for every job. QL-700 USB jobs are recorded below (protocol evidence; label geometry on QL-700 is not verified by them). BR-HW01 (raster orientation), BR-HW05 (cutting) and BR-HW10 (feed) remain open as
integration tests; the QL-700 die-cut margin (BR-C07) is resolved for implementation from driver
output [B] (D35-FEED).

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
- Hardware tests are enabled with `-m hardware -s` and environment variables naming the
  printer ([Hardware test suite](#hardware-test-suite-issues-25-48)). The mock transport (issue #11)
  is simulation only: tests that use it are *tested in simulation*, never physical verification.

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
| 2026-12-05 | QL-820NWB (serial not recorded) | Not recorded | TCP, raw port 9100, from Windows 11; `Transmission` state `completed`, 37 643 of 37 643 bytes, no transport error | 62 mm continuous (roll product code not recorded) | `BR-HW01-ORI-1` under `H-LFM`, printer recovery on, `CUT_EACH_LABEL`, margin 35, `M 00`; SHA-256 `16f4e155…0c91a245`; encoder at `a39f554` plus the uncommitted P25-CMP change | Diagnostic only; no expected orientation | Pattern printed complete and legible. **O1 confirmed** (the F's top at the leading edge). **O3: F mirrored** under `H-LFM`. O2: single block on the right, two blocks on the left (read by the agent from the maintainer's photograph; the maintainer confirms the second label has them on the same sides). O4–O7 recorded with the second label | Maintainer | First physical Prent print. One label, one model, one media width. Photograph kept outside the repository. Margin side not tested (equal margins on 62 mm) |
| 2026-12-05 | QL-820NWB (same printer) | Not recorded | Same; `Transmission` state `completed`, 37 643 of 37 643 bytes, no transport error | Same roll | `BR-HW01-ORI-1` under `H-LLM`, otherwise identical; SHA-256 `3c2bb2aa…b9705dd2`. Differs from the `H-LFM` payload only in rows 12–131 (the F) | The F reads normally at the leading-left corner (maintainer's expectation from the first label) | **O1 confirmed. O3: F reads normally** at the leading-left corner. **O2:** blocks on the same sides as on the first label. **O5:** frame complete, gaps to the tape edges as expected (not measured). **O6:** blank at the cut ends slightly larger than at the sides (not measured; about 3 mm and 1.5 mm are expected). **O7:** one cut after the print; a cut before it not reported. **O4 (stripes):** in the reading position the hatch stripes slant `/`, stepping towards the two-block side, which indicates MSB first. **O4 (combs):** checked on a close-up against the ruler bars: under one ruler byte the upper (`80h`) comb line is at the byte's right edge (single-block side) and the lower (`01h`) line at its left edge. Stripes and combs agree: **O4 = MSB first**. (A first, unqualified report, "left on top and right on bottom", described the 1-dot offset between neighbouring bytes' lines and is superseded by the ruler check) | Maintainer | Margin side untested (equal margins on 62 mm). Measurements not taken with a scale. Hypothesis components established by the maintainer from these two labels: **`H-?LM`** for QL-820NWB (see below); no production orientation is chosen by this record | Measurements not taken with a scale. No production orientation is established by this record |
| 2026-12-07 | QL-700, serial `000A6G808554` (the printer of the issue #46 observations) | Not recorded | USB, from a Raspberry Pi (Linux ARM64), Python 3.13.5; status polled between the job's 16 KiB parts (decision 59) | 62 mm continuous (roll product code not recorded) | BR-HW-SMOKE: one job of 4 distinct labels, `CutMode.INTERVAL`, `cut_interval=2`; payload 111 926 bytes; hardware bundle built from commit `ea1e35005d48` | All 4 "printing completed" packets, then the return to receiving, no error, no error after the job | **SMOKE PASS.** Whole payload transmitted; all 4 expected completion reports received; no printer error; post-job status check passed; total test duration 6.75 s. The incomplete evidence of issue #47 was not reproduced | Maintainer | Protocol evidence only: no visual check of the labels or cuts. One run, one model, one media. No fault injected; see [issue #49](#completion-qualified-for-ql-700-over-usb-issue-49) |

## BR-HW01 raster orientation diagnostics

Prepared in issue #23. **Partly resolved** (issue #25): QL-820NWB on 62 mm continuous media
only, see [Results so far](#results-so-far). BR-HW01 stays open until the observations below
are recorded for each model and media layout and the maintainer decides the production
orientation (D4-ORI).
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
   letters are read from the label whatever was sent). The manual script
   `tests/hardware/br_hw01_generate.py` does this step: edit its constants, run
   `uv run python tests/hardware/br_hw01_generate.py` from the repository root, and it writes
   the payload and a `generated` event (identifier, size, SHA-256, commit) to
   `tests/hardware/output/br-hw01-log.jsonl`. The equivalent code:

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

   Record the identifier, SHA-256 and size. The generation sends nothing. QL-820NWB payloads
   include `M 00` (no compression) after the margin (P25-CMP); a payload generated before that
   change has a different SHA-256 and must not be used.
3. **Send it once with the existing transport.** One transport, one `Transmission`, one
   `send()`; never in a loop, never retried automatically. The manual script
   `tests/hardware/br_hw01_send.py` does this step: it checks the file against the recorded
   SHA-256, writes and flushes a `send-intent` event before transmitting, **refuses a payload
   that already has a `send-intent` or `send` event** (an intent without a matching `send` means
   the outcome was never recorded, so the job may have been transmitted), classifies errors from
   opening and closing too (`Transmission.classify`), and appends the submission state, bytes
   sent and any error to the log. The core of it:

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
   try:
       with transport:
           transmission.send()
   except TransportError as exc:  # from prent import TransportError
       print(transmission.classify(exc).submission, exc)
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

### Results so far

| Model | Column-0 end (`y`) | Bit order (`z`) | Margin side (`x`) | Evidence | State |
|---|---|---|---|---|---|
| QL-820NWB | `L` [H] | `M` [H] | `R` [B] (D27-ORI; the derived `L` [D] is superseded) | 62 mm, 2026-12-05: `H-LFM` label (F mirrored) and `H-LLM` label (F normal, the confirmation; byte-identical to `H-RLM`); O1 confirmed, O4 stripes and combs agree. Margin side from the official drivers' raster output, 311 asymmetric observations [B] | **`H-RLM` is the implementation rule** (D27-ORI, 2026-12-06). The 62 mm prints are consistent with it. `ALN-1` on 29 mm is an ordinary integration test |
| QL-700 | `L` [B] | `M` [B] | `R` [B] | No print; official driver output only | `H-RLM` by D27-ORI; prints are integration tests |

Print-verified conclusions for QL-820NWB [H] (D25-ORI): the documented feed order holds
(raster line 0 is printed first); under the viewing convention the first raster byte drives
the right-hand end of the head; logical column 0 belongs at the last-byte end; bits are MSB
first. On 62 mm both documented margins are 12 pins, so `H-LLM` and `H-RLM` give identical bytes
there and the margin letter cannot be read from these labels.

Mechanically derived margin side [D], **superseded by D27-ORI** and kept as a record (D25-MECH, [models-and-media.md §6.2.1](protocols/brother/models-and-media.md#621-dk-roll-registration-and-label-exit-shared-mechanical-properties)):
DK rolls are left-registered seen from the front, and labels exit printed side down. Turned
over to the reading position, the reference edge stays on the left, which is the last-byte end
(O2). Narrow media lie against the reference edge, so the small documented margin (Brother's
"right", 6 pins on `29`) is at the last byte and the "left" margin at the first byte: margin
letter `L`. On `29`, `H-LLM` puts the print area at positions 408–713 from the first byte, on
the tape. This is not a narrow-media print, and the OEM raster output contradicts it
(BR-C21); D27-ORI withdrew the letter `L`.

Conflicting external evidence [X], recorded and not authoritative: reports for
`thermal-label/brother-ql` (reviewed at `9179984d15a7a3189231de01b1b972fa24da7eec`) indicate
the opposite letter. Issue #2 (QL-800, 29 mm) reports a blank label with Brother's left margin
at the first byte and a working one with the right margin there; commit `c962258f39` (QL-820NWBc,
die-cut 29×90) reports content at the tape edge with no margin at the first byte. Their encoder
was checked: its "left" margin is the first transmitted byte, so this is not a naming
difference. These reports agree with the OEM driver output and with D27-ORI.

Black-box evidence [B], issue #27, not a hardware result: all 12 official Brother
Linux driver sets observed in Prent's laboratory, QL-820NWB's included, put Brother's "right"
margin at raster bit 0 on every asymmetric layout, for example positions 6 to 311 on `29`
([protocols/brother/blackbox-reference.md §7](protocols/brother/blackbox-reference.md#7-orientation-issue-25-reassessed-decision-d27-ori)).
Only `H-RLM` reproduces them. The same observations agree with the print-verified components:
column 0 at the last-byte end and MSB first. They contradict only the derived margin letter
(BR-C21). The maintainer resolved it on that evidence (D27-ORI, BR-Q19): `H-RLM` is the
implementation rule, because Prent must produce raster data equivalent to the OEM driver's
for equivalent inputs. `BR-HW01-ALN-1` on 29 mm and QL-700 prints are ordinary integration
tests. A print that disagreed with the OEM output would be recorded as a new finding.

The QL-820NWB prints are not evidence for QL-700 or any other model (AGENTS.md §13). The rule
rests, per model, on that model's OEM driver output (the 12 models of the dataset). The encoder
applies `H-RLM` by default since issue #31, and the driver (issue #41) uses it.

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

## Brother QL status (issue #43)

Status decoding and print-outcome verification (architecture decision 58) are tested in
simulation only, with mock transports and status packets built from the documented layout or,
since issue #46, captured from a QL-700. Four QL-700 packets have been read from a printer
([QL-700 status observations](#ql-700-status-observations-issue-46)); the driver's handling of
them has not yet been run on hardware. To verify over USB, recording model, firmware,
operating system, the raw 32-byte packets and their order (the driver keeps them in
`PrinterStatus.raw`):

- **BR-HW03**: the reply to `ESC i S` on an idle printer, with no media, with the cover open and
  with mismatched media: identification bytes, media type values (`0Ah` vs `4Ah`), width and
  length, and the error bits (including V6 error 2 bit 0, BR-C15). Whether the printer answers
  `ESC i S` right after power-on, before any job set raster mode (P43-REQ).
- **BR-HW06**: the packets of single- and multi-page jobs, with copies, and with a forced error
  on the last page (open the cover, run out of media); whether an error can follow the last
  "printing completed". Only a recorded result adds a model to `COMPLETION_VERIFIED_MODELS`,
  which makes its completed jobs `printed` (D4-PRT). **QL-700 added in issue #49**
  ([record](#completion-qualified-for-ql-700-over-usb-issue-49)); the forced-error part was
  not repeated for it.
- Cooling pauses on a long job: whether `completion_timeout` (30 s) is enough, and that the USB
  transport's zero-length reads are handled.
- **BR-HW08** (optional): whether `ESC i S` returns anything over TCP port 9100.

### QL-700 status observations (issue #46)

Physical QL-700 USB runs of the hardware suite (issue #25), reported by the maintainer in
issue #46. The captured packets are committed as regression fixtures in
`tests/fixtures/brother_ql/status/` (record in its README and in
[provenance.md](provenance.md#records)).

| Field | Value |
|---|---|
| Date | 2026-12-07 |
| Model | Brother QL-700, serial `000A6G808554`, USB `04f9:2042` (Editor Lite off) |
| Firmware | Not recorded |
| Host | Raspberry Pi, Linux ARM64, kernel `6.18.50+rpt-rpi-v8-aarch64`; Python 3.13.5; PyUSB 1.3.1 |
| Prent | Commit `47f9eb85eada4b43e73174a4f60de357437363cc` (branch `test/brother-ql-hardware`) |
| Media | 62 mm continuous; exact roll product code not recorded |
| Tester | Maintainer |

Captured packets (bytes 0-31, hex):

| Test | Condition | Packet | Prent at `47f9eb85eada` | Handling since #46 (simulation only) |
|---|---|---|---|---|
| BR-HW03-IDLE | Idle, `ESC i S` sent | `80 20 42 34 35 30 00 00 00 00 3e 0a 00 00 15 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00`: reply, receiving, no error, continuous 62 mm | Idle, no errors, continuous 62 x 0 | Unchanged |
| BR-HW03-COVER | Cover open, `ESC i S` sent | `80 20 42 34 35 30 00 00 00 10 3e 0a 00 00 15 00 00 00 02 00 00 00 00 00 00 00 00 00 00 00 00 00`: status type `02h` (error occurred), error 2 = `10h` (cover open), receiving. It arrived about 2.7 ms after the USB read began; no reply followed | Discarded while waiting for a reply, then timed out | The error report is the answer when no reply arrives: `status()` returns `cover_open`; a print raises `PrinterError` (`NOT_STARTED`), nothing of the job sent |
| BR-HW03-NOMEDIA | No roll installed, `ESC i S` sent | `80 20 42 34 35 30` followed by 26 bytes `00`: reply, media type, width and length 0, both error bytes 0 | Idle, no errors, `media=None` | `no_media` (QL-700 only, `ABSENT_MEDIA_VERIFIED_MODELS`); a print raises `PrinterError` (`NOT_STARTED`) |
| BR-HW03-WRONGMEDIA | 29 mm job sent with 62 mm continuous loaded | `80 20 42 34 35 30 00 00 00 01 3e 0a 00 00 15 00 00 00 02 01 00 00 00 00 00 00 00 00 00 00 00 00`: error occurred, error 2 = `01h`, phase printing, continuous 62 mm, after the job | `FAILED`, condition `unknown_error_2_bit_0` | `FAILED`, condition `replace_media` (QL-700 only, `HARDWARE_ERROR_2`); resolves BR-C15 for QL-700 |

Also observed: byte 5 is `30h` in every packet. Byte 14 is `15h` whenever media is loaded and
`00h` without a roll; the references define neither byte (V6 marks them reserved or "not set"),
and the decoder does not check them (BR-Q15). These are observations of the printer. The
handling in the last column was changed afterwards and **has not yet been run on the printer**.

**Recovery after a media mismatch (reported by the maintainer in issue #48).** After the
BR-HW03-WRONGMEDIA job, the QL-700 went on reporting the printing phase although its error bits
were clear; power-cycling the printer restored the idle state. The packets of that state were not
captured, and it is not established whether opening and closing the cover would also have
cleared it, or whether it follows other errors. While a reply reports the printing phase, the
driver refuses a job as `printer_busy` (`NOT_STARTED`, nothing sent), so a printer in that state
blocks printing until it recovers. The retest's recovery step records the packets and which
action restores the printer ([Recovery](#targeted-retest-issue-48)).

Not established by these observations, and kept as they were:

- error 2 bit 0 and the absent-media signature on every other model, including the other V6
  models;
- whether the QL-700 answers *every* `ESC i S` with an error report while the cover is open, or
  only the first;
- whether an error report can be left over from earlier activity, and if so whether a reply
  could follow it, and how soon.

**Latency with an error report (reviewed for #46, unchanged).** With the cover open, the driver
reads until a read times out, so `status()` and a blocked print take about one `read` timeout
(5 s by default) although the error report arrived after about 2.7 ms. A shorter follow-up
window after an error report was considered and not adopted. It would end the wait sooner only
by assuming how quickly a reply can follow a stale error report, and no stale error report or
its timing has been observed. The single 2.7 ms measurement shows when the printer answers,
not how long a reply that supersedes a stale report could take. Stopping at the first error
report would let a stale one block a job, which the current rule prevents. The limitation is
therefore kept. `TransportTimeouts.read` bounds it, and also bounds the wait for an ordinary
reply. Evidence that could justify a window: the timing of ordinary replies, and whether a
second `ESC i S` with the cover open is answered with another error report.

Targeted retests of the corrected handling, recording the raw packets, their order and their
arrival times relative to the read:

- BR-HW03-COVER: `status()` returns `cover_open` after about one `read` timeout; a print with
  the cover open sends nothing; closing the cover and querying again gives a reply without
  errors. Also send a second status query with the cover still open (for the question above).
- BR-HW03-NOMEDIA: `status()` returns `no_media` with `media=None`; a print without a roll sends
  nothing.
- BR-HW03-WRONGMEDIA: the result is `FAILED` with `replace_media`.
- BR-HW03-IDLE and one BR-HW06 print with 62 mm media loaded: unchanged behaviour (no
  condition, the job is printed and `SENT`).


### Incomplete completion evidence on QL-700 (issue #47)

Reported by the maintainer from the physical QL-700 USB run of the hardware suite (issue #25),
same setup as the [issue #46 observations](#ql-700-status-observations-issue-46) (Prent commit
`47f9eb85eada`).

| Test | Job | Observed |
|---|---|---|
| BR-HW05-INTERVAL | 62 mm continuous; one label, 3 copies (3 pages); `CutMode.INTERVAL`, `cut_interval=2` | All three labels produced and cut correctly (operator). Transmission 1.8888 s; whole print call 34.5666 s. Only **one** "printing completed" packet received; the first packet read after transmission was a phase change to receiving (idle). No printer error. Outcome `SENT`, evidence incomplete |
| BR-HW06-SINGLE, -COPIES, -MULTI; BR-HW05-EACH, -END; BR-HW10-DIE (29x90 die-cut, transmission over 4 s) | 1 or 2 pages | Complete evidence (every page's completion, then the return to receiving) |

The raw packets and arrival times of these runs are in the suite's run logs, not in this
repository. The 34.6 s call is the 30 s `completion_timeout` after transmission plus up to one
5 s `read` timeout: the driver waited for completions that never came.

**Analysis (simulation and documentation only; the hardware cause is not established).**

- At `47f9eb85eada` the driver wrote the whole payload, then read status. Over USB the host must
  request IN data, so packets produced during transmission stay in the device until read. The
  QL-700 supports only USB *sequential* printing (status-and-transports.md §3.4): it prints
  while it receives, so the first pages of a job end, and report, while later pages are still
  being sent.
- **H1 (leading hypothesis):** the QL-700 keeps only a limited number of unread status packets
  and drops some when more are produced. Pages 1 and 2 would then lose their completions while
  page 3 was still being sent. A simulated printer that keeps only the newest packets
  reproduces the three-page signature (`DroppingPrinter` in
  `tests/integration/test_brother_ql_status_during_transmission.py` models it). H1 is
  consistent with the observation; it is not proven by it.
- Transmission time alone does not explain the difference: the two-page die-cut job
  transmitted for longer and was complete. What differs is the number of pages, and so the
  number of packets produced during transmission (each page boundary is a completion, a phase
  change to receiving and a phase change to printing, §1.5). The two-page results also limit
  H1: if page 1 completed during their transmission, the device kept at least that page's
  packets. Whether it did is in the run logs' timings.
- **H2:** the printer does not report one completion per page when pages are not separated by
  a cut (the interval job's pages 1 and 2). Not supported by the references (§2 describes a
  completion per page), and it would predict two completions, not one. Kept open, and
  distinguishable on hardware by reading status during transmission.
- **H3:** a libusb transfer cancelled at its timeout just as a packet arrives may lose that
  packet (PyUSB returns no data with a timeout). Before #47 only one 5 s read was pending at a
  time after transmission, so H3 is an unlikely explanation for two lost completions. It is
  more relevant now that polls are frequent (see transport-development.md, USB limitations).
- No evidence of a raster or cutting defect: the labels and cuts were correct, so neither was
  changed.

**Change (decision 59, simulation only).** Over USB, a job of more than one 16 KiB part is now
written in parts, and status is read between them (each read waits at most 10 ms), so packets
are consumed as they are produced, in order. A printer error read between parts stops the job
(`FAILED`, `INTERRUPTED`). Evidence rules are unchanged: an intermediate return to receiving
does not complete a job, receiving alone is never completion, incomplete evidence is `SENT`.
Under H1 this receives every packet only if the printer keeps the packets produced during one
part (about 15 mm of 62 mm tape without compression). If it keeps fewer, packets are still
lost, and the job is still `SENT`, never `PRINTED` (also simulated).

**Targeted retests**, recording the raw packets, their order and their arrival times relative
to each job write (the hardware suite records them):

1. **Prerequisite (issue #48, not part of #47's change):** the suite's recording transport
   must forward `poll(max_bytes, timeout)` to the USB transport and record it like `read`.
   Without it the driver sees a transport that cannot poll and reads only after the job,
   exactly as before #47, and the retest would test nothing new. **Done in issue #48**
   (simulation only): the wrapper implements exactly the protocols of the transport it wraps,
   and a regression test checks that the driver's calls, including the polls between parts,
   are the same with and without it. Items 2 to 5 are in the
   [targeted retest](#targeted-retest-issue-48).
2. BR-HW05-INTERVAL unchanged (3 pages, `cut_interval=2`): expect three completions, each
   followed by a return to receiving, the last after transmission; the evidence settles at
   once and the call returns well before `completion_timeout`. Record which packets were read
   between parts.
3. A longer job, for example 5 to 10 pages with `CutMode.EACH_LABEL` and with
   `CutMode.INTERVAL`: page accounting across every intermediate return to receiving.
4. BR-HW10-DIE and BR-HW06-MULTI unchanged: still complete (no regression).
5. An error during transmission: open the cover while page 2 of a long job prints. Expect
   `FAILED`, `INTERRUPTED`, `cover_open`, and no further writes after the error. Record what
   the printer does with the data already received, which is not established: whether it
   prints anything when the cover is closed, whether `Printer.status()` still reports an error,
   and whether the next job prints correctly (the driver does not assume the printer cleared
   its buffer).
6. Print quality of multi-part jobs (banding or pauses at part boundaries), since the job now
   pauses up to 10 ms per part.
7. If completions are still missing with reading between parts: record the arrival times, then
   try a smaller part size (for example 4 KiB) to tell H1 with a small device queue from H2.
   That would justify a concurrent reader or a different part size, as a new decision.

The cause of the incomplete evidence is still not established. Retest item 2's question is
answered for a four-page interval-cut job by the smoke test of 2026-12-07 (complete evidence,
see [issue #49](#completion-qualified-for-ql-700-over-usb-issue-49)); items 3 to 7 are not
required for that qualification and stay open as diagnostics.

### Completion qualified for QL-700 over USB (issue #49)

Maintainer decision in issue #49, from the physical evidence below. **QL-700 is added to
`COMPLETION_VERIFIED_MODELS`**: over USB, a QL-700 job whose status evidence is complete and
consistent, without an error, is `printed`. Nothing else changes.

**Evidence.**

- Issues #25 and #47 (Prent `47f9eb85eada`, before reading between parts): "printing completed"
  packets matched physically produced labels for single-page jobs, copies, several distinct
  labels, end-of-job cutting, no cutting, 62 mm continuous and 29x90 die-cut media, with the
  intermediate returns to receiving between pages handled correctly. The one incomplete result
  was the three-page interval-cut job (one completion of three, labels correct).
- The smoke test of 2026-12-07 ([record](#verification-records); bundle commit
  `ea1e35005d48`, which reads status between parts since issue #47), QL-700 serial
  `000A6G808554`: one job of four distinct
  labels on 62 mm continuous media, cut every two labels, 111 926 bytes, from a Raspberry Pi
  (ARM64, Python 3.13.5). All four completion reports and the return to receiving were
  received, no printer error, the status check after the job passed, 6.75 s in total. SMOKE
  PASS. The incomplete completion evidence of issue #47 was **not reproduced** with reading
  between parts.

**The rule (unchanged from issue #43, decisions 58 and 59).** `printed` needs, after the reply
to the status request sent before the job: one "printing completed" per page counted in the
payload, then the phase change to receiving, and no error packet before that. Anything less is
conservative:

| Evidence | QL-700 over USB |
|---|---|
| Every page completed, then receiving, no error | `printed` |
| Fewer completions than pages, or no return to receiving after the last (silence until `completion_timeout`) | `sent` |
| More completions than pages | `sent` |
| An error before the evidence is settled, including after some or all pages completed | `failed` (`COMPLETED`, or `INTERRUPTED` if read between parts); pages may have printed |
| Status channel broken or packets malformed | `unknown` |

Over TCP and the device file no status is read, so QL-700 jobs there stay `sent`; every other
model stays `sent` on complete evidence (`completion` `UNKNOWN`).

**Not repeated, and how it is covered.** Physical fault injection (cover opened during a job,
media run out) was **not** repeated for this qualification, and no further manual hardware test
is required by it. The error-handling corrections of issues #46 and #47 are covered by
regression tests that use the QL-700's own packets captured on hardware
(`tests/fixtures/brother_ql/status/`: the cover-open report and the media-mismatch report), in
`tests/integration/test_brother_ql_status_during_transmission.py` (section "QL-700 completion
qualified over USB") and `tests/integration/test_brother_ql_status.py`. Those tests are
simulation: the packets of a printing job (phase changes, completions) are built from the
documented layout, because they were not committed as fixtures.

**Limitations.** One passing automated run on one printer (serial `000A6G808554`), one media;
firmware not recorded. A completion report is the printer's statement, not an inspection of the label:
the smoke test checks no label geometry or cut. Errors after the evidence is settled (for
example a cutter jam after the last "printing completed", status-and-transports.md §2
consequence 2) are not seen by the job; none was observed. What the printer keeps of a job
after an error is still not established, and the driver does not assume that it clears its
buffer (decision 59). Why packets were lost before issue #47 is not established.

## Hardware test suite (issues #25, #48)

**Since issue #48 corrected it, only the smoke test has been run on a printer** (QL-700 over
USB, 2026-12-07, PASS; [record](#verification-records)); the harness is
exercised in CI against scripted mock transports and a scripted operator
(`tests/unit/test_hardware_harness.py`). Files: `tests/hardware/test_brother_ql_hardware.py`
(tests), `tests/support/brother_ql_hardware.py` (the harness: recording, analysis, verdicts,
motif), `tests/hardware/conftest.py` (pytest wiring) and `tests/hardware/br_hw_report.py`
(report).

Hardware testing here verifies **Prent**, not the printer's mechanics. The **normal acceptance
procedure is the automated [smoke test](#smoke-test-normal-acceptance-procedure)**: one command,
no operator interaction, PASS or FAIL from the recorded protocol evidence. Everything else in
this suite is a specialised, interactive diagnostic, run separately: there labels are checked by
eye against the saved preview (pass/fail), protocol evidence is recorded automatically, and the
operator measures nothing outside the diagnostics batch.

### What the harness records

Each test prints through the public `Printer` API with the production `brother_ql_raster`
driver and transports. The only addition is a recording transport factory, passed to the driver
through a private `DriverRegistry`:

- The recording wrapper implements **exactly** the protocols of the transport it wraps
  (write-only, `ReadableTransport`, `PollableTransport`). The USB transport stays pollable, so the
  driver reads status between a job's 16 KiB parts as it does without the wrapper (decision 59).
  It changes nothing it carries, and keeps its records in memory while a print runs, so it adds
  no file I/O between the driver's writes and polls.
- Every `open`, `write` (bytes offered and accepted, job data by size and SHA-256 only), `read`,
  `poll` (wait, bytes returned, including empty polls) and `close`, with start and end times.
- Every status packet in hex with its decoding, tagged with its **window**: before the job (the
  status request and its reply), **during transmission** (job bytes not yet all accepted) or
  **after transmission**, and with the number of job bytes accepted when it arrived. The report
  shows the windows in separate tables.
- For every print attempt, a durable `print-intent` before `Printer.print` and a durable
  `print-result` after it, **whether `print` returned or raised**. The result says how the call
  ended (`returned`; `refused`, raised with `NOT_STARTED`; `raised`, any other exception, which
  is recorded and re-raised) and what is known about the transmission: `not-submitted`
  (**confirmed**: nothing was sent), `submitted` (every byte was sent) or `uncertain`
  (`INTERRUPTED`, or an exception that establishes nothing). Only a killed process leaves an
  intent without a result; the next batch approval shows it as a warning and records the
  operator's acknowledgement.

Records are appended to `br-hw-log.jsonl` in `$PRENT_HW_RESULTS` or `tests/hardware/output/`
(git-ignored), label previews in `previews/`.

### Verdicts

Each run ends with one verdict; the report summary lists the runs under each:

| Verdict | When |
|---|---|
| pass | every check held and every observation was answered |
| driver failure | an automated check of Prent's behaviour, or a visual check of the label, failed |
| harness failure | the harness itself is wrong (for example a motif whose frame is not closed, or recorded bytes that disagree with what Prent reports as sent), or the test raised |
| inconclusive | a precondition did not hold (printer not reachable, not idle before the test, not recovered), **the intended fault did not occur**, or an observation was answered `?` |
| not run | the operator did not approve the batch, or the configuration does not allow it |

A harness failure outranks the others; an unmet precondition or fault outranks a driver
failure, because the driver checks assumed it. After a failed precondition nothing more is
printed in that run. A driver failure is a finding to investigate and record, not by itself
proof of a defect.

### Configuration

Name the printer explicitly; only the first three are required, the rest are copied into the
record.

| Variable | Meaning |
|---|---|
| `PRENT_HW_MODEL` | `QL-700` or `QL-820NWB` |
| `PRENT_HW_CONNECTION` | `usb://0x04f9:0x2042[/SERIAL]`, or `tcp://<printer-ip>:9100` |
| `PRENT_HW_MEDIA` | the loaded continuous roll's media identifier, for example `62` |
| `PRENT_HW_DIE_CUT_MEDIA` | the die-cut roll for the `RT-DIECUT` batch, for example `29x90`; unset: that batch is not run |
| `PRENT_HW_ROLL`, `PRENT_HW_DIE_CUT_ROLL` | product codes from the boxes (record only) |
| `PRENT_HW_COUNTDOWN` | seconds between pressing Enter and sending a fault-injection job (default 20) |
| `PRENT_HW_FAULT_PAGES` | labels of about 100 mm in the interruption job (default 8) |
| `PRENT_HW_DIAGNOSTICS` | `1` to run the dedicated diagnostics batch (measurements) |
| `PRENT_HW_PRINTER_SERIAL`, `PRENT_HW_FIRMWARE`, `PRENT_HW_TESTER` | record only |

Prerequisites: **QL-700 over USB** with Editor Lite off (lamp dark), so that it enumerates as
`usb://0x04f9:0x2042` (`0x2049` is Editor Lite mode), and a libusb 1.0 backend with permission
on the device (Linux: `libusb-1.0-0` and a udev rule or root; the transport detaches `usblp`
itself; Windows: a WinUSB or libusbK driver bound to the printer, for example with Zadig). None
of this is verified yet (see [USB transport](#usb-transport)). **QL-820NWB over TCP** has no
status channel (BR-HW08): status tests are not run, and prints are checked by eye only.

### Smoke test (normal acceptance procedure)

Run on a QL-700 over USB on 2026-12-07: **PASS** ([record](#verification-records), issue #49).
Also exercised in CI against scripted mock transports.

```sh
sh run.sh smoke                                          # in the bundle
uv run pytest -m "hardware and smoke" -s tests/hardware  # in a checkout (log in tests/hardware/output/)
```

Invoking the command is the authorisation to print: the `SMOKE` batch is approved by the
invocation (recorded as `approved_by: invocation`), and nothing asks a question, waits for
Enter, counts down, or asks for a measurement, a media change or a fault. In the bundle, stdin is
`/dev/null`, so nothing can wait for input. Test BR-HW-SMOKE, with the configured roll:

1. queries the printer (`Printer.status()`); it must be idle without error, otherwise nothing is
   printed;
2. submits **one** job of 4 different labels with interval cutting (`cut_interval=2`, 2 pieces),
   large enough to be sent in several parts, so status is polled between them (decision 59);
3. evaluates automatically, with the shared `evidence_checks`: the whole payload transmitted,
   outcome without a printer error (`printed` for a model whose completion is verified, the
   QL-700 since issue #49; `sent` otherwise; the 2026-12-07 PASS was recorded when `sent` was
   expected), the status request answered, 4 pages counted and 4
   "printing completed" packets attributed to the job, the evidence complete (phase back to
   receiving) and settled within 30 s, no surplus completions, status polled between parts;
4. queries the printer again: no error after the job.

**PASS** only if every check holds. **Anything else is FAIL**, with the verdict and the failed
checks as the reason: a driver or harness failure, but also an inconclusive run (printer not
reachable, not ready) and a run that cannot run (`tcp://`: completion evidence needs a status
channel, so the smoke test needs `usb://`). The command's exit status is 0 only on PASS.

The bundle saves the complete diagnostic log in a new folder per invocation,
`results/smoke-<UTC time>/`: `smoke.log` (all console output, including `check`),
`br-hw-log.jsonl` (every transport operation and status packet), `br-hw-report.md`,
`check-*.json`, `previews/`, `BUILD_INFO.json` and `pytest-exit-status`. The smoke test makes no
visual check of the labels; the 2 pieces it should produce can be looked at, but nothing depends
on it. A PASS is protocol evidence of a completed job, not a verification of label geometry.

### Targeted retest (issue #48)

A specialised diagnostic, run separately; not part of the smoke test. The retest is the first part of the test module, marker `retest`, in three batches grouped by
the roll they need. The operator approves each batch once, after a list of every print it makes;
within an approved batch nothing asks again before printing. Steps that need the operator at the
printer say what to do and wait for Enter.

```sh
sh run.sh retest                                         # in the bundle; writes the report after it
uv run pytest -m "hardware and retest" -s tests/hardware # in a checkout
uv run python tests/hardware/br_hw_report.py             # report, in a checkout
```

| Batch (roll) | Test | What it checks | Prints | Operator |
|---|---|---|---|---|
| `RT-STATUS` (continuous) | BR-HW03-IDLE | idle status, reported media | nothing | - |
| | BR-HW03-COVER | `cover_open`; a second query with the cover still open (recorded: is it answered?); a print with the cover open is refused with no job byte written; recovery after closing | nothing | open, then close the cover |
| | BR-HW03-NOMEDIA | `no_media`, `media=None`; a print without a roll is refused with no job byte written; recovery | nothing | remove, then reload the roll |
| `RT-PRINT` (continuous) | BR-HW06-SINGLE | normal printing, complete evidence | 1 label | - |
| | BR-HW05-INTERVAL | 3 pages, `cut_interval=2` (#47): 3 completions, evidence settled promptly, status polled between parts | 3 labels, 2 pieces | - |
| | BR-HW06-LONG-EACH | 6 different labels, each cut: page accounting over every return to receiving | 6 labels | - |
| | BR-HW06-LONG-INTERVAL | the same, cut after every 2nd | 6 labels, 3 pieces | - |
| | BR-HW03-WRONGMEDIA | a 29 mm job with the continuous roll loaded: `FAILED`, `replace_media`; what came out (recorded); recovery | little or nothing | keep the loaded roll |
| | BR-HW06-INTERRUPT | a long job interrupted by opening the cover: see below; then recovery and one check label | up to 8 × 100 mm, then 1 label | open the cover after the countdown |
| `RT-DIECUT` (die-cut) | BR-HW10-DIECUT | die-cut regression: frames on the labels, complete evidence | 2 labels | load the die-cut roll |

Tape: about 1.3 m of the continuous roll (most of it the interruption job) and two die-cut labels.

**Visual checks.** Each print asks two pass/fail questions: whether every label matches the
saved preview (frame closed on all four sides, solid square top-left, text readable and in
order) with the first-out edge at the top, and how many pieces came out. The motif now draws
only its text's black pixels inside the frame: the earlier motif pasted its text with a white
background over the right-hand frame, so its preview showed an open frame while the criteria
asked for a closed one (TEST-03). Before printing, the harness checks that every motif's frame
is closed (a harness check).

**Fault injection (BR-HW06-INTERRUPT).** The printer is away from the keyboard. After the batch
approval the operator reads the instruction, presses Enter and has `PRENT_HW_COUNTDOWN` seconds
(default 20) to reach the printer before anything is sent. The job is `PRENT_HW_FAULT_PAGES`
labels (default 8) of about 100 mm, cut each, so there is time to open the cover while labels
are printing. The fault is established from the printer's own status: if no `cover_open` was
reported during the job, the run is **inconclusive** (the fault did not occur), never a driver
failure. If it was: `FAILED` with `cover_open`; when the error arrived during transmission, the
submission is uncertain (`INTERRUPTED`) and no job data was written after the error was read;
after transmission, the job was sent completely. Recorded: the error's window, the pages
reported completed before it, and what the printer did by itself once the cover was closed.

**Recovery.** After the cover, no-media, mismatch and interruption tests the harness queries
status and, if the printer is not idle without error, asks the operator to open and close the
cover, then to power-cycle it, querying after each step. It records which step restored the
printer. A printer that does not recover makes the run inconclusive.

### Other tests

Specialised diagnostics, not part of the smoke test or the retest; run individually (`sh run.sh test <name>`), each approved in the
`EXTRA` batch: `br_hw03_power_on` (P43-REQ), `br_hw06_copies`, `br_hw05_end`, `br_hw05_no_cut`,
`br_hw10_min_length_padding` (visual), `br_hw11_compression` (QL-820NWB) and
`br_hw08_tcp_status_probe` (sends `ESC i S` only). Orientation (BR-HW01) needs no separate test:
every label's visual check covers it.

Precision measurements are kept only in the `DIAG` batch, which runs only with
`PRENT_HW_DIAGNOSTICS=1`: `br_hw10_feed_margin` (BR-HW10) measures the blank at each end of a
continuous label, because no recorded print has measured it. Routine tests measure nothing,
and already recorded observations are not repeated.

Results become verification records only when transcribed into the tables above and reviewed.
No result adds a model to `COMPLETION_VERIFIED_MODELS` without a maintainer decision.

### Portable bundle (printer on a Raspberry Pi)

For a printer attached to a Linux machine without the repository (the QL-700 is on a Raspberry
Pi, ARM64), package the suite as one archive on the development machine (needs git and uv):

```sh
uv run python tests/hardware/bundle/build_bundle.py    # writes dist/hardware/prent-hw-<commit>.tar.gz
```

It packages the committed revision `HEAD` (`git archive`; uncommitted changes are excluded and
reported): the Prent wheel built from it, `constraints.txt` with the `uv.lock` versions, the
tests with the harness module next to them, `check.py` (Python version, architecture, libusb,
USB permission, printer present; reads descriptors only), `setup.sh`, `run.sh` and
`BUILD_INFO.json` (commit, Prent version, wheel SHA-256). `--worktree` packages uncommitted
changes for trying the packaging; that bundle is named `-dirty` and every record from it says
`uncommitted_changes: true`. On the Pi, `setup.sh` creates `.venv` in the bundle folder and
installs the wheel and Pillow, PyUSB and pytest from PyPI; it needs Python 3.11+, `python3-venv`,
`libusb-1.0-0` and internet access, but no git, uv or checkout, and changes no system packages,
services, permissions or drivers. CI checks that the bundle's layout collects the smoke test and
the retest sequence without the repository. Results stay in the bundle's `results/` folder, which is copied back as
is and reported on with `uv run python tests/hardware/br_hw_report.py --results <folder>`. The
commands are in [`tests/hardware/bundle/README.md`](../tests/hardware/bundle/README.md), which
is the bundle's README.

## Planned for v0.1.0

From [eiaro/tusj#14](https://github.com/eiaro/tusj/issues/14), if hardware is available:

- QL-700 over USB.
- QL-820NWB over the network.
- Continuous and die-cut media, multiple copies, cutting, and error handling (cover open,
  media empty, wrong media).
