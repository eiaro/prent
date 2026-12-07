# Brother QL status, print-completion evidence and transports

Approved 2026-12-05 (decisions in [findings.md §0](findings.md#0-maintainer-decisions-2026-12-05)). The tags ([M] [D] [H] [T] [U]) and the citation form are defined in
[README.md](README.md#evidence-classes). Nothing here is verified on hardware.

Serves: TC-ST-01 to TC-ST-10, TC-CN-02, TC-CN-05, TC-CN-06, TC-CN-11 to TC-CN-13, MG-04 to
MG-06; Q-08, Q-09, Q-10, Q-11.

## 1. Status packet

The printer sends a fixed **32-byte** packet. It sends one in reply to `ESC i S`, and also
without a request during printing: phase changes, completion, errors and notifications [M]
(V6 §4.1 p.13–14; QL600 p.26–27; QL800 p.26–27; QL1100 p.26–27).

| Offset | Field | Value [M] | Family differences [M] |
|---|---|---|---|
| 0 | Print head mark | `80h` | — |
| 1 | Size | `20h` (32) | — |
| 2 | Fixed | `42h` ("B") | — |
| 3 | Series code | see §1.1 | V6: varies per model. Newer: `34h` ("4") |
| 4 | Model code | see §1.1 | — |
| 5 | Fixed | `30h` ("0") | — |
| 6 | Fixed | V6, QL1100: `00h`; QL600, QL800: `30h` | differs |
| 7 | Fixed | `00h` | — |
| 8 | Error information 1 | bit field, §1.2 | — |
| 9 | Error information 2 | bit field, §1.2 | — |
| 10 | Media width (mm) | §1.3 | — |
| 11 | Media type | §1.3 | values differ per family |
| 12–13 | Fixed | `00h` | — |
| 14 | Reserved | V6, QL1100: "not set"; QL600, QL800: `3Fh` | differs |
| 15 | Mode | V6: reserved, "not set". Newer: the value last sent with `ESC i M` (various mode), `00h` if none | differs |
| 16 | Fixed | `00h` | — |
| 17 | Media length (mm) | §1.3 | — |
| 18 | Status type | §1.4 | — |
| 19 | Phase type | §1.5 | — |
| 20–21 | Phase number (high, low) | §1.5 | — |
| 22 | Notification number | §1.6 | — |
| 23 | Reserved | V6: "not set"; newer: `00h` | — |
| 24–31 | Reserved | V6: "not set"; newer: `00h` | — |

A decoder should check bytes 0–2 and the size before interpreting a packet. It should not
reject a packet because a "reserved" or "not set" byte differs from its documented value [D]
(BR-Q15). Pinned in tests, the documented fixed values would make Prent fragile against the
"not set" bytes.

### 1.1 Identification bytes

Bytes 3 and 4, ASCII [M]:

| Model | Byte 3 | Byte 4 | Model | Byte 3 | Byte 4 |
|---|---|---|---|---|---|
| QL-500 | `0` | `O` | QL-600 | `4` | `G` |
| QL-550 | `0` | `O` | QL-710W | `4` | `6` |
| QL-560 | `4` | `1` | QL-720NW | `4` | `7` |
| QL-570 | `4` | `2` | QL-800 | `4` | `8` |
| QL-580N | `4` | `3` | QL-810W | `4` | `9` |
| QL-650TD | `0` | `Q` | QL-820NWB | `4` | `A` |
| QL-700 | `4` | `5` | QL-1100 | `4` | `C` |
| QL-1050 | `0` | `P` | QL-1110NWB | `4` | `D` |
| QL-1060N | `4` | `4` | QL-1115NWB | `4` | `E` |

V6 calls bytes 3 and 4 "reserved", though they differ per model. QL-500 and QL-550 cannot be
told apart this way [D]. QL-1100NWB has no documented code. These bytes allow an optional check
that the configured model matches the connected printer [D] (BR-Q16; not a Tusj requirement).

### 1.2 Error bits

Bit *k* is mask `1 << k` (the references give the masks explicitly) [M] (V6 §4.2.1 p.15;
QL600 p.28; QL800 p.28; QL1100 p.28).

Error information 1 (byte 8):

| Bit | V6 | QL600, QL800 | QL1100 |
|---|---|---|---|
| 0 | No media when printing | No media | No media |
| 1 | End of media (die-cut only) | End of media (die-cut only) | not used |
| 2 | Tape cutter jam | Cutter jam | Cutter jam |
| 3 | not used | not used | not used |
| 4 | Main unit in use (QL-560/650TD/1050) | Printer in use | not used |
| 5 | not used | Printer turned off | Printer turned off |
| 6 | not used | High-voltage adapter (marked not used) | same |
| 7 | Fan does not work (QL-1050/1060N) | Fan motor error (marked not used) | same |

Error information 2 (byte 9):

| Bit | V6 | QL600, QL800, QL1100 |
|---|---|---|
| 0 | not used (but see BR-C15) | Replace media (wrong media) |
| 1 | not used | Expansion buffer full |
| 2 | Transmission error | Communication error |
| 3 | not used | Communication buffer full (marked not used) |
| 4 | Cover opened while printing (not QL-500) | Cover open |
| 5 | not used | Cancel key (marked not used) |
| 6 | Cannot feed (also when media is empty) | Media cannot be fed (also at media end) |
| 7 | System error | System error |

**BR-C15 [U]:** V6 marks error-2 bit 0 "not used", but V6's own `ESC i z` description (p.20)
says that bit is set when the loaded media does not match. The newer references define it
consistently as "replace media". The behaviour of V6 models must be verified (BR-HW03).
*Issue #46:* a QL-700 over USB set this bit for a 29 mm job with 62 mm media loaded
(BR-HW03-WRONGMEDIA, [hardware-verification.md](../../hardware-verification.md)); Prent decodes
it as `replace_media` for QL-700 only. The other V6 models are not observed.

For TC-ST-03, each set bit becomes one stable machine-readable condition with a human-readable
description in Prent's own words [D]. Bits marked "not used" should still be reported as an
unknown condition, not dropped silently (BR-Q15).

### 1.3 Media fields

- Media type (byte 11) [M]: `00h` = no media. Continuous / die-cut are **`0Ah` / `0Bh`** in V6
  and QL1100 but **`4Ah` / `4Bh`** in QL600 and QL800 (BR-C16). Note that the print information
  command uses `0Ah` / `0Bh` in all four references [M].
- Media width (byte 10) and length (byte 17), in whole millimetres [M]. Continuous tape reports
  the tape width and length 0. Die-cut media reports the die-cut width and length. Round labels
  report their diameter for both. The values follow the nominal names (for example `62x29` →
  62 / 29) [M], with these exceptions:
  - 103 mm media (QL1100) reports width **104** [M] (also used in `ESC i z`).
  - 102 × 152 mm reports length **153** in V6 and **152** in QL1100 (BR-C17).
  - 60 × 86 mm reports length **87** in QL600 and QL1100 and **86** in QL800 (BR-C18).
  - QL1100's status table also lists a 90 mm continuous width that appears nowhere else.
- Two-colour media: not documented in any status table (BR-Q04).

Sources: V6 §4.2.2–4.2.3 p.16–17; QL600 p.29–30; QL800 p.29–30; QL1100 p.29–31.

These fields let Prent check, before sending, that the loaded media matches the configured
media identifier (TC-MD-06, TC-ID-08). Values must be compared per family, using the exceptions
above [D].

### 1.4 Status type (byte 18)

[M]: `00h` reply to a status request · `01h` printing completed · `02h` error occurred · `04h`
turned off (newer references only) · `05h` notification · `06h` phase change. The newer
references mark `08h`–`20h` not used and `21h`–`FFh` reserved. An error during printing
produces an error-status packet [M].

### 1.5 Phase (bytes 19–21)

[M]: phase type `00h` = receiving state, phase number `0000h` = "waiting to receive". Phase type
`01h` = printing state, phase number `0000h` = "printing". The printer starts in the receiving
state. It sends a phase change when printing begins, sends "printing completed" when it ends
(unless an error occurs), then sends a phase change back to waiting to receive.

### 1.6 Notification (byte 22)

[M]: `00h` not available · `03h` cooling started · `04h` cooling finished. During cooling the
printer pauses printing. The USB flow chart shows reads returning **zero-length** packets until
cooling finishes (V6 §6.4 p.29; QL800 §5.4 p.43). Prent's USB status reader must treat
zero-length reads as "no data yet", not as end-of-stream or an error [D]. Timeouts must allow for
cooling pauses (TC-CN-08).

### 1.7 Automatic notification

QL800 and QL1100 define `ESC i !` to switch automatic status notification on (default) or off
[M]. V6 and QL600 have no such command. The references also say not to send `ESC i S` while
printing [M]. So with notification switched off, there is no documented way to learn the
outcome during printing [D]. Prent should leave notification on (BR-Q17).

## 2. Print-completion evidence (Q-10, TC-ST-02, MG-05)

What the references document [M]:

- After a page, the printer sends "printing completed" (status type `01h`), followed by a phase
  change to waiting to receive. If an error occurs, it sends "error occurred" instead (V6
  §4.2.5 p.17; QL800 p.31).
- **Concurrent printing over USB:** the flow charts state that the printer sends "printing
  completed" and "waiting to receive" for page 1 while page 1 is **not yet physically
  finished** (V6 §6.1 p.26; QL600 §5.1 p.39; QL800 §5.1 p.40; QL1100 §5.1 p.41).
- If an error then occurs while that page is being fed out (the example given is a cutter
  jam), the printer clears all data it has received. The host is shown resending **from page
  1**, even though page 1's "printing completed" had already arrived (V6 §6.2 p.27; QL800 §5.2
  p.41).
- If an error occurs while page 2 is printing (for example end of tape), the host is shown
  resending from page 2 (V6 §6.3 p.28; QL800 §5.3 p.42).
- Over the network, the host treats the job as complete when it has finished **sending**. The
  network flow shows no status exchange (§4).

Consequences [D]:

1. "Printing completed" for a page is **not** proof that the page was physically printed and
   cut. A later error can still invalidate it.
2. Nothing in the references marks a point after which the last page is certainly finished
   (fed out and cut).
3. Under MG-05 and TC-ST-02, the strongest documented evidence is: the last page's "printing
   completed", then the phase change to waiting to receive, with no error status received.
   **Decision D4-PRT:** `printed` is reported only when sufficient printer evidence establishes
   completion. When confirmation is incomplete, the uncertainty is preserved (`sent` or
   `unknown`). The sequence above is the starting hypothesis for "sufficient" over USB. BR-HW06
   confirms or corrects it, including whether a cutter jam can still follow that sequence. Until
   then, USB jobs report `sent` or `unknown`, not `printed`.
4. The flow charts' resend procedure is a host action **after** an error is known. It is not
   automatic retry, and MG-06 and TC-CN-09 still forbid Prent from doing it automatically. Prent
   reports which page failed, if it can tell (TC-ST-04, R-16).
5. An error status means the printer has cleared its buffer [M]. The rest of the job is
   discarded, so the outcome is `failed` for the job, with possibly some pages printed. Partial
   physical output is possible, so Tusj must not treat `failed` as "nothing printed" [D]
   (BR-Q12).

## 3. USB (Q-11, TC-CN-02, TC-CN-05, TC-CN-07, TC-CN-13)

### 3.1 Identifiers

Vendor ID **`0x04F9`** for every model [M]. Product IDs [M]:

| Model | PID | Model | PID | Model | PID |
|---|---|---|---|---|---|
| QL-500 | `0x2015` | QL-700 | `0x2042` printer class; `0x2049` mass storage | QL-800 | `0x209B` |
| QL-550 | `0x2016` | QL-1050 | `0x2020` | QL-810W | `0x209C` |
| QL-560 | `0x2027` | QL-1060N | `0x202A` | QL-820NWB | `0x209D` |
| QL-570 | `0x2028` | QL-600 | `0x20C0` | QL-1100 | `0x20A7` |
| QL-580N | `0x2029` | QL-710W | `0x2043` | QL-1110NWB | `0x20A8` |
| QL-650TD | `0x201B` | QL-720NW | `0x2044` | QL-1115NWB | `0x20AB` |

QL-1100NWB: no documented PID [U].

Sources: V6 §7 p.35; QL600 App. A p.48; QL800 App. A p.49; QL1100 App. A p.50.

Comparison with Tusj (§3.4, Q-11): `04f9:2042` for QL-700 and `04f9:209d` (the example in
`test_printers.py`) for QL-820NWB both **match** the documented IDs [M].

### 3.2 Descriptors and endpoints

[M] for all families, unless noted:

- USB 1.1, full speed. One interface with no alternate settings. Self-powered. Class: printer.
- Endpoint 1: bulk **IN**, status from printer to host. Endpoint 2: bulk **OUT**, commands and
  data from host to printer. Maximum packet size 64 bytes in the newer references. V6 gives 16
  bytes for the printer-class IN endpoint, and the extracted text does not show clearly whether
  the OUT endpoint is 16 or 64 bytes (BR-C19).
- In standard USB endpoint-address notation these would be `0x81` (IN) and `0x02` (OUT) [D].
  The references give endpoint numbers and directions, not address bytes. Interface number 0 is
  implied by "one interface" but not stated [D]. Prent should find endpoints from the
  descriptors rather than hard-coding them, and check them against the documented direction
  and type (BR-HW02).
- Serial-number string (descriptor index 3): the last **nine** digits of the unit serial in V6,
  the last **twelve** in the newer references [M]. This is what the `usb://…/SERIAL` form
  matches (TC-CN-02, TC-CN-05). Tusj's example serial `000F1Z401370` has twelve characters,
  which fits a newer model [D].
- Product string (V6 only): truncated strings, for example "QL-50", "QL-55", "QL-650T",
  "QL-105" [M]. Prent must identify devices by VID/PID, not by product string [D].

### 3.3 Mass-storage mode and Editor Lite (TC-CN-13)

- **QL-700** [M] (V6 §2 p.4, §7 p.35–36): a button on the printer (labelled E/EL in the
  reference) switches between printer class and mass-storage class. In mass-storage class the
  PID is `0x2049`. The reference assumes printer class. For mass-storage class it lists a
  different endpoint arrangement: endpoint 1 OUT for print data, endpoint 2 IN for status,
  64 bytes each. The references do not say whether raster printing works in mass-storage mode
  [U] (BR-Q13).
- **QL-710W, QL-720NW** (QL600 App. A p.48) and **QL-800 series** (QL800 App. A p.49): the class
  is listed as "Printer" and "Mass storage" [M]. No second PID, no switching mechanism and no
  behaviour is documented [U].
- **QL-600** and **QL-1100 series**: printer class only [M].
- The term **"Editor Lite"** does not appear in any of the four references [M].
- Supplementary (`BRO-WEB-FAQ-EDLITE`, a Mac printing FAQ that names QL-700 and QL-1110NWB among
  others): printing fails while Editor Lite mode is on. Users are told that if the **Editor Lite
  lamp** is lit, they should hold the **Editor Lite button** until the lamp goes out [M, web]. The
  page does not say how the printer appears to the computer in that mode, whether the setting
  survives a power cycle, or anything about the QL-800 series. That the QL-1110NWB has an Editor
  Lite mode is notable, because QL1100's USB appendix lists the printer class only [U].
- The QL-800-series Editor Lite behaviour and status quirks named in AGENTS.md §13 stay
  **undocumented**. The bounded supplementary search for issue #4 did not find them. They are
  left to BR-HW07.

For TC-CN-13 [D]: QL-700 in Editor Lite or mass-storage mode can be recognised from the
documented PID `0x2049`, and reported with an actionable error. For the QL-800 series there is
no documented signature yet.

### 3.4 USB print methods (V6 models)

V6 §6 p.25 lists two USB methods [M]. *Sequential*: printing starts as data arrives. *Buffering*:
printing starts once a whole page is received. Support:

| Model | USB sequential | USB buffering | Serial buffering | Network buffering |
|---|---|---|---|---|
| QL-500, QL-550, QL-560, QL-570, QL-700 | yes | no | no | no |
| QL-580N | yes | yes | yes | yes |
| QL-650TD | yes | no | yes | no |
| QL-1050 | yes | yes | yes | no |
| QL-1060N | yes | yes | yes | yes |

No command for choosing the method is documented. V6 §2 p.4 links buffered behaviour to
compressed data on QL-580N/650TD/1050/1060N [M]. The newer references describe only concurrent
(sequential) printing for uncompressed USB data [M].

## 4. Network (Q-08, TC-CN-06, TC-ST-01, TC-ST-08)

[M] (V6 §6.9 p.34; QL600 §5.9 p.47; QL800 §5.9 p.48; QL1100 §5.9 p.49):

- The network flow ("Standard TCP/IP port", and "LPR port" in V6) sends the print data as is.
  The printer buffers it, starts each page once that page is in its buffer, and holds the host
  off (BUSY) while its buffer is full. The host treats the job as complete when it finishes
  sending. **No status packets appear in the network flow.**
- Models with a network interface: QL-580N and QL-1060N (V6), QL-710W and QL-720NW (QL600).
  QL800 and QL1100 describe the flow without naming models [U].
- **The TCP port number is not given in any of the four references** [M, absence], nor on the
  QL-820NWB specification page. **Decision D4-9100:** port 9100, which Tusj uses (§3.4), is a
  configurable compatibility default unless manufacturer documentation establishes it.
- The references do not say whether `ESC i S` works over a TCP connection, or whether the
  connection carries data back to the host [U].
- No authentication or encryption is described for raw network printing [M, absence]. Under
  AGENTS.md §20 this is documented as a limitation.

Answer to Q-08: the documentation provides **no** network status channel for raster printing.
The network outcome stays `sent` (TC-ST-01, TC-ST-08; D4-SENT). A read-only status query over TCP
(TC-ST-10) would rest on undocumented behaviour and needs hardware verification (BR-HW08).

## 5. Linux device file (Q-09, TC-CN-03, TC-ST-09)

The references describe USB endpoints, not operating-system interfaces. Writing raster data
through `/dev/usb/lpN` sends it to the OUT endpoint through the kernel printer driver. That
follows from Linux behaviour, not from these references [D]. Whether status can be **read**
through the device file, so that the IN endpoint's 32-byte packets reach the reader, is **not
documented** [U]. **Decision D4-DEV:** device-file status is optional and does not block v0.1.0.
The device-file outcome is `sent` (TC-ST-09, D4-SENT). BR-HW09 stays available as a future
improvement.

## 6. Serial

Serial flows, the baud-rate command and serial-only compression (QL-650TD) are documented in V6,
QL600, QL800 and QL1100. They are out of scope for Prent v0.1.0 (AGENTS.md §8) and were not
analysed further.

## 7. Implementation in Prent (issue #43)

Architecture decision 58 implements §1 and §2 in `prent.drivers.brother_ql_raster.status` and
the driver, over USB only (§3.2; §4 and §5 unchanged: `sent`). The provisional protocol choices
it needed are P43-REQ, P43-BUSY, P43-ERR, P43-DONE, P43-NOSYNC and P43-MEDIA in
[findings.md](findings.md). `printed` is reported only for a model whose rule is verified
(D4-PRT): the QL-700 over USB since issue #49 (architecture decision 60). For every other model
the evidence of §2 consequence 3 is collected and reported as `sent`.

Since issue #47 (architecture decision 59, P47-POLL, P47-STOP), status over USB is also read
between the parts of a job while it is being sent, because the QL-700 prints while it
receives (§3.4) and reports the first pages of a job before the last is sent. A physical
three-page QL-700 job had received only one of three completions when status was read only
after the job. Whether the printer drops unread packets is not documented [U] and not yet
established on hardware.
